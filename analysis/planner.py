"""Build and order section work for an analysis run."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from analysis.models import (
    Level, Section, SectionStatus, TargetKind,
)
from analysis.store import AnalysisStore
from analysis.template import ReportTemplate


_LEVEL_PRIORITY = [Level.L4, Level.L3, Level.L2, Level.L1]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _target_kind_for_level(level: Level) -> TargetKind:
    return {
        Level.L1: TargetKind.SYSTEM,
        Level.L2: TargetKind.DOMAIN,
        Level.L3: TargetKind.FEATURE,
        Level.L4: TargetKind.ENTRYPOINT,
    }[level]


class Planner:
    def __init__(self, store: AnalysisStore, template: ReportTemplate) -> None:
        self._store = store
        self._template = template

    def seed_pending_sections(self, run_id: str) -> None:
        """For each (level, target, section_code) cross product, insert a pending section if missing."""
        targets_by_level = {
            Level.L1: [("SYSTEM",)],
            Level.L2: [(d.id,) for d in self._store.list_domains(run_id)],
            Level.L3: [(f.id,) for f in self._store.list_features(run_id)],
            Level.L4: [(e.id,) for e in self._store.list_entrypoints(run_id)],
        }
        for level in _LEVEL_PRIORITY:
            for code in self._template.section_codes(level.value):
                for (target_id,) in targets_by_level[level]:
                    target_kind = _target_kind_for_level(level)
                    existing = self._store.get_section(run_id, level, target_kind, target_id, code)
                    if existing:
                        continue
                    now = _now()
                    self._store.upsert_section(Section(
                        id=_new_id("sec"), run_id=run_id, level=level,
                        target_kind=target_kind, target_id=target_id,
                        section_code=code, status=SectionStatus.PENDING,
                        content_md=None, summary_md=None,
                        model=None, tokens_in=None, tokens_out=None,
                        error=None, created_at=now, updated_at=now,
                    ))

    def next_runnable(self, run_id: str) -> Section | None:
        """Pick the next pending/failed/invalidated section, lowest level first.
        Higher levels are blocked until all sections of lower levels are done.
        """
        for level in _LEVEL_PRIORITY:
            lower_levels_done = self._all_done_below(run_id, level)
            if not lower_levels_done:
                # Higher levels blocked: only return sections at current lowest level.
                pass
            candidates = self._store.list_sections(
                run_id,
                statuses=[SectionStatus.PENDING, SectionStatus.FAILED, SectionStatus.INVALIDATED],
                level=level,
            )
            if candidates:
                return candidates[0]
        return None

    def _all_done_below(self, run_id: str, level: Level) -> bool:
        """True when all sections at lower levels (priority-wise) are done/skipped."""
        idx = _LEVEL_PRIORITY.index(level)
        lower = _LEVEL_PRIORITY[:idx]
        for lvl in lower:
            unfinished = self._store.list_sections(
                run_id,
                statuses=[SectionStatus.PENDING, SectionStatus.IN_PROGRESS,
                          SectionStatus.FAILED, SectionStatus.INVALIDATED],
                level=lvl,
            )
            if unfinished:
                return False
        return True

    def progress(self, run_id: str) -> dict:
        all_sections = self._store.list_sections(run_id)
        counts = {s.value: 0 for s in SectionStatus}
        for sec in all_sections:
            counts[sec.status.value] += 1
        counts["total"] = len(all_sections)
        return counts
