# コンポーネント説明

## analyzers/ — 解析エンジン群

### `treesitter_analyzer.py`
Tree-sitterを使ってJavaソースコードをASTで解析し、クラス・メソッド・変数の構造情報を抽出する。JavaDocコメントや変数名もベクトル検索の対象として取得する。

### `soot_analyzer.py`
コンパイル済みバイトコードをSootで解析し、抽象クラス・インターフェース経由のポリモーフィズムを解決した実行時メソッド呼び出しグラフ（CALLSエッジ）を生成する。

### `ddl_analyzer.py`
sqlglotでSQL DDL（`CREATE TABLE`文）をパースし、テーブル・カラム情報（名前・型・論理名・コメント）を抽出する。

### `document_analyzer.py`
設計書・要件定義書・Jiraチケット等のテキストを意味的なチャンクに分割し、DocumentNodeとして処理する。

---

## graph/ — グラフDB操作

### `models.py`
グラフノード・エッジのPydanticデータモデル定義。`ClassNode`, `MethodNode`, `TableNode`, `ColumnNode`, `DocumentNode`, `DomainConceptNode`, `VariableNode`, `GraphEdge`。

### `neo4j_client.py`
Neo4jドライバーのラッパー。クエリ実行・書き込みのヘルパーメソッドを提供する。

### `graph_builder.py`
ノードとエッジをNeo4jにバッチupsertする。`MERGE/UNWIND`構文を使って冪等に書き込む。

### `schema_setup.py`
Neo4jの一意性制約とベクトルインデックスを初期化する（初回のみ実行）。

---

## embedder/ — Embeddingサービス

### `embedding_service.py`
OpenAI Embeddings APIのラッパー。テキストリストをバッチ処理でベクトル化し、レート制限に対応する。デフォルトモデル: `text-embedding-3-small`（1536次元）。

---

## pipeline/ — 取り込みパイプライン

### `ingestion_pipeline.py`
解析・Embedding・upsertを一連のETLとして実行するオーケストレーター。

実行順序:
1. Javaソース解析 (Tree-sitter) → Class / Method / Variable ノード
2. DDL解析 → Table / Column ノード
3. ドキュメント解析 → Document ノード
4. バイトコード解析 (Soot) → CALLS エッジ
5. Embedding生成 (OpenAI)
6. Neo4jへバッチupsert

---

## query_engine/ — クエリエンジン

### `semantic_search.py`
ユーザーの自然言語クエリをベクトル化し、Neo4jのベクトルインデックスで類似ノードを検索する。Method・Document・Column・Variable・Classの5種類を横断検索。

### `graph_traversal.py`
セマンティック検索で見つかったシードノードを起点にグラフを探索する。`CALLS`エッジを辿った影響ノードの特定、関連ドキュメントやDB操作テーブルの取得を行う。

### `llm_reporter.py`
グラフ探索結果をLLMへのプロンプトとして整形し、影響調査レポートを生成する（デフォルト: GPT-4o）。

---

## api/ — REST APIサーバー

### `main.py`
FastAPIアプリの初期化とルーター登録。Swagger UI: `http://localhost:8000/docs`

### `routes/query.py`
`POST /api/v1/query` — 自然言語クエリを受け取り、影響調査レポートをJSONで返す。

### `routes/graph.py`
グラフナビゲーション用エンドポイント（メソッド情報取得、影響範囲取得等）。

### `routes/pipeline.py`
取り込みパイプラインの実行制御エンドポイント。

---

## config/ — 設定管理

### `settings.py`
`.env`ファイルから設定を読み込むPydantic Settings。Neo4j接続情報・LLM APIキー・Embeddingモデル設定等を管理する。
