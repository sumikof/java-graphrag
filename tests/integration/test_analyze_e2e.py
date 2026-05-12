import json
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

from analysis import cli as analyze_cli
from analysis.store import AnalysisStore


@pytest.fixture
def fake_views():
    v = MagicMock()
    v.count_node_labels.return_value = {"Class": 2, "Method": 3}
    v.list_packages.return_value = [{"package": "com.example.order", "class_count": 2}]
    v.list_classes.return_value = [
        {"id": "class::com.example.order.OrderController", "name": "OrderController", "package": "com.example.order"},
        {"id": "class::com.example.order.OrderService", "name": "OrderService", "package": "com.example.order"},
    ]
    v.list_soot_entrypoints.return_value = [
        {"id": "method::com.example.order.OrderController.create(String)",
         "signature": "com.example.order.OrderController.create(String)",
         "is_entrypoint": True},
    ]
    v.get_call_chain.return_value = [
        {"chain": [
            "com.example.order.OrderController.create(String)",
            "com.example.order.OrderService.placeOrder(String)",
        ], "depth": 1},
    ]
    return v


def _process_all(db_dir, run_id, tmp_path):
    """Process each pending section: dump_next → simulate skill → record."""
    while True:
        # Run dump_next: prints JSON to stdout. We invoke programmatically.
        store = AnalysisStore(db_dir / f"{run_id}.db")
        from analysis.template import ReportTemplate
        template = ReportTemplate.load(Path("config/report-template.yml"))
        from analysis.planner import Planner
        planner = Planner(store, template)
        sec = planner.next_runnable(run_id)
        store.close()
        if sec is None:
            break
        # Simulate the runner skill: produce a trivial content/summary.
        analyze_cli.cmd_record_section(
            db_dir=db_dir, run_id=run_id, section_id=sec.id,
            content_md=f"## generated for {sec.section_code}\n\nfake body",
            summary_md=f"summary for {sec.section_code}",
            evidences=[{"source_type": "neo4j", "ref": "method::x", "excerpt": "x"}],
            model="fake", tokens_in=1, tokens_out=1,
        )


def test_e2e_init_run_record_report(tmp_path, fake_views):
    db_dir = tmp_path / "dbs"
    out_root = tmp_path / "reports"
    with patch("analysis.cli._build_views", return_value=fake_views), \
         patch("analysis.cli._project_root", return_value=str(tmp_path)):
        run_id = analyze_cli.cmd_init(
            db_dir=db_dir,
            template_path=Path("config/report-template.yml"),
            scope={},
        )
        _process_all(db_dir, run_id, tmp_path)
        readme = analyze_cli.cmd_report(
            db_dir=db_dir, run_id=run_id,
            template_path=Path("config/report-template.yml"),
            out_root=out_root,
        )

    assert readme.exists()
    assert (out_root / run_id / "L1-system-overview.md").exists()
    # Domain folder — name is now the full package prefix.
    l2 = (out_root / run_id / "L2-com_example_order" / "README.md")
    assert l2.exists()
    # Feature folder for one of the classes (OrderController or OrderService).
    feature_dirs = list((out_root / run_id / "L2-com_example_order").glob("L3-*"))
    assert feature_dirs
    # An entrypoint file inside one feature dir.
    ep_files = list((out_root / run_id).rglob("L4-create_String.md"))
    assert ep_files
    # The L4 file must contain the generated body.
    assert "generated for L4-04-call-sequence" in ep_files[0].read_text(encoding="utf-8")
