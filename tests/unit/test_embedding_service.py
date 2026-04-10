"""Tests for embedder/embedding_service.py"""
import math
from unittest.mock import MagicMock, patch, call

import pytest

from embedder.embedding_service import EmbeddingService


def _make_embedding_item(index: int, embedding: list[float]):
    """Helper to create a mock embedding data item."""
    item = MagicMock()
    item.index = index
    item.embedding = embedding
    return item


def _make_mock_client(embeddings: list[list[float]]):
    """Helper to create a mock OpenAI client that returns the given embeddings."""
    client = MagicMock()
    response = MagicMock()
    response.data = [
        _make_embedding_item(i, emb) for i, emb in enumerate(embeddings)
    ]
    client.embeddings.create.return_value = response
    return client


# ---------------------------------------------------------------------------
# Construction
# ---------------------------------------------------------------------------

def test_embedding_service_construction():
    """EmbeddingService can be constructed with required parameters."""
    with patch("embedder.embedding_service.OpenAI") as mock_openai:
        mock_openai.return_value = MagicMock()
        svc = EmbeddingService(
            api_key="test-key",
            base_url="https://api.openai.com/v1",
            model="text-embedding-3-small",
            dimensions=1536,
        )
        mock_openai.assert_called_once_with(
            api_key="test-key",
            base_url="https://api.openai.com/v1",
        )


# ---------------------------------------------------------------------------
# embed_text
# ---------------------------------------------------------------------------

def test_embed_text_returns_vector():
    """embed_text returns a list of floats."""
    vector = [0.1, 0.2, 0.3]
    with patch("embedder.embedding_service.OpenAI") as mock_openai:
        client = _make_mock_client([vector])
        mock_openai.return_value = client

        svc = EmbeddingService(
            api_key="key", base_url="url", model="model", dimensions=3
        )
        result = svc.embed_text("hello world")

    assert result == vector


def test_embed_text_calls_create_with_correct_params():
    """embed_text calls embeddings.create with correct model and input."""
    vector = [0.5] * 8
    with patch("embedder.embedding_service.OpenAI") as mock_openai:
        client = _make_mock_client([vector])
        mock_openai.return_value = client

        svc = EmbeddingService(
            api_key="key", base_url="url", model="my-model", dimensions=8
        )
        svc.embed_text("test input")

        client.embeddings.create.assert_called_once_with(
            input=["test input"],
            model="my-model",
            dimensions=8,
        )


def test_embed_text_wraps_single_text_in_list():
    """embed_text wraps the input text in a list when calling the API."""
    vector = [1.0, 2.0]
    with patch("embedder.embedding_service.OpenAI") as mock_openai:
        client = _make_mock_client([vector])
        mock_openai.return_value = client

        svc = EmbeddingService(
            api_key="key", base_url="url", model="m", dimensions=2
        )
        svc.embed_text("single text")

        args, kwargs = client.embeddings.create.call_args
        assert kwargs["input"] == ["single text"]
        assert kwargs["dimensions"] == 2


# ---------------------------------------------------------------------------
# embed_batch — empty
# ---------------------------------------------------------------------------

def test_embed_batch_empty_list_returns_empty():
    """embed_batch with empty list returns [] without calling the API."""
    with patch("embedder.embedding_service.OpenAI") as mock_openai:
        client = MagicMock()
        mock_openai.return_value = client

        svc = EmbeddingService(
            api_key="key", base_url="url", model="m", dimensions=4
        )
        result = svc.embed_batch([])

    assert result == []
    client.embeddings.create.assert_not_called()


# ---------------------------------------------------------------------------
# embed_batch — single batch
# ---------------------------------------------------------------------------

def test_embed_batch_single_batch():
    """embed_batch with texts fitting one batch calls create once."""
    texts = ["a", "b", "c"]
    vectors = [[float(i)] * 4 for i in range(len(texts))]

    with patch("embedder.embedding_service.OpenAI") as mock_openai:
        client = _make_mock_client(vectors)
        mock_openai.return_value = client

        svc = EmbeddingService(
            api_key="key", base_url="url", model="m", dimensions=4, batch_size=10
        )
        result = svc.embed_batch(texts)

    assert result == vectors
    client.embeddings.create.assert_called_once()


# ---------------------------------------------------------------------------
# embed_batch — multiple batches
# ---------------------------------------------------------------------------

def test_embed_batch_respects_batch_size_call_count():
    """embed_batch with 10 texts and batch_size=3 makes ceil(10/3)=4 API calls."""
    texts = [f"text_{i}" for i in range(10)]
    expected_calls = math.ceil(10 / 3)  # 4

    call_count = 0

    def fake_create(input, model, dimensions=None):
        nonlocal call_count
        call_count += 1
        data = [_make_embedding_item(j, [float(j)] * 4) for j in range(len(input))]
        resp = MagicMock()
        resp.data = data
        return resp

    with patch("embedder.embedding_service.OpenAI") as mock_openai:
        client = MagicMock()
        client.embeddings.create.side_effect = fake_create
        mock_openai.return_value = client

        svc = EmbeddingService(
            api_key="key", base_url="url", model="m", dimensions=4, batch_size=3
        )
        result = svc.embed_batch(texts)

    assert client.embeddings.create.call_count == expected_calls
    assert len(result) == len(texts)


def test_embed_batch_correct_batches_sent():
    """embed_batch sends texts in correct batches."""
    texts = ["a", "b", "c", "d", "e"]
    batch_size = 2

    batches_sent = []

    def fake_create(input, model, dimensions=None):
        batches_sent.append(list(input))
        data = [_make_embedding_item(j, [0.0]) for j in range(len(input))]
        resp = MagicMock()
        resp.data = data
        return resp

    with patch("embedder.embedding_service.OpenAI") as mock_openai:
        client = MagicMock()
        client.embeddings.create.side_effect = fake_create
        mock_openai.return_value = client

        svc = EmbeddingService(
            api_key="key", base_url="url", model="m", dimensions=1, batch_size=batch_size
        )
        svc.embed_batch(texts)

    assert batches_sent == [["a", "b"], ["c", "d"], ["e"]]


# ---------------------------------------------------------------------------
# embed_batch — ordering
# ---------------------------------------------------------------------------

def test_embed_batch_preserves_order_within_batch():
    """embed_batch returns results in the same order as input even if API returns them shuffled."""
    texts = ["first", "second", "third"]
    # Simulate API returning items out of order
    with patch("embedder.embedding_service.OpenAI") as mock_openai:
        client = MagicMock()

        def fake_create(input, model, dimensions=None):
            # Return items in reverse order
            data = [
                _make_embedding_item(2, [3.0]),
                _make_embedding_item(0, [1.0]),
                _make_embedding_item(1, [2.0]),
            ]
            resp = MagicMock()
            resp.data = data
            return resp

        client.embeddings.create.side_effect = fake_create
        mock_openai.return_value = client

        svc = EmbeddingService(
            api_key="key", base_url="url", model="m", dimensions=1, batch_size=10
        )
        result = svc.embed_batch(texts)

    # Should be sorted by index: 0->1.0, 1->2.0, 2->3.0
    assert result == [[1.0], [2.0], [3.0]]


def test_embed_batch_multi_batch_total_count():
    """embed_batch returns the correct total number of vectors for multi-batch input."""
    n = 10
    texts = [f"t{i}" for i in range(n)]

    def fake_create(input, model, dimensions=None):
        data = [_make_embedding_item(j, [float(j)]) for j in range(len(input))]
        resp = MagicMock()
        resp.data = data
        return resp

    with patch("embedder.embedding_service.OpenAI") as mock_openai:
        client = MagicMock()
        client.embeddings.create.side_effect = fake_create
        mock_openai.return_value = client

        svc = EmbeddingService(
            api_key="key", base_url="url", model="m", dimensions=1, batch_size=3
        )
        result = svc.embed_batch(texts)

    assert len(result) == n
