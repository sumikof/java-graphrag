"""Unit tests for pipeline.entrypoints_file."""

from pathlib import Path

import pytest

from pipeline.entrypoints_file import load_entrypoints_file


def test_reads_single_class(tmp_path: Path) -> None:
    f = tmp_path / "entrypoints.txt"
    f.write_text("com.example.BatchAMain\n", encoding="utf-8")
    assert load_entrypoints_file(f) == ["com.example.BatchAMain"]


def test_reads_multiple_classes_in_order(tmp_path: Path) -> None:
    f = tmp_path / "ep.txt"
    f.write_text(
        "com.example.A\n"
        "com.example.B\n"
        "com.example.C\n",
        encoding="utf-8",
    )
    assert load_entrypoints_file(f) == [
        "com.example.A",
        "com.example.B",
        "com.example.C",
    ]


def test_skips_blank_lines(tmp_path: Path) -> None:
    f = tmp_path / "ep.txt"
    f.write_text("com.A\n\n\ncom.B\n\n", encoding="utf-8")
    assert load_entrypoints_file(f) == ["com.A", "com.B"]


def test_skips_comment_lines(tmp_path: Path) -> None:
    f = tmp_path / "ep.txt"
    f.write_text(
        "# header comment\n"
        "com.A\n"
        "# mid comment\n"
        "com.B\n",
        encoding="utf-8",
    )
    assert load_entrypoints_file(f) == ["com.A", "com.B"]


def test_empty_file_returns_empty_list(tmp_path: Path) -> None:
    f = tmp_path / "ep.txt"
    f.write_text("", encoding="utf-8")
    assert load_entrypoints_file(f) == []


def test_only_comments_and_blanks_returns_empty(tmp_path: Path) -> None:
    f = tmp_path / "ep.txt"
    f.write_text("# a\n\n# b\n\n", encoding="utf-8")
    assert load_entrypoints_file(f) == []


def test_strips_whitespace_around_class_name(tmp_path: Path) -> None:
    f = tmp_path / "ep.txt"
    f.write_text("  com.example.A  \n\tcom.example.B\t\n", encoding="utf-8")
    assert load_entrypoints_file(f) == ["com.example.A", "com.example.B"]


def test_missing_file_raises_file_not_found(tmp_path: Path) -> None:
    missing = tmp_path / "nope.txt"
    with pytest.raises(FileNotFoundError):
        load_entrypoints_file(missing)


def test_accepts_path_object_and_string(tmp_path: Path) -> None:
    f = tmp_path / "ep.txt"
    f.write_text("com.A\n", encoding="utf-8")
    assert load_entrypoints_file(f) == ["com.A"]
    assert load_entrypoints_file(str(f)) == ["com.A"]


def test_utf8_comment_works(tmp_path: Path) -> None:
    f = tmp_path / "ep.txt"
    f.write_text(
        "# 日本語コメント\n"
        "com.example.A\n",
        encoding="utf-8",
    )
    assert load_entrypoints_file(f) == ["com.example.A"]
