#!/usr/bin/env python
"""データ取り込みパイプライン実行スクリプト。

Javaソースコード、DDL、ドキュメントを解析してNeo4jナレッジグラフに取り込みます。

使い方:
    # Javaソースのみ取り込み
    python ingest.py --java-src ./src/main/java

    # DDLも一緒に取り込み
    python ingest.py --java-src ./src/main/java --ddl-dir ./db/ddl

    # ドキュメントも含めて全量取り込み
    python ingest.py --java-src ./src/main/java --ddl-dir ./db/ddl \\
        --doc docs/requirements.md --doc docs/design.md

    # DBスキーマ名を指定
    python ingest.py --java-src ./src/main/java --ddl-dir ./db/ddl --schema MYAPP

    # Soot（バイトコード解析）も使用する場合
    python ingest.py --java-src ./src/main/java \\
        --bytecode ./target/classes --soot-jar ./soot/CallGraphExporter.jar
"""

import argparse
import sys

from config.settings import get_settings
from embedder.embedding_service import EmbeddingService
from graph.graph_builder import GraphBuilder
from graph.neo4j_client import Neo4jClient
from pipeline.ingestion_pipeline import IngestionConfig, IngestionPipeline


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Javaプロジェクトのソースコード・DDL・ドキュメントをNeo4jグラフに取り込みます。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--java-src", metavar="DIR",
        help="Javaソースコードのルートディレクトリ（.javaファイルを再帰的に解析）",
    )
    parser.add_argument(
        "--ddl-dir", metavar="DIR",
        help="DDLファイル（.sql）が格納されたディレクトリ",
    )
    parser.add_argument(
        "--doc", metavar="FILE", action="append", dest="doc_files", default=[],
        help="取り込む設計書・仕様書ファイル（複数指定可）",
    )
    parser.add_argument(
        "--doc-type", metavar="TYPE", default="design_doc",
        choices=["design_doc", "requirements", "wiki", "jira_ticket"],
        help="ドキュメント種別（デフォルト: design_doc）",
    )
    parser.add_argument(
        "--schema", metavar="NAME",
        help="DBスキーマ名（テーブルIDのプレフィックスに使用）",
    )
    parser.add_argument(
        "--bytecode", metavar="CLASSPATH",
        help="バイトコード（.class/.jar）のクラスパス（Soot使用時）",
    )
    parser.add_argument(
        "--soot-jar", metavar="JAR",
        help="Soot CallGraph ExporterのJARファイルパス（Soot使用時）",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    if not any([args.java_src, args.ddl_dir, args.doc_files, args.bytecode]):
        print("エラー: 取り込む対象を少なくとも1つ指定してください。", file=sys.stderr)
        print("  --java-src, --ddl-dir, --doc, --bytecode のいずれかを指定してください。")
        sys.exit(1)

    s = get_settings()

    config = IngestionConfig(
        java_source_dir=args.java_src,
        ddl_dir=args.ddl_dir,
        document_paths=args.doc_files,
        doc_type=args.doc_type,
        schema_name=args.schema,
        bytecode_classpath=args.bytecode,
        soot_jar_path=args.soot_jar,
    )

    print("取り込みパイプラインを開始します...")
    if args.java_src:
        print(f"  Javaソース: {args.java_src}")
    if args.ddl_dir:
        print(f"  DDLディレクトリ: {args.ddl_dir}")
    if args.doc_files:
        print(f"  ドキュメント: {', '.join(args.doc_files)}")
    if args.bytecode:
        print(f"  バイトコード: {args.bytecode}")
    print()

    embedding_service = EmbeddingService(
        api_key=s.llm_api_key,
        base_url=s.llm_base_url,
        model=s.embedding_model,
        dimensions=s.embedding_dimensions,
        batch_size=s.embedding_batch_size,
    )

    try:
        with Neo4jClient(s.neo4j_uri, s.neo4j_username, s.neo4j_password) as client:
            builder = GraphBuilder(client)
            pipeline = IngestionPipeline(builder, embedding_service, config)
            summary = pipeline.run()
    except Exception as e:
        print(f"エラー: {e}", file=sys.stderr)
        sys.exit(1)

    print("取り込み完了:")
    print(f"  クラス     : {summary['classes']:>6}")
    print(f"  メソッド   : {summary['methods']:>6}")
    print(f"  テーブル   : {summary['tables']:>6}")
    print(f"  カラム     : {summary['columns']:>6}")
    print(f"  ドキュメント: {summary['documents']:>6}")
    print(f"  エッジ     : {summary['edges']:>6}")


if __name__ == "__main__":
    main()
