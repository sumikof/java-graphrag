"""Load report-template.yml and expose section ordering / file paths."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass
class ReportTemplate:
    version: int
    levels: dict
    appendices: list

    @classmethod
    def load(cls, path: Path | str) -> "ReportTemplate":
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        return cls(
            version=int(data.get("template_version", 1)),
            levels=data.get("levels", {}),
            appendices=data.get("appendices", []),
        )

    def section_codes(self, level: str) -> list[str]:
        return [s["code"] for s in self.levels.get(level, {}).get("sections", [])]

    def section_title(self, section_code: str) -> str:
        for lvl in self.levels.values():
            for s in lvl.get("sections", []):
                if s["code"] == section_code:
                    return s["title"]
        return section_code

    def resolve_file_path(self, level: str, **slugs) -> str:
        tpl = self.levels[level]["file"]
        return tpl.format(**slugs)
