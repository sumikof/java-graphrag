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
