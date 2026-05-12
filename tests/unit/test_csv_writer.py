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


def test_write_edges_unknown_type_raises(tmp_path: Path):
    with pytest.raises(ValueError, match="Unknown edge type"):
        with CsvExportWriter(tmp_path) as w:
            w.write_edges("NOT_A_REAL_REL", [
                GraphEdge(source_id="a", target_id="b", type="NOT_A_REAL_REL"),
            ])


def test_close_under_file_close_failure_still_closes_remaining_handles(tmp_path: Path, monkeypatch):
    """If one underlying file fails to close, the others must still close."""
    writer = CsvExportWriter(tmp_path)
    # Open two label files
    writer.write_nodes("Class", [
        ClassNode(id="a", name="A", qualified_name="a", type="class",
                  file_path="A.java", package="p"),
    ])
    writer.write_edges("DECLARES", [
        GraphEdge(source_id="a", target_id="a#m", type="DECLARES"),
    ])

    handles = [of.file for of in writer._node_files.values()] + \
              [of.file for of in writer._edge_files.values()]
    assert len(handles) == 2

    # Make the first close raise; the second must still get closed.
    real_close = handles[0].close
    raises_once = {"done": False}

    def boom():
        if not raises_once["done"]:
            raises_once["done"] = True
            real_close()
            raise OSError("simulated disk full")
        real_close()
    handles[0].close = boom

    # close() may raise (ExitStack will surface it), but ALL files must end up closed.
    try:
        writer.close()
    except OSError:
        pass

    for h in handles:
        assert h.closed, f"handle {h} should be closed even after error"
