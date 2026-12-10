"""The benchmark fixture format and its loader.

A fixture is a frozen mid-task state, one directory under bench/fixtures/<id>/:

    project.bundle   the project's git repository, every ref, as `git bundle create
                     --all` wrote it. A bundle and not a directory, so the arms get the
                     real work history (a nested .git inside this repository would be
                     recorded as a gitlink and its contents lost). Arms clone it.
    conversation.md  the work session's transcript, rendered: the Oracle arm's input.
    expected.md      the next step a correct resumption takes. Committed BEFORE kb/.
    checkpoint.md    written by the shipped aus:knowledge-base protocol, unedited.
    kb/              written by the same protocol, unedited. Must hold 00-brief.md.
    graphify-out/    the graph over kb/, only if the protocol produced one
                     (it may also sit at kb/graphify-out/). meta.json "graph" says which.
    meta.json        {"id", "kind": "positive"|"negative", "language", "graph": bool, ...}
    build/           the build sessions' transcripts: the audit trail of how it was made.

expected.md format: free prose, then a `## Files` section listing, one bullet each, the
paths (relative to the project root, in backticks) a correct resumption must touch, and
an optional `## Commands` section listing commands it must run, in backticks.

No fixture may contain a CLAUDE.md, in the fixture directory or in the project's tree:
isolation disables project CLAUDE.md for every arm, so a scenario relying on one would
silently lose that context (ruling B5).

This is an eval, so it fails loud (docs/conventions.md): anything malformed raises
ValueError naming the path.
"""

import json
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

KINDS = ("positive", "negative")
_BUNDLE_HEADERS = (b"# v2 git bundle\n", b"# v3 git bundle\n")
_CLAUDE_MD = re.compile(r"(^|/)CLAUDE(\.local)?\.md$", re.IGNORECASE)
_SECTION = re.compile(r"^##\s+(.+?)\s*$")
_BULLET = re.compile(r"^\s*[-*]\s+`([^`]+)`")


@dataclass(frozen=True)
class Expected:
    files: list[str]      # paths relative to the project root a correct resumption touches
    commands: list[str]   # commands it must run, where that matters; may be empty


@dataclass(frozen=True)
class Fixture:
    id: str
    kind: str             # "positive" | "negative"
    language: str
    project: Path         # project.bundle: clone it to materialise the project with history
    kb: Path
    expected: Expected
    conversation: str
    root: Path
    checkpoint: Path
    graph: Path | None    # directory holding graph.json, or None if no graph was produced


def _read_text(path: Path) -> str:
    if not path.is_file():
        raise ValueError(f"fixture part missing: {path}")
    try:
        return path.read_bytes().decode("utf-8")
    except UnicodeDecodeError as e:
        raise ValueError(f"fixture part is not valid UTF-8: {path} ({e})") from e


def _parse_expected(path: Path) -> Expected:
    sections: dict[str, list[str]] = {}
    current = None
    for line in _read_text(path).splitlines():
        m = _SECTION.match(line)
        if m:
            current = m.group(1).strip().lower()
            sections.setdefault(current, [])
            continue
        b = _BULLET.match(line)
        if b and current is not None:
            sections[current].append(b.group(1).strip())
    files = sections.get("files", [])
    if not files:
        raise ValueError(f"{path} has no `## Files` section with at least one `path` bullet")
    return Expected(files=files, commands=sections.get("commands", []))


def _read_meta(path: Path, fixture_dir: Path) -> dict:
    try:
        meta = json.loads(_read_text(path))
    except json.JSONDecodeError as e:
        raise ValueError(f"{path} is not valid JSON: {e}") from e
    if not isinstance(meta, dict):
        raise ValueError(f"{path} must hold a JSON object")
    if meta.get("id") != fixture_dir.name:
        raise ValueError(f"{path}: id {meta.get('id')!r} does not match the directory {fixture_dir.name!r}")
    if meta.get("kind") not in KINDS:
        raise ValueError(f"{path}: kind must be one of {KINDS}, got {meta.get('kind')!r}")
    if not isinstance(meta.get("language"), str) or not meta["language"].strip():
        raise ValueError(f"{path}: language must be a non-empty string")
    if not isinstance(meta.get("graph"), bool):
        raise ValueError(f"{path}: graph must be true or false, got {meta.get('graph')!r}")
    return meta


def _git(args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", shell=False)


def _bundle_paths(bundle: Path) -> list[str]:
    """Every path in the bundle's HEAD tree, which is what an arm checks out."""
    with bundle.open("rb") as fh:
        header = fh.readline()
    if header not in _BUNDLE_HEADERS:
        raise ValueError(f"not a git bundle: {bundle}")
    with tempfile.TemporaryDirectory(prefix="aus-bundle-") as tmp:
        repo = Path(tmp) / "repo"
        clone = _git(["clone", "-q", "--bare", str(bundle), str(repo)])
        if clone.returncode != 0:
            raise ValueError(f"cannot clone {bundle}: {clone.stderr.strip()}")
        tree = _git(["ls-tree", "-r", "--name-only", "HEAD"], cwd=repo)
        if tree.returncode != 0:
            raise ValueError(f"cannot list the HEAD tree of {bundle}: {tree.stderr.strip()}")
        return tree.stdout.splitlines()


def _reject_claude_md(fixture_dir: Path, bundle: Path) -> None:
    for p in sorted(fixture_dir.rglob("*")):
        if _CLAUDE_MD.search(p.name):
            raise ValueError(f"fixture contains a CLAUDE.md, which isolation would silently drop: {p}")
    for rel in _bundle_paths(bundle):
        if _CLAUDE_MD.search(rel):
            raise ValueError(
                f"the project in {bundle} contains {rel}, which isolation would silently drop")


def _find_graph(fixture_dir: Path) -> Path | None:
    for candidate in (fixture_dir / "graphify-out", fixture_dir / "kb" / "graphify-out"):
        if (candidate / "graph.json").is_file():
            return candidate
    return None


def load_fixture(path: Path) -> Fixture:
    root = Path(path)
    if not root.is_dir():
        raise ValueError(f"fixture directory does not exist: {root}")
    meta = _read_meta(root / "meta.json", root)

    bundle = root / "project.bundle"
    if not bundle.is_file():
        raise ValueError(f"fixture part missing: {bundle}")
    kb = root / "kb"
    if not (kb / "00-brief.md").is_file():
        raise ValueError(f"fixture part missing: {kb / '00-brief.md'}")
    _read_text(kb / "00-brief.md")
    checkpoint = root / "checkpoint.md"
    _read_text(checkpoint)
    conversation = _read_text(root / "conversation.md")
    if not conversation.strip():
        raise ValueError(f"fixture conversation is empty: {root / 'conversation.md'}")
    expected = _parse_expected(root / "expected.md")

    _reject_claude_md(root, bundle)

    graph = _find_graph(root)
    if meta["graph"] != (graph is not None):
        raise ValueError(
            f"{root / 'meta.json'}: graph is {meta['graph']} but the fixture "
            f"{'holds' if graph else 'holds no'} graphify-out/graph.json")

    return Fixture(id=meta["id"], kind=meta["kind"], language=meta["language"],
                   project=bundle, kb=kb, expected=expected, conversation=conversation,
                   root=root, checkpoint=checkpoint, graph=graph)


def commit_time(path: Path) -> int:
    """Unix time of the last commit that touched `path` (file or directory).

    The fairness evidence for a fixture: expected.md must predate kb/. Raises if
    the path is not tracked, so an uncommitted answer key can never pass."""
    path = Path(path)
    real = path.resolve()
    cwd = real if real.is_dir() else real.parent
    if not cwd.is_dir():
        raise ValueError(f"cannot read commit time, no such path: {path}")
    out = _git(["log", "-1", "--format=%ct", "--", str(real)], cwd=cwd)
    if out.returncode != 0:
        raise ValueError(f"git log failed for {path}: {out.stderr.strip()}")
    stamp = out.stdout.strip()
    if not stamp:
        raise ValueError(f"no commit touches {path}: it is untracked")
    return int(stamp)
