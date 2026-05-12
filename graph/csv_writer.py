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
from contextlib import ExitStack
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


# KNOWN LIMITATION: ';' inside element values is escaped to '\;', but the
# Cypher decoder in CsvLoader splits on ';' BEFORE unescaping, so values
# containing a literal ';' round-trip incorrectly. Rare in practice (Java
# annotation strings or parameter type names rarely contain ';').
# Tracked as future work.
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
                elif v is None:
                    row.append("")
                elif c in bool_cols:
                    row.append("true" if v else "false")
                else:
                    row.append(_escape_scalar(str(v)))
            of.writer.writerow(row)
            of.rows += 1

    def write_edges(self, rel_type: str, edges: Iterable[GraphEdge]) -> None:
        if rel_type not in EDGE_SCHEMAS:
            raise ValueError(f"Unknown edge type: {rel_type!r}")
        cols = EDGE_SCHEMAS[rel_type]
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
        self._closed = True
        try:
            with ExitStack() as stack:
                for of in self._node_files.values():
                    stack.callback(of.file.close)
                for of in self._edge_files.values():
                    stack.callback(of.file.close)
            # All file handles now closed cleanly; build manifest
            manifest: dict = {
                "version": "1.0",
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "files": {},
            }
            for label, of in self._node_files.items():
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
                fname = f"edges_{rel_type}.csv"
                manifest["files"][fname] = {
                    "kind": "edge",
                    "type": rel_type,
                    "columns": EDGE_SCHEMAS[rel_type],
                    "integer_columns": EDGE_INTEGER_COLUMNS.get(rel_type, []),
                    "rows": of.rows,
                }
            (self._out_dir / "manifest.json").write_text(
                json.dumps(manifest, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        finally:
            self._node_files.clear()
            self._edge_files.clear()
