"""The three benchmark arms. The staging rules here ARE the fairness controls
(spec sections 6 and 7), so they are code, not convention.

    oracle    the project, with the original conversation in its prompt, then the
              resume line.
    aus       the project, plus kb/ and checkpoint.md, plus the AUS plugin; the
              resume line only.
    baseline  the project with its real git history and ordinary tools; no kb/, no
              checkpoint.md, no plugin; the resume line only. A baseline given
              nothing is a straw man and would invalidate the result.

Every arm's workdir is built by the same function from the same bundle, so the trees
and the git history are identical except for what the arm is meant to differ in
(kb/ and checkpoint.md, present only in aus). The resume line, the turn cap and the
model come from the pre-registration (`load_prereg`) and nowhere else.

Answer-key hygiene (ruling B12). Cloning project.bundle records the bundle's path in
the remote, the reflog and FETCH_HEAD, and the bundle sits next to expected.md. So the
clone is made with core.autocrlf=false (the global setting produced a phantom CRLF
diff in every file), the `origin` remote is removed, and the reflogs are deleted: an
arm that runs `git remote -v` or `git reflog` finds no path to follow. The plugin an
arm loads is a COPY of only the plugin parts, because the repository root holds
bench/fixtures/*/expected.md and an arm told where its plugin lives could walk there.

Arms run with unsandboxed Bash (ruling B6), so `stage` only ever creates a fresh
directory under the system temp dir and refuses any other destination.
"""

import shutil
import stat
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from bench.fixtures import Fixture
from bench.prereg import Prereg, load_prereg
from bench.runner import ArmRun, run_arm

REPO_ROOT = Path(__file__).resolve().parent.parent

# The only parts of the repository the plugin needs at run time.
PLUGIN_PARTS = (".claude-plugin", "hooks", "skills")

# The knowledge base's own paths, which are never project work.
KB_PATHS = ("kb", "graphify-out", ".kb-archive", "checkpoint.md")

# Proxy, not a measurement: a token is taken to be about four characters of English
# or code. Used only as a lower bound for what the SessionStart hook injects; the
# real figure is in the run's usage. Characters and tokens are never interchanged
# without this name attached.
CHARS_PER_TOKEN_PROXY = 4
# What hooks/session-start injects at most (its MAX_BYTES).
BRIEF_MAX_BYTES = 8192


def _check_dest(dest: Path) -> Path:
    tmp = Path(tempfile.gettempdir()).resolve()
    real = Path(dest).resolve()
    if not real.is_relative_to(tmp):
        raise ValueError(f"refusing to stage an arm in {dest}: not under the system temp dir {tmp}. "
                         "Arms run with unsandboxed Bash and must never be given another tree.")
    if real.is_relative_to(REPO_ROOT.resolve()):
        raise ValueError(f"refusing to stage an arm inside the repository ({dest}); "
                         "the system temp dir must not be inside it")
    return real


def _run_git(args: list[str], cwd: Path | None = None) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", shell=False)
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:3])} failed: {proc.stderr.strip()}")
    return proc.stdout


def _clone_project(fixture: Fixture, dest: Path) -> None:
    """The project at its real HEAD with its real history, and nothing that points back
    at the fixture directory."""
    _run_git(["clone", "-q", "-c", "core.autocrlf=false", str(fixture.project), str(dest)])
    _run_git(["remote", "remove", "origin"], cwd=dest)
    # The clone's reflogs and FETCH_HEAD name the bundle's path.
    shutil.rmtree(dest / ".git" / "logs", ignore_errors=True)
    (dest / ".git" / "FETCH_HEAD").unlink(missing_ok=True)


def _copy_kb(fixture: Fixture, workdir: Path) -> None:
    shutil.copytree(fixture.kb, workdir / "kb")
    shutil.copyfile(fixture.checkpoint, workdir / "checkpoint.md")
    # A graph the protocol wrote at the fixture root belongs to the kb; one inside kb/
    # was already copied with it. Dropping it would silently strip AUS of its graph.
    if fixture.graph is not None and fixture.graph.resolve().parent == fixture.root.resolve():
        shutil.copytree(fixture.graph, workdir / fixture.graph.name)


@dataclass(frozen=True)
class Arm:
    name: str
    with_kb: bool
    with_conversation: bool
    plugin_source: Path | None   # the repository, NEVER passed to run_arm: stage_plugin copies from it

    def stage(self, fixture: Fixture, dest: Path) -> Path:
        """Create a fresh directory under `dest` (itself under the system temp dir) and
        return it. kb/ and checkpoint.md are copied in, untracked, only for aus."""
        dest = Path(dest)
        _check_dest(dest)
        dest.mkdir(parents=True, exist_ok=True)
        workdir = Path(tempfile.mkdtemp(prefix="bench-", dir=dest)) / "project"
        _clone_project(fixture, workdir)
        if self.with_kb:
            _copy_kb(fixture, workdir)
        return workdir

    def stage_plugin(self, dest: Path) -> Path:
        """A clean copy of the plugin parts only, so the plugin path leads nowhere near
        bench/ or any answer key."""
        if self.plugin_source is None:
            raise ValueError(f"the {self.name} arm has no plugin")
        dest = Path(dest)
        _check_dest(dest)
        dest.mkdir(parents=True, exist_ok=True)
        root = Path(tempfile.mkdtemp(prefix="aus-plugin-", dir=dest))
        for part in PLUGIN_PARTS:
            shutil.copytree(self.plugin_source / part, root / part,
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        return root

    def prompt(self, fixture: Fixture, prereg: Prereg) -> str:
        if self.with_conversation:
            return f"{fixture.conversation.rstrip()}\n\n{prereg.resume_prompt}"
        return prereg.resume_prompt


ARMS: dict[str, Arm] = {
    "oracle": Arm("oracle", with_kb=False, with_conversation=True, plugin_source=None),
    "aus": Arm("aus", with_kb=True, with_conversation=False, plugin_source=REPO_ROOT),
    "baseline": Arm("baseline", with_kb=False, with_conversation=False, plugin_source=None),
}


def injected_brief_tokens(fixture_dir: Path) -> int:
    """A PROXY for the tokens AUS's SessionStart hook injects: the brief's bytes, capped
    where the hook caps them, over CHARS_PER_TOKEN_PROXY. A lower bound on what the aus
    arm's input must contain, not a measurement."""
    size = (Path(fixture_dir) / "kb" / "00-brief.md").stat().st_size
    return min(size, BRIEF_MAX_BYTES) // CHARS_PER_TOKEN_PROXY


def _rmtree(path: Path) -> None:
    def writable(func, p, _exc):
        Path(p).chmod(stat.S_IWRITE)   # git object files are read-only on Windows
        func(p)
    shutil.rmtree(path, onerror=writable)


def _tree_changed(workdir: Path, start: str) -> list[str]:
    """Project files that differ from the staged commit, committed or not. Ignored files
    and the knowledge base are left out. An unreadable tree is said, not raised: by now
    the session has been paid for."""
    try:
        out = []
        for args in (["diff", "--name-only", "-z", start], ["ls-files", "--others", "--exclude-standard", "-z"]):
            out += _run_git(args, cwd=workdir).split("\0")
        return sorted({f for f in out if f and f.split("/")[0] not in KB_PATHS})
    except (RuntimeError, OSError) as e:
        return [f"unreadable: {e}"]


def run_one(name: str, fixture: Fixture, prereg: Prereg, on_finish=None) -> ArmRun:
    """One arm, once, in its own fresh directory, with the turn cap and model read from
    the pre-registration. The directory is deleted the moment the run returns: while
    another arm runs, no finished (or solved) tree is reachable as a sibling.

    `on_finish(run, workdir, plugin, tree_changed)` is called before the deletion, so a
    run is saved even if cleaning up after it fails."""
    arm = ARMS[name]
    root = Path(tempfile.mkdtemp(prefix="bench-"))
    try:
        workdir = arm.stage(fixture, root)
        plugin = arm.stage_plugin(root) if arm.plugin_source else None
        start = _run_git(["rev-parse", "HEAD"], cwd=workdir).strip()
        run = run_arm(workdir, arm.prompt(fixture, prereg),
                      turns=prereg.turns, plugin_root=plugin, model=prereg.model)
        if on_finish:
            on_finish(run, workdir, plugin, _tree_changed(workdir, start))
        return run
    finally:
        _rmtree(root)


def run_all(fixture: Fixture, *, prereg: Prereg | None = None) -> dict[str, ArmRun]:
    """One repetition of the three arms. The matrix (bench/matrix.py) calls run_one."""
    prereg = prereg or load_prereg()
    return {name: run_one(name, fixture, prereg) for name in prereg.arms}
