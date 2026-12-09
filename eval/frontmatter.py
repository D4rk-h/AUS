"""Minimal SKILL.md frontmatter reader (standard library only).

Reads the first ``---`` delimited block and returns flat ``key: value`` pairs.
Values may be plain or wrapped in single or double quotes. Block scalars
(``>``, ``|``) and multi-line values raise ``ValueError`` rather than being misread.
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
    for i, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            return fields
        key, sep, value = line.partition(":")
        if sep and key.strip() and not key[0].isspace():
            raw = value.strip()
            nxt = lines[i + 1] if i + 1 < len(lines) else ""
            if raw[:1] in (">", "|") or (not raw and nxt[:1].isspace() and nxt.strip()):
                # Block scalars / multi-line values would be silently truncated,
                # which would let a long description evade the budget eval.
                raise ValueError(
                    f"{path}: field {key.strip()!r} uses a multi-line value; "
                    "write it as a single-line scalar"
                )
            fields[key.strip()] = _unquote(value)
    raise ValueError(f"{path}: unterminated frontmatter block")
