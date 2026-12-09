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
The with-knowledge-base figure excludes the text ``graphify query`` itself prints
(its answer prose, capped only by ``--budget``). That is real context a session
reads, so the exclusion understates the with-knowledge-base side, which flatters AUS.
A ``kb/`` directory without ``kb/00-brief.md`` is malformed and raises ``ValueError``;
only a project with no ``kb/`` at all reports ``with_kb_chars == 0``.

WITHOUT the knowledge base (``without_kb_chars``) counts exactly:
  * the whole of ``checkpoint.md`` when it exists in the project root, and nothing else; or
  * otherwise every tracked UTF-8 text source file, excluding ``kb/``, ``graphify-out/``
    and ``.kb-archive/``. When ``project`` is itself the top level of a git repository
    the files come from ``git ls-files`` (``without_kb_source == "git"``). Otherwise
    (not a repository, git missing, or ``project`` is a subdirectory of a larger repo)
    a directory walk is used (``without_kb_source == "walk"``), skipping dot-directories,
    ``node_modules``, ``__pycache__``, ``venv``, ``dist``, ``build``, ``target``, ``out``
    and ``coverage``; ``.gitignore`` is not read by the walk, so it can overcount.
Using the checkpoint when present is conservative for AUS: it is a curated handover,
cheaper than rediscovering the work from source or from the chat. When a checkpoint
exists ``without_kb_source`` is ``"checkpoint"``; with nothing to read it is ``"none"``.
``git`` is the only subprocess used: local, deterministic, no network, no model.

``ratio`` is ``with_kb_chars / without_kb_chars``, or 0.0 when ``without_kb_chars``
is 0 (a bare project has nothing to compare against).
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

NOTES_OPENED = 3
BRIEF = "00-brief.md"
_KB_DIRS = {"kb", "graphify-out", ".kb-archive"}
_SKIP_DIRS = _KB_DIRS | {
    "node_modules", "__pycache__", "venv", "dist", "build", "target", "out", "coverage",
}


@dataclass
class CostReport:
    with_kb_chars: int
    without_kb_chars: int
    ratio: float
    without_kb_source: str = "none"  # "checkpoint" | "git" | "walk" | "none"


def _chars(path: Path) -> int | None:
    """Characters in a UTF-8 text file; None if it is not decodable text."""
    try:
        return len(path.read_bytes().decode("utf-8"))
    except UnicodeDecodeError:
        return None


def _with_kb(project: Path) -> int:
    kb = project / "kb"
    if not kb.is_dir():
        return 0
    brief = kb / BRIEF
    if not brief.is_file():
        raise ValueError(f"{kb}: knowledge base has no {BRIEF}")
    notes = sorted(
        (n for p in kb.rglob("*.md") if p.is_file() and p.name != BRIEF
         for n in [_chars(p)] if n is not None),
        reverse=True,
    )
    return (_chars(brief) or 0) + sum(notes[:NOTES_OPENED])


def _git(project: Path, *args: str) -> str | None:
    try:
        r = subprocess.run(["git", "-C", str(project), *args], capture_output=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    return r.stdout.decode("utf-8", errors="replace")


def _git_files(project: Path) -> list[Path] | None:
    """Tracked files if project is the top level of a git repo, else None."""
    top = _git(project, "rev-parse", "--show-toplevel")
    if top is None or Path(top.strip()).resolve() != project.resolve():
        return None
    listing = _git(project, "-c", "core.quotepath=off", "ls-files", "-z")
    if listing is None:
        return None
    return [project / n for n in listing.split("\0") if n and n.split("/")[0] not in _KB_DIRS]


def _walk_files(project: Path) -> list[Path]:
    out, stack = [], [project]
    while stack:
        for p in stack.pop().iterdir():
            if p.is_dir():
                if not p.name.startswith(".") and p.name not in _SKIP_DIRS:
                    stack.append(p)
            elif p.is_file():
                out.append(p)
    return out


def _without_kb(project: Path) -> tuple[int, str]:
    checkpoint = project / "checkpoint.md"
    if checkpoint.is_file():
        return _chars(checkpoint) or 0, "checkpoint"
    files = _git_files(project)
    source = "git"
    if files is None:
        files, source = _walk_files(project), "walk"
    total = sum((_chars(p) or 0) for p in files if p.is_file())
    return total, source if total else "none"


def cold_start_cost(project: Path) -> CostReport:
    project = Path(project)
    with_kb = _with_kb(project)
    without_kb, source = _without_kb(project)
    ratio = with_kb / without_kb if without_kb else 0.0
    return CostReport(with_kb, without_kb, ratio, source)
