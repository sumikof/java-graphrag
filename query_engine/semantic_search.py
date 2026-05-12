"""Semantic search over Neo4j vector indexes."""

import logging
from dataclasses import dataclass, field

from graph.neo4j_client import Neo4jClient
from embedder.embedding_service import EmbeddingService

logger = logging.getLogger(__name__)


class MissingEmbeddingsError(RuntimeError):
    """Raised when one or more requested node types have no embedded nodes."""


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
        types_to_search = node_types if node_types is not None else list(self.INDEX_MAP.keys())

        # Validate node types early so unknown types raise before coverage check
        for node_type in types_to_search:
            if node_type not in self.INDEX_MAP:
                raise ValueError(f"Unknown node_type '{node_type}'. Valid types: {list(self.INDEX_MAP)}")

        # Coverage check: raise if a label exists with rows but zero embeddings
        missing_labels = self._labels_with_no_embeddings(types_to_search)
        if missing_labels:
            raise MissingEmbeddingsError(
                f"以下のノード種別で embedding が未設定です: {', '.join(missing_labels)}. "
                f"`python graphrag.py embed --types {' '.join(missing_labels)}` "
                f"を実行してください。"
            )

        embedding = self._embedder.embed_text(query)

        results: list[SearchResult] = []
        for node_type in types_to_search:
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

    def _labels_with_no_embeddings(self, labels: list[str]) -> list[str]:
        out: list[str] = []
        for label in labels:
            rows = self._client.run_query(
                f"MATCH (n:{label}) "
                f"RETURN count(n) AS total, "
                f"count(CASE WHEN n.embedding IS NULL THEN 1 END) AS missing"
            )
            if not rows:
                continue
            total = rows[0]["total"]
            missing = rows[0]["missing"]
            if total > 0 and missing == total:
                out.append(label)
        return out

    def find_similar_nodes(
        self,
        node_id: str,
        top_k: int = 10,
    ) -> list[SearchResult]:
        """
        Return the top_k most similar nodes to the node identified by node_id.

        Searches only within the same label as the query node (cross-type
        similarity is not supported). The query node itself is excluded from
        the returned results. Results are sorted by score descending.

        Raises:
            ValueError: if the node is not found, if its label is not in
                        INDEX_MAP, or if it has no stored embedding.
        """
        # 1. Fetch the source node's label + embedding
        rows = self._client.run_query(
            "MATCH (n {id: $id}) "
            "RETURN labels(n)[0] AS label, n.embedding AS embedding",
            {"id": node_id},
        )
        if not rows:
            raise ValueError(f"Node not found: {node_id}")
        label = rows[0]["label"]
        embedding = rows[0]["embedding"]
        if label not in self.INDEX_MAP:
            raise ValueError(
                f"Label '{label}' is not indexed. Valid: {list(self.INDEX_MAP)}"
            )
        if embedding is None:
            raise ValueError(f"Node '{node_id}' has no embedding")

        # 2. Query the vector index, fetching one extra to allow self-exclusion
        index_name = self.INDEX_MAP[label]
        cypher = (
            f"CALL db.index.vector.queryNodes('{index_name}', $k_plus_one, $embedding) "
            "YIELD node, score "
            "WHERE node.id <> $node_id "
            "RETURN node.id AS node_id, score, labels(node)[0] AS node_type, "
            "properties(node) AS props "
            "LIMIT $top_k"
        )
        rows = self._client.run_query(
            cypher,
            {
                "k_plus_one": top_k + 1,
                "embedding": embedding,
                "node_id": node_id,
                "top_k": top_k,
            },
        )
        results = [
            SearchResult(
                node_id=row["node_id"],
                node_type=row["node_type"],
                score=row["score"],
                properties=row.get("props", {}),
            )
            for row in rows
        ]
        results.sort(key=lambda r: r.score, reverse=True)
        return results
