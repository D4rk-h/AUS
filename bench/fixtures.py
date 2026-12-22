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
STATUSES = ("building", "complete")   # meta.json "status"; absent means complete
_BUNDLE_HEADERS = (b"# v2 git bundle\n", b"# v3 git bundle\n")
_CLAUDE_MD = re.compile(r"(^|/)CLAUDE(\.local)?\.md$", re.IGNORECASE)
_SECTION = re.compile(r"^##\s+(.+?)\s*$")
_BULLET = re.compile(r"^\s*[-*]\s+`([^`]+)`")
_ANY_BULLET = re.compile(r"^\s*[-*]\s+")
_KEY_SECTIONS = ("files", "commands")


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
    for n, line in enumerate(_read_text(path).splitlines(), 1):
        m = _SECTION.match(line)
        if m:
            current = m.group(1).strip().lower()
            sections.setdefault(current, [])
            continue
        if current not in _KEY_SECTIONS or not _ANY_BULLET.match(line):
            continue
        b = _BULLET.match(line)
        if not b:
            # Dropping it would silently truncate the grader's answer key.
            raise ValueError(f"{path}:{n}: a `## {current.title()}` bullet must be a `backticked` "
                             f"entry: {line.strip()!r}")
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
    if meta.get("status", "complete") != "complete":
        raise ValueError(f"{path}: the fixture is still {meta.get('status')!r}; only a complete "
                         f"fixture can be loaded")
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


# ---------------------------------------------------------------- build evidence

def is_building(fixture: Path) -> bool:
    """True for a fixture between its work and brief phases (meta.json
    "status": "building"), which has no kb/ yet and is skipped, with a reason, by
    the order and audit checks. Raises if a fixture marked building already holds
    anything the brief session wrote, or its transcript: a finished fixture must not be able to dodge those
    checks by claiming to be unfinished."""
    path = Path(fixture) / "meta.json"
    try:
        meta = json.loads(_read_text(path))
    except json.JSONDecodeError as e:
        raise ValueError(f"{path} is not valid JSON: {e}") from e
    status = meta.get("status", "complete")
    if status not in STATUSES:
        raise ValueError(f"{path}: status must be one of {STATUSES}, got {status!r}")
    if status != "building":
        return False
    for name in ("kb", "checkpoint.md", "graphify-out", "build/brief-session.jsonl"):
        part = Path(fixture) / name
        if part.exists():
            raise ValueError(f"{path} says building, but the brief's output exists ({part}): "
                             f"a finished fixture cannot be marked building")
    return True


def _history(path: Path) -> list[tuple[str, int]]:
    """(sha, committer time) of every commit touching `path`, newest first."""
    path = Path(path)
    real = path.resolve()
    cwd = real if real.is_dir() else real.parent
    if not cwd.is_dir():
        raise ValueError(f"no such path: {path}")
    out = _git(["log", "--format=%H %ct", "--", str(real)], cwd=cwd)
    if out.returncode != 0:
        raise ValueError(f"git log failed for {path}: {out.stderr.strip()}")
    rows = [line.split() for line in out.stdout.splitlines() if line.strip()]
    if not rows:
        raise ValueError(f"no commit touches {path}: it is untracked")
    return [(sha, int(t)) for sha, t in rows]


def check_build_order(fixture: Path) -> None:
    """Raise unless the answer key was final before the brief writer's output existed.

    The bound is the LAST commit of expected.md against the FIRST commit of each
    thing the brief session wrote: kb/, checkpoint.md, and graphify-out/ when
    present. Comparing last against last would pass a kb written first and touched
    again after the answer key. Both time and ancestry are checked, because %ct is
    rewritten by a rebase and can be set by hand; ancestry cannot be faked without
    rewriting the history itself."""
    fixture = Path(fixture)
    key = fixture / "expected.md"
    key_sha, key_t = _history(key)[0]
    parts = [fixture / "kb", fixture / "checkpoint.md"]
    if (fixture / "graphify-out").exists():
        parts.append(fixture / "graphify-out")
    for part in parts:
        if not part.exists():
            raise ValueError(f"brief output missing: {part}")
        first_sha, first_t = _history(part)[-1]
        if not key_t < first_t:
            raise ValueError(f"{part} was first committed at {first_t}, not after {key}'s last "
                             f"commit at {key_t}: the brief may have been written knowing the answer")
        anc = _git(["merge-base", "--is-ancestor", key_sha, first_sha], cwd=fixture)
        if first_sha == key_sha or anc.returncode != 0:
            raise ValueError(f"{key}'s last commit {key_sha[:10]} is not a strict ancestor of "
                             f"{part}'s first commit {first_sha[:10]}")


_PATH_KEYS = ("file_path", "path", "notebook_path")
_DEVICES = ("/dev/null", "/dev/stdout", "/dev/stderr", "/dev/stdin")
_INSIDE = "\x00INSIDE\x00"
_STOP = r"[^\s\"'|;&<>)`]"
_WIN_ABS = re.compile(r"(?<![\w])[A-Za-z]:[\\/]" + _STOP + "*")
_POSIX_ABS = re.compile(r"(?:^|(?<=[\s\"'=(<>;|&`]))/[A-Za-z0-9._-]+(?:/" + _STOP + "*)?", re.M)
# A rooted path with no drive (\Windows\...): first segment of 2+ characters and a
# second backslash, so printf/regex escapes like "\n\n" or "\[" are not paths.
_ROOTED_BACKSLASH = re.compile(r"(?:^|(?<=[\s\"'=(<>;|&`]))\\[A-Za-z0-9._$-]{2,}(?:\\" + _STOP + "*)?",
                               re.M)
_TILDE = re.compile(r"(?<![\w])~(?=[\w/\\\s\"']|$)", re.M)
# Variables that hold a directory outside the project. $LOCALAPPDATA reaches this
# repository on the builder's machine; run_arm passes the full environment.
_DIR_VARS = r"(?:HOME|USERPROFILE|LOCALAPPDATA|APPDATA|TEMP|TMP|TMPDIR|OLDPWD|HOMEDRIVE|HOMEPATH|PROGRAMDATA|PUBLIC|CLAUDE_CONFIG_DIR)"
_ENV_DIR = re.compile(r"\$\{?" + _DIR_VARS + r"\b|%" + _DIR_VARS + r"%|\$env:" + _DIR_VARS + r"\b", re.I)
_PARENT = re.compile(r"(?<![\w.])\.\.(?=[/\\\s\"';&|)]|$)", re.M)
# `cd` with no argument goes home; `cd -` goes to $OLDPWD.
_CD_AWAY = re.compile(r"(?:^|(?<=[;&|(\n]))\s*cd(?:\s*(?=$|[;&|)\n])|\s+-(?=\s|$|[;&|)]))", re.M)
# Python asked for a directory the command line never names.
_PY_DIRS = re.compile(r"Path\.home|expanduser|expandvars|getcwd|os\.environ|os\.getenv")


def _mask_inside(text: str, inside: list[str]) -> str:
    """Replace each allowed root by a marker, but only where it is the whole path
    component: `<root>X` is a sibling directory, not the root."""
    for prefix in sorted(inside, key=len, reverse=True):
        for form in {prefix, prefix.replace("\\", "/")}:
            text = re.sub(re.escape(form) + r"(?=[\\/\s\"'|;&<>)`]|$)", _INSIDE, text, flags=re.I | re.M)
    return text


def _outside_in_shell(command: str) -> list[str]:
    found = []
    for pat in (_WIN_ABS, _POSIX_ABS, _ROOTED_BACKSLASH, _TILDE, _ENV_DIR, _PARENT, _PY_DIRS):
        found += [m.group(0) for m in pat.finditer(command)]
    found += [m.group(0).strip() or "cd" for m in _CD_AWAY.finditer(command)]
    return [f for f in found if f not in _DEVICES]


def _escapes(rel: str) -> bool:
    """Does a relative path climb above its starting directory? `**` may match no
    directory at all, so it does not count as depth."""
    depth = 0
    for seg in re.split(r"[\\/]+", rel):
        depth += -1 if seg == ".." else (0 if seg in ("", ".", "**") else 1)
        if depth < 0:
            return True
    return False


def _outside_as_path(value: str, inside: list[str]) -> list[str]:
    masked = _mask_inside(value, inside)
    if masked.startswith(_INSIDE):
        return [value] if _escapes(masked[len(_INSIDE):]) else []
    if any(value.lower().startswith(p.lower()) for p in inside):
        return [value]   # a sibling such as <root>X
    if (_WIN_ABS.match(masked) or masked.startswith(("/", "\\", "~", "$", "%"))
            or _ENV_DIR.search(masked)):
        return [value]
    return [value] if _escapes(masked) else []


def paths_outside(events: list[dict], inside: list[str]) -> list[str]:
    r"""A static tripwire: paths a session's tool inputs name outside the allowed roots.

    What it is for. The brief writer is a cooperative model following a protocol,
    not an adversary. This catches it wandering by accident: reading a file by an
    absolute path outside the project, climbing out with `..`, going home with
    `cd`, `cd -`, `~` or a directory variable, or asking Python for the home or
    working directory. It is NOT a sandbox and NOT the guarantee. The guarantee is
    that the answer key is absent from the workdir and that the session's complete
    transcript is committed in the fixture, so every tool call can be audited by
    anyone.

    What it cannot catch, by design: anything computed at run time and used
    later. A script Written and then executed, a value built with printf or brace
    expansion, a symlink made in one call and followed in the next, escaped or UNC
    spellings (`\/c/...`, `//host/c$/...`), drive-relative `C:x`. A static scan of
    tool inputs cannot see those; the committed transcript can.

    `inside` are the allowed roots as they appear in the transcript (absolute paths
    at build time; `<project>` and `<plugin>` in a stored, scrubbed one). Checked:
    the path arguments of file tools and Glob's pattern, normalised for `..` after
    an allowed root as well as on relative paths; and the whole Bash command line,
    heredoc bodies included. File CONTENT (Write's content, Edit's strings) is data,
    not an access, and is not scanned. It does not track `cd`, so `cd kb` then
    `../x` is a false alarm: that fails the build loudly for a person to read,
    never silently."""
    hits = []
    for e in events:
        if e.get("type") != "assistant":
            continue
        for block in (e.get("message") or {}).get("content") or []:
            if not isinstance(block, dict) or block.get("type") != "tool_use":
                continue
            name, inp = block.get("name"), block.get("input") or {}
            if name == "Bash":
                hits += _outside_in_shell(_mask_inside(str(inp.get("command", "")), inside))
                continue
            keys = list(_PATH_KEYS) + (["pattern"] if name == "Glob" else [])
            for key in keys:
                if isinstance(inp.get(key), str):
                    hits += _outside_as_path(inp[key], inside)
    return hits
