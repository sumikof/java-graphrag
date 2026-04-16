"""Semantic search over Neo4j vector indexes."""

import logging
from dataclasses import dataclass, field

from graph.neo4j_client import Neo4jClient
from embedder.embedding_service import EmbeddingService

logger = logging.getLogger(__name__)


@dataclass
class SearchResult:
    node_id: str
    node_type: str
    score: float
    properties: dict = field(default_factory=dict)


class SemanticSearch:
    INDEX_MAP = {
        "Method": "vector_method_embedding",
        "Document": "vector_document_embedding",
        "Column": "vector_column_embedding",
        "Variable": "vector_variable_embedding",
        "Class": "vector_class_embedding",
        "Table": "vector_table_embedding",
    }

    def __init__(self, client: Neo4jClient, embedding_service: EmbeddingService):
        self._client = client
        self._embedder = embedding_service

    def search(
        self,
        query: str,
        node_types: list[str] | None = None,
        top_k: int = 10,
    ) -> list[SearchResult]:
        """
        Embed the query and search Neo4j vector indexes.

        node_types: list of node labels to search (e.g. ["Method", "Document", "Column"])
                    If None, search all indexed types: Method, Document, Column, Variable, Class
        top_k: number of results per node type

        Returns combined results sorted by score descending.
        """
        embedding = self._embedder.embed_text(query)
        types_to_search = node_types if node_types is not None else list(self.INDEX_MAP.keys())

        results: list[SearchResult] = []
        for node_type in types_to_search:
            if node_type not in self.INDEX_MAP:
                raise ValueError(f"Unknown node_type '{node_type}'. Valid types: {list(self.INDEX_MAP)}")
            index_name = self.INDEX_MAP[node_type]
            cypher = (
                f"CALL db.index.vector.queryNodes('{index_name}', $top_k, $embedding) "
                "YIELD node, score "
                "RETURN node.id AS node_id, score, labels(node)[0] AS node_type, properties(node) AS props"
            )
            rows = self._client.run_query(
                cypher,
                {"top_k": top_k, "embedding": embedding},
            )
            for row in rows:
                results.append(
                    SearchResult(
                        node_id=row["node_id"],
                        node_type=row["node_type"],
                        score=row["score"],
                        properties=row.get("props", {}),
                    )
                )

        results.sort(key=lambda r: r.score, reverse=True)
        return results
