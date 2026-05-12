"""CLI behavior tests for ingest / load / embed (3-stage flow)."""

import argparse
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from graphrag import build_parser, cmd_embed, cmd_ingest, cmd_load


@pytest.fixture
def parser() -> argparse.ArgumentParser:
    return build_parser()


# ---- ingest ----

def test_ingest_requires_out_dir(capsys):
    parser = build_parser()
    with pytest.raises(SystemExit):
        parser.parse_args(["ingest", "--java-src", "/x"])


def test_ingest_requires_at_least_one_input(tmp_path, capsys):
    parser = build_parser()
    args = parser.parse_args(["ingest", "--out", str(tmp_path)])
    with pytest.raises(SystemExit):
        cmd_ingest(args)
    err = capsys.readouterr().err
    assert "取り込む対象" in err


def test_ingest_invokes_pipeline_with_out_dir(tmp_path):
    parser = build_parser()
    args = parser.parse_args([
        "ingest", "--out", str(tmp_path), "--java-src", "/src",
    ])
    with patch("pipeline.ingestion_pipeline.IngestionPipeline") as Pipe:
        Pipe.return_value.run.return_value = {
            "classes": 1, "methods": 1, "variables": 0,
            "tables": 0, "columns": 0, "documents": 0, "edges": 1,
        }
        cmd_ingest(args)
    Pipe.assert_called_once()
    config = Pipe.call_args.args[0]
    assert config.out_dir == str(tmp_path)
    assert config.java_source_dir == "/src"


def test_ingest_no_neo4j_or_openai_clients_constructed(tmp_path):
    """ingest must run without Neo4j or OpenAI credentials."""
    parser = build_parser()
    args = parser.parse_args(["ingest", "--out", str(tmp_path), "--java-src", "/src"])
    with patch("pipeline.ingestion_pipeline.IngestionPipeline") as Pipe, \
         patch("graph.neo4j_client.Neo4jClient") as NEO, \
         patch("embedder.embedding_service.EmbeddingService") as EMB:
        Pipe.return_value.run.return_value = {
            "classes": 0, "methods": 0, "variables": 0,
            "tables": 0, "columns": 0, "documents": 0, "edges": 0,
        }
        cmd_ingest(args)
    NEO.assert_not_called()
    EMB.assert_not_called()


class TestIngestEntrypointOptions:
    def test_entrypoint_can_be_repeated(self, parser):
        args = parser.parse_args([
            "ingest",
            "--out", "/tmp/out",
            "--bytecode", "/cp",
            "--soot-jar", "/jar",
            "--entrypoint", "com.example.A",
            "--entrypoint", "com.example.B",
        ])
        assert args.entrypoints == ["com.example.A", "com.example.B"]

    def test_entrypoint_default_empty(self, parser):
        args = parser.parse_args(["ingest", "--out", "/tmp/out", "--bytecode", "/cp", "--soot-jar", "/j"])
        assert args.entrypoints == []

    def test_entrypoint_rejects_invalid_class_name(self, parser, capsys):
        with pytest.raises(SystemExit):
            parser.parse_args([
                "ingest",
                "--out", "/tmp/out",
                "--bytecode", "/cp",
                "--soot-jar", "/j",
                "--entrypoint", "not a class",
            ])
        err = capsys.readouterr().err
        assert "不正なクラス名形式" in err

    def test_entrypoint_accepts_inner_class(self, parser):
        args = parser.parse_args([
            "ingest",
            "--out", "/tmp/out",
            "--bytecode", "/cp",
            "--soot-jar", "/j",
            "--entrypoint", "com.example.Outer$Inner",
        ])
        assert args.entrypoints == ["com.example.Outer$Inner"]

    def test_entrypoints_file_validated_for_existence(self, parser, capsys, tmp_path):
        missing = tmp_path / "nope.txt"
        with pytest.raises(SystemExit):
            parser.parse_args([
                "ingest",
                "--out", "/tmp/out",
                "--bytecode", "/cp",
                "--soot-jar", "/j",
                "--entrypoints-file", str(missing),
            ])
        err = capsys.readouterr().err
        assert "見つかりません" in err

    def test_entrypoints_file_returns_path_when_exists(self, parser, tmp_path):
        f = tmp_path / "ep.txt"
        f.write_text("com.example.A\n", encoding="utf-8")
        args = parser.parse_args([
            "ingest",
            "--out", "/tmp/out",
            "--bytecode", "/cp",
            "--soot-jar", "/j",
            "--entrypoints-file", str(f),
        ])
        assert args.entrypoints_file == str(f)


class TestCgAlgorithmOption:
    def test_default_is_cha(self, parser):
        args = parser.parse_args(["ingest", "--out", "/tmp/out", "--bytecode", "/cp", "--soot-jar", "/j"])
        assert args.cg_algorithm == "cha"

    def test_accepts_spark(self, parser):
        args = parser.parse_args([
            "ingest", "--out", "/tmp/out", "--bytecode", "/cp", "--soot-jar", "/j",
            "--cg-algorithm", "spark",
        ])
        assert args.cg_algorithm == "spark"

    def test_rejects_unknown_value(self, parser, capsys):
        with pytest.raises(SystemExit):
            parser.parse_args([
                "ingest", "--out", "/tmp/out", "--bytecode", "/cp", "--soot-jar", "/j",
                "--cg-algorithm", "bogus",
            ])


class TestEntrypointsUnion:
    """CLI → cmd_ingest の和集合・dedupe 動作 (cmd_ingest を直接呼ぶ形で検証)"""

    def test_entrypoints_union_with_file(self, parser, tmp_path, monkeypatch):
        from graphrag import cmd_ingest

        f = tmp_path / "ep.txt"
        f.write_text(
            "com.example.A\n"
            "com.example.B\n"
            "com.example.C\n",
            encoding="utf-8",
        )
        args = parser.parse_args([
            "ingest",
            "--out", str(tmp_path / "out"),
            "--bytecode", "/cp",
            "--soot-jar", "/j",
            "--entrypoint", "com.example.X",
            "--entrypoint", "com.example.B",   # ファイルと重複
            "--entrypoints-file", str(f),
        ])

        captured = {}

        class _FakeIngestionConfig:
            def __init__(self, **kwargs):
                captured.update(kwargs)
                self.out_dir = kwargs.get("out_dir")
                self.java_source_dir = kwargs.get("java_source_dir")

        captured_config = None

        class _FakeIngestionPipeline:
            def __init__(self, cfg):
                nonlocal captured_config
                captured_config = cfg

            def run(self):
                return {
                    "classes": 0, "methods": 0, "variables": 0,
                    "tables": 0, "columns": 0, "documents": 0, "edges": 0,
                }

        monkeypatch.setattr(
            "pipeline.ingestion_pipeline.IngestionConfig",
            _FakeIngestionConfig,
        )
        monkeypatch.setattr(
            "pipeline.ingestion_pipeline.IngestionPipeline",
            _FakeIngestionPipeline,
        )

        cmd_ingest(args)

        assert captured["entrypoints"] == [
            "com.example.X",
            "com.example.B",
            "com.example.A",
            "com.example.C",
        ]
        assert captured["cg_algorithm"] == "cha"

    def test_entrypoints_file_invalid_content_exits_with_error(
        self, parser, tmp_path, capsys
    ):
        from graphrag import cmd_ingest

        f = tmp_path / "ep.txt"
        f.write_text("com.example.A\nnot a class\n", encoding="utf-8")

        args = parser.parse_args([
            "ingest",
            "--out", str(tmp_path / "out"),
            "--bytecode", "/cp",
            "--soot-jar", "/j",
            "--entrypoints-file", str(f),
        ])

        with pytest.raises(SystemExit) as exc:
            cmd_ingest(args)
        assert exc.value.code == 1
        err = capsys.readouterr().err
        assert "不正なクラス名" in err


# ---- load ----

def test_load_calls_csv_loader_with_export_dir(tmp_path):
    parser = build_parser()
    args = parser.parse_args(["load", str(tmp_path), "--batch-size", "500"])

    fake_client = MagicMock()
    with patch("graph.neo4j_client.Neo4jClient") as NEO, \
         patch("graph.csv_loader.CsvLoader") as LOAD:
        NEO.return_value.__enter__.return_value = fake_client
        report = MagicMock()
        report.nodes_loaded = {"Class": 5}
        report.edges_loaded = {"DECLARES": 5}
        report.failed_batches = []
        LOAD.return_value.load_all.return_value = report
        cmd_load(args)

    LOAD.assert_called_once()
    # Check batch_size whether passed as kwarg or positional
    bs = LOAD.call_args.kwargs.get("batch_size")
    if bs is None and len(LOAD.call_args.args) > 1:
        bs = LOAD.call_args.args[1]
    assert bs == 500
    LOAD.return_value.load_all.assert_called_once()


# ---- embed ----

def test_embed_with_no_args_processes_all_types():
    parser = build_parser()
    args = parser.parse_args(["embed"])

    with patch("pipeline.embed_pipeline.EmbedPipeline") as EMP, \
         patch("graph.neo4j_client.Neo4jClient") as NEO, \
         patch("embedder.embedding_service.EmbeddingService") as EMB:
        EMP.return_value.run.return_value = MagicMock(
            embedded={"Method": 10}, failed={},
        )
        cmd_embed(args)

    cfg = EMP.call_args.args[2]
    assert cfg.types is None
    assert cfg.reembed is False


def test_embed_with_types_and_reembed():
    parser = build_parser()
    args = parser.parse_args(["embed", "--types", "Method", "Column", "--reembed"])

    with patch("pipeline.embed_pipeline.EmbedPipeline") as EMP, \
         patch("graph.neo4j_client.Neo4jClient") as NEO, \
         patch("embedder.embedding_service.EmbeddingService") as EMB:
        EMP.return_value.run.return_value = MagicMock(embedded={}, failed={})
        cmd_embed(args)

    cfg = EMP.call_args.args[2]
    assert cfg.types == ["Method", "Column"]
    assert cfg.reembed is True


class TestQueryTypes:
    def test_query_accepts_table_type(self, parser):
        args = parser.parse_args(["query", "店", "--types", "Table"])
        assert args.types == ["Table"]

    def test_query_accepts_multiple_types_including_table(self, parser):
        args = parser.parse_args(
            ["query", "店", "--types", "Method", "Table", "Column"]
        )
        assert args.types == ["Method", "Table", "Column"]


class TestQuerySimilarTo:
    def test_parser_accepts_similar_to(self, parser):
        args = parser.parse_args(["query", "--similar-to", "SHOP_MST"])
        assert args.similar_to == "SHOP_MST"
        assert args.question is None

    def test_parser_allows_no_positional(self, parser):
        args = parser.parse_args(["query", "--similar-to", "X"])
        assert args.question is None

    def test_parser_still_accepts_plain_question(self, parser):
        args = parser.parse_args(["query", "認証処理の影響範囲"])
        assert args.question == "認証処理の影響範囲"
        assert args.similar_to is None

    def test_parser_accepts_question_and_similar_to_simultaneously(self, parser):
        """Parser-level: both allowed. cmd_query enforces exclusivity at runtime."""
        args = parser.parse_args(["query", "foo", "--similar-to", "X"])
        assert args.question == "foo"
        assert args.similar_to == "X"

    def test_cmd_query_errors_when_both_missing(self, parser, capsys):
        from graphrag import cmd_query
        args = parser.parse_args(["query"])
        with pytest.raises(SystemExit) as exc:
            cmd_query(args)
        assert exc.value.code == 1
        err = capsys.readouterr().err
        assert "question" in err and "similar-to" in err

    def test_cmd_query_errors_when_both_given(self, parser, capsys):
        from graphrag import cmd_query
        args = parser.parse_args(["query", "foo", "--similar-to", "X"])
        with pytest.raises(SystemExit) as exc:
            cmd_query(args)
        assert exc.value.code == 1
        err = capsys.readouterr().err
        assert "同時に指定" in err

    def test_cmd_query_routes_to_find_similar_nodes(self, parser, monkeypatch):
        from graphrag import cmd_query
        from unittest.mock import MagicMock

        fake_searcher = MagicMock()
        fake_searcher.find_similar_nodes.return_value = []
        fake_searcher.search = MagicMock()

        fake_traversal = MagicMock()
        fake_traversal.get_related_documents.return_value = []
        fake_traversal.get_related_tables.return_value = []

        fake_client = MagicMock()
        fake_client.__enter__ = MagicMock(return_value=fake_client)
        fake_client.__exit__ = MagicMock(return_value=False)

        monkeypatch.setattr("graph.neo4j_client.Neo4jClient",
                            lambda *a, **k: fake_client)
        monkeypatch.setattr("query_engine.semantic_search.SemanticSearch",
                            lambda *a, **k: fake_searcher)
        monkeypatch.setattr("query_engine.graph_traversal.GraphTraversal",
                            lambda *a, **k: fake_traversal)
        monkeypatch.setattr("embedder.embedding_service.OpenAI",
                            lambda *a, **k: MagicMock())

        args = parser.parse_args([
            "query", "--similar-to", "SHOP_MST", "--no-llm", "--top-k", "3",
        ])
        cmd_query(args)

        fake_searcher.find_similar_nodes.assert_called_once_with(
            "SHOP_MST", top_k=3,
        )
        fake_searcher.search.assert_not_called()

    def test_cmd_query_skips_llm_when_similar_to(self, parser, monkeypatch):
        from graphrag import cmd_query
        from unittest.mock import MagicMock

        fake_searcher = MagicMock()
        fake_searcher.find_similar_nodes.return_value = []

        fake_traversal = MagicMock()
        fake_traversal.get_related_documents.return_value = []
        fake_traversal.get_related_tables.return_value = []

        fake_client = MagicMock()
        fake_client.__enter__ = MagicMock(return_value=fake_client)
        fake_client.__exit__ = MagicMock(return_value=False)

        monkeypatch.setattr("graph.neo4j_client.Neo4jClient",
                            lambda *a, **k: fake_client)
        monkeypatch.setattr("query_engine.semantic_search.SemanticSearch",
                            lambda *a, **k: fake_searcher)
        monkeypatch.setattr("query_engine.graph_traversal.GraphTraversal",
                            lambda *a, **k: fake_traversal)
        monkeypatch.setattr("embedder.embedding_service.OpenAI",
                            lambda *a, **k: MagicMock())

        with monkeypatch.context() as m:
            mock_reporter_cls = MagicMock()
            m.setattr("query_engine.llm_reporter.LLMReporter", mock_reporter_cls)

            args = parser.parse_args([
                "query", "--similar-to", "SHOP_MST", "--top-k", "3",
            ])
            cmd_query(args)

        mock_reporter_cls.assert_not_called()

    def test_cmd_query_routes_to_search_for_question(self, parser, monkeypatch):
        from graphrag import cmd_query
        from unittest.mock import MagicMock

        fake_searcher = MagicMock()
        fake_searcher.search.return_value = []
        fake_searcher.find_similar_nodes = MagicMock()

        fake_traversal = MagicMock()
        fake_traversal.get_related_documents.return_value = []
        fake_traversal.get_related_tables.return_value = []

        fake_client = MagicMock()
        fake_client.__enter__ = MagicMock(return_value=fake_client)
        fake_client.__exit__ = MagicMock(return_value=False)

        monkeypatch.setattr("graph.neo4j_client.Neo4jClient",
                            lambda *a, **k: fake_client)
        monkeypatch.setattr("query_engine.semantic_search.SemanticSearch",
                            lambda *a, **k: fake_searcher)
        monkeypatch.setattr("query_engine.graph_traversal.GraphTraversal",
                            lambda *a, **k: fake_traversal)
        monkeypatch.setattr("embedder.embedding_service.OpenAI",
                            lambda *a, **k: MagicMock())

        args = parser.parse_args(["query", "認証処理", "--no-llm"])
        cmd_query(args)

        fake_searcher.search.assert_called_once_with(
            "認証処理", node_types=None, top_k=10,
        )
        fake_searcher.find_similar_nodes.assert_not_called()

    def test_cmd_query_surfaces_value_error_from_find_similar(
        self, parser, monkeypatch, capsys,
    ):
        from graphrag import cmd_query
        from unittest.mock import MagicMock

        fake_searcher = MagicMock()
        fake_searcher.find_similar_nodes.side_effect = ValueError(
            "Node not found: MISSING"
        )

        fake_client = MagicMock()
        fake_client.__enter__ = MagicMock(return_value=fake_client)
        fake_client.__exit__ = MagicMock(return_value=False)

        monkeypatch.setattr("graph.neo4j_client.Neo4jClient",
                            lambda *a, **k: fake_client)
        monkeypatch.setattr("query_engine.semantic_search.SemanticSearch",
                            lambda *a, **k: fake_searcher)
        monkeypatch.setattr("embedder.embedding_service.OpenAI",
                            lambda *a, **k: MagicMock())

        args = parser.parse_args(["query", "--similar-to", "MISSING"])
        with pytest.raises(SystemExit) as exc:
            cmd_query(args)
        assert exc.value.code == 1
        err = capsys.readouterr().err
        assert "Node not found" in err or "MISSING" in err


def test_build_parser_has_analyze_init():
    import graphrag as g
    parser = g.build_parser()
    args = parser.parse_args(["analyze", "init"])
    assert args.command == "analyze"
    assert args.analyze_sub == "init"


def test_build_parser_has_analyze_run_status_report():
    import graphrag as g
    parser = g.build_parser()
    for sub in ("run", "status", "report"):
        args = parser.parse_args(["analyze", sub, "run_abc123"])
        assert args.command == "analyze"
        assert args.analyze_sub == sub
        assert args.run_id == "run_abc123"
