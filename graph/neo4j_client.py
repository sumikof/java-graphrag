"""Neo4j connection client."""

from __future__ import annotations

from typing import Any

from neo4j import GraphDatabase


class Neo4jClient:
    """Thin wrapper around the Neo4j driver providing simple query helpers."""

    def __init__(self, uri: str, username: str, password: str) -> None:
        self._driver = GraphDatabase.driver(uri, auth=(username, password))

    # ------------------------------------------------------------------
    # Context manager
    # ------------------------------------------------------------------

    def __enter__(self) -> "Neo4jClient":
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def close(self) -> None:
        """Close the underlying driver and free resources."""
        self._driver.close()

    # ------------------------------------------------------------------
    # Query helpers
    # ------------------------------------------------------------------

    def run_query(self, query: str, parameters: dict | None = None) -> list[dict]:
        """Execute a Cypher read query and return results as a list of dicts."""
        parameters = parameters or {}
        with self._driver.session() as session:
            result = session.run(query, parameters)
            return [record.data() for record in result]

    def run_write(self, query: str, parameters: dict | None = None) -> None:
        """Execute a Cypher write query inside an explicit write transaction."""
        parameters = parameters or {}
        with self._driver.session() as session:
            session.execute_write(lambda tx: tx.run(query, parameters))

    def run_write_auto_commit(self, query: str, parameters: dict | None = None) -> None:
        """Execute a write query in implicit (auto-commit) transaction mode.

        Required for ``CALL { ... } IN TRANSACTIONS`` queries which cannot run
        inside an explicit transaction. The result is fully consumed so that
        Neo4j commits before the session closes.
        """
        parameters = parameters or {}
        with self._driver.session() as session:
            result = session.run(query, parameters)
            result.consume()
