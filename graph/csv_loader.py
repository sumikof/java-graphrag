"""Stream CSV exports into Neo4j via implicit-transaction batched writes."""

from __future__ import annotations

import csv
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path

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
            # KNOWN LIMITATION: split happens before replace, so values
            # containing a literal ';' round-trip incorrectly. See csv_writer
            # _encode_array for details. Tracked as future work.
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
                    if self._flush(cypher, batch, label, report):
                        total += len(batch)
                    batch = []
            if batch:
                if self._flush(cypher, batch, label, report):
                    total += len(batch)
        logger.info("Loaded %s rows for %s", total, label)
        return total

    def _flush(self, cypher: str, batch: list[dict], label: str, report: LoadReport) -> bool:
        try:
            self._client.run_write_auto_commit(cypher, {"rows": batch})
            return True
        except Exception as exc:  # noqa: BLE001
            logger.exception("Batch flush failed for %s", label)
            report.failed_batches.append(f"{label}: {exc}")
            return False
