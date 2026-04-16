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
