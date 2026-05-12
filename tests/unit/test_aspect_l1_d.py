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
