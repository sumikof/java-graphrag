# 大規模Javaプロジェクト向け 統合ナレッジグラフ（GraphRAG）構築プロジェクト 要件定義書
## 1. プロジェクト概要
長年にわたり開発・運用され、巨大かつ複雑化したエンタープライズJavaプロジェクトにおいて、ソースコード、実行時呼び出し関係、データベース定義、および各種仕様ドキュメントを統合したナレッジグラフを構築する。ベクトル検索とグラフ探索を組み合わせた「GraphRAG」システムを導入し、自然言語による高度な影響調査、仕様理解、およびシステム構造の刷新（API化・ドメイン分割・マイクロサービス化など）の意思決定を支援する強力な推論プラットフォームを確立する。
## 2. 目的と期待効果
 * **影響調査の自動化と網羅性の確保:** 従来の単純なテキスト検索（grep）を脱却し、意味的類似度（ベクトル）と確実なコードパス（呼び出しグラフ）の双方から、精度100%に近い影響範囲の特定を実現する。
 * **暗黙知の形式知化:** Jira等の課題チケット、要件定義書、基本設計書といった仕様情報と、実際の実装コード（Java）、テーブル定義を紐付け、システムのブラックボックス化と属人化を排除する。
 * **リアーキテクチャの加速:** コード間の依存関係やデータフローを可視化・分析可能にすることで、将来的なドメイン分割やモジュール境界の再設計を、安全かつ定量的な根拠に基づいて進めるための基盤とする。
## 3. 全体アーキテクチャと技術スタック
本システムは以下の技術スタックを用いて構築する。
 * **中核データベース:** Neo4j (Graph Database / Vector Store)
 * **オーケストレーション・取り込みパイプライン:** Python, LangChain / LlamaIndex
 * **解析エンジン:**
   * **AST解析 (静的構造):** Tree-sitter (Java)
   * **バイトコード解析 (動的呼び出し関係):** Soot (Call Graph生成)
   * **DB定義解析:** 汎用SQLパーサー (DDL解析)
 * **生成AI (LLM) / Embedding:** （プロジェクトのセキュリティ要件に準拠したセキュアなLLM API、またはローカル/プライベートクラウドモデル）
## 4. 対象データとパイプライン要件
### 4.1. ソースコード解析 (Tree-sitter)
 * **対象:** リポジトリ内のJavaソースコード全体
 * **要件:**
   * クラス、インターフェース、メソッド、変数の宣言をノードとして抽出する。
   * メソッド内の変数利用、If/Switch等の条件分岐内の識別子を抽出する。
   * JavaDocコメントや変数名をEmbedding（ベクトル化）し、意味検索の対象としてNeo4jに格納する。
### 4.2. 実行時呼び出しグラフ解析 (Soot)
 * **対象:** コンパイル済みのJavaバイトコード（.class, .jar）群
 * **要件:**
   * 抽象クラスやインターフェースを経由した多様性（ポリモーフィズム）を解決し、実際の実行時に想定されるメソッド呼び出し関係（Call Graph）を生成する。
   * 送信元と送信先の「完全修飾メソッドシグネチャ」をキーとして抽出し、Neo4j上のTree-sitter由来のメソッドノード間に CALLS エッジを構築する。
### 4.3. データベース定義解析
 * **対象:** システムが利用するテーブルのDDL（CREATE TABLE文）、またはマスタ定義情報
 * **要件:**
   * テーブル名、カラム名、物理名/論理名、データ型をノードとして抽出する。
   * カラムの論理名や付帯するコメントをベクトル化し、ソースコード上の変数名等と意味的にリンク可能な状態にする。
### 4.4. ドキュメント・課題管理情報
 * **対象:** システム要件定義書、詳細設計書、課題管理チケット（Jira等）、社内Wiki
 * **要件:**
   * ドキュメントのテキスト情報をチャンク（意味的な塊）に分割し、LLMを用いてベクトル化する。
   * チケット番号や設計書のIDが含まれるGitのコミットログやプルリクエストの情報を解析し、ドキュメントノードとソースコードノードを IMPLEMENTS または DESCRIBES エッジで結合する。
## 5. ナレッジグラフ データモデル設計（Graph Schema）
### 主要ノード (Nodes)
 * Document (課題チケット, 設計書, 仕様書)
 * Table, Column (DB定義)
 * Class, Interface, Method, Variable (ソースコード構造)
 * DomainConcept (システム内で定義される正規化されたドメイン概念)
### 主要エッジ (Relationships)
 * [Method] -[:CALLS]-> [Method] (Soot由来の動的呼び出し)
 * [Method] -[:READS / WRITES]-> [Table/Column] (DB操作)
 * [Class] -[:DECLARES]-> [Method] (Tree-sitter由来の静的構造)
 * [Document] -[:IMPLEMENTS]-> [Method / Class] (仕様と実装の紐付け)
 * [Variable / Column] -[:MAPS_TO]-> [DomainConcept] (表記ゆれ・同義語の吸収)
## 6. GraphRAG機能要件
 1. **セマンティック検索機能:** 開発者の自然言語による質問（例: 「特定の仕様変更に関連する既存機能はどこか」）をベクトル化し、Neo4j内の関連するドキュメント、カラム、変数を特定する機能。
 2. **グラフ探索機能 (Traversals):** 特定したノードを起点に、Sootが生成した CALLS エッジ等を階層的に辿り、影響を受ける全コンポーネント（呼び出し元のAPIやバッチ処理など）を網羅的に収集する機能。
 3. **LLM統合・レポート生成:** 収集したグラフ構造（コンポーネントの依存関係）と周辺ドキュメントのテキスト情報をLLMにプロンプトとして渡し、人間が理解しやすい影響調査レポートや、修正すべきコード箇所のガイドを生成する機能。
## 7. 非機能要件・運用要件
 * **更新サイクル:**
   * コード解析およびDB定義解析（Soot/Tree-sitter/DDL）は、CI/CDパイプラインに組み込み、定期ビルド時またはメインブランチへのマージ時に自動更新（差分更新、または全量再構築）を行うこと。
 * **セキュリティとガバナンス:**
   * 本番環境の実際のデータ（レコード）はグラフに取り込まず、あくまで「構造（スキーマ）」と「メタデータ（名前・ドキュメント）」のみを対象とする。
   * LLMへのプロンプト送信においては、入力データが外部サービスの学習用途に利用されない契約（オプトアウト）が保証された環境を利用すること。

---

## 8. 使い方

### 8.1 前提条件

| ツール | バージョン | 用途 |
|---|---|---|
| Python | 3.11 以上 | パイプライン・APIサーバ |
| Docker / Docker Compose | 最新版 | Neo4j 起動 |
| Java / JDK | 11 以上 | Soot によるバイトコード解析（任意） |
| OpenAI API キー | - | Embedding・LLM レポート生成 |

---

### 8.2 インストール

**1. リポジトリをクローン**

```bash
git clone https://github.com/sumikof/java-graphrag.git
cd java-graphrag
```

**2. Python 仮想環境を作成して依存パッケージをインストール**

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e .
```

> `pyproject.toml` に全依存関係が定義されています。

**3. 環境変数ファイルを作成**

```bash
cp .env.example .env
```

`.env` を開き、以下の値を設定します。

```dotenv
NEO4J_URI=bolt://localhost:7687
NEO4J_USERNAME=neo4j
NEO4J_PASSWORD=your-neo4j-password   # 任意のパスワードに変更

LLM_API_KEY=sk-...                   # OpenAI API キー（またはプライベートLLMのキー）
LLM_BASE_URL=https://api.openai.com/v1
EMBEDDING_MODEL=text-embedding-3-small
EMBEDDING_DIMENSIONS=1536
EMBEDDING_BATCH_SIZE=100
```

> セキュリティ要件に応じて `LLM_BASE_URL` を Azure OpenAI やプライベートクラウドのエンドポイントに変更してください。

---

### 8.3 Neo4j の起動とスキーマ初期化

**1. Neo4j を Docker で起動**

```bash
NEO4J_PASSWORD=your-neo4j-password docker compose up -d
```

起動確認（ヘルスチェックが `healthy` になるまで待機）：

```bash
docker compose ps
```

ブラウザで `http://localhost:7474` を開き、ユーザー `neo4j` / 設定したパスワードでログインできることを確認します。

**2. グラフスキーマ（インデックス・制約）を初期化**

```bash
python - <<'EOF'
from config.settings import get_settings
from graph.neo4j_client import Neo4jClient
from graph.schema_setup import setup_schema

s = get_settings()
with Neo4jClient(s.neo4j_uri, s.neo4j_username, s.neo4j_password) as client:
    setup_schema(client._driver, embedding_dimensions=s.embedding_dimensions)
print("スキーマ初期化完了")
EOF
```

> 初回のみ実行が必要です。`IF NOT EXISTS` を使用しているため、再実行しても安全です。

---

### 8.4 データの取り込み（IngestionPipeline）

解析対象のデータを Neo4j ナレッジグラフに取り込みます。

```python
# ingest.py（プロジェクトルートに作成）
from config.settings import get_settings
from embedder.embedding_service import EmbeddingService
from graph.neo4j_client import Neo4jClient
from graph.graph_builder import GraphBuilder
from pipeline.ingestion_pipeline import IngestionPipeline, IngestionConfig

s = get_settings()

config = IngestionConfig(
    java_source_dir="path/to/your/java/src",   # Java ソースのルートディレクトリ
    ddl_dir="path/to/your/ddl",                # DDL（.sql）ファイルのディレクトリ
    document_paths=[                            # 設計書・仕様書（テキスト形式）
        "docs/requirements.md",
        "docs/design.md",
    ],
    # bytecode_classpath="path/to/target",      # Soot を使う場合
    # soot_jar_path="soot/CallGraphExporter.jar",
    schema_name="MYAPP",                        # DB スキーマ名（省略可）
    doc_type="design_doc",
)

embedding_service = EmbeddingService(
    api_key=s.llm_api_key,
    base_url=s.llm_base_url,
    model=s.embedding_model,
    dimensions=s.embedding_dimensions,
    batch_size=s.embedding_batch_size,
)

with Neo4jClient(s.neo4j_uri, s.neo4j_username, s.neo4j_password) as client:
    builder = GraphBuilder(client)
    pipeline = IngestionPipeline(builder, embedding_service, config)
    summary = pipeline.run()

print("取り込み完了:", summary)
# 例: {'classes': 312, 'methods': 1840, 'tables': 45, 'columns': 380, 'documents': 92, 'edges': 4210}
```

実行：

```bash
python ingest.py
```

**取り込まれるデータ:**

| データ種別 | 解析エンジン | グラフノード |
|---|---|---|
| Java ソースコード | Tree-sitter | Class / Method / Variable |
| DDL（CREATE TABLE） | sqlglot | Table / Column |
| 設計書・仕様書 | テキストチャンク化 | Document |
| バイトコード（.class/.jar） | Soot（任意） | CALLS エッジ |

---

### 8.5 API サーバの起動

```bash
uvicorn api.main:app --reload --host 0.0.0.0 --port 8000
```

起動確認：

```bash
curl http://localhost:8000/api/v1/health
# {"status":"ok"}
```

Swagger UI でエンドポイント一覧を確認できます：  
`http://localhost:8000/docs`

---

### 8.6 調査・クエリの実行

#### 自然言語による影響調査

`POST /api/v1/query` に質問を送ると、セマンティック検索＋グラフ探索＋LLMレポートの結果が返ります。

```bash
curl -s -X POST http://localhost:8000/api/v1/query \
  -H "Content-Type: application/json" \
  -d '{
    "question": "ユーザー認証に関係するメソッドと、それを呼び出している上位の処理は何ですか？",
    "options": {
      "traversal_depth": 3,
      "top_k": 10
    }
  }' | jq .
```

**レスポンス例:**

```json
{
  "report": "ユーザー認証に関係する主なメソッドは以下の通りです...\n\n【影響範囲】\n- com.example.api.LoginController#login()\n- com.example.filter.AuthFilter#doFilter()\n...",
  "seed_nodes": [
    {"node_id": "com.example.auth.AuthService#authenticate(String,String)", "node_type": "Method", "score": 0.92}
  ],
  "impacted_nodes": [...],
  "related_documents": [...]
}
```

#### メソッドの影響範囲を取得

```bash
curl "http://localhost:8000/api/v1/graph/method/com.example.auth.AuthService%23authenticate(String,String)/impact?depth=3"
```

#### Neo4j ブラウザで直接グラフを確認

`http://localhost:7474` にアクセスし、以下の Cypher クエリを実行するとグラフを視覚的に確認できます。

```cypher
-- 特定クラスとその呼び出し関係を表示
MATCH (c:Class {name: "UserService"})-[:DECLARES]->(m:Method)
OPTIONAL MATCH (m)-[:CALLS]->(callee:Method)
RETURN c, m, callee LIMIT 50
```

```cypher
-- テーブルにアクセスするメソッドを検索
MATCH (m:Method)-[:READS|WRITES]->(t:Table {physical_name: "USER_MST"})
RETURN m, t
```

```cypher
-- ドキュメントと実装の紐付けを確認
MATCH (d:Document)-[:IMPLEMENTS|DESCRIBES]->(node)
RETURN d.title, labels(node), node.id LIMIT 20
```

---

### 8.7 テストの実行

```bash
pytest tests/unit/ -v
```

235 件のユニットテストが通過することを確認してください。

