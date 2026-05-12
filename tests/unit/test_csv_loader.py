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


def test_failed_batch_excluded_from_load_count(tmp_path: Path):
    """When a batch fails, it must NOT count toward LoadReport.nodes_loaded."""
    _make_manifest(tmp_path)
    client = MagicMock()
    # Fail every node-batch (Class CSV has 3 rows, batch_size=2 → 2 batches),
    # succeed for edges
    def fail_for_class(cypher, params):
        if "MERGE (n:Class" in cypher:
            raise RuntimeError("simulated class failure")

    client.run_write_auto_commit.side_effect = fail_for_class
    loader = CsvLoader(client, batch_size=2)
    report = loader.load_all(tmp_path)

    # All Class batches failed; report should reflect 0 nodes loaded for Class.
    assert report.nodes_loaded == {"Class": 0}
    # Edges succeeded
    assert report.edges_loaded == {"DECLARES": 2}
    # Two batches failed (3 rows / batch_size=2 → 2 batches)
    assert len(report.failed_batches) == 2
    assert all("Class" in entry for entry in report.failed_batches)
