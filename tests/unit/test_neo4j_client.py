"""Unit tests for Neo4jClient."""

from unittest.mock import MagicMock

from graph.neo4j_client import Neo4jClient


def _make_client_with_mock_driver() -> tuple[Neo4jClient, MagicMock, MagicMock]:
    """Bypass __init__ and inject a fake driver."""
    client = Neo4jClient.__new__(Neo4jClient)
    driver = MagicMock()
    session = MagicMock()
    driver.session.return_value.__enter__.return_value = session
    driver.session.return_value.__exit__.return_value = False
    client._driver = driver
    return client, driver, session


def test_run_write_auto_commit_uses_session_run_directly():
    """CALL { ... } IN TRANSACTIONS requires implicit transactions.

    run_write_auto_commit must call session.run() directly, never
    session.execute_write(), so that the IN TRANSACTIONS clause is allowed.
    """
    client, _driver, session = _make_client_with_mock_driver()

    client.run_write_auto_commit(
        "UNWIND $rows AS r MERGE (n:X {id: r.id})",
        {"rows": [{"id": "a"}]},
    )

    session.run.assert_called_once_with(
        "UNWIND $rows AS r MERGE (n:X {id: r.id})",
        {"rows": [{"id": "a"}]},
    )
    session.execute_write.assert_not_called()
    session.execute_read.assert_not_called()


def test_run_write_auto_commit_consumes_result():
    """Result must be consumed before the session closes so writes commit."""
    client, _driver, session = _make_client_with_mock_driver()
    fake_result = MagicMock()
    session.run.return_value = fake_result

    client.run_write_auto_commit("CREATE (n:X)", {})

    fake_result.consume.assert_called_once()


def test_run_write_auto_commit_defaults_empty_parameters():
    client, _driver, session = _make_client_with_mock_driver()
    client.run_write_auto_commit("RETURN 1")
    session.run.assert_called_once_with("RETURN 1", {})
