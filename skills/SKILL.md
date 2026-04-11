---
name: java-graphrag-db
description: >
  Java GraphRAG ナレッジグラフデータベース（Neo4j）の利用スキル。
  Javaソースコード・DDL・設計書を取り込んで構築されたグラフDBを使って
  コード影響調査・依存関係分析・テーブルアクセス解析などを行う際に使用する。
  使用場面: (1) グラフDBへの接続・クエリ実行、(2) セマンティック検索、
  (3) グラフ探索（呼び出し関係・テーブルアクセス）、(4) REST API経由での利用。
---

# Java GraphRAG DB 利用ガイド

## データベース概要

Neo4j グラフDB + ベクターインデックスで構成。Javaプロジェクトの
ソースコード・DDL・設計書から構築した統合ナレッジグラフ。

**接続情報（環境変数 / `.env`）:**
```
NEO4J_URI=bolt://localhost:7687
NEO4J_USERNAME=neo4j
NEO4J_PASSWORD=password
LLM_API_KEY=<OpenAI APIキー>
EMBEDDING_MODEL=text-embedding-3-small
EMBEDDING_DIMENSIONS=1536
```

## ノードラベルとプロパティ

詳細スキーマは [references/schema.md](references/schema.md) を参照。

| ラベル | 主な用途 |
|--------|----------|
| `Class` | Javaクラス・インターフェース・抽象クラス・enum |
| `Method` | Javaメソッド（シグネチャ・Javadoc含む） |
| `Variable` | フィールド・ローカル変数・パラメータ |
| `Table` | DBテーブル（物理名・論理名） |
| `Column` | DBカラム（型・NULL可否） |
| `Document` | 設計書・Jira・Wiki（チャンク単位） |
| `DomainConcept` | ドメイン概念・用語 |

## エッジ（リレーション）種別

| エッジ | 意味 | 例 |
|--------|------|----|
| `CALLS` | メソッド呼び出し | Method → Method |
| `DECLARES` | クラスがメソッド/変数を宣言 | Class → Method/Variable |
| `READS` | メソッドがテーブル/カラムを参照 | Method → Table/Column |
| `WRITES` | メソッドがテーブル/カラムに書き込み | Method → Table/Column |
| `IMPLEMENTS` | 実装・継承関係、または文書がノードを実装 | Class → Class, Document → Method |
| `DESCRIBES` | ドキュメントがノードを説明 | Document → Method/Class |
| `MAPS_TO` | コードとDB間のマッピング | Class → Table |

## 検索方法の選択

```
質問の種類                          → 推奨アプローチ
───────────────────────────────────────────────────────────
「〜に関係するメソッド/クラスは？」  → セマンティック検索
「このメソッドの呼び出し元は？」     → グラフ探索 INCOMING
「このメソッドが呼ぶ処理は？」       → グラフ探索 OUTGOING
「〜テーブルにアクセスする処理は？」  → Cypher直接クエリ or セマンティック検索
「この仕様はどこに実装されている？」  → セマンティック検索 (Document + Method)
```

## Python API 利用パターン

### 接続

```python
from config.settings import get_settings
from graph.neo4j_client import Neo4jClient

s = get_settings()
client = Neo4jClient(s.neo4j_uri, s.neo4j_username, s.neo4j_password)
```

### セマンティック検索

```python
from embedder.embedding_service import EmbeddingService
from query_engine.semantic_search import SemanticSearch

embedding_service = EmbeddingService(
    api_key=s.llm_api_key, base_url=s.llm_base_url,
    model=s.embedding_model, dimensions=s.embedding_dimensions,
    batch_size=s.embedding_batch_size,
)
searcher = SemanticSearch(client, embedding_service)

# 全ノード種別を検索
results = searcher.search("ユーザー認証処理", top_k=10)

# 特定種別のみ検索
results = searcher.search("注文テーブル", node_types=["Column", "Method"], top_k=5)
# SearchResult: node_id, node_type, score, properties
```

### グラフ探索

```python
from query_engine.graph_traversal import GraphTraversal

traversal = GraphTraversal(client)

# 呼び出し元を辿る (depth=3 まで)
result = traversal.traverse_calls(
    ["method::com.example.AuthService.login"], direction="INCOMING", depth=3
)

# 呼び出し先を辿る
result = traversal.traverse_calls(
    ["method::com.example.OrderService.create"], direction="OUTGOING", depth=2
)

# 関連ドキュメントとテーブルを取得
docs = traversal.get_related_documents(node_ids)
tables = traversal.get_related_tables(method_ids)
```

### Cypher 直接クエリ

```python
rows = client.run_query(
    "MATCH (m:Method)-[:READS|WRITES]->(t:Table) WHERE t.physical_name = $name RETURN m",
    {"name": "USER_MST"}
)
```

よく使うCypherパターンは [references/cypher_patterns.md](references/cypher_patterns.md) を参照。

## CLI 利用

```bash
# セマンティック検索 + LLMレポート
PYTHONPATH=. .venv/bin/python3 graphrag.py query "認証処理の影響範囲は？"

# ノード種別を絞って検索
PYTHONPATH=. .venv/bin/python3 graphrag.py query "USER_MSTへのアクセス" \
  --types Method Column --depth 4 --top-k 15

# LLMなしでグラフ検索結果のみ取得
PYTHONPATH=. .venv/bin/python3 graphrag.py query "注文処理" --no-llm

# JSON出力
PYTHONPATH=. .venv/bin/python3 graphrag.py query "設計書の仕様" --json
```

## REST API 利用

```bash
# サーバー起動
PYTHONPATH=. .venv/bin/uvicorn api.main:app --reload --port 8000

# クエリ実行
curl -X POST http://localhost:8000/api/v1/query \
  -H "Content-Type: application/json" \
  -d '{"question": "注文処理に関係するメソッドは？", "options": {}}'
```

エンドポイント詳細は [references/api_reference.md](references/api_reference.md) を参照。

## ノードID体系

ノードIDは `{ラベル_小文字}::{修飾名}` の形式:

- Class: `class::com.example.service.OrderService`
- Method: `method::com.example.service.OrderService.createOrder(Order)`
- Table: `table::{schema}.ORDER_MST` または `table::ORDER_MST`
- Column: `column::{schema}.ORDER_MST.ORDER_ID`
- Document: `doc::{source_id}::chunk_{index}`

## ベクターインデックス一覧

| インデックス名 | 対象 |
|----------------|------|
| `vector_method_embedding` | Method.embedding |
| `vector_document_embedding` | Document.embedding |
| `vector_column_embedding` | Column.embedding |
| `vector_variable_embedding` | Variable.embedding |
| `vector_class_embedding` | Class.embedding |

次元数: 1536（text-embedding-3-small デフォルト）、コサイン類似度。
