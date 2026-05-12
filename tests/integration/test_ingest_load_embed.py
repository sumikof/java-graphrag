"""End-to-end: ingest writes CSV; load streams Cypher; embed processes results.

Neo4j is mocked. We verify that the artifact contract between stages is
self-consistent (manifest, columns, ids).
"""

import csv
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

from graph.csv_loader import CsvLoader
from graph.models import ClassNode, GraphEdge, MethodNode
from pipeline.embed_pipeline import EmbedConfig, EmbedPipeline


def test_ingest_load_embed_artifacts_are_self_consistent(tmp_path: Path):
    """Smoke: write minimal CSV, load it through mocked client, then embed."""
    from analyzers.treesitter_analyzer import AnalysisResult
    from pipeline.ingestion_pipeline import IngestionConfig, IngestionPipeline

    cls = ClassNode(id="com.example.A", name="A", qualified_name="com.example.A",
                   type="class", file_path="A.java", package="com.example")
    meth = MethodNode(id="com.example.A#m()", name="m",
                      qualified_name="com.example.A#m", signature="m():void",
                      return_type="void")
    ts_result = AnalysisResult(classes=[cls], methods=[meth], variables=[],
                               file_path="A.java")

    # 1. ingest
    with patch("pipeline.ingestion_pipeline.TreeSitterAnalyzer") as TS:
        TS.return_value.analyze_directory.return_value = [ts_result]
        cfg = IngestionConfig(out_dir=str(tmp_path), java_source_dir="/src")
        summary = IngestionPipeline(cfg).run()

    assert summary == {
        "classes": 1, "methods": 1, "variables": 0,
        "tables": 0, "columns": 0, "documents": 0, "edges": 1,
    }

    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert set(manifest["files"]) == {
        "nodes_class.csv", "nodes_method.csv", "edges_DECLARES.csv",
    }

    # 2. load via mocked client
    client = MagicMock()
    loader = CsvLoader(client, batch_size=10)
    report = loader.load_all(tmp_path)

    assert report.nodes_loaded == {"Class": 1, "Method": 1}
    assert report.edges_loaded == {"DECLARES": 1}
    # Total auto-commit calls: 2 node files + 1 edge file = 3
    assert client.run_write_auto_commit.call_count == 3
    # Cypher contains IN TRANSACTIONS
    for c in client.run_write_auto_commit.call_args_list:
        assert "IN TRANSACTIONS OF 10 ROWS" in c.args[0]

    # 3. embed (mocked: client returns the two nodes; embedder returns vectors)
    embed_client = MagicMock()
    embed_client.run_query.side_effect = [
        [{"id": "com.example.A#m()", "props": {"name": "m", "signature": "m():void"}}],
        [],  # next fetch is empty
    ]
    embedder = MagicMock()
    embedder.embed_batch.return_value = [[0.1, 0.2, 0.3]]
    embed_report = EmbedPipeline(
        embed_client, embedder, EmbedConfig(types=["Method"])
    ).run()
    assert embed_report.embedded == {"Method": 1}
