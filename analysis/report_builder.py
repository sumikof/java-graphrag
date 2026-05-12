"""Assemble Markdown reports from completed sections."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

from analysis.models import Level, SectionStatus, TargetKind
from analysis.store import AnalysisStore
from analysis.template import ReportTemplate


def _slug(name: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_\-]+", "_", name)
    return s.strip("_")


def _entrypoint_slug(signature: str) -> str:
    """com.example.order.OrderController.create(Order) → create_Order"""
    paren = signature.find("(")
    head = signature[:paren] if paren > 0 else signature
    method = head.rsplit(".", 1)[-1]
    args = signature[paren + 1: signature.rfind(")")] if paren > 0 else ""
    args_slug = "_".join(_slug(a.strip().rsplit(".", 1)[-1]) for a in args.split(",") if a.strip())
    return f"{method}_{args_slug}" if args_slug else method


class ReportBuilder:
    def __init__(self, store: AnalysisStore, template: ReportTemplate, *, out_root: Path) -> None:
        self._store = store
        self._template = template
        self._out_root = Path(out_root)

    def build(self, run_id: str) -> list[Path]:
        self._out_root.mkdir(parents=True, exist_ok=True)
        written: list[Path] = []

        # L1
        written.append(self._render_l1(run_id))

        # L2 / L3 / L4
        domains = {d.id: d for d in self._store.list_domains(run_id)}
        features = {f.id: f for f in self._store.list_features(run_id)}
        entrypoints = self._store.list_entrypoints(run_id)
        for domain in domains.values():
            written.append(self._render_l2(run_id, domain))
            for feature in [f for f in features.values() if f.domain_id == domain.id]:
                written.append(self._render_l3(run_id, domain, feature))
                for ep in [e for e in entrypoints if e.feature_id == feature.id]:
                    written.append(self._render_l4(run_id, domain, feature, ep))

        # README index
        written.insert(0, self._render_index(run_id, written))
        return written

    def _write(self, rel_path: str, body: str) -> Path:
        target = self._out_root / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")
        return target

    def _section_body(self, run_id: str, level: Level, target_kind: TargetKind,
                      target_id: str, section_code: str) -> str:
        sec = self._store.get_section(run_id, level, target_kind, target_id, section_code)
        if sec is None or sec.status != SectionStatus.DONE or not sec.content_md:
            return f"_未生成 (status: {sec.status.value if sec else 'missing'})_"
        return sec.content_md

    def _render_l1(self, run_id: str) -> Path:
        rel = self._template.resolve_file_path("L1")
        chunks = [f"# L1: システム全体\n"]
        for code in self._template.section_codes("L1"):
            chunks.append(f"## {self._template.section_title(code)}\n")
            chunks.append(self._section_body(run_id, Level.L1, TargetKind.SYSTEM, "SYSTEM", code))
            chunks.append("")
        return self._write(rel, "\n".join(chunks))

    def _render_l2(self, run_id: str, domain) -> Path:
        rel = self._template.resolve_file_path("L2", domain_slug=_slug(domain.name))
        chunks = [f"# L2: {domain.name} ドメイン\n"]
        for code in self._template.section_codes("L2"):
            chunks.append(f"## {self._template.section_title(code)}\n")
            chunks.append(self._section_body(run_id, Level.L2, TargetKind.DOMAIN, domain.id, code))
            chunks.append("")
        return self._write(rel, "\n".join(chunks))

    def _render_l3(self, run_id: str, domain, feature) -> Path:
        rel = self._template.resolve_file_path(
            "L3", domain_slug=_slug(domain.name), feature_slug=_slug(feature.name),
        )
        chunks = [f"# L3: {feature.name}\n"]
        for code in self._template.section_codes("L3"):
            chunks.append(f"## {self._template.section_title(code)}\n")
            chunks.append(self._section_body(run_id, Level.L3, TargetKind.FEATURE, feature.id, code))
            chunks.append("")
        return self._write(rel, "\n".join(chunks))

    def _render_l4(self, run_id: str, domain, feature, ep) -> Path:
        rel = self._template.resolve_file_path(
            "L4",
            domain_slug=_slug(domain.name),
            feature_slug=_slug(feature.name),
            entrypoint_slug=_entrypoint_slug(ep.signature),
        )
        chunks = [f"# L4 詳細設計: {ep.signature}\n", f"- 種別: {ep.kind.value}\n"]
        for code in self._template.section_codes("L4"):
            chunks.append(f"## {self._template.section_title(code)}\n")
            chunks.append(self._section_body(run_id, Level.L4, TargetKind.ENTRYPOINT, ep.id, code))
            chunks.append("")
        return self._write(rel, "\n".join(chunks))

    def _render_index(self, run_id: str, written: list[Path]) -> Path:
        ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
        lines = [f"# 解析レポート — run `{run_id}`\n", f"_生成日時: {ts}_\n", "## 目次\n"]
        for p in written:
            rel = p.relative_to(self._out_root).as_posix()
            lines.append(f"- [{rel}]({rel})")
        return self._write("README.md", "\n".join(lines) + "\n")
