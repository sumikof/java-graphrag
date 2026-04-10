#!/usr/bin/env python
"""自然言語によるグラフRAGクエリCLIスクリプト。

セマンティック検索とグラフ探索を組み合わせ、LLMが影響調査レポートを生成します。

使い方:
    # 基本的な影響調査
    python query.py "ユーザー認証に関係するメソッドはどれですか？"

    # 探索深度とヒット件数を指定
    python query.py "注文処理の影響範囲を教えてください" --depth 4 --top-k 15

    # 検索対象ノード種別を絞り込む
    python query.py "USER_MSTテーブルにアクセスする処理は？" --types Method Column

    # JSON形式で出力（他ツールへのパイプ用）
    python query.py "認証処理の仕様は？" --json
"""

import argparse
import json
import sys

from config.settings import get_settings
from embedder.embedding_service import EmbeddingService
from graph.neo4j_client import Neo4jClient
from query_engine.graph_traversal import GraphTraversal
from query_engine.llm_reporter import LLMReporter
from query_engine.semantic_search import SemanticSearch


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="自然言語でナレッジグラフに問い合わせ、影響調査レポートを生成します。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "question",
        help="調査したい内容を自然言語で入力してください",
    )
    parser.add_argument(
        "--depth", type=int, default=3, metavar="N",
        help="グラフ探索の深さ（デフォルト: 3）",
    )
    parser.add_argument(
        "--top-k", type=int, default=10, metavar="N",
        help="セマンティック検索のヒット件数（デフォルト: 10）",
    )
    parser.add_argument(
        "--types", nargs="+", metavar="TYPE",
        choices=["Method", "Document", "Column", "Variable", "Class"],
        help="検索対象のノード種別（指定しない場合は全種別）",
    )
    parser.add_argument(
        "--no-llm", action="store_true",
        help="LLMレポート生成をスキップし、グラフ検索結果のみ表示する",
    )
    parser.add_argument(
        "--json", action="store_true", dest="output_json",
        help="結果をJSON形式で出力する",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    s = get_settings()

    embedding_service = EmbeddingService(
        api_key=s.llm_api_key,
        base_url=s.llm_base_url,
        model=s.embedding_model,
        dimensions=s.embedding_dimensions,
        batch_size=s.embedding_batch_size,
    )

    try:
        with Neo4jClient(s.neo4j_uri, s.neo4j_username, s.neo4j_password) as client:
            # 1. セマンティック検索
            searcher = SemanticSearch(client, embedding_service)
            seed_results = searcher.search(
                args.question,
                node_types=args.types,
                top_k=args.top_k,
            )

            seed_node_ids = [r.node_id for r in seed_results]
            seed_nodes_dicts = [
                {"id": r.node_id, "type": r.node_type, "score": round(r.score, 4)}
                for r in seed_results
            ]

            # 2. グラフ探索（Methodノードが起点のとき呼び出し元を辿る）
            traversal = GraphTraversal(client)
            method_ids = [r.node_id for r in seed_results if r.node_type == "Method"]

            impacted_nodes: list[dict] = []
            if method_ids:
                trav_result = traversal.traverse_calls(
                    method_ids, direction="INCOMING", depth=args.depth
                )
                seen = set(seed_node_ids)
                for node in trav_result.nodes:
                    nid = node.get("id") if isinstance(node, dict) else str(node)
                    if nid and nid not in seen:
                        seen.add(nid)
                        impacted_nodes.append({"id": nid, "type": "Method"})

            # 3. 関連ドキュメント・テーブル取得
            documents = traversal.get_related_documents(seed_node_ids)
            tables = traversal.get_related_tables(method_ids) if method_ids else []

            # 4. LLMレポート生成
            report = ""
            if not args.no_llm:
                reporter = LLMReporter(
                    api_key=s.llm_api_key,
                    base_url=s.llm_base_url,
                )
                report = reporter.generate_report(
                    question=args.question,
                    seed_nodes=seed_nodes_dicts,
                    impacted_nodes=impacted_nodes,
                    documents=documents,
                    tables=tables,
                )

    except Exception as e:
        print(f"エラー: {e}", file=sys.stderr)
        sys.exit(1)

    # 出力
    if args.output_json:
        output = {
            "question": args.question,
            "report": report,
            "seed_nodes": seed_nodes_dicts,
            "impacted_nodes": impacted_nodes,
            "related_documents": [
                d.get("d", d) if isinstance(d, dict) else d for d in documents
            ],
            "related_tables": [
                t.get("t", t) if isinstance(t, dict) else t for t in tables
            ],
        }
        print(json.dumps(output, ensure_ascii=False, indent=2))
    else:
        if report:
            print(report)
            print()
        print("─" * 60)
        print(f"セマンティック検索ヒット: {len(seed_results)} 件")
        for r in seed_results[:5]:
            print(f"  [{r.node_type}] {r.node_id}  (score: {r.score:.4f})")
        if len(seed_results) > 5:
            print(f"  ... 他 {len(seed_results) - 5} 件")
        if impacted_nodes:
            print(f"影響ノード: {len(impacted_nodes)} 件")
        if documents:
            print(f"関連ドキュメント: {len(documents)} 件")
        if tables:
            print(f"関連テーブル: {len(tables)} 件")


if __name__ == "__main__":
    main()
