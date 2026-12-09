"""Minimal SKILL.md frontmatter reader (standard library only).

Reads the first ``---`` delimited block and returns flat ``key: value`` pairs.
Values may be plain or wrapped in single or double quotes. On the budgeted ``description`` field, block scalars (``>``, ``|``),
plain or quoted multi-line values, and duplicate keys raise ``ValueError`` rather than being misread.
"""

from pathlib import Path


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] == '"':
        return value[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    if len(value) >= 2 and value[0] == value[-1] == "'":
        return value[1:-1].replace("''", "'")
    return value


# Only the budgeted field can hide a bypass: a multi-line value is truncated to its
# first line, understating its length. Other keys (``metadata:`` blocks etc.) may
# carry indented children and are not checked. Evidence: across 1012 installed
# SKILL.md files, ``name`` and ``description`` are universal, ``metadata`` appears in
# 427 and ``tools`` in 31 (nested), and ``when_to_use`` as a key in none, so only
# ``description`` is budgeted.
BUDGETED_KEYS = ("description",)


def _closes_cleanly(raw: str) -> bool:
    """True if a value that opens with a quote also closes it, at the very end."""
    quote = raw[0]
    i = 1
    while i < len(raw):
        if quote == '"' and raw[i] == "\\":
            i += 2
            continue
        if raw[i] == quote:
            if quote == "'" and raw[i + 1 : i + 2] == "'":  # '' is an escaped quote
                i += 2
                continue
            return i == len(raw) - 1
        i += 1
    return False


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
            name = key.strip()
            raw = value.strip()
            # Every form below would be silently truncated to its first line,
            # which would let a long description evade the budget eval.
            following = next((n for n in lines[i + 1 :] if n.strip()), "")
            if following.strip() == "---":
                following = ""
            if name in BUDGETED_KEYS and (
                raw[:1] in (">", "|")
                or following[:1].isspace()
                or (raw[:1] in ('"', "'") and not _closes_cleanly(raw))
            ):
                raise ValueError(
                    f"{path}: field {name!r} spans multiple lines; "
                    "write it as a single-line scalar"
                )
            if name in BUDGETED_KEYS and name in fields:
                raise ValueError(f"{path}: field {name!r} is defined more than once")
            fields[name] = _unquote(value)
    raise ValueError(f"{path}: unterminated frontmatter block")
