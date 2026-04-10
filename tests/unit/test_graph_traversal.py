"""Tests for GraphTraversal."""

from unittest.mock import MagicMock

import pytest

from query_engine.graph_traversal import GraphTraversal, TraversalResult


@pytest.fixture
def mock_client():
    return MagicMock()


@pytest.fixture
def traversal(mock_client):
    return GraphTraversal(client=mock_client)


# --- traverse_calls ---

def test_traverse_calls_outgoing_calls_correct_cypher(traversal, mock_client):
    mock_client.run_query.return_value = []
    traversal.traverse_calls(["m1", "m2"], direction="OUTGOING", depth=3)
    call_args = mock_client.run_query.call_args
    cypher = call_args[0][0]
    # OUTGOING: start -> called methods
    assert "CALLS" in cypher
    assert "start" in cypher.lower() or "m.id" in cypher or "$ids" in cypher


def test_traverse_calls_incoming_calls_correct_cypher(traversal, mock_client):
    mock_client.run_query.return_value = []
    traversal.traverse_calls(["m1"], direction="INCOMING", depth=2)
    call_args = mock_client.run_query.call_args
    cypher = call_args[0][0]
    assert "CALLS" in cypher


def test_traverse_calls_passes_ids_param(traversal, mock_client):
    mock_client.run_query.return_value = []
    traversal.traverse_calls(["x1", "x2"], direction="OUTGOING")
    call_args = mock_client.run_query.call_args
    params = call_args[0][1]
    assert params["ids"] == ["x1", "x2"]


def test_traverse_calls_passes_depth(traversal, mock_client):
    mock_client.run_query.return_value = []
    traversal.traverse_calls(["m1"], direction="OUTGOING", depth=5)
    call_args = mock_client.run_query.call_args
    cypher = call_args[0][0]
    assert "5" in cypher


def test_traverse_calls_returns_traversal_result(traversal, mock_client):
    mock_client.run_query.return_value = [
        {"nodes": [{"id": "m1"}], "relationships": [{"type": "CALLS"}]}
    ]
    result = traversal.traverse_calls(["m1"])
    assert isinstance(result, TraversalResult)


def test_traverse_calls_result_has_nodes_and_edges(traversal, mock_client):
    mock_client.run_query.return_value = [
        {"nodes": [{"id": "a"}, {"id": "b"}], "relationships": [{"src": "a", "tgt": "b"}]}
    ]
    result = traversal.traverse_calls(["a"])
    assert isinstance(result.nodes, list)
    assert isinstance(result.edges, list)


def test_traverse_calls_both_direction(traversal, mock_client):
    mock_client.run_query.return_value = []
    traversal.traverse_calls(["m1"], direction="BOTH", depth=2)
    call_args = mock_client.run_query.call_args
    cypher = call_args[0][0]
    assert "CALLS" in cypher


# --- get_related_documents ---

def test_get_related_documents_calls_cypher(traversal, mock_client):
    mock_client.run_query.return_value = []
    traversal.get_related_documents(["m1", "m2"])
    call_args = mock_client.run_query.call_args
    cypher = call_args[0][0]
    assert "Document" in cypher
    assert "IMPLEMENTS" in cypher or "DESCRIBES" in cypher


def test_get_related_documents_passes_ids(traversal, mock_client):
    mock_client.run_query.return_value = []
    traversal.get_related_documents(["n1", "n2"])
    call_args = mock_client.run_query.call_args
    params = call_args[0][1]
    assert params["ids"] == ["n1", "n2"]


def test_get_related_documents_returns_list(traversal, mock_client):
    mock_client.run_query.return_value = [{"d": {"id": "doc1", "title": "Spec"}}]
    result = traversal.get_related_documents(["m1"])
    assert isinstance(result, list)


def test_get_related_documents_empty(traversal, mock_client):
    mock_client.run_query.return_value = []
    result = traversal.get_related_documents(["none"])
    assert result == []


# --- get_related_tables ---

def test_get_related_tables_calls_cypher(traversal, mock_client):
    mock_client.run_query.return_value = []
    traversal.get_related_tables(["m1"])
    call_args = mock_client.run_query.call_args
    cypher = call_args[0][0]
    assert "READS" in cypher or "WRITES" in cypher


def test_get_related_tables_passes_ids(traversal, mock_client):
    mock_client.run_query.return_value = []
    traversal.get_related_tables(["m1", "m2"])
    call_args = mock_client.run_query.call_args
    params = call_args[0][1]
    assert params["ids"] == ["m1", "m2"]


def test_get_related_tables_returns_list(traversal, mock_client):
    mock_client.run_query.return_value = [{"t": {"name": "orders"}, "type": "Table"}]
    result = traversal.get_related_tables(["m1"])
    assert isinstance(result, list)


def test_get_related_tables_empty(traversal, mock_client):
    mock_client.run_query.return_value = []
    result = traversal.get_related_tables([])
    assert result == []
