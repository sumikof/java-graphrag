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
