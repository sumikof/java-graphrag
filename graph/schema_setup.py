"""Neo4j schema initialization: constraints and indexes for the GraphRAG knowledge graph."""

from __future__ import annotations

import logging
from typing import Any

import neo4j.exceptions

logger = logging.getLogger(__name__)

# Labels that require a UNIQUE constraint on the `id` property.
_UNIQUE_ID_LABELS = [
    "Class",
    "Method",
    "Variable",
    "Table",
    "Column",
    "Document",
    "DomainConcept",
]

# Vector indexes: (label, property)
_VECTOR_INDEXES = [
    ("Method", "embedding"),
    ("Column", "embedding"),
    ("Document", "embedding"),
    ("Variable", "embedding"),
    ("Class", "embedding"),
    ("Table", "embedding"),
]

# Regular (B-tree) indexes: (label, property)
_BTREE_INDEXES = [
    ("Class", "name"),
    ("Method", "name"),
    ("Table", "physical_name"),
]


def _constraint_name(label: str, prop: str) -> str:
    return f"constraint_{label.lower()}_{prop}"


def _index_name(label: str, prop: str) -> str:
    return f"index_{label.lower()}_{prop}"


def _vector_index_name(label: str, prop: str) -> str:
    return f"vector_{label.lower()}_{prop}"


def setup_schema(driver: Any, embedding_dimensions: int = 1536) -> None:
    """Create all Neo4j constraints and indexes required by the knowledge graph.

    All statements use ``IF NOT EXISTS`` so the function is safe to call
    multiple times (idempotent).

    Parameters
    ----------
    driver:
        An active ``neo4j.Driver`` instance.
    embedding_dimensions:
        Dimensionality of the embedding vectors used for vector indexes.
        Defaults to 1536 (OpenAI text-embedding-ada-002 / text-embedding-3-small).
    """
    queries: list[str] = []

    # --- Unique constraints ---
    for label in _UNIQUE_ID_LABELS:
        name = _constraint_name(label, "id")
        queries.append(
            f"CREATE CONSTRAINT {name} IF NOT EXISTS "
            f"FOR (n:{label}) REQUIRE n.id IS UNIQUE"
        )

    # --- Regular B-tree indexes ---
    for label, prop in _BTREE_INDEXES:
        name = _index_name(label, prop)
        queries.append(
            f"CREATE INDEX {name} IF NOT EXISTS "
            f"FOR (n:{label}) ON (n.{prop})"
        )

    # --- Vector indexes ---
    for label, prop in _VECTOR_INDEXES:
        name = _vector_index_name(label, prop)
        queries.append(
            f"CREATE VECTOR INDEX {name} IF NOT EXISTS "
            f"FOR (n:{label}) ON (n.{prop}) "
            f"OPTIONS {{indexConfig: {{`vector.dimensions`: {embedding_dimensions}, `vector.similarity_function`: 'cosine'}}}}"
        )

    with driver.session() as session:
        for query in queries:
            try:
                session.run(query)
            except neo4j.exceptions.Neo4jError:
                logger.exception("Failed to execute schema query: %s", query)
                raise
