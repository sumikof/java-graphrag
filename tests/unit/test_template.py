from pathlib import Path

import pytest

from analysis.template import ReportTemplate


@pytest.fixture
def template_yaml(tmp_path):
    p = tmp_path / "tpl.yml"
    p.write_text(
        """template_version: 1
levels:
  L1:
    file: "L1-system-overview.md"
    sections:
      - code: L1-D-metrics
        title: "1-D. システム規模メトリクス"
  L4:
    file: "L2-{domain_slug}/L3-{feature_slug}/L4-{entrypoint_slug}.md"
    sections:
      - code: L4-04-call-sequence
        title: "4. 処理シーケンス"
appendices:
  - code: metrics
    file: "appendix/metrics.md"
""",
        encoding="utf-8",
    )
    return p


def test_load_template(template_yaml):
    tpl = ReportTemplate.load(template_yaml)
    assert tpl.version == 1
    assert tpl.section_codes("L1") == ["L1-D-metrics"]
    assert tpl.section_codes("L4") == ["L4-04-call-sequence"]


def test_section_title(template_yaml):
    tpl = ReportTemplate.load(template_yaml)
    assert tpl.section_title("L1-D-metrics") == "1-D. システム規模メトリクス"


def test_resolve_file_path_l4(template_yaml):
    tpl = ReportTemplate.load(template_yaml)
    path = tpl.resolve_file_path(
        "L4", domain_slug="order", feature_slug="OrderApi", entrypoint_slug="createOrder"
    )
    assert path == "L2-order/L3-OrderApi/L4-createOrder.md"


def test_appendix_listing(template_yaml):
    tpl = ReportTemplate.load(template_yaml)
    assert tpl.appendices == [{"code": "metrics", "file": "appendix/metrics.md"}]
