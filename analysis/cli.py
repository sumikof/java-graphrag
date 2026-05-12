"""CLI handlers for `graphrag.py analyze`."""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

from analysis.aspects import registry as aspect_registry  # noqa: F401 ensures registration
from analysis.aspects.registry import get_builder
from analysis.models import Evidence, SectionStatus
from analysis.neo4j_views import Neo4jViews
from analysis.prescan import Prescan
from analysis.planner import Planner
from analysis.report_builder import ReportBuilder
from analysis.store import AnalysisStore
from analysis.template import ReportTemplate


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _project_root() -> str:
    return os.getcwd()


def _build_views() -> Neo4jViews:
    """Build a Neo4jViews bound to a real client. Tests patch this."""
    from config.settings import get_settings
    from graph.neo4j_client import Neo4jClient
    s = get_settings()
    client = Neo4jClient(s.neo4j_uri, s.neo4j_username, s.neo4j_password)
    return Neo4jViews(client)


def _open_store(db_dir: Path, run_id: str) -> AnalysisStore:
    return AnalysisStore(Path(db_dir) / f"{run_id}.db")


def _open_template(path: Path) -> ReportTemplate:
    return ReportTemplate.load(path)


# ---- init ----------------------------------------------------------------

def cmd_init(*, db_dir: Path, template_path: Path, scope: dict) -> str:
    db_dir = Path(db_dir)
    db_dir.mkdir(parents=True, exist_ok=True)
    # Initial DB path uses a placeholder; rename after run_id is known.
    placeholder = db_dir / f"_init_{uuid.uuid4().hex[:8]}.db"
    store = AnalysisStore(placeholder)
    store.bootstrap_schema()
    views = _build_views()
    prescan = Prescan(store, views, project_root=_project_root())
    run_id = prescan.run(scope=scope)
    template = _open_template(template_path)
    Planner(store, template).seed_pending_sections(run_id)
    store.close()
    final = db_dir / f"{run_id}.db"
    placeholder.rename(final)
    return run_id


# ---- status --------------------------------------------------------------

def cmd_status(*, db_dir: Path, run_id: str) -> str:
    store = _open_store(db_dir, run_id)
    # Template only used by Planner.progress for total computation if needed.
    progress = Planner(store, ReportTemplate(version=1, levels={}, appendices=[])).progress(run_id)
    out = json.dumps(progress, indent=2, ensure_ascii=False)
    store.close()
    print(out)
    return out


# ---- run / dump_next_context --------------------------------------------

def cmd_dump_next_context(*, db_dir: Path, run_id: str,
                          template_path: Path = Path("config/report-template.yml")) -> None:
    """Print JSON describing the next runnable section and its context payload."""
    store = _open_store(db_dir, run_id)
    template = _open_template(template_path)
    planner = Planner(store, template)
    sec = planner.next_runnable(run_id)
    if sec is None:
        print(json.dumps({"section": None, "context": None}, ensure_ascii=False))
        store.close()
        return
    views = _build_views()
    builder = get_builder(sec.section_code)
    ctx = builder(store=store, views=views, run_id=run_id, target_id=sec.target_id)
    payload = {
        "section": {
            "id": sec.id, "section_code": sec.section_code,
            "target_kind": sec.target_kind.value, "target_id": sec.target_id,
            "level": sec.level.value,
        },
        "context": ctx,
    }
    print(json.dumps(payload, ensure_ascii=False, default=str))
    store.close()


# ---- record_section ------------------------------------------------------

def cmd_record_section(*, db_dir: Path, run_id: str, section_id: str,
                       content_md: str, summary_md: str,
                       evidences: list[dict],
                       model: str | None = None,
                       tokens_in: int | None = None,
                       tokens_out: int | None = None) -> None:
    with _open_store(db_dir, run_id) as store:
        sec = store.get_section_by_id(section_id)
        if sec is None:
            raise ValueError(f"Section {section_id} not found")
        sec.content_md = content_md
        sec.summary_md = summary_md
        sec.status = SectionStatus.DONE
        sec.model = model
        sec.tokens_in = tokens_in
        sec.tokens_out = tokens_out
        sec.updated_at = _now()
        store.upsert_section(sec)
        for ev in evidences:
            store.insert_evidence(Evidence(
                id=f"ev_{uuid.uuid4().hex[:12]}",
                section_id=section_id,
                source_type=ev["source_type"],
                ref=ev["ref"],
                line_range=ev.get("line_range"),
                excerpt=ev.get("excerpt"),
            ))


# ---- record_failure ------------------------------------------------------

def cmd_record_failure(*, db_dir: Path, run_id: str, section_id: str, error: str) -> None:
    with _open_store(db_dir, run_id) as store:
        sec = store.get_section_by_id(section_id)
        if sec is None:
            raise ValueError(f"Section {section_id} not found")
        sec.status = SectionStatus.FAILED
        sec.error = error
        sec.updated_at = _now()
        store.upsert_section(sec)


# ---- report --------------------------------------------------------------

def cmd_report(*, db_dir: Path, run_id: str, template_path: Path, out_root: Path) -> Path:
    store = _open_store(db_dir, run_id)
    template = _open_template(template_path)
    rb = ReportBuilder(store, template, out_root=Path(out_root) / run_id)
    rb.build(run_id)
    store.close()
    return Path(out_root) / run_id / "README.md"
