"""SQLite-backed store for system-analysis runs."""

from __future__ import annotations

import sqlite3
from pathlib import Path


SCHEMA_PATH = Path(__file__).with_name("schema.sql")


class AnalysisStore:
    """Wraps a single SQLite database for one analysis run."""

    def __init__(self, db_path: Path | str) -> None:
        self._db_path = Path(db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self._db_path)
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.row_factory = sqlite3.Row

    def bootstrap_schema(self) -> None:
        """Apply schema.sql if tables are missing. Idempotent."""
        existing = {
            row[0]
            for row in self._conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        if "analysis_run" in existing:
            return
        sql = SCHEMA_PATH.read_text(encoding="utf-8")
        with self._conn:
            self._conn.executescript(sql)

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "AnalysisStore":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
