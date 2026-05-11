import sqlite3
from pathlib import Path

import pytest

from analysis.store import AnalysisStore


@pytest.fixture
def store(tmp_path):
    db = tmp_path / "run.db"
    s = AnalysisStore(db)
    s.bootstrap_schema()
    yield s
    s.close()


def test_bootstrap_creates_all_tables(store):
    rows = store._conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    ).fetchall()
    names = {r[0] for r in rows}
    assert names == {
        "analysis_run",
        "domain",
        "feature",
        "entrypoint",
        "section",
        "evidence",
        "source_cache",
        "llm_call",
        "report",
    }
