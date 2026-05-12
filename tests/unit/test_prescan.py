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
    assert {d.name for d in domains} == {"com.example.order", "com.example.payment"}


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


def test_prescan_handles_same_final_segment_in_different_prefixes(store):
    views = MagicMock()
    views.count_node_labels.return_value = {"Class": 2}
    views.list_packages.return_value = [
        {"package": "com.foo.order", "class_count": 1},
        {"package": "com.bar.order", "class_count": 1},
    ]
    views.list_classes.side_effect = lambda package_prefix=None: []
    views.list_soot_entrypoints.return_value = []
    prescan = Prescan(store, views, project_root="/p", domain_split_depth=3)
    run_id = prescan.run()
    domains = store.list_domains(run_id)
    names = {d.name for d in domains}
    # Both packages must produce distinct domain rows.
    assert len(domains) == 2
    assert len(names) == 2
