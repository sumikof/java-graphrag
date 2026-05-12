"""Backfill embedding vectors onto graph nodes that lack them."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from embedder.embedding_service import EmbeddingService
from embedder.text_builder import TEXT_BUILDERS
from graph.neo4j_client import Neo4jClient

logger = logging.getLogger(__name__)

SUPPORTED_TYPES = ["Class", "Method", "Variable", "Table", "Column", "Document"]


@dataclass
class EmbedConfig:
    types: list[str] | None = None
    reembed: bool = False
    batch_size: int = 100


@dataclass
class EmbedReport:
    embedded: dict[str, int] = field(default_factory=dict)
    failed: dict[str, int] = field(default_factory=dict)


class EmbedPipeline:
    def __init__(self, client: Neo4jClient, embedder: EmbeddingService,
                 config: EmbedConfig) -> None:
        self._client = client
        self._embedder = embedder
        self._config = config

    def run(self) -> EmbedReport:
        report = EmbedReport()
        targets = self._config.types or SUPPORTED_TYPES
        for label in targets:
            if label not in TEXT_BUILDERS:
                logger.warning("Unknown label %r; skipping", label)
                continue
            self._process_label(label, report)
        return report

    # ------------------------------------------------------------------

    def _process_label(self, label: str, report: EmbedReport) -> None:
        if self._config.reembed:
            logger.info("reembed=True: clearing existing embeddings for %s", label)
            self._client.run_write_auto_commit(
                f"MATCH (n:{label}) "
                f"WHERE n.embedding IS NOT NULL "
                f"CALL {{ WITH n SET n.embedding = NULL }} "
                f"IN TRANSACTIONS OF 1000 ROWS"
            )

        builder = TEXT_BUILDERS[label]
        total = 0
        while True:
            rows = self._fetch_candidates(label)
            if not rows:
                break
            texts = [builder(row["props"]) for row in rows]
            try:
                vectors = self._embedder.embed_batch(texts)
            except Exception as exc:  # noqa: BLE001
                logger.exception("embed_batch failed for %s: %s", label, exc)
                report.failed[label] = report.failed.get(label, 0) + len(rows)
                return
            items = [{"id": r["id"], "vec": v} for r, v in zip(rows, vectors)]
            self._client.run_write(
                f"UNWIND $items AS item "
                f"MATCH (n:{label} {{id: item.id}}) "
                f"SET n.embedding = item.vec",
                {"items": items},
            )
            total += len(items)

        if total > 0:
            report.embedded[label] = total
            logger.info("Embedded %s %s nodes", total, label)

    def _fetch_candidates(self, label: str) -> list[dict]:
        cypher = (
            f"MATCH (n:{label}) "
            f"WHERE n.embedding IS NULL "
            f"RETURN n.id AS id, properties(n) AS props "
            f"LIMIT $limit"
        )
        return self._client.run_query(cypher, {"limit": self._config.batch_size})
