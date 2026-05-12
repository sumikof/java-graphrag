import hashlib
from pathlib import Path

import pytest

from analysis.source_reader import SourceReader


@pytest.fixture
def tmp_file(tmp_path):
    p = tmp_path / "Foo.java"
    p.write_text("line1\nline2\nline3\nline4\nline5\n", encoding="utf-8")
    return p


def test_compute_sha256(tmp_file):
    sr = SourceReader()
    expected = hashlib.sha256(tmp_file.read_bytes()).hexdigest()
    assert sr.sha256(tmp_file) == expected


def test_read_excerpt_line_range(tmp_file):
    sr = SourceReader()
    text = sr.read_excerpt(tmp_file, line_start=2, line_end=4)
    assert text == "line2\nline3\nline4\n"


def test_read_excerpt_out_of_range_clamps(tmp_file):
    sr = SourceReader()
    text = sr.read_excerpt(tmp_file, line_start=4, line_end=100)
    assert text == "line4\nline5\n"


def test_read_excerpt_missing_file_returns_empty(tmp_path):
    sr = SourceReader()
    assert sr.read_excerpt(tmp_path / "nope.java", 1, 3) == ""
