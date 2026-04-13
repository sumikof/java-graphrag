"""Utility to load entrypoint class names from a text file."""
from pathlib import Path


def load_entrypoints_file(path: str | Path) -> list[str]:
    """Read an entrypoints file: 1 class per line, '#' comments, blank lines skipped.

    Returns the list of class names in file order. Raises FileNotFoundError if
    the file does not exist.
    """
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    result: list[str] = []
    for raw in lines:
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        result.append(stripped)
    return result
