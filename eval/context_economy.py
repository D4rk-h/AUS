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
a brief or checkpoint that is not UTF-8 also raises, rather than counting as 0.
Also excluded from the with-knowledge-base side is Task 3's always-on skill-description
cost (a constant paid on both sides); omitting it flatters AUS slightly.
Non-UTF-8 notes under ``kb/`` are skipped and counted in ``with_kb_skipped``.

WITHOUT the knowledge base (``without_kb_chars``) counts exactly:
  * the whole of ``checkpoint.md`` when it exists in the project root, and nothing else; or
  * otherwise every tracked UTF-8 TEXT file (not only source code: lockfiles, JSON, docs,
    SVG and tracked generated output all count; nothing is classified as "source"),
    excluding the knowledge base's own top-level paths (``KB_PATHS``: ``kb/``,
    ``graphify-out/``, ``.kb-archive/`` and ``checkpoint.md``). Binary or non-UTF-8 files
    are skipped and counted in ``without_kb_skipped``. ``without_kb_top`` lists the five
    biggest contributors so a reader can see what dominates the number.
``without_kb_source`` records how the files were found:
  * ``"checkpoint"``: the checkpoint was used.
  * ``"git"``: ``git ls-files`` in a project that is the top level of a git repository.
  * ``"walk"``: directory walk; not a repository, or ``project`` is a subdirectory of a
    larger repository. The walk skips dot-directories, ``node_modules``, ``__pycache__``,
    ``venv``, ``dist``, ``build``, ``target``, ``out`` and ``coverage`` at any depth, and
    ``KB_PATHS`` at the top level only (the same depth the git listing excludes them at).
    It does not read ``.gitignore``, so it can overcount. Directories are visited once by
    resolved path, so a symlink pointing back at an ancestor ends that branch.
  * ``"walk-git-abandoned"``: git was present but timed out, could not run, or failed;
    the walk was used instead.
  * ``"walk-git-empty"``: git listed no tracked files (e.g. fresh repo), walk used.
  * ``"none"``: nothing found to read.
Using the checkpoint when present is conservative for AUS: it is a curated handover,
cheaper than rediscovering the work from source or from the chat.
``git`` is the only subprocess used: local, deterministic, no network, no model, with a
timeout and no stdin.

``ratio`` is ``with_kb_chars / without_kb_chars`` when both are non-zero and a
knowledge base is present, else ``None`` meaning "not comparable". 0.0 is never
returned: it would look like a perfect score. ``None`` arises for a bare project, a
project with no ``kb/`` (``kb_present`` False), an empty brief with no notes, and a
``kb/`` with nothing to compare against.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path

NOTES_OPENED = 3
TOP_CONTRIBUTORS = 5
GIT_TIMEOUT_SECONDS = 20
BRIEF = "00-brief.md"

# The knowledge base's own paths, excluded from the without-knowledge-base side
# because they are the thing being compared against, not ordinary project
# content. Matched at the TOP LEVEL of the project only: all four are
# project-root conventions of the knowledge-base skill, so a directory named
# `kb` deep inside somebody's source tree is their code and belongs in the
# baseline. ``_git_files`` and ``_walk_files`` both apply it that way.
#
# DUPLICATED LITERAL: the same set is `EXEMPT_PATHS` in hooks/aus_hooks/nudge.py.
# hooks/ is importable only through the hook wrapper's sys.path handling while
# this module must stay importable on its own, so neither can import the other
# without breaking a documented entry point. tests/test_nudge.py asserts the two
# agree.
KB_PATHS = {"kb", "graphify-out", ".kb-archive", "checkpoint.md"}

# Generated trees, skipped at ANY depth: node_modules and __pycache__ nest, so a
# top-level-only rule would overcount them by orders of magnitude.
_GENERATED_DIRS = {
    "node_modules", "__pycache__", "venv", "dist", "build", "target", "out", "coverage",
}


@dataclass
class CostReport:
    with_kb_chars: int
    without_kb_chars: int
    ratio: float | None  # None = not comparable; 0.0 is never returned
    without_kb_source: str = "none"
    kb_present: bool = False
    with_kb_skipped: int = 0
    without_kb_skipped: int = 0
    without_kb_top: list[tuple[str, int]] = field(default_factory=list)


def _chars(path: Path) -> int | None:
    """Characters in a UTF-8 text file; None if it is not decodable text."""
    try:
        return len(path.read_bytes().decode("utf-8"))
    except UnicodeDecodeError:
        return None


def _required_chars(path: Path) -> int:
    n = _chars(path)
    if n is None:
        raise ValueError(f"{path}: not valid UTF-8, cannot be measured")
    return n


def _with_kb(project: Path) -> tuple[int, bool, int]:
    kb = project / "kb"
    if not kb.is_dir():
        return 0, False, 0
    brief = kb / BRIEF
    if not brief.is_file():
        raise ValueError(f"{kb}: knowledge base has no {BRIEF}")
    sizes, skipped = [], 0
    for p in kb.rglob("*.md"):
        if not p.is_file() or p.name == BRIEF:
            continue
        n = _chars(p)
        if n is None:
            skipped += 1
        else:
            sizes.append(n)
    sizes.sort(reverse=True)
    return _required_chars(brief) + sum(sizes[:NOTES_OPENED]), True, skipped


def _git(project: Path, *args: str) -> tuple[str, str]:
    """Returns (status, stdout); status is ok | failed (nonzero exit) | abandoned."""
    try:
        r = subprocess.run(
            ["git", "-C", str(project), *args],
            capture_output=True, stdin=subprocess.DEVNULL, timeout=GIT_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError):
        return "abandoned", ""
    if r.returncode != 0:
        return "failed", ""
    return "ok", r.stdout.decode("utf-8", errors="replace")


def _git_files(project: Path) -> tuple[list[Path] | None, str]:
    """(tracked files, marker). Files is None when the walk must be used."""
    status, top = _git(project, "rev-parse", "--show-toplevel")
    if status == "abandoned":
        return None, "walk-git-abandoned"
    if status == "failed" or Path(top.strip()).resolve() != project.resolve():
        return None, "walk"
    status, listing = _git(project, "-c", "core.quotepath=off", "ls-files", "-z")
    if status != "ok":
        return None, "walk-git-abandoned"
    files = [project / n for n in listing.split("\0") if n and n.split("/")[0] not in KB_PATHS]
    if not files:
        return None, "walk-git-empty"
    return files, "git"


def _walk_files(project: Path) -> list[Path]:
    """Every file under ``project``, minus dot-directories and generated trees.

    Each directory is visited once, keyed by its resolved path, so a symlink that
    points back at an ancestor ends the branch instead of looping forever.
    """
    out: list[Path] = []
    seen = {project.resolve()}
    stack = [(project, True)]  # (directory, is the project's top level)
    while stack:
        directory, top = stack.pop()
        for p in sorted(directory.iterdir()):
            if p.is_dir():
                if p.name.startswith(".") or p.name in _GENERATED_DIRS:
                    continue
                if top and p.name in KB_PATHS:
                    continue
                real = p.resolve()
                if real in seen:
                    continue
                seen.add(real)
                stack.append((p, False))
            elif p.is_file():
                out.append(p)
    return out


def _without_kb(project: Path) -> tuple[int, str, int, list[tuple[str, int]]]:
    checkpoint = project / "checkpoint.md"
    if checkpoint.is_file():
        n = _required_chars(checkpoint)
        return n, "checkpoint", 0, [("checkpoint.md", n)]
    files, source = _git_files(project)
    if files is None:
        files = _walk_files(project)
    sizes, skipped = [], 0
    for p in files:
        if not p.is_file():
            continue
        n = _chars(p)
        if n is None:
            skipped += 1
        else:
            sizes.append((p.relative_to(project).as_posix(), n))
    total = sum(n for _, n in sizes)
    if total == 0 and source in ("git", "walk"):
        source = "none"
    sizes.sort(key=lambda t: (-t[1], t[0]))
    return total, source, skipped, sizes[:TOP_CONTRIBUTORS]


def cold_start_cost(project: Path) -> CostReport:
    project = Path(project)
    with_kb, kb_present, with_skipped = _with_kb(project)
    without_kb, source, without_skipped, top = _without_kb(project)
    ratio = with_kb / without_kb if (kb_present and with_kb and without_kb) else None
    return CostReport(with_kb, without_kb, ratio, source, kb_present,
                      with_skipped, without_skipped, top)
