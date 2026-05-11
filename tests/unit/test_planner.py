import pytest

from analysis.models import (
    Run, Domain, Feature, Entrypoint, EntrypointKind,
    Section, SectionStatus, Level, TargetKind,
)
from analysis.planner import Planner
from analysis.store import AnalysisStore
from analysis.template import ReportTemplate


@pytest.fixture
def store(tmp_path):
    s = AnalysisStore(tmp_path / "p.db")
    s.bootstrap_schema()
    return s


@pytest.fixture
def template(tmp_path):
    p = tmp_path / "tpl.yml"
    p.write_text(
        """template_version: 1
levels:
  L1:
    file: "L1.md"
    sections:
      - code: L1-D-metrics
        title: M
  L2:
    file: "L2-{domain_slug}/README.md"
    sections:
      - code: L2-3-domain-entrypoints
        title: E
  L3:
    file: "L2-{domain_slug}/L3-{feature_slug}/README.md"
    sections:
      - code: L3-2-feature-classes
        title: C
  L4:
    file: "L2-{domain_slug}/L3-{feature_slug}/L4-{entrypoint_slug}.md"
    sections:
      - code: L4-04-call-sequence
        title: S
""",
        encoding="utf-8",
    )
    return ReportTemplate.load(p)


def _seed(store):
    store.insert_run(Run("r1", "/p", "{}", "pending", None, None, "2026-05-11T00:00:00", None))
    store.insert_domain(Domain("d1", "r1", "order", "com.example.order"))
    store.insert_feature(Feature("f1", "r1", "d1", "OrderApi", "[]"))
    store.insert_entrypoint(Entrypoint(
        "ep1", "r1", "d1", "f1", EntrypointKind.HTTP_API,
        "com.example.order.OrderController.create(Order)",
        "method::com.example.order.OrderController.create(Order)",
    ))


def test_seed_pending_sections_creates_one_row_per_target(store, template):
    _seed(store)
    planner = Planner(store, template)
    planner.seed_pending_sections("r1")
    sections = store.list_sections("r1")
    codes = sorted((s.level.value, s.target_kind.value, s.target_id, s.section_code) for s in sections)
    assert codes == sorted([
        ("L1", "system", "SYSTEM", "L1-D-metrics"),
        ("L2", "domain", "d1", "L2-3-domain-entrypoints"),
        ("L3", "feature", "f1", "L3-2-feature-classes"),
        ("L4", "entrypoint", "ep1", "L4-04-call-sequence"),
    ])
    for s in sections:
        assert s.status == SectionStatus.PENDING


def test_next_runnable_returns_l4_first(store, template):
    _seed(store)
    planner = Planner(store, template)
    planner.seed_pending_sections("r1")
    nxt = planner.next_runnable("r1")
    assert nxt.level == Level.L4


def test_next_runnable_skips_blocked_higher_levels(store, template):
    _seed(store)
    planner = Planner(store, template)
    planner.seed_pending_sections("r1")
    # Mark only L4 done; planner should now return L3.
    l4 = [s for s in store.list_sections("r1") if s.level == Level.L4][0]
    l4.status = SectionStatus.DONE
    store.upsert_section(l4)
    nxt = planner.next_runnable("r1")
    assert nxt.level == Level.L3


def test_progress_counts(store, template):
    _seed(store)
    planner = Planner(store, template)
    planner.seed_pending_sections("r1")
    progress = planner.progress("r1")
    assert progress == {"pending": 4, "in_progress": 0, "done": 0, "failed": 0,
                        "skipped": 0, "invalidated": 0, "total": 4}
