"""Cold-start cost: characters a resumed session reads with and without a knowledge base.

Static and deterministic: no model is invoked, nothing is run. Sizes are in
characters, not tokens (no tokenizer ships in the standard library), counted from
the decoded text of each file.

WITH the knowledge base (``with_kb_chars``) counts exactly:
  * ``kb/00-brief.md`` in full, and
  * the three LARGEST other ``*.md`` files anywhere under ``kb/``.
Picking the largest notes is the pessimistic case for the knowledge base: a real
start opens only the notes a query returns, usually fewer and smaller.
NOT counted: ``checkpoint.md`` (a normal start does not open it), the output of the
``graphify query`` calls, ``graphify-out/``, and any non-``.md`` file under ``kb/``.
The query output is real context a session reads and is not measured here, so this
side is understated by that amount.

WITHOUT the knowledge base (``without_kb_chars``) counts exactly:
  * the whole of ``checkpoint.md`` when it exists in the project root, and nothing else; or
  * otherwise every text source file under the project root, excluding ``kb/``,
    ``graphify-out/``, ``.kb-archive/``, dot-directories (``.git`` ...),
    ``node_modules``, ``__pycache__``, ``venv``, ``.venv`` and files that are not UTF-8 text.
Using the checkpoint when present is conservative for AUS: it is a curated handover,
cheaper than rediscovering the work from source or from the chat. "Tracked" is
approximated by this directory walk, because git is deliberately not invoked;
``.gitignore`` is not read.

``ratio`` is ``with_kb_chars / without_kb_chars``, or 0.0 when ``without_kb_chars``
is 0 (a bare project has nothing to compare against).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

NOTES_OPENED = 3
BRIEF = "00-brief.md"
_SKIP_DIRS = {"kb", "graphify-out", ".kb-archive", "node_modules", "__pycache__", "venv"}


@dataclass
class CostReport:
    with_kb_chars: int
    without_kb_chars: int
    ratio: float


def _chars(path: Path) -> int | None:
    """Characters in a UTF-8 text file; None if it is not decodable text."""
    try:
        return len(path.read_bytes().decode("utf-8"))
    except UnicodeDecodeError:
        return None


def _with_kb(project: Path) -> int:
    kb = project / "kb"
    brief = kb / BRIEF
    if not brief.is_file():
        return 0
    notes = sorted(
        (n for p in kb.rglob("*.md") if p.is_file() and p.name != BRIEF
         for n in [_chars(p)] if n is not None),
        reverse=True,
    )
    return (_chars(brief) or 0) + sum(notes[:NOTES_OPENED])


def _without_kb(project: Path) -> int:
    checkpoint = project / "checkpoint.md"
    if checkpoint.is_file():
        return _chars(checkpoint) or 0
    total = 0
    stack = [project]
    while stack:
        d = stack.pop()
        for p in d.iterdir():
            if p.is_dir():
                if not p.name.startswith(".") and p.name not in _SKIP_DIRS:
                    stack.append(p)
            elif p.is_file():
                total += _chars(p) or 0
    return total


def cold_start_cost(project: Path) -> CostReport:
    project = Path(project)
    with_kb = _with_kb(project)
    without_kb = _without_kb(project)
    ratio = with_kb / without_kb if without_kb else 0.0
    return CostReport(with_kb, without_kb, ratio)
