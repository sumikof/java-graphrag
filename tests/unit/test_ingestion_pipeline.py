"""Unit tests for the refactored IngestionPipeline (CSV output mode)."""

import csv
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from analyzers.ddl_analyzer import DDLAnalysisResult
from analyzers.document_analyzer import DocumentAnalysisResult
from analyzers.soot_analyzer import SootAnalysisResult
from analyzers.treesitter_analyzer import AnalysisResult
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
# Test fixtures
# ---------------------------------------------------------------------------

def _class(name: str = "A") -> ClassNode:
    return ClassNode(
        id=f"com.example.{name}", name=name,
        qualified_name=f"com.example.{name}", type="class",
        file_path=f"{name}.java", package="com.example",
    )


def _method(class_name: str = "A", n: int = 0) -> MethodNode:
    return MethodNode(
        id=f"com.example.{class_name}#m{n}()",
        name=f"m{n}", qualified_name=f"com.example.{class_name}#m{n}",
        signature=f"m{n}():void", return_type="void",
    )


def _ts_result(file_path: str, class_name: str) -> AnalysisResult:
    cls = _class(class_name)
    meth = _method(class_name, 0)
    return AnalysisResult(
        classes=[cls],
        methods=[meth],
        variables=[],
        file_path=file_path,
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_pipeline_writes_csv_files_for_java_source(tmp_path: Path):
    """ingest must write per-label CSVs to the configured out_dir."""
    with patch("pipeline.ingestion_pipeline.TreeSitterAnalyzer") as TS:
        TS.return_value.analyze_directory.return_value = [
            _ts_result("A.java", "A"),
        ]
        cfg = IngestionConfig(
            out_dir=str(tmp_path), java_source_dir="/src",
        )
        summary = IngestionPipeline(cfg).run()

    assert (tmp_path / "manifest.json").exists()
    assert (tmp_path / "nodes_class.csv").exists()
    assert (tmp_path / "nodes_method.csv").exists()
    assert (tmp_path / "edges_DECLARES.csv").exists()
    assert summary["classes"] == 1
    assert summary["methods"] == 1
    assert summary["edges"] >= 1


def test_pipeline_does_not_call_embedding_service(tmp_path: Path):
    """The refactored pipeline must not require nor invoke EmbeddingService."""
    cfg = IngestionConfig(out_dir=str(tmp_path))
    pipeline = IngestionPipeline(cfg)
    # Verify the constructor signature matches expectation
    assert not hasattr(pipeline, "_embedder")


def test_pipeline_aggregates_declares_edges_for_methods_and_variables(tmp_path: Path):
    with patch("pipeline.ingestion_pipeline.TreeSitterAnalyzer") as TS:
        cls = _class("A")
        meth = MethodNode(
            id="com.example.A#m()", name="m", qualified_name="com.example.A#m",
            signature="m():void", return_type="void",
        )
        var = VariableNode(id="com.example.A#field", name="field", type="String", scope="field")
        TS.return_value.analyze_directory.return_value = [
            AnalysisResult(classes=[cls], methods=[meth], variables=[var], file_path="A.java"),
        ]
        cfg = IngestionConfig(out_dir=str(tmp_path), java_source_dir="/src")
        IngestionPipeline(cfg).run()

    with (tmp_path / "edges_DECLARES.csv").open() as f:
        rows = list(csv.reader(f))
    # header + 2 declares (method + variable)
    assert len(rows) == 3


def test_pipeline_writes_ddl_tables_and_edges(tmp_path: Path):
    ddl_dir = tmp_path / "ddl"
    ddl_dir.mkdir()
    (ddl_dir / "a.sql").write_text("CREATE TABLE T (id INT);")

    with patch("pipeline.ingestion_pipeline.DDLAnalyzer") as DDL:
        DDL.return_value.analyze_file.return_value = DDLAnalysisResult(
            tables=[TableNode(id="T", physical_name="T")],
            columns=[ColumnNode(id="T.id", physical_name="id", data_type="INT")],
            edges=[GraphEdge(source_id="T", target_id="T.id", type="CONTAINS")],
        )
        cfg = IngestionConfig(out_dir=str(tmp_path), ddl_dir=str(ddl_dir))
        summary = IngestionPipeline(cfg).run()

    assert summary["tables"] == 1
    assert summary["columns"] == 1
    assert (tmp_path / "edges_CONTAINS.csv").exists()


def test_pipeline_writes_document_chunks(tmp_path: Path):
    doc = tmp_path / "design.md"
    doc.write_text("# H\nbody\n")

    with patch("pipeline.ingestion_pipeline.DocumentAnalyzer") as DOC:
        DOC.return_value.analyze_file.return_value = DocumentAnalysisResult(
            chunks=[DocumentNode(
                id="design-chunk-0", source_id="design",
                title="Design", content="body",
                doc_type="design_doc", chunk_index=0,
            )],
        )
        cfg = IngestionConfig(out_dir=str(tmp_path), document_paths=[str(doc)])
        summary = IngestionPipeline(cfg).run()

    assert summary["documents"] == 1
    assert (tmp_path / "nodes_document.csv").exists()


def test_pipeline_writes_soot_calls_edges(tmp_path: Path):
    with patch("pipeline.ingestion_pipeline.SootAnalyzer") as SOOT:
        SOOT.return_value.analyze.return_value = SootAnalysisResult(
            edges=[GraphEdge(source_id="A#m1", target_id="B#m2", type="CALLS")],
            error=None,
        )
        cfg = IngestionConfig(
            out_dir=str(tmp_path),
            bytecode_classpath="/jars",
            soot_jar_path="/cg.jar",
        )
        summary = IngestionPipeline(cfg).run()

    assert summary["edges"] == 1
    assert (tmp_path / "edges_CALLS.csv").exists()


def test_pipeline_soot_error_skips_edge_writing(tmp_path: Path):
    """When SootAnalyzer reports an error, no edge CSV is written."""
    with patch("pipeline.ingestion_pipeline.SootAnalyzer") as SOOT:
        SOOT.return_value.analyze.return_value = SootAnalysisResult(
            edges=[GraphEdge(source_id="A", target_id="B", type="CALLS")],
            error="Soot JAR not found",
        )
        cfg = IngestionConfig(
            out_dir=str(tmp_path),
            bytecode_classpath="/j",
            soot_jar_path="/s.jar",
        )
        summary = IngestionPipeline(cfg).run()
    assert summary["edges"] == 0
    assert not (tmp_path / "edges_CALLS.csv").exists()


def test_pipeline_records_zero_counts_when_nothing_configured(tmp_path: Path):
    cfg = IngestionConfig(out_dir=str(tmp_path))
    summary = IngestionPipeline(cfg).run()
    assert summary == {
        "classes": 0, "methods": 0, "variables": 0,
        "tables": 0, "columns": 0, "documents": 0, "edges": 0,
    }
    # Manifest is written even with no work
    assert json.loads((tmp_path / "manifest.json").read_text())["files"] == {}


def test_pipeline_failing_document_does_not_abort_pipeline(tmp_path: Path, caplog):
    doc = tmp_path / "broken.md"
    doc.write_text("x")
    with patch("pipeline.ingestion_pipeline.DocumentAnalyzer") as DOC:
        DOC.return_value.analyze_file.side_effect = RuntimeError("boom")
        cfg = IngestionConfig(out_dir=str(tmp_path), document_paths=[str(doc)])
        summary = IngestionPipeline(cfg).run()
    assert summary["documents"] == 0
    # Empty manifest still produced (no files written for documents)
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert "nodes_document.csv" not in manifest["files"]
