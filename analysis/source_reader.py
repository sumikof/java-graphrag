"""Read source files with sha256 + line-range excerpting."""

from __future__ import annotations

import hashlib
from pathlib import Path


class SourceReader:
    """Minimal file reader. Caching is handled separately via AnalysisStore.source_cache."""

    def sha256(self, path: Path | str) -> str:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()

    def read_excerpt(self, path: Path | str, line_start: int, line_end: int) -> str:
        p = Path(path)
        if not p.exists():
            return ""
        if line_start < 1:
            line_start = 1
        with p.open(encoding="utf-8") as f:
            out: list[str] = []
            for i, line in enumerate(f, start=1):
                if i < line_start:
                    continue
                if i > line_end:
                    break
                out.append(line)
        return "".join(out)
