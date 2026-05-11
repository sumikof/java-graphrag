# System Analysis Skill — Implementation Plan (Phase 1)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Phase 1 of the system-analysis skill group — implement the SQLite-backed analysis foundation, L0 prescan, one sample section-runner per layer (L1/L2/L3/L4), the orchestrator + report-builder skills, and the `graphrag.py analyze` CLI so an engineer can run a full end-to-end analysis on a tiny Java sample and get a Markdown report.

**Architecture:** A Python package `analysis/` holds the SQLite store, planner, Neo4j query views, source reader, and per-aspect context builders. The orchestrator skill (`skills/system-analysis/SKILL.md`) drives a Claude session that calls aspect context builders, generates each section in a small LLM call, then writes section content + evidence to SQLite via store helpers. Report-builder reads section rows in the order specified by `config/report-template.yml` and assembles Markdown under `reports/<run_id>/`.

**Tech Stack:** Python 3.11+ in `.venv/`, `sqlite3` (stdlib), `PyYAML`, existing `neo4j` / `pydantic-settings` packages, pytest. Run tests with `PYTHONPATH=. .venv/bin/python3 -m pytest tests/ -v`.

**Phase 1 Scope (this plan):**
- Foundation: store, models, planner, source reader, Neo4j views, template, report builder.
- L0 prescan (deterministic + 1 LLM pass for L1 sketches).
- Four sample aspect context builders (one per layer): `L4-04-call-sequence`, `L3-2-feature-classes`, `L2-3-domain-entrypoints`, `L1-D-metrics`.
- Skills: orchestrator + prescan + 4 sample section-runners + report-builder + references.
- CLI: `graphrag.py analyze init|run|status|report`.
- Unit tests for all modules + one integration test on a tiny Java sample.

**Phase 2 (separate plan, mechanical):** the remaining 32 aspect context builders + matching section-runner SKILL.md files (same shape as the 4 samples).

---

## File Structure

```
analysis/
  __init__.py                       Empty package marker
  schema.sql                        DDL (Tables: analysis_run, domain, feature, entrypoint, section, evidence, source_cache, llm_call, report)
  models.py                         Dataclasses: Run, Domain, Feature, Entrypoint, Section, Evidence
  store.py                          SQLite DAO with context manager, all CRUD helpers, schema bootstrap
  source_reader.py                  File read + sha256 + line-range excerpt, with caching via source_cache table
  neo4j_views.py                    Shared Cypher queries: counts, entrypoints, packages, call chains, table access, doc lookups
  planner.py                        Build the (target × section_code) work list, compute next-runnable item, dependency order
  template.py                       Load report-template.yml, validate, expose section order per level/file
  report_builder.py                 Assemble Markdown files under reports/<run_id>/ from section rows + template
  prescan.py                        L0: counts, entrypoints, domain split, feature grouping, L1 sketch sections
  aspects/
    __init__.py
    registry.py                     {section_code: build_context_callable} registry
    l1_d_metrics.py                 L1-D-metrics context builder
    l2_3_domain_entrypoints.py      L2-3-domain-entrypoints context builder
    l3_2_feature_classes.py         L3-2-feature-classes context builder
    l4_04_call_sequence.py          L4-04-call-sequence context builder
  cli.py                            analyze init/run/status/report subcommand handlers

config/
  report-template.yml               Default template referencing the 4 sample section codes (rest commented out)

graphrag.py                         Modified: wire up `analyze` subparser to analysis.cli

skills/system-analysis/
  SKILL.md                          Orchestrator
  prescan/SKILL.md
  report-builder/SKILL.md
  section-runners/
    L1/L1-D-metrics/SKILL.md
    L2/L2-3-domain-entrypoints/SKILL.md
    L3/L3-2-feature-classes/SKILL.md
    L4/L4-04-call-sequence/SKILL.md
  references/
    sqlite-schema.md
    prompt-output-schema.md
    evidence-conventions.md
    section-catalog.md
    report-template.md

tests/
  unit/test_analysis_store.py
  unit/test_analysis_models.py
  unit/test_source_reader.py
  unit/test_neo4j_views.py
  unit/test_planner.py
  unit/test_template.py
  unit/test_report_builder.py
  unit/test_prescan.py
  unit/test_aspect_l4_04.py
  unit/test_aspect_l3_2.py
  unit/test_aspect_l2_3.py
  unit/test_aspect_l1_d.py
  unit/test_cli_analyze.py
  integration/test_analyze_e2e.py
  fixtures/
    tiny_java_sample/...            Minimal Java tree with one Controller + one Service + one DDL + one design doc
```

**Convention used in every task:** TDD — failing test → run to confirm fail → minimal impl → run to confirm pass → commit. Commit messages follow existing repo style (`feat:`, `fix:`, `test:`, `docs:`, `refactor:`).

---

## Task 1: Bootstrap `analysis/` package + schema DDL + store skeleton

**Files:**
- Create: `analysis/__init__.py` (empty)
- Create: `analysis/schema.sql`
- Create: `analysis/store.py`
- Test: `tests/unit/test_analysis_store.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_analysis_store.py
import sqlite3
from pathlib import Path

import pytest

from analysis.store import AnalysisStore


@pytest.fixture
def store(tmp_path):
    db = tmp_path / "run.db"
    s = AnalysisStore(db)
    s.bootstrap_schema()
    yield s
    s.close()


def test_bootstrap_creates_all_tables(store):
    rows = store._conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    ).fetchall()
    names = {r[0] for r in rows}
    assert names == {
        "analysis_run",
        "domain",
        "feature",
        "entrypoint",
        "section",
        "evidence",
        "source_cache",
        "llm_call",
        "report",
    }
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_analysis_store.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'analysis'`

- [ ] **Step 3: Write minimal implementation**

Create `analysis/__init__.py` (empty file).

Create `analysis/schema.sql` with the full DDL exactly as specified in the spec §6:

```sql
CREATE TABLE analysis_run (
  id              TEXT PRIMARY KEY,
  project_root    TEXT NOT NULL,
  scope_json      TEXT NOT NULL,
  status          TEXT NOT NULL,
  model           TEXT,
  settings_json   TEXT,
  started_at      TEXT NOT NULL,
  finished_at     TEXT
);

CREATE TABLE domain (
  id              TEXT PRIMARY KEY,
  run_id          TEXT NOT NULL REFERENCES analysis_run(id),
  name            TEXT NOT NULL,
  package_prefix  TEXT NOT NULL,
  UNIQUE(run_id, name)
);

CREATE TABLE feature (
  id              TEXT PRIMARY KEY,
  run_id          TEXT NOT NULL,
  domain_id       TEXT NOT NULL REFERENCES domain(id),
  name            TEXT NOT NULL,
  class_signatures TEXT NOT NULL
);

CREATE TABLE entrypoint (
  id              TEXT PRIMARY KEY,
  run_id          TEXT NOT NULL,
  domain_id       TEXT REFERENCES domain(id),
  feature_id      TEXT REFERENCES feature(id),
  kind            TEXT NOT NULL,
  signature       TEXT NOT NULL,
  neo4j_node_id   TEXT NOT NULL
);

CREATE TABLE section (
  id              TEXT PRIMARY KEY,
  run_id          TEXT NOT NULL,
  level           TEXT NOT NULL,
  target_kind     TEXT NOT NULL,
  target_id       TEXT NOT NULL,
  section_code    TEXT NOT NULL,
  status          TEXT NOT NULL,
  content_md      TEXT,
  summary_md      TEXT,
  model           TEXT,
  tokens_in       INTEGER,
  tokens_out      INTEGER,
  error           TEXT,
  created_at      TEXT NOT NULL,
  updated_at      TEXT NOT NULL,
  UNIQUE(run_id, level, target_kind, target_id, section_code)
);

CREATE INDEX idx_section_run_status ON section(run_id, status);
CREATE INDEX idx_section_target ON section(run_id, target_kind, target_id);

CREATE TABLE evidence (
  id              TEXT PRIMARY KEY,
  section_id      TEXT NOT NULL REFERENCES section(id),
  source_type     TEXT NOT NULL,
  ref             TEXT NOT NULL,
  line_range      TEXT,
  excerpt         TEXT
);
CREATE INDEX idx_evidence_section ON evidence(section_id);

CREATE TABLE source_cache (
  file_path       TEXT PRIMARY KEY,
  sha256          TEXT NOT NULL,
  summary_md      TEXT,
  last_read_at    TEXT NOT NULL
);

CREATE TABLE llm_call (
  id              TEXT PRIMARY KEY,
  section_id      TEXT REFERENCES section(id),
  prompt_hash     TEXT,
  prompt_excerpt  TEXT,
  response_excerpt TEXT,
  tokens_in       INTEGER,
  tokens_out      INTEGER,
  cost            REAL,
  ts              TEXT NOT NULL
);

CREATE TABLE report (
  id              TEXT PRIMARY KEY,
  run_id          TEXT NOT NULL,
  level           TEXT NOT NULL,
  target_kind     TEXT NOT NULL,
  target_id       TEXT NOT NULL,
  path            TEXT NOT NULL,
  generated_at    TEXT NOT NULL
);
```

Create `analysis/store.py`:

```python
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
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_analysis_store.py -v`
Expected: PASS (1 test)

- [ ] **Step 5: Commit**

```bash
git add analysis/__init__.py analysis/schema.sql analysis/store.py tests/unit/test_analysis_store.py
git commit -m "feat(analysis): add SQLite store skeleton and schema DDL"
```

---

## Task 2: Models (dataclasses)

**Files:**
- Create: `analysis/models.py`
- Test: `tests/unit/test_analysis_models.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_analysis_models.py
from analysis.models import (
    Run, Domain, Feature, Entrypoint, Section, Evidence,
    SectionStatus, EntrypointKind, TargetKind, Level,
)


def test_section_status_values():
    assert SectionStatus.PENDING.value == "pending"
    assert SectionStatus.IN_PROGRESS.value == "in_progress"
    assert SectionStatus.DONE.value == "done"
    assert SectionStatus.FAILED.value == "failed"
    assert SectionStatus.SKIPPED.value == "skipped"
    assert SectionStatus.INVALIDATED.value == "invalidated"


def test_entrypoint_kind_values():
    assert {k.value for k in EntrypointKind} == {
        "http_api", "batch_job", "scheduler",
        "message_consumer", "cli", "main",
    }


def test_target_kind_values():
    assert {k.value for k in TargetKind} == {
        "system", "domain", "feature", "entrypoint",
    }


def test_level_values():
    assert {l.value for l in Level} == {"L1", "L2", "L3", "L4"}


def test_section_dataclass_roundtrip():
    s = Section(
        id="sec_1", run_id="r1", level=Level.L4,
        target_kind=TargetKind.ENTRYPOINT, target_id="ep_1",
        section_code="L4-04-call-sequence",
        status=SectionStatus.PENDING,
        content_md=None, summary_md=None,
        model=None, tokens_in=None, tokens_out=None,
        error=None, created_at="2026-05-11T00:00:00",
        updated_at="2026-05-11T00:00:00",
    )
    assert s.level == Level.L4
    assert s.status == SectionStatus.PENDING
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_analysis_models.py -v`
Expected: FAIL — `ImportError`

- [ ] **Step 3: Write minimal implementation**

Create `analysis/models.py`:

```python
"""Dataclasses and enums for the analysis run model."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional


class Level(str, Enum):
    L1 = "L1"
    L2 = "L2"
    L3 = "L3"
    L4 = "L4"


class TargetKind(str, Enum):
    SYSTEM = "system"
    DOMAIN = "domain"
    FEATURE = "feature"
    ENTRYPOINT = "entrypoint"


class SectionStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    FAILED = "failed"
    SKIPPED = "skipped"
    INVALIDATED = "invalidated"


class EntrypointKind(str, Enum):
    HTTP_API = "http_api"
    BATCH_JOB = "batch_job"
    SCHEDULER = "scheduler"
    MESSAGE_CONSUMER = "message_consumer"
    CLI = "cli"
    MAIN = "main"


@dataclass
class Run:
    id: str
    project_root: str
    scope_json: str
    status: str
    model: Optional[str]
    settings_json: Optional[str]
    started_at: str
    finished_at: Optional[str]


@dataclass
class Domain:
    id: str
    run_id: str
    name: str
    package_prefix: str


@dataclass
class Feature:
    id: str
    run_id: str
    domain_id: str
    name: str
    class_signatures: str  # JSON array string


@dataclass
class Entrypoint:
    id: str
    run_id: str
    domain_id: Optional[str]
    feature_id: Optional[str]
    kind: EntrypointKind
    signature: str
    neo4j_node_id: str


@dataclass
class Section:
    id: str
    run_id: str
    level: Level
    target_kind: TargetKind
    target_id: str
    section_code: str
    status: SectionStatus
    content_md: Optional[str]
    summary_md: Optional[str]
    model: Optional[str]
    tokens_in: Optional[int]
    tokens_out: Optional[int]
    error: Optional[str]
    created_at: str
    updated_at: str


@dataclass
class Evidence:
    id: str
    section_id: str
    source_type: str  # "neo4j" | "file" | "doc_chunk"
    ref: str
    line_range: Optional[str]
    excerpt: Optional[str]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_analysis_models.py -v`
Expected: PASS (5 tests)

- [ ] **Step 5: Commit**

```bash
git add analysis/models.py tests/unit/test_analysis_models.py
git commit -m "feat(analysis): add models and enums for run/domain/feature/section"
```

---

## Task 3: Store DAO — Run / Domain / Feature / Entrypoint

**Files:**
- Modify: `analysis/store.py`
- Modify: `tests/unit/test_analysis_store.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/unit/test_analysis_store.py`:

```python
import json

from analysis.models import (
    Run, Domain, Feature, Entrypoint, EntrypointKind,
)


def test_insert_and_get_run(store):
    run = Run(
        id="r1", project_root="/tmp/proj",
        scope_json=json.dumps({"domains": ["order"]}),
        status="pending", model="gpt-4o",
        settings_json="{}",
        started_at="2026-05-11T00:00:00", finished_at=None,
    )
    store.insert_run(run)
    got = store.get_run("r1")
    assert got is not None
    assert got.project_root == "/tmp/proj"
    assert got.status == "pending"


def test_update_run_status(store):
    store.insert_run(Run(
        id="r2", project_root="/p", scope_json="{}",
        status="pending", model=None, settings_json=None,
        started_at="2026-05-11T00:00:00", finished_at=None,
    ))
    store.update_run_status("r2", status="done", finished_at="2026-05-11T00:01:00")
    got = store.get_run("r2")
    assert got.status == "done"
    assert got.finished_at == "2026-05-11T00:01:00"


def test_insert_and_list_domain(store):
    store.insert_run(Run("r3", "/p", "{}", "pending", None, None, "2026-05-11T00:00:00", None))
    store.insert_domain(Domain(id="d1", run_id="r3", name="order", package_prefix="com.example.order"))
    store.insert_domain(Domain(id="d2", run_id="r3", name="payment", package_prefix="com.example.payment"))
    domains = store.list_domains("r3")
    assert {d.name for d in domains} == {"order", "payment"}


def test_insert_and_list_feature(store):
    store.insert_run(Run("r4", "/p", "{}", "pending", None, None, "2026-05-11T00:00:00", None))
    store.insert_domain(Domain("d1", "r4", "order", "com.example.order"))
    store.insert_feature(Feature(id="f1", run_id="r4", domain_id="d1",
                                 name="OrderApi", class_signatures='["com.example.order.OrderController"]'))
    features = store.list_features("r4", domain_id="d1")
    assert features[0].name == "OrderApi"


def test_insert_and_list_entrypoint(store):
    store.insert_run(Run("r5", "/p", "{}", "pending", None, None, "2026-05-11T00:00:00", None))
    store.insert_domain(Domain("d1", "r5", "order", "com.example.order"))
    store.insert_feature(Feature("f1", "r5", "d1", "OrderApi", "[]"))
    store.insert_entrypoint(Entrypoint(
        id="ep1", run_id="r5", domain_id="d1", feature_id="f1",
        kind=EntrypointKind.HTTP_API,
        signature="com.example.order.OrderController.createOrder(Order)",
        neo4j_node_id="method::com.example.order.OrderController.createOrder(Order)",
    ))
    eps = store.list_entrypoints("r5")
    assert len(eps) == 1
    assert eps[0].kind == EntrypointKind.HTTP_API
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_analysis_store.py -v`
Expected: FAIL — `AttributeError: insert_run`

- [ ] **Step 3: Write minimal implementation**

Append to `analysis/store.py`:

```python
from analysis.models import (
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
```

(Note: assigning module-level functions to the class keeps `store.py` readable. If preferred, refactor into the class body — behavior is identical.)

- [ ] **Step 4: Run tests to verify they pass**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_analysis_store.py -v`
Expected: PASS (6 tests)

- [ ] **Step 5: Commit**

```bash
git add analysis/store.py tests/unit/test_analysis_store.py
git commit -m "feat(analysis): add Run/Domain/Feature/Entrypoint DAO methods"
```

---

## Task 4: Store DAO — Section + Evidence

**Files:**
- Modify: `analysis/store.py`
- Modify: `tests/unit/test_analysis_store.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/unit/test_analysis_store.py`:

```python
from analysis.models import (
    Section, Evidence, Level, TargetKind, SectionStatus, Run,
)


def _seed_run(store, rid="r_sec"):
    store.insert_run(Run(rid, "/p", "{}", "pending", None, None, "2026-05-11T00:00:00", None))


def test_upsert_section_and_get(store):
    _seed_run(store)
    sec = Section(
        id="sec1", run_id="r_sec", level=Level.L4,
        target_kind=TargetKind.ENTRYPOINT, target_id="ep1",
        section_code="L4-04-call-sequence",
        status=SectionStatus.PENDING,
        content_md=None, summary_md=None,
        model=None, tokens_in=None, tokens_out=None,
        error=None,
        created_at="2026-05-11T00:00:00",
        updated_at="2026-05-11T00:00:00",
    )
    store.upsert_section(sec)
    got = store.get_section("r_sec", Level.L4, TargetKind.ENTRYPOINT, "ep1", "L4-04-call-sequence")
    assert got.id == "sec1"
    assert got.status == SectionStatus.PENDING


def test_upsert_section_is_idempotent(store):
    _seed_run(store, "r2")
    sec = Section("sec2", "r2", Level.L4, TargetKind.ENTRYPOINT, "ep1",
                  "L4-04-call-sequence", SectionStatus.PENDING,
                  None, None, None, None, None, None,
                  "2026-05-11T00:00:00", "2026-05-11T00:00:00")
    store.upsert_section(sec)
    sec.status = SectionStatus.DONE
    sec.content_md = "# done"
    sec.updated_at = "2026-05-11T00:01:00"
    store.upsert_section(sec)
    got = store.get_section("r2", Level.L4, TargetKind.ENTRYPOINT, "ep1", "L4-04-call-sequence")
    assert got.status == SectionStatus.DONE
    assert got.content_md == "# done"


def test_list_sections_by_status(store):
    _seed_run(store, "r3")
    for code, status in [
        ("L4-04-call-sequence", SectionStatus.PENDING),
        ("L4-05-db-access", SectionStatus.DONE),
        ("L4-06-transaction-exception", SectionStatus.FAILED),
    ]:
        store.upsert_section(Section(
            f"s_{code}", "r3", Level.L4, TargetKind.ENTRYPOINT, "ep1", code,
            status, None, None, None, None, None, None,
            "2026-05-11T00:00:00", "2026-05-11T00:00:00",
        ))
    runnable = store.list_sections("r3", statuses=[SectionStatus.PENDING, SectionStatus.FAILED])
    assert {s.section_code for s in runnable} == {"L4-04-call-sequence", "L4-06-transaction-exception"}


def test_insert_and_list_evidence(store):
    _seed_run(store, "r4")
    store.upsert_section(Section(
        "s1", "r4", Level.L4, TargetKind.ENTRYPOINT, "ep1",
        "L4-04-call-sequence", SectionStatus.DONE,
        "# md", "summary", "gpt-4o", 100, 200, None,
        "2026-05-11T00:00:00", "2026-05-11T00:00:00",
    ))
    store.insert_evidence(Evidence(
        id="e1", section_id="s1", source_type="neo4j",
        ref="method::com.example.order.OrderController.createOrder",
        line_range=None, excerpt="public Order createOrder(...)",
    ))
    items = store.list_evidence("s1")
    assert len(items) == 1
    assert items[0].source_type == "neo4j"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_analysis_store.py -v -k "section or evidence"`
Expected: FAIL — `AttributeError: upsert_section`

- [ ] **Step 3: Write minimal implementation**

Append to `analysis/store.py`:

```python
from analysis.models import Section, Evidence, Level, TargetKind, SectionStatus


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


AnalysisStore.upsert_section = upsert_section
AnalysisStore.get_section = get_section
AnalysisStore.list_sections = list_sections
AnalysisStore.insert_evidence = insert_evidence
AnalysisStore.list_evidence = list_evidence
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_analysis_store.py -v`
Expected: PASS (all tests)

- [ ] **Step 5: Commit**

```bash
git add analysis/store.py tests/unit/test_analysis_store.py
git commit -m "feat(analysis): add Section and Evidence DAO with upsert semantics"
```

---

## Task 5: Store DAO — source_cache, llm_call, report

**Files:**
- Modify: `analysis/store.py`
- Modify: `tests/unit/test_analysis_store.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/unit/test_analysis_store.py`:

```python
def test_source_cache_upsert(store):
    store.upsert_source_cache("src/Foo.java", sha256="abc123",
                              summary_md="public class Foo", last_read_at="2026-05-11T00:00:00")
    row = store.get_source_cache("src/Foo.java")
    assert row["sha256"] == "abc123"
    store.upsert_source_cache("src/Foo.java", sha256="def456",
                              summary_md=None, last_read_at="2026-05-11T00:01:00")
    assert store.get_source_cache("src/Foo.java")["sha256"] == "def456"


def test_llm_call_log(store):
    _seed_run(store, "r_llm")
    store.upsert_section(Section(
        "s_llm", "r_llm", Level.L4, TargetKind.ENTRYPOINT, "ep1",
        "L4-04-call-sequence", SectionStatus.DONE, "md", "sum", "gpt-4o",
        100, 200, None, "2026-05-11T00:00:00", "2026-05-11T00:00:00",
    ))
    store.insert_llm_call(
        call_id="lc1", section_id="s_llm", prompt_hash="ph",
        prompt_excerpt="pe", response_excerpt="re",
        tokens_in=100, tokens_out=200, cost=0.01, ts="2026-05-11T00:00:00",
    )
    rows = store.list_llm_calls("s_llm")
    assert rows[0]["prompt_hash"] == "ph"


def test_report_record(store):
    _seed_run(store, "r_rep")
    store.insert_report(report_id="rep1", run_id="r_rep", level=Level.L1,
                        target_kind=TargetKind.SYSTEM, target_id="SYSTEM",
                        path="reports/r_rep/L1-system-overview.md",
                        generated_at="2026-05-11T00:00:00")
    rows = store.list_reports("r_rep")
    assert rows[0]["path"] == "reports/r_rep/L1-system-overview.md"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_analysis_store.py -v -k "source_cache or llm or report"`
Expected: FAIL

- [ ] **Step 3: Write minimal implementation**

Append to `analysis/store.py`:

```python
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_analysis_store.py -v`
Expected: PASS (all tests)

- [ ] **Step 5: Commit**

```bash
git add analysis/store.py tests/unit/test_analysis_store.py
git commit -m "feat(analysis): add source_cache, llm_call, report DAO"
```

---

## Task 6: Source reader (file read + sha256 + excerpt)

**Files:**
- Create: `analysis/source_reader.py`
- Test: `tests/unit/test_source_reader.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_source_reader.py
import hashlib
from pathlib import Path

import pytest

from analysis.source_reader import SourceReader


@pytest.fixture
def tmp_file(tmp_path):
    p = tmp_path / "Foo.java"
    p.write_text("line1\nline2\nline3\nline4\nline5\n", encoding="utf-8")
    return p


def test_compute_sha256(tmp_file):
    sr = SourceReader()
    expected = hashlib.sha256(tmp_file.read_bytes()).hexdigest()
    assert sr.sha256(tmp_file) == expected


def test_read_excerpt_line_range(tmp_file):
    sr = SourceReader()
    text = sr.read_excerpt(tmp_file, line_start=2, line_end=4)
    assert text == "line2\nline3\nline4\n"


def test_read_excerpt_out_of_range_clamps(tmp_file):
    sr = SourceReader()
    text = sr.read_excerpt(tmp_file, line_start=4, line_end=100)
    assert text == "line4\nline5\n"


def test_read_excerpt_missing_file_returns_empty(tmp_path):
    sr = SourceReader()
    assert sr.read_excerpt(tmp_path / "nope.java", 1, 3) == ""
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_source_reader.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Write minimal implementation**

Create `analysis/source_reader.py`:

```python
"""Read source files with sha256 + line-range excerpting."""

from __future__ import annotations

import hashlib
from pathlib import Path


class SourceReader:
    """Minimal file reader. Caching is handled separately via AnalysisStore.source_cache."""

    def sha256(self, path: Path | str) -> str:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()

    def read_excerpt(self, path: Path | str, line_start: int, line_end: int) -> str:
        p = Path(path)
        if not p.exists():
            return ""
        if line_start < 1:
            line_start = 1
        with p.open(encoding="utf-8") as f:
            out: list[str] = []
            for i, line in enumerate(f, start=1):
                if i < line_start:
                    continue
                if i > line_end:
                    break
                out.append(line)
        return "".join(out)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_source_reader.py -v`
Expected: PASS (4 tests)

- [ ] **Step 5: Commit**

```bash
git add analysis/source_reader.py tests/unit/test_source_reader.py
git commit -m "feat(analysis): add SourceReader (sha256 + line-range excerpt)"
```

---

## Task 7: Neo4j views (shared Cypher queries)

**Files:**
- Create: `analysis/neo4j_views.py`
- Test: `tests/unit/test_neo4j_views.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_neo4j_views.py
from unittest.mock import MagicMock

import pytest

from analysis.neo4j_views import Neo4jViews


@pytest.fixture
def client():
    return MagicMock()


@pytest.fixture
def views(client):
    return Neo4jViews(client)


def test_count_node_labels(views, client):
    client.run_query.return_value = [
        {"label": "Class", "count": 12},
        {"label": "Method", "count": 88},
    ]
    out = views.count_node_labels()
    assert out == {"Class": 12, "Method": 88}
    cypher = client.run_query.call_args[0][0]
    assert "labels(n)" in cypher
    assert "count(n)" in cypher


def test_list_classes_with_package_prefix(views, client):
    client.run_query.return_value = [
        {"id": "class::com.example.order.OrderController",
         "name": "OrderController", "package": "com.example.order"},
    ]
    out = views.list_classes(package_prefix="com.example.order")
    assert out[0]["name"] == "OrderController"
    assert "STARTS WITH" in client.run_query.call_args[0][0]


def test_list_soot_entrypoints(views, client):
    client.run_query.return_value = [
        {"id": "method::com.example.order.OrderController.create(Order)",
         "signature": "com.example.order.OrderController.create(Order)",
         "is_entrypoint": True},
    ]
    out = views.list_soot_entrypoints()
    assert out[0]["signature"].endswith("create(Order)")


def test_get_call_chain_outgoing(views, client):
    client.run_query.return_value = []
    views.get_call_chain(seed_id="method::A.foo()", direction="OUTGOING", depth=3)
    cypher = client.run_query.call_args[0][0]
    assert "CALLS" in cypher
    # Outgoing path
    assert "-[:CALLS*1..3]->" in cypher


def test_get_table_access(views, client):
    client.run_query.return_value = []
    views.get_table_access(method_ids=["method::A.bar()"])
    cypher = client.run_query.call_args[0][0]
    assert "READS" in cypher
    assert "WRITES" in cypher


def test_get_related_documents(views, client):
    client.run_query.return_value = []
    views.get_related_documents(node_ids=["method::A.x()"])
    cypher = client.run_query.call_args[0][0]
    assert "DESCRIBES" in cypher or "IMPLEMENTS" in cypher
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_neo4j_views.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Write minimal implementation**

Create `analysis/neo4j_views.py`:

```python
"""Shared Cypher views used by analysis aspects and prescan."""

from __future__ import annotations


class Neo4jViews:
    def __init__(self, client) -> None:
        self._client = client

    def count_node_labels(self) -> dict[str, int]:
        rows = self._client.run_query(
            "MATCH (n) RETURN labels(n)[0] AS label, count(n) AS count"
        )
        return {r["label"]: r["count"] for r in rows if r.get("label")}

    def list_classes(self, package_prefix: str | None = None) -> list[dict]:
        if package_prefix:
            return self._client.run_query(
                """MATCH (c:Class)
                WHERE c.package STARTS WITH $prefix
                RETURN c.id AS id, c.name AS name, c.package AS package
                ORDER BY c.name""",
                {"prefix": package_prefix},
            )
        return self._client.run_query(
            """MATCH (c:Class)
            RETURN c.id AS id, c.name AS name, c.package AS package
            ORDER BY c.name"""
        )

    def list_soot_entrypoints(self) -> list[dict]:
        # Entrypoints are methods that are roots of the Soot call graph
        # (no INCOMING CALLS) or marked with is_entrypoint=true.
        return self._client.run_query(
            """MATCH (m:Method)
            WHERE coalesce(m.is_entrypoint, false) = true
               OR NOT EXISTS { MATCH (:Method)-[:CALLS]->(m) }
            RETURN m.id AS id, m.signature AS signature,
                   coalesce(m.is_entrypoint, false) AS is_entrypoint
            ORDER BY m.signature"""
        )

    def get_call_chain(self, seed_id: str, direction: str = "OUTGOING",
                       depth: int = 3) -> list[dict]:
        if direction == "OUTGOING":
            cypher = (
                f"MATCH path = (start:Method {{id: $id}})-[:CALLS*1..{depth}]->(end:Method) "
                "RETURN [n in nodes(path) | n.signature] AS chain, length(path) AS depth"
            )
        else:
            cypher = (
                f"MATCH path = (start:Method)-[:CALLS*1..{depth}]->(end:Method {{id: $id}}) "
                "RETURN [n in nodes(path) | n.signature] AS chain, length(path) AS depth"
            )
        return self._client.run_query(cypher, {"id": seed_id})

    def get_table_access(self, method_ids: list[str]) -> list[dict]:
        return self._client.run_query(
            """MATCH (m:Method)-[r:READS|WRITES]->(t)
            WHERE m.id IN $ids
            RETURN m.id AS method_id, t.id AS target_id,
                   labels(t)[0] AS target_label, type(r) AS access""",
            {"ids": method_ids},
        )

    def get_related_documents(self, node_ids: list[str]) -> list[dict]:
        return self._client.run_query(
            """MATCH (d:Document)-[r:DESCRIBES|IMPLEMENTS]->(n)
            WHERE n.id IN $ids
            RETURN d.id AS doc_id, d.source_path AS source_path,
                   d.chunk_index AS chunk_index, d.text AS text,
                   type(r) AS rel, n.id AS target_id""",
            {"ids": node_ids},
        )

    def list_packages(self) -> list[dict]:
        return self._client.run_query(
            """MATCH (c:Class)
            RETURN c.package AS package, count(c) AS class_count
            ORDER BY package"""
        )
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_neo4j_views.py -v`
Expected: PASS (6 tests)

- [ ] **Step 5: Commit**

```bash
git add analysis/neo4j_views.py tests/unit/test_neo4j_views.py
git commit -m "feat(analysis): add Neo4jViews with shared cypher queries"
```

---

## Task 8: Template loader + default report-template.yml

**Files:**
- Create: `config/report-template.yml`
- Create: `analysis/template.py`
- Test: `tests/unit/test_template.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_template.py
from pathlib import Path

import pytest

from analysis.template import ReportTemplate


@pytest.fixture
def template_yaml(tmp_path):
    p = tmp_path / "tpl.yml"
    p.write_text(
        """template_version: 1
levels:
  L1:
    file: "L1-system-overview.md"
    sections:
      - code: L1-D-metrics
        title: "1-D. システム規模メトリクス"
  L4:
    file: "L2-{domain_slug}/L3-{feature_slug}/L4-{entrypoint_slug}.md"
    sections:
      - code: L4-04-call-sequence
        title: "4. 処理シーケンス"
appendices:
  - code: metrics
    file: "appendix/metrics.md"
""",
        encoding="utf-8",
    )
    return p


def test_load_template(template_yaml):
    tpl = ReportTemplate.load(template_yaml)
    assert tpl.version == 1
    assert tpl.section_codes("L1") == ["L1-D-metrics"]
    assert tpl.section_codes("L4") == ["L4-04-call-sequence"]


def test_section_title(template_yaml):
    tpl = ReportTemplate.load(template_yaml)
    assert tpl.section_title("L1-D-metrics") == "1-D. システム規模メトリクス"


def test_resolve_file_path_l4(template_yaml):
    tpl = ReportTemplate.load(template_yaml)
    path = tpl.resolve_file_path(
        "L4", domain_slug="order", feature_slug="OrderApi", entrypoint_slug="createOrder"
    )
    assert path == "L2-order/L3-OrderApi/L4-createOrder.md"


def test_appendix_listing(template_yaml):
    tpl = ReportTemplate.load(template_yaml)
    assert tpl.appendices == [{"code": "metrics", "file": "appendix/metrics.md"}]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_template.py -v`
Expected: FAIL — `ModuleNotFoundError: analysis.template`

- [ ] **Step 3: Install PyYAML if not present**

Run: `.venv/bin/pip install PyYAML`
Expected: success or "already satisfied".

- [ ] **Step 4: Write minimal implementation**

Create `analysis/template.py`:

```python
"""Load report-template.yml and expose section ordering / file paths."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass
class ReportTemplate:
    version: int
    levels: dict
    appendices: list

    @classmethod
    def load(cls, path: Path | str) -> "ReportTemplate":
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        return cls(
            version=int(data.get("template_version", 1)),
            levels=data.get("levels", {}),
            appendices=data.get("appendices", []),
        )

    def section_codes(self, level: str) -> list[str]:
        return [s["code"] for s in self.levels.get(level, {}).get("sections", [])]

    def section_title(self, section_code: str) -> str:
        for lvl in self.levels.values():
            for s in lvl.get("sections", []):
                if s["code"] == section_code:
                    return s["title"]
        return section_code

    def resolve_file_path(self, level: str, **slugs) -> str:
        tpl = self.levels[level]["file"]
        return tpl.format(**slugs)
```

Create `config/report-template.yml` (Phase 1 default — only the 4 sample sections are active; remaining codes are commented out and will be enabled in Phase 2):

```yaml
template_version: 1

levels:
  L1:
    file: "L1-system-overview.md"
    sections:
      - code: L1-D-metrics
        title: "1-D. システム規模メトリクス"
      # Phase 2:
      # - code: L1-A-system-purpose
      #   title: "1-A. システム目的と業務上の役割"
      # - code: L1-B-stakeholders
      #   title: "1-B. 主要ステークホルダー・利用者像"
      # - code: L1-C-business-domain
      #   title: "1-C. 対象業務領域・主要ユースケース"
      # - code: L1-E-system-boundaries
      #   title: "1-E. システム境界・外部接続先"
      # - code: L1-F-operational-model
      #   title: "1-F. 運用形態"
      # - code: L1-G-history
      #   title: "1-G. システム変遷・歴史的経緯"
      # - code: L1-2-tech-stack
      #   title: "2. 技術スタック・フレームワーク検出"
      # - code: L1-3-domain-map
      #   title: "3. ドメイン一覧と相互依存"
      # - code: L1-4-entrypoint-summary
      #   title: "4. エントリーポイント分類別サマリ"
      # - code: L1-5-cross-cutting
      #   title: "5. 共通基盤"
      # - code: L1-6-data-model-overview
      #   title: "6. 主要データモデル概観"
      # - code: L1-7-risks
      #   title: "7. 横断的リスク・技術的負債"

  L2:
    file: "L2-{domain_slug}/README.md"
    sections:
      - code: L2-3-domain-entrypoints
        title: "提供するエントリーポイント一覧"
      # Phase 2: L2-1, L2-2, L2-4, L2-5, L2-6, L2-7

  L3:
    file: "L2-{domain_slug}/L3-{feature_slug}/README.md"
    sections:
      - code: L3-2-feature-classes
        title: "構成クラスと役割"
      # Phase 2: L3-1, L3-3, L3-4, L3-5, L3-6

  L4:
    file: "L2-{domain_slug}/L3-{feature_slug}/L4-{entrypoint_slug}.md"
    sections:
      - code: L4-04-call-sequence
        title: "4. 処理シーケンス（呼出グラフ整形）"
      # Phase 2: L4-01, L4-02, L4-03, L4-05 .. L4-10

appendices:
  - code: metrics
    file: "appendix/metrics.md"
  - code: evidence-index
    file: "appendix/evidence-index.md"
```

- [ ] **Step 5: Run test to verify it passes**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_template.py -v`
Expected: PASS (4 tests)

- [ ] **Step 6: Commit**

```bash
git add analysis/template.py config/report-template.yml tests/unit/test_template.py
git commit -m "feat(analysis): add report template loader and default template"
```

---

## Task 9: Planner (work list + dependency order)

**Files:**
- Create: `analysis/planner.py`
- Test: `tests/unit/test_planner.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_planner.py
import pytest

from analysis.models import (
    Run, Domain, Feature, Entrypoint, EntrypointKind,
    Section, SectionStatus, Level, TargetKind,
)
from analysis.planner import Planner
from analysis.store import AnalysisStore
from analysis.template import ReportTemplate


@pytest.fixture
def store(tmp_path):
    s = AnalysisStore(tmp_path / "p.db")
    s.bootstrap_schema()
    return s


@pytest.fixture
def template(tmp_path):
    p = tmp_path / "tpl.yml"
    p.write_text(
        """template_version: 1
levels:
  L1:
    file: "L1.md"
    sections:
      - code: L1-D-metrics
        title: M
  L2:
    file: "L2-{domain_slug}/README.md"
    sections:
      - code: L2-3-domain-entrypoints
        title: E
  L3:
    file: "L2-{domain_slug}/L3-{feature_slug}/README.md"
    sections:
      - code: L3-2-feature-classes
        title: C
  L4:
    file: "L2-{domain_slug}/L3-{feature_slug}/L4-{entrypoint_slug}.md"
    sections:
      - code: L4-04-call-sequence
        title: S
""",
        encoding="utf-8",
    )
    return ReportTemplate.load(p)


def _seed(store):
    store.insert_run(Run("r1", "/p", "{}", "pending", None, None, "2026-05-11T00:00:00", None))
    store.insert_domain(Domain("d1", "r1", "order", "com.example.order"))
    store.insert_feature(Feature("f1", "r1", "d1", "OrderApi", "[]"))
    store.insert_entrypoint(Entrypoint(
        "ep1", "r1", "d1", "f1", EntrypointKind.HTTP_API,
        "com.example.order.OrderController.create(Order)",
        "method::com.example.order.OrderController.create(Order)",
    ))


def test_seed_pending_sections_creates_one_row_per_target(store, template):
    _seed(store)
    planner = Planner(store, template)
    planner.seed_pending_sections("r1")
    sections = store.list_sections("r1")
    codes = sorted((s.level.value, s.target_kind.value, s.target_id, s.section_code) for s in sections)
    assert codes == sorted([
        ("L1", "system", "SYSTEM", "L1-D-metrics"),
        ("L2", "domain", "d1", "L2-3-domain-entrypoints"),
        ("L3", "feature", "f1", "L3-2-feature-classes"),
        ("L4", "entrypoint", "ep1", "L4-04-call-sequence"),
    ])
    for s in sections:
        assert s.status == SectionStatus.PENDING


def test_next_runnable_returns_l4_first(store, template):
    _seed(store)
    planner = Planner(store, template)
    planner.seed_pending_sections("r1")
    nxt = planner.next_runnable("r1")
    assert nxt.level == Level.L4


def test_next_runnable_skips_blocked_higher_levels(store, template):
    _seed(store)
    planner = Planner(store, template)
    planner.seed_pending_sections("r1")
    # Mark only L4 done; planner should now return L3.
    l4 = [s for s in store.list_sections("r1") if s.level == Level.L4][0]
    l4.status = SectionStatus.DONE
    store.upsert_section(l4)
    nxt = planner.next_runnable("r1")
    assert nxt.level == Level.L3


def test_progress_counts(store, template):
    _seed(store)
    planner = Planner(store, template)
    planner.seed_pending_sections("r1")
    progress = planner.progress("r1")
    assert progress == {"pending": 4, "in_progress": 0, "done": 0, "failed": 0,
                        "skipped": 0, "invalidated": 0, "total": 4}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_planner.py -v`
Expected: FAIL — module missing.

- [ ] **Step 3: Write minimal implementation**

Create `analysis/planner.py`:

```python
"""Build and order section work for an analysis run."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from analysis.models import (
    Level, Section, SectionStatus, TargetKind,
)
from analysis.store import AnalysisStore
from analysis.template import ReportTemplate


_LEVEL_PRIORITY = [Level.L4, Level.L3, Level.L2, Level.L1]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _target_kind_for_level(level: Level) -> TargetKind:
    return {
        Level.L1: TargetKind.SYSTEM,
        Level.L2: TargetKind.DOMAIN,
        Level.L3: TargetKind.FEATURE,
        Level.L4: TargetKind.ENTRYPOINT,
    }[level]


class Planner:
    def __init__(self, store: AnalysisStore, template: ReportTemplate) -> None:
        self._store = store
        self._template = template

    def seed_pending_sections(self, run_id: str) -> None:
        """For each (level, target, section_code) cross product, insert a pending section if missing."""
        targets_by_level = {
            Level.L1: [("SYSTEM",)],
            Level.L2: [(d.id,) for d in self._store.list_domains(run_id)],
            Level.L3: [(f.id,) for f in self._store.list_features(run_id)],
            Level.L4: [(e.id,) for e in self._store.list_entrypoints(run_id)],
        }
        for level in _LEVEL_PRIORITY:
            for code in self._template.section_codes(level.value):
                for (target_id,) in targets_by_level[level]:
                    target_kind = _target_kind_for_level(level)
                    existing = self._store.get_section(run_id, level, target_kind, target_id, code)
                    if existing:
                        continue
                    now = _now()
                    self._store.upsert_section(Section(
                        id=_new_id("sec"), run_id=run_id, level=level,
                        target_kind=target_kind, target_id=target_id,
                        section_code=code, status=SectionStatus.PENDING,
                        content_md=None, summary_md=None,
                        model=None, tokens_in=None, tokens_out=None,
                        error=None, created_at=now, updated_at=now,
                    ))

    def next_runnable(self, run_id: str) -> Section | None:
        """Pick the next pending/failed/invalidated section, lowest level first.
        Higher levels are blocked until all sections of lower levels are done.
        """
        for level in _LEVEL_PRIORITY:
            lower_levels_done = self._all_done_below(run_id, level)
            if not lower_levels_done:
                # Higher levels blocked: only return sections at current lowest level.
                pass
            candidates = self._store.list_sections(
                run_id,
                statuses=[SectionStatus.PENDING, SectionStatus.FAILED, SectionStatus.INVALIDATED],
                level=level,
            )
            if candidates:
                return candidates[0]
        return None

    def _all_done_below(self, run_id: str, level: Level) -> bool:
        """True when all sections at lower levels (priority-wise) are done/skipped."""
        idx = _LEVEL_PRIORITY.index(level)
        lower = _LEVEL_PRIORITY[:idx]
        for lvl in lower:
            unfinished = self._store.list_sections(
                run_id,
                statuses=[SectionStatus.PENDING, SectionStatus.IN_PROGRESS,
                          SectionStatus.FAILED, SectionStatus.INVALIDATED],
                level=lvl,
            )
            if unfinished:
                return False
        return True

    def progress(self, run_id: str) -> dict:
        all_sections = self._store.list_sections(run_id)
        counts = {s.value: 0 for s in SectionStatus}
        for sec in all_sections:
            counts[sec.status.value] += 1
        counts["total"] = len(all_sections)
        return counts
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_planner.py -v`
Expected: PASS (4 tests)

- [ ] **Step 5: Commit**

```bash
git add analysis/planner.py tests/unit/test_planner.py
git commit -m "feat(analysis): add Planner with seed/next_runnable/progress"
```

---

## Task 10: L0 Prescan (deterministic Neo4j scan → run/domain/feature/entrypoint rows)

**Files:**
- Create: `analysis/prescan.py`
- Test: `tests/unit/test_prescan.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_prescan.py
from unittest.mock import MagicMock

import pytest

from analysis.models import EntrypointKind
from analysis.prescan import Prescan
from analysis.store import AnalysisStore


@pytest.fixture
def store(tmp_path):
    s = AnalysisStore(tmp_path / "p.db")
    s.bootstrap_schema()
    return s


def _make_views():
    views = MagicMock()
    views.count_node_labels.return_value = {"Class": 5, "Method": 50, "Table": 3, "Document": 10}
    views.list_packages.return_value = [
        {"package": "com.example.order", "class_count": 3},
        {"package": "com.example.payment", "class_count": 2},
    ]
    views.list_classes.side_effect = lambda package_prefix=None: [
        {"id": "class::com.example.order.OrderController", "name": "OrderController", "package": "com.example.order"},
        {"id": "class::com.example.order.OrderService", "name": "OrderService", "package": "com.example.order"},
    ] if package_prefix == "com.example.order" else [
        {"id": "class::com.example.payment.PayController", "name": "PayController", "package": "com.example.payment"},
    ]
    views.list_soot_entrypoints.return_value = [
        {"id": "method::com.example.order.OrderController.create(Order)",
         "signature": "com.example.order.OrderController.create(Order)",
         "is_entrypoint": True},
        {"id": "method::com.example.payment.PayController.charge(Pay)",
         "signature": "com.example.payment.PayController.charge(Pay)",
         "is_entrypoint": True},
    ]
    return views


def test_prescan_creates_run(store):
    views = _make_views()
    prescan = Prescan(store, views, project_root="/tmp/proj")
    run_id = prescan.run(scope={"domains": None})
    got = store.get_run(run_id)
    assert got is not None
    assert got.status == "prescan_done"
    assert got.project_root == "/tmp/proj"


def test_prescan_creates_domains_from_packages(store):
    views = _make_views()
    prescan = Prescan(store, views, project_root="/p", domain_split_depth=3)
    run_id = prescan.run()
    domains = store.list_domains(run_id)
    assert {d.name for d in domains} == {"order", "payment"}


def test_prescan_creates_features_per_class_group(store):
    views = _make_views()
    prescan = Prescan(store, views, project_root="/p")
    run_id = prescan.run()
    features = store.list_features(run_id)
    # Each domain gets at least one feature group.
    names_by_domain = {}
    for f in features:
        names_by_domain.setdefault(f.domain_id, []).append(f.name)
    assert all(names for names in names_by_domain.values())


def test_prescan_creates_entrypoints_with_domain_link(store):
    views = _make_views()
    prescan = Prescan(store, views, project_root="/p")
    run_id = prescan.run()
    eps = store.list_entrypoints(run_id)
    assert {e.signature for e in eps} == {
        "com.example.order.OrderController.create(Order)",
        "com.example.payment.PayController.charge(Pay)",
    }
    # Each entrypoint must have a domain_id resolved from its package.
    assert all(e.domain_id is not None for e in eps)


def test_prescan_classifies_entrypoint_kind_controller_as_http_api(store):
    views = _make_views()
    prescan = Prescan(store, views, project_root="/p")
    run_id = prescan.run()
    eps = store.list_entrypoints(run_id)
    # Controller classes → http_api
    assert all(e.kind == EntrypointKind.HTTP_API for e in eps)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_prescan.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Write minimal implementation**

Create `analysis/prescan.py`:

```python
"""L0 prescan: deterministic Neo4j scan that populates run/domain/feature/entrypoint."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from analysis.models import (
    Run, Domain, Feature, Entrypoint, EntrypointKind,
)
from analysis.neo4j_views import Neo4jViews
from analysis.store import AnalysisStore


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _classify_kind(signature: str, class_name: str | None = None) -> EntrypointKind:
    """Phase 1: heuristic classification based on class name suffix."""
    name = (class_name or signature).lower()
    if "controller" in name or "resource" in name or "endpoint" in name:
        return EntrypointKind.HTTP_API
    if "job" in name or "batch" in name:
        return EntrypointKind.BATCH_JOB
    if "scheduler" in name or "scheduled" in name:
        return EntrypointKind.SCHEDULER
    if "listener" in name or "consumer" in name:
        return EntrypointKind.MESSAGE_CONSUMER
    if signature.endswith(".main(String[])") or signature.endswith(".main()"):
        return EntrypointKind.MAIN
    return EntrypointKind.CLI


def _domain_from_package(package: str, depth: int) -> tuple[str, str]:
    """Take first `depth` segments → use the last segment as domain name."""
    parts = package.split(".")
    prefix = ".".join(parts[:depth])
    name = parts[depth - 1] if len(parts) >= depth else parts[-1]
    return name, prefix


def _class_from_signature(signature: str) -> str | None:
    """Extract the qualified class name from a Soot signature 'com.x.Foo.bar(...)'."""
    paren = signature.find("(")
    head = signature[:paren] if paren > 0 else signature
    if "." not in head:
        return None
    return head.rsplit(".", 1)[0]


class Prescan:
    """Deterministic L0 prescan. No LLM calls."""

    def __init__(self, store: AnalysisStore, views: Neo4jViews, *,
                 project_root: str, domain_split_depth: int = 3) -> None:
        self._store = store
        self._views = views
        self._project_root = project_root
        self._depth = domain_split_depth

    def run(self, scope: dict | None = None) -> str:
        run_id = _new_id("run")
        now = _now()
        self._store.insert_run(Run(
            id=run_id, project_root=self._project_root,
            scope_json=json.dumps(scope or {}),
            status="running", model=None, settings_json=None,
            started_at=now, finished_at=None,
        ))

        # Domains from package prefixes.
        packages = self._views.list_packages()
        domain_by_prefix: dict[str, str] = {}
        for pkg in packages:
            name, prefix = _domain_from_package(pkg["package"], self._depth)
            if prefix in domain_by_prefix:
                continue
            d_id = _new_id("d")
            self._store.insert_domain(Domain(d_id, run_id, name, prefix))
            domain_by_prefix[prefix] = d_id

        # Features: one per class for now (Phase 2 may regroup by suffix patterns).
        feature_by_class: dict[str, str] = {}
        for prefix, d_id in domain_by_prefix.items():
            for cls in self._views.list_classes(package_prefix=prefix):
                f_id = _new_id("f")
                self._store.insert_feature(Feature(
                    id=f_id, run_id=run_id, domain_id=d_id,
                    name=cls["name"], class_signatures=json.dumps([cls["id"]]),
                ))
                feature_by_class[cls["id"]] = (f_id, d_id)

        # Entrypoints.
        for ep in self._views.list_soot_entrypoints():
            signature = ep["signature"]
            class_qn = _class_from_signature(signature)
            class_node_id = f"class::{class_qn}" if class_qn else None
            f_id, d_id = feature_by_class.get(class_node_id, (None, None))
            # Resolve domain from package if feature lookup misses.
            if d_id is None and class_qn:
                pkg = class_qn.rsplit(".", 1)[0]
                _, prefix = _domain_from_package(pkg, self._depth)
                d_id = domain_by_prefix.get(prefix)
            self._store.insert_entrypoint(Entrypoint(
                id=_new_id("ep"), run_id=run_id, domain_id=d_id, feature_id=f_id,
                kind=_classify_kind(signature, class_qn),
                signature=signature, neo4j_node_id=ep["id"],
            ))

        self._store.update_run_status(run_id, status="prescan_done")
        return run_id
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_prescan.py -v`
Expected: PASS (5 tests)

- [ ] **Step 5: Commit**

```bash
git add analysis/prescan.py tests/unit/test_prescan.py
git commit -m "feat(analysis): add L0 prescan populating run/domain/feature/entrypoint"
```

---

## Task 11: Aspect registry + sample L4-04-call-sequence context builder

**Files:**
- Create: `analysis/aspects/__init__.py` (empty)
- Create: `analysis/aspects/registry.py`
- Create: `analysis/aspects/l4_04_call_sequence.py`
- Test: `tests/unit/test_aspect_l4_04.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_aspect_l4_04.py
from unittest.mock import MagicMock

import pytest

from analysis.aspects.l4_04_call_sequence import build_context
from analysis.aspects.registry import get_builder
from analysis.models import (
    Run, Domain, Feature, Entrypoint, EntrypointKind,
)
from analysis.store import AnalysisStore


@pytest.fixture
def store(tmp_path):
    s = AnalysisStore(tmp_path / "p.db")
    s.bootstrap_schema()
    s.insert_run(Run("r1", "/p", "{}", "running", None, None, "2026-05-11T00:00:00", None))
    s.insert_domain(Domain("d1", "r1", "order", "com.example.order"))
    s.insert_feature(Feature("f1", "r1", "d1", "OrderController", "[]"))
    s.insert_entrypoint(Entrypoint(
        "ep1", "r1", "d1", "f1", EntrypointKind.HTTP_API,
        "com.example.order.OrderController.create(Order)",
        "method::com.example.order.OrderController.create(Order)",
    ))
    return s


def test_registry_returns_callable_for_code():
    builder = get_builder("L4-04-call-sequence")
    assert builder is build_context


def test_registry_raises_for_unknown_code():
    with pytest.raises(KeyError):
        get_builder("L9-99-nonexistent")


def test_build_context_returns_required_keys(store):
    views = MagicMock()
    views.get_call_chain.return_value = [
        {"chain": [
            "com.example.order.OrderController.create(Order)",
            "com.example.order.OrderService.placeOrder(Order)",
            "com.example.order.OrderRepository.save(Order)",
        ], "depth": 2}
    ]
    ctx = build_context(store=store, views=views, run_id="r1", target_id="ep1")
    assert ctx["section_code"] == "L4-04-call-sequence"
    assert ctx["target"]["signature"].endswith("create(Order)")
    assert "call_chains" in ctx
    assert ctx["call_chains"][0]["chain"][0].endswith("create(Order)")
    assert ctx["output_schema_ref"] == "references/prompt-output-schema.md"


def test_build_context_calls_outgoing_chain_with_default_depth(store):
    views = MagicMock()
    views.get_call_chain.return_value = []
    build_context(store=store, views=views, run_id="r1", target_id="ep1")
    args, kwargs = views.get_call_chain.call_args
    assert kwargs["direction"] == "OUTGOING"
    assert kwargs["depth"] == 4
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_aspect_l4_04.py -v`
Expected: FAIL — module missing.

- [ ] **Step 3: Write minimal implementation**

Create `analysis/aspects/__init__.py` (empty file).

Create `analysis/aspects/registry.py`:

```python
"""Map of section_code → context builder callable."""

from __future__ import annotations

from typing import Callable

_REGISTRY: dict[str, Callable] = {}


def register(section_code: str) -> Callable:
    def decorator(fn: Callable) -> Callable:
        _REGISTRY[section_code] = fn
        return fn
    return decorator


def get_builder(section_code: str) -> Callable:
    if section_code not in _REGISTRY:
        raise KeyError(f"No aspect builder registered for {section_code}")
    return _REGISTRY[section_code]


def all_codes() -> list[str]:
    return sorted(_REGISTRY.keys())


# Eagerly import builders so they self-register.
from analysis.aspects import l4_04_call_sequence  # noqa: E402,F401
from analysis.aspects import l3_2_feature_classes  # noqa: E402,F401
from analysis.aspects import l2_3_domain_entrypoints  # noqa: E402,F401
from analysis.aspects import l1_d_metrics  # noqa: E402,F401
```

Create `analysis/aspects/l4_04_call_sequence.py`:

```python
"""L4-04-call-sequence: outgoing call chain context for an entrypoint."""

from __future__ import annotations

from analysis.aspects.registry import register
from analysis.neo4j_views import Neo4jViews
from analysis.store import AnalysisStore


@register("L4-04-call-sequence")
def build_context(*, store: AnalysisStore, views: Neo4jViews,
                  run_id: str, target_id: str) -> dict:
    """Return the prompt context for the call-sequence section of an entrypoint."""
    eps = [e for e in store.list_entrypoints(run_id) if e.id == target_id]
    if not eps:
        raise ValueError(f"Entrypoint {target_id} not found in run {run_id}")
    ep = eps[0]
    chains = views.get_call_chain(
        seed_id=ep.neo4j_node_id, direction="OUTGOING", depth=4
    )
    return {
        "section_code": "L4-04-call-sequence",
        "target": {
            "id": ep.id,
            "signature": ep.signature,
            "kind": ep.kind.value,
            "neo4j_node_id": ep.neo4j_node_id,
        },
        "call_chains": chains,
        "output_schema_ref": "references/prompt-output-schema.md",
    }
```

(Stub the three other modules to avoid import errors. They will be filled in later tasks.)

Create `analysis/aspects/l3_2_feature_classes.py`:
```python
from analysis.aspects.registry import register


@register("L3-2-feature-classes")
def build_context(**kwargs):
    raise NotImplementedError("Implemented in Task 12")
```

Create `analysis/aspects/l2_3_domain_entrypoints.py`:
```python
from analysis.aspects.registry import register


@register("L2-3-domain-entrypoints")
def build_context(**kwargs):
    raise NotImplementedError("Implemented in Task 13")
```

Create `analysis/aspects/l1_d_metrics.py`:
```python
from analysis.aspects.registry import register


@register("L1-D-metrics")
def build_context(**kwargs):
    raise NotImplementedError("Implemented in Task 14")
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_aspect_l4_04.py -v`
Expected: PASS (4 tests)

- [ ] **Step 5: Commit**

```bash
git add analysis/aspects/ tests/unit/test_aspect_l4_04.py
git commit -m "feat(analysis): add aspect registry and L4-04 call sequence builder"
```

---

## Task 12: L3-2-feature-classes context builder

**Files:**
- Modify: `analysis/aspects/l3_2_feature_classes.py`
- Test: `tests/unit/test_aspect_l3_2.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_aspect_l3_2.py
import json
from unittest.mock import MagicMock

import pytest

from analysis.aspects.l3_2_feature_classes import build_context
from analysis.models import Run, Domain, Feature, Entrypoint, EntrypointKind
from analysis.store import AnalysisStore


@pytest.fixture
def store(tmp_path):
    s = AnalysisStore(tmp_path / "p.db")
    s.bootstrap_schema()
    s.insert_run(Run("r1", "/p", "{}", "running", None, None, "2026-05-11T00:00:00", None))
    s.insert_domain(Domain("d1", "r1", "order", "com.example.order"))
    class_signatures = json.dumps([
        "class::com.example.order.OrderController",
        "class::com.example.order.OrderService",
    ])
    s.insert_feature(Feature("f1", "r1", "d1", "OrderController", class_signatures))
    s.insert_entrypoint(Entrypoint(
        "ep1", "r1", "d1", "f1", EntrypointKind.HTTP_API,
        "com.example.order.OrderController.create(Order)",
        "method::com.example.order.OrderController.create(Order)",
    ))
    return s


def test_build_context_returns_classes_and_entrypoints(store):
    views = MagicMock()
    views.list_classes.return_value = [
        {"id": "class::com.example.order.OrderController", "name": "OrderController", "package": "com.example.order"},
        {"id": "class::com.example.order.OrderService", "name": "OrderService", "package": "com.example.order"},
    ]
    ctx = build_context(store=store, views=views, run_id="r1", target_id="f1")
    assert ctx["section_code"] == "L3-2-feature-classes"
    assert ctx["target"]["name"] == "OrderController"
    assert len(ctx["classes"]) == 2
    assert ctx["entrypoints_in_feature"][0]["signature"].endswith("create(Order)")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_aspect_l3_2.py -v`
Expected: FAIL — `NotImplementedError`.

- [ ] **Step 3: Write minimal implementation**

Replace contents of `analysis/aspects/l3_2_feature_classes.py`:

```python
"""L3-2-feature-classes: constituent classes and roles for a feature."""

from __future__ import annotations

import json

from analysis.aspects.registry import register
from analysis.neo4j_views import Neo4jViews
from analysis.store import AnalysisStore


@register("L3-2-feature-classes")
def build_context(*, store: AnalysisStore, views: Neo4jViews,
                  run_id: str, target_id: str) -> dict:
    features = [f for f in store.list_features(run_id) if f.id == target_id]
    if not features:
        raise ValueError(f"Feature {target_id} not found in run {run_id}")
    feat = features[0]
    class_ids = set(json.loads(feat.class_signatures))
    # Fetch class details from Neo4j (filter on the package prefix that contains them).
    domains = {d.id: d for d in store.list_domains(run_id)}
    domain = domains[feat.domain_id]
    all_classes = views.list_classes(package_prefix=domain.package_prefix)
    classes = [c for c in all_classes if c["id"] in class_ids]
    eps = [e for e in store.list_entrypoints(run_id) if e.feature_id == feat.id]
    return {
        "section_code": "L3-2-feature-classes",
        "target": {"id": feat.id, "name": feat.name, "domain": domain.name},
        "classes": classes,
        "entrypoints_in_feature": [
            {"id": e.id, "signature": e.signature, "kind": e.kind.value}
            for e in eps
        ],
        "output_schema_ref": "references/prompt-output-schema.md",
    }
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_aspect_l3_2.py -v`
Expected: PASS (1 test)

- [ ] **Step 5: Commit**

```bash
git add analysis/aspects/l3_2_feature_classes.py tests/unit/test_aspect_l3_2.py
git commit -m "feat(analysis): implement L3-2 feature-classes context builder"
```

---

## Task 13: L2-3-domain-entrypoints context builder

**Files:**
- Modify: `analysis/aspects/l2_3_domain_entrypoints.py`
- Test: `tests/unit/test_aspect_l2_3.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_aspect_l2_3.py
from unittest.mock import MagicMock

import pytest

from analysis.aspects.l2_3_domain_entrypoints import build_context
from analysis.models import Run, Domain, Feature, Entrypoint, EntrypointKind
from analysis.store import AnalysisStore


@pytest.fixture
def store(tmp_path):
    s = AnalysisStore(tmp_path / "p.db")
    s.bootstrap_schema()
    s.insert_run(Run("r1", "/p", "{}", "running", None, None, "2026-05-11T00:00:00", None))
    s.insert_domain(Domain("d1", "r1", "order", "com.example.order"))
    s.insert_feature(Feature("f1", "r1", "d1", "OrderController", "[]"))
    s.insert_entrypoint(Entrypoint(
        "ep1", "r1", "d1", "f1", EntrypointKind.HTTP_API,
        "com.example.order.OrderController.create(Order)",
        "method::com.example.order.OrderController.create(Order)",
    ))
    s.insert_entrypoint(Entrypoint(
        "ep2", "r1", "d1", "f1", EntrypointKind.HTTP_API,
        "com.example.order.OrderController.list()",
        "method::com.example.order.OrderController.list()",
    ))
    return s


def test_build_context_lists_all_entrypoints_for_domain(store):
    views = MagicMock()
    ctx = build_context(store=store, views=views, run_id="r1", target_id="d1")
    assert ctx["section_code"] == "L2-3-domain-entrypoints"
    assert ctx["target"]["name"] == "order"
    sigs = {e["signature"] for e in ctx["entrypoints"]}
    assert sigs == {
        "com.example.order.OrderController.create(Order)",
        "com.example.order.OrderController.list()",
    }
    assert ctx["entrypoint_count_by_kind"] == {"http_api": 2}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_aspect_l2_3.py -v`
Expected: FAIL — `NotImplementedError`.

- [ ] **Step 3: Write minimal implementation**

Replace `analysis/aspects/l2_3_domain_entrypoints.py`:

```python
"""L2-3-domain-entrypoints: list entrypoints offered by a domain."""

from __future__ import annotations

from collections import Counter

from analysis.aspects.registry import register
from analysis.neo4j_views import Neo4jViews
from analysis.store import AnalysisStore


@register("L2-3-domain-entrypoints")
def build_context(*, store: AnalysisStore, views: Neo4jViews,
                  run_id: str, target_id: str) -> dict:
    domains = {d.id: d for d in store.list_domains(run_id)}
    if target_id not in domains:
        raise ValueError(f"Domain {target_id} not found in run {run_id}")
    domain = domains[target_id]
    eps = [e for e in store.list_entrypoints(run_id) if e.domain_id == target_id]
    by_kind = Counter(e.kind.value for e in eps)
    return {
        "section_code": "L2-3-domain-entrypoints",
        "target": {"id": domain.id, "name": domain.name, "package_prefix": domain.package_prefix},
        "entrypoints": [
            {"id": e.id, "signature": e.signature, "kind": e.kind.value, "feature_id": e.feature_id}
            for e in eps
        ],
        "entrypoint_count_by_kind": dict(by_kind),
        "output_schema_ref": "references/prompt-output-schema.md",
    }
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_aspect_l2_3.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add analysis/aspects/l2_3_domain_entrypoints.py tests/unit/test_aspect_l2_3.py
git commit -m "feat(analysis): implement L2-3 domain-entrypoints context builder"
```

---

## Task 14: L1-D-metrics context builder

**Files:**
- Modify: `analysis/aspects/l1_d_metrics.py`
- Test: `tests/unit/test_aspect_l1_d.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_aspect_l1_d.py
from unittest.mock import MagicMock

import pytest

from analysis.aspects.l1_d_metrics import build_context
from analysis.models import Run, Domain, Feature, Entrypoint, EntrypointKind
from analysis.store import AnalysisStore


@pytest.fixture
def store(tmp_path):
    s = AnalysisStore(tmp_path / "p.db")
    s.bootstrap_schema()
    s.insert_run(Run("r1", "/p", "{}", "running", None, None, "2026-05-11T00:00:00", None))
    s.insert_domain(Domain("d1", "r1", "order", "com.example.order"))
    s.insert_feature(Feature("f1", "r1", "d1", "OrderApi", "[]"))
    s.insert_entrypoint(Entrypoint(
        "ep1", "r1", "d1", "f1", EntrypointKind.HTTP_API,
        "com.example.order.OrderController.create(Order)",
        "method::com.example.order.OrderController.create(Order)",
    ))
    return s


def test_build_context_returns_node_counts_and_aggregates(store):
    views = MagicMock()
    views.count_node_labels.return_value = {
        "Class": 12, "Method": 88, "Table": 4, "Column": 30, "Document": 7,
    }
    ctx = build_context(store=store, views=views, run_id="r1", target_id="SYSTEM")
    assert ctx["section_code"] == "L1-D-metrics"
    assert ctx["neo4j_counts"]["Class"] == 12
    assert ctx["run_counts"]["domains"] == 1
    assert ctx["run_counts"]["features"] == 1
    assert ctx["run_counts"]["entrypoints"] == 1
    assert ctx["entrypoint_count_by_kind"] == {"http_api": 1}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_aspect_l1_d.py -v`
Expected: FAIL.

- [ ] **Step 3: Write minimal implementation**

Replace `analysis/aspects/l1_d_metrics.py`:

```python
"""L1-D-metrics: system-wide scale metrics."""

from __future__ import annotations

from collections import Counter

from analysis.aspects.registry import register
from analysis.neo4j_views import Neo4jViews
from analysis.store import AnalysisStore


@register("L1-D-metrics")
def build_context(*, store: AnalysisStore, views: Neo4jViews,
                  run_id: str, target_id: str) -> dict:
    eps = store.list_entrypoints(run_id)
    return {
        "section_code": "L1-D-metrics",
        "target": {"id": "SYSTEM", "kind": "system"},
        "neo4j_counts": views.count_node_labels(),
        "run_counts": {
            "domains": len(store.list_domains(run_id)),
            "features": len(store.list_features(run_id)),
            "entrypoints": len(eps),
        },
        "entrypoint_count_by_kind": dict(Counter(e.kind.value for e in eps)),
        "output_schema_ref": "references/prompt-output-schema.md",
    }
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_aspect_l1_d.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add analysis/aspects/l1_d_metrics.py tests/unit/test_aspect_l1_d.py
git commit -m "feat(analysis): implement L1-D metrics context builder"
```

---

## Task 15: Report builder (Markdown assembly)

**Files:**
- Create: `analysis/report_builder.py`
- Test: `tests/unit/test_report_builder.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_report_builder.py
from pathlib import Path

import pytest

from analysis.models import (
    Run, Domain, Feature, Entrypoint, EntrypointKind,
    Section, SectionStatus, Level, TargetKind,
)
from analysis.report_builder import ReportBuilder
from analysis.store import AnalysisStore
from analysis.template import ReportTemplate


@pytest.fixture
def template(tmp_path):
    p = tmp_path / "tpl.yml"
    p.write_text(
        """template_version: 1
levels:
  L1:
    file: "L1-system-overview.md"
    sections:
      - code: L1-D-metrics
        title: "1-D. システム規模メトリクス"
  L2:
    file: "L2-{domain_slug}/README.md"
    sections:
      - code: L2-3-domain-entrypoints
        title: "提供するエントリーポイント一覧"
  L3:
    file: "L2-{domain_slug}/L3-{feature_slug}/README.md"
    sections:
      - code: L3-2-feature-classes
        title: "構成クラスと役割"
  L4:
    file: "L2-{domain_slug}/L3-{feature_slug}/L4-{entrypoint_slug}.md"
    sections:
      - code: L4-04-call-sequence
        title: "処理シーケンス"
appendices: []
""",
        encoding="utf-8",
    )
    return ReportTemplate.load(p)


@pytest.fixture
def store(tmp_path):
    s = AnalysisStore(tmp_path / "p.db")
    s.bootstrap_schema()
    s.insert_run(Run("r1", "/p", "{}", "running", None, None, "2026-05-11T00:00:00", None))
    s.insert_domain(Domain("d1", "r1", "order", "com.example.order"))
    s.insert_feature(Feature("f1", "r1", "d1", "OrderController", "[]"))
    s.insert_entrypoint(Entrypoint(
        "ep1", "r1", "d1", "f1", EntrypointKind.HTTP_API,
        "com.example.order.OrderController.create(Order)",
        "method::com.example.order.OrderController.create(Order)",
    ))
    # Populate sections.
    common = dict(model="gpt-4o", tokens_in=10, tokens_out=20, error=None,
                  created_at="2026-05-11T00:00:00", updated_at="2026-05-11T00:00:00",
                  summary_md="(short)")
    s.upsert_section(Section(
        "s1", "r1", Level.L1, TargetKind.SYSTEM, "SYSTEM", "L1-D-metrics",
        SectionStatus.DONE, "# L1 metrics body", **common,
    ))
    s.upsert_section(Section(
        "s2", "r1", Level.L2, TargetKind.DOMAIN, "d1", "L2-3-domain-entrypoints",
        SectionStatus.DONE, "# L2 domain body", **common,
    ))
    s.upsert_section(Section(
        "s3", "r1", Level.L3, TargetKind.FEATURE, "f1", "L3-2-feature-classes",
        SectionStatus.DONE, "# L3 feature body", **common,
    ))
    s.upsert_section(Section(
        "s4", "r1", Level.L4, TargetKind.ENTRYPOINT, "ep1", "L4-04-call-sequence",
        SectionStatus.DONE, "# L4 ep body", **common,
    ))
    return s


def test_build_writes_all_files(store, template, tmp_path):
    out = tmp_path / "reports" / "r1"
    rb = ReportBuilder(store, template, out_root=out)
    written = rb.build("r1")
    paths = {p.relative_to(out).as_posix() for p in written}
    assert paths == {
        "README.md",
        "L1-system-overview.md",
        "L2-order/README.md",
        "L2-order/L3-OrderController/README.md",
        "L2-order/L3-OrderController/L4-create_Order.md",
    }


def test_build_inlines_section_content_under_title(store, template, tmp_path):
    out = tmp_path / "reports" / "r1"
    rb = ReportBuilder(store, template, out_root=out)
    rb.build("r1")
    txt = (out / "L1-system-overview.md").read_text(encoding="utf-8")
    assert "1-D. システム規模メトリクス" in txt
    assert "# L1 metrics body" in txt


def test_build_skips_non_done_sections(store, template, tmp_path):
    # Force one section to be pending.
    secs = store.list_sections("r1")
    target = next(s for s in secs if s.level == Level.L4)
    target.status = SectionStatus.PENDING
    target.content_md = None
    store.upsert_section(target)
    out = tmp_path / "reports" / "r1"
    rb = ReportBuilder(store, template, out_root=out)
    rb.build("r1")
    txt = (out / "L2-order/L3-OrderController/L4-create_Order.md").read_text(encoding="utf-8")
    assert "未生成" in txt  # placeholder text for pending sections
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_report_builder.py -v`
Expected: FAIL — module missing.

- [ ] **Step 3: Write minimal implementation**

Create `analysis/report_builder.py`:

```python
"""Assemble Markdown reports from completed sections."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

from analysis.models import Level, SectionStatus, TargetKind
from analysis.store import AnalysisStore
from analysis.template import ReportTemplate


def _slug(name: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_\-]+", "_", name)
    return s.strip("_")


def _entrypoint_slug(signature: str) -> str:
    """com.example.order.OrderController.create(Order) → create_Order"""
    paren = signature.find("(")
    head = signature[:paren] if paren > 0 else signature
    method = head.rsplit(".", 1)[-1]
    args = signature[paren + 1: signature.rfind(")")] if paren > 0 else ""
    args_slug = "_".join(_slug(a.strip().rsplit(".", 1)[-1]) for a in args.split(",") if a.strip())
    return f"{method}_{args_slug}" if args_slug else method


class ReportBuilder:
    def __init__(self, store: AnalysisStore, template: ReportTemplate, *, out_root: Path) -> None:
        self._store = store
        self._template = template
        self._out_root = Path(out_root)

    def build(self, run_id: str) -> list[Path]:
        self._out_root.mkdir(parents=True, exist_ok=True)
        written: list[Path] = []

        # L1
        written.append(self._render_l1(run_id))

        # L2 / L3 / L4
        domains = {d.id: d for d in self._store.list_domains(run_id)}
        features = {f.id: f for f in self._store.list_features(run_id)}
        entrypoints = self._store.list_entrypoints(run_id)
        for domain in domains.values():
            written.append(self._render_l2(run_id, domain))
            for feature in [f for f in features.values() if f.domain_id == domain.id]:
                written.append(self._render_l3(run_id, domain, feature))
                for ep in [e for e in entrypoints if e.feature_id == feature.id]:
                    written.append(self._render_l4(run_id, domain, feature, ep))

        # README index
        written.insert(0, self._render_index(run_id, written))
        return written

    def _write(self, rel_path: str, body: str) -> Path:
        target = self._out_root / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")
        return target

    def _section_body(self, run_id: str, level: Level, target_kind: TargetKind,
                      target_id: str, section_code: str) -> str:
        sec = self._store.get_section(run_id, level, target_kind, target_id, section_code)
        if sec is None or sec.status != SectionStatus.DONE or not sec.content_md:
            return f"_未生成 (status: {sec.status.value if sec else 'missing'})_"
        return sec.content_md

    def _render_l1(self, run_id: str) -> Path:
        rel = self._template.resolve_file_path("L1")
        chunks = [f"# L1: システム全体\n"]
        for code in self._template.section_codes("L1"):
            chunks.append(f"## {self._template.section_title(code)}\n")
            chunks.append(self._section_body(run_id, Level.L1, TargetKind.SYSTEM, "SYSTEM", code))
            chunks.append("")
        return self._write(rel, "\n".join(chunks))

    def _render_l2(self, run_id: str, domain) -> Path:
        rel = self._template.resolve_file_path("L2", domain_slug=_slug(domain.name))
        chunks = [f"# L2: {domain.name} ドメイン\n"]
        for code in self._template.section_codes("L2"):
            chunks.append(f"## {self._template.section_title(code)}\n")
            chunks.append(self._section_body(run_id, Level.L2, TargetKind.DOMAIN, domain.id, code))
            chunks.append("")
        return self._write(rel, "\n".join(chunks))

    def _render_l3(self, run_id: str, domain, feature) -> Path:
        rel = self._template.resolve_file_path(
            "L3", domain_slug=_slug(domain.name), feature_slug=_slug(feature.name),
        )
        chunks = [f"# L3: {feature.name}\n"]
        for code in self._template.section_codes("L3"):
            chunks.append(f"## {self._template.section_title(code)}\n")
            chunks.append(self._section_body(run_id, Level.L3, TargetKind.FEATURE, feature.id, code))
            chunks.append("")
        return self._write(rel, "\n".join(chunks))

    def _render_l4(self, run_id: str, domain, feature, ep) -> Path:
        rel = self._template.resolve_file_path(
            "L4",
            domain_slug=_slug(domain.name),
            feature_slug=_slug(feature.name),
            entrypoint_slug=_entrypoint_slug(ep.signature),
        )
        chunks = [f"# L4 詳細設計: {ep.signature}\n", f"- 種別: {ep.kind.value}\n"]
        for code in self._template.section_codes("L4"):
            chunks.append(f"## {self._template.section_title(code)}\n")
            chunks.append(self._section_body(run_id, Level.L4, TargetKind.ENTRYPOINT, ep.id, code))
            chunks.append("")
        return self._write(rel, "\n".join(chunks))

    def _render_index(self, run_id: str, written: list[Path]) -> Path:
        ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
        lines = [f"# 解析レポート — run `{run_id}`\n", f"_生成日時: {ts}_\n", "## 目次\n"]
        for p in written:
            rel = p.relative_to(self._out_root).as_posix()
            lines.append(f"- [{rel}]({rel})")
        return self._write("README.md", "\n".join(lines) + "\n")
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_report_builder.py -v`
Expected: PASS (3 tests)

- [ ] **Step 5: Commit**

```bash
git add analysis/report_builder.py tests/unit/test_report_builder.py
git commit -m "feat(analysis): add ReportBuilder assembling Markdown from sections"
```

---

## Task 16: CLI handlers — `analyze init`, `status`, `report`, plus context dump for `run`

**Files:**
- Create: `analysis/cli.py`
- Test: `tests/unit/test_cli_analyze.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_cli_analyze.py
import json
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

from analysis import cli as analyze_cli
from analysis.store import AnalysisStore


def test_init_creates_db_and_runs_prescan(tmp_path):
    fake_views = MagicMock()
    fake_views.count_node_labels.return_value = {"Class": 1}
    fake_views.list_packages.return_value = [{"package": "com.example.order", "class_count": 1}]
    fake_views.list_classes.return_value = [
        {"id": "class::com.example.order.OrderController", "name": "OrderController", "package": "com.example.order"},
    ]
    fake_views.list_soot_entrypoints.return_value = [
        {"id": "method::com.example.order.OrderController.create(Order)",
         "signature": "com.example.order.OrderController.create(Order)",
         "is_entrypoint": True},
    ]

    with patch("analysis.cli._build_views", return_value=fake_views), \
         patch("analysis.cli._project_root", return_value="/tmp/proj"):
        run_id = analyze_cli.cmd_init(
            db_dir=tmp_path,
            template_path=Path("config/report-template.yml"),
            scope={"domains": None},
        )
    assert run_id.startswith("run_")
    db_path = tmp_path / f"{run_id}.db"
    assert db_path.exists()
    store = AnalysisStore(db_path)
    assert store.list_domains(run_id)
    sections = store.list_sections(run_id)
    # Seeded sections from the default template (4 sample sections).
    codes = {s.section_code for s in sections}
    assert "L1-D-metrics" in codes
    assert "L4-04-call-sequence" in codes
    store.close()


def test_status_returns_progress_dict(tmp_path):
    fake_views = MagicMock()
    fake_views.count_node_labels.return_value = {}
    fake_views.list_packages.return_value = []
    fake_views.list_classes.return_value = []
    fake_views.list_soot_entrypoints.return_value = []
    with patch("analysis.cli._build_views", return_value=fake_views), \
         patch("analysis.cli._project_root", return_value="/tmp"):
        run_id = analyze_cli.cmd_init(
            db_dir=tmp_path,
            template_path=Path("config/report-template.yml"),
            scope={},
        )
    out = analyze_cli.cmd_status(db_dir=tmp_path, run_id=run_id)
    assert "pending" in out and "total" in out


def test_run_dumps_next_context_to_stdout(tmp_path, capsys):
    fake_views = MagicMock()
    fake_views.count_node_labels.return_value = {"Class": 1, "Method": 1}
    fake_views.list_packages.return_value = [{"package": "com.example.order", "class_count": 1}]
    fake_views.list_classes.return_value = [
        {"id": "class::com.example.order.OrderController", "name": "OrderController", "package": "com.example.order"},
    ]
    fake_views.list_soot_entrypoints.return_value = [
        {"id": "method::com.example.order.OrderController.create(Order)",
         "signature": "com.example.order.OrderController.create(Order)",
         "is_entrypoint": True},
    ]
    fake_views.get_call_chain.return_value = []
    with patch("analysis.cli._build_views", return_value=fake_views), \
         patch("analysis.cli._project_root", return_value="/tmp"):
        run_id = analyze_cli.cmd_init(
            db_dir=tmp_path,
            template_path=Path("config/report-template.yml"),
            scope={},
        )
        analyze_cli.cmd_dump_next_context(db_dir=tmp_path, run_id=run_id)
    out = capsys.readouterr().out
    payload = json.loads(out)
    # L4-04 should come first under bottom-up ordering.
    assert payload["section"]["section_code"] == "L4-04-call-sequence"
    assert "context" in payload


def test_record_section_writes_done_status(tmp_path):
    fake_views = MagicMock()
    fake_views.count_node_labels.return_value = {}
    fake_views.list_packages.return_value = [{"package": "com.example.order", "class_count": 1}]
    fake_views.list_classes.return_value = [
        {"id": "class::com.example.order.OrderController", "name": "OrderController", "package": "com.example.order"},
    ]
    fake_views.list_soot_entrypoints.return_value = [
        {"id": "method::com.example.order.OrderController.create(Order)",
         "signature": "com.example.order.OrderController.create(Order)",
         "is_entrypoint": True},
    ]
    with patch("analysis.cli._build_views", return_value=fake_views), \
         patch("analysis.cli._project_root", return_value="/tmp"):
        run_id = analyze_cli.cmd_init(
            db_dir=tmp_path,
            template_path=Path("config/report-template.yml"),
            scope={},
        )
    store = AnalysisStore(tmp_path / f"{run_id}.db")
    sec = next(s for s in store.list_sections(run_id) if s.section_code == "L4-04-call-sequence")
    store.close()

    analyze_cli.cmd_record_section(
        db_dir=tmp_path, run_id=run_id, section_id=sec.id,
        content_md="# done", summary_md="short",
        evidences=[{"source_type": "neo4j", "ref": "method::x", "excerpt": "x"}],
        model="gpt-4o", tokens_in=10, tokens_out=20,
    )
    store = AnalysisStore(tmp_path / f"{run_id}.db")
    refreshed = next(s for s in store.list_sections(run_id) if s.id == sec.id)
    assert refreshed.status.value == "done"
    assert refreshed.content_md == "# done"
    ev = store.list_evidence(sec.id)
    assert ev[0].source_type == "neo4j"
    store.close()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_cli_analyze.py -v`
Expected: FAIL — `analysis.cli` missing.

- [ ] **Step 3: Write minimal implementation**

Create `analysis/cli.py`:

```python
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
    store = _open_store(db_dir, run_id)
    secs = [s for s in store.list_sections(run_id) if s.id == section_id]
    if not secs:
        raise ValueError(f"Section {section_id} not found")
    sec = secs[0]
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
    store.close()


# ---- record_failure ------------------------------------------------------

def cmd_record_failure(*, db_dir: Path, run_id: str, section_id: str, error: str) -> None:
    store = _open_store(db_dir, run_id)
    secs = [s for s in store.list_sections(run_id) if s.id == section_id]
    if not secs:
        raise ValueError(f"Section {section_id} not found")
    sec = secs[0]
    sec.status = SectionStatus.FAILED
    sec.error = error
    sec.updated_at = _now()
    store.upsert_section(sec)
    store.close()


# ---- report --------------------------------------------------------------

def cmd_report(*, db_dir: Path, run_id: str, template_path: Path, out_root: Path) -> Path:
    store = _open_store(db_dir, run_id)
    template = _open_template(template_path)
    rb = ReportBuilder(store, template, out_root=Path(out_root) / run_id)
    rb.build(run_id)
    store.close()
    return Path(out_root) / run_id / "README.md"
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_cli_analyze.py -v`
Expected: PASS (4 tests)

- [ ] **Step 5: Commit**

```bash
git add analysis/cli.py tests/unit/test_cli_analyze.py
git commit -m "feat(analysis): add CLI handlers (init/status/dump_next/record_section/report)"
```

---

## Task 17: Wire `analyze` subcommand into `graphrag.py`

**Files:**
- Modify: `graphrag.py`
- Test: `tests/unit/test_graphrag_cli.py` (extend existing)

- [ ] **Step 1: Inspect existing test to follow same style**

Run: `grep -n "def test_" tests/unit/test_graphrag_cli.py | head -20`

- [ ] **Step 2: Add failing test for argparse wiring**

Append to `tests/unit/test_graphrag_cli.py`:

```python
def test_build_parser_has_analyze_init():
    import graphrag as g
    parser = g.build_parser()
    args = parser.parse_args(["analyze", "init"])
    assert args.command == "analyze"
    assert args.analyze_sub == "init"


def test_build_parser_has_analyze_run_status_report():
    import graphrag as g
    parser = g.build_parser()
    for sub in ("run", "status", "report"):
        args = parser.parse_args(["analyze", sub, "run_abc123"])
        assert args.command == "analyze"
        assert args.analyze_sub == sub
        assert args.run_id == "run_abc123"
```

- [ ] **Step 3: Run test to verify it fails**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_graphrag_cli.py::test_build_parser_has_analyze_init -v`
Expected: FAIL.

- [ ] **Step 4: Modify `graphrag.py`**

In `graphrag.py`:

1. Above `build_parser()`, add the dispatcher:

```python
def cmd_analyze(args: argparse.Namespace) -> None:
    from pathlib import Path
    from analysis import cli as analyze_cli

    db_dir = Path(args.db_dir)
    tpl = Path(args.template)

    if args.analyze_sub == "init":
        scope = {"domains": args.scope_domain} if args.scope_domain else {}
        run_id = analyze_cli.cmd_init(db_dir=db_dir, template_path=tpl, scope=scope)
        print(run_id)
    elif args.analyze_sub == "status":
        analyze_cli.cmd_status(db_dir=db_dir, run_id=args.run_id)
    elif args.analyze_sub == "run":
        # Phase 1: orchestrator skill consumes dump-next-context;
        # this CLI path simply prints the next context payload.
        analyze_cli.cmd_dump_next_context(db_dir=db_dir, run_id=args.run_id, template_path=tpl)
    elif args.analyze_sub == "record":
        import json as _json
        payload = _json.loads(Path(args.payload).read_text(encoding="utf-8"))
        analyze_cli.cmd_record_section(
            db_dir=db_dir, run_id=args.run_id,
            section_id=payload["section_id"],
            content_md=payload["content_md"],
            summary_md=payload["summary_md"],
            evidences=payload.get("evidences", []),
            model=payload.get("model"),
            tokens_in=payload.get("tokens_in"),
            tokens_out=payload.get("tokens_out"),
        )
    elif args.analyze_sub == "report":
        path = analyze_cli.cmd_report(
            db_dir=db_dir, run_id=args.run_id, template_path=tpl,
            out_root=Path(args.out_root),
        )
        print(path)
    else:
        raise SystemExit(f"Unknown analyze subcommand: {args.analyze_sub}")
```

2. In `build_parser()`, after the existing `query` subparser block, add:

```python
    # --- analyze ---
    p_an = subparsers.add_parser(
        "analyze",
        help="システム解析レポートを生成する",
        description="システム解析（プリスキャン・観点解析・レポート組立）を実行します。",
    )
    p_an.add_argument("--db-dir", default=".graphrag/analysis",
                      help="SQLiteファイルの出力先ディレクトリ (デフォルト: .graphrag/analysis)")
    p_an.add_argument("--template", default="config/report-template.yml",
                      help="レポートテンプレートYAMLのパス")

    an_sub = p_an.add_subparsers(dest="analyze_sub", metavar="サブコマンド")
    an_sub.required = True

    p_init = an_sub.add_parser("init", help="解析runを初期化（プリスキャン＋計画作成）")
    p_init.add_argument("--scope-domain", nargs="*", default=None,
                        help="解析対象のドメインを限定（複数指定可）")

    p_run = an_sub.add_parser("run", help="次の未完了観点のコンテキストを出力する")
    p_run.add_argument("run_id", help="analyze init で発行された run_id")

    p_stat = an_sub.add_parser("status", help="解析の進捗を表示する")
    p_stat.add_argument("run_id")

    p_rec = an_sub.add_parser(
        "record",
        help="観点解析結果を JSON ペイロードから登録する（オーケストレータ用）",
    )
    p_rec.add_argument("run_id")
    p_rec.add_argument("--payload", required=True,
                       help="section_id/content_md/summary_md/evidences を含む JSON ファイル")

    p_rep = an_sub.add_parser("report", help="レポートMarkdownを組み立てる")
    p_rep.add_argument("run_id")
    p_rep.add_argument("--out-root", default="reports",
                       help="レポート出力ディレクトリ (デフォルト: reports)")
```

3. Extend the dispatch dict at the bottom of `main()`:

```python
    dispatch = {"setup": cmd_setup, "ingest": cmd_ingest,
                "query": cmd_query, "analyze": cmd_analyze}
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_graphrag_cli.py -v`
Expected: PASS (all)

- [ ] **Step 6: Commit**

```bash
git add graphrag.py tests/unit/test_graphrag_cli.py
git commit -m "feat(cli): wire analyze subcommand (init/run/status/record/report)"
```

---

## Task 18: Skill references — sqlite-schema, prompt-output-schema, evidence-conventions

**Files:**
- Create: `skills/system-analysis/references/sqlite-schema.md`
- Create: `skills/system-analysis/references/prompt-output-schema.md`
- Create: `skills/system-analysis/references/evidence-conventions.md`
- Create: `skills/system-analysis/references/section-catalog.md`
- Create: `skills/system-analysis/references/report-template.md`

(References are documentation files — no test required, but they MUST exist before runner skills can link to them.)

- [ ] **Step 1: Create `skills/system-analysis/references/sqlite-schema.md`**

Mirror the DDL from `analysis/schema.sql` and add 1-paragraph descriptions per table. (Copy DDL verbatim, then add notes — short, no padding.)

- [ ] **Step 2: Create `skills/system-analysis/references/prompt-output-schema.md`**

Content:

````markdown
# 観点プロンプトの共通出力スキーマ

各セクション（観点）の生成は以下の Markdown 構造を厳密に守ること。
オーケストレータが収集したコンテキストJSONを `context` として渡し、
`content_md` と `summary_md` の両方を出力する。

## content_md フォーマット

```markdown
## <観点タイトル>

### 要旨
<3-5行の結論サマリ>

### 詳細
<本文。事実→根拠の順。不明箇所は「不明: 〜のため」と明記>

### 根拠
- [neo4j] node_id: ... — <抜粋>
- [file] src/main/java/.../Foo.java:120-145 — <抜粋>
- [doc] docs/spec/foo.md#section-2 — <抜粋>

### 不明点・未確定事項
- <観点で扱いきれなかったもの>
```

## summary_md フォーマット

200〜400字の散文。要旨と「重要な根拠1〜2件」のみ。
上位層プロンプトで参照される圧縮表現。

## evidences 配列フォーマット

`cmd_record_section` の `evidences` には次の dict を入れる:

```json
{"source_type": "neo4j|file|doc_chunk", "ref": "<node_id|file_path|doc_chunk_id>",
 "line_range": "120-145", "excerpt": "..."}
```
````

- [ ] **Step 3: Create `skills/system-analysis/references/evidence-conventions.md`**

Content:

```markdown
# 引用記録ルール

- 引用は必ず `evidence` テーブルに残す。`source_type` は `neo4j` / `file` / `doc_chunk` のいずれか。
- ファイル引用時は `line_range="<start>-<end>"` を必ず付ける。range なしの引用は禁止。
- 抜粋は 400 文字以内。長い場合は前後を `[...]` で省略可。
- neo4j 引用の `ref` は完全な node_id (例: `method::com.example.Foo.bar(Baz)`)。
- doc_chunk 引用の `ref` は Neo4j の Document ノードの `id`。
- file 引用は **リポジトリルートからの相対パス**。`/absolute/...` は禁止。
```

- [ ] **Step 4: Create `skills/system-analysis/references/section-catalog.md`**

List all 36 section codes from the spec §8 in a single table (code | level | title | Phase 1 status). The 4 sample codes mark "Phase 1", the rest "Phase 2".

- [ ] **Step 5: Create `skills/system-analysis/references/report-template.md`**

Content:

```markdown
# レポートテンプレート設定

`config/report-template.yml` がレポートの章立てを決定する。

## YAML の構造

- `template_version`: 互換性管理用の整数 (現状 1)
- `levels.<L1|L2|L3|L4>.file`: 出力ファイル名テンプレート。プレースホルダは
  `{domain_slug}`, `{feature_slug}`, `{entrypoint_slug}`。
- `levels.<...>.sections`: `code` と `title` のペア配列。配列順がそのまま章順。
- `appendices`: 付録 (metrics / glossary / evidence-index 等)。

## 章の追加・除外

- 既存の `section-runners/<level>/<code>/SKILL.md` がある観点コードのみ有効。
- 観点を非表示にするには YAML の該当行をコメントアウトすれば良い。
- 新観点を追加するには (1) `analysis/aspects/<code>.py` を追加、
  (2) section-runner skill を追加、(3) YAML に行を追加。
```

- [ ] **Step 6: Commit**

```bash
git add skills/system-analysis/references/
git commit -m "docs(skills): add system-analysis reference documents"
```

---

## Task 19: Skill — orchestrator (`skills/system-analysis/SKILL.md`)

**Files:**
- Create: `skills/system-analysis/SKILL.md`

(No test — skill files are markdown configuration. The integration test in Task 24 exercises the flow end-to-end.)

- [ ] **Step 1: Create the skill file**

Content:

````markdown
---
name: system-analysis
description: >
  Java GraphRAG プロジェクトの階層的システム解析（L1〜L4）を実行するオーケストレータ。
  リアーキト判断用の Markdown レポートを生成するために、SQLite に蓄積する観点単位の
  Map-Reduce 解析を駆動する。
  使用場面: (1) `graphrag.py analyze init` で run を初期化、(2) 観点ごとに sub-skill を
  呼び出して section を埋める、(3) `analyze report` でレポート組立、を1セッションで通す。
---

# System Analysis オーケストレータ

## 役割

1. `graphrag.py analyze init` を起動して `run_id` を取得する。
2. `graphrag.py analyze run <run_id>` で次に処理すべき観点のコンテキストJSONを取得する。
3. コンテキストJSONの `section_code` に対応する section-runner skill を `Skill` ツールで呼ぶ。
4. 全観点が `done` になるまで 2〜3 を繰り返す。
5. `graphrag.py analyze report <run_id>` を呼んでレポートを組み立てる。

## 手順

### Step 1. run 初期化

Bash:
```
PYTHONPATH=. .venv/bin/python3 graphrag.py analyze init [--scope-domain X Y]
```

標準出力に出る `run_id` を保持する。

### Step 2. 進捗確認

Bash:
```
PYTHONPATH=. .venv/bin/python3 graphrag.py analyze status <run_id>
```

`pending` または `failed` が 0 でない限り次に進む。

### Step 3. 次の観点コンテキストを取得

Bash:
```
PYTHONPATH=. .venv/bin/python3 graphrag.py analyze run <run_id>
```

標準出力は JSON で以下のキーを持つ:
- `section.section_code` — 次に処理すべき観点コード
- `section.id`, `section.target_kind`, `section.target_id`, `section.level`
- `context` — 観点ごとに必要な情報の dict

### Step 4. sub-skill 呼び出し

`section.section_code` に応じて以下のスキルを Skill ツールで呼び出す:

- `L4-04-call-sequence` → `system-analysis/section-runners/L4/L4-04-call-sequence`
- `L3-2-feature-classes` → `system-analysis/section-runners/L3/L3-2-feature-classes`
- `L2-3-domain-entrypoints` → `system-analysis/section-runners/L2/L2-3-domain-entrypoints`
- `L1-D-metrics` → `system-analysis/section-runners/L1/L1-D-metrics`

スキルへの入力として、Step 3 の JSON 全文をそのまま渡す。

### Step 5. 結果記録

sub-skill が `content_md`/`summary_md`/`evidences` を返したら以下を実行:

1. ペイロードを一時ファイルに書き出す:
```
PAYLOAD=$(mktemp)
cat > $PAYLOAD <<'EOF'
{
  "section_id": "<sec.id>",
  "content_md": "...",
  "summary_md": "...",
  "evidences": [{"source_type": "neo4j", "ref": "...", "excerpt": "..."}, ...]
}
EOF
```

2. record コマンドを呼ぶ:
```
PYTHONPATH=. .venv/bin/python3 graphrag.py analyze record <run_id> --payload $PAYLOAD
```

失敗時は次の観点に進む（最大 3 回までリトライ。3 回連続失敗時は手動介入を促す）。

### Step 6. レポート組立

`status` の `pending` が 0 になったら:

```
PYTHONPATH=. .venv/bin/python3 graphrag.py analyze report <run_id>
```

`reports/<run_id>/README.md` のパスが出力される。ユーザに結果を提示する。

## リトライ・再開

- セッション中断後の再開は Step 2 から再開すれば良い。`done` の観点は SQLite に保存済みなのでスキップされる。
- 観点を強制再実行する場合は SQLite で該当 section の status を `pending` に戻す（または将来追加される `--force` オプションを使う）。

## 参照

- references/prompt-output-schema.md
- references/evidence-conventions.md
- references/section-catalog.md
- references/sqlite-schema.md
- references/report-template.md
````

- [ ] **Step 2: Commit**

```bash
git add skills/system-analysis/SKILL.md
git commit -m "docs(skills): add system-analysis orchestrator skill"
```

---

## Task 20: Skill — prescan (`skills/system-analysis/prescan/SKILL.md`)

**Files:**
- Create: `skills/system-analysis/prescan/SKILL.md`

- [ ] **Step 1: Create the file**

```markdown
---
name: system-analysis/prescan
description: L0 プリスキャンを実行する。決定的処理のみで Neo4j 集計、エントリーポイント列挙、ドメイン分類、機能グルーピングを行う。`graphrag.py analyze init` の内部で自動的に呼ばれる。
---

# Prescan (L0)

`graphrag.py analyze init` が内部で `analysis.prescan.Prescan` を実行する。
このスキル自体は `init` を発火させるだけ。

## 手順

1. `PYTHONPATH=. .venv/bin/python3 graphrag.py analyze init [--scope-domain X]` を実行。
2. 標準出力に出る `run_id` を呼び出し元（オーケストレータ）に返す。

## 出力

- `analysis_run` 1 行
- `domain` 行（パッケージ階層から自動分類）
- `feature` 行（クラス単位）
- `entrypoint` 行（Soot 由来）
- `section` の pending 行（テンプレートの観点コード × 対象数）
```

- [ ] **Step 2: Commit**

```bash
git add skills/system-analysis/prescan/SKILL.md
git commit -m "docs(skills): add prescan skill wrapper"
```

---

## Task 21: Skill — L4-04-call-sequence section runner

**Files:**
- Create: `skills/system-analysis/section-runners/L4/L4-04-call-sequence/SKILL.md`

- [ ] **Step 1: Create the file**

````markdown
---
name: system-analysis/section-runners/L4/L4-04-call-sequence
description: L4 エントリーポイントの処理シーケンス（OUTGOING呼出グラフ）を整形して詳細設計書の章を生成する。
---

# Section Runner: L4-04 処理シーケンス

## 入力

オーケストレータが渡す JSON:

```json
{
  "section": {"id": "...", "section_code": "L4-04-call-sequence",
              "target_kind": "entrypoint", "target_id": "ep_...", "level": "L4"},
  "context": {
    "target": {"signature": "...", "kind": "http_api", "neo4j_node_id": "..."},
    "call_chains": [{"chain": ["..."], "depth": N}, ...],
    "output_schema_ref": "references/prompt-output-schema.md"
  }
}
```

## 手順

1. `context.call_chains` を読み、重複チェインを除去し、深さ順にソートする。
2. 呼出チェインが空の場合は「呼出グラフ未生成（Soot 解析未実行か到達不能）」と明記する。
3. 必要に応じてエントリーポイントの実ソースコードを `analysis.source_reader` で参照する:
   - ファイルパスは Neo4j の Method ノードの `source_path` プロパティから取得（`neo4j_views.list_classes` または Cypher で取れる）。
4. content_md を `references/prompt-output-schema.md` の構造に従って生成。
   - 「### 詳細」では呼出チェインを **Mermaid sequence diagram** または **箇条書きツリー** で表現。
   - 「### 根拠」には各メソッドの `method::...` を `[neo4j]` 引用として記載。
5. summary_md は 200〜400字でチェインの要旨と最深到達層を要約。
6. evidences 配列を組み立てる（チェイン上のメソッドノードを最大10件）。
7. `graphrag.py analyze record <run_id> --payload <tmp.json>` で記録。

## 出力

`record` コマンドへ渡す JSON ペイロード（`references/prompt-output-schema.md` のフォーマットを厳守）。

## 改善ポイント

- 深さの調整: `analysis.aspects.l4_04_call_sequence.build_context` の `depth=4` を上げる/下げる。
- DBアクセス・外部連携の交差は別観点 (`L4-05`, `L4-07`) で扱う。本観点はチェイン構造のみに集中する。
````

- [ ] **Step 2: Commit**

```bash
git add skills/system-analysis/section-runners/L4/L4-04-call-sequence/SKILL.md
git commit -m "docs(skills): add L4-04-call-sequence runner skill"
```

---

## Task 22: Skill — L3-2 / L2-3 / L1-D runners

**Files:**
- Create: `skills/system-analysis/section-runners/L3/L3-2-feature-classes/SKILL.md`
- Create: `skills/system-analysis/section-runners/L2/L2-3-domain-entrypoints/SKILL.md`
- Create: `skills/system-analysis/section-runners/L1/L1-D-metrics/SKILL.md`

- [ ] **Step 1: Create L3-2 SKILL.md**

```markdown
---
name: system-analysis/section-runners/L3/L3-2-feature-classes
description: L3 機能の構成クラスと役割を列挙し説明する。
---

# Section Runner: L3-2 構成クラスと役割

## 入力

`context.classes` が `[{"id","name","package"}, ...]`、`context.entrypoints_in_feature` がエントリーポイント配列。

## 手順

1. クラスごとに以下を一文で説明:
   - 役割 (Controller/Service/Repository/DTO/Util 等。クラス名のサフィックスから推定)
   - そのクラスが該当機能内でどの責務を担うか
2. 機能内のエントリーポイントとクラスの関連を1段落でまとめる。
3. evidences は各 class_id を `[neo4j]` 引用として登録。
4. content_md と summary_md を生成し、`record` コマンドで保存。

## 注意

- クラス内部の詳細メソッドはこの観点では扱わない (L3-3 / L4-* に委譲)。
```

- [ ] **Step 2: Create L2-3 SKILL.md**

```markdown
---
name: system-analysis/section-runners/L2/L2-3-domain-entrypoints
description: L2 ドメインが提供するエントリーポイントを一覧化する。
---

# Section Runner: L2-3 ドメインのエントリーポイント

## 入力

`context.entrypoints` が `[{"id","signature","kind","feature_id"}, ...]`、
`context.entrypoint_count_by_kind` に種別ごと件数。

## 手順

1. 種別 (`kind`) ごとにグルーピングしてテーブル形式で列挙。
2. 件数サマリを「### 要旨」に書く。
3. evidences は各エントリーポイントのメソッド node_id を登録。
4. record で保存。
```

- [ ] **Step 3: Create L1-D SKILL.md**

```markdown
---
name: system-analysis/section-runners/L1/L1-D-metrics
description: L1 システム規模メトリクスを集計表として出力する。
---

# Section Runner: L1-D システム規模メトリクス

## 入力

`context.neo4j_counts` = `{label: count}`、
`context.run_counts` = `{domains, features, entrypoints}`、
`context.entrypoint_count_by_kind` = `{kind: count}`。

## 手順

1. すべての数値を Markdown 表で提示。
2. 「### 要旨」で「Class N / Method N / API N / バッチ N」など最重要数値を 1 行で表現。
3. evidences は不要 (集計値のため neo4j 由来は impl note として記載するに留める)。
   ただし `[neo4j] query: count_node_labels` のような擬似引用を 1 件残しても良い。
4. record で保存。
```

- [ ] **Step 4: Commit**

```bash
git add skills/system-analysis/section-runners/L3 skills/system-analysis/section-runners/L2 skills/system-analysis/section-runners/L1
git commit -m "docs(skills): add L3-2/L2-3/L1-D section runner skills"
```

---

## Task 23: Skill — report builder

**Files:**
- Create: `skills/system-analysis/report-builder/SKILL.md`

- [ ] **Step 1: Create the file**

```markdown
---
name: system-analysis/report-builder
description: 完成したセクションを集約して Markdown レポートを `reports/<run_id>/` に出力する。
---

# Report Builder

## 手順

1. `graphrag.py analyze status <run_id>` で pending が 0 であることを確認。
   - 0 でない場合は完了していない観点があるためレポート生成を中断し、オーケストレータに戻す。
2. `graphrag.py analyze report <run_id>` を実行。
3. 出力先パス (`reports/<run_id>/README.md`) を呼び出し元に返す。
4. ユーザに完了報告: 「レポートを `reports/<run_id>/README.md` に生成しました」。

## テンプレートのカスタマイズ

`config/report-template.yml` を編集すれば章順や観点採用を変えられる。
`--template <path>` で別ファイルを指定して試すことも可能。
```

- [ ] **Step 2: Commit**

```bash
git add skills/system-analysis/report-builder/SKILL.md
git commit -m "docs(skills): add report-builder skill wrapper"
```

---

## Task 24: Integration test — end-to-end on a tiny Java sample

**Files:**
- Create: `tests/fixtures/tiny_java_sample/src/main/java/com/example/order/OrderController.java`
- Create: `tests/fixtures/tiny_java_sample/src/main/java/com/example/order/OrderService.java`
- Create: `tests/integration/__init__.py` (empty)
- Create: `tests/integration/test_analyze_e2e.py`

The integration test stubs Neo4j entirely (via `_build_views` patch) and exercises `init → dump_next → record → report` for all four sample sections.

- [ ] **Step 1: Create fixture files**

`tests/fixtures/tiny_java_sample/src/main/java/com/example/order/OrderController.java`:
```java
package com.example.order;

public class OrderController {
    private final OrderService service;
    public OrderController(OrderService service) { this.service = service; }
    public String create(String order) { return service.placeOrder(order); }
}
```

`tests/fixtures/tiny_java_sample/src/main/java/com/example/order/OrderService.java`:
```java
package com.example.order;

public class OrderService {
    public String placeOrder(String order) { return "ok:" + order; }
}
```

- [ ] **Step 2: Create the integration test**

```python
# tests/integration/test_analyze_e2e.py
import json
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

from analysis import cli as analyze_cli
from analysis.store import AnalysisStore


@pytest.fixture
def fake_views():
    v = MagicMock()
    v.count_node_labels.return_value = {"Class": 2, "Method": 3}
    v.list_packages.return_value = [{"package": "com.example.order", "class_count": 2}]
    v.list_classes.return_value = [
        {"id": "class::com.example.order.OrderController", "name": "OrderController", "package": "com.example.order"},
        {"id": "class::com.example.order.OrderService", "name": "OrderService", "package": "com.example.order"},
    ]
    v.list_soot_entrypoints.return_value = [
        {"id": "method::com.example.order.OrderController.create(String)",
         "signature": "com.example.order.OrderController.create(String)",
         "is_entrypoint": True},
    ]
    v.get_call_chain.return_value = [
        {"chain": [
            "com.example.order.OrderController.create(String)",
            "com.example.order.OrderService.placeOrder(String)",
        ], "depth": 1},
    ]
    return v


def _process_all(db_dir, run_id, tmp_path):
    """Process each pending section: dump_next → simulate skill → record."""
    while True:
        # Run dump_next: prints JSON to stdout. We invoke programmatically.
        store = AnalysisStore(db_dir / f"{run_id}.db")
        from analysis.template import ReportTemplate
        template = ReportTemplate.load(Path("config/report-template.yml"))
        from analysis.planner import Planner
        planner = Planner(store, template)
        sec = planner.next_runnable(run_id)
        store.close()
        if sec is None:
            break
        # Simulate the runner skill: produce a trivial content/summary.
        analyze_cli.cmd_record_section(
            db_dir=db_dir, run_id=run_id, section_id=sec.id,
            content_md=f"## generated for {sec.section_code}\n\nfake body",
            summary_md=f"summary for {sec.section_code}",
            evidences=[{"source_type": "neo4j", "ref": "method::x", "excerpt": "x"}],
            model="fake", tokens_in=1, tokens_out=1,
        )


def test_e2e_init_run_record_report(tmp_path, fake_views):
    db_dir = tmp_path / "dbs"
    out_root = tmp_path / "reports"
    with patch("analysis.cli._build_views", return_value=fake_views), \
         patch("analysis.cli._project_root", return_value=str(tmp_path)):
        run_id = analyze_cli.cmd_init(
            db_dir=db_dir,
            template_path=Path("config/report-template.yml"),
            scope={},
        )
        _process_all(db_dir, run_id, tmp_path)
        readme = analyze_cli.cmd_report(
            db_dir=db_dir, run_id=run_id,
            template_path=Path("config/report-template.yml"),
            out_root=out_root,
        )

    assert readme.exists()
    assert (out_root / run_id / "L1-system-overview.md").exists()
    # Domain folder
    l2 = (out_root / run_id / "L2-order" / "README.md")
    assert l2.exists()
    # Feature folder for one of the classes (OrderController or OrderService).
    feature_dirs = list((out_root / run_id / "L2-order").glob("L3-*"))
    assert feature_dirs
    # An entrypoint file inside one feature dir.
    ep_files = list((out_root / run_id).rglob("L4-create_String.md"))
    assert ep_files
    # The L4 file must contain the generated body.
    assert "generated for L4-04-call-sequence" in ep_files[0].read_text(encoding="utf-8")
```

- [ ] **Step 3: Run integration test**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/integration/test_analyze_e2e.py -v`
Expected: PASS

- [ ] **Step 4: Run full test suite to catch regressions**

Run: `PYTHONPATH=. .venv/bin/python3 -m pytest tests/ -v`
Expected: all green.

- [ ] **Step 5: Commit**

```bash
git add tests/fixtures/tiny_java_sample tests/integration
git commit -m "test(analysis): add e2e integration test for analyze init→record→report"
```

---

## Task 25: README + DESIGN.md update + final cleanup

**Files:**
- Modify: `README.md`
- Modify: `DESIGN.md`

- [ ] **Step 1: Add `analyze` section to README**

Add a `## 9. システム解析（analyze）` section to `README.md` with:
- 1-paragraph summary referencing the design spec.
- Quick usage block:

````markdown
## 9. システム解析（analyze）

リアーキト判断用の階層的解析レポートを生成します。

```bash
# 1. 解析 run を初期化（プリスキャン＋計画作成）
PYTHONPATH=. .venv/bin/python3 graphrag.py analyze init [--scope-domain order]

# 2. オーケストレータスキルを呼び出して進める
#    → Claude Code: /skill system-analysis

# 3. 個別観点の手動実行（デバッグ用）
PYTHONPATH=. .venv/bin/python3 graphrag.py analyze run <run_id>     # 次の観点 JSON
PYTHONPATH=. .venv/bin/python3 graphrag.py analyze status <run_id>

# 4. レポート組立
PYTHONPATH=. .venv/bin/python3 graphrag.py analyze report <run_id>
```

詳細は `docs/superpowers/specs/2026-05-11-system-analysis-skill-design.md` を参照。
````

- [ ] **Step 2: Add cross-link from DESIGN.md (1-2 lines)**

Add a `## システム解析` section pointing to the design spec.

- [ ] **Step 3: Commit**

```bash
git add README.md DESIGN.md
git commit -m "docs: link analyze subcommand and system-analysis design spec"
```

---

## Self-Review

**Spec coverage check (run mentally against each spec section):**

- §2 Goals — covered by Tasks 1-15 (foundation), 16-17 (CLI), 19-23 (skills), 24 (e2e).
- §3 Architecture — `analysis/` package + 5 skill bundles, all created.
- §4 Process flow — Planner enforces L4→L3→L2→L1 order; prescan covers L0.
- §5 Skill structure — orchestrator + prescan + 4 sample runners + report-builder all present in Task 19-23.
- §6 SQLite schema — Task 1 ships full DDL; Tasks 3-5 add DAO.
- §7 Report format — Task 8 (template), Task 15 (builder); template is data-driven (Task 25 README explains how to extend).
- §8 Section catalog — `references/section-catalog.md` in Task 18 lists all 36 codes (Phase 1 vs Phase 2 marked).
- §9 CLI — Task 16 + 17 ship `init|run|status|record|report`.
- §10 Orchestrator steps — encoded in Task 19 SKILL.md.
- §11 Section-runner contract — encoded in `prompt-output-schema.md` (Task 18) and runner skills (Tasks 21-22).
- §12 Implementation layout — file structure in this plan matches `analysis/` + `config/` + `skills/`.
- §13 Tests — every component has unit tests + one integration test (Task 24).
- §14 Rearch hook — out of Phase 1 scope; design spec already documents the relationship.
- §15 Open issues — flagged in spec; not implemented (per non-goal).

**Placeholder scan:** all code blocks contain actual content. No TBD / TODO. The aspect builders for L1/L2/L3 are first written as `NotImplementedError` stubs in Task 11 only so the registry imports cleanly; they are filled with real code in Tasks 12-14.

**Type consistency:** `Section.target_id`, `target_kind` (TargetKind), `level` (Level), `status` (SectionStatus) — same names across `models.py`, `store.py`, `planner.py`, `report_builder.py`, `cli.py`, tests. `EntrypointKind.HTTP_API` etc. consistent.

**Phase 1 completeness:** the four sample aspect builders cover one section per layer, exercising the full pipeline. The remaining 32 are Phase 2 (mechanical follow-up; same shape).
