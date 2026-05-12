"""Unit tests for graphrag.py CLI argument parsing (ingest subcommand)."""

import argparse
from pathlib import Path

import pytest

from graphrag import build_parser


@pytest.fixture
def parser() -> argparse.ArgumentParser:
    return build_parser()


class TestIngestEntrypointOptions:
    def test_entrypoint_can_be_repeated(self, parser):
        args = parser.parse_args([
            "ingest",
            "--bytecode", "/cp",
            "--soot-jar", "/jar",
            "--entrypoint", "com.example.A",
            "--entrypoint", "com.example.B",
        ])
        assert args.entrypoints == ["com.example.A", "com.example.B"]

    def test_entrypoint_default_empty(self, parser):
        args = parser.parse_args(["ingest", "--bytecode", "/cp", "--soot-jar", "/j"])
        assert args.entrypoints == []

    def test_entrypoint_rejects_invalid_class_name(self, parser, capsys):
        with pytest.raises(SystemExit):
            parser.parse_args([
                "ingest",
                "--bytecode", "/cp",
                "--soot-jar", "/j",
                "--entrypoint", "not a class",
            ])
        err = capsys.readouterr().err
        assert "不正なクラス名形式" in err

    def test_entrypoint_accepts_inner_class(self, parser):
        args = parser.parse_args([
            "ingest",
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
            "--bytecode", "/cp",
            "--soot-jar", "/j",
            "--entrypoints-file", str(f),
        ])
        assert args.entrypoints_file == str(f)


class TestCgAlgorithmOption:
    def test_default_is_cha(self, parser):
        args = parser.parse_args(["ingest", "--bytecode", "/cp", "--soot-jar", "/j"])
        assert args.cg_algorithm == "cha"

    def test_accepts_spark(self, parser):
        args = parser.parse_args([
            "ingest", "--bytecode", "/cp", "--soot-jar", "/j",
            "--cg-algorithm", "spark",
        ])
        assert args.cg_algorithm == "spark"

    def test_rejects_unknown_value(self, parser, capsys):
        with pytest.raises(SystemExit):
            parser.parse_args([
                "ingest", "--bytecode", "/cp", "--soot-jar", "/j",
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

        # cmd_ingest の中で import されているシンボルを差し替え
        monkeypatch.setattr(
            "pipeline.ingestion_pipeline.IngestionConfig",
            _FakeIngestionConfig,
        )
        # IngestionPipeline 以降の処理は実行したくないので、早期脱出用の例外で止める
        monkeypatch.setattr(
            "graphrag.Neo4jClient",
            lambda *a, **k: (_ for _ in ()).throw(RuntimeError("stop here")),
            raising=False,
        )

        with pytest.raises(SystemExit):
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
            "--bytecode", "/cp",
            "--soot-jar", "/j",
            "--entrypoints-file", str(f),
        ])

        with pytest.raises(SystemExit) as exc:
            cmd_ingest(args)
        assert exc.value.code == 1
        err = capsys.readouterr().err
        assert "不正なクラス名" in err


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
