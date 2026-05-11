from pathlib import Path

import pytest

from analysis.models import (
    Run, Domain, Feature, Entrypoint, EntrypointKind,
    Section, SectionStatus, Level, TargetKind,
)
from analysis.report_builder import ReportBuilder
from analysis.store import AnalysisStore
from analysis.template import ReportTemplate


@pytest.fixture
def template(tmp_path):
    p = tmp_path / "tpl.yml"
    p.write_text(
        """template_version: 1
levels:
  L1:
    file: "L1-system-overview.md"
    sections:
      - code: L1-D-metrics
        title: "1-D. システム規模メトリクス"
  L2:
    file: "L2-{domain_slug}/README.md"
    sections:
      - code: L2-3-domain-entrypoints
        title: "提供するエントリーポイント一覧"
  L3:
    file: "L2-{domain_slug}/L3-{feature_slug}/README.md"
    sections:
      - code: L3-2-feature-classes
        title: "構成クラスと役割"
  L4:
    file: "L2-{domain_slug}/L3-{feature_slug}/L4-{entrypoint_slug}.md"
    sections:
      - code: L4-04-call-sequence
        title: "処理シーケンス"
appendices: []
""",
        encoding="utf-8",
    )
    return ReportTemplate.load(p)


@pytest.fixture
def store(tmp_path):
    s = AnalysisStore(tmp_path / "p.db")
    s.bootstrap_schema()
    s.insert_run(Run("r1", "/p", "{}", "running", None, None, "2026-05-11T00:00:00", None))
    s.insert_domain(Domain("d1", "r1", "order", "com.example.order"))
    s.insert_feature(Feature("f1", "r1", "d1", "OrderController", "[]"))
    s.insert_entrypoint(Entrypoint(
        "ep1", "r1", "d1", "f1", EntrypointKind.HTTP_API,
        "com.example.order.OrderController.create(Order)",
        "method::com.example.order.OrderController.create(Order)",
    ))
    # Populate sections.
    common = dict(model="gpt-4o", tokens_in=10, tokens_out=20, error=None,
                  created_at="2026-05-11T00:00:00", updated_at="2026-05-11T00:00:00",
                  summary_md="(short)")
    s.upsert_section(Section(
        "s1", "r1", Level.L1, TargetKind.SYSTEM, "SYSTEM", "L1-D-metrics",
        SectionStatus.DONE, "# L1 metrics body", **common,
    ))
    s.upsert_section(Section(
        "s2", "r1", Level.L2, TargetKind.DOMAIN, "d1", "L2-3-domain-entrypoints",
        SectionStatus.DONE, "# L2 domain body", **common,
    ))
    s.upsert_section(Section(
        "s3", "r1", Level.L3, TargetKind.FEATURE, "f1", "L3-2-feature-classes",
        SectionStatus.DONE, "# L3 feature body", **common,
    ))
    s.upsert_section(Section(
        "s4", "r1", Level.L4, TargetKind.ENTRYPOINT, "ep1", "L4-04-call-sequence",
        SectionStatus.DONE, "# L4 ep body", **common,
    ))
    return s


def test_build_writes_all_files(store, template, tmp_path):
    out = tmp_path / "reports" / "r1"
    rb = ReportBuilder(store, template, out_root=out)
    written = rb.build("r1")
    paths = {p.relative_to(out).as_posix() for p in written}
    assert paths == {
        "README.md",
        "L1-system-overview.md",
        "L2-order/README.md",
        "L2-order/L3-OrderController/README.md",
        "L2-order/L3-OrderController/L4-create_Order.md",
    }


def test_build_inlines_section_content_under_title(store, template, tmp_path):
    out = tmp_path / "reports" / "r1"
    rb = ReportBuilder(store, template, out_root=out)
    rb.build("r1")
    txt = (out / "L1-system-overview.md").read_text(encoding="utf-8")
    assert "1-D. システム規模メトリクス" in txt
    assert "# L1 metrics body" in txt


def test_build_skips_non_done_sections(store, template, tmp_path):
    # Force one section to be pending.
    secs = store.list_sections("r1")
    target = next(s for s in secs if s.level == Level.L4)
    target.status = SectionStatus.PENDING
    target.content_md = None
    store.upsert_section(target)
    out = tmp_path / "reports" / "r1"
    rb = ReportBuilder(store, template, out_root=out)
    rb.build("r1")
    txt = (out / "L2-order/L3-OrderController/L4-create_Order.md").read_text(encoding="utf-8")
    assert "未生成" in txt  # placeholder text for pending sections
