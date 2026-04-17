"""Full ingestion pipeline: analyze Java source, DDL, documents, and bytecode,
then embed and upsert everything to the graph."""

import logging
from dataclasses import dataclass, field
from pathlib import Path

from analyzers.ddl_analyzer import DDLAnalyzer
from analyzers.document_analyzer import DocumentAnalyzer
from analyzers.soot_analyzer import SootAnalyzer
from analyzers.treesitter_analyzer import TreeSitterAnalyzer
from embedder.embedding_service import EmbeddingService
from graph.graph_builder import GraphBuilder
from graph.models import GraphEdge, GraphNode

logger = logging.getLogger(__name__)


@dataclass
class IngestionConfig:
    java_source_dir: str | None = None
    bytecode_classpath: str | None = None
    ddl_dir: str | None = None
    document_paths: list[str] = field(default_factory=list)
    soot_jar_path: str | None = None
    schema_name: str | None = None
    doc_type: str = "design_doc"
    entrypoints: list[str] = field(default_factory=list)
    cg_algorithm: str = "cha"


class IngestionPipeline:
    def __init__(
        self,
        graph_builder: GraphBuilder,
        embedding_service: EmbeddingService,
        config: IngestionConfig,
    ):
        self._builder = graph_builder
        self._embedder = embedding_service
        self._config = config

    def run(self) -> dict:
        """
        Run the full ingestion pipeline. Steps:
        1. Analyze Java source (TreeSitter) if java_source_dir configured
        2. Analyze DDL files if ddl_dir configured
        3. Analyze documents if document_paths configured
        4. Analyze bytecode (Soot) if bytecode_classpath and soot_jar_path configured
        5. For each node type, generate embeddings then upsert to graph
        6. Upsert all edges

        Returns summary dict: {"classes": N, "methods": N, "tables": N,
                               "columns": N, "documents": N, "edges": N}
        """
        cfg = self._config

        all_classes = []
        all_methods = []
        all_variables = []
        all_tables = []
        all_columns = []
        all_documents = []
        all_edges = []

        # Step 1: Java source analysis
        if cfg.java_source_dir:
            logger.info("Analyzing Java source: %s", cfg.java_source_dir)
            ts_analyzer = TreeSitterAnalyzer()
            results = ts_analyzer.analyze_directory(cfg.java_source_dir)
            for res in results:
                all_classes.extend(res.classes)
                all_methods.extend(res.methods)
                all_variables.extend(res.variables)
                all_edges.extend(self._extract_declares_edges(res))

        # Step 2: DDL analysis
        if cfg.ddl_dir:
            logger.info("Analyzing DDL files in: %s", cfg.ddl_dir)
            ddl_analyzer = DDLAnalyzer()
            ddl_dir = Path(cfg.ddl_dir)
            for ddl_file in sorted(ddl_dir.rglob("*.sql")):
                try:
                    res = ddl_analyzer.analyze_file(str(ddl_file), schema_name=cfg.schema_name)
                    all_tables.extend(res.tables)
                    all_columns.extend(res.columns)
                    all_edges.extend(res.edges)
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Failed to analyze DDL file %s: %s", ddl_file, exc)

        # Step 3: Document analysis
        if cfg.document_paths:
            logger.info("Analyzing %d document(s)", len(cfg.document_paths))
            doc_analyzer = DocumentAnalyzer()
            for doc_path in cfg.document_paths:
                try:
                    source_id = Path(doc_path).stem
                    res = doc_analyzer.analyze_file(
                        doc_path, source_id=source_id, doc_type=cfg.doc_type
                    )
                    all_documents.extend(res.chunks)
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Failed to analyze document %s: %s", doc_path, exc)

        # Step 4: Bytecode analysis (Soot)
        if cfg.bytecode_classpath and cfg.soot_jar_path:
            if not cfg.entrypoints:
                logger.warning(
                    "--bytecode が指定されましたがエントリーポイントが未指定です。"
                    "全クラスをエントリーポイントとして扱うため解析に時間がかかる可能性があります。"
                    "高速化のため --entrypoint または --entrypoints-file の利用を検討してください。"
                )
            logger.info(
                "Analyzing bytecode via Soot: %s (entrypoints=%d, cg=%s)",
                cfg.bytecode_classpath, len(cfg.entrypoints), cfg.cg_algorithm,
            )
            soot_analyzer = SootAnalyzer(soot_jar_path=cfg.soot_jar_path)
            soot_result = soot_analyzer.analyze(
                cfg.bytecode_classpath,
                entrypoints=cfg.entrypoints,
                cg_algorithm=cfg.cg_algorithm,
            )
            if soot_result.error:
                logger.warning("Soot analysis failed: %s", soot_result.error)
            else:
                all_edges.extend(soot_result.edges)

        # Step 5: Embed and upsert each node type
        if all_classes:
            self._embed_nodes(all_classes, self._class_text)
            self._builder.batch_upsert_nodes(all_classes, "Class")

        if all_methods:
            self._embed_nodes(all_methods, self._method_text)
            self._builder.batch_upsert_nodes(all_methods, "Method")

        if all_variables:
            self._embed_nodes(all_variables, self._variable_text)
            self._builder.batch_upsert_nodes(all_variables, "Variable")

        if all_tables:
            self._embed_nodes(all_tables, self._table_text)
            self._builder.batch_upsert_nodes(all_tables, "Table")

        if all_columns:
            self._embed_nodes(all_columns, self._column_text)
            self._builder.batch_upsert_nodes(all_columns, "Column")

        if all_documents:
            self._embed_nodes(all_documents, self._document_text)
            self._builder.batch_upsert_nodes(all_documents, "Document")

        # Step 6: Upsert all edges
        if all_edges:
            self._builder.batch_upsert_edges(all_edges)

        return {
            "classes": len(all_classes),
            "methods": len(all_methods),
            "tables": len(all_tables),
            "columns": len(all_columns),
            "documents": len(all_documents),
            "edges": len(all_edges),
        }

    def _embed_nodes(self, nodes: list, text_fn) -> None:
        """Generate embeddings for nodes using text_fn(node) -> str for each node.
        Modifies nodes in-place by setting node.embedding."""
        texts = [text_fn(node) for node in nodes]
        embeddings = self._embedder.embed_batch(texts)
        for node, embedding in zip(nodes, embeddings):
            node.embedding = embedding

    def _class_text(self, node) -> str:
        """Text for embedding a ClassNode: "{name} {package} {' '.join(annotations)} {javadoc or ''}" """
        parts = [node.name, node.package]
        if node.annotations:
            parts.append(" ".join(node.annotations))
        if node.javadoc:
            parts.append(node.javadoc)
        return " ".join(p for p in parts if p)

    def _method_text(self, node) -> str:
        """Text for embedding a MethodNode: "{name} {signature} {javadoc or ''}" """
        parts = [node.name, node.signature]
        if node.javadoc:
            parts.append(node.javadoc)
        return " ".join(p for p in parts if p)

    def _variable_text(self, node) -> str:
        """Text for embedding a VariableNode: "{name} {type}" """
        return f"{node.name} {node.type}"

    def _column_text(self, node) -> str:
        """Text for embedding a ColumnNode: "{physical_name} {logical_name or ''} {comment or ''}" """
        parts = [node.physical_name]
        if node.logical_name:
            parts.append(node.logical_name)
        if node.comment:
            parts.append(node.comment)
        return " ".join(p for p in parts if p)

    def _table_text(self, node) -> str:
        """Text for embedding a TableNode: "{physical_name} {logical_name or ''} {comment or ''}" """
        parts = [node.physical_name]
        if node.logical_name:
            parts.append(node.logical_name)
        if node.comment:
            parts.append(node.comment)
        return " ".join(p for p in parts if p)

    def _document_text(self, node) -> str:
        """Text for embedding a DocumentNode: "{title} {content}" """
        return f"{node.title} {node.content}"

    def _extract_declares_edges(self, result) -> list[GraphEdge]:
        """Create DECLARES edges from each ClassNode to its MethodNodes and VariableNodes.

        The class_id is extracted from the node id by taking everything before '#'.
        """
        edges: list[GraphEdge] = []
        for method in result.methods:
            class_id = method.id.split("#")[0]
            edges.append(GraphEdge(source_id=class_id, target_id=method.id, type="DECLARES"))
        for variable in result.variables:
            class_id = variable.id.split("#")[0]
            edges.append(GraphEdge(source_id=class_id, target_id=variable.id, type="DECLARES"))
        return edges
