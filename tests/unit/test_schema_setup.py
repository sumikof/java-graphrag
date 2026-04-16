"""Tests for graph/schema_setup.py"""
from unittest.mock import MagicMock, call, patch
import pytest

from graph.schema_setup import setup_schema


def make_mock_driver():
    """Return a mock Neo4j driver with session context manager support."""
    mock_session = MagicMock()
    mock_session.__enter__ = MagicMock(return_value=mock_session)
    mock_session.__exit__ = MagicMock(return_value=False)
    mock_driver = MagicMock()
    mock_driver.session.return_value = mock_session
    return mock_driver, mock_session


def test_setup_schema_runs_without_error():
    """setup_schema completes without raising exceptions."""
    mock_driver, _ = make_mock_driver()
    setup_schema(mock_driver, embedding_dimensions=1536)  # must not raise


def test_setup_schema_opens_session():
    """setup_schema opens at least one session on the driver."""
    mock_driver, _ = make_mock_driver()
    setup_schema(mock_driver, embedding_dimensions=1536)
    mock_driver.session.assert_called()


def test_setup_schema_executes_queries():
    """setup_schema runs Cypher statements via session.run."""
    mock_driver, mock_session = make_mock_driver()
    setup_schema(mock_driver, embedding_dimensions=1536)
    assert mock_session.run.call_count > 0, "Expected at least one session.run() call"


def test_setup_schema_creates_class_constraint():
    """setup_schema creates a UNIQUE constraint for Class.id."""
    mock_driver, mock_session = make_mock_driver()
    setup_schema(mock_driver, embedding_dimensions=1536)
    executed = [c.args[0] for c in mock_session.run.call_args_list]
    assert any("Class" in q and "id" in q and "CONSTRAINT" in q for q in executed), (
        "Expected a CONSTRAINT query referencing Class.id"
    )


def test_setup_schema_creates_method_vector_index():
    """setup_schema creates a vector index for Method.embedding."""
    mock_driver, mock_session = make_mock_driver()
    setup_schema(mock_driver, embedding_dimensions=1536)
    executed = [c.args[0] for c in mock_session.run.call_args_list]
    assert any("Method" in q and "embedding" in q for q in executed), (
        "Expected a vector index query referencing Method.embedding"
    )


def test_setup_schema_creates_all_unique_constraints():
    """setup_schema creates UNIQUE constraints for all required node labels."""
    required_labels = {"Class", "Method", "Variable", "Table", "Column", "Document", "DomainConcept"}
    mock_driver, mock_session = make_mock_driver()
    setup_schema(mock_driver, embedding_dimensions=1536)
    executed = "\n".join(c.args[0] for c in mock_session.run.call_args_list)
    for label in required_labels:
        assert label in executed, f"Expected constraint/index referencing label '{label}'"


def test_setup_schema_uses_if_not_exists():
    """All Cypher statements use IF NOT EXISTS to be idempotent."""
    mock_driver, mock_session = make_mock_driver()
    setup_schema(mock_driver, embedding_dimensions=1536)
    for c in mock_session.run.call_args_list:
        query = c.args[0]
        assert "IF NOT EXISTS" in query, (
            f"Query is not idempotent (missing IF NOT EXISTS):\n{query}"
        )


def test_setup_schema_creates_table_vector_index():
    """setup_schema creates a vector index for Table.embedding."""
    mock_driver, mock_session = make_mock_driver()
    setup_schema(mock_driver, embedding_dimensions=1536)
    executed = [c.args[0] for c in mock_session.run.call_args_list]
    assert any(
        "Table" in q and "embedding" in q and "VECTOR INDEX" in q
        for q in executed
    ), "Expected a VECTOR INDEX query referencing Table.embedding"
