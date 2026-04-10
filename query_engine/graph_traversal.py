"""Graph traversal queries over Neo4j."""

import logging
from dataclasses import dataclass, field

from graph.neo4j_client import Neo4jClient

logger = logging.getLogger(__name__)


@dataclass
class TraversalResult:
    nodes: list[dict] = field(default_factory=list)
    edges: list[dict] = field(default_factory=list)


class GraphTraversal:
    def __init__(self, client: Neo4jClient):
        self._client = client

    def traverse_calls(
        self,
        start_node_ids: list[str],
        direction: str = "OUTGOING",  # "OUTGOING" | "INCOMING" | "BOTH"
        depth: int = 3,
    ) -> TraversalResult:
        """
        Traverse CALLS edges from the given start nodes.
        direction OUTGOING: find what these methods call
        direction INCOMING: find what calls these methods
        direction BOTH: find both
        """
        if direction == "INCOMING":
            cypher = (
                f"MATCH path = (caller)-[:CALLS*1..{depth}]->(start) "
                "WHERE start.id IN $ids "
                "RETURN nodes(path) AS nodes, relationships(path) AS relationships"
            )
        elif direction == "OUTGOING":
            cypher = (
                f"MATCH path = (start)-[:CALLS*1..{depth}]->(callee) "
                "WHERE start.id IN $ids "
                "RETURN nodes(path) AS nodes, relationships(path) AS relationships"
            )
        else:  # BOTH
            cypher = (
                f"MATCH path = (a)-[:CALLS*1..{depth}]-(b) "
                "WHERE a.id IN $ids "
                "RETURN nodes(path) AS nodes, relationships(path) AS relationships"
            )

        rows = self._client.run_query(cypher, {"ids": start_node_ids})

        all_nodes: list[dict] = []
        all_edges: list[dict] = []
        for row in rows:
            nodes = row.get("nodes", [])
            rels = row.get("relationships", [])
            all_nodes.extend(nodes if nodes else [])
            all_edges.extend(rels if rels else [])

        return TraversalResult(nodes=all_nodes, edges=all_edges)

    def get_related_documents(self, node_ids: list[str]) -> list[dict]:
        """
        Find documents linked to the given node ids via IMPLEMENTS or DESCRIBES edges.
        """
        cypher = (
            "MATCH (d:Document)-[:IMPLEMENTS|DESCRIBES]->(n) "
            "WHERE n.id IN $ids "
            "RETURN d"
        )
        rows = self._client.run_query(cypher, {"ids": node_ids})
        return rows

    def get_related_tables(self, method_ids: list[str]) -> list[dict]:
        """
        Find tables/columns accessed by the given methods via READS or WRITES edges.
        """
        cypher = (
            "MATCH (m:Method)-[:READS|WRITES]->(t) "
            "WHERE m.id IN $ids "
            "RETURN t, labels(t)[0] as type"
        )
        rows = self._client.run_query(cypher, {"ids": method_ids})
        return rows
