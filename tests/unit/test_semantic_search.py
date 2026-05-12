"""Tests for SemanticSearch."""

from unittest.mock import MagicMock, call

import pytest

from query_engine.semantic_search import MissingEmbeddingsError, SearchResult, SemanticSearch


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
    # 6 coverage checks + 6 vector searches = 12 total run_query calls
    assert mock_client.run_query.call_count == 12


def test_search_queries_only_specified_node_types(searcher, mock_client, mock_embedder):
    mock_client.run_query.return_value = []
    searcher.search("test query", node_types=["Method", "Document"])
    # 2 coverage checks + 2 vector searches = 4 total run_query calls
    assert mock_client.run_query.call_count == 4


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
    mock_client.run_query.side_effect = [
        [{"total": 1, "missing": 0}],  # coverage check
        [{"node_id": "m1", "score": 0.9, "node_type": "Method", "props": {"name": "pay"}}],
    ]
    results = searcher.search("test", node_types=["Method"])
    assert len(results) == 1
    assert isinstance(results[0], SearchResult)
    assert results[0].node_id == "m1"
    assert results[0].score == 0.9
    assert results[0].node_type == "Method"


def test_search_results_sorted_by_score_descending(searcher, mock_client, mock_embedder):
    def side_effect(query, params=None):
        if "count(n)" in query:  # coverage check query
            return [{"total": 1, "missing": 0}]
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
    mock_client.run_query.side_effect = [
        [{"total": 1, "missing": 0}],  # coverage check
        [
            {
                "node_id": "c1",
                "score": 0.8,
                "node_type": "Class",
                "props": {"name": "PaymentService", "file": "PaymentService.java"},
            }
        ],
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


def test_search_raises_missing_embeddings_error_when_no_node_has_embedding():
    client = MagicMock()
    # coverage query: every node lacks embedding
    client.run_query.return_value = [{"total": 10, "missing": 10}]
    embedder = MagicMock()
    embedder.embed_text.return_value = [0.1] * 4

    searcher = SemanticSearch(client, embedder)
    with pytest.raises(MissingEmbeddingsError) as exc:
        searcher.search("query", node_types=["Method"])
    assert "Method" in str(exc.value)
    assert "embed" in str(exc.value)


def test_search_proceeds_when_some_embeddings_exist():
    """Partial coverage is fine; only fully-empty triggers the error."""
    client = MagicMock()
    # First call: coverage check (10/2 missing). Subsequent: vector search returns [].
    client.run_query.side_effect = [
        [{"total": 10, "missing": 2}],  # coverage
        [],  # actual vector search
    ]
    embedder = MagicMock()
    embedder.embed_text.return_value = [0.1] * 4

    searcher = SemanticSearch(client, embedder)
    results = searcher.search("query", node_types=["Method"])
    assert results == []


def test_search_skips_coverage_check_when_no_types_have_data():
    """If a label has zero nodes, do not raise — nothing to embed."""
    client = MagicMock()
    client.run_query.side_effect = [
        [{"total": 0, "missing": 0}],  # coverage
        [],
    ]
    embedder = MagicMock()
    embedder.embed_text.return_value = [0.1] * 4
    searcher = SemanticSearch(client, embedder)
    # Should not raise even though missing == total == 0
    results = searcher.search("query", node_types=["Method"])
    assert results == []


class TestFindSimilarNodes:
    _SENTINEL = object()

    def _make_side_effect(self, *, label="Table", embedding=_SENTINEL, results=None):
        """Build a side_effect that responds to:
          - label/embedding fetch (MATCH (n {id: $id}))
          - vector index query (CALL db.index.vector.queryNodes)
        """
        if embedding is self._SENTINEL:
            embedding = [0.1, 0.2, 0.3]
        if results is None:
            results = []

        def side_effect(query, params):
            if "MATCH" in query and "labels(n)" in query:
                return [{"label": label, "embedding": embedding}]
            if "db.index.vector.queryNodes" in query:
                return results
            return []

        return side_effect

    def test_returns_same_label_similar_nodes(self, mock_client, mock_embedder):
        searcher = SemanticSearch(mock_client, mock_embedder)
        mock_client.run_query.side_effect = self._make_side_effect(
            label="Table",
            embedding=[0.1, 0.2, 0.3],
            results=[
                {"node_id": "BRANCH_MST", "score": 0.91,
                 "node_type": "Table", "props": {"physical_name": "BRANCH_MST"}},
                {"node_id": "STORE_MST", "score": 0.88,
                 "node_type": "Table", "props": {"physical_name": "STORE_MST"}},
            ],
        )

        results = searcher.find_similar_nodes("SHOP_MST", top_k=2)

        assert len(results) == 2
        assert results[0].node_id == "BRANCH_MST"
        assert results[0].score == 0.91
        assert results[0].node_type == "Table"
        assert isinstance(results[0], SearchResult)

    def test_uses_index_for_query_label(self, mock_client, mock_embedder):
        searcher = SemanticSearch(mock_client, mock_embedder)
        mock_client.run_query.side_effect = self._make_side_effect(label="Method")

        searcher.find_similar_nodes("com.example.A#foo()")

        vector_calls = [
            c for c in mock_client.run_query.call_args_list
            if "db.index.vector.queryNodes" in c.args[0]
        ]
        assert len(vector_calls) == 1
        assert "vector_method_embedding" in vector_calls[0].args[0]

    def test_excludes_query_node(self, mock_client, mock_embedder):
        searcher = SemanticSearch(mock_client, mock_embedder)
        mock_client.run_query.side_effect = self._make_side_effect(label="Table")

        searcher.find_similar_nodes("SHOP_MST", top_k=5)

        vector_calls = [
            c for c in mock_client.run_query.call_args_list
            if "db.index.vector.queryNodes" in c.args[0]
        ]
        cypher = vector_calls[0].args[0]
        assert "node.id <> $node_id" in cypher
        params = vector_calls[0].args[1]
        assert params["node_id"] == "SHOP_MST"

    def test_fetches_top_k_plus_one_from_index(self, mock_client, mock_embedder):
        searcher = SemanticSearch(mock_client, mock_embedder)
        mock_client.run_query.side_effect = self._make_side_effect(label="Table")

        searcher.find_similar_nodes("SHOP_MST", top_k=7)

        vector_calls = [
            c for c in mock_client.run_query.call_args_list
            if "db.index.vector.queryNodes" in c.args[0]
        ]
        params = vector_calls[0].args[1]
        assert params["k_plus_one"] == 8
        assert params["top_k"] == 7

    def test_raises_when_node_not_found(self, mock_client, mock_embedder):
        searcher = SemanticSearch(mock_client, mock_embedder)

        def side_effect(query, params):
            if "MATCH" in query and "labels(n)" in query:
                return []
            return []

        mock_client.run_query.side_effect = side_effect

        with pytest.raises(ValueError, match="Node not found"):
            searcher.find_similar_nodes("MISSING_ID")

    def test_raises_when_label_not_indexed(self, mock_client, mock_embedder):
        searcher = SemanticSearch(mock_client, mock_embedder)
        mock_client.run_query.side_effect = self._make_side_effect(
            label="DomainConcept", embedding=[0.1, 0.2],
        )

        with pytest.raises(ValueError, match="not indexed"):
            searcher.find_similar_nodes("concept-user-account")

    def test_raises_when_node_has_no_embedding(self, mock_client, mock_embedder):
        searcher = SemanticSearch(mock_client, mock_embedder)
        mock_client.run_query.side_effect = self._make_side_effect(
            label="Table", embedding=None,
        )

        with pytest.raises(ValueError, match="has no embedding"):
            searcher.find_similar_nodes("SHOP_MST")

    def test_results_sorted_by_score_desc(self, mock_client, mock_embedder):
        searcher = SemanticSearch(mock_client, mock_embedder)
        mock_client.run_query.side_effect = self._make_side_effect(
            label="Table",
            results=[
                {"node_id": "A", "score": 0.70, "node_type": "Table", "props": {}},
                {"node_id": "B", "score": 0.95, "node_type": "Table", "props": {}},
                {"node_id": "C", "score": 0.80, "node_type": "Table", "props": {}},
            ],
        )

        results = searcher.find_similar_nodes("SHOP_MST", top_k=3)

        assert [r.node_id for r in results] == ["B", "C", "A"]
