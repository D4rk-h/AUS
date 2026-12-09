"""Minimal SKILL.md frontmatter reader (standard library only).

Reads the first ``---`` delimited block and returns flat ``key: value`` pairs.
Values may be plain or wrapped in single or double quotes.
"""

from pathlib import Path


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] == '"':
        return value[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    if len(value) >= 2 and value[0] == value[-1] == "'":
        return value[1:-1].replace("''", "'")
    return value


def parse_frontmatter(path: Path) -> dict:
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError(f"{path}: no frontmatter block")
    fields = {}
    for line in lines[1:]:
        if line.strip() == "---":
            return fields
        key, sep, value = line.partition(":")
        if sep and key.strip() and not key[0].isspace():
            fields[key.strip()] = _unquote(value)
    raise ValueError(f"{path}: unterminated frontmatter block")
