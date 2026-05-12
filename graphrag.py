#!/usr/bin/env python
"""Java GraphRAG CLI

使い方:
    python graphrag.py <サブコマンド> [オプション]

サブコマンド:
    setup   Neo4j グラフスキーマ（インデックス・制約）を初期化する
    ingest  Javaソース・DDL・ドキュメントを解析して CSV に出力する
    load    ingest が出力した CSV を Neo4j に投入する
    embed   Neo4j 上の embedding 未設定ノードに Embedding を付与する
    query   自然言語で影響調査クエリを実行する

各サブコマンドの詳細:
    python graphrag.py setup --help
    python graphrag.py ingest --help
    python graphrag.py load --help
    python graphrag.py embed --help
    python graphrag.py query --help
"""

import argparse
import json
import logging
import re
import sys
from pathlib import Path


# ---------------------------------------------------------------------------
# setup サブコマンド
# ---------------------------------------------------------------------------

def cmd_setup(args: argparse.Namespace) -> None:
    from config.settings import get_settings
    from graph.neo4j_client import Neo4jClient
    from graph.schema_setup import setup_schema

    s = get_settings()
    print(f"Neo4j に接続中: {s.neo4j_uri}")
    try:
        with Neo4jClient(s.neo4j_uri, s.neo4j_username, s.neo4j_password) as client:
            setup_schema(client._driver, embedding_dimensions=s.embedding_dimensions)
        print("スキーマ初期化完了")
    except Exception as e:
        print(f"エラー: {e}", file=sys.stderr)
        sys.exit(1)


# ---------------------------------------------------------------------------
# ingest サブコマンド
# ---------------------------------------------------------------------------

def cmd_ingest(args: argparse.Namespace) -> None:
    from pipeline.ingestion_pipeline import IngestionConfig, IngestionPipeline
    from pipeline.entrypoints_file import load_entrypoints_file

    if not any([args.java_src, args.ddl_dir, args.doc_files, args.bytecode]):
        print("エラー: 取り込む対象を少なくとも1つ指定してください。", file=sys.stderr)
        print("  --java-src, --ddl-dir, --doc, --bytecode のいずれかを指定してください。")
        sys.exit(1)

    entrypoints: list[str] = list(args.entrypoints)
    if args.entrypoints_file:
        file_entries = load_entrypoints_file(args.entrypoints_file)
        for cls in file_entries:
            if not _CLASS_NAME_RE.match(cls):
                print(f"エラー: エントリーポイントファイル内の不正なクラス名: {cls!r}",
                      file=sys.stderr)
                sys.exit(1)
        entrypoints.extend(file_entries)

    seen: set[str] = set()
    dedupe_entrypoints: list[str] = []
    for cls in entrypoints:
        if cls not in seen:
            seen.add(cls)
            dedupe_entrypoints.append(cls)

    config = IngestionConfig(
        out_dir=args.out,
        java_source_dir=args.java_src,
        ddl_dir=args.ddl_dir,
        document_paths=args.doc_files,
        doc_type=args.doc_type,
        schema_name=args.schema,
        bytecode_classpath=args.bytecode,
        soot_jar_path=args.soot_jar,
        entrypoints=dedupe_entrypoints,
        cg_algorithm=args.cg_algorithm,
    )

    print("解析パイプラインを開始します...")
    if args.java_src:
        print(f"  Javaソース: {args.java_src}")
    if args.ddl_dir:
        print(f"  DDLディレクトリ: {args.ddl_dir}")
    if args.doc_files:
        print(f"  ドキュメント: {', '.join(args.doc_files)}")
    if args.bytecode:
        print(f"  バイトコード: {args.bytecode}")
    if dedupe_entrypoints:
        print(f"  エントリーポイント: {len(dedupe_entrypoints)} 件 ({args.cg_algorithm})")
    print(f"  出力先: {args.out}")
    print()

    try:
        pipeline = IngestionPipeline(config)
        summary = pipeline.run()
    except Exception as e:
        print(f"エラー: {e}", file=sys.stderr)
        sys.exit(1)

    print("解析完了:")
    print(f"  クラス     : {summary['classes']:>6}")
    print(f"  メソッド   : {summary['methods']:>6}")
    print(f"  テーブル   : {summary['tables']:>6}")
    print(f"  カラム     : {summary['columns']:>6}")
    print(f"  ドキュメント: {summary['documents']:>6}")
    print(f"  エッジ     : {summary['edges']:>6}")
    print()
    print(f"次のステップ: python graphrag.py load {args.out}")


# ---------------------------------------------------------------------------
# load サブコマンド
# ---------------------------------------------------------------------------

def cmd_load(args: argparse.Namespace) -> None:
    from config.settings import get_settings
    from graph.csv_loader import CsvLoader
    from graph.neo4j_client import Neo4jClient

    s = get_settings()
    print(f"Neo4j に投入中: {args.export_dir}")
    try:
        with Neo4jClient(s.neo4j_uri, s.neo4j_username, s.neo4j_password) as client:
            loader = CsvLoader(client, batch_size=args.batch_size)
            report = loader.load_all(Path(args.export_dir))
    except Exception as e:
        print(f"エラー: {e}", file=sys.stderr)
        sys.exit(1)

    print("ロード完了:")
    for label, n in report.nodes_loaded.items():
        print(f"  {label:<10}: {n:>6}")
    for rtype, n in report.edges_loaded.items():
        print(f"  [{rtype}]   : {n:>6}")
    if report.failed_batches:
        print(f"失敗バッチ: {len(report.failed_batches)} 件", file=sys.stderr)
        for b in report.failed_batches[:5]:
            print(f"  - {b}", file=sys.stderr)
        sys.exit(2)


# ---------------------------------------------------------------------------
# embed サブコマンド
# ---------------------------------------------------------------------------

def cmd_embed(args: argparse.Namespace) -> None:
    from config.settings import get_settings
    from embedder.embedding_service import EmbeddingService
    from graph.neo4j_client import Neo4jClient
    from pipeline.embed_pipeline import EmbedConfig, EmbedPipeline

    s = get_settings()
    embedder = EmbeddingService(
        api_key=s.llm_api_key, base_url=s.llm_base_url,
        model=s.embedding_model, batch_size=s.embedding_batch_size,
    )
    config = EmbedConfig(types=args.types, reembed=args.reembed)

    try:
        with Neo4jClient(s.neo4j_uri, s.neo4j_username, s.neo4j_password) as client:
            pipeline = EmbedPipeline(client, embedder, config)
            report = pipeline.run()
    except Exception as e:
        print(f"エラー: {e}", file=sys.stderr)
        sys.exit(1)

    print("Embedding 完了:")
    for label, n in report.embedded.items():
        print(f"  {label:<10}: {n:>6}")
    if any(report.failed.values()):
        print("失敗:", file=sys.stderr)
        for label, n in report.failed.items():
            print(f"  {label}: {n}", file=sys.stderr)
        sys.exit(2)


# ---------------------------------------------------------------------------
# query サブコマンド
# ---------------------------------------------------------------------------

def cmd_query(args: argparse.Namespace) -> None:
    if args.question is None and args.similar_to is None:
        print(
            "エラー: question または --similar-to のいずれかを指定してください",
            file=sys.stderr,
        )
        sys.exit(1)
    if args.question is not None and args.similar_to is not None:
        print(
            "エラー: question と --similar-to は同時に指定できません",
            file=sys.stderr,
        )
        sys.exit(1)

    from config.settings import get_settings
    from embedder.embedding_service import EmbeddingService
    from graph.neo4j_client import Neo4jClient
    from query_engine.graph_traversal import GraphTraversal
    from query_engine.llm_reporter import LLMReporter
    from query_engine.semantic_search import MissingEmbeddingsError, SemanticSearch

    s = get_settings()
    embedding_service = EmbeddingService(
        api_key=s.llm_api_key,
        base_url=s.llm_base_url,
        model=s.embedding_model,
        batch_size=s.embedding_batch_size,
    )

    try:
        with Neo4jClient(s.neo4j_uri, s.neo4j_username, s.neo4j_password) as client:
            # 1. セマンティック検索 or ノード類似検索
            searcher = SemanticSearch(client, embedding_service)
            if args.similar_to is not None:
                try:
                    seed_results = searcher.find_similar_nodes(
                        args.similar_to, top_k=args.top_k,
                    )
                except ValueError as ve:
                    print(f"エラー: {ve}", file=sys.stderr)
                    sys.exit(1)
            else:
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
            if not args.no_llm and args.similar_to is None:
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

    except MissingEmbeddingsError as me:
        print(f"エラー: {me}", file=sys.stderr)
        sys.exit(3)
    except Exception as e:
        print(f"エラー: {e}", file=sys.stderr)
        sys.exit(1)

    if args.output_json:
        output = {
            "question": args.question,
            "similar_to": args.similar_to,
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
        header = "類似ノード" if args.similar_to is not None else "セマンティック検索ヒット"
        print(f"{header}: {len(seed_results)} 件")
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


# ---------------------------------------------------------------------------
# analyze サブコマンド
# ---------------------------------------------------------------------------

def cmd_analyze(args: argparse.Namespace) -> None:
    from pathlib import Path
    from analysis import cli as analyze_cli

    db_dir = Path(args.db_dir)
    tpl = Path(args.template)

    if args.analyze_sub == "init":
        scope = {"domains": args.scope_domain} if args.scope_domain else {}
        run_id = analyze_cli.cmd_init(db_dir=db_dir, template_path=tpl, scope=scope)
        print(run_id)
    elif args.analyze_sub == "status":
        analyze_cli.cmd_status(db_dir=db_dir, run_id=args.run_id)
    elif args.analyze_sub == "run":
        # Phase 1: orchestrator skill consumes dump-next-context;
        # this CLI path simply prints the next context payload.
        analyze_cli.cmd_dump_next_context(db_dir=db_dir, run_id=args.run_id, template_path=tpl)
    elif args.analyze_sub == "record":
        import json as _json
        payload = _json.loads(Path(args.payload).read_text(encoding="utf-8"))
        analyze_cli.cmd_record_section(
            db_dir=db_dir, run_id=args.run_id,
            section_id=payload["section_id"],
            content_md=payload["content_md"],
            summary_md=payload["summary_md"],
            evidences=payload.get("evidences", []),
            model=payload.get("model"),
            tokens_in=payload.get("tokens_in"),
            tokens_out=payload.get("tokens_out"),
        )
    elif args.analyze_sub == "report":
        path = analyze_cli.cmd_report(
            db_dir=db_dir, run_id=args.run_id, template_path=tpl,
            out_root=Path(args.out_root),
        )
        print(path)
    else:
        raise SystemExit(f"Unknown analyze subcommand: {args.analyze_sub}")


# ---------------------------------------------------------------------------
# バリデータ
# ---------------------------------------------------------------------------

_CLASS_NAME_RE = re.compile(
    r"^[A-Za-z_$][A-Za-z0-9_$]*(\.[A-Za-z_$][A-Za-z0-9_$]*)*$"
)


def _validate_class_name(value: str) -> str:
    if not _CLASS_NAME_RE.match(value):
        raise argparse.ArgumentTypeError(
            f"不正なクラス名形式: {value!r} "
            f"(完全修飾名を指定してください。例: com.example.Foo)"
        )
    return value


def _validate_entrypoints_file(value: str) -> str:
    p = Path(value)
    if not p.is_file():
        raise argparse.ArgumentTypeError(
            f"エントリーポイントファイルが見つかりません: {value}"
        )
    return str(p)


# ---------------------------------------------------------------------------
# パーサー定義
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="graphrag.py",
        description="Java GraphRAG CLI — ナレッジグラフの構築・検索ツール",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    subparsers = parser.add_subparsers(dest="command", metavar="サブコマンド")
    subparsers.required = True

    # --- setup ---
    subparsers.add_parser(
        "setup",
        help="Neo4j グラフスキーマ（インデックス・制約）を初期化する",
        description="Neo4j グラフスキーマ（インデックス・制約）を初期化します。初回のみ実行してください。",
    )

    # --- ingest ---
    p_ingest = subparsers.add_parser(
        "ingest",
        help="Javaソース・DDL・ドキュメントをグラフに取り込む",
        description="Javaプロジェクトのソースコード・DDL・ドキュメントをNeo4jグラフに取り込みます。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""例:
  python graphrag.py ingest --java-src ./src/main/java
  python graphrag.py ingest --java-src ./src/main/java --ddl-dir ./db/ddl
  python graphrag.py ingest --java-src ./src/main/java --ddl-dir ./db/ddl \\
      --doc docs/requirements.md --doc docs/design.md --schema MYAPP
  python graphrag.py ingest --java-src ./src/main/java \\
      --bytecode ./target/classes --soot-jar ./soot/CallGraphExporter.jar""",
    )
    p_ingest.add_argument("--out", metavar="DIR", required=True,
        help="解析結果の CSV 出力先ディレクトリ（必須）")
    p_ingest.add_argument("--java-src", metavar="DIR",
        help="Javaソースコードのルートディレクトリ（.javaファイルを再帰的に解析）")
    p_ingest.add_argument("--ddl-dir", metavar="DIR",
        help="DDLファイル（.sql）が格納されたディレクトリ")
    p_ingest.add_argument("--doc", metavar="FILE", action="append", dest="doc_files", default=[],
        help="取り込む設計書・仕様書ファイル（複数指定可）")
    p_ingest.add_argument("--doc-type", metavar="TYPE", default="design_doc",
        choices=["design_doc", "requirements", "wiki", "jira_ticket"],
        help="ドキュメント種別（デフォルト: design_doc）")
    p_ingest.add_argument("--schema", metavar="NAME",
        help="DBスキーマ名（テーブルIDのプレフィックスに使用）")
    p_ingest.add_argument("--bytecode", metavar="CLASSPATH",
        help="バイトコード（.class/.jar）のクラスパス（Soot使用時）")
    p_ingest.add_argument("--soot-jar", metavar="JAR",
        help="Soot CallGraph ExporterのJARファイルパス（Soot使用時）")
    p_ingest.add_argument(
        "--entrypoint", metavar="CLASS",
        action="append", dest="entrypoints", default=[],
        type=_validate_class_name,
        help="Soot解析のエントリーポイントクラス (完全修飾名、複数指定可)",
    )
    p_ingest.add_argument(
        "--entrypoints-file", metavar="FILE",
        dest="entrypoints_file", default=None,
        type=_validate_entrypoints_file,
        help="エントリーポイントクラスを1行1件で記載したファイル (# コメント/空行はスキップ)",
    )
    p_ingest.add_argument(
        "--cg-algorithm", metavar="ALGO",
        choices=["cha", "spark"],
        default="cha",
        help="Soot 呼び出しグラフ生成アルゴリズム (cha: 高速/軽量, spark: 精密/重)。デフォルト: cha",
    )

    # --- load ---
    p_load = subparsers.add_parser(
        "load",
        help="ingest が出力した CSV を Neo4j に投入する",
        description="ingest --out で生成された CSV を Bolt 経由で Neo4j に投入します。",
    )
    p_load.add_argument("export_dir", metavar="DIR",
        help="ingest --out で指定したディレクトリ")
    p_load.add_argument("--batch-size", type=int, default=1000, metavar="N",
        help="UNWIND バッチサイズ (デフォルト: 1000)")

    # --- embed ---
    p_embed = subparsers.add_parser(
        "embed",
        help="Neo4j 上の embedding 未設定ノードに Embedding を付与する",
        description="Neo4j 上のノードのうち embedding が未設定のものを走査し、"
                    "Embedding ベクトルを生成して書き戻します。",
    )
    p_embed.add_argument("--types", nargs="+", metavar="TYPE",
        choices=["Class", "Method", "Variable", "Table", "Column", "Document"],
        help="対象ノード種別（指定しない場合は全種別）")
    p_embed.add_argument("--reembed", action="store_true",
        help="既存の Embedding も再生成する（モデル変更時用）")

    # --- query ---
    p_query = subparsers.add_parser(
        "query",
        help="自然言語で影響調査クエリを実行する",
        description="自然言語でナレッジグラフに問い合わせ、影響調査レポートを生成します。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""例:
  python graphrag.py query "ユーザー認証に関係するメソッドはどれですか？"
  python graphrag.py query "注文処理の影響範囲を教えてください" --depth 4 --top-k 15
  python graphrag.py query "USER_MSTテーブルにアクセスする処理は？" --types Method Column
  python graphrag.py query "認証処理の呼び出し元は？" --no-llm
  python graphrag.py query "認証処理の仕様は？" --json
  python graphrag.py query --similar-to SHOP_MST --top-k 5
  python graphrag.py query --similar-to com.example.BranchService --no-llm""",
    )
    p_query.add_argument("question", nargs="?", default=None,
        help="調査したい内容を自然言語で入力してください "
             "(--similar-to と排他)")
    p_query.add_argument("--similar-to", metavar="NODE_ID",
        dest="similar_to", default=None,
        help="指定ノードに類似する同一ラベルのノードを検索します "
             "(question と排他、--types は無視)")
    p_query.add_argument("--depth", type=int, default=3, metavar="N",
        help="グラフ探索の深さ（デフォルト: 3）")
    p_query.add_argument("--top-k", type=int, default=10, metavar="N",
        help="セマンティック検索のヒット件数（デフォルト: 10）")
    p_query.add_argument("--types", nargs="+", metavar="TYPE",
        choices=["Method", "Document", "Column", "Variable", "Class", "Table"],
        help="検索対象のノード種別（指定しない場合は全種別）")
    p_query.add_argument("--no-llm", action="store_true",
        help="LLMレポート生成をスキップし、グラフ検索結果のみ表示する")
    p_query.add_argument("--json", action="store_true", dest="output_json",
        help="結果をJSON形式で出力する")

    # --- analyze ---
    p_an = subparsers.add_parser(
        "analyze",
        help="システム解析レポートを生成する",
        description="システム解析（プリスキャン・観点解析・レポート組立）を実行します。",
    )
    p_an.add_argument("--db-dir", default=".graphrag/analysis",
                      help="SQLiteファイルの出力先ディレクトリ (デフォルト: .graphrag/analysis)")
    p_an.add_argument("--template", default="config/report-template.yml",
                      help="レポートテンプレートYAMLのパス")

    an_sub = p_an.add_subparsers(dest="analyze_sub", metavar="サブコマンド")
    an_sub.required = True

    p_init = an_sub.add_parser("init", help="解析runを初期化（プリスキャン＋計画作成）")
    p_init.add_argument("--scope-domain", nargs="*", default=None,
                        help="解析対象のドメインを限定（複数指定可）")

    p_run = an_sub.add_parser("run", help="次の未完了観点のコンテキストを出力する")
    p_run.add_argument("run_id", help="analyze init で発行された run_id")

    p_stat = an_sub.add_parser("status", help="解析の進捗を表示する")
    p_stat.add_argument("run_id")

    p_rec = an_sub.add_parser(
        "record",
        help="観点解析結果を JSON ペイロードから登録する（オーケストレータ用）",
    )
    p_rec.add_argument("run_id")
    p_rec.add_argument("--payload", required=True,
                       help="section_id/content_md/summary_md/evidences を含む JSON ファイル")

    p_rep = an_sub.add_parser("report", help="レポートMarkdownを組み立てる")
    p_rep.add_argument("run_id")
    p_rep.add_argument("--out-root", default="reports",
                       help="レポート出力ディレクトリ (デフォルト: reports)")

    return parser


def _configure_logging() -> None:
    from config.settings import get_settings

    level_name = get_settings().log_level.upper()
    level = logging.getLevelNamesMapping().get(level_name, logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def main() -> None:
    _configure_logging()
    parser = build_parser()
    args = parser.parse_args()

    dispatch = {"setup": cmd_setup, "ingest": cmd_ingest,
                "load": cmd_load, "embed": cmd_embed,
                "query": cmd_query, "analyze": cmd_analyze}
    dispatch[args.command](args)


if __name__ == "__main__":
    main()
