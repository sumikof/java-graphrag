import json
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

from analysis import cli as analyze_cli
from analysis.models import Run, Section, Level, TargetKind, SectionStatus
from analysis.store import AnalysisStore


def test_init_creates_db_and_runs_prescan(tmp_path):
    fake_views = MagicMock()
    fake_views.count_node_labels.return_value = {"Class": 1}
    fake_views.list_packages.return_value = [{"package": "com.example.order", "class_count": 1}]
    fake_views.list_classes.return_value = [
        {"id": "class::com.example.order.OrderController", "name": "OrderController", "package": "com.example.order"},
    ]
    fake_views.list_soot_entrypoints.return_value = [
        {"id": "method::com.example.order.OrderController.create(Order)",
         "signature": "com.example.order.OrderController.create(Order)",
         "is_entrypoint": True},
    ]

    with patch("analysis.cli._build_views", return_value=fake_views), \
         patch("analysis.cli._project_root", return_value="/tmp/proj"):
        run_id = analyze_cli.cmd_init(
            db_dir=tmp_path,
            template_path=Path("config/report-template.yml"),
            scope={"domains": None},
        )
    assert run_id.startswith("run_")
    db_path = tmp_path / f"{run_id}.db"
    assert db_path.exists()
    store = AnalysisStore(db_path)
    assert store.list_domains(run_id)
    sections = store.list_sections(run_id)
    # Seeded sections from the default template (4 sample sections).
    codes = {s.section_code for s in sections}
    assert "L1-D-metrics" in codes
    assert "L4-04-call-sequence" in codes
    store.close()


def test_status_returns_progress_dict(tmp_path):
    fake_views = MagicMock()
    fake_views.count_node_labels.return_value = {}
    fake_views.list_packages.return_value = []
    fake_views.list_classes.return_value = []
    fake_views.list_soot_entrypoints.return_value = []
    with patch("analysis.cli._build_views", return_value=fake_views), \
         patch("analysis.cli._project_root", return_value="/tmp"):
        run_id = analyze_cli.cmd_init(
            db_dir=tmp_path,
            template_path=Path("config/report-template.yml"),
            scope={},
        )
    out = analyze_cli.cmd_status(db_dir=tmp_path, run_id=run_id)
    assert "pending" in out and "total" in out


def test_run_dumps_next_context_to_stdout(tmp_path, capsys):
    fake_views = MagicMock()
    fake_views.count_node_labels.return_value = {"Class": 1, "Method": 1}
    fake_views.list_packages.return_value = [{"package": "com.example.order", "class_count": 1}]
    fake_views.list_classes.return_value = [
        {"id": "class::com.example.order.OrderController", "name": "OrderController", "package": "com.example.order"},
    ]
    fake_views.list_soot_entrypoints.return_value = [
        {"id": "method::com.example.order.OrderController.create(Order)",
         "signature": "com.example.order.OrderController.create(Order)",
         "is_entrypoint": True},
    ]
    fake_views.get_call_chain.return_value = []
    with patch("analysis.cli._build_views", return_value=fake_views), \
         patch("analysis.cli._project_root", return_value="/tmp"):
        run_id = analyze_cli.cmd_init(
            db_dir=tmp_path,
            template_path=Path("config/report-template.yml"),
            scope={},
        )
        analyze_cli.cmd_dump_next_context(db_dir=tmp_path, run_id=run_id)
    out = capsys.readouterr().out
    payload = json.loads(out)
    # L4-04 should come first under bottom-up ordering.
    assert payload["section"]["section_code"] == "L4-04-call-sequence"
    assert "context" in payload


def test_record_section_writes_done_status(tmp_path):
    fake_views = MagicMock()
    fake_views.count_node_labels.return_value = {}
    fake_views.list_packages.return_value = [{"package": "com.example.order", "class_count": 1}]
    fake_views.list_classes.return_value = [
        {"id": "class::com.example.order.OrderController", "name": "OrderController", "package": "com.example.order"},
    ]
    fake_views.list_soot_entrypoints.return_value = [
        {"id": "method::com.example.order.OrderController.create(Order)",
         "signature": "com.example.order.OrderController.create(Order)",
         "is_entrypoint": True},
    ]
    with patch("analysis.cli._build_views", return_value=fake_views), \
         patch("analysis.cli._project_root", return_value="/tmp"):
        run_id = analyze_cli.cmd_init(
            db_dir=tmp_path,
            template_path=Path("config/report-template.yml"),
            scope={},
        )
    store = AnalysisStore(tmp_path / f"{run_id}.db")
    sec = next(s for s in store.list_sections(run_id) if s.section_code == "L4-04-call-sequence")
    store.close()

    analyze_cli.cmd_record_section(
        db_dir=tmp_path, run_id=run_id, section_id=sec.id,
        content_md="# done", summary_md="short",
        evidences=[{"source_type": "neo4j", "ref": "method::x", "excerpt": "x"}],
        model="gpt-4o", tokens_in=10, tokens_out=20,
    )
    store = AnalysisStore(tmp_path / f"{run_id}.db")
    refreshed = next(s for s in store.list_sections(run_id) if s.id == sec.id)
    assert refreshed.status.value == "done"
    assert refreshed.content_md == "# done"
    ev = store.list_evidence(sec.id)
    assert ev[0].source_type == "neo4j"
    store.close()


def test_get_section_by_id_returns_match(tmp_path):
    store = AnalysisStore(tmp_path / "f.db")
    store.bootstrap_schema()
    store.insert_run(Run("rX", "/p", "{}", "pending", None, None, "2026-05-11T00:00:00", None))
    store.upsert_section(Section(
        "sX", "rX", Level.L1, TargetKind.SYSTEM, "SYSTEM", "L1-D-metrics",
        SectionStatus.PENDING, None, None, None, None, None, None,
        "2026-05-11T00:00:00", "2026-05-11T00:00:00"))
    got = store.get_section_by_id("sX")
    assert got.id == "sX"
    assert store.get_section_by_id("missing") is None
    store.close()


def test_record_section_with_missing_id_closes_store(tmp_path):
    fake_views = MagicMock()
    fake_views.count_node_labels.return_value = {}
    fake_views.list_packages.return_value = []
    fake_views.list_classes.return_value = []
    fake_views.list_soot_entrypoints.return_value = []
    with patch("analysis.cli._build_views", return_value=fake_views), \
         patch("analysis.cli._project_root", return_value="/tmp"):
        run_id = analyze_cli.cmd_init(
            db_dir=tmp_path,
            template_path=Path("config/report-template.yml"),
            scope={},
        )
    with pytest.raises(ValueError):
        analyze_cli.cmd_record_section(
            db_dir=tmp_path, run_id=run_id, section_id="does-not-exist",
            content_md="x", summary_md="y", evidences=[],
        )
    # If the prior call leaked the handle, re-opening and writing must still succeed cleanly.
    store2 = AnalysisStore(tmp_path / f"{run_id}.db")
    _ = store2.list_sections(run_id)
    store2.close()
