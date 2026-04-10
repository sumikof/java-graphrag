#!/usr/bin/env python
"""Neo4j グラフスキーマ（インデックス・制約）の初期化スクリプト。

使い方:
    python setup_schema.py

.env ファイルまたは環境変数から接続先を読み込みます。
"""

import sys

from config.settings import get_settings
from graph.neo4j_client import Neo4jClient
from graph.schema_setup import setup_schema


def main() -> None:
    s = get_settings()
    print(f"Neo4j に接続中: {s.neo4j_uri}")
    try:
        with Neo4jClient(s.neo4j_uri, s.neo4j_username, s.neo4j_password) as client:
            setup_schema(client._driver, embedding_dimensions=s.embedding_dimensions)
        print("スキーマ初期化完了")
    except Exception as e:
        print(f"エラー: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
