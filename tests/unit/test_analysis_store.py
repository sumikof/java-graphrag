import json
import sqlite3
from pathlib import Path

import pytest

from analysis.store import AnalysisStore
from analysis.models import (
    Run, Domain, Feature, Entrypoint, EntrypointKind,
)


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
