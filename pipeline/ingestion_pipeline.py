"""Ingest Java source / DDL / docs / bytecode and emit CSV export for graph load."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from analyzers.ddl_analyzer import DDLAnalyzer
from analyzers.document_analyzer import DocumentAnalyzer
from analyzers.soot_analyzer import SootAnalyzer
from analyzers.treesitter_analyzer import TreeSitterAnalyzer
from graph.csv_writer import CsvExportWriter
from graph.models import GraphEdge

logger = logging.getLogger(__name__)


@dataclass
class IngestionConfig:
    out_dir: str
    java_source_dir: str | None = None
    bytecode_classpath: str | None = None
    ddl_dir: str | None = None
    document_paths: list[str] = field(default_factory=list)
    soot_jar_path: str | None = None
    schema_name: str | None = None
    doc_type: str = "design_doc"
    entrypoints: list[str] = field(default_factory=list)
    cg_algorithm: str = "cha"


def _group_edges_by_type(edges: list[GraphEdge]) -> dict[str, list[GraphEdge]]:
    by_type: dict[str, list[GraphEdge]] = {}
    for e in edges:
        by_type.setdefault(e.type, []).append(e)
    return by_type


class IngestionPipeline:
    """Analyzes inputs and streams the result into a CSV export directory."""

    def __init__(self, config: IngestionConfig) -> None:
        self._config = config

    def run(self) -> dict[str, int]:
        cfg = self._config
        counts = {
            "classes": 0, "methods": 0, "variables": 0,
            "tables": 0, "columns": 0, "documents": 0, "edges": 0,
        }

        with CsvExportWriter(cfg.out_dir) as writer:
            self._ingest_java_source(cfg, writer, counts)
            self._ingest_ddl(cfg, writer, counts)
            self._ingest_documents(cfg, writer, counts)
            self._ingest_bytecode(cfg, writer, counts)

        return counts

    # ------------------------------------------------------------------

    def _ingest_java_source(self, cfg: IngestionConfig, writer: CsvExportWriter,
                             counts: dict) -> None:
        if not cfg.java_source_dir:
            return
        logger.info("Analyzing Java source: %s", cfg.java_source_dir)
        analyzer = TreeSitterAnalyzer()
        results = analyzer.analyze_directory(cfg.java_source_dir)
        for res in results:
            if res.classes:
                writer.write_nodes("Class", res.classes)
                counts["classes"] += len(res.classes)
            if res.methods:
                writer.write_nodes("Method", res.methods)
                counts["methods"] += len(res.methods)
            if res.variables:
                writer.write_nodes("Variable", res.variables)
                counts["variables"] += len(res.variables)
            decl_edges = self._extract_declares_edges(res)
            if decl_edges:
                writer.write_edges("DECLARES", decl_edges)
                counts["edges"] += len(decl_edges)

    def _ingest_ddl(self, cfg: IngestionConfig, writer: CsvExportWriter,
                    counts: dict) -> None:
        if not cfg.ddl_dir:
            return
        logger.info("Analyzing DDL files in: %s", cfg.ddl_dir)
        analyzer = DDLAnalyzer()
        for ddl_file in sorted(Path(cfg.ddl_dir).rglob("*.sql")):
            try:
                res = analyzer.analyze_file(str(ddl_file), schema_name=cfg.schema_name)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Failed to analyze DDL file %s: %s", ddl_file, exc)
                continue
            if res.tables:
                writer.write_nodes("Table", res.tables)
                counts["tables"] += len(res.tables)
            if res.columns:
                writer.write_nodes("Column", res.columns)
                counts["columns"] += len(res.columns)
            for rel_type, group in _group_edges_by_type(res.edges).items():
                writer.write_edges(rel_type, group)
                counts["edges"] += len(group)

    def _ingest_documents(self, cfg: IngestionConfig, writer: CsvExportWriter,
                          counts: dict) -> None:
        if not cfg.document_paths:
            return
        logger.info("Analyzing %d document(s)", len(cfg.document_paths))
        analyzer = DocumentAnalyzer()
        for doc_path in cfg.document_paths:
            try:
                source_id = Path(doc_path).stem
                res = analyzer.analyze_file(doc_path, source_id=source_id,
                                            doc_type=cfg.doc_type)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Failed to analyze document %s: %s", doc_path, exc)
                continue
            if res.chunks:
                writer.write_nodes("Document", res.chunks)
                counts["documents"] += len(res.chunks)

    def _ingest_bytecode(self, cfg: IngestionConfig, writer: CsvExportWriter,
                         counts: dict) -> None:
        if not (cfg.bytecode_classpath and cfg.soot_jar_path):
            return
        if not cfg.entrypoints:
            logger.warning(
                "--bytecode が指定されましたがエントリーポイントが未指定です。"
                "解析に時間がかかる可能性があります。"
            )
        logger.info("Analyzing bytecode via Soot (entrypoints=%d, cg=%s)",
                    len(cfg.entrypoints), cfg.cg_algorithm)
        analyzer = SootAnalyzer(soot_jar_path=cfg.soot_jar_path)
        result = analyzer.analyze(
            cfg.bytecode_classpath,
            entrypoints=cfg.entrypoints,
            cg_algorithm=cfg.cg_algorithm,
        )
        if result.error:
            logger.warning("Soot analysis failed: %s", result.error)
            return
        for rel_type, group in _group_edges_by_type(result.edges).items():
            writer.write_edges(rel_type, group)
            counts["edges"] += len(group)

    @staticmethod
    def _extract_declares_edges(result) -> list[GraphEdge]:
        edges: list[GraphEdge] = []
        for method in result.methods:
            class_id = method.id.split("#")[0]
            edges.append(GraphEdge(source_id=class_id, target_id=method.id, type="DECLARES"))
        for variable in result.variables:
            class_id = variable.id.split("#")[0]
            edges.append(GraphEdge(source_id=class_id, target_id=variable.id, type="DECLARES"))
        return edges
