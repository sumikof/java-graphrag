"""SQLite-backed store for system-analysis runs."""

from __future__ import annotations

import sqlite3
from pathlib import Path


SCHEMA_PATH = Path(__file__).with_name("schema.sql")


class AnalysisStore:
    """Wraps a single SQLite database for one analysis run."""

    def __init__(self, db_path: Path | str) -> None:
        self._db_path = Path(db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self._db_path)
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.row_factory = sqlite3.Row

    def bootstrap_schema(self) -> None:
        """Apply schema.sql if tables are missing. Idempotent."""
        existing = {
            row[0]
            for row in self._conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        if "analysis_run" in existing:
            return
        sql = SCHEMA_PATH.read_text(encoding="utf-8")
        with self._conn:
            self._conn.executescript(sql)

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "AnalysisStore":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


from analysis.models import (  # noqa: E402
    Run, Domain, Feature, Entrypoint, EntrypointKind,
)


def _row_to_run(row) -> Run:
    return Run(
        id=row["id"], project_root=row["project_root"],
        scope_json=row["scope_json"], status=row["status"],
        model=row["model"], settings_json=row["settings_json"],
        started_at=row["started_at"], finished_at=row["finished_at"],
    )


# Methods added to AnalysisStore — write them as instance methods.
def insert_run(self, run: Run) -> None:
    with self._conn:
        self._conn.execute(
            """INSERT INTO analysis_run
            (id, project_root, scope_json, status, model, settings_json, started_at, finished_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (run.id, run.project_root, run.scope_json, run.status,
             run.model, run.settings_json, run.started_at, run.finished_at),
        )


def get_run(self, run_id: str):
    row = self._conn.execute(
        "SELECT * FROM analysis_run WHERE id = ?", (run_id,)
    ).fetchone()
    return _row_to_run(row) if row else None


def update_run_status(self, run_id: str, *, status: str, finished_at: str | None = None) -> None:
    with self._conn:
        self._conn.execute(
            "UPDATE analysis_run SET status = ?, finished_at = COALESCE(?, finished_at) WHERE id = ?",
            (status, finished_at, run_id),
        )


def insert_domain(self, d: Domain) -> None:
    with self._conn:
        self._conn.execute(
            "INSERT INTO domain (id, run_id, name, package_prefix) VALUES (?, ?, ?, ?)",
            (d.id, d.run_id, d.name, d.package_prefix),
        )


def list_domains(self, run_id: str) -> list[Domain]:
    rows = self._conn.execute(
        "SELECT * FROM domain WHERE run_id = ? ORDER BY name", (run_id,)
    ).fetchall()
    return [Domain(id=r["id"], run_id=r["run_id"], name=r["name"],
                   package_prefix=r["package_prefix"]) for r in rows]


def insert_feature(self, f: Feature) -> None:
    with self._conn:
        self._conn.execute(
            """INSERT INTO feature (id, run_id, domain_id, name, class_signatures)
            VALUES (?, ?, ?, ?, ?)""",
            (f.id, f.run_id, f.domain_id, f.name, f.class_signatures),
        )


def list_features(self, run_id: str, domain_id: str | None = None) -> list[Feature]:
    if domain_id:
        rows = self._conn.execute(
            "SELECT * FROM feature WHERE run_id = ? AND domain_id = ? ORDER BY name",
            (run_id, domain_id),
        ).fetchall()
    else:
        rows = self._conn.execute(
            "SELECT * FROM feature WHERE run_id = ? ORDER BY name", (run_id,)
        ).fetchall()
    return [Feature(id=r["id"], run_id=r["run_id"], domain_id=r["domain_id"],
                    name=r["name"], class_signatures=r["class_signatures"]) for r in rows]


def insert_entrypoint(self, ep: Entrypoint) -> None:
    with self._conn:
        self._conn.execute(
            """INSERT INTO entrypoint
            (id, run_id, domain_id, feature_id, kind, signature, neo4j_node_id)
            VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (ep.id, ep.run_id, ep.domain_id, ep.feature_id,
             ep.kind.value, ep.signature, ep.neo4j_node_id),
        )


def list_entrypoints(self, run_id: str) -> list[Entrypoint]:
    rows = self._conn.execute(
        "SELECT * FROM entrypoint WHERE run_id = ? ORDER BY signature", (run_id,)
    ).fetchall()
    return [Entrypoint(id=r["id"], run_id=r["run_id"], domain_id=r["domain_id"],
                       feature_id=r["feature_id"], kind=EntrypointKind(r["kind"]),
                       signature=r["signature"], neo4j_node_id=r["neo4j_node_id"]) for r in rows]


# Bind as methods on AnalysisStore.
AnalysisStore.insert_run = insert_run
AnalysisStore.get_run = get_run
AnalysisStore.update_run_status = update_run_status
AnalysisStore.insert_domain = insert_domain
AnalysisStore.list_domains = list_domains
AnalysisStore.insert_feature = insert_feature
AnalysisStore.list_features = list_features
AnalysisStore.insert_entrypoint = insert_entrypoint
AnalysisStore.list_entrypoints = list_entrypoints
