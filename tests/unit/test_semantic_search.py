"""Tests for SemanticSearch."""

from unittest.mock import MagicMock, call

import pytest

from query_engine.semantic_search import SearchResult, SemanticSearch


@pytest.fixture
def mock_client():
    return MagicMock()


@pytest.fixture
def mock_embedder():
    embedder = MagicMock()
    embedder.embed_text.return_value = [0.1, 0.2, 0.3]
    return embedder


@pytest.fixture
def searcher(mock_client, mock_embedder):
    return SemanticSearch(client=mock_client, embedding_service=mock_embedder)


def test_search_calls_embed_text(searcher, mock_embedder, mock_client):
    mock_client.run_query.return_value = []
    searcher.search("find payment methods")
    mock_embedder.embed_text.assert_called_once_with("find payment methods")


def test_search_queries_all_default_types(searcher, mock_client, mock_embedder):
    mock_client.run_query.return_value = []
    searcher.search("test query")
    # Should have called run_query for each of the 6 default types
    assert mock_client.run_query.call_count == 6


def test_search_queries_only_specified_node_types(searcher, mock_client, mock_embedder):
    mock_client.run_query.return_value = []
    searcher.search("test query", node_types=["Method", "Document"])
    assert mock_client.run_query.call_count == 2


def test_search_uses_correct_index_for_method(searcher, mock_client, mock_embedder):
    mock_client.run_query.return_value = []
    searcher.search("test", node_types=["Method"])
    call_args = mock_client.run_query.call_args
    # The query should reference the method index
    cypher = call_args[0][0]
    assert "vector_method_embedding" in cypher


def test_search_uses_correct_index_for_document(searcher, mock_client, mock_embedder):
    mock_client.run_query.return_value = []
    searcher.search("test", node_types=["Document"])
    call_args = mock_client.run_query.call_args
    cypher = call_args[0][0]
    assert "vector_document_embedding" in cypher


def test_search_passes_top_k_and_embedding(searcher, mock_client, mock_embedder):
    mock_embedder.embed_text.return_value = [0.5, 0.6]
    mock_client.run_query.return_value = []
    searcher.search("test", node_types=["Method"], top_k=5)
    call_args = mock_client.run_query.call_args
    params = call_args[0][1]
    assert params["top_k"] == 5
    assert params["embedding"] == [0.5, 0.6]


def test_search_returns_search_result_list(searcher, mock_client, mock_embedder):
    mock_client.run_query.return_value = [
        {"node_id": "m1", "score": 0.9, "node_type": "Method", "props": {"name": "pay"}},
    ]
    results = searcher.search("test", node_types=["Method"])
    assert len(results) == 1
    assert isinstance(results[0], SearchResult)
    assert results[0].node_id == "m1"
    assert results[0].score == 0.9
    assert results[0].node_type == "Method"


def test_search_results_sorted_by_score_descending(searcher, mock_client, mock_embedder):
    def side_effect(query, params):
        if "vector_method_embedding" in query:
            return [
                {"node_id": "m1", "score": 0.5, "node_type": "Method", "props": {}},
            ]
        elif "vector_document_embedding" in query:
            return [
                {"node_id": "d1", "score": 0.9, "node_type": "Document", "props": {}},
            ]
        return []

    mock_client.run_query.side_effect = side_effect
    results = searcher.search("test", node_types=["Method", "Document"])
    assert results[0].score >= results[1].score
    assert results[0].node_id == "d1"


def test_search_result_properties_populated(searcher, mock_client, mock_embedder):
    mock_client.run_query.return_value = [
        {
            "node_id": "c1",
            "score": 0.8,
            "node_type": "Class",
            "props": {"name": "PaymentService", "file": "PaymentService.java"},
        }
    ]
    results = searcher.search("test", node_types=["Class"])
    assert results[0].properties["name"] == "PaymentService"


def test_search_empty_results(searcher, mock_client, mock_embedder):
    mock_client.run_query.return_value = []
    results = searcher.search("nothing matches", node_types=["Variable"])
    assert results == []


def test_search_raises_on_unknown_node_type(mock_client, mock_embedder):
    search = SemanticSearch(mock_client, mock_embedder)
    with pytest.raises(ValueError, match="Unknown node_type"):
        search.search("query", node_types=["UnknownType"])


def test_search_uses_correct_index_for_table(searcher, mock_client, mock_embedder):
    mock_client.run_query.return_value = []
    searcher.search("test", node_types=["Table"])
    call_args = mock_client.run_query.call_args
    cypher = call_args[0][0]
    assert "vector_table_embedding" in cypher
