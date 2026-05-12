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


from analysis.models import Section, Evidence, Level, TargetKind, SectionStatus  # noqa: E402


def _row_to_section(r) -> Section:
    return Section(
        id=r["id"], run_id=r["run_id"], level=Level(r["level"]),
        target_kind=TargetKind(r["target_kind"]), target_id=r["target_id"],
        section_code=r["section_code"], status=SectionStatus(r["status"]),
        content_md=r["content_md"], summary_md=r["summary_md"],
        model=r["model"], tokens_in=r["tokens_in"], tokens_out=r["tokens_out"],
        error=r["error"], created_at=r["created_at"], updated_at=r["updated_at"],
    )


def upsert_section(self, s: Section) -> None:
    with self._conn:
        self._conn.execute(
            """INSERT INTO section
            (id, run_id, level, target_kind, target_id, section_code,
             status, content_md, summary_md, model, tokens_in, tokens_out,
             error, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(run_id, level, target_kind, target_id, section_code)
            DO UPDATE SET
                status=excluded.status,
                content_md=excluded.content_md,
                summary_md=excluded.summary_md,
                model=excluded.model,
                tokens_in=excluded.tokens_in,
                tokens_out=excluded.tokens_out,
                error=excluded.error,
                updated_at=excluded.updated_at
            """,
            (s.id, s.run_id, s.level.value, s.target_kind.value, s.target_id,
             s.section_code, s.status.value, s.content_md, s.summary_md,
             s.model, s.tokens_in, s.tokens_out, s.error,
             s.created_at, s.updated_at),
        )


def get_section(self, run_id, level: Level, target_kind: TargetKind,
                target_id: str, section_code: str):
    row = self._conn.execute(
        """SELECT * FROM section
        WHERE run_id = ? AND level = ? AND target_kind = ?
          AND target_id = ? AND section_code = ?""",
        (run_id, level.value, target_kind.value, target_id, section_code),
    ).fetchone()
    return _row_to_section(row) if row else None


def list_sections(self, run_id: str, *, statuses=None, level=None) -> list[Section]:
    sql = "SELECT * FROM section WHERE run_id = ?"
    params: list = [run_id]
    if statuses:
        placeholders = ",".join("?" for _ in statuses)
        sql += f" AND status IN ({placeholders})"
        params.extend(s.value for s in statuses)
    if level:
        sql += " AND level = ?"
        params.append(level.value)
    sql += " ORDER BY level, target_id, section_code"
    rows = self._conn.execute(sql, params).fetchall()
    return [_row_to_section(r) for r in rows]


def insert_evidence(self, e: Evidence) -> None:
    with self._conn:
        self._conn.execute(
            """INSERT INTO evidence (id, section_id, source_type, ref, line_range, excerpt)
            VALUES (?, ?, ?, ?, ?, ?)""",
            (e.id, e.section_id, e.source_type, e.ref, e.line_range, e.excerpt),
        )


def list_evidence(self, section_id: str) -> list[Evidence]:
    rows = self._conn.execute(
        "SELECT * FROM evidence WHERE section_id = ? ORDER BY id", (section_id,)
    ).fetchall()
    return [Evidence(id=r["id"], section_id=r["section_id"], source_type=r["source_type"],
                     ref=r["ref"], line_range=r["line_range"], excerpt=r["excerpt"]) for r in rows]


def get_section_by_id(self, section_id: str):
    row = self._conn.execute(
        "SELECT * FROM section WHERE id = ?", (section_id,)
    ).fetchone()
    return _row_to_section(row) if row else None


AnalysisStore.upsert_section = upsert_section
AnalysisStore.get_section = get_section
AnalysisStore.get_section_by_id = get_section_by_id
AnalysisStore.list_sections = list_sections
AnalysisStore.insert_evidence = insert_evidence
AnalysisStore.list_evidence = list_evidence


def upsert_source_cache(self, file_path: str, *, sha256: str,
                        summary_md: str | None, last_read_at: str) -> None:
    with self._conn:
        self._conn.execute(
            """INSERT INTO source_cache (file_path, sha256, summary_md, last_read_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(file_path) DO UPDATE SET
                sha256=excluded.sha256,
                summary_md=excluded.summary_md,
                last_read_at=excluded.last_read_at
            """,
            (file_path, sha256, summary_md, last_read_at),
        )


def get_source_cache(self, file_path: str):
    row = self._conn.execute(
        "SELECT * FROM source_cache WHERE file_path = ?", (file_path,)
    ).fetchone()
    return dict(row) if row else None


def insert_llm_call(self, *, call_id, section_id, prompt_hash, prompt_excerpt,
                    response_excerpt, tokens_in, tokens_out, cost, ts) -> None:
    with self._conn:
        self._conn.execute(
            """INSERT INTO llm_call
            (id, section_id, prompt_hash, prompt_excerpt, response_excerpt,
             tokens_in, tokens_out, cost, ts)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (call_id, section_id, prompt_hash, prompt_excerpt, response_excerpt,
             tokens_in, tokens_out, cost, ts),
        )


def list_llm_calls(self, section_id: str):
    rows = self._conn.execute(
        "SELECT * FROM llm_call WHERE section_id = ? ORDER BY ts", (section_id,)
    ).fetchall()
    return [dict(r) for r in rows]


def insert_report(self, *, report_id, run_id, level: Level, target_kind: TargetKind,
                  target_id, path, generated_at) -> None:
    with self._conn:
        self._conn.execute(
            """INSERT INTO report
            (id, run_id, level, target_kind, target_id, path, generated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (report_id, run_id, level.value, target_kind.value, target_id, path, generated_at),
        )


def list_reports(self, run_id: str):
    rows = self._conn.execute(
        "SELECT * FROM report WHERE run_id = ? ORDER BY level, target_id", (run_id,)
    ).fetchall()
    return [dict(r) for r in rows]


AnalysisStore.upsert_source_cache = upsert_source_cache
AnalysisStore.get_source_cache = get_source_cache
AnalysisStore.insert_llm_call = insert_llm_call
AnalysisStore.list_llm_calls = list_llm_calls
AnalysisStore.insert_report = insert_report
AnalysisStore.list_reports = list_reports
