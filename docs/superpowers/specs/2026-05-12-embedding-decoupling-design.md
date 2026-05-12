# Embedding 切り出しと CSV 経由 3 段階取り込み設計

**作成日:** 2026-05-12
**対象:** `ingest` パイプラインの再構成（Embedding 分離 + CSV 中間形式）
**関連既存設計:** `DESIGN.md` 第 4 章「パイプライン設計」

---

## 1. 背景と目的

### 1.1 現状の課題

現行の `IngestionPipeline.run()` は次のすべてを 1 プロセス内で一気に実行する：

1. Tree-sitter / Soot / sqlglot / Document 解析
2. 各ノードに対する Embedding 生成（OpenAI API）
3. Neo4j への `UNWIND` 一括投入

これにより以下の問題が生じている：

- **Embedding が必須依存**になっており、OpenAI API キー無しでは構造データの取り込みすら不可
- **OpenAI コストが見積もりにくい**（解析と Embedding が同じコマンド内で混在）
- **全件メモリ展開**（`all_classes`, `all_methods` …）するためメモリ消費が大規模リポジトリで頭打ち
- **`UNWIND` 一括投入**が大量データに弱い（巨大トランザクション）
- **再実行コスト**が高い（一部 Embedding 失敗でも全体やり直し）

### 1.2 目的

- Embedding 機能を別コマンドに完全分離し、構造解析と独立に運用可能にする
- Neo4j への投入を CSV 中間形式経由に変更し、メモリ展開を避けつつ、トランザクションをサーバ側で自動分割
- リモート Neo4j（別ホスト・Aura 等）でも追加プラグイン無しに動作する

---

## 2. 全体像

```
[従来]  ingest (解析 + Embedding + Neo4j 投入)
[新]    ingest (解析 → CSV)  →  load (CSV → Neo4j)  →  embed (Neo4j 上のノードにベクトル付与)
                                                            │
                                                            └─ Embedding は後付け／任意
```

### 2.1 サブコマンド一覧

| サブコマンド | 役割 | 外部依存 |
|---|---|---|
| `graphrag.py setup` | スキーマ・インデックス初期化（既存のまま） | Neo4j |
| `graphrag.py ingest --java-src ... --out <dir>` | 解析結果を CSV 群として出力 | **Neo4j 不要・OpenAI 不要** |
| `graphrag.py load <dir>` | CSV を Neo4j に投入（Bolt 経由でストリーム） | Neo4j |
| `graphrag.py embed [--types ...]` | Neo4j 上の `embedding IS NULL` ノードを埋める | Neo4j, OpenAI |
| `graphrag.py query ...` | クエリ（既存のまま） | Neo4j, OpenAI |

### 2.2 後方互換性

**破壊的変更**を許容する。旧 `ingest` の挙動（解析＋Embedding＋投入を 1 コマンドで実行）は廃止し、3 段階運用に置き換える。`README.md` のクイックスタートも書き換える。

---

## 3. コンポーネント設計

### 3.1 ディレクトリ構成

```
analyzers/                   既存のまま
embedder/
├── text_builder.py          [新規] ノード→Embedding 用テキスト生成（責務分離）
└── embedding_service.py     既存
graph/
├── csv_writer.py            [新規] ノード/エッジを CSV にストリーム出力
├── csv_loader.py            [新規] CSV→Bolt ストリーミング投入
├── graph_builder.py         既存（直接投入用、テスト等で温存）
└── neo4j_client.py          既存
pipeline/
├── ingestion_pipeline.py    リファクタ: Embedding 削除、出力先を CsvWriter に変更
├── load_pipeline.py         [新規] export-dir を読んで Neo4j に投入
└── embed_pipeline.py        [新規] Neo4j 上のノードを走査して Embedding を埋める
graphrag.py                  CLI に `load` / `embed` 追加、`ingest` のオプション整理
```

### 3.2 主要クラスのインタフェース

#### `embedder/text_builder.py`

`IngestionPipeline._method_text` 等に散らばっていた「ノード→Embedding 用テキスト」生成を切り出す。`embed` コマンド側で再利用される。

```python
def class_text(node: ClassNode) -> str: ...
def method_text(node: MethodNode) -> str: ...
def variable_text(node: VariableNode) -> str: ...
def table_text(node: TableNode) -> str: ...
def column_text(node: ColumnNode) -> str: ...
def document_text(node: DocumentNode) -> str: ...

TEXT_BUILDERS: dict[str, Callable] = {
    "Class": class_text, "Method": method_text, ...
}
```

#### `graph/csv_writer.py`

```python
class CsvExportWriter:
    """各ノード/エッジ種別ごとに CSV を逐次追記。コンテキストマネージャで close。

    使い方:
        with CsvExportWriter(out_dir) as writer:
            writer.write_nodes("Class", classes_batch)
            writer.write_edges("CALLS", calls_batch)
        # __exit__ で manifest.json を出力
    """

    def __init__(self, out_dir: Path) -> None: ...

    def write_nodes(self, label: str, nodes: list[GraphNode]) -> None:
        """指定ラベルの CSV にノード群を append。ファイルが無ければヘッダ込みで作成。"""

    def write_edges(self, rel_type: str, edges: list[GraphEdge]) -> None:
        """同上、エッジ用。"""

    def close(self) -> None:
        """全ファイルを閉じ、manifest.json を生成。"""
```

**配列フィールドのエンコード規約**:
- `;` 区切り
- 値内の `;` は `\;` にエスケープ
- 値内の改行は `\n` リテラルにエスケープ
- 空配列は空文字列

#### `graph/csv_loader.py`

```python
@dataclass
class LoadReport:
    nodes_loaded: dict[str, int]   # {"Class": 312, "Method": 1840, ...}
    edges_loaded: dict[str, int]   # {"CALLS": 4210, "DECLARES": 2152, ...}
    failed_batches: list[str]      # 失敗したバッチ識別子

class CsvLoader:
    """manifest.json を読み、各 CSV を Bolt 経由で MERGE 投入する。"""

    def __init__(self, client: Neo4jClient, batch_size: int = 1000) -> None: ...

    def load_all(self, export_dir: Path) -> LoadReport:
        """manifest.json に列挙された全 CSV を順に投入。"""

    def load_nodes(self, label: str, csv_path: Path, columns: list[str],
                   array_columns: list[str]) -> int: ...

    def load_edges(self, rel_type: str, csv_path: Path, columns: list[str]) -> int: ...
```

**投入 Cypher テンプレート（ノード例）**:

```cypher
UNWIND $rows AS row
CALL {
  WITH row
  MERGE (n:Method {id: row.id})
  SET n.name = row.name,
      n.signature = row.signature,
      n.parameters = split(row.parameters, ';'),
      n.annotations = split(row.annotations, ';'),
      n.javadoc = row.javadoc,
      n.line_start = toInteger(row.line_start),
      n.line_end = toInteger(row.line_end),
      n.updated_at = datetime()
} IN TRANSACTIONS OF 1000 ROWS
```

- Python 側で CSV を `batch_size` 行ずつ読み、`$rows` パラメータとして Bolt 送信
- Neo4j 側で `CALL { ... } IN TRANSACTIONS OF N ROWS` がトランザクションを更に分割（クライアントが大きめのバッチを送っても Neo4j 側で安全にコミット分割される）
- **実行モード制約**: `CALL { ... } IN TRANSACTIONS` は **implicit transaction（auto-commit）モードでのみ動作**する。現行 `Neo4jClient.run_write()` は `session.execute_write()` を使って **explicit transaction** を張るため、このままでは使えない。`Neo4jClient` に `run_write_auto_commit(query, params)` メソッドを追加し、`session.run()` を直接呼ぶ実装にする
- `MERGE` 利用で冪等。失敗時は同じ CSV を再投入すれば続行可能

**リモート Neo4j 対応**: 上記方式は **Neo4j サーバのファイルシステムアクセスを必要としない**。Neo4j Aura や別ホストの Neo4j でもそのまま動作する。

#### `pipeline/embed_pipeline.py`

```python
@dataclass
class EmbedReport:
    embedded: dict[str, int]    # {"Method": 18402, "Column": 380, ...}
    skipped: dict[str, int]     # 既存 embedding を持っていてスキップした数
    failed: dict[str, int]      # API エラー等で失敗した数

class EmbedPipeline:
    """Neo4j 上で embedding IS NULL のノードを走査し、Embedding を埋める。"""

    SUPPORTED_TYPES = ["Class", "Method", "Variable", "Table", "Column", "Document"]

    def __init__(self, client: Neo4jClient, embedder: EmbeddingService,
                 batch_size: int = 100) -> None: ...

    def run(self, types: list[str] | None = None, reembed: bool = False) -> EmbedReport:
        """指定種別のノードを処理。types=None なら全種別。
           reembed=True なら embedding IS NOT NULL のノードも再生成。"""
```

**処理ロジック**:

```
for label in (types or SUPPORTED_TYPES):
    while True:
        # embedding IS NULL のノードを batch_size 件取得
        rows = client.run_read(
            "MATCH (n:%s) WHERE n.embedding IS NULL "
            "RETURN n LIMIT $limit" % label,
            {"limit": batch_size}
        )
        if not rows: break
        texts = [text_builder.TEXT_BUILDERS[label](row["n"]) for row in rows]
        vecs = embedder.embed_batch(texts)
        # SET n.embedding = $vec で書き戻し
        client.run_write(
            "UNWIND $items AS item "
            "MATCH (n:%s {id: item.id}) SET n.embedding = item.vec" % label,
            {"items": [{"id": r["n"]["id"], "vec": v} for r, v in zip(rows, vecs)]}
        )
```

---

## 4. データモデル

### 4.1 CSV ファイルレイアウト

`graphrag.py ingest --out ./build/ingest-2026-05-12/` で以下を生成：

```
build/ingest-2026-05-12/
├── manifest.json
├── nodes_class.csv
├── nodes_method.csv
├── nodes_variable.csv
├── nodes_table.csv
├── nodes_column.csv
├── nodes_document.csv
├── edges_DECLARES.csv
├── edges_CALLS.csv
├── edges_READS.csv
├── edges_WRITES.csv
├── edges_CONTAINS.csv
├── edges_EXTENDS.csv
└── edges_IMPLEMENTS_INTERFACE.csv
```

**CSV 規約**:
- 1 列目は **id**（MERGE キー）。エッジは 1〜2 列目が `source_id, target_id`
- ヘッダ行あり
- 配列フィールドは `;` 区切り（値内の `;` は `\;` でエスケープ）
- 値内改行は `\n` リテラルにエスケープ
- Embedding 列は CSV に含めない（`embed` で後から付与）

### 4.2 `manifest.json`

```json
{
  "version": "1.0",
  "generated_at": "2026-05-12T10:30:00",
  "files": {
    "nodes_method.csv": {
      "kind": "node",
      "label": "Method",
      "columns": ["id", "name", "qualified_name", "signature", "return_type",
                  "parameters", "annotations", "javadoc", "line_start", "line_end"],
      "array_columns": ["parameters", "annotations"],
      "integer_columns": ["line_start", "line_end"],
      "rows": 18402
    },
    "edges_CALLS.csv": {
      "kind": "edge",
      "type": "CALLS",
      "columns": ["source_id", "target_id", "call_type", "line_number"],
      "integer_columns": ["line_number"],
      "rows": 42103
    }
  }
}
```

- `columns`: CSV ヘッダの順序を確定させる
- `array_columns`: ロード時に `split(value, ';')` で配列化する列
- `integer_columns`: ロード時に `toInteger()` で整数化する列
- `rows`: 進捗ログと整合性チェック用

---

## 5. データフロー

### 5.1 `ingest`（解析 → CSV）

```
[ファイル収集] → [解析] → [CsvExportWriter に書き出し] → [manifest.json 生成]
                  │
                  ├─ Tree-sitter: ファイル1個ずつ解析 → 都度 writer に append
                  ├─ DDL: 同上
                  ├─ Document: 同上（チャンク分割は ingest 側で実施）
                  └─ Soot: JSON 出力を逐次読みつつ edges_CALLS.csv へ append
```

**メモリ制御**: 現行 `IngestionPipeline.run()` は `all_classes`, `all_methods` 等で全件メモリに溜める作りだが、`CsvExportWriter` 経由でファイル 1 つ解析するごとに append-flush する流れに変更する。

**Soot の出力連携**: 既存実装は `soot_result.edges` を一括返却する。Soot 解析自体は外部 JAR がメモリ展開するため Python 側で stream 化は困難だが、Python に戻ってきた段階で `CsvExportWriter.write_edges` に直接渡せばよい。

### 5.2 `load`（CSV → Neo4j）

```
[manifest.json 読込] → [各 CSV を Python で 1000 行ずつ読む]
                       ↓
                       [UNWIND + CALL { ... } IN TRANSACTIONS で Bolt 投入]
                       ↓
                       [進捗ログ: "[Method] 5000/18402 投入完了"]
```

**冪等性**: 全て `MERGE` ベースなので同じ CSV を複数回流しても安全。

**エラー処理**: バッチ単位で try/except し、失敗バッチの行番号レンジを `LoadReport.failed_batches` に記録。プロセス全体は継続する。

### 5.3 `embed`（Embedding 付与）

```
[Cypher で embedding IS NULL のノードを抽出]
   ↓ batch_size 件ずつ
[text_builder でテキスト組み立て] → [OpenAI embed_batch] → [SET n.embedding = $vec]
```

- ノード種別ごとにループ
- `--types Method Column` で対象種別を絞れる（コスト管理用）
- `--reembed` 指定時は `embedding IS NULL` 条件を外し全件再生成（モデル変更時用）
- 既存 `EmbeddingService` の API レート再試行ロジックをそのまま使用

---

## 6. CLI 詳細

### 6.1 `graphrag.py ingest`

```
python graphrag.py ingest --out ./build/ingest-2026-05-12 \
    --java-src ./src/main/java \
    --ddl-dir ./db/ddl \
    --doc docs/requirements.md \
    --doc docs/design.md \
    --bytecode ./target/classes \
    --soot-jar ./javalib/call-graph-exporter/target/call-graph-exporter.jar \
    --entrypoints-file ./entrypoints.txt
```

- `--out` は **必須**
- 解析対象（`--java-src` 等）は従来どおり
- `--neo4j-*` / `--llm-*` 系オプションは削除（このコマンドは外部接続しない）

### 6.2 `graphrag.py load`

```
python graphrag.py load ./build/ingest-2026-05-12 \
    --batch-size 1000
```

- 引数 1 つで export ディレクトリを指定
- `--batch-size`: `IN TRANSACTIONS OF N ROWS` の N（既定 1000）
- Neo4j 接続情報は `.env` から取得（既存と同じ）

### 6.3 `graphrag.py embed`

```
# 全種別の未設定ノードを埋める
python graphrag.py embed

# Method と Column のみ
python graphrag.py embed --types Method Column

# モデル変更後に全件再生成
python graphrag.py embed --reembed
```

### 6.4 旧 `ingest` からの移行

```
[旧]  python graphrag.py ingest --java-src ./src/main/java --ddl-dir ./db/ddl

[新]  python graphrag.py ingest --out ./build/out --java-src ./src/main/java --ddl-dir ./db/ddl
      python graphrag.py load ./build/out
      python graphrag.py embed
```

---

## 7. エラー処理と観測性

| コマンド | エラー時の挙動 |
|---|---|
| `ingest` | 解析失敗ファイルは `<out>/warnings.log` に記録、CSV 出力は続行（既存挙動踏襲） |
| `load` | バッチ単位で進捗ログ、失敗バッチを `LoadReport.failed_batches` に記録、プロセスは続行 |
| `embed` | API レート/失敗時は指数バックオフ、失敗種別を `EmbedReport.failed` に記録、次種別へ進む |
| `query` | Embedding 必須のヒット集計で全件 `embedding IS NULL` を検出した場合、明示的に案内: `"graphrag.py embed --types Method を実行してください"` |

---

## 8. テスト計画

| テストファイル | 内容 |
|---|---|
| `tests/test_csv_writer.py` | 配列エンコード/エスケープ、改行エスケープ、manifest 生成 |
| `tests/test_csv_loader.py` | バッチ分割、UNWIND 文の組み立て、配列列の `split()`、冪等性 |
| `tests/test_text_builder.py` | 各種別の Embedding 用テキスト生成 |
| `tests/test_embed_pipeline.py` | `embedding IS NULL` 検出、`--types` 絞り、`--reembed` 動作、再開動作 |
| `tests/test_ingestion_pipeline.py` | 既存テスト改修（出力先が CSV になる、Embedding 呼び出しが無いことの確認） |
| `tests/integration/test_ingest_load_embed.py` | 3 段階の e2e テスト（極小サンプルで実 Neo4j 投入） |

**既存テスト 298 件への影響**:
- `IngestionPipeline` 系（推定 30〜40 件）は CSV 出力モードに書き換え
- `EmbeddingService` のテストはそのまま流用
- `GraphBuilder` のテストはそのまま残る（`load` 内部は `CsvLoader` を使うため `GraphBuilder` のロジックは独立）

---

## 9. ドキュメント更新

- `README.md` セクション 8.4 を「ingest → load → embed」3 段階に書き換え
- `DESIGN.md` 第 4 章「パイプライン設計」に CSV 中間形式の節を追加
- 旧来コマンドからの移行ガイド（旧 `ingest` → 新 3 コマンドのマッピング）を `README.md` 末尾の付録に追加

---

## 10. 実装フェーズ

### Phase 1: CSV 中間形式の確立
- `embedder/text_builder.py` を新設、既存テキスト生成ロジックを移管
- `Neo4jClient` に `run_write_auto_commit()` を追加（`IN TRANSACTIONS` 対応）
- `graph/csv_writer.py` 実装 + ユニットテスト
- `graph/csv_loader.py` 実装 + ユニットテスト
- `IngestionPipeline` を CSV 出力モードにリファクタ（Embedding コードを削除）

### Phase 2: CLI 整備
- `graphrag.py` に `load`, `embed` サブコマンドを追加
- `ingest` から `--neo4j-*` / `--llm-*` オプションを削除
- `--out` 必須化

### Phase 3: `embed` 実装
- `pipeline/embed_pipeline.py` 実装
- `--types`, `--reembed` フラグ対応
- 種別絞り再実行のテスト

### Phase 4: ドキュメント・移行
- `README.md` 書き換え
- `DESIGN.md` の該当節更新
- 既存テスト 298 件の通過確認 + 新規 e2e テスト追加

### Phase 5: クエリ層の整合
- `query` / `--similar-to` の Embedding 未設定検出と案内メッセージ
- `embed` 実行を促す UX 改善

---

## 付録: Cypher テンプレート集

### A. ノード投入（Method 例）

```cypher
UNWIND $rows AS row
CALL {
  WITH row
  MERGE (n:Method {id: row.id})
  SET n.name = row.name,
      n.qualified_name = row.qualified_name,
      n.signature = row.signature,
      n.return_type = row.return_type,
      n.parameters = split(row.parameters, ';'),
      n.annotations = split(row.annotations, ';'),
      n.javadoc = row.javadoc,
      n.line_start = toInteger(row.line_start),
      n.line_end = toInteger(row.line_end),
      n.updated_at = datetime()
} IN TRANSACTIONS OF 1000 ROWS
```

### B. エッジ投入（CALLS 例）

```cypher
UNWIND $rows AS row
CALL {
  WITH row
  MATCH (a:Method {id: row.source_id}), (b:Method {id: row.target_id})
  MERGE (a)-[r:CALLS]->(b)
  SET r.call_type = row.call_type,
      r.line_number = toInteger(row.line_number),
      r.updated_at = datetime()
} IN TRANSACTIONS OF 1000 ROWS
```

### C. 未設定 Embedding 抽出（Method 例）

```cypher
MATCH (n:Method)
WHERE n.embedding IS NULL
RETURN n.id AS id, n.name AS name, n.signature AS signature, n.javadoc AS javadoc
LIMIT $batch_size
```

### D. Embedding 書き戻し

```cypher
UNWIND $items AS item
MATCH (n:Method {id: item.id})
SET n.embedding = item.vec
```
