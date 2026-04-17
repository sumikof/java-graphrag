"""Unit tests for IngestionPipeline."""

import json
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, call, patch

import pytest

from graph.models import (
    ClassNode,
    ColumnNode,
    DocumentNode,
    GraphEdge,
    MethodNode,
    TableNode,
    VariableNode,
)
from pipeline.ingestion_pipeline import IngestionConfig, IngestionPipeline


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_class_node(n: int = 0) -> ClassNode:
    return ClassNode(
        id=f"com.example.Class{n}",
        name=f"Class{n}",
        qualified_name=f"com.example.Class{n}",
        type="class",
        file_path=f"Class{n}.java",
        package="com.example",
    )


def make_method_node(n: int = 0) -> MethodNode:
    return MethodNode(
        id=f"com.example.Class{n}#method{n}()",
        name=f"method{n}",
        qualified_name=f"com.example.Class{n}#method{n}",
        signature=f"method{n}():void",
        return_type="void",
    )


def make_variable_node(n: int = 0) -> VariableNode:
    return VariableNode(
        id=f"com.example.Class{n}#field{n}",
        name=f"field{n}",
        type="String",
        scope="field",
    )


def make_table_node(n: int = 0) -> TableNode:
    return TableNode(id=f"TABLE_{n}", physical_name=f"TABLE_{n}")


def make_column_node(n: int = 0) -> ColumnNode:
    return ColumnNode(id=f"TABLE_{n}.COL_{n}", physical_name=f"COL_{n}", data_type="VARCHAR")


def make_document_node(n: int = 0) -> DocumentNode:
    return DocumentNode(
        id=f"doc-{n}-chunk-0",
        source_id=f"doc-{n}",
        title=f"Doc {n}",
        content=f"Content of document {n}",
        doc_type="design_doc",
    )


def make_edge(source: str = "a", target: str = "b", etype: str = "CALLS") -> GraphEdge:
    return GraphEdge(source_id=source, target_id=target, type=etype)


def make_mock_builder():
    builder = MagicMock()
    builder.batch_upsert_nodes = MagicMock()
    builder.batch_upsert_edges = MagicMock()
    return builder


def make_mock_embedder(vector=None):
    if vector is None:
        vector = [0.1, 0.2, 0.3]
    embedder = MagicMock()
    embedder.embed_batch = MagicMock(return_value=[vector])
    return embedder


def make_pipeline(config: IngestionConfig, builder=None, embedder=None):
    if builder is None:
        builder = make_mock_builder()
    if embedder is None:
        embedder = make_mock_embedder()
    return IngestionPipeline(graph_builder=builder, embedding_service=embedder, config=config)


# ---------------------------------------------------------------------------
# Summary dict keys
# ---------------------------------------------------------------------------

class TestSummaryKeys:
    def test_run_returns_dict_with_required_keys(self):
        config = IngestionConfig()
        pipeline = make_pipeline(config)
        summary = pipeline.run()
        assert set(summary.keys()) >= {"classes", "methods", "tables", "columns", "documents", "edges"}

    def test_run_empty_config_returns_zero_counts(self):
        config = IngestionConfig()
        pipeline = make_pipeline(config)
        summary = pipeline.run()
        assert summary["classes"] == 0
        assert summary["methods"] == 0
        assert summary["tables"] == 0
        assert summary["columns"] == 0
        assert summary["documents"] == 0
        assert summary["edges"] == 0


# ---------------------------------------------------------------------------
# Java source analysis
# ---------------------------------------------------------------------------

class TestJavaSourceAnalysis:
    def test_run_calls_treesitter_when_java_source_dir_set(self, tmp_path):
        config = IngestionConfig(java_source_dir=str(tmp_path))
        pipeline = make_pipeline(config)

        ts_result = MagicMock()
        ts_result.classes = [make_class_node()]
        ts_result.methods = [make_method_node()]
        ts_result.variables = [make_variable_node()]

        with patch("pipeline.ingestion_pipeline.TreeSitterAnalyzer") as MockTS:
            MockTS.return_value.analyze_directory.return_value = [ts_result]
            # embedder needs to return a vector per node
            pipeline._embedder.embed_batch = MagicMock(return_value=[[0.1, 0.2]] * 10)
            summary = pipeline.run()

        MockTS.return_value.analyze_directory.assert_called_once_with(str(tmp_path))
        assert summary["classes"] == 1
        assert summary["methods"] == 1

    def test_run_skips_treesitter_when_java_source_dir_not_set(self):
        config = IngestionConfig(java_source_dir=None)
        pipeline = make_pipeline(config)

        with patch("pipeline.ingestion_pipeline.TreeSitterAnalyzer") as MockTS:
            pipeline.run()

        MockTS.assert_not_called()

    def test_run_upserts_classes_to_graph(self, tmp_path):
        config = IngestionConfig(java_source_dir=str(tmp_path))
        builder = make_mock_builder()
        embedder = make_mock_embedder()
        embedder.embed_batch = MagicMock(return_value=[[0.1, 0.2]] * 10)
        pipeline = make_pipeline(config, builder=builder, embedder=embedder)

        ts_result = MagicMock()
        ts_result.classes = [make_class_node(0), make_class_node(1)]
        ts_result.methods = []
        ts_result.variables = []

        with patch("pipeline.ingestion_pipeline.TreeSitterAnalyzer") as MockTS:
            MockTS.return_value.analyze_directory.return_value = [ts_result]
            pipeline.run()

        # batch_upsert_nodes should be called for classes
        calls = builder.batch_upsert_nodes.call_args_list
        class_calls = [c for c in calls if c[0][1] == "Class"]
        assert len(class_calls) == 1
        assert len(class_calls[0][0][0]) == 2


# ---------------------------------------------------------------------------
# DDL analysis
# ---------------------------------------------------------------------------

class TestDDLAnalysis:
    def test_run_calls_ddl_analyzer_when_ddl_dir_set(self, tmp_path):
        # Create a dummy .sql file
        sql_file = tmp_path / "schema.sql"
        sql_file.write_text("CREATE TABLE TEST (ID INT NOT NULL);")

        config = IngestionConfig(ddl_dir=str(tmp_path))
        pipeline = make_pipeline(config)

        ddl_result = MagicMock()
        ddl_result.tables = [make_table_node()]
        ddl_result.columns = [make_column_node()]
        ddl_result.edges = [make_edge("TABLE_0", "TABLE_0.COL_0", "CONTAINS")]

        with patch("pipeline.ingestion_pipeline.DDLAnalyzer") as MockDDL:
            MockDDL.return_value.analyze_file.return_value = ddl_result
            pipeline._embedder.embed_batch = MagicMock(return_value=[[0.1]] * 10)
            summary = pipeline.run()

        MockDDL.return_value.analyze_file.assert_called_once()
        assert summary["tables"] == 1
        assert summary["columns"] == 1
        assert summary["edges"] == 1

    def test_run_skips_ddl_when_ddl_dir_not_set(self):
        config = IngestionConfig(ddl_dir=None)
        pipeline = make_pipeline(config)

        with patch("pipeline.ingestion_pipeline.DDLAnalyzer") as MockDDL:
            pipeline.run()

        MockDDL.assert_not_called()

    def test_run_passes_schema_name_to_ddl_analyzer(self, tmp_path):
        sql_file = tmp_path / "schema.sql"
        sql_file.write_text("CREATE TABLE TEST (ID INT NOT NULL);")

        config = IngestionConfig(ddl_dir=str(tmp_path), schema_name="MY_SCHEMA")
        pipeline = make_pipeline(config)

        ddl_result = MagicMock()
        ddl_result.tables = []
        ddl_result.columns = []
        ddl_result.edges = []

        with patch("pipeline.ingestion_pipeline.DDLAnalyzer") as MockDDL:
            MockDDL.return_value.analyze_file.return_value = ddl_result
            pipeline.run()

        _, kwargs = MockDDL.return_value.analyze_file.call_args
        assert kwargs.get("schema_name") == "MY_SCHEMA"


# ---------------------------------------------------------------------------
# Document analysis
# ---------------------------------------------------------------------------

class TestDocumentAnalysis:
    def test_run_calls_document_analyzer_when_document_paths_set(self, tmp_path):
        doc_file = tmp_path / "design.txt"
        doc_file.write_text("This is a design document.")

        config = IngestionConfig(document_paths=[str(doc_file)])
        pipeline = make_pipeline(config)
        pipeline._embedder.embed_batch = MagicMock(return_value=[[0.1]] * 10)

        doc_result = MagicMock()
        doc_result.chunks = [make_document_node()]

        with patch("pipeline.ingestion_pipeline.DocumentAnalyzer") as MockDoc:
            MockDoc.return_value.analyze_file.return_value = doc_result
            summary = pipeline.run()

        MockDoc.return_value.analyze_file.assert_called_once()
        assert summary["documents"] == 1

    def test_run_skips_document_analyzer_when_no_paths(self):
        config = IngestionConfig(document_paths=[])
        pipeline = make_pipeline(config)

        with patch("pipeline.ingestion_pipeline.DocumentAnalyzer") as MockDoc:
            pipeline.run()

        MockDoc.assert_not_called()

    def test_run_passes_doc_type_to_document_analyzer(self, tmp_path):
        doc_file = tmp_path / "doc.txt"
        doc_file.write_text("Content")

        config = IngestionConfig(document_paths=[str(doc_file)], doc_type="wiki")
        pipeline = make_pipeline(config)

        doc_result = MagicMock()
        doc_result.chunks = []

        with patch("pipeline.ingestion_pipeline.DocumentAnalyzer") as MockDoc:
            MockDoc.return_value.analyze_file.return_value = doc_result
            pipeline.run()

        _, kwargs = MockDoc.return_value.analyze_file.call_args
        assert kwargs.get("doc_type") == "wiki"


# ---------------------------------------------------------------------------
# Soot analysis
# ---------------------------------------------------------------------------

class TestSootAnalysis:
    def test_run_calls_soot_when_classpath_and_jar_set(self):
        config = IngestionConfig(
            bytecode_classpath="/some/classes",
            soot_jar_path="/some/soot.jar",
        )
        pipeline = make_pipeline(config)

        soot_result = MagicMock()
        soot_result.error = None
        soot_result.edges = [make_edge("a", "b", "CALLS")]

        with patch("pipeline.ingestion_pipeline.SootAnalyzer") as MockSoot:
            MockSoot.return_value.analyze.return_value = soot_result
            summary = pipeline.run()

        MockSoot.return_value.analyze.assert_called_once_with(
            "/some/classes", entrypoints=[], cg_algorithm="cha"
        )
        assert summary["edges"] == 1

    def test_run_skips_soot_when_classpath_missing(self):
        config = IngestionConfig(soot_jar_path="/some/soot.jar", bytecode_classpath=None)
        pipeline = make_pipeline(config)

        with patch("pipeline.ingestion_pipeline.SootAnalyzer") as MockSoot:
            pipeline.run()

        MockSoot.assert_not_called()

    def test_run_skips_soot_when_jar_missing(self):
        config = IngestionConfig(bytecode_classpath="/some/classes", soot_jar_path=None)
        pipeline = make_pipeline(config)

        with patch("pipeline.ingestion_pipeline.SootAnalyzer") as MockSoot:
            pipeline.run()

        MockSoot.assert_not_called()

    def test_run_handles_soot_error_gracefully(self):
        config = IngestionConfig(
            bytecode_classpath="/some/classes",
            soot_jar_path="/some/soot.jar",
        )
        pipeline = make_pipeline(config)

        soot_result = MagicMock()
        soot_result.error = "Soot JAR not found"
        soot_result.edges = []

        with patch("pipeline.ingestion_pipeline.SootAnalyzer") as MockSoot:
            MockSoot.return_value.analyze.return_value = soot_result
            # Should not raise
            summary = pipeline.run()

        assert summary["edges"] == 0


# ---------------------------------------------------------------------------
# Embedding
# ---------------------------------------------------------------------------

class TestEmbedding:
    def test_embed_nodes_called_for_classes(self, tmp_path):
        config = IngestionConfig(java_source_dir=str(tmp_path))
        builder = make_mock_builder()
        embedder = MagicMock()
        embedder.embed_batch = MagicMock(return_value=[[0.1, 0.2], [0.3, 0.4]])
        pipeline = make_pipeline(config, builder=builder, embedder=embedder)

        ts_result = MagicMock()
        ts_result.classes = [make_class_node(0), make_class_node(1)]
        ts_result.methods = []
        ts_result.variables = []

        with patch("pipeline.ingestion_pipeline.TreeSitterAnalyzer") as MockTS:
            MockTS.return_value.analyze_directory.return_value = [ts_result]
            pipeline.run()

        embedder.embed_batch.assert_called()

    def test_embed_nodes_sets_embedding_on_nodes(self, tmp_path):
        config = IngestionConfig(java_source_dir=str(tmp_path))
        embedding_vec = [0.5, 0.6, 0.7]
        builder = make_mock_builder()
        embedder = MagicMock()
        embedder.embed_batch = MagicMock(return_value=[embedding_vec])
        pipeline = make_pipeline(config, builder=builder, embedder=embedder)

        node = make_class_node(0)
        ts_result = MagicMock()
        ts_result.classes = [node]
        ts_result.methods = []
        ts_result.variables = []

        with patch("pipeline.ingestion_pipeline.TreeSitterAnalyzer") as MockTS:
            MockTS.return_value.analyze_directory.return_value = [ts_result]
            pipeline.run()

        assert node.embedding == embedding_vec

    def test_embed_nodes_called_for_methods(self, tmp_path):
        config = IngestionConfig(java_source_dir=str(tmp_path))
        builder = make_mock_builder()
        embedder = MagicMock()
        embedder.embed_batch = MagicMock(return_value=[[0.1]])
        pipeline = make_pipeline(config, builder=builder, embedder=embedder)

        ts_result = MagicMock()
        ts_result.classes = []
        ts_result.methods = [make_method_node()]
        ts_result.variables = []

        with patch("pipeline.ingestion_pipeline.TreeSitterAnalyzer") as MockTS:
            MockTS.return_value.analyze_directory.return_value = [ts_result]
            pipeline.run()

        embedder.embed_batch.assert_called()

    def test_embed_nodes_called_for_documents(self, tmp_path):
        doc_file = tmp_path / "doc.txt"
        doc_file.write_text("Content")

        config = IngestionConfig(document_paths=[str(doc_file)])
        builder = make_mock_builder()
        embedder = MagicMock()
        embedder.embed_batch = MagicMock(return_value=[[0.1]])
        pipeline = make_pipeline(config, builder=builder, embedder=embedder)

        doc_result = MagicMock()
        doc_result.chunks = [make_document_node()]

        with patch("pipeline.ingestion_pipeline.DocumentAnalyzer") as MockDoc:
            MockDoc.return_value.analyze_file.return_value = doc_result
            pipeline.run()

        embedder.embed_batch.assert_called()

    def test_embed_nodes_called_for_tables(self, tmp_path):
        sql_file = tmp_path / "schema.sql"
        sql_file.write_text("CREATE TABLE TEST (ID INT NOT NULL);")

        config = IngestionConfig(ddl_dir=str(tmp_path))
        builder = make_mock_builder()
        embedder = MagicMock()
        embedder.embed_batch = MagicMock(return_value=[[0.1]])
        pipeline = make_pipeline(config, builder=builder, embedder=embedder)

        ddl_result = MagicMock()
        ddl_result.tables = [make_table_node(0)]
        ddl_result.columns = []
        ddl_result.edges = []

        with patch("pipeline.ingestion_pipeline.DDLAnalyzer") as MockDDL:
            MockDDL.return_value.analyze_file.return_value = ddl_result
            pipeline.run()

        texts_called = [c.args[0] for c in embedder.embed_batch.call_args_list]
        assert any(
            "TABLE_0" in t for batch in texts_called for t in batch
        ), "Expected embed_batch to be called with Table text"


# ---------------------------------------------------------------------------
# Graph upsert calls
# ---------------------------------------------------------------------------

class TestGraphUpsert:
    def test_batch_upsert_edges_called_when_edges_exist(self):
        config = IngestionConfig(
            bytecode_classpath="/some/classes",
            soot_jar_path="/some/soot.jar",
        )
        builder = make_mock_builder()
        pipeline = make_pipeline(config, builder=builder)

        soot_result = MagicMock()
        soot_result.error = None
        soot_result.edges = [make_edge("a", "b", "CALLS"), make_edge("b", "c", "CALLS")]

        with patch("pipeline.ingestion_pipeline.SootAnalyzer") as MockSoot:
            MockSoot.return_value.analyze.return_value = soot_result
            pipeline.run()

        builder.batch_upsert_edges.assert_called_once()
        edges_arg = builder.batch_upsert_edges.call_args[0][0]
        assert len(edges_arg) == 2

    def test_batch_upsert_edges_not_called_when_no_edges(self):
        config = IngestionConfig()
        builder = make_mock_builder()
        pipeline = make_pipeline(config, builder=builder)
        pipeline.run()
        builder.batch_upsert_edges.assert_not_called()

    def test_batch_upsert_nodes_not_called_when_no_nodes(self):
        config = IngestionConfig()
        builder = make_mock_builder()
        pipeline = make_pipeline(config, builder=builder)
        pipeline.run()
        builder.batch_upsert_nodes.assert_not_called()


# ---------------------------------------------------------------------------
# Text functions
# ---------------------------------------------------------------------------

class TestTextFunctions:
    def setup_method(self):
        config = IngestionConfig()
        self.pipeline = make_pipeline(config)

    def test_class_text_includes_name_and_package(self):
        node = make_class_node(0)
        text = self.pipeline._class_text(node)
        assert "Class0" in text
        assert "com.example" in text

    def test_class_text_includes_annotations(self):
        node = make_class_node(0)
        node.annotations = ["@Service", "@Transactional"]
        text = self.pipeline._class_text(node)
        assert "@Service" in text
        assert "@Transactional" in text

    def test_class_text_includes_javadoc(self):
        node = make_class_node(0)
        node.javadoc = "/** ユーザー管理クラス */"
        text = self.pipeline._class_text(node)
        # The raw Javadoc (including /** */ delimiters) is appended verbatim.
        assert "/**" in text
        assert "ユーザー管理クラス" in text

    def test_class_text_without_javadoc_still_works(self):
        node = make_class_node(0)
        # node.javadoc stays None
        text = self.pipeline._class_text(node)
        assert "Class0" in text
        assert "com.example" in text

    def test_method_text_includes_name_and_signature(self):
        node = make_method_node(0)
        text = self.pipeline._method_text(node)
        assert "method0" in text
        assert "method0():void" in text

    def test_method_text_includes_javadoc(self):
        node = make_method_node(0)
        node.javadoc = "/** Does something. */"
        text = self.pipeline._method_text(node)
        assert "Does something" in text

    def test_variable_text_includes_name_and_type(self):
        node = make_variable_node(0)
        text = self.pipeline._variable_text(node)
        assert "field0" in text
        assert "String" in text

    def test_column_text_includes_physical_name(self):
        node = make_column_node(0)
        text = self.pipeline._column_text(node)
        assert "COL_0" in text

    def test_column_text_includes_logical_name_when_present(self):
        node = make_column_node(0)
        node.logical_name = "Customer ID"
        text = self.pipeline._column_text(node)
        assert "Customer ID" in text

    def test_column_text_includes_comment_when_present(self):
        node = make_column_node(0)
        node.comment = "Primary key column"
        text = self.pipeline._column_text(node)
        assert "Primary key column" in text

    def test_document_text_includes_title_and_content(self):
        node = make_document_node(0)
        text = self.pipeline._document_text(node)
        assert "Doc 0" in text
        assert "Content of document 0" in text

    def test_table_text_includes_physical_name(self):
        node = make_table_node(0)
        text = self.pipeline._table_text(node)
        assert "TABLE_0" in text

    def test_table_text_includes_logical_name_when_present(self):
        node = make_table_node(0)
        node.logical_name = "商品マスタ"
        text = self.pipeline._table_text(node)
        assert "TABLE_0" in text
        assert "商品マスタ" in text

    def test_table_text_includes_comment_when_present(self):
        node = make_table_node(0)
        node.comment = "Primary product table"
        text = self.pipeline._table_text(node)
        assert "TABLE_0" in text
        assert "Primary product table" in text

    def test_table_text_omits_empty_optionals(self):
        node = make_table_node(0)
        text = self.pipeline._table_text(node)
        assert text.strip() == "TABLE_0"


# ---------------------------------------------------------------------------
# Entrypoints and cg_algorithm propagation (NEW)
# ---------------------------------------------------------------------------

class TestEntrypointsPropagation:
    def test_warning_when_bytecode_without_entrypoints(self, caplog):
        """--bytecode 指定・エントリーポイント未指定で warning が出る"""
        import logging
        config = IngestionConfig(
            bytecode_classpath="/fake/classes",
            soot_jar_path="/fake/soot.jar",
            entrypoints=[],
        )
        builder = MagicMock()
        embedder = MagicMock()
        pipeline = IngestionPipeline(builder, embedder, config)

        with caplog.at_level(logging.WARNING, logger="pipeline.ingestion_pipeline"):
            with patch("pipeline.ingestion_pipeline.SootAnalyzer") as mock_soot:
                mock_soot.return_value.analyze.return_value = MagicMock(
                    error=None, edges=[]
                )
                pipeline.run()

        assert any(
            "エントリーポイントが未指定" in rec.message
            for rec in caplog.records
        )

    def test_no_warning_when_entrypoints_provided(self, caplog):
        import logging
        config = IngestionConfig(
            bytecode_classpath="/fake/classes",
            soot_jar_path="/fake/soot.jar",
            entrypoints=["com.example.A"],
        )
        builder = MagicMock()
        embedder = MagicMock()
        pipeline = IngestionPipeline(builder, embedder, config)

        with caplog.at_level(logging.WARNING, logger="pipeline.ingestion_pipeline"):
            with patch("pipeline.ingestion_pipeline.SootAnalyzer") as mock_soot:
                mock_soot.return_value.analyze.return_value = MagicMock(
                    error=None, edges=[]
                )
                pipeline.run()

        assert not any(
            "エントリーポイントが未指定" in rec.message
            for rec in caplog.records
        )

    def test_entrypoints_forwarded_to_soot_analyzer(self):
        config = IngestionConfig(
            bytecode_classpath="/fake/cp",
            soot_jar_path="/fake/soot.jar",
            entrypoints=["com.example.A", "com.example.B"],
            cg_algorithm="spark",
        )
        builder = MagicMock()
        embedder = MagicMock()
        pipeline = IngestionPipeline(builder, embedder, config)

        with patch("pipeline.ingestion_pipeline.SootAnalyzer") as mock_soot:
            mock_soot.return_value.analyze.return_value = MagicMock(
                error=None, edges=[]
            )
            pipeline.run()

        mock_soot.return_value.analyze.assert_called_once_with(
            "/fake/cp",
            entrypoints=["com.example.A", "com.example.B"],
            cg_algorithm="spark",
        )

    def test_no_warning_when_bytecode_not_provided(self, caplog):
        """--bytecode 未指定なら warning は出ない (Soot 解析自体がスキップ)"""
        import logging
        config = IngestionConfig(
            java_source_dir=None,
            bytecode_classpath=None,
            entrypoints=[],
        )
        builder = MagicMock()
        embedder = MagicMock()
        pipeline = IngestionPipeline(builder, embedder, config)

        with caplog.at_level(logging.WARNING, logger="pipeline.ingestion_pipeline"):
            pipeline.run()

        assert not any(
            "エントリーポイントが未指定" in rec.message
            for rec in caplog.records
        )
