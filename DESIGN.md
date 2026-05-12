# 大規模Javaプロジェクト向け 統合ナレッジグラフ（GraphRAG）システム 設計書

**バージョン:** 1.0  
**作成日:** 2026-04-10  
**対象要件:** 要件定義書（README.md）

---

## 目次

1. [システムアーキテクチャ概要](#1-システムアーキテクチャ概要)
2. [コンポーネント設計](#2-コンポーネント設計)
3. [データモデル詳細設計](#3-データモデル詳細設計)
4. [パイプライン設計](#4-パイプライン設計)
5. [GraphRAG クエリエンジン設計](#5-graphrag-クエリエンジン設計)
6. [API設計](#6-api設計)
7. [CI/CD統合設計](#7-cicd統合設計)
8. [セキュリティ設計](#8-セキュリティ設計)
9. [ディレクトリ構成](#9-ディレクトリ構成)
10. [実装フェーズ計画](#10-実装フェーズ計画)

---

## 1. システムアーキテクチャ概要

### 1.1 全体アーキテクチャ図

```
┌─────────────────────────────────────────────────────────────────────┐
│                         入力データソース                              │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌───────────────────────┐  │
│  │ Javaソース│ │バイトコード│ │ DDL/SQL  │ │ Jira / Wiki / 設計書  │  │
│  │ (.java)  │ │(.class/  │ │          │ │                       │  │
│  │          │ │  .jar)   │ │          │ │                       │  │
│  └────┬─────┘ └────┬─────┘ └────┬─────┘ └──────────┬────────────┘  │
└───────┼─────────────┼────────────┼─────────────────┼───────────────┘
        │             │            │                  │
        ▼             ▼            ▼                  ▼
┌─────────────────────────────────────────────────────────────────────┐
│                      解析・取り込みパイプライン (Python)               │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌───────────────────────┐  │
│  │Tree-sitter│ │  Soot    │ │ SQLパーサ │ │  LLM Embedder         │  │
│  │ 解析器    │ │ 解析器   │ │          │ │  (LangChain)          │  │
│  └────┬─────┘ └────┬─────┘ └────┬─────┘ └──────────┬────────────┘  │
│       └─────────────┴────────────┴──────────────────┘               │
│                              │                                       │
│                    ┌─────────▼──────────┐                           │
│                    │  GraphBuilder       │                           │
│                    │  (ノード/エッジ生成) │                           │
│                    └─────────┬──────────┘                           │
└──────────────────────────────┼──────────────────────────────────────┘
                               │
                               ▼
┌─────────────────────────────────────────────────────────────────────┐
│                    Neo4j (Graph DB + Vector Store)                   │
│                                                                     │
│   Nodes: Class, Method, Variable, Table, Column, Document,          │
│           DomainConcept                                              │
│   Edges: CALLS, READS, WRITES, DECLARES, IMPLEMENTS, MAPS_TO        │
│   Vector Index: embedding プロパティ (1536次元 or モデル依存)         │
└──────────────────────────────┬──────────────────────────────────────┘
                               │
                               ▼
┌─────────────────────────────────────────────────────────────────────┐
│                    GraphRAG クエリエンジン (Python / FastAPI)          │
│                                                                     │
│   1. 自然言語 → ベクトル化 → セマンティック検索 (Vector Search)       │
│   2. ヒットノードからグラフ探索 (Cypher Traversal)                    │
│   3. コンテキスト収集 → LLM プロンプト生成 → レポート出力             │
└──────────────────────────────┬──────────────────────────────────────┘
                               │
                               ▼
                    ┌──────────────────┐
                    │  REST API / CLI  │
                    │   (開発者向け)    │
                    └──────────────────┘
```

### 1.2 技術スタック詳細

| レイヤー | 技術 | バージョン目安 | 役割 |
|---|---|---|---|
| グラフDB | Neo4j | 5.x (Enterprise 推奨) | グラフストア・ベクターインデックス |
| 静的解析 | tree-sitter + tree-sitter-java | latest | JavaソースのAST解析 |
| 動的解析 | Soot / Soot-infoflow | 4.x | バイトコードCallGraph生成 |
| SQLパーサ | sqlglot | latest | DDL解析 |
| オーケストレーション | Python 3.11+ | - | パイプライン制御 |
| LLM連携 | LangChain / LlamaIndex | latest | Embedding・RAGチェーン |
| Embedding | プロジェクト選定モデル | - | ベクトル化（OpenAI / ローカルLLM等） |
| APIサーバ | FastAPI | latest | クエリAPI提供 |
| 設定管理 | Pydantic Settings | v2 | 環境変数管理 |
| コンテナ | Docker / Docker Compose | - | 開発・本番環境 |

---

## 2. コンポーネント設計

### 2.1 コンポーネント一覧

```
java-graphrag/
├── analyzers/               # 各種解析エンジン
│   ├── treesitter_analyzer  # Tree-sitter AST解析
│   ├── soot_analyzer        # Soot CallGraph解析
│   ├── ddl_analyzer         # DDL解析
│   └── document_analyzer    # ドキュメント解析
├── graph/                   # Neo4jグラフ操作
│   ├── graph_builder        # ノード/エッジ生成
│   ├── schema               # データモデル定義
│   └── neo4j_client         # DB接続クライアント
├── embedder/                # ベクトル化
│   └── embedding_service    # Embedding生成・管理
├── pipeline/                # パイプライン制御
│   ├── ingestion_pipeline   # 取り込みパイプライン
│   └── update_pipeline      # 差分更新パイプライン
├── query_engine/            # GraphRAGクエリ
│   ├── semantic_search      # ベクトル検索
│   ├── graph_traversal      # グラフ探索
│   └── llm_reporter         # LLMレポート生成
└── api/                     # FastAPI エンドポイント
    └── routes/
```

### 2.2 各コンポーネントの責務

#### 2.2.1 TreeSitterAnalyzer

**入力:** Javaソースファイル（.java）  
**出力:** 抽出されたノードリスト（Class / Method / Variable）

```python
class TreeSitterAnalyzer:
    def analyze_file(self, file_path: str) -> AnalysisResult:
        """1ファイルのAST解析。ノード情報とEmbedding対象テキストを返す"""
    
    def extract_classes(self, tree) -> list[ClassNode]
    def extract_methods(self, tree) -> list[MethodNode]
    def extract_variables(self, tree) -> list[VariableNode]
    def extract_javadoc(self, tree) -> dict[str, str]  # method/class -> javadoc text
```

**抽出対象:**
- クラス宣言: 完全修飾名、アノテーション、implements/extends
- メソッド宣言: シグネチャ、引数型、戻り値型、JavaDoc
- フィールド変数: 名前、型、修飾子
- メソッド内ローカル変数: 名前、型（Embedding対象）
- If/Switch 条件内の識別子参照

#### 2.2.2 SootAnalyzer

**入力:** コンパイル済みバイトコード（.class / .jar）  
**出力:** `(呼び出し元メソッドシグネチャ, 呼び出し先メソッドシグネチャ)` のペアリスト

```python
class SootAnalyzer:
    """Sootをサブプロセスまたはpyjnius経由で呼び出し、
       CallGraphをJSONまたはCSVとして受け取る"""
    
    def generate_call_graph(self, classpath: str) -> list[CallEdge]:
        """Sootを実行してCallGraphを生成し、CALLS エッジのリストを返す"""
    
    def resolve_polymorphism(self, ...) -> list[CallEdge]:
        """仮想ディスパッチ・インターフェース実装を解決済みのエッジのみ返す"""
```

**Soot実行戦略:**
- SootをJARとして実行し、結果をJSONで出力するJavaラッパーを用意する
- Pythonからは `subprocess` で呼び出し、結果を読み込む
- CallGraph生成アルゴリズム: CHA（Class Hierarchy Analysis）またはSPARK（推奨）

#### 2.2.3 DDLAnalyzer

**入力:** DDLファイル（CREATE TABLE文）  
**出力:** Table / Column ノードリスト

```python
class DDLAnalyzer:
    def analyze(self, ddl_text: str) -> list[TableNode]:
        """sqlglotでDDLをパースし、テーブル・カラム情報を抽出する"""
    
    def extract_columns(self, table_stmt) -> list[ColumnNode]:
        """カラム名、データ型、コメント、NOT NULL制約などを抽出"""
```

#### 2.2.4 DocumentAnalyzer

**入力:** テキストドキュメント（Markdown, HTML, Jira JSON等）  
**出力:** Document ノードリスト（チャンク済み）

```python
class DocumentAnalyzer:
    def analyze(self, doc: Document) -> list[DocumentChunk]:
        """テキストを意味的チャンクに分割（LangChain TextSplitter使用）"""
    
    def link_to_code(self, chunk: DocumentChunk, git_log: list[CommitLog]) -> list[LinkHint]:
        """チケット番号・クラス名パターンからコードノードへのリンク候補を返す"""
```

#### 2.2.5 GraphBuilder

**入力:** 各Analyzerの出力ノード・エッジリスト  
**出力:** Neo4jへの書き込み

```python
class GraphBuilder:
    def upsert_node(self, node: GraphNode) -> None
    def upsert_edge(self, edge: GraphEdge) -> None
    def batch_upsert(self, nodes: list, edges: list) -> None
    def create_vector_index(self) -> None  # 初回セットアップ時
```

#### 2.2.6 EmbeddingService

```python
class EmbeddingService:
    def embed_text(self, text: str) -> list[float]
    def embed_batch(self, texts: list[str]) -> list[list[float]]
```

- LLMプロバイダはDI（依存性注入）で差し替え可能に設計
- OpenAI API / Azure OpenAI / ローカルモデル（Ollama等）に対応

---

## 3. データモデル詳細設計

### 3.1 ノード定義

#### Class / Interface

```cypher
(:Class {
  id: String,              // "com.example.service.UserService"
  name: String,            // "UserService"
  qualified_name: String,  // "com.example.service.UserService"
  type: String,            // "class" | "interface" | "abstract_class" | "enum"
  file_path: String,       // リポジトリ相対パス
  package: String,         // "com.example.service"
  annotations: [String],   // ["@Service", "@Transactional"]
  implements: [String],    // インターフェース完全修飾名リスト
  extends: String,         // 親クラス完全修飾名
  embedding: [Float],      // クラス名+JavaDocのEmbedding
  source_hash: String,     // ファイルハッシュ（差分更新用）
  updated_at: DateTime
})
```

#### Method

```cypher
(:Method {
  id: String,              // "com.example.service.UserService#findById(Long)"
  name: String,            // "findById"
  qualified_name: String,  // "com.example.service.UserService#findById"
  signature: String,       // "findById(Long):User"
  return_type: String,     // "com.example.model.User"
  parameters: [String],    // ["Long id"]
  annotations: [String],   // ["@Override", "@Transactional"]
  javadoc: String,         // JavaDocテキスト
  embedding: [Float],      // メソッド名+JavaDoc+引数名のEmbedding
  line_start: Integer,
  line_end: Integer,
  updated_at: DateTime
})
```

#### Variable

```cypher
(:Variable {
  id: String,              // "com.example.service.UserService#findById#userId"
  name: String,            // "userId"
  type: String,            // "Long"
  scope: String,           // "field" | "local" | "parameter"
  embedding: [Float],      // 変数名のEmbedding
  updated_at: DateTime
})
```

#### Table

```cypher
(:Table {
  id: String,              // "DB_NAME.TABLE_NAME" or "TABLE_NAME"
  physical_name: String,   // "USER_MST"
  logical_name: String,    // "ユーザーマスタ"
  schema: String,
  comment: String,
  embedding: [Float],      // テーブル論理名+コメントのEmbedding
  updated_at: DateTime
})
```

#### Column

```cypher
(:Column {
  id: String,              // "TABLE_NAME.COLUMN_NAME"
  physical_name: String,   // "USER_ID"
  logical_name: String,    // "ユーザーID"
  data_type: String,       // "VARCHAR(100)"
  nullable: Boolean,
  comment: String,
  embedding: [Float],      // カラム論理名+コメントのEmbedding
  updated_at: DateTime
})
```

#### Document

```cypher
(:Document {
  id: String,              // "JIRA-1234" or "doc-design-001-chunk-3"
  source_id: String,       // 元ドキュメントのID
  title: String,
  content: String,         // チャンクテキスト
  doc_type: String,        // "jira_ticket" | "design_doc" | "wiki" | "requirements"
  url: String,
  chunk_index: Integer,    // チャンク番号
  embedding: [Float],      // コンテキストEmbedding
  updated_at: DateTime
})
```

#### DomainConcept

```cypher
(:DomainConcept {
  id: String,              // "concept-user-account"
  name: String,            // "ユーザーアカウント"
  aliases: [String],       // ["USER", "user_id", "userId", "ユーザーID"]
  description: String,
  embedding: [Float],
  updated_at: DateTime
})
```

### 3.2 エッジ定義

| エッジ | 始点 | 終点 | プロパティ | 説明 |
|---|---|---|---|---|
| `DECLARES` | Class | Method / Variable | `updated_at` | 静的宣言関係（Tree-sitter由来） |
| `CALLS` | Method | Method | `call_type`, `line_number`, `updated_at` | 動的呼び出し関係（Soot由来） |
| `READS` | Method | Table / Column | `operation`, `updated_at` | SELECT操作 |
| `WRITES` | Method | Table / Column | `operation`, `updated_at` | INSERT/UPDATE/DELETE操作 |
| `CONTAINS` | Table | Column | `updated_at` | テーブルとカラムの包含関係 |
| `IMPLEMENTS` | Document | Method / Class | `confidence`, `updated_at` | 仕様と実装の紐付け |
| `DESCRIBES` | Document | Class / Method / Table | `confidence`, `updated_at` | ドキュメントが対象を説明 |
| `MAPS_TO` | Variable / Column | DomainConcept | `similarity_score`, `updated_at` | ドメイン概念へのマッピング |
| `EXTENDS` | Class | Class | `updated_at` | 継承関係 |
| `IMPLEMENTS_INTERFACE` | Class | Class(Interface) | `updated_at` | インターフェース実装 |

### 3.3 Neo4j インデックス定義

```cypher
-- ノード検索用ユニークインデックス
CREATE CONSTRAINT class_id_unique ON (c:Class) ASSERT c.id IS UNIQUE;
CREATE CONSTRAINT method_id_unique ON (m:Method) ASSERT m.id IS UNIQUE;
CREATE CONSTRAINT table_id_unique ON (t:Table) ASSERT t.id IS UNIQUE;
CREATE CONSTRAINT column_id_unique ON (c:Column) ASSERT c.id IS UNIQUE;
CREATE CONSTRAINT document_id_unique ON (d:Document) ASSERT d.id IS UNIQUE;

-- ベクターインデックス（Neo4j 5.x Vector Search）
CREATE VECTOR INDEX method_embedding_idx
FOR (m:Method) ON (m.embedding)
OPTIONS {indexConfig: {`vector.dimensions`: 1536, `vector.similarity_function`: 'cosine'}};

CREATE VECTOR INDEX column_embedding_idx
FOR (c:Column) ON (c.embedding)
OPTIONS {indexConfig: {`vector.dimensions`: 1536, `vector.similarity_function`: 'cosine'}};

CREATE VECTOR INDEX document_embedding_idx
FOR (d:Document) ON (d.embedding)
OPTIONS {indexConfig: {`vector.dimensions`: 1536, `vector.similarity_function`: 'cosine'}};

-- テキスト検索用インデックス
CREATE INDEX class_name_idx FOR (c:Class) ON (c.name);
CREATE INDEX method_name_idx FOR (m:Method) ON (m.name);
CREATE INDEX table_physical_name_idx FOR (t:Table) ON (t.physical_name);
```

---

## 4. パイプライン設計

### 4.1 全量取り込みパイプライン

```
[入力] Javaリポジトリ / バイトコード / DDL / ドキュメント
   │
   ├──[Step 1] ファイル収集 & ハッシュ計算
   │
   ├──[Step 2] 並列解析
   │   ├── TreeSitterAnalyzer  (Java ソース → ノード群)
   │   ├── SootAnalyzer        (バイトコード → CALLS エッジ群)
   │   ├── DDLAnalyzer         (DDL → Table/Column ノード群)
   │   └── DocumentAnalyzer   (ドキュメント → Document チャンク群)
   │
   ├──[Step 3] Embedding生成
   │   └── EmbeddingService.embed_batch() for all nodes
   │
   ├──[Step 4] グラフ書き込み
   │   └── GraphBuilder.batch_upsert() → Neo4j
   │
   └──[Step 5] セマンティックリンク生成
       ├── Variable/Column → DomainConcept の MAPS_TO エッジ生成
       └── Document → Code の IMPLEMENTS/DESCRIBES エッジ生成
```

### 4.2 差分更新パイプライン

変更ファイルのみを再解析し、既存グラフを更新する。

```python
class UpdatePipeline:
    def run(self, changed_files: list[str]) -> None:
        """
        1. changed_files のハッシュを計算
        2. Neo4j上の既存ノードのsource_hashと比較
        3. 変更分のみ再解析 → MERGE でアップサート
        4. 削除ファイルに対応するノード・エッジを削除
        """
```

**Cypher MERGE パターン（upsert）:**
```cypher
MERGE (m:Method {id: $id})
ON CREATE SET m += $props, m.created_at = datetime()
ON MATCH SET m += $props, m.updated_at = datetime()
```

### 4.3 DB操作リンク検出（READS/WRITES エッジ）

ソースコードからSQL文字列を検出し、アクセス対象テーブル/カラムを特定する。

```
[Step 1] Tree-sitter で SQL文字列リテラル・MyBatis XMLを抽出
[Step 2] sqlglot で SQL をパースし、テーブル名・カラム名を特定
[Step 3] 操作種別（SELECT/INSERT/UPDATE/DELETE）を判定
[Step 4] メソッドノード → テーブル/カラムノード へ READS/WRITES エッジを生成
```

### 4.4 CSV 中間形式と 3 段階運用

詳細は `docs/superpowers/specs/2026-05-12-embedding-decoupling-design.md` を参照。

```
[ingest]  解析 → CSV (nodes_*.csv / edges_*.csv / manifest.json)
[load]    CSV → Neo4j (UNWIND + CALL { ... } IN TRANSACTIONS OF N ROWS)
[embed]   Neo4j 上の embedding IS NULL ノードを走査し、Embedding を付与
```

- `ingest` は Neo4j / OpenAI のいずれにも接続せず、解析結果を CSV に出力する
- `load` は Bolt 経由でストリーミング投入し、Neo4j サーバ側のファイルシステムアクセスを必要としない（リモート Neo4j 対応）
- `embed` は構造投入とは独立に運用でき、コスト管理・再実行が容易

---

## 5. GraphRAG クエリエンジン設計

### 5.1 クエリフロー

```
ユーザーの自然言語質問
    │
    ▼
[1] クエリベクトル化
    EmbeddingService.embed_text(query)
    │
    ▼
[2] セマンティック検索 (Vector Search)
    Neo4j CALL db.index.vector.queryNodes() で上位K件取得
    対象インデックス: Method, Column, Document
    │
    ▼
[3] グラフ探索 (Traversal)
    ヒットノードを起点に Cypher で多段探索
    例: CALLS グラフを上流・下流N段探索
    │
    ▼
[4] コンテキスト収集
    探索で収集したノード群の情報をテキスト化
    │
    ▼
[5] LLMプロンプト生成
    システムプロンプト + コンテキスト + 質問 を組み立て
    │
    ▼
[6] LLM呼び出し → レポート生成
    │
    ▼
影響調査レポート / コード箇所ガイド
```

### 5.2 代表的なクエリパターン

#### パターン1: 影響調査（仕様変更の影響範囲特定）

```python
def impact_analysis(query: str, depth: int = 3) -> ImpactReport:
    # 1. セマンティック検索でエントリーポイントのメソッドを特定
    seed_methods = semantic_search(query, node_type="Method", top_k=5)
    
    # 2. CALLSエッジを下流に辿り影響メソッドを収集
    impacted = graph_traversal(
        start_nodes=seed_methods,
        edge_type="CALLS",
        direction="INCOMING",  # 誰がこのメソッドを呼んでいるか
        depth=depth
    )
    
    # 3. 影響メソッドに紐づくドキュメントも収集
    docs = fetch_related_documents(impacted)
    
    # 4. LLMでレポート生成
    return llm_reporter.generate_impact_report(query, impacted, docs)
```

#### パターン2: 機能理解（「この機能はどこで実装されているか」）

```cypher
// 質問に意味的に近いメソッドを取得し、
// その実装クラス・関連ドキュメントを一括取得
CALL db.index.vector.queryNodes('method_embedding_idx', 5, $queryEmbedding)
YIELD node AS m, score
MATCH (c:Class)-[:DECLARES]->(m)
OPTIONAL MATCH (d:Document)-[:IMPLEMENTS]->(m)
RETURN m, c, collect(d) AS docs, score
ORDER BY score DESC
```

#### パターン3: DB連携調査（「このテーブルを使っているメソッドは？」）

```cypher
MATCH (t:Table {physical_name: $tableName})
MATCH (m:Method)-[:READS|WRITES]->(t)
MATCH (c:Class)-[:DECLARES]->(m)
RETURN t, m, c
```

### 5.3 LLMプロンプト設計

```
[System]
あなたはエンタープライズJavaシステムの専門アーキテクトです。
以下のコードグラフ情報を元に、開発者の質問に正確に答えてください。

[Context]
## 関連メソッド
{method_list_with_signatures}

## 呼び出し関係
{call_graph_summary}

## 関連ドキュメント
{document_excerpts}

## 関連テーブル
{table_column_list}

[Question]
{user_query}

[Instructions]
- 影響範囲を具体的なクラス名・メソッド名で示してください
- 修正が必要なコード箇所を優先度付きでリストアップしてください
- 不明な点は「グラフ情報に含まれていないため不明」と明示してください
```

---

## 6. API設計

### 6.1 エンドポイント一覧

| メソッド | パス | 説明 |
|---|---|---|
| `POST` | `/api/v1/query` | GraphRAGへの自然言語クエリ |
| `GET` | `/api/v1/graph/class/{class_id}` | クラスノード詳細取得 |
| `GET` | `/api/v1/graph/method/{method_id}/impact` | メソッドの影響範囲取得 |
| `GET` | `/api/v1/graph/table/{table_name}` | テーブルと関連メソッド取得 |
| `POST` | `/api/v1/pipeline/run` | パイプライン手動実行トリガー |
| `GET` | `/api/v1/pipeline/status` | パイプライン実行状況取得 |
| `GET` | `/api/v1/health` | ヘルスチェック |

### 6.2 クエリAPIリクエスト/レスポンス例

**Request:**
```json
POST /api/v1/query
{
  "question": "ユーザー認証に関係するメソッドと、それを呼び出している上位の処理は何ですか？",
  "options": {
    "traversal_depth": 3,
    "top_k": 10,
    "include_documents": true
  }
}
```

**Response:**
```json
{
  "report": "ユーザー認証に関係するメソッドは以下の通りです...",
  "seed_nodes": [
    {"id": "com.example.auth.AuthService#authenticate", "type": "Method", "score": 0.92}
  ],
  "impacted_nodes": [
    {"id": "com.example.api.LoginController#login", "type": "Method", "depth": 1}
  ],
  "related_documents": [
    {"id": "JIRA-4521", "title": "認証フロー設計書", "doc_type": "design_doc"}
  ],
  "execution_time_ms": 1850
}
```

---

## 7. CI/CD統合設計

### 7.1 自動更新トリガー

```yaml
# GitHub Actions 例
name: GraphRAG Update

on:
  push:
    branches: [main]
    paths:
      - 'src/**/*.java'
      - 'db/**/*.sql'
      - 'docs/**'

jobs:
  update-graph:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Build Java project
        run: mvn package -DskipTests
      - name: Run GraphRAG ingestion pipeline
        run: |
          python -m pipeline.update_pipeline \
            --source-dir ./src \
            --bytecode-dir ./target \
            --ddl-dir ./db \
            --mode diff   # 差分更新
        env:
          NEO4J_URI: ${{ secrets.NEO4J_URI }}
          NEO4J_PASSWORD: ${{ secrets.NEO4J_PASSWORD }}
          LLM_API_KEY: ${{ secrets.LLM_API_KEY }}
```

### 7.2 更新モード

| モード | 説明 | 使用タイミング |
|---|---|---|
| `full` | 全ノード/エッジを再構築 | 初回セットアップ、データモデル変更時 |
| `diff` | 変更ファイルのみ再解析・更新 | 通常のCI/CD |
| `doc-only` | ドキュメント/チケットのみ更新 | Jira連携バッチ等 |

---

## 8. セキュリティ設計

### 8.1 データ取り扱い方針

| 項目 | 方針 |
|---|---|
| 本番データ | **取り込み禁止。スキーマ・メタデータのみ対象** |
| ソースコード | リポジトリ読み取り権限のみ付与（書き込み不要） |
| LLMへの送信 | コード断片・メソッド名・ドキュメント要約のみ送信。個人情報・顧客データを含まないことを確認 |
| LLM契約 | 学習利用オプトアウトが保証されたAPIを使用（Azure OpenAI / OpenAI Enterprise 等） |
| Neo4j認証 | 本番環境ではTLS必須・ロールベースアクセス制御 |
| APIアクセス | JWT認証またはIPホワイトリストによる制限 |

### 8.2 シークレット管理

- 環境変数 / Vault / AWS Secrets Manager 等で管理
- 設定ファイル（.env）をリポジトリにコミットしない
- `NEO4J_URI`, `NEO4J_PASSWORD`, `LLM_API_KEY` は必須シークレット

---

## 9. ディレクトリ構成

```
java-graphrag/
├── README.md
├── DESIGN.md                        # 本設計書
├── pyproject.toml                   # Python依存関係管理
├── docker-compose.yml               # Neo4j + APIサーバ起動
├── .env.example
│
├── analyzers/
│   ├── __init__.py
│   ├── treesitter_analyzer.py       # Tree-sitter AST解析
│   ├── soot_analyzer.py             # Soot CallGraph解析
│   ├── ddl_analyzer.py              # DDL解析
│   └── document_analyzer.py        # ドキュメント解析
│
├── soot/
│   ├── CallGraphExporter.java       # Soot呼び出しラッパー (Java)
│   └── build.gradle
│
├── graph/
│   ├── __init__.py
│   ├── models.py                    # ノード/エッジ Pydanticモデル
│   ├── neo4j_client.py              # Neo4j接続
│   ├── graph_builder.py             # ノード/エッジ書き込み
│   └── schema_setup.py             # インデックス初期化
│
├── embedder/
│   ├── __init__.py
│   └── embedding_service.py        # Embedding生成
│
├── pipeline/
│   ├── __init__.py
│   ├── ingestion_pipeline.py        # 全量取り込み
│   └── update_pipeline.py           # 差分更新
│
├── query_engine/
│   ├── __init__.py
│   ├── semantic_search.py           # ベクトル検索
│   ├── graph_traversal.py           # Cypher探索
│   └── llm_reporter.py              # LLMレポート生成
│
├── api/
│   ├── __init__.py
│   ├── main.py                      # FastAPI アプリ
│   └── routes/
│       ├── query.py
│       ├── graph.py
│       └── pipeline.py
│
├── config/
│   └── settings.py                  # Pydantic Settings
│
└── tests/
    ├── unit/
    └── integration/
```

---

## 10. 実装フェーズ計画

### Phase 1: 基盤構築（目安: 2〜3週間）

- [ ] Neo4j セットアップ（Docker）
- [ ] グラフスキーマ・インデックス初期化スクリプト
- [ ] Neo4jクライアント・GraphBuilder実装
- [ ] EmbeddingService実装（まずはOpenAI等1プロバイダで）
- [ ] 基本的なデータモデル（Pydantic）定義

### Phase 2: 解析パイプライン（目安: 3〜4週間）

- [ ] TreeSitterAnalyzer実装（Class/Method/Variable抽出）
- [ ] DDLAnalyzer実装
- [ ] DocumentAnalyzer実装（テキストチャンク + Embedding）
- [ ] 全量取り込みパイプライン実装
- [ ] SootラッパーJAR実装 + SootAnalyzer実装（CallGraph取り込み）
- [ ] DB操作（READS/WRITES）リンク検出実装

### Phase 3: GraphRAGクエリエンジン（目安: 2〜3週間）

- [ ] セマンティック検索実装
- [ ] グラフ探索実装（CALLS上流/下流トラバーサル）
- [ ] LLMレポート生成実装
- [ ] FastAPI エンドポイント実装

### Phase 4: CI/CD統合と運用（目安: 1〜2週間）

- [ ] 差分更新パイプライン実装
- [ ] CI/CDパイプライン（GitHub Actions）組み込み
- [ ] ログ・モニタリング設定
- [ ] セキュリティレビュー・アクセス制御設定

### Phase 5: セマンティックリンク高度化（継続的）

- [ ] Variable/Column → DomainConcept の自動マッピング
- [ ] Document → Code の IMPLEMENTS/DESCRIBES 自動リンク精度向上
- [ ] LLMによるDomainConcept自動抽出

---

## 付録: 主要Cypherクエリ集

### A. 全呼び出しグラフ探索（N段）

```cypher
MATCH path = (start:Method {id: $methodId})-[:CALLS*1..3]->(target:Method)
RETURN path
```

### B. メソッドの呼び出し元を辿る（逆方向）

```cypher
MATCH path = (caller:Method)-[:CALLS*1..3]->(start:Method {id: $methodId})
RETURN path
```

### C. テーブルアクセスメソッドとその呼び出し元

```cypher
MATCH (t:Table {physical_name: $tableName})
MATCH (m:Method)-[:READS|WRITES]->(t)
MATCH path = (caller:Method)-[:CALLS*0..2]->(m)
RETURN path, t
```

### D. ドキュメントとコードの紐付き確認

```cypher
MATCH (d:Document)-[:IMPLEMENTS|DESCRIBES]->(node)
WHERE d.source_id = $ticketId
RETURN d, node, labels(node) AS node_type
```

### E. ベクトル類似検索（Neo4j 5.x）

```cypher
CALL db.index.vector.queryNodes('method_embedding_idx', $topK, $queryVector)
YIELD node AS method, score
MATCH (c:Class)-[:DECLARES]->(method)
RETURN method, c, score
ORDER BY score DESC
```

---

## システム解析（リアーキ支援）

階層的解析レポートを段階的に生成するスキル群と解析基盤の設計は
`docs/superpowers/specs/2026-05-11-system-analysis-skill-design.md` を参照。
