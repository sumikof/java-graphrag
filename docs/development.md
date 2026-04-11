# 開発ガイド

## 環境セットアップ

### 1. Python仮想環境の構築

```bash
python3 -m venv .venv
.venv/bin/pip install --upgrade pip setuptools wheel
.venv/bin/pip install neo4j pydantic pydantic-settings openai langchain \
    "tree-sitter>=0.21" tree-sitter-java sqlglot fastapi uvicorn httpx \
    pytest pytest-asyncio
```

### 2. Neo4jの起動

```bash
docker compose up -d
```

デフォルト: `bolt://localhost:7687`（Webコンソール: `http://localhost:7474`）

### 3. 環境変数の設定

`.env.example` をコピーして必要な値を設定する。

```bash
cp .env.example .env
# .envを編集してAPIキーとNeo4j接続情報を設定
```

| 変数 | 説明 |
|------|------|
| `NEO4J_URI` | Neo4j接続URI（デフォルト: `bolt://localhost:7687`） |
| `NEO4J_USERNAME` | Neo4jユーザー名 |
| `NEO4J_PASSWORD` | Neo4jパスワード |
| `LLM_API_KEY` | OpenAI（またはAzure/プライベート）APIキー |
| `LLM_BASE_URL` | LLM APIのベースURL |
| `EMBEDDING_MODEL` | Embeddingモデル名 |
| `EMBEDDING_DIMENSIONS` | Embeddingの次元数 |
| `EMBEDDING_BATCH_SIZE` | バッチサイズ |

## テストの実行

```bash
PYTHONPATH=. .venv/bin/python3 -m pytest tests/ -v
```

テストはすべて `tests/unit/` 以下にあり、各コンポーネントに対応した15のテストファイルで構成される。

## APIサーバーの起動

```bash
PYTHONPATH=. .venv/bin/python3 -m uvicorn api.main:app --reload
```

Swagger UI: `http://localhost:8000/docs`

## ディレクトリ構成

```
java-graphrag/
├── graphrag.py            # CLIエントリーポイント
├── config/                # 設定管理（Pydantic Settings）
├── analyzers/             # 解析エンジン（Tree-sitter / Soot / DDL / Document）
├── graph/                 # Neo4j操作（モデル / ビルダー / クライアント / スキーマ）
├── embedder/              # Embeddingサービス
├── pipeline/              # 取り込みパイプライン
├── query_engine/          # クエリエンジン（セマンティック検索 / グラフ探索 / LLMレポート）
├── api/                   # REST APIサーバー（FastAPI）
├── tests/unit/            # ユニットテスト
├── docs/                  # ドキュメント（本ディレクトリ）
├── docker-compose.yml     # Neo4j環境
├── .env.example           # 環境変数テンプレート
├── README.md              # 要件定義書
└── DESIGN.md              # 詳細設計書
```
