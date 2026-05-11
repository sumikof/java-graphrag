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
