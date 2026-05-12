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
