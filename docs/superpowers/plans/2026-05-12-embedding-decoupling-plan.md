# Embedding 切り出しと CSV 経由 3 段階取り込み — 実装計画

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 解析 (ingest) → CSV → Neo4j 投入 (load) → Embedding 付与 (embed) の 3 段階パイプラインに分解し、Embedding 依存と巨大 UNWIND をすべて排除する。

**Architecture:** `IngestionPipeline` から Embedding と Neo4j 直書きを剥がし、`CsvExportWriter` でファイルにストリーム出力。新 `CsvLoader` がファイルを `UNWIND $rows CALL { ... } IN TRANSACTIONS OF N ROWS` で Bolt 経由投入（リモート Neo4j 対応）。`EmbedPipeline` は Neo4j 上で `embedding IS NULL` のノードを走査して埋める。

**Tech Stack:** Python 3.11+, Neo4j Driver, Pydantic v2, csv (stdlib), pytest

**Spec:** `docs/superpowers/specs/2026-05-12-embedding-decoupling-design.md`

---

## File Structure

### 新規作成

| パス | 責務 |
|---|---|
| `embedder/text_builder.py` | ノードプロパティ dict → Embedding 用テキスト生成 |
| `graph/csv_writer.py` | ノード/エッジを per-label CSV にストリーム書き出し + manifest.json |
| `graph/csv_loader.py` | manifest.json + CSV を読み、Bolt 経由で `UNWIND ... IN TRANSACTIONS` 投入 |
| `pipeline/embed_pipeline.py` | Neo4j 上の `embedding IS NULL` ノードを走査して Embedding を埋める |
| `tests/unit/test_text_builder.py` | text_builder の単体テスト |
| `tests/unit/test_csv_writer.py` | CsvExportWriter（配列エンコード、manifest 生成） |
| `tests/unit/test_csv_loader.py` | CsvLoader（Cypher 組立、バッチ分割、冪等性、失敗バッチ記録） |
| `tests/unit/test_embed_pipeline.py` | EmbedPipeline（種別フィルタ、reembed、再開動作） |
| `tests/integration/test_ingest_load_embed.py` | 3 段階 e2e |

### 修正

| パス | 内容 |
|---|---|
| `graph/neo4j_client.py` | `run_write_auto_commit()` を追加（implicit transaction 用） |
| `pipeline/ingestion_pipeline.py` | `EmbeddingService` 依存削除、出力先を CsvExportWriter に変更、`out_dir` 必須 |
| `graphrag.py` | `ingest` リワーク（`--out` 必須）、`load`/`embed` サブコマンド追加 |
| `query_engine/semantic_search.py` | `embedding IS NULL` 全件検出時に `MissingEmbeddingsError` を送出 |
| `tests/unit/test_ingestion_pipeline.py` | CSV 出力モードに合わせて全面書き直し |
| `tests/unit/test_graphrag_cli.py` | `load`/`embed` テスト追加、`ingest` の `--out` テスト追加 |
| `tests/unit/test_semantic_search.py` | 未設定検出のテスト追加 |
| `README.md` | セクション 8.4 を 3 段階運用に書き換え + 移行ガイド付録 |
| `DESIGN.md` | 第 4 章にCSV 中間形式の節を追記 |

---

## Build sequence

1. 基盤: `Neo4jClient.run_write_auto_commit` (他から依存される)
2. テキスト分離: `embedder/text_builder.py`
3. 書き出し: `graph/csv_writer.py`
4. 読み込み: `graph/csv_loader.py`
5. IngestionPipeline リファクタ
6. EmbedPipeline 実装
7. CLI 再構成 (`ingest` / `load` / `embed`)
8. Query 層の未設定検出
9. e2e 統合テスト
10. ドキュメント

---

## Task 1: `Neo4jClient.run_write_auto_commit` の追加

**Files:**
- Modify: `graph/neo4j_client.py`
- Modify: `tests/unit/test_neo4j_views.py` (既存ファイルに同様パターンがあるため流用想定。実際は新規追加)

実は既存に `Neo4jClient` 専用のテストファイルが無いため、テストファイルも新規作成する。

**Files (確定):**
- Modify: `graph/neo4j_client.py`
- Create: `tests/unit/test_neo4j_client.py`

- [ ] **Step 1: テストファイル作成 + 失敗テスト記述**

```python
# tests/unit/test_neo4j_client.py
"""Unit tests for Neo4jClient."""

from unittest.mock import MagicMock

from graph.neo4j_client import Neo4jClient


def _make_client_with_mock_driver() -> tuple[Neo4jClient, MagicMock, MagicMock]:
    """Bypass __init__ and inject a fake driver."""
    client = Neo4jClient.__new__(Neo4jClient)
    driver = MagicMock()
    session = MagicMock()
    driver.session.return_value.__enter__.return_value = session
    driver.session.return_value.__exit__.return_value = False
    client._driver = driver
    return client, driver, session


def test_run_write_auto_commit_uses_session_run_directly():
    """CALL { ... } IN TRANSACTIONS requires implicit transactions.

    run_write_auto_commit must call session.run() directly, never
    session.execute_write(), so that the IN TRANSACTIONS clause is allowed.
    """
    client, _driver, session = _make_client_with_mock_driver()

    client.run_write_auto_commit(
        "UNWIND $rows AS r MERGE (n:X {id: r.id})",
        {"rows": [{"id": "a"}]},
    )

    session.run.assert_called_once_with(
        "UNWIND $rows AS r MERGE (n:X {id: r.id})",
        {"rows": [{"id": "a"}]},
    )
    session.execute_write.assert_not_called()
    session.execute_read.assert_not_called()


def test_run_write_auto_commit_consumes_result():
    """Result must be consumed before the session closes so writes commit."""
    client, _driver, session = _make_client_with_mock_driver()
    fake_result = MagicMock()
    session.run.return_value = fake_result

    client.run_write_auto_commit("CREATE (n:X)", {})

    fake_result.consume.assert_called_once()


def test_run_write_auto_commit_defaults_empty_parameters():
    client, _driver, session = _make_client_with_mock_driver()
    client.run_write_auto_commit("RETURN 1")
    session.run.assert_called_once_with("RETURN 1", {})
```

- [ ] **Step 2: テスト実行（FAIL を確認）**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_neo4j_client.py -v`
Expected: FAIL — `AttributeError: 'Neo4jClient' object has no attribute 'run_write_auto_commit'`

- [ ] **Step 3: `Neo4jClient.run_write_auto_commit` を実装**

`graph/neo4j_client.py` の末尾に追加：

```python
    def run_write_auto_commit(self, query: str, parameters: dict | None = None) -> None:
        """Execute a write query in implicit (auto-commit) transaction mode.

        Required for ``CALL { ... } IN TRANSACTIONS`` queries which cannot run
        inside an explicit transaction. The result is fully consumed so that
        Neo4j commits before the session closes.
        """
        parameters = parameters or {}
        with self._driver.session() as session:
            result = session.run(query, parameters)
            result.consume()
```

- [ ] **Step 4: テスト実行（PASS を確認）**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_neo4j_client.py -v`
Expected: 3 passed

- [ ] **Step 5: コミット**

```bash
git add graph/neo4j_client.py tests/unit/test_neo4j_client.py
git commit -m "feat(graph): add Neo4jClient.run_write_auto_commit for IN TRANSACTIONS"
```

---

## Task 2: `embedder/text_builder.py` の切り出し

ノードプロパティ dict から Embedding 用テキストを組み立てる純粋関数群を新設する。`embed_pipeline` が後で使うため `dict` を入力に取る（Neo4j から戻る形式に合わせる）。

**Files:**
- Create: `embedder/text_builder.py`
- Create: `tests/unit/test_text_builder.py`

- [ ] **Step 1: テストを書く**

```python
# tests/unit/test_text_builder.py
"""Unit tests for embedder.text_builder."""

from embedder.text_builder import (
    TEXT_BUILDERS,
    class_text,
    column_text,
    document_text,
    method_text,
    table_text,
    variable_text,
)


def test_class_text_combines_name_package_annotations_javadoc():
    props = {
        "name": "UserService",
        "package": "com.example",
        "annotations": ["@Service", "@Transactional"],
        "javadoc": "Handles user accounts.",
    }
    text = class_text(props)
    assert "UserService" in text
    assert "com.example" in text
    assert "@Service" in text
    assert "@Transactional" in text
    assert "Handles user accounts." in text


def test_class_text_handles_missing_optional_fields():
    text = class_text({"name": "Foo", "package": "p"})
    assert text == "Foo p"


def test_class_text_ignores_empty_annotations_list():
    text = class_text({"name": "Foo", "package": "p", "annotations": []})
    assert text == "Foo p"


def test_method_text_combines_name_signature_javadoc():
    text = method_text({"name": "findById", "signature": "findById(Long):User",
                        "javadoc": "Looks up a user."})
    assert "findById" in text
    assert "findById(Long):User" in text
    assert "Looks up a user." in text


def test_method_text_without_javadoc():
    text = method_text({"name": "x", "signature": "x():void"})
    assert text == "x x():void"


def test_variable_text_returns_name_and_type():
    assert variable_text({"name": "userId", "type": "Long"}) == "userId Long"


def test_table_text_combines_physical_logical_comment():
    text = table_text({"physical_name": "USER_MST", "logical_name": "ユーザーマスタ",
                       "comment": "users"})
    assert "USER_MST" in text and "ユーザーマスタ" in text and "users" in text


def test_table_text_with_only_physical_name():
    assert table_text({"physical_name": "USER_MST"}) == "USER_MST"


def test_column_text_combines_physical_logical_comment():
    text = column_text({"physical_name": "USER_ID", "logical_name": "ユーザーID",
                        "comment": "PK"})
    assert "USER_ID" in text and "ユーザーID" in text and "PK" in text


def test_document_text_combines_title_and_content():
    assert document_text({"title": "Design", "content": "Body."}) == "Design Body."


def test_text_builders_registry_covers_all_supported_types():
    expected = {"Class", "Method", "Variable", "Table", "Column", "Document"}
    assert set(TEXT_BUILDERS.keys()) == expected
    for fn in TEXT_BUILDERS.values():
        assert callable(fn)
```

- [ ] **Step 2: テスト実行（FAIL を確認）**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_text_builder.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'embedder.text_builder'`

- [ ] **Step 3: 実装**

```python
# embedder/text_builder.py
"""Build text used as Embedding input for each node label.

Functions accept the node's property dict (as returned by
``properties(n)`` in Cypher) so they can be reused by the embed
pipeline which reads nodes back from Neo4j.
"""

from typing import Callable


def class_text(props: dict) -> str:
    parts = [props.get("name") or "", props.get("package") or ""]
    annotations = props.get("annotations") or []
    if annotations:
        parts.append(" ".join(annotations))
    javadoc = props.get("javadoc")
    if javadoc:
        parts.append(javadoc)
    return " ".join(p for p in parts if p)


def method_text(props: dict) -> str:
    parts = [props.get("name") or "", props.get("signature") or ""]
    javadoc = props.get("javadoc")
    if javadoc:
        parts.append(javadoc)
    return " ".join(p for p in parts if p)


def variable_text(props: dict) -> str:
    return f"{props.get('name') or ''} {props.get('type') or ''}".strip()


def table_text(props: dict) -> str:
    parts = [props.get("physical_name") or ""]
    if props.get("logical_name"):
        parts.append(props["logical_name"])
    if props.get("comment"):
        parts.append(props["comment"])
    return " ".join(p for p in parts if p)


def column_text(props: dict) -> str:
    parts = [props.get("physical_name") or ""]
    if props.get("logical_name"):
        parts.append(props["logical_name"])
    if props.get("comment"):
        parts.append(props["comment"])
    return " ".join(p for p in parts if p)


def document_text(props: dict) -> str:
    title = props.get("title") or ""
    content = props.get("content") or ""
    return f"{title} {content}".strip()


TEXT_BUILDERS: dict[str, Callable[[dict], str]] = {
    "Class": class_text,
    "Method": method_text,
    "Variable": variable_text,
    "Table": table_text,
    "Column": column_text,
    "Document": document_text,
}
```

- [ ] **Step 4: テスト実行（PASS を確認）**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_text_builder.py -v`
Expected: 11 passed

- [ ] **Step 5: コミット**

```bash
git add embedder/text_builder.py tests/unit/test_text_builder.py
git commit -m "feat(embedder): extract text_builder for per-label embedding input"
```

---

## Task 3: `graph/csv_writer.py` の実装

ノード/エッジを per-label CSV にストリーム書き出しし、コンテキスト終了時に `manifest.json` を吐く。

**Files:**
- Create: `graph/csv_writer.py`
- Create: `tests/unit/test_csv_writer.py`

- [ ] **Step 1: テストを書く**

```python
# tests/unit/test_csv_writer.py
"""Unit tests for CsvExportWriter."""

import csv
import json
from pathlib import Path

import pytest

from graph.csv_writer import CsvExportWriter, NODE_SCHEMAS
from graph.models import (
    ClassNode,
    ColumnNode,
    DocumentNode,
    GraphEdge,
    MethodNode,
    TableNode,
    VariableNode,
)


def test_node_schemas_cover_all_supported_labels():
    assert set(NODE_SCHEMAS.keys()) == {
        "Class", "Method", "Variable", "Table", "Column", "Document"
    }


def test_write_class_creates_csv_with_header(tmp_path: Path):
    with CsvExportWriter(tmp_path) as w:
        w.write_nodes("Class", [
            ClassNode(id="com.example.A", name="A", qualified_name="com.example.A",
                      type="class", file_path="A.java", package="com.example",
                      annotations=["@Service"], implements=["IFoo"]),
        ])

    csv_path = tmp_path / "nodes_class.csv"
    assert csv_path.exists()
    with csv_path.open() as f:
        rows = list(csv.reader(f))
    assert rows[0] == NODE_SCHEMAS["Class"]["columns"]
    assert rows[1][0] == "com.example.A"
    ann_col = NODE_SCHEMAS["Class"]["columns"].index("annotations")
    assert rows[1][ann_col] == "@Service"
    impl_col = NODE_SCHEMAS["Class"]["columns"].index("implements")
    assert rows[1][impl_col] == "IFoo"


def test_array_field_with_multiple_values_uses_semicolon_join(tmp_path: Path):
    with CsvExportWriter(tmp_path) as w:
        w.write_nodes("Method", [
            MethodNode(id="A#m()", name="m", qualified_name="A#m",
                       signature="m():void", return_type="void",
                       parameters=["Long id", "String name"],
                       annotations=["@Override", "@Transactional"]),
        ])

    with (tmp_path / "nodes_method.csv").open() as f:
        rows = list(csv.reader(f))
    params_col = NODE_SCHEMAS["Method"]["columns"].index("parameters")
    ann_col = NODE_SCHEMAS["Method"]["columns"].index("annotations")
    assert rows[1][params_col] == "Long id;String name"
    assert rows[1][ann_col] == "@Override;@Transactional"


def test_semicolon_inside_array_value_is_escaped(tmp_path: Path):
    """An annotation value containing ';' must be escaped as '\\;'."""
    with CsvExportWriter(tmp_path) as w:
        w.write_nodes("Class", [
            ClassNode(id="A", name="A", qualified_name="A", type="class",
                      file_path="A.java", package="com.example",
                      annotations=["@Foo(a;b)"]),
        ])
    with (tmp_path / "nodes_class.csv").open() as f:
        rows = list(csv.reader(f))
    ann_col = NODE_SCHEMAS["Class"]["columns"].index("annotations")
    assert rows[1][ann_col] == r"@Foo(a\;b)"


def test_newlines_inside_string_field_are_escaped(tmp_path: Path):
    with CsvExportWriter(tmp_path) as w:
        w.write_nodes("Method", [
            MethodNode(id="A#m()", name="m", qualified_name="A#m",
                       signature="m():void", return_type="void",
                       javadoc="line one\nline two"),
        ])
    with (tmp_path / "nodes_method.csv").open() as f:
        rows = list(csv.reader(f))
    jdoc_col = NODE_SCHEMAS["Method"]["columns"].index("javadoc")
    assert rows[1][jdoc_col] == "line one\\nline two"


def test_appending_to_existing_label_reuses_file_no_duplicate_header(tmp_path: Path):
    with CsvExportWriter(tmp_path) as w:
        w.write_nodes("Class", [
            ClassNode(id="a", name="A", qualified_name="a", type="class",
                      file_path="a.java", package="p"),
        ])
        w.write_nodes("Class", [
            ClassNode(id="b", name="B", qualified_name="b", type="class",
                      file_path="b.java", package="p"),
        ])
    with (tmp_path / "nodes_class.csv").open() as f:
        rows = list(csv.reader(f))
    assert len(rows) == 3  # header + 2 rows
    assert rows[0][0] == "id"


def test_edges_grouped_by_relationship_type(tmp_path: Path):
    with CsvExportWriter(tmp_path) as w:
        w.write_edges("CALLS", [
            GraphEdge(source_id="A#m1", target_id="B#m2", type="CALLS",
                      properties={"call_type": "static", "line_number": 42}),
        ])
        w.write_edges("DECLARES", [
            GraphEdge(source_id="A", target_id="A#m1", type="DECLARES"),
        ])

    assert (tmp_path / "edges_CALLS.csv").exists()
    assert (tmp_path / "edges_DECLARES.csv").exists()


def test_calls_edge_preserves_call_type_and_line_number(tmp_path: Path):
    with CsvExportWriter(tmp_path) as w:
        w.write_edges("CALLS", [
            GraphEdge(source_id="X", target_id="Y", type="CALLS",
                      properties={"call_type": "virtual", "line_number": 7}),
        ])
    with (tmp_path / "edges_CALLS.csv").open() as f:
        rows = list(csv.reader(f))
    assert rows[0] == ["source_id", "target_id", "call_type", "line_number"]
    assert rows[1] == ["X", "Y", "virtual", "7"]


def test_manifest_lists_files_with_schema_and_counts(tmp_path: Path):
    with CsvExportWriter(tmp_path) as w:
        w.write_nodes("Class", [
            ClassNode(id="x", name="X", qualified_name="x", type="class",
                      file_path="X.java", package="p"),
        ])
        w.write_edges("DECLARES", [
            GraphEdge(source_id="x", target_id="x#m", type="DECLARES"),
        ])

    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert manifest["version"] == "1.0"
    assert "nodes_class.csv" in manifest["files"]
    nc = manifest["files"]["nodes_class.csv"]
    assert nc["kind"] == "node"
    assert nc["label"] == "Class"
    assert nc["rows"] == 1
    assert "annotations" in nc["array_columns"]
    assert "edges_DECLARES.csv" in manifest["files"]
    de = manifest["files"]["edges_DECLARES.csv"]
    assert de["kind"] == "edge"
    assert de["type"] == "DECLARES"
    assert de["rows"] == 1


def test_writing_unknown_label_raises(tmp_path: Path):
    with pytest.raises(ValueError, match="Unknown node label"):
        with CsvExportWriter(tmp_path) as w:
            w.write_nodes("Unknown", [])


def test_empty_array_field_serializes_to_empty_string(tmp_path: Path):
    with CsvExportWriter(tmp_path) as w:
        w.write_nodes("Class", [
            ClassNode(id="a", name="A", qualified_name="a", type="class",
                      file_path="A.java", package="p", annotations=[]),
        ])
    with (tmp_path / "nodes_class.csv").open() as f:
        rows = list(csv.reader(f))
    ann_col = NODE_SCHEMAS["Class"]["columns"].index("annotations")
    assert rows[1][ann_col] == ""


def test_boolean_field_serializes_as_true_false(tmp_path: Path):
    with CsvExportWriter(tmp_path) as w:
        w.write_nodes("Column", [
            ColumnNode(id="T.A", physical_name="A", data_type="VARCHAR", nullable=False),
            ColumnNode(id="T.B", physical_name="B", data_type="VARCHAR", nullable=True),
        ])
    with (tmp_path / "nodes_column.csv").open() as f:
        rows = list(csv.reader(f))
    n_col = NODE_SCHEMAS["Column"]["columns"].index("nullable")
    assert rows[1][n_col] == "false"
    assert rows[2][n_col] == "true"


def test_no_files_written_when_writer_unused(tmp_path: Path):
    with CsvExportWriter(tmp_path):
        pass
    # manifest is always written, even if empty
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert manifest["files"] == {}


def test_close_via_context_manager_idempotent(tmp_path: Path):
    w = CsvExportWriter(tmp_path)
    w.close()
    w.close()  # should not raise
```

- [ ] **Step 2: テスト実行（FAIL を確認）**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_csv_writer.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: 実装**

```python
# graph/csv_writer.py
"""Stream node and edge data to per-type CSV files plus a manifest.json.

Encoding rules:
- arrays: ';' joined; ';' inside elements escaped as '\\;'
- newlines inside scalar strings: '\\n' literal
- booleans: 'true' / 'false'
- None: empty string
"""

from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import IO, Iterable

from graph.models import GraphEdge, GraphNode

NODE_SCHEMAS: dict[str, dict] = {
    "Class": {
        "columns": ["id", "name", "qualified_name", "type", "file_path", "package",
                    "annotations", "implements", "extends", "javadoc", "source_hash"],
        "array_columns": ["annotations", "implements"],
        "integer_columns": [],
        "boolean_columns": [],
    },
    "Method": {
        "columns": ["id", "name", "qualified_name", "signature", "return_type",
                    "parameters", "annotations", "javadoc", "line_start", "line_end"],
        "array_columns": ["parameters", "annotations"],
        "integer_columns": ["line_start", "line_end"],
        "boolean_columns": [],
    },
    "Variable": {
        "columns": ["id", "name", "type", "scope"],
        "array_columns": [],
        "integer_columns": [],
        "boolean_columns": [],
    },
    "Table": {
        "columns": ["id", "physical_name", "logical_name", "schema_name", "comment"],
        "array_columns": [],
        "integer_columns": [],
        "boolean_columns": [],
    },
    "Column": {
        "columns": ["id", "physical_name", "logical_name", "data_type", "nullable", "comment"],
        "array_columns": [],
        "integer_columns": [],
        "boolean_columns": ["nullable"],
    },
    "Document": {
        "columns": ["id", "source_id", "title", "content", "doc_type", "url", "chunk_index"],
        "array_columns": [],
        "integer_columns": ["chunk_index"],
        "boolean_columns": [],
    },
}

EDGE_SCHEMAS: dict[str, list[str]] = {
    "DECLARES": ["source_id", "target_id"],
    "CALLS": ["source_id", "target_id", "call_type", "line_number"],
    "READS": ["source_id", "target_id", "operation"],
    "WRITES": ["source_id", "target_id", "operation"],
    "CONTAINS": ["source_id", "target_id"],
    "EXTENDS": ["source_id", "target_id"],
    "IMPLEMENTS_INTERFACE": ["source_id", "target_id"],
    "IMPLEMENTS": ["source_id", "target_id"],
    "DESCRIBES": ["source_id", "target_id"],
    "MAPS_TO": ["source_id", "target_id"],
}

EDGE_INTEGER_COLUMNS: dict[str, list[str]] = {
    "CALLS": ["line_number"],
}


def _escape_scalar(value: str) -> str:
    return value.replace("\r", "\\r").replace("\n", "\\n")


def _encode_array(values: Iterable[str]) -> str:
    out: list[str] = []
    for v in values:
        if v is None:
            out.append("")
            continue
        s = str(v).replace(";", "\\;").replace("\r", "\\r").replace("\n", "\\n")
        out.append(s)
    return ";".join(out)


class _OpenFile:
    __slots__ = ("file", "writer", "rows")

    def __init__(self, file: IO[str], writer: "csv._writer", rows: int = 0) -> None:
        self.file = file
        self.writer = writer
        self.rows = rows


class CsvExportWriter:
    """Stream nodes and edges to per-type CSV files; emit manifest on close."""

    def __init__(self, out_dir: Path | str) -> None:
        self._out_dir = Path(out_dir)
        self._out_dir.mkdir(parents=True, exist_ok=True)
        self._node_files: dict[str, _OpenFile] = {}
        self._edge_files: dict[str, _OpenFile] = {}
        self._closed = False

    def __enter__(self) -> "CsvExportWriter":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    # ------------------------------------------------------------------
    # Writes
    # ------------------------------------------------------------------

    def write_nodes(self, label: str, nodes: Iterable[GraphNode]) -> None:
        if label not in NODE_SCHEMAS:
            raise ValueError(f"Unknown node label: {label!r}")
        schema = NODE_SCHEMAS[label]
        cols = schema["columns"]
        arr_cols = set(schema["array_columns"])
        bool_cols = set(schema["boolean_columns"])

        of = self._open_node_file(label, cols)
        for node in nodes:
            data = node.model_dump()
            row: list[str] = []
            for c in cols:
                v = data.get(c)
                if c in arr_cols:
                    row.append(_encode_array(v or []))
                elif c in bool_cols:
                    row.append("true" if bool(v) else "false")
                elif v is None:
                    row.append("")
                else:
                    row.append(_escape_scalar(str(v)))
            of.writer.writerow(row)
            of.rows += 1

    def write_edges(self, rel_type: str, edges: Iterable[GraphEdge]) -> None:
        cols = EDGE_SCHEMAS.get(rel_type, ["source_id", "target_id"])
        of = self._open_edge_file(rel_type, cols)
        for edge in edges:
            row: list[str] = []
            for c in cols:
                if c == "source_id":
                    row.append(_escape_scalar(edge.source_id))
                elif c == "target_id":
                    row.append(_escape_scalar(edge.target_id))
                else:
                    v = edge.properties.get(c)
                    row.append("" if v is None else _escape_scalar(str(v)))
            of.writer.writerow(row)
            of.rows += 1

    # ------------------------------------------------------------------
    # File handling
    # ------------------------------------------------------------------

    def _open_node_file(self, label: str, cols: list[str]) -> _OpenFile:
        if label in self._node_files:
            return self._node_files[label]
        path = self._out_dir / f"nodes_{label.lower()}.csv"
        f = path.open("w", encoding="utf-8", newline="")
        w = csv.writer(f, quoting=csv.QUOTE_MINIMAL)
        w.writerow(cols)
        self._node_files[label] = _OpenFile(f, w, 0)
        return self._node_files[label]

    def _open_edge_file(self, rel_type: str, cols: list[str]) -> _OpenFile:
        if rel_type in self._edge_files:
            return self._edge_files[rel_type]
        path = self._out_dir / f"edges_{rel_type}.csv"
        f = path.open("w", encoding="utf-8", newline="")
        w = csv.writer(f, quoting=csv.QUOTE_MINIMAL)
        w.writerow(cols)
        self._edge_files[rel_type] = _OpenFile(f, w, 0)
        return self._edge_files[rel_type]

    # ------------------------------------------------------------------
    # Close + manifest
    # ------------------------------------------------------------------

    def close(self) -> None:
        if self._closed:
            return
        manifest: dict = {
            "version": "1.0",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "files": {},
        }
        for label, of in self._node_files.items():
            of.file.close()
            schema = NODE_SCHEMAS[label]
            fname = f"nodes_{label.lower()}.csv"
            manifest["files"][fname] = {
                "kind": "node",
                "label": label,
                "columns": schema["columns"],
                "array_columns": schema["array_columns"],
                "integer_columns": schema["integer_columns"],
                "boolean_columns": schema["boolean_columns"],
                "rows": of.rows,
            }
        for rel_type, of in self._edge_files.items():
            of.file.close()
            fname = f"edges_{rel_type}.csv"
            manifest["files"][fname] = {
                "kind": "edge",
                "type": rel_type,
                "columns": EDGE_SCHEMAS.get(rel_type, ["source_id", "target_id"]),
                "integer_columns": EDGE_INTEGER_COLUMNS.get(rel_type, []),
                "rows": of.rows,
            }
        (self._out_dir / "manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        self._node_files.clear()
        self._edge_files.clear()
        self._closed = True
```

- [ ] **Step 4: テスト実行（PASS を確認）**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_csv_writer.py -v`
Expected: 13 passed

- [ ] **Step 5: コミット**

```bash
git add graph/csv_writer.py tests/unit/test_csv_writer.py
git commit -m "feat(graph): add CsvExportWriter for streaming node/edge export"
```

---

## Task 4: `graph/csv_loader.py` の実装

manifest.json を読み、各 CSV を `UNWIND $rows CALL { ... } IN TRANSACTIONS OF N ROWS` で投入する。

**Files:**
- Create: `graph/csv_loader.py`
- Create: `tests/unit/test_csv_loader.py`

- [ ] **Step 1: テストを書く**

```python
# tests/unit/test_csv_loader.py
"""Unit tests for CsvLoader."""

import csv
import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from graph.csv_loader import (
    CsvLoader,
    LoadReport,
    build_edge_cypher,
    build_node_cypher,
)


# ---------------------------------------------------------------------------
# Cypher building
# ---------------------------------------------------------------------------

def test_build_node_cypher_for_method_uses_in_transactions_of_batch_size():
    cypher = build_node_cypher(
        label="Method",
        columns=["id", "name", "signature", "parameters", "annotations",
                 "line_start", "line_end"],
        array_columns=["parameters", "annotations"],
        integer_columns=["line_start", "line_end"],
        boolean_columns=[],
        batch_size=500,
    )
    assert "UNWIND $rows AS row" in cypher
    assert "MERGE (n:Method {id: row.id})" in cypher
    assert "IN TRANSACTIONS OF 500 ROWS" in cypher
    assert "toInteger(row.line_start)" in cypher
    assert "split(row.parameters" in cypher
    # id is the merge key, never re-SET
    assert "n.id = row.id" not in cypher


def test_build_node_cypher_handles_boolean_column():
    cypher = build_node_cypher(
        label="Column",
        columns=["id", "physical_name", "nullable"],
        array_columns=[],
        integer_columns=[],
        boolean_columns=["nullable"],
        batch_size=1000,
    )
    assert "n.nullable = (row.nullable = 'true')" in cypher


def test_build_node_cypher_unescapes_semicolon_in_arrays():
    cypher = build_node_cypher(
        label="Class",
        columns=["id", "name", "annotations"],
        array_columns=["annotations"],
        integer_columns=[],
        boolean_columns=[],
        batch_size=1000,
    )
    # Encoded ';' as '\;' must be decoded back via replace(x, '\\;', ';')
    assert "replace(x, '\\\\;', ';')" in cypher


def test_build_edge_cypher_calls_includes_line_number_int_cast():
    cypher = build_edge_cypher(
        rel_type="CALLS",
        columns=["source_id", "target_id", "call_type", "line_number"],
        integer_columns=["line_number"],
        batch_size=2000,
    )
    assert "MERGE (a)-[r:CALLS]->(b)" in cypher
    assert "IN TRANSACTIONS OF 2000 ROWS" in cypher
    assert "toInteger(row.line_number)" in cypher


def test_build_edge_cypher_declares_minimal_props():
    cypher = build_edge_cypher(
        rel_type="DECLARES",
        columns=["source_id", "target_id"],
        integer_columns=[],
        batch_size=1000,
    )
    assert "MERGE (a)-[r:DECLARES]->(b)" in cypher
    # No property SET clauses needed except updated_at
    assert "r.updated_at = datetime()" in cypher


# ---------------------------------------------------------------------------
# Streaming and batching
# ---------------------------------------------------------------------------

def _make_manifest(tmp_path: Path) -> Path:
    manifest = {
        "version": "1.0",
        "generated_at": "2026-05-12T00:00:00Z",
        "files": {
            "nodes_class.csv": {
                "kind": "node",
                "label": "Class",
                "columns": ["id", "name"],
                "array_columns": [],
                "integer_columns": [],
                "boolean_columns": [],
                "rows": 3,
            },
            "edges_DECLARES.csv": {
                "kind": "edge",
                "type": "DECLARES",
                "columns": ["source_id", "target_id"],
                "integer_columns": [],
                "rows": 2,
            },
        },
    }
    (tmp_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with (tmp_path / "nodes_class.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "name"])
        w.writerow(["a", "A"])
        w.writerow(["b", "B"])
        w.writerow(["c", "C"])
    with (tmp_path / "edges_DECLARES.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["source_id", "target_id"])
        w.writerow(["a", "b"])
        w.writerow(["b", "c"])
    return tmp_path


def test_load_all_invokes_auto_commit_with_chunked_rows(tmp_path: Path):
    _make_manifest(tmp_path)
    client = MagicMock()
    client.run_write_auto_commit = MagicMock()

    loader = CsvLoader(client, batch_size=2)
    report = loader.load_all(tmp_path)

    assert report.nodes_loaded == {"Class": 3}
    assert report.edges_loaded == {"DECLARES": 2}
    assert report.failed_batches == []

    # 3 class rows / batch_size 2 → 2 calls; 2 declares / 2 → 1 call. Total 3.
    assert client.run_write_auto_commit.call_count == 3

    # The first call must include exactly 2 rows
    first_args = client.run_write_auto_commit.call_args_list[0]
    assert "UNWIND $rows" in first_args.args[0]
    assert len(first_args.args[1]["rows"]) == 2
    assert first_args.args[1]["rows"][0]["id"] == "a"
    assert first_args.args[1]["rows"][1]["id"] == "b"


def test_load_all_loads_all_nodes_before_any_edges(tmp_path: Path):
    """Edge MATCH requires the referenced nodes; load nodes first."""
    _make_manifest(tmp_path)
    client = MagicMock()
    seen: list[str] = []

    def record(cypher, params):
        if "DECLARES" in cypher:
            seen.append("edge")
        elif "MERGE (n:Class" in cypher:
            seen.append("node")

    client.run_write_auto_commit.side_effect = record

    loader = CsvLoader(client, batch_size=1000)
    loader.load_all(tmp_path)

    # Every "node" entry must come before any "edge" entry
    first_edge = seen.index("edge")
    assert all(kind == "node" for kind in seen[:first_edge])


def test_failed_batch_recorded_but_loop_continues(tmp_path: Path):
    _make_manifest(tmp_path)
    client = MagicMock()
    # Fail on the first call, succeed thereafter
    calls = [Exception("simulated"), None, None]

    def maybe_fail(cypher, params):
        result = calls.pop(0)
        if isinstance(result, Exception):
            raise result

    client.run_write_auto_commit.side_effect = maybe_fail
    loader = CsvLoader(client, batch_size=2)
    report = loader.load_all(tmp_path)

    assert report.failed_batches  # at least one entry
    assert "Class" in report.failed_batches[0]


def test_idempotent_via_merge(tmp_path: Path):
    """Running load_all twice with same CSV is safe (MERGE)."""
    _make_manifest(tmp_path)
    client = MagicMock()
    loader = CsvLoader(client, batch_size=1000)
    loader.load_all(tmp_path)
    loader.load_all(tmp_path)
    # Same cypher fragments emitted both times
    cyphers = [args.args[0] for args in client.run_write_auto_commit.call_args_list]
    assert all("MERGE" in c for c in cyphers)


def test_missing_manifest_raises(tmp_path: Path):
    client = MagicMock()
    loader = CsvLoader(client, batch_size=1000)
    with pytest.raises(FileNotFoundError):
        loader.load_all(tmp_path)
```

- [ ] **Step 2: テスト実行（FAIL を確認）**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_csv_loader.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'graph.csv_loader'`

- [ ] **Step 3: 実装**

```python
# graph/csv_loader.py
"""Stream CSV exports into Neo4j via implicit-transaction batched writes."""

from __future__ import annotations

import csv
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

from graph.neo4j_client import Neo4jClient

logger = logging.getLogger(__name__)


@dataclass
class LoadReport:
    nodes_loaded: dict[str, int] = field(default_factory=dict)
    edges_loaded: dict[str, int] = field(default_factory=dict)
    failed_batches: list[str] = field(default_factory=list)


def build_node_cypher(
    label: str,
    columns: list[str],
    array_columns: list[str],
    integer_columns: list[str],
    boolean_columns: list[str],
    batch_size: int,
) -> str:
    set_parts: list[str] = []
    for col in columns:
        if col == "id":
            continue
        if col in array_columns:
            # Decode ';' separated, unescape '\\;' back to ';'
            set_parts.append(
                f"n.{col} = [x IN split(row.{col}, ';') WHERE x <> '' | replace(x, '\\\\;', ';')]"
            )
        elif col in integer_columns:
            set_parts.append(
                f"n.{col} = CASE WHEN row.{col} = '' THEN NULL ELSE toInteger(row.{col}) END"
            )
        elif col in boolean_columns:
            set_parts.append(f"n.{col} = (row.{col} = 'true')")
        else:
            set_parts.append(
                f"n.{col} = CASE WHEN row.{col} = '' THEN NULL ELSE row.{col} END"
            )
    set_parts.append("n.updated_at = datetime()")
    set_block = ",\n      ".join(set_parts)
    return (
        f"UNWIND $rows AS row\n"
        f"CALL {{\n"
        f"  WITH row\n"
        f"  MERGE (n:{label} {{id: row.id}})\n"
        f"  SET {set_block}\n"
        f"}} IN TRANSACTIONS OF {batch_size} ROWS"
    )


def build_edge_cypher(
    rel_type: str,
    columns: list[str],
    integer_columns: list[str],
    batch_size: int,
) -> str:
    set_parts: list[str] = []
    for col in columns:
        if col in ("source_id", "target_id"):
            continue
        if col in integer_columns:
            set_parts.append(
                f"r.{col} = CASE WHEN row.{col} = '' THEN NULL ELSE toInteger(row.{col}) END"
            )
        else:
            set_parts.append(
                f"r.{col} = CASE WHEN row.{col} = '' THEN NULL ELSE row.{col} END"
            )
    set_parts.append("r.updated_at = datetime()")
    set_block = ",\n      ".join(set_parts)
    return (
        f"UNWIND $rows AS row\n"
        f"CALL {{\n"
        f"  WITH row\n"
        f"  MATCH (a {{id: row.source_id}})\n"
        f"  MATCH (b {{id: row.target_id}})\n"
        f"  MERGE (a)-[r:{rel_type}]->(b)\n"
        f"  SET {set_block}\n"
        f"}} IN TRANSACTIONS OF {batch_size} ROWS"
    )


class CsvLoader:
    """Reads manifest.json + per-type CSVs and streams them into Neo4j."""

    def __init__(self, client: Neo4jClient, batch_size: int = 1000) -> None:
        self._client = client
        self._batch_size = batch_size

    def load_all(self, export_dir: Path | str) -> LoadReport:
        export_dir = Path(export_dir)
        manifest_path = export_dir / "manifest.json"
        if not manifest_path.is_file():
            raise FileNotFoundError(f"manifest.json not found in {export_dir}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        report = LoadReport()

        # Phase 1: nodes
        for fname, info in manifest["files"].items():
            if info.get("kind") != "node":
                continue
            count = self._load_node_file(export_dir / fname, info, report)
            report.nodes_loaded[info["label"]] = count

        # Phase 2: edges (need nodes to exist)
        for fname, info in manifest["files"].items():
            if info.get("kind") != "edge":
                continue
            count = self._load_edge_file(export_dir / fname, info, report)
            report.edges_loaded[info["type"]] = count

        return report

    # ------------------------------------------------------------------

    def _load_node_file(self, path: Path, info: dict, report: LoadReport) -> int:
        cypher = build_node_cypher(
            label=info["label"],
            columns=info["columns"],
            array_columns=info.get("array_columns", []),
            integer_columns=info.get("integer_columns", []),
            boolean_columns=info.get("boolean_columns", []),
            batch_size=self._batch_size,
        )
        return self._stream(path, cypher, label=info["label"], report=report)

    def _load_edge_file(self, path: Path, info: dict, report: LoadReport) -> int:
        cypher = build_edge_cypher(
            rel_type=info["type"],
            columns=info["columns"],
            integer_columns=info.get("integer_columns", []),
            batch_size=self._batch_size,
        )
        return self._stream(path, cypher, label=f"[{info['type']}]", report=report)

    def _stream(self, path: Path, cypher: str, label: str, report: LoadReport) -> int:
        total = 0
        batch: list[dict] = []
        with path.open("r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                batch.append(dict(row))
                if len(batch) >= self._batch_size:
                    self._flush(cypher, batch, label, report)
                    total += len(batch)
                    batch = []
            if batch:
                self._flush(cypher, batch, label, report)
                total += len(batch)
        logger.info("Loaded %s rows for %s", total, label)
        return total

    def _flush(self, cypher: str, batch: list[dict], label: str, report: LoadReport) -> None:
        try:
            self._client.run_write_auto_commit(cypher, {"rows": batch})
        except Exception as exc:  # noqa: BLE001
            logger.exception("Batch flush failed for %s", label)
            report.failed_batches.append(f"{label}: {exc}")
```

- [ ] **Step 4: テスト実行（PASS を確認）**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_csv_loader.py -v`
Expected: 9 passed

- [ ] **Step 5: コミット**

```bash
git add graph/csv_loader.py tests/unit/test_csv_loader.py
git commit -m "feat(graph): add CsvLoader streaming UNWIND IN TRANSACTIONS loader"
```

---

## Task 5: `IngestionPipeline` を CSV 出力モードにリファクタ

`EmbeddingService` 依存と Neo4j 直書きを削除し、`CsvExportWriter` に書き出すよう変更。

**Files:**
- Modify: `pipeline/ingestion_pipeline.py`
- Modify: `tests/unit/test_ingestion_pipeline.py` (全面書き直し)

- [ ] **Step 1: 既存テストを退避し、新テストを書く**

既存の `tests/unit/test_ingestion_pipeline.py` を全面置換する。

```python
# tests/unit/test_ingestion_pipeline.py
"""Unit tests for the refactored IngestionPipeline (CSV output mode)."""

import csv
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from analyzers.ddl_analyzer import DDLAnalysisResult
from analyzers.document_analyzer import DocumentAnalysisResult
from analyzers.soot_analyzer import SootAnalysisResult
from analyzers.treesitter_analyzer import AnalysisResult
from graph.models import (
    ClassNode,
    ColumnNode,
    DocumentNode,
    GraphEdge,
    MethodNode,
    TableNode,
    VariableNode,
)
from pipeline.ingestion_pipeline import IngestionConfig, IngestionPipeline


# ---------------------------------------------------------------------------
# Test fixtures
# ---------------------------------------------------------------------------

def _class(name: str = "A") -> ClassNode:
    return ClassNode(
        id=f"com.example.{name}", name=name,
        qualified_name=f"com.example.{name}", type="class",
        file_path=f"{name}.java", package="com.example",
    )


def _method(class_name: str = "A", n: int = 0) -> MethodNode:
    return MethodNode(
        id=f"com.example.{class_name}#m{n}()",
        name=f"m{n}", qualified_name=f"com.example.{class_name}#m{n}",
        signature=f"m{n}():void", return_type="void",
    )


def _ts_result(file_path: str, class_name: str) -> AnalysisResult:
    cls = _class(class_name)
    meth = _method(class_name, 0)
    return AnalysisResult(
        classes=[cls],
        methods=[meth],
        variables=[],
        file_path=file_path,
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_pipeline_writes_csv_files_for_java_source(tmp_path: Path):
    """ingest must write per-label CSVs to the configured out_dir."""
    with patch("pipeline.ingestion_pipeline.TreeSitterAnalyzer") as TS:
        TS.return_value.analyze_directory.return_value = [
            _ts_result("A.java", "A"),
        ]
        cfg = IngestionConfig(
            out_dir=str(tmp_path), java_source_dir="/src",
        )
        summary = IngestionPipeline(cfg).run()

    assert (tmp_path / "manifest.json").exists()
    assert (tmp_path / "nodes_class.csv").exists()
    assert (tmp_path / "nodes_method.csv").exists()
    assert (tmp_path / "edges_DECLARES.csv").exists()
    assert summary["classes"] == 1
    assert summary["methods"] == 1
    assert summary["edges"] >= 1


def test_pipeline_does_not_call_embedding_service(tmp_path: Path):
    """The refactored pipeline must not require nor invoke EmbeddingService."""
    # Construct without any embedding_service argument; should not raise.
    cfg = IngestionConfig(out_dir=str(tmp_path))
    pipeline = IngestionPipeline(cfg)
    # Verify the constructor signature matches expectation
    assert not hasattr(pipeline, "_embedder")


def test_pipeline_aggregates_declares_edges_for_methods_and_variables(tmp_path: Path):
    with patch("pipeline.ingestion_pipeline.TreeSitterAnalyzer") as TS:
        cls = _class("A")
        meth = MethodNode(
            id="com.example.A#m()", name="m", qualified_name="com.example.A#m",
            signature="m():void", return_type="void",
        )
        var = VariableNode(id="com.example.A#field", name="field", type="String", scope="field")
        TS.return_value.analyze_directory.return_value = [
            AnalysisResult(classes=[cls], methods=[meth], variables=[var], file_path="A.java"),
        ]
        cfg = IngestionConfig(out_dir=str(tmp_path), java_source_dir="/src")
        IngestionPipeline(cfg).run()

    with (tmp_path / "edges_DECLARES.csv").open() as f:
        rows = list(csv.reader(f))
    # header + 2 declares (method + variable)
    assert len(rows) == 3


def test_pipeline_writes_ddl_tables_and_edges(tmp_path: Path):
    ddl_dir = tmp_path / "ddl"
    ddl_dir.mkdir()
    (ddl_dir / "a.sql").write_text("CREATE TABLE T (id INT);")

    with patch("pipeline.ingestion_pipeline.DDLAnalyzer") as DDL:
        DDL.return_value.analyze_file.return_value = DDLAnalysisResult(
            tables=[TableNode(id="T", physical_name="T")],
            columns=[ColumnNode(id="T.id", physical_name="id", data_type="INT")],
            edges=[GraphEdge(source_id="T", target_id="T.id", type="CONTAINS")],
        )
        cfg = IngestionConfig(out_dir=str(tmp_path), ddl_dir=str(ddl_dir))
        summary = IngestionPipeline(cfg).run()

    assert summary["tables"] == 1
    assert summary["columns"] == 1
    assert (tmp_path / "edges_CONTAINS.csv").exists()


def test_pipeline_writes_document_chunks(tmp_path: Path):
    doc = tmp_path / "design.md"
    doc.write_text("# H\nbody\n")

    with patch("pipeline.ingestion_pipeline.DocumentAnalyzer") as DOC:
        DOC.return_value.analyze_file.return_value = DocumentAnalysisResult(
            chunks=[DocumentNode(
                id="design-chunk-0", source_id="design",
                title="Design", content="body",
                doc_type="design_doc", chunk_index=0,
            )],
        )
        cfg = IngestionConfig(out_dir=str(tmp_path), document_paths=[str(doc)])
        summary = IngestionPipeline(cfg).run()

    assert summary["documents"] == 1
    assert (tmp_path / "nodes_document.csv").exists()


def test_pipeline_writes_soot_calls_edges(tmp_path: Path):
    with patch("pipeline.ingestion_pipeline.SootAnalyzer") as SOOT:
        SOOT.return_value.analyze.return_value = SootAnalysisResult(
            edges=[GraphEdge(source_id="A#m1", target_id="B#m2", type="CALLS")],
            error=None,
        )
        cfg = IngestionConfig(
            out_dir=str(tmp_path),
            bytecode_classpath="/jars",
            soot_jar_path="/cg.jar",
        )
        summary = IngestionPipeline(cfg).run()

    assert summary["edges"] == 1
    assert (tmp_path / "edges_CALLS.csv").exists()


def test_pipeline_records_zero_counts_when_nothing_configured(tmp_path: Path):
    cfg = IngestionConfig(out_dir=str(tmp_path))
    summary = IngestionPipeline(cfg).run()
    assert summary == {
        "classes": 0, "methods": 0, "variables": 0,
        "tables": 0, "columns": 0, "documents": 0, "edges": 0,
    }
    # Manifest is written even with no work
    assert json.loads((tmp_path / "manifest.json").read_text())["files"] == {}


def test_pipeline_failing_document_does_not_abort_pipeline(tmp_path: Path, caplog):
    doc = tmp_path / "broken.md"
    doc.write_text("x")
    with patch("pipeline.ingestion_pipeline.DocumentAnalyzer") as DOC:
        DOC.return_value.analyze_file.side_effect = RuntimeError("boom")
        cfg = IngestionConfig(out_dir=str(tmp_path), document_paths=[str(doc)])
        summary = IngestionPipeline(cfg).run()
    assert summary["documents"] == 0
    # Empty manifest still produced (no files written for documents)
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert "nodes_document.csv" not in manifest["files"]
```

- [ ] **Step 2: テスト実行（FAIL を確認）**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_ingestion_pipeline.py -v`
Expected: 各テストが FAIL — `IngestionConfig` の `out_dir` 引数や `IngestionPipeline.__init__` のシグネチャ不一致

- [ ] **Step 3: `pipeline/ingestion_pipeline.py` をリファクタ**

```python
# pipeline/ingestion_pipeline.py
"""Ingest Java source / DDL / docs / bytecode and emit CSV export for graph load."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from analyzers.ddl_analyzer import DDLAnalyzer
from analyzers.document_analyzer import DocumentAnalyzer
from analyzers.soot_analyzer import SootAnalyzer
from analyzers.treesitter_analyzer import TreeSitterAnalyzer
from graph.csv_writer import CsvExportWriter
from graph.models import GraphEdge

logger = logging.getLogger(__name__)


@dataclass
class IngestionConfig:
    out_dir: str
    java_source_dir: str | None = None
    bytecode_classpath: str | None = None
    ddl_dir: str | None = None
    document_paths: list[str] = field(default_factory=list)
    soot_jar_path: str | None = None
    schema_name: str | None = None
    doc_type: str = "design_doc"
    entrypoints: list[str] = field(default_factory=list)
    cg_algorithm: str = "cha"


def _group_edges_by_type(edges: list[GraphEdge]) -> dict[str, list[GraphEdge]]:
    by_type: dict[str, list[GraphEdge]] = {}
    for e in edges:
        by_type.setdefault(e.type, []).append(e)
    return by_type


class IngestionPipeline:
    """Analyzes inputs and streams the result into a CSV export directory."""

    def __init__(self, config: IngestionConfig) -> None:
        self._config = config

    def run(self) -> dict:
        cfg = self._config
        counts = {
            "classes": 0, "methods": 0, "variables": 0,
            "tables": 0, "columns": 0, "documents": 0, "edges": 0,
        }

        with CsvExportWriter(cfg.out_dir) as writer:
            self._ingest_java_source(cfg, writer, counts)
            self._ingest_ddl(cfg, writer, counts)
            self._ingest_documents(cfg, writer, counts)
            self._ingest_bytecode(cfg, writer, counts)

        return counts

    # ------------------------------------------------------------------

    def _ingest_java_source(self, cfg: IngestionConfig, writer: CsvExportWriter,
                             counts: dict) -> None:
        if not cfg.java_source_dir:
            return
        logger.info("Analyzing Java source: %s", cfg.java_source_dir)
        analyzer = TreeSitterAnalyzer()
        results = analyzer.analyze_directory(cfg.java_source_dir)
        for res in results:
            if res.classes:
                writer.write_nodes("Class", res.classes)
                counts["classes"] += len(res.classes)
            if res.methods:
                writer.write_nodes("Method", res.methods)
                counts["methods"] += len(res.methods)
            if res.variables:
                writer.write_nodes("Variable", res.variables)
                counts["variables"] += len(res.variables)
            decl_edges = self._extract_declares_edges(res)
            if decl_edges:
                writer.write_edges("DECLARES", decl_edges)
                counts["edges"] += len(decl_edges)

    def _ingest_ddl(self, cfg: IngestionConfig, writer: CsvExportWriter,
                    counts: dict) -> None:
        if not cfg.ddl_dir:
            return
        logger.info("Analyzing DDL files in: %s", cfg.ddl_dir)
        analyzer = DDLAnalyzer()
        for ddl_file in sorted(Path(cfg.ddl_dir).rglob("*.sql")):
            try:
                res = analyzer.analyze_file(str(ddl_file), schema_name=cfg.schema_name)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Failed to analyze DDL file %s: %s", ddl_file, exc)
                continue
            if res.tables:
                writer.write_nodes("Table", res.tables)
                counts["tables"] += len(res.tables)
            if res.columns:
                writer.write_nodes("Column", res.columns)
                counts["columns"] += len(res.columns)
            for rel_type, group in _group_edges_by_type(res.edges).items():
                writer.write_edges(rel_type, group)
                counts["edges"] += len(group)

    def _ingest_documents(self, cfg: IngestionConfig, writer: CsvExportWriter,
                          counts: dict) -> None:
        if not cfg.document_paths:
            return
        logger.info("Analyzing %d document(s)", len(cfg.document_paths))
        analyzer = DocumentAnalyzer()
        for doc_path in cfg.document_paths:
            try:
                source_id = Path(doc_path).stem
                res = analyzer.analyze_file(doc_path, source_id=source_id,
                                            doc_type=cfg.doc_type)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Failed to analyze document %s: %s", doc_path, exc)
                continue
            if res.chunks:
                writer.write_nodes("Document", res.chunks)
                counts["documents"] += len(res.chunks)

    def _ingest_bytecode(self, cfg: IngestionConfig, writer: CsvExportWriter,
                         counts: dict) -> None:
        if not (cfg.bytecode_classpath and cfg.soot_jar_path):
            return
        if not cfg.entrypoints:
            logger.warning(
                "--bytecode が指定されましたがエントリーポイントが未指定です。"
                "解析に時間がかかる可能性があります。"
            )
        logger.info("Analyzing bytecode via Soot (entrypoints=%d, cg=%s)",
                    len(cfg.entrypoints), cfg.cg_algorithm)
        analyzer = SootAnalyzer(soot_jar_path=cfg.soot_jar_path)
        result = analyzer.analyze(
            cfg.bytecode_classpath,
            entrypoints=cfg.entrypoints,
            cg_algorithm=cfg.cg_algorithm,
        )
        if result.error:
            logger.warning("Soot analysis failed: %s", result.error)
            return
        for rel_type, group in _group_edges_by_type(result.edges).items():
            writer.write_edges(rel_type, group)
            counts["edges"] += len(group)

    @staticmethod
    def _extract_declares_edges(result) -> list[GraphEdge]:
        edges: list[GraphEdge] = []
        for method in result.methods:
            class_id = method.id.split("#")[0]
            edges.append(GraphEdge(source_id=class_id, target_id=method.id, type="DECLARES"))
        for variable in result.variables:
            class_id = variable.id.split("#")[0]
            edges.append(GraphEdge(source_id=class_id, target_id=variable.id, type="DECLARES"))
        return edges
```

- [ ] **Step 4: テスト実行（PASS を確認）**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_ingestion_pipeline.py -v`
Expected: 8 passed

- [ ] **Step 5: 既存全テストでリグレッションがないか確認**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/ -v --ignore=tests/unit/test_graphrag_cli.py`

(`test_graphrag_cli.py` は Task 8 で更新するため一旦除外)

Expected: 0 failures（test_graphrag_cli は除外して、それ以外は全部通る）

- [ ] **Step 6: コミット**

```bash
git add pipeline/ingestion_pipeline.py tests/unit/test_ingestion_pipeline.py
git commit -m "refactor(pipeline): output to CSV, drop EmbeddingService dependency"
```

---

## Task 6: `pipeline/embed_pipeline.py` の実装

Neo4j 上の `embedding IS NULL` ノードを走査し、Embedding を埋める。

**Files:**
- Create: `pipeline/embed_pipeline.py`
- Create: `tests/unit/test_embed_pipeline.py`

- [ ] **Step 1: テストを書く**

```python
# tests/unit/test_embed_pipeline.py
"""Unit tests for EmbedPipeline."""

from unittest.mock import MagicMock

import pytest

from pipeline.embed_pipeline import (
    SUPPORTED_TYPES,
    EmbedConfig,
    EmbedPipeline,
)


def _make_client():
    c = MagicMock()
    c.run_query = MagicMock(return_value=[])
    c.run_write = MagicMock()
    return c


def _make_embedder(dim: int = 4):
    e = MagicMock()
    e.embed_batch = MagicMock(side_effect=lambda texts: [[0.1] * dim for _ in texts])
    return e


def test_supported_types_match_text_builders():
    from embedder.text_builder import TEXT_BUILDERS
    assert set(SUPPORTED_TYPES) == set(TEXT_BUILDERS.keys())


def test_run_processes_each_supported_type_when_no_filter():
    client = _make_client()
    # First fetch: 1 row, second fetch: 0 rows -> exit loop
    client.run_query.side_effect = [
        [{"id": "a", "props": {"name": "A", "package": "p"}}], [],
    ] * len(SUPPORTED_TYPES)

    embedder = _make_embedder()
    pipeline = EmbedPipeline(client, embedder, EmbedConfig())
    report = pipeline.run()

    # one batch processed per type
    assert sum(report.embedded.values()) == len(SUPPORTED_TYPES)
    # embed_batch called once per type
    assert embedder.embed_batch.call_count == len(SUPPORTED_TYPES)


def test_types_filter_only_processes_requested_labels():
    client = _make_client()
    client.run_query.side_effect = [
        [{"id": "m1", "props": {"name": "m", "signature": "m():void"}}], [],
    ]
    embedder = _make_embedder()
    pipeline = EmbedPipeline(client, embedder, EmbedConfig(types=["Method"]))
    report = pipeline.run()

    assert report.embedded == {"Method": 1}
    # Only one type queried -> run_query called for Method only (twice: fetch + empty)
    assert client.run_query.call_count == 2


def test_reembed_clears_embedding_then_processes_all():
    """reembed=True must first NULL out existing embedding for the label."""
    client = _make_client()
    # First, the clear write; then a fetch with 1 row; then empty.
    client.run_query.side_effect = [
        [{"id": "a", "props": {"name": "A", "package": "p"}}], [],
    ]
    embedder = _make_embedder()
    pipeline = EmbedPipeline(
        client, embedder, EmbedConfig(types=["Class"], reembed=True),
    )
    pipeline.run()

    # First write call should be the SET embedding = NULL
    first_write_cypher = client.run_write.call_args_list[0].args[0]
    assert "SET n.embedding = NULL" in first_write_cypher
    assert "MATCH (n:Class)" in first_write_cypher


def test_fetch_filters_to_embedding_is_null_by_default():
    client = _make_client()
    client.run_query.side_effect = [[]]
    embedder = _make_embedder()
    EmbedPipeline(client, embedder, EmbedConfig(types=["Method"])).run()

    cypher = client.run_query.call_args_list[0].args[0]
    assert "WHERE n.embedding IS NULL" in cypher
    assert "MATCH (n:Method)" in cypher


def test_writes_vector_back_to_matching_node():
    client = _make_client()
    client.run_query.side_effect = [
        [{"id": "m1", "props": {"name": "m", "signature": "m():void"}}], [],
    ]
    embedder = _make_embedder(dim=4)
    EmbedPipeline(client, embedder, EmbedConfig(types=["Method"])).run()

    # The write call payload must include id and vec
    write_calls = client.run_write.call_args_list
    # last write should be the SET embedding
    last = write_calls[-1]
    assert "SET n.embedding = item.vec" in last.args[0]
    assert last.args[1]["items"] == [{"id": "m1", "vec": [0.1] * 4}]


def test_embedding_failure_recorded_and_does_not_crash():
    client = _make_client()
    client.run_query.side_effect = [
        [{"id": "x", "props": {"name": "x", "signature": "x():void"}}], [],
    ]
    embedder = _make_embedder()
    embedder.embed_batch.side_effect = RuntimeError("API down")
    pipeline = EmbedPipeline(
        client, embedder, EmbedConfig(types=["Method"]),
    )
    report = pipeline.run()

    assert report.failed.get("Method", 0) == 1
    # Should not have written embeddings back
    set_calls = [c for c in client.run_write.call_args_list
                 if "SET n.embedding = item.vec" in c.args[0]]
    assert set_calls == []


def test_unknown_type_filter_is_skipped(caplog):
    client = _make_client()
    embedder = _make_embedder()
    pipeline = EmbedPipeline(client, embedder, EmbedConfig(types=["Unknown"]))
    report = pipeline.run()
    assert report.embedded == {}
    client.run_query.assert_not_called()
```

- [ ] **Step 2: テスト実行（FAIL を確認）**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_embed_pipeline.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: 実装**

```python
# pipeline/embed_pipeline.py
"""Backfill embedding vectors onto graph nodes that lack them."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from embedder.embedding_service import EmbeddingService
from embedder.text_builder import TEXT_BUILDERS
from graph.neo4j_client import Neo4jClient

logger = logging.getLogger(__name__)

SUPPORTED_TYPES = ["Class", "Method", "Variable", "Table", "Column", "Document"]


@dataclass
class EmbedConfig:
    types: list[str] | None = None
    reembed: bool = False
    batch_size: int = 100


@dataclass
class EmbedReport:
    embedded: dict[str, int] = field(default_factory=dict)
    failed: dict[str, int] = field(default_factory=dict)


class EmbedPipeline:
    def __init__(self, client: Neo4jClient, embedder: EmbeddingService,
                 config: EmbedConfig) -> None:
        self._client = client
        self._embedder = embedder
        self._config = config

    def run(self) -> EmbedReport:
        report = EmbedReport()
        targets = self._config.types or SUPPORTED_TYPES
        for label in targets:
            if label not in TEXT_BUILDERS:
                logger.warning("Unknown label %r; skipping", label)
                continue
            self._process_label(label, report)
        return report

    # ------------------------------------------------------------------

    def _process_label(self, label: str, report: EmbedReport) -> None:
        if self._config.reembed:
            logger.info("reembed=True: clearing existing embeddings for %s", label)
            self._client.run_write(
                f"MATCH (n:{label}) SET n.embedding = NULL"
            )

        builder = TEXT_BUILDERS[label]
        total = 0
        while True:
            rows = self._fetch_candidates(label)
            if not rows:
                break
            texts = [builder(row["props"]) for row in rows]
            try:
                vectors = self._embedder.embed_batch(texts)
            except Exception as exc:  # noqa: BLE001
                logger.exception("embed_batch failed for %s: %s", label, exc)
                report.failed[label] = report.failed.get(label, 0) + len(rows)
                return
            items = [{"id": r["id"], "vec": v} for r, v in zip(rows, vectors)]
            self._client.run_write(
                f"UNWIND $items AS item "
                f"MATCH (n:{label} {{id: item.id}}) "
                f"SET n.embedding = item.vec",
                {"items": items},
            )
            total += len(items)

        if total > 0:
            report.embedded[label] = total
            logger.info("Embedded %s %s nodes", total, label)

    def _fetch_candidates(self, label: str) -> list[dict]:
        cypher = (
            f"MATCH (n:{label}) "
            f"WHERE n.embedding IS NULL "
            f"RETURN n.id AS id, properties(n) AS props "
            f"LIMIT $limit"
        )
        return self._client.run_query(cypher, {"limit": self._config.batch_size})
```

- [ ] **Step 4: テスト実行（PASS を確認）**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_embed_pipeline.py -v`
Expected: 8 passed

- [ ] **Step 5: コミット**

```bash
git add pipeline/embed_pipeline.py tests/unit/test_embed_pipeline.py
git commit -m "feat(pipeline): add EmbedPipeline for backfilling node embeddings"
```

---

## Task 7: `graphrag.py` CLI 再構成 — `ingest`/`load`/`embed`

`ingest` を CSV 出力モードに変更し、`load` / `embed` サブコマンドを追加する。

**Files:**
- Modify: `graphrag.py`
- Modify: `tests/unit/test_graphrag_cli.py`

- [ ] **Step 1: 新 CLI のテストを追加（既存の ingest テストは書き直し）**

`tests/unit/test_graphrag_cli.py` を読んでから、 `ingest`/`load`/`embed` の挙動をモックでテストする。既存の `ingest` テストブロックを置換し、`load`/`embed` の新規ブロックを追加する。

```python
# tests/unit/test_graphrag_cli.py（追加・変更分のみ抜粋）

"""CLI behavior tests for ingest / load / embed."""

import sys
from unittest.mock import patch, MagicMock

import pytest

from graphrag import build_parser, cmd_embed, cmd_ingest, cmd_load


# ---- ingest ----

def test_ingest_requires_out_dir(capsys):
    parser = build_parser()
    with pytest.raises(SystemExit):
        parser.parse_args(["ingest", "--java-src", "/x"])


def test_ingest_requires_at_least_one_input(tmp_path, capsys):
    parser = build_parser()
    args = parser.parse_args(["ingest", "--out", str(tmp_path)])
    with pytest.raises(SystemExit):
        cmd_ingest(args)
    err = capsys.readouterr().err
    assert "取り込む対象" in err


def test_ingest_invokes_pipeline_with_out_dir(tmp_path):
    parser = build_parser()
    args = parser.parse_args([
        "ingest", "--out", str(tmp_path), "--java-src", "/src",
    ])
    with patch("pipeline.ingestion_pipeline.IngestionPipeline") as Pipe:
        Pipe.return_value.run.return_value = {
            "classes": 1, "methods": 1, "variables": 0,
            "tables": 0, "columns": 0, "documents": 0, "edges": 1,
        }
        cmd_ingest(args)
    Pipe.assert_called_once()
    config = Pipe.call_args.args[0]
    assert config.out_dir == str(tmp_path)
    assert config.java_source_dir == "/src"


def test_ingest_no_neo4j_or_openai_clients_constructed(tmp_path):
    """ingest must run without Neo4j or OpenAI credentials."""
    parser = build_parser()
    args = parser.parse_args(["ingest", "--out", str(tmp_path), "--java-src", "/src"])
    with patch("pipeline.ingestion_pipeline.IngestionPipeline") as Pipe, \
         patch("graph.neo4j_client.Neo4jClient") as NEO, \
         patch("embedder.embedding_service.EmbeddingService") as EMB:
        Pipe.return_value.run.return_value = {
            "classes": 0, "methods": 0, "variables": 0,
            "tables": 0, "columns": 0, "documents": 0, "edges": 0,
        }
        cmd_ingest(args)
    NEO.assert_not_called()
    EMB.assert_not_called()


# ---- load ----

def test_load_calls_csv_loader_with_export_dir(tmp_path):
    parser = build_parser()
    args = parser.parse_args(["load", str(tmp_path), "--batch-size", "500"])

    fake_client = MagicMock()
    with patch("graph.neo4j_client.Neo4jClient") as NEO, \
         patch("graph.csv_loader.CsvLoader") as LOAD:
        NEO.return_value.__enter__.return_value = fake_client
        report = MagicMock()
        report.nodes_loaded = {"Class": 5}
        report.edges_loaded = {"DECLARES": 5}
        report.failed_batches = []
        LOAD.return_value.load_all.return_value = report
        cmd_load(args)

    LOAD.assert_called_once()
    assert LOAD.call_args.kwargs.get("batch_size", LOAD.call_args.args[1] if len(LOAD.call_args.args) > 1 else None) == 500
    LOAD.return_value.load_all.assert_called_once()


# ---- embed ----

def test_embed_with_no_args_processes_all_types():
    parser = build_parser()
    args = parser.parse_args(["embed"])

    with patch("pipeline.embed_pipeline.EmbedPipeline") as EMP, \
         patch("graph.neo4j_client.Neo4jClient") as NEO, \
         patch("embedder.embedding_service.EmbeddingService") as EMB:
        EMP.return_value.run.return_value = MagicMock(
            embedded={"Method": 10}, failed={},
        )
        cmd_embed(args)

    cfg = EMP.call_args.args[2]
    assert cfg.types is None
    assert cfg.reembed is False


def test_embed_with_types_and_reembed():
    parser = build_parser()
    args = parser.parse_args(["embed", "--types", "Method", "Column", "--reembed"])

    with patch("pipeline.embed_pipeline.EmbedPipeline") as EMP, \
         patch("graph.neo4j_client.Neo4jClient") as NEO, \
         patch("embedder.embedding_service.EmbeddingService") as EMB:
        EMP.return_value.run.return_value = MagicMock(embedded={}, failed={})
        cmd_embed(args)

    cfg = EMP.call_args.args[2]
    assert cfg.types == ["Method", "Column"]
    assert cfg.reembed is True
```

(既存の `test_graphrag_cli.py` 内の旧 ingest テストは、`out_dir` 必須化と Embedding/Neo4j 接続削除に合わせて削除/置換すること。)

- [ ] **Step 2: テスト実行（FAIL を確認）**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_graphrag_cli.py -v`
Expected: 新テストが FAIL、旧テスト（旧シグネチャ依存）も FAIL

- [ ] **Step 3: `graphrag.py` を更新**

主要変更箇所のみ示す（既存の他関数・パーサ部分は維持）。

```python
# graphrag.py — 関連箇所のみ

def cmd_ingest(args: argparse.Namespace) -> None:
    from pipeline.ingestion_pipeline import IngestionConfig, IngestionPipeline
    from pipeline.entrypoints_file import load_entrypoints_file

    if not any([args.java_src, args.ddl_dir, args.doc_files, args.bytecode]):
        print("エラー: 取り込む対象を少なくとも1つ指定してください。", file=sys.stderr)
        print("  --java-src, --ddl-dir, --doc, --bytecode のいずれかを指定してください。")
        sys.exit(1)

    entrypoints: list[str] = list(args.entrypoints)
    if args.entrypoints_file:
        file_entries = load_entrypoints_file(args.entrypoints_file)
        for cls in file_entries:
            if not _CLASS_NAME_RE.match(cls):
                print(f"エラー: エントリーポイントファイル内の不正なクラス名: {cls!r}",
                      file=sys.stderr)
                sys.exit(1)
        entrypoints.extend(file_entries)

    seen: set[str] = set()
    dedupe_entrypoints: list[str] = []
    for cls in entrypoints:
        if cls not in seen:
            seen.add(cls)
            dedupe_entrypoints.append(cls)

    config = IngestionConfig(
        out_dir=args.out,
        java_source_dir=args.java_src,
        ddl_dir=args.ddl_dir,
        document_paths=args.doc_files,
        doc_type=args.doc_type,
        schema_name=args.schema,
        bytecode_classpath=args.bytecode,
        soot_jar_path=args.soot_jar,
        entrypoints=dedupe_entrypoints,
        cg_algorithm=args.cg_algorithm,
    )

    print("解析パイプラインを開始します...")
    if args.java_src:
        print(f"  Javaソース: {args.java_src}")
    if args.ddl_dir:
        print(f"  DDLディレクトリ: {args.ddl_dir}")
    if args.doc_files:
        print(f"  ドキュメント: {', '.join(args.doc_files)}")
    if args.bytecode:
        print(f"  バイトコード: {args.bytecode}")
    if dedupe_entrypoints:
        print(f"  エントリーポイント: {len(dedupe_entrypoints)} 件 ({args.cg_algorithm})")
    print(f"  出力先: {args.out}")
    print()

    try:
        pipeline = IngestionPipeline(config)
        summary = pipeline.run()
    except Exception as e:
        print(f"エラー: {e}", file=sys.stderr)
        sys.exit(1)

    print("解析完了:")
    print(f"  クラス     : {summary['classes']:>6}")
    print(f"  メソッド   : {summary['methods']:>6}")
    print(f"  テーブル   : {summary['tables']:>6}")
    print(f"  カラム     : {summary['columns']:>6}")
    print(f"  ドキュメント: {summary['documents']:>6}")
    print(f"  エッジ     : {summary['edges']:>6}")
    print()
    print(f"次のステップ: python graphrag.py load {args.out}")


def cmd_load(args: argparse.Namespace) -> None:
    from pathlib import Path
    from config.settings import get_settings
    from graph.csv_loader import CsvLoader
    from graph.neo4j_client import Neo4jClient

    s = get_settings()
    print(f"Neo4j に投入中: {args.export_dir}")
    try:
        with Neo4jClient(s.neo4j_uri, s.neo4j_username, s.neo4j_password) as client:
            loader = CsvLoader(client, batch_size=args.batch_size)
            report = loader.load_all(Path(args.export_dir))
    except Exception as e:
        print(f"エラー: {e}", file=sys.stderr)
        sys.exit(1)

    print("ロード完了:")
    for label, n in report.nodes_loaded.items():
        print(f"  {label:<10}: {n:>6}")
    for rtype, n in report.edges_loaded.items():
        print(f"  [{rtype}]   : {n:>6}")
    if report.failed_batches:
        print(f"失敗バッチ: {len(report.failed_batches)} 件", file=sys.stderr)
        for b in report.failed_batches[:5]:
            print(f"  - {b}", file=sys.stderr)
        sys.exit(2)


def cmd_embed(args: argparse.Namespace) -> None:
    from config.settings import get_settings
    from embedder.embedding_service import EmbeddingService
    from graph.neo4j_client import Neo4jClient
    from pipeline.embed_pipeline import EmbedConfig, EmbedPipeline

    s = get_settings()
    embedder = EmbeddingService(
        api_key=s.llm_api_key, base_url=s.llm_base_url,
        model=s.embedding_model, batch_size=s.embedding_batch_size,
    )
    config = EmbedConfig(types=args.types, reembed=args.reembed)

    try:
        with Neo4jClient(s.neo4j_uri, s.neo4j_username, s.neo4j_password) as client:
            pipeline = EmbedPipeline(client, embedder, config)
            report = pipeline.run()
    except Exception as e:
        print(f"エラー: {e}", file=sys.stderr)
        sys.exit(1)

    print("Embedding 完了:")
    for label, n in report.embedded.items():
        print(f"  {label:<10}: {n:>6}")
    if any(report.failed.values()):
        print("失敗:", file=sys.stderr)
        for label, n in report.failed.items():
            print(f"  {label}: {n}", file=sys.stderr)
        sys.exit(2)
```

そして `build_parser()` 内の修正点：

```python
    # --- ingest ---
    p_ingest = subparsers.add_parser(
        "ingest", ...
    )
    p_ingest.add_argument("--out", metavar="DIR", required=True,
        help="解析結果の CSV 出力先ディレクトリ（必須）")
    # 既存の --java-src, --ddl-dir, --doc, ..., --cg-algorithm はそのまま残す

    # --- load ---
    p_load = subparsers.add_parser(
        "load",
        help="ingest が出力した CSV を Neo4j に投入する",
        description="ingest --out で生成された CSV を Bolt 経由で Neo4j に投入します。",
    )
    p_load.add_argument("export_dir", metavar="DIR",
        help="ingest --out で指定したディレクトリ")
    p_load.add_argument("--batch-size", type=int, default=1000, metavar="N",
        help="UNWIND バッチサイズ (デフォルト: 1000)")

    # --- embed ---
    p_embed = subparsers.add_parser(
        "embed",
        help="Neo4j 上の embedding 未設定ノードに Embedding を付与する",
        description="Neo4j 上のノードのうち embedding が未設定のものを走査し、"
                    "Embedding ベクトルを生成して書き戻します。",
    )
    p_embed.add_argument("--types", nargs="+", metavar="TYPE",
        choices=["Class", "Method", "Variable", "Table", "Column", "Document"],
        help="対象ノード種別（指定しない場合は全種別）")
    p_embed.add_argument("--reembed", action="store_true",
        help="既存の Embedding も再生成する（モデル変更時用）")
```

そして `dispatch` 辞書も更新：
```python
    dispatch = {"setup": cmd_setup, "ingest": cmd_ingest,
                "load": cmd_load, "embed": cmd_embed,
                "query": cmd_query, "analyze": cmd_analyze}
```

- [ ] **Step 4: テスト実行（PASS を確認）**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_graphrag_cli.py -v`
Expected: 全 PASS

- [ ] **Step 5: 全テスト走らせる**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/ -v`
Expected: Task 9 で扱う `test_semantic_search.py` 以外は全て PASS

- [ ] **Step 6: コミット**

```bash
git add graphrag.py tests/unit/test_graphrag_cli.py
git commit -m "feat(cli): split ingest into ingest/load/embed three-stage flow"
```

---

## Task 8: クエリ層で Embedding 未設定を検出する

`semantic_search.py` のクエリ実行前に「対象種別に embedding が 0 件しか無い」場合を検出し、`MissingEmbeddingsError` を送出。`cmd_query` で捕捉して `graphrag.py embed` 実行を促す。

**Files:**
- Modify: `query_engine/semantic_search.py`
- Modify: `tests/unit/test_semantic_search.py`
- Modify: `graphrag.py` (cmd_query で捕捉)

- [ ] **Step 1: テストを書く**

```python
# tests/unit/test_semantic_search.py — 追記

from query_engine.semantic_search import (
    MissingEmbeddingsError,
    SemanticSearch,
)


def test_search_raises_missing_embeddings_error_when_no_node_has_embedding():
    client = MagicMock()
    # coverage query: every node lacks embedding
    client.run_query.return_value = [{"total": 10, "missing": 10}]
    embedder = MagicMock()
    embedder.embed_text.return_value = [0.1] * 4

    searcher = SemanticSearch(client, embedder)
    with pytest.raises(MissingEmbeddingsError) as exc:
        searcher.search("query", node_types=["Method"])
    assert "Method" in str(exc.value)
    assert "embed" in str(exc.value)


def test_search_proceeds_when_some_embeddings_exist():
    """Partial coverage is fine; only fully-empty triggers the error."""
    client = MagicMock()
    # First call: coverage check (10/2 missing). Subsequent: vector search returns [].
    client.run_query.side_effect = [
        [{"total": 10, "missing": 2}],  # coverage
        [],  # actual vector search
    ]
    embedder = MagicMock()
    embedder.embed_text.return_value = [0.1] * 4

    searcher = SemanticSearch(client, embedder)
    results = searcher.search("query", node_types=["Method"])
    assert results == []


def test_search_skips_coverage_check_when_no_types_have_data():
    """If a label has zero nodes, do not raise — nothing to embed."""
    client = MagicMock()
    client.run_query.side_effect = [
        [{"total": 0, "missing": 0}],  # coverage
        [],
    ]
    embedder = MagicMock()
    embedder.embed_text.return_value = [0.1] * 4
    searcher = SemanticSearch(client, embedder)
    # Should not raise even though missing == total == 0
    results = searcher.search("query", node_types=["Method"])
    assert results == []
```

- [ ] **Step 2: テスト実行（FAIL を確認）**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_semantic_search.py -v`
Expected: 3 FAIL — `ImportError: MissingEmbeddingsError` 等

- [ ] **Step 3: `query_engine/semantic_search.py` を改修**

`search()` の冒頭にカバレッジチェックを追加する。既存の `search` 実装の前後関係を保ちつつ、以下を挿入する。

```python
# query_engine/semantic_search.py — 追加分

class MissingEmbeddingsError(RuntimeError):
    """Raised when one or more requested node types have no embedded nodes."""


class SemanticSearch:
    # ... existing INDEX_MAP, __init__ ...

    def search(self, query: str, node_types: list[str] | None = None,
               top_k: int = 10) -> list[SearchResult]:
        types_to_search = node_types if node_types is not None else list(self.INDEX_MAP.keys())

        # Coverage check: raise if some labels exist with rows but zero embeddings.
        missing_labels = self._labels_with_no_embeddings(types_to_search)
        if missing_labels:
            raise MissingEmbeddingsError(
                f"以下のノード種別で embedding が未設定です: {', '.join(missing_labels)}. "
                f"`python graphrag.py embed --types {' '.join(missing_labels)}` "
                f"を実行してください。"
            )

        embedding = self._embedder.embed_text(query)
        # ... existing search logic ...

    def _labels_with_no_embeddings(self, labels: list[str]) -> list[str]:
        out: list[str] = []
        for label in labels:
            rows = self._client.run_query(
                f"MATCH (n:{label}) "
                f"RETURN count(n) AS total, "
                f"count(CASE WHEN n.embedding IS NULL THEN 1 END) AS missing"
            )
            if not rows:
                continue
            total = rows[0]["total"]
            missing = rows[0]["missing"]
            if total > 0 and missing == total:
                out.append(label)
        return out
```

- [ ] **Step 4: テスト実行（PASS を確認）**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_semantic_search.py -v`
Expected: 全 PASS（既存テストも通る — 既存テストが該当の `run_query.return_value` の最初の応答を「カバレッジチェック」として消費する形に調整する必要がある可能性があるため、必要に応じて修正）

(注: 既存のテストが `run_query` のレスポンスを直接モックしている場合、新たに最初にカバレッジクエリが入ることで `call_args_list` の順序が変わる。`side_effect` をリストで設定しているテストは、先頭に `[{"total": 1, "missing": 0}]` を追加する必要がある。修正時は当該テストを順に書き直す。)

- [ ] **Step 5: `cmd_query` で `MissingEmbeddingsError` を捕捉**

`graphrag.py` の `cmd_query` の `try/except` に追加：

```python
    except MissingEmbeddingsError as me:
        print(f"エラー: {me}", file=sys.stderr)
        sys.exit(3)
    except Exception as e:
        print(f"エラー: {e}", file=sys.stderr)
        sys.exit(1)
```

`MissingEmbeddingsError` の import を `cmd_query` 内の import 群に追加する。

- [ ] **Step 6: 全テストを実行**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/ -v`
Expected: 全 PASS

- [ ] **Step 7: コミット**

```bash
git add query_engine/semantic_search.py graphrag.py tests/unit/test_semantic_search.py
git commit -m "feat(query): detect missing embeddings and prompt user to run embed"
```

---

## Task 9: e2e 統合テスト (mocked Neo4j)

実 Neo4j に依存せず、`CsvExportWriter` → `CsvLoader` の経路と `EmbedPipeline` の連動を確認する。

**Files:**
- Create: `tests/integration/test_ingest_load_embed.py`

- [ ] **Step 1: テストを書く**

```python
# tests/integration/test_ingest_load_embed.py
"""End-to-end: ingest writes CSV; load streams Cypher; embed processes results.

Neo4j is mocked. We verify that the artifact contract between stages is
self-consistent (manifest, columns, ids).
"""

import csv
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

from graph.csv_loader import CsvLoader
from graph.models import ClassNode, GraphEdge, MethodNode
from pipeline.embed_pipeline import EmbedConfig, EmbedPipeline


def test_ingest_load_embed_artifacts_are_self_consistent(tmp_path: Path):
    """Smoke: write minimal CSV, load it through mocked client, then embed."""
    from analyzers.treesitter_analyzer import AnalysisResult
    from pipeline.ingestion_pipeline import IngestionConfig, IngestionPipeline

    cls = ClassNode(id="com.example.A", name="A", qualified_name="com.example.A",
                   type="class", file_path="A.java", package="com.example")
    meth = MethodNode(id="com.example.A#m()", name="m",
                      qualified_name="com.example.A#m", signature="m():void",
                      return_type="void")
    ts_result = AnalysisResult(classes=[cls], methods=[meth], variables=[],
                               file_path="A.java")

    # 1. ingest
    with patch("pipeline.ingestion_pipeline.TreeSitterAnalyzer") as TS:
        TS.return_value.analyze_directory.return_value = [ts_result]
        cfg = IngestionConfig(out_dir=str(tmp_path), java_source_dir="/src")
        summary = IngestionPipeline(cfg).run()

    assert summary == {
        "classes": 1, "methods": 1, "variables": 0,
        "tables": 0, "columns": 0, "documents": 0, "edges": 2,
    }

    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert set(manifest["files"]) == {
        "nodes_class.csv", "nodes_method.csv", "edges_DECLARES.csv",
    }

    # 2. load via mocked client
    client = MagicMock()
    loader = CsvLoader(client, batch_size=10)
    report = loader.load_all(tmp_path)

    assert report.nodes_loaded == {"Class": 1, "Method": 1}
    assert report.edges_loaded == {"DECLARES": 2}
    # Total auto-commit calls: 2 node files + 1 edge file = 3
    assert client.run_write_auto_commit.call_count == 3
    # Cypher contains IN TRANSACTIONS
    for c in client.run_write_auto_commit.call_args_list:
        assert "IN TRANSACTIONS OF 10 ROWS" in c.args[0]

    # 3. embed (mocked: client returns the two nodes; embedder returns vectors)
    embed_client = MagicMock()
    embed_client.run_query.side_effect = [
        [{"id": "com.example.A#m()", "props": {"name": "m", "signature": "m():void"}}],
        [],  # next fetch is empty
    ]
    embedder = MagicMock()
    embedder.embed_batch.return_value = [[0.1, 0.2, 0.3]]
    embed_report = EmbedPipeline(
        embed_client, embedder, EmbedConfig(types=["Method"])
    ).run()
    assert embed_report.embedded == {"Method": 1}
```

- [ ] **Step 2: テスト実行**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/integration/test_ingest_load_embed.py -v`
Expected: PASS

- [ ] **Step 3: 全テストでリグレッションが無いことを最終確認**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/ -v`
Expected: 全 PASS

- [ ] **Step 4: コミット**

```bash
git add tests/integration/test_ingest_load_embed.py
git commit -m "test(integration): e2e ingest -> load -> embed with mocked Neo4j"
```

---

## Task 10: ドキュメント更新（README + DESIGN）

**Files:**
- Modify: `README.md`
- Modify: `DESIGN.md`

- [ ] **Step 1: `README.md` セクション 8.4 を 3 段階に書き換え**

該当箇所（旧 `ingest` 例の `--java-src` 系コマンド一式）を以下のように書き換える。

```markdown
### 8.4 データの取り込み（3段階）

`ingest` → `load` → `embed` の3段階で取り込みます。

#### Step 1: 解析と CSV 出力（Neo4j・OpenAI 不要）

```bash
python graphrag.py ingest --out ./build/ingest-$(date +%Y%m%d) \
    --java-src ./src/main/java \
    --ddl-dir ./db/ddl \
    --doc docs/requirements.md \
    --doc docs/design.md \
    --schema MYAPP \
    --bytecode ./target/classes \
    --soot-jar ./javalib/call-graph-exporter/target/call-graph-exporter.jar \
    --entrypoints-file ./entrypoints.txt
```

出力例:

```
解析完了:
  クラス     :    312
  メソッド   :   1840
  テーブル   :     45
  カラム     :    380
  ドキュメント:     92
  エッジ     :   4210

次のステップ: python graphrag.py load ./build/ingest-2026-05-12
```

#### Step 2: Neo4j に投入

```bash
python graphrag.py load ./build/ingest-20260512
# --batch-size 1000 (デフォルト)
```

ネットワーク上の Neo4j（Aura や別ホスト）にもそのまま動きます。CSV は Python 側で 1000 行ずつ読み、Bolt 経由で `UNWIND ... CALL { ... } IN TRANSACTIONS OF 1000 ROWS` で投入します。

#### Step 3: Embedding を付与（任意）

```bash
# 全種別の embedding が未設定なノードを処理
python graphrag.py embed

# 種別を絞る (コスト管理用)
python graphrag.py embed --types Method Column

# モデル変更後に全件再生成
python graphrag.py embed --reembed
```

`embed` を実行しないと `query`（ベクトル検索）は使えませんが、Neo4j Browser での構造クエリ（Cypher）は問題なく動きます。
```

末尾の付録に「旧コマンドからの移行」を追記：

```markdown
### 9. 旧 `ingest` からの移行

| 旧 (1コマンド)                                                          | 新 (3段階)                                                              |
|---|---|
| `python graphrag.py ingest --java-src ./src --ddl-dir ./db`         | `python graphrag.py ingest --out ./build/out --java-src ./src --ddl-dir ./db`<br>`python graphrag.py load ./build/out`<br>`python graphrag.py embed` |
```

- [ ] **Step 2: `DESIGN.md` 第 4 章に CSV 中間形式の節を追加**

第 4 章「パイプライン設計」の末尾に節を追加する：

```markdown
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
```

- [ ] **Step 3: README / DESIGN の整合性確認**

```bash
# サブコマンドが --help で出ることを確認
PYTHONPATH=. .venv/bin/python3 graphrag.py --help
PYTHONPATH=. .venv/bin/python3 graphrag.py load --help
PYTHONPATH=. .venv/bin/python3 graphrag.py embed --help
```

- [ ] **Step 4: コミット**

```bash
git add README.md DESIGN.md
git commit -m "docs: update README and DESIGN for ingest/load/embed 3-stage flow"
```

---

## Self-Review チェックリスト

実装完了時に以下を確認すること：

- [ ] `Neo4jClient.run_write_auto_commit` が `session.run` を直接使い `execute_write` を経由しないこと
- [ ] `CsvExportWriter` がノード未書き込みでも `manifest.json` を出力すること
- [ ] `CsvLoader` がノードを全てロード後にエッジをロードすること
- [ ] `EmbedPipeline` が `--reembed` 時にまず `embedding = NULL` をクリアすること
- [ ] `cmd_ingest` が Neo4j / OpenAI のいずれにも接続しないこと
- [ ] `cmd_load` の `--batch-size` が Cypher の `IN TRANSACTIONS OF N ROWS` の `N` に反映されること
- [ ] `semantic_search.search()` が embeddings 全件未設定時に `MissingEmbeddingsError` を投げること
- [ ] `pytest tests/ -v` が全 PASS すること
