"""Tests for graph/graph_builder.py"""
from unittest.mock import MagicMock, call, patch

import pytest

from graph.graph_builder import GraphBuilder
from graph.models import ClassNode, GraphEdge, MethodNode


def make_mock_client():
    """Return a MagicMock Neo4jClient."""
    client = MagicMock()
    client.run_write = MagicMock()
    client.run_query = MagicMock(return_value=[])
    return client


# ---------------------------------------------------------------------------
# upsert_node
# ---------------------------------------------------------------------------

def test_upsert_node_calls_run_write():
    """upsert_node calls client.run_write at least once."""
    client = make_mock_client()
    builder = GraphBuilder(client)
    node = ClassNode(
        id="com.example.Foo",
        name="Foo",
        qualified_name="com.example.Foo",
        type="class",
        file_path="Foo.java",
        package="com.example",
    )
    builder.upsert_node(node, "Class")
    client.run_write.assert_called_once()


def test_upsert_node_uses_merge():
    """upsert_node Cypher contains MERGE."""
    client = make_mock_client()
    builder = GraphBuilder(client)
    node = ClassNode(
        id="com.example.Bar",
        name="Bar",
        qualified_name="com.example.Bar",
        type="interface",
        file_path="Bar.java",
        package="com.example",
    )
    builder.upsert_node(node, "Class")
    cypher, params = client.run_write.call_args[0]
    assert "MERGE" in cypher


def test_upsert_node_uses_label():
    """upsert_node Cypher contains the given label."""
    client = make_mock_client()
    builder = GraphBuilder(client)
    node = MethodNode(
        id="m1",
        name="run",
        qualified_name="pkg.Runner#run",
        signature="void run()",
        return_type="void",
    )
    builder.upsert_node(node, "Method")
    cypher, params = client.run_write.call_args[0]
    assert "Method" in cypher


def test_upsert_node_passes_id_param():
    """upsert_node passes the node id as a parameter."""
    client = make_mock_client()
    builder = GraphBuilder(client)
    node = ClassNode(
        id="unique-id-123",
        name="X",
        qualified_name="pkg.X",
        type="class",
        file_path="X.java",
        package="pkg",
    )
    builder.upsert_node(node, "Class")
    _, params = client.run_write.call_args[0]
    assert params.get("id") == "unique-id-123"


def test_upsert_node_passes_props():
    """upsert_node passes node properties (other than id) as a parameter."""
    client = make_mock_client()
    builder = GraphBuilder(client)
    node = ClassNode(
        id="pkg.Foo",
        name="Foo",
        qualified_name="pkg.Foo",
        type="class",
        file_path="Foo.java",
        package="pkg",
    )
    builder.upsert_node(node, "Class")
    _, params = client.run_write.call_args[0]
    # props should contain name
    assert "props" in params
    assert params["props"]["name"] == "Foo"


def test_upsert_node_uses_set():
    """upsert_node Cypher uses SET to update properties."""
    client = make_mock_client()
    builder = GraphBuilder(client)
    node = ClassNode(
        id="x",
        name="X",
        qualified_name="pkg.X",
        type="class",
        file_path="X.java",
        package="pkg",
    )
    builder.upsert_node(node, "Class")
    cypher, _ = client.run_write.call_args[0]
    assert "SET" in cypher


# ---------------------------------------------------------------------------
# upsert_edge
# ---------------------------------------------------------------------------

def test_upsert_edge_calls_run_write():
    """upsert_edge calls client.run_write."""
    client = make_mock_client()
    builder = GraphBuilder(client)
    edge = GraphEdge(source_id="a", target_id="b", type="CALLS")
    builder.upsert_edge(edge)
    client.run_write.assert_called_once()


def test_upsert_edge_uses_merge():
    """upsert_edge Cypher contains MERGE."""
    client = make_mock_client()
    builder = GraphBuilder(client)
    edge = GraphEdge(source_id="a", target_id="b", type="CALLS")
    builder.upsert_edge(edge)
    cypher, params = client.run_write.call_args[0]
    assert "MERGE" in cypher


def test_upsert_edge_uses_relationship_type():
    """upsert_edge Cypher contains the relationship type."""
    client = make_mock_client()
    builder = GraphBuilder(client)
    edge = GraphEdge(source_id="a", target_id="b", type="DECLARES")
    builder.upsert_edge(edge)
    cypher, params = client.run_write.call_args[0]
    assert "DECLARES" in cypher


def test_upsert_edge_passes_source_and_target():
    """upsert_edge passes source_id and target_id as parameters."""
    client = make_mock_client()
    builder = GraphBuilder(client)
    edge = GraphEdge(source_id="src-1", target_id="tgt-2", type="USES")
    builder.upsert_edge(edge)
    _, params = client.run_write.call_args[0]
    assert params.get("source_id") == "src-1"
    assert params.get("target_id") == "tgt-2"


# ---------------------------------------------------------------------------
# batch_upsert_nodes
# ---------------------------------------------------------------------------

def test_batch_upsert_nodes_calls_run_write():
    """batch_upsert_nodes calls client.run_write."""
    client = make_mock_client()
    builder = GraphBuilder(client)
    nodes = [
        ClassNode(id=f"cls{i}", name=f"C{i}", qualified_name=f"pkg.C{i}",
                  type="class", file_path=f"C{i}.java", package="pkg")
        for i in range(3)
    ]
    builder.batch_upsert_nodes(nodes, "Class")
    client.run_write.assert_called_once()


def test_batch_upsert_nodes_uses_unwind():
    """batch_upsert_nodes Cypher uses UNWIND for efficiency."""
    client = make_mock_client()
    builder = GraphBuilder(client)
    nodes = [
        ClassNode(id="c1", name="C1", qualified_name="pkg.C1",
                  type="class", file_path="C1.java", package="pkg"),
        ClassNode(id="c2", name="C2", qualified_name="pkg.C2",
                  type="class", file_path="C2.java", package="pkg"),
    ]
    builder.batch_upsert_nodes(nodes, "Class")
    cypher, params = client.run_write.call_args[0]
    assert "UNWIND" in cypher


def test_batch_upsert_nodes_passes_all_nodes():
    """batch_upsert_nodes passes all nodes in the parameters."""
    client = make_mock_client()
    builder = GraphBuilder(client)
    nodes = [
        ClassNode(id="c1", name="C1", qualified_name="pkg.C1",
                  type="class", file_path="C1.java", package="pkg"),
        ClassNode(id="c2", name="C2", qualified_name="pkg.C2",
                  type="class", file_path="C2.java", package="pkg"),
    ]
    builder.batch_upsert_nodes(nodes, "Class")
    _, params = client.run_write.call_args[0]
    # The batch parameter should contain 2 items
    rows = params.get("rows") or params.get("batch") or params.get("nodes")
    assert rows is not None
    assert len(rows) == 2


def test_batch_upsert_nodes_empty_list():
    """batch_upsert_nodes with empty list should not call run_write."""
    client = make_mock_client()
    builder = GraphBuilder(client)
    builder.batch_upsert_nodes([], "Class")
    client.run_write.assert_not_called()


# ---------------------------------------------------------------------------
# batch_upsert_edges
# ---------------------------------------------------------------------------

def test_batch_upsert_edges_calls_run_write():
    """batch_upsert_edges calls client.run_write."""
    client = make_mock_client()
    builder = GraphBuilder(client)
    edges = [
        GraphEdge(source_id="a", target_id="b", type="CALLS"),
        GraphEdge(source_id="b", target_id="c", type="CALLS"),
    ]
    builder.batch_upsert_edges(edges)
    client.run_write.assert_called()


def test_batch_upsert_edges_uses_unwind():
    """batch_upsert_edges Cypher uses UNWIND."""
    client = make_mock_client()
    builder = GraphBuilder(client)
    edges = [
        GraphEdge(source_id="a", target_id="b", type="DECLARES"),
    ]
    builder.batch_upsert_edges(edges)
    # At least one call should use UNWIND
    calls = client.run_write.call_args_list
    assert any("UNWIND" in c[0][0] for c in calls)


def test_batch_upsert_edges_empty_list():
    """batch_upsert_edges with empty list should not call run_write."""
    client = make_mock_client()
    builder = GraphBuilder(client)
    builder.batch_upsert_edges([])
    client.run_write.assert_not_called()
