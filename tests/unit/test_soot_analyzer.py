"""Unit tests for SootAnalyzer."""

import json
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from analyzers.soot_analyzer import SootAnalyzer, SootAnalysisResult
from graph.models import GraphEdge


@pytest.fixture
def analyzer():
    return SootAnalyzer(soot_jar_path="/fake/soot.jar")


# ---------------------------------------------------------------------------
# _make_method_id
# ---------------------------------------------------------------------------

class TestMakeMethodId:
    def test_make_method_id_basic(self, analyzer):
        sig = "<com.example.UserService: User findById(Long)>"
        result = analyzer._make_method_id(sig)
        assert result == "com.example.UserService#findById(Long)"

    def test_make_method_id_void_return(self, analyzer):
        sig = "<com.example.Foo: void doSomething(String,int)>"
        result = analyzer._make_method_id(sig)
        assert result == "com.example.Foo#doSomething(String,int)"

    def test_make_method_id_no_params(self, analyzer):
        sig = "<com.example.Bar: String getName()>"
        result = analyzer._make_method_id(sig)
        assert result == "com.example.Bar#getName()"

    def test_make_method_id_without_angle_brackets(self, analyzer):
        sig = "com.example.Baz: void process(List)"
        result = analyzer._make_method_id(sig)
        assert result == "com.example.Baz#process(List)"

    def test_make_method_id_preserves_class(self, analyzer):
        sig = "<org.springframework.Service: void init()>"
        result = analyzer._make_method_id(sig)
        assert result.startswith("org.springframework.Service#")

    def test_make_method_id_multi_param(self, analyzer):
        sig = "<com.example.Repo: boolean save(Entity,boolean)>"
        result = analyzer._make_method_id(sig)
        assert result == "com.example.Repo#save(Entity,boolean)"


# ---------------------------------------------------------------------------
# parse_call_graph
# ---------------------------------------------------------------------------

class TestParseCallGraph:
    def test_parse_call_graph_two_edges(self, analyzer):
        data = [
            {
                "caller": "<com.example.A: void foo()>",
                "callee": "<com.example.B: void bar()>",
            },
            {
                "caller": "<com.example.B: void bar()>",
                "callee": "<com.example.C: String baz(int)>",
            },
        ]
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            json.dump(data, f)
            tmp_path = f.name

        try:
            result = analyzer.parse_call_graph(tmp_path)
            assert result.error is None
            assert len(result.edges) == 2
        finally:
            Path(tmp_path).unlink(missing_ok=True)

    def test_parse_call_graph_edge_types(self, analyzer):
        data = [
            {"caller": "<com.example.A: void foo()>", "callee": "<com.example.B: void bar()>"},
        ]
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            json.dump(data, f)
            tmp_path = f.name

        try:
            result = analyzer.parse_call_graph(tmp_path)
            assert all(e.type == "CALLS" for e in result.edges)
        finally:
            Path(tmp_path).unlink(missing_ok=True)

    def test_parse_call_graph_edge_ids(self, analyzer):
        data = [
            {"caller": "<com.example.A: void foo()>", "callee": "<com.example.B: void bar()>"},
        ]
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            json.dump(data, f)
            tmp_path = f.name

        try:
            result = analyzer.parse_call_graph(tmp_path)
            edge = result.edges[0]
            assert edge.source_id == "com.example.A#foo()"
            assert edge.target_id == "com.example.B#bar()"
        finally:
            Path(tmp_path).unlink(missing_ok=True)

    def test_parse_call_graph_empty(self, analyzer):
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            json.dump([], f)
            tmp_path = f.name

        try:
            result = analyzer.parse_call_graph(tmp_path)
            assert result.error is None
            assert len(result.edges) == 0
        finally:
            Path(tmp_path).unlink(missing_ok=True)

    def test_parse_call_graph_returns_graph_edges(self, analyzer):
        data = [
            {"caller": "<com.example.A: void foo()>", "callee": "<com.example.B: void bar()>"},
        ]
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            json.dump(data, f)
            tmp_path = f.name

        try:
            result = analyzer.parse_call_graph(tmp_path)
            for edge in result.edges:
                assert isinstance(edge, GraphEdge)
        finally:
            Path(tmp_path).unlink(missing_ok=True)

    def test_parse_call_graph_missing_file(self, analyzer):
        result = analyzer.parse_call_graph("/nonexistent/path/call_graph.json")
        assert result.error is not None
        assert len(result.edges) == 0


# ---------------------------------------------------------------------------
# analyze — missing JAR
# ---------------------------------------------------------------------------

class TestAnalyzeMissingJar:
    def test_analyze_missing_jar_returns_error(self):
        analyzer = SootAnalyzer(soot_jar_path="/nonexistent/soot.jar")
        result = analyzer.analyze("/some/classpath")
        assert result.error is not None
        assert isinstance(result.error, str)

    def test_analyze_missing_jar_does_not_raise(self):
        analyzer = SootAnalyzer(soot_jar_path="/nonexistent/soot.jar")
        # Should not raise any exception
        try:
            result = analyzer.analyze("/some/classpath")
        except Exception as e:
            pytest.fail(f"analyze() raised an exception: {e}")

    def test_analyze_missing_jar_returns_no_edges(self):
        analyzer = SootAnalyzer(soot_jar_path="/nonexistent/soot.jar")
        result = analyzer.analyze("/some/classpath")
        assert len(result.edges) == 0


# ---------------------------------------------------------------------------
# analyze — subprocess error
# ---------------------------------------------------------------------------

class TestAnalyzeSubprocessError:
    def test_analyze_subprocess_error_returns_error(self, analyzer):
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = subprocess.CalledProcessError(1, "java", stderr="Soot failed")
            result = analyzer.analyze("/some/classpath")
        assert result.error is not None

    def test_analyze_subprocess_error_does_not_raise(self, analyzer):
        with patch("subprocess.run") as mock_run:
            mock_run.side_effect = subprocess.CalledProcessError(1, "java", stderr="Soot failed")
            try:
                result = analyzer.analyze("/some/classpath")
            except Exception as e:
                pytest.fail(f"analyze() raised an exception: {e}")


# ---------------------------------------------------------------------------
# analyze — success (mocked subprocess)
# ---------------------------------------------------------------------------

class TestAnalyzeSuccess:
    def test_analyze_success_returns_edges(self, analyzer):
        call_data = [
            {"caller": "<com.A: void m()>", "callee": "<com.B: void n()>"},
        ]
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")
            # We need to write the JSON to the output file — intercept the call
            def fake_run(cmd, **kwargs):
                # Extract output file path from cmd args
                try:
                    out_idx = cmd.index("-output") + 1
                    out_path = cmd[out_idx]
                    with open(out_path, "w", encoding="utf-8") as f:
                        json.dump(call_data, f)
                except (ValueError, IndexError):
                    pass
                return MagicMock(returncode=0, stdout="", stderr="")

            mock_run.side_effect = fake_run
            result = analyzer.analyze("/some/classpath")

        assert result.error is None
        assert len(result.edges) == 1
        assert result.edges[0].type == "CALLS"

    def test_analyze_accepts_explicit_output_file(self, analyzer):
        call_data = [
            {"caller": "<com.A: void m()>", "callee": "<com.B: void n()>"},
        ]
        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
            tmp_path = f.name

        try:
            def fake_run(cmd, **kwargs):
                with open(tmp_path, "w", encoding="utf-8") as f:
                    json.dump(call_data, f)
                return MagicMock(returncode=0, stdout="", stderr="")

            with patch("subprocess.run", side_effect=fake_run):
                result = analyzer.analyze("/some/classpath", output_file=tmp_path)

            assert result.error is None
            assert len(result.edges) == 1
        finally:
            Path(tmp_path).unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# analyze — entrypoints and cg_algorithm (NEW)
# ---------------------------------------------------------------------------

class TestAnalyzeEntryPointsAndCgAlgorithm:
    def test_passes_single_entrypoint_to_command(self, analyzer):
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")
            analyzer.analyze("/cp", entrypoints=["com.example.A"])
        cmd = mock_run.call_args[0][0]
        assert "-entrypoint" in cmd
        assert cmd[cmd.index("-entrypoint") + 1] == "com.example.A"

    def test_passes_multiple_entrypoints_in_order(self, analyzer):
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")
            analyzer.analyze(
                "/cp", entrypoints=["com.A", "com.B", "com.C"],
            )
        cmd = mock_run.call_args[0][0]
        indices = [i for i, v in enumerate(cmd) if v == "-entrypoint"]
        assert len(indices) == 3
        assert [cmd[i + 1] for i in indices] == ["com.A", "com.B", "com.C"]

    def test_empty_entrypoints_omits_flag(self, analyzer):
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")
            analyzer.analyze("/cp", entrypoints=[])
        cmd = mock_run.call_args[0][0]
        assert "-entrypoint" not in cmd

    def test_none_entrypoints_omits_flag(self, analyzer):
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")
            analyzer.analyze("/cp", entrypoints=None)
        cmd = mock_run.call_args[0][0]
        assert "-entrypoint" not in cmd

    def test_default_cg_algorithm_is_cha(self, analyzer):
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")
            analyzer.analyze("/cp")
        cmd = mock_run.call_args[0][0]
        assert "-cg-algorithm" in cmd
        assert cmd[cmd.index("-cg-algorithm") + 1] == "cha"

    def test_cg_algorithm_spark_passed_through(self, analyzer):
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")
            analyzer.analyze("/cp", cg_algorithm="spark")
        cmd = mock_run.call_args[0][0]
        assert cmd[cmd.index("-cg-algorithm") + 1] == "spark"
