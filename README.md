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
 4. **ノード間類似度検索:** 既存のグラフノードを起点に、同一種別内でコサイン類似度の高い他のノードを検索する機能。「店」「支店」「mise」「branch」のように多言語・多表現で同じ業務概念を指す要素を横断的に発見できる。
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
| Java / JDK | 21 以上 | Soot によるバイトコード解析（任意） |
| Maven | 3.8 以上 | CallGraphExporter のビルド（Soot使用時のみ） |
| OpenAI API キー | - | Embedding・LLM レポート生成 |

---

### 8.2 インストール

```bash
# 1. リポジトリをクローン
git clone https://github.com/sumikof/java-graphrag.git
cd java-graphrag

# 2. Python 仮想環境を作成して依存パッケージをインストール
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install --upgrade pip setuptools wheel
pip install -e .

# 3. 環境変数ファイルを作成
cp .env.example .env
```

`.env` を開き、最低限以下の2項目を設定します。

```dotenv
NEO4J_PASSWORD=your-neo4j-password   # 任意のパスワードに変更
LLM_API_KEY=sk-...                   # OpenAI API キー
```

> セキュリティ要件に応じて `LLM_BASE_URL` を Azure OpenAI やプライベートクラウドのエンドポイントに変更できます。

---

### 8.2.1 CallGraphExporter のビルド (Soot 使用時のみ)

Soot による呼び出しグラフ解析を使用する場合は、`javalib/call-graph-exporter/`
に同梱した Maven プロジェクトからビルドしてください。

```bash
cd javalib/call-graph-exporter
mvn package
# → target/call-graph-exporter.jar が生成されます
```

生成された JAR のパスを、後述の `--soot-jar` オプションに指定します。

---

### 8.3 Neo4j の起動とスキーマ初期化

```bash
# Neo4j を Docker で起動
docker compose up -d

# 起動確認（STATUS が healthy になるまで待機）
docker compose ps

# グラフスキーマ（インデックス・制約）を初期化（初回のみ）
python graphrag.py setup
```

```
Neo4j に接続中: bolt://localhost:7687
スキーマ初期化完了
```

> Neo4j ブラウザ: `http://localhost:7474`（ユーザー: `neo4j` / 設定したパスワード）

---

### 8.4 データの取り込み

`graphrag.py ingest` でJavaソースコード・DDL・ドキュメントを解析してグラフに取り込みます。

```bash
# Javaソースのみ
python graphrag.py ingest --java-src ./src/main/java

# DDLも一緒に取り込む
python graphrag.py ingest --java-src ./src/main/java --ddl-dir ./db/ddl

# ドキュメントも含めて全量取り込み
python graphrag.py ingest \
    --java-src ./src/main/java \
    --ddl-dir ./db/ddl \
    --doc docs/requirements.md \
    --doc docs/design.md \
    --schema MYAPP

# Soot（バイトコード解析）も使用する場合
python graphrag.py ingest \
    --java-src ./src/main/java \
    --bytecode ./target/classes \
    --soot-jar ./javalib/call-graph-exporter/target/call-graph-exporter.jar

# エントリーポイント指定で高速解析
python graphrag.py ingest \
    --java-src ./src/main/java \
    --bytecode ./target/classes \
    --soot-jar ./javalib/call-graph-exporter/target/call-graph-exporter.jar \
    --entrypoint com.example.batch.BatchAMain \
    --entrypoint com.example.api.LoginController

# 大量のエントリーポイントはファイルで指定
python graphrag.py ingest \
    --java-src ./src/main/java \
    --bytecode ./target/classes \
    --soot-jar ./javalib/call-graph-exporter/target/call-graph-exporter.jar \
    --entrypoints-file ./entrypoints.txt

# より精密な解析が必要な場合 (SPARK、メモリ消費大)
python graphrag.py ingest \
    --java-src ./src/main/java \
    --bytecode ./target/classes \
    --soot-jar ./javalib/call-graph-exporter/target/call-graph-exporter.jar \
    --entrypoint com.example.batch.BatchAMain \
    --cg-algorithm spark
```

```
取り込みパイプラインを開始します...
  Javaソース: ./src/main/java
  DDLディレクトリ: ./db/ddl

取り込み完了:
  クラス     :    312
  メソッド   :   1840
  テーブル   :     45
  カラム     :    380
  ドキュメント:     92
  エッジ     :   4210
```

オプション一覧は `python graphrag.py ingest --help` で確認できます。

**取り込まれるデータ:**

| オプション | 解析エンジン | グラフノード |
|---|---|---|
| `--java-src` | Tree-sitter | Class / Method / Variable |
| `--ddl-dir` | sqlglot | Table / Column |
| `--doc` | テキストチャンク化 | Document |
| `--bytecode` + `--soot-jar` | Soot（任意） | CALLS エッジ |
| `--entrypoint` / `--entrypoints-file` | Soot の起点指定（高速化） | CALLS エッジ |
| `--cg-algorithm {cha,spark}` | Soot アルゴリズム選択 | CALLS エッジ |

#### 大規模リポジトリ・複数エントリーポイントがある場合

**`--java-src`（ソース解析）はエントリーポイント不要です。**  
Tree-sitter は `--java-src` 配下の `.java` を再帰的に全スキャンするため、バッチ・API・共通ライブラリを区別せずすべてのクラス・メソッドをグラフに取り込みます。新たにファイルを配置する必要はなく、既存のリポジトリディレクトリをそのまま指定してください。

```
src/main/java/
├── batch/
│   ├── BatchAMain.java   ┐
│   ├── BatchBMain.java   ├─ すべて解析対象（エントリーポイントの指定不要）
│   └── common/           │
│       └── BaseProcessor.java
├── api/
│   └── LoginController.java
└── service/
    └── UserService.java
```

**`--bytecode`（呼び出しグラフ）は全バイトコードをまとめて渡すと完全なグラフになります。**  
Soot はバイトコードから呼び出し関係を解析するため、複数バッチや複数モジュールがある場合はすべてのバイトコードを同時に渡してください。バッチAとバッチBで共有される `UserService` への呼び出し経路が一度の取り込みで両方分析できます。

```bash
# 単一ディレクトリにビルド済みの場合
python graphrag.py ingest --java-src ./src/main/java \
    --bytecode ./target/classes \
    --soot-jar ./javalib/call-graph-exporter/target/call-graph-exporter.jar

# バッチごとに独立したJARがある場合（: 区切りで複数指定）
python graphrag.py ingest --java-src ./src/main/java \
    --bytecode "./target/batch-a.jar:./target/batch-b.jar:./target/common.jar" \
    --soot-jar ./javalib/call-graph-exporter/target/call-graph-exporter.jar
```

**Soot のエントリーポイント指定 (高速化):**

大規模プロジェクトでは、バッチや API コントローラのクラスを `--entrypoint`
で明示することで解析時間を大幅に短縮できます。エントリーポイントを指定しない
場合、Soot は classpath 上の全クラスを起点として扱うため非常に遅くなります。

```bash
# エントリーポイントファイルの例
cat > entrypoints.txt <<'EOF'
com.example.batch.BatchAMain
com.example.batch.BatchBMain
com.example.api.LoginController
com.example.api.UserController
EOF

python graphrag.py ingest --java-src ./src/main/java \
    --bytecode ./target/classes \
    --soot-jar ./javalib/call-graph-exporter/target/call-graph-exporter.jar \
    --entrypoints-file ./entrypoints.txt
```

**エントリーポイント選択規則:**
- 指定クラスに `public static void main(String[])` があればそれを起点とします (バッチ向け)
- 無ければクラス内の全 `public` メソッドを起点とします (API コントローラ向け)
- バッチと API コントローラが混在していても、クラスを指定するだけで自動判別されます
- 見つからないクラスは警告ログを出してスキップされます

**SPARK モードの注意:**

`--cg-algorithm spark` は points-to 解析ベースでより精密な結果が得られますが、
メモリ消費が大きくなります。大規模プロジェクトでは JVM のヒープサイズを
`JAVA_TOOL_OPTIONS="-Xmx8g"` 等で増やしてから実行してください。

---

### 8.5 調査・クエリの実行

`graphrag.py query` で自然言語による影響調査ができます。セマンティック検索・グラフ探索・LLMレポートを一括実行します。

```bash
# 基本的な影響調査
python graphrag.py query "ユーザー認証に関係するメソッドはどれですか？"

# 探索深度・ヒット件数を指定
python graphrag.py query "注文処理の影響範囲を教えてください" --depth 4 --top-k 15

# 検索対象ノード種別を絞り込む（Table も検索可能）
python graphrag.py query "USER_MSTテーブルにアクセスする処理は？" --types Method Column
python graphrag.py query "店" --types Table

# LLMレポートをスキップしてグラフ検索結果のみ表示
python graphrag.py query "認証処理の呼び出し元は？" --no-llm

# JSON形式で出力（他ツールへのパイプ用）
python graphrag.py query "認証処理の仕様は？" --json | jq .report
```

#### ノード間類似度検索（`--similar-to`）

既存のグラフノードを起点に、同一種別内で意味的に近いノードを検索します。自然言語クエリの代わりにノードIDを指定します。

```bash
# テーブル SHOP_MST に似た他のテーブルを探す
python graphrag.py query --similar-to SHOP_MST --top-k 5

# クラス BranchService に似た他のクラスを探す（LLMレポートなし）
python graphrag.py query --similar-to com.example.BranchService --no-llm

# JSON形式で出力
python graphrag.py query --similar-to SHOP_MST --json
```

> `question`（自然言語）と `--similar-to`（ノードID）は排他です。両方指定するとエラーになります。

**出力例（自然言語クエリ）:**

```
ユーザー認証に関係する主なメソッドは以下の通りです...

【影響範囲】
優先度高:
- com.example.api.LoginController#login() — 外部からの認証エントリーポイント
- com.example.filter.AuthFilter#doFilter() — 全リクエストに影響
...

────────────────────────────────────────────────────────────
セマンティック検索ヒット: 8 件
  [Method] com.example.auth.AuthService#authenticate(String,String)  (score: 0.9241)
  [Method] com.example.auth.TokenValidator#validate(String)          (score: 0.8876)
  ...
影響ノード: 12 件
関連ドキュメント: 3 件
```

**出力例（`--similar-to` モード）:**

```
────────────────────────────────────────────────────────────
類似ノード: 5 件
  [Table] BRANCH_MST   (score: 0.9134)
  [Table] STORE_MST    (score: 0.8821)
  [Table] SHOP_DETAIL  (score: 0.8540)
  [Table] AREA_MST     (score: 0.8103)
  [Table] REGION_MST   (score: 0.7856)
```

オプション一覧は `python graphrag.py query --help` で確認できます。

---

### 8.6 API サーバの起動

REST API 経由でクエリする場合は FastAPI サーバを起動します。

```bash
uvicorn api.main:app --reload --host 0.0.0.0 --port 8000
```

```bash
# ヘルスチェック
curl http://localhost:8000/api/v1/health
# {"status":"ok"}

# 自然言語クエリ
curl -s -X POST http://localhost:8000/api/v1/query \
  -H "Content-Type: application/json" \
  -d '{"question": "ユーザー認証の影響範囲は？"}' | jq .

# メソッドの影響範囲
curl "http://localhost:8000/api/v1/graph/method/com.example.auth.AuthService%23authenticate(String,String)/impact?depth=3"
```

Swagger UI: `http://localhost:8000/docs`

---

### 8.7 Neo4j ブラウザで直接グラフを確認

`http://localhost:7474` にアクセスし、以下の Cypher クエリを実行するとグラフを視覚的に確認できます。

```cypher
// 特定クラスとその呼び出し関係を表示
MATCH (c:Class {name: "UserService"})-[:DECLARES]->(m:Method)
OPTIONAL MATCH (m)-[:CALLS]->(callee:Method)
RETURN c, m, callee LIMIT 50
```

```cypher
// テーブルにアクセスするメソッドを検索
MATCH (m:Method)-[:READS|WRITES]->(t:Table {physical_name: "USER_MST"})
RETURN m, t
```

```cypher
// ドキュメントと実装の紐付けを確認
MATCH (d:Document)-[:IMPLEMENTS|DESCRIBES]->(node)
RETURN d.title, labels(node), node.id LIMIT 20
```

---

### 8.8 テストの実行

```bash
pytest tests/ -v
```

298 件のユニットテストが通過することを確認してください。

**Java 側テスト (Soot 使用時):**

```bash
cd javalib/call-graph-exporter
mvn test
```

---

## 9. システム解析（analyze）

リアーキト判断用の階層的解析レポートを生成します。Neo4j に取り込み済みの GraphRAG データを使って、システム全体・ドメイン・機能・エントリーポイントの 4 階層で観点ごとに解析を行い、Markdown レポートを出力します。

```bash
# 1. 解析 run を初期化（プリスキャン＋計画作成）
PYTHONPATH=. .venv/bin/python3 graphrag.py analyze init [--scope-domain order]

# 2. オーケストレータスキルを呼び出して進める
#    → Claude Code: /skill system-analysis

# 3. 個別観点の手動実行（デバッグ用）
PYTHONPATH=. .venv/bin/python3 graphrag.py analyze run <run_id>     # 次の観点 JSON
PYTHONPATH=. .venv/bin/python3 graphrag.py analyze status <run_id>

# 4. レポート組立
PYTHONPATH=. .venv/bin/python3 graphrag.py analyze report <run_id>
```

詳細設計は `docs/superpowers/specs/2026-05-11-system-analysis-skill-design.md` を参照。
