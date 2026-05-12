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
