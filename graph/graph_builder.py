"""Graph node and edge writer backed by a Neo4jClient."""

from __future__ import annotations

from graph.models import GraphEdge, GraphNode
from graph.neo4j_client import Neo4jClient


def _node_props(node: GraphNode) -> dict:
    """Return all node fields except 'id' as a plain dict suitable for Neo4j."""
    data = node.model_dump()
    data.pop("id", None)
    # Serialize datetime to ISO string for Neo4j compatibility
    if "updated_at" in data and data["updated_at"] is not None:
        data["updated_at"] = data["updated_at"].isoformat()
    return data


class GraphBuilder:
    """Writes nodes and edges to Neo4j via upsert (MERGE) operations."""

    def __init__(self, client: Neo4jClient) -> None:
        self._client = client

    # ------------------------------------------------------------------
    # Single-item operations
    # ------------------------------------------------------------------

    def upsert_node(self, node: GraphNode, label: str) -> None:
        """MERGE a node by id and SET all its properties."""
        cypher = (
            f"MERGE (n:{label} {{id: $id}})\n"
            f"SET n += $props"
        )
        self._client.run_write(cypher, {"id": node.id, "props": _node_props(node)})

    def upsert_edge(self, edge: GraphEdge) -> None:
        """MERGE an edge between two nodes identified by id."""
        cypher = (
            f"MATCH (a {{id: $source_id}}), (b {{id: $target_id}})\n"
            f"MERGE (a)-[r:{edge.type}]->(b)\n"
            f"SET r += $props"
        )
        self._client.run_write(
            cypher,
            {
                "source_id": edge.source_id,
                "target_id": edge.target_id,
                "props": edge.properties,
            },
        )

    # ------------------------------------------------------------------
    # Batch operations
    # ------------------------------------------------------------------

    def batch_upsert_nodes(self, nodes: list[GraphNode], label: str) -> None:
        """Upsert multiple nodes efficiently using UNWIND."""
        if not nodes:
            return
        rows = [{"id": n.id, "props": _node_props(n)} for n in nodes]
        cypher = (
            f"UNWIND $rows AS row\n"
            f"MERGE (n:{label} {{id: row.id}})\n"
            f"SET n += row.props"
        )
        self._client.run_write(cypher, {"rows": rows})

    def batch_upsert_edges(self, edges: list[GraphEdge]) -> None:
        """Upsert multiple edges using UNWIND, grouped by relationship type."""
        if not edges:
            return
        # Group by type so the relationship type can be embedded in the Cypher.
        by_type: dict[str, list[GraphEdge]] = {}
        for edge in edges:
            by_type.setdefault(edge.type, []).append(edge)

        for rel_type, group in by_type.items():
            rows = [
                {"source_id": e.source_id, "target_id": e.target_id, "props": e.properties}
                for e in group
            ]
            cypher = (
                f"UNWIND $rows AS row\n"
                f"MATCH (a {{id: row.source_id}}), (b {{id: row.target_id}})\n"
                f"MERGE (a)-[r:{rel_type}]->(b)\n"
                f"SET r += row.props"
            )
            self._client.run_write(cypher, {"rows": rows})
