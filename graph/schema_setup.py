"""Neo4j schema initialization: constraints and indexes for the GraphRAG knowledge graph."""

from __future__ import annotations

from typing import Any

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

# Vector indexes: (label, property, dimensions)
_VECTOR_INDEXES = [
    ("Method", "embedding", 1536),
    ("Column", "embedding", 1536),
    ("Document", "embedding", 1536),
    ("Variable", "embedding", 1536),
    ("Class", "embedding", 1536),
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


def setup_schema(driver: Any) -> None:
    """Create all Neo4j constraints and indexes required by the knowledge graph.

    All statements use ``IF NOT EXISTS`` so the function is safe to call
    multiple times (idempotent).

    Parameters
    ----------
    driver:
        An active ``neo4j.Driver`` instance.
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
    for label, prop, dims in _VECTOR_INDEXES:
        name = _vector_index_name(label, prop)
        queries.append(
            f"CREATE VECTOR INDEX {name} IF NOT EXISTS "
            f"FOR (n:{label}) ON (n.{prop}) "
            f"OPTIONS {{indexConfig: {{`vector.dimensions`: {dims}, `vector.similarity_function`: 'cosine'}}}}"
        )

    with driver.session() as session:
        for query in queries:
            session.run(query)
