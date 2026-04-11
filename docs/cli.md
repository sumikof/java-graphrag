# CLIリファレンス

CLIのエントリーポイントは `graphrag.py`。3つのサブコマンドを持つ。

## setup — スキーマ初期化

Neo4jの一意性制約とベクトルインデックスを作成する。**初回のみ実行**。

```bash
PYTHONPATH=. .venv/bin/python3 graphrag.py setup
```

## ingest — データ取り込み

Javaソース・DDL・ドキュメントをNeo4jに取り込む。少なくとも1つのオプションが必要。

```bash
PYTHONPATH=. .venv/bin/python3 graphrag.py ingest [オプション]
```

| オプション | 説明 |
|-----------|------|
| `--java-src DIR` | Javaソースのルートディレクトリ |
| `--ddl-dir DIR` | DDL（.sql）ファイルのディレクトリ |
| `--doc FILE` | 設計書・仕様書ファイル（複数指定可） |
| `--doc-type TYPE` | ドキュメント種別: `design_doc` / `requirements` / `wiki` / `jira_ticket` |
| `--schema NAME` | DBスキーマ名（テーブルIDのプレフィックス） |
| `--bytecode CLASSPATH` | バイトコードのクラスパス（Soot使用時） |
| `--soot-jar JAR` | Soot CallGraph Exporter JARファイルパス |

**使用例:**
```bash
# Javaソースのみ
python graphrag.py ingest --java-src ./src/main/java

# ソース + DDL + ドキュメント
python graphrag.py ingest \
    --java-src ./src/main/java \
    --ddl-dir ./db/ddl \
    --doc docs/requirements.md \
    --schema MYAPP

# 呼び出しグラフも含める
python graphrag.py ingest \
    --java-src ./src/main/java \
    --bytecode ./target/classes \
    --soot-jar ./soot/CallGraphExporter.jar
```

## query — 影響調査クエリ

自然言語でグラフに問い合わせ、影響調査レポートを生成する。

```bash
PYTHONPATH=. .venv/bin/python3 graphrag.py query "質問文" [オプション]
```

| オプション | デフォルト | 説明 |
|-----------|---------|------|
| `--depth N` | 3 | グラフ探索の深さ |
| `--top-k N` | 10 | セマンティック検索のヒット件数 |
| `--types TYPE...` | 全種別 | 検索対象ノード種別（Method / Document / Column / Variable / Class） |
| `--no-llm` | — | LLMレポート生成をスキップ |
| `--json` | — | 結果をJSON形式で出力 |

**使用例:**
```bash
# 基本的な影響調査
python graphrag.py query "ユーザー認証に関係するメソッドはどれですか？"

# 探索深さとヒット件数を指定
python graphrag.py query "注文処理の影響範囲を教えてください" --depth 4 --top-k 15

# DB関連のみ検索
python graphrag.py query "USER_MSTテーブルにアクセスする処理は？" --types Method Column

# JSON形式で出力
python graphrag.py query "認証処理の仕様は？" --json
```
