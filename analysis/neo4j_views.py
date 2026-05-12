"""Shared Cypher views used by analysis aspects and prescan."""

from __future__ import annotations


class Neo4jViews:
    def __init__(self, client) -> None:
        self._client = client

    def count_node_labels(self) -> dict[str, int]:
        rows = self._client.run_query(
            "MATCH (n) RETURN labels(n)[0] AS label, count(n) AS count"
        )
        return {r["label"]: r["count"] for r in rows if r.get("label")}

    def list_classes(self, package_prefix: str | None = None) -> list[dict]:
        if package_prefix:
            return self._client.run_query(
                """MATCH (c:Class)
                WHERE c.package STARTS WITH $prefix
                RETURN c.id AS id, c.name AS name, c.package AS package
                ORDER BY c.name""",
                {"prefix": package_prefix},
            )
        return self._client.run_query(
            """MATCH (c:Class)
            RETURN c.id AS id, c.name AS name, c.package AS package
            ORDER BY c.name"""
        )

    def list_soot_entrypoints(self) -> list[dict]:
        # Entrypoints are methods that are roots of the Soot call graph
        # (no INCOMING CALLS) or marked with is_entrypoint=true.
        return self._client.run_query(
            """MATCH (m:Method)
            WHERE coalesce(m.is_entrypoint, false) = true
               OR NOT EXISTS { MATCH (:Method)-[:CALLS]->(m) }
            RETURN m.id AS id, m.signature AS signature,
                   coalesce(m.is_entrypoint, false) AS is_entrypoint
            ORDER BY m.signature"""
        )

    def get_call_chain(self, seed_id: str, direction: str = "OUTGOING",
                       depth: int = 3) -> list[dict]:
        if direction == "OUTGOING":
            cypher = (
                f"MATCH path = (start:Method {{id: $id}})-[:CALLS*1..{depth}]->(end:Method) "
                "RETURN [n in nodes(path) | n.signature] AS chain, length(path) AS depth"
            )
        else:
            cypher = (
                f"MATCH path = (start:Method)-[:CALLS*1..{depth}]->(end:Method {{id: $id}}) "
                "RETURN [n in nodes(path) | n.signature] AS chain, length(path) AS depth"
            )
        return self._client.run_query(cypher, {"id": seed_id})

    def get_table_access(self, method_ids: list[str]) -> list[dict]:
        return self._client.run_query(
            """MATCH (m:Method)-[r:READS|WRITES]->(t)
            WHERE m.id IN $ids
            RETURN m.id AS method_id, t.id AS target_id,
                   labels(t)[0] AS target_label, type(r) AS access""",
            {"ids": method_ids},
        )

    def get_related_documents(self, node_ids: list[str]) -> list[dict]:
        return self._client.run_query(
            """MATCH (d:Document)-[r:DESCRIBES|IMPLEMENTS]->(n)
            WHERE n.id IN $ids
            RETURN d.id AS doc_id, d.source_path AS source_path,
                   d.chunk_index AS chunk_index, d.text AS text,
                   type(r) AS rel, n.id AS target_id""",
            {"ids": node_ids},
        )

    def list_packages(self) -> list[dict]:
        return self._client.run_query(
            """MATCH (c:Class)
            RETURN c.package AS package, count(c) AS class_count
            ORDER BY package"""
        )
