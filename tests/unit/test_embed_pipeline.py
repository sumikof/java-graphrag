"""Unit tests for EmbedPipeline."""

from unittest.mock import MagicMock

import pytest

from pipeline.embed_pipeline import (
    SUPPORTED_TYPES,
    EmbedConfig,
    EmbedPipeline,
)


def _make_client():
    c = MagicMock()
    c.run_query = MagicMock(return_value=[])
    c.run_write = MagicMock()
    c.run_write_auto_commit = MagicMock()
    return c


def _make_embedder(dim: int = 4):
    e = MagicMock()
    e.embed_batch = MagicMock(side_effect=lambda texts: [[0.1] * dim for _ in texts])
    return e


def test_supported_types_match_text_builders():
    from embedder.text_builder import TEXT_BUILDERS
    assert set(SUPPORTED_TYPES) == set(TEXT_BUILDERS.keys())


def test_run_processes_each_supported_type_when_no_filter():
    client = _make_client()
    # First fetch: 1 row, second fetch: 0 rows -> exit loop
    client.run_query.side_effect = [
        [{"id": "a", "props": {"name": "A", "package": "p"}}], [],
    ] * len(SUPPORTED_TYPES)

    embedder = _make_embedder()
    pipeline = EmbedPipeline(client, embedder, EmbedConfig())
    report = pipeline.run()

    # one batch processed per type
    assert sum(report.embedded.values()) == len(SUPPORTED_TYPES)
    # embed_batch called once per type
    assert embedder.embed_batch.call_count == len(SUPPORTED_TYPES)


def test_types_filter_only_processes_requested_labels():
    client = _make_client()
    client.run_query.side_effect = [
        [{"id": "m1", "props": {"name": "m", "signature": "m():void"}}], [],
    ]
    embedder = _make_embedder()
    pipeline = EmbedPipeline(client, embedder, EmbedConfig(types=["Method"]))
    report = pipeline.run()

    assert report.embedded == {"Method": 1}
    # Only one type queried -> run_query called for Method only (twice: fetch + empty)
    assert client.run_query.call_count == 2


def test_reembed_clears_embedding_then_processes_all():
    """reembed=True must first clear existing embeddings for the label using IN TRANSACTIONS."""
    client = _make_client()
    client.run_query.side_effect = [
        [{"id": "a", "props": {"name": "A", "package": "p"}}], [],
    ]
    embedder = _make_embedder()
    pipeline = EmbedPipeline(
        client, embedder, EmbedConfig(types=["Class"], reembed=True),
    )
    pipeline.run()

    # The clear must use auto-commit (IN TRANSACTIONS) and target the right label
    assert client.run_write_auto_commit.called
    clear_cypher = client.run_write_auto_commit.call_args_list[0].args[0]
    assert "MATCH (n:Class)" in clear_cypher
    assert "SET n.embedding = NULL" in clear_cypher
    assert "IN TRANSACTIONS" in clear_cypher
    # The embed write-back still uses regular run_write
    last_write_cypher = client.run_write.call_args_list[-1].args[0]
    assert "SET n.embedding = item.vec" in last_write_cypher


def test_fetch_filters_to_embedding_is_null_by_default():
    client = _make_client()
    client.run_query.side_effect = [[]]
    embedder = _make_embedder()
    EmbedPipeline(client, embedder, EmbedConfig(types=["Method"])).run()

    cypher = client.run_query.call_args_list[0].args[0]
    assert "WHERE n.embedding IS NULL" in cypher
    assert "MATCH (n:Method)" in cypher


def test_writes_vector_back_to_matching_node():
    client = _make_client()
    client.run_query.side_effect = [
        [{"id": "m1", "props": {"name": "m", "signature": "m():void"}}], [],
    ]
    embedder = _make_embedder(dim=4)
    EmbedPipeline(client, embedder, EmbedConfig(types=["Method"])).run()

    # The write call payload must include id and vec
    write_calls = client.run_write.call_args_list
    # last write should be the SET embedding
    last = write_calls[-1]
    assert "SET n.embedding = item.vec" in last.args[0]
    assert last.args[1]["items"] == [{"id": "m1", "vec": [0.1] * 4}]


def test_embedding_failure_recorded_and_does_not_crash():
    client = _make_client()
    client.run_query.side_effect = [
        [{"id": "x", "props": {"name": "x", "signature": "x():void"}}], [],
    ]
    embedder = _make_embedder()
    embedder.embed_batch.side_effect = RuntimeError("API down")
    pipeline = EmbedPipeline(
        client, embedder, EmbedConfig(types=["Method"]),
    )
    report = pipeline.run()

    assert report.failed.get("Method", 0) == 1
    # Should not have written embeddings back
    set_calls = [c for c in client.run_write.call_args_list
                 if "SET n.embedding = item.vec" in c.args[0]]
    assert set_calls == []


def test_unknown_type_filter_is_skipped(caplog):
    client = _make_client()
    embedder = _make_embedder()
    pipeline = EmbedPipeline(client, embedder, EmbedConfig(types=["Unknown"]))
    report = pipeline.run()
    assert report.embedded == {}
    client.run_query.assert_not_called()
