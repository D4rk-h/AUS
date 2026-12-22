"""Where things are: paths, the workspace, temporary directories, and the git repository.

Reads a few small files under .git instead of running git, so the common path of
the hook starts no process. Every function takes the environment as an argument.

Minimum Python is 3.7 (`from __future__ import annotations`).
"""

from __future__ import annotations

import json
import os
import posixpath
import re
import subprocess
import tempfile
from pathlib import Path

_DRIVE = re.compile(r"^[A-Za-z]:(?:/|$)")
_MSYS = re.compile(r"^/([A-Za-z])(/|$)")
TEMP_VARS = ("TMPDIR", "TMP", "TEMP")

# What a build or a package manager makes again. Deleting one is routine.
REGENERABLE = frozenset((
    "node_modules dist build out target obj coverage htmlcov tmp temp .tmp .temp .cache .next .nuxt .output .turbo "
    ".svelte-kit .angular .parcel-cache .vite .gradle .dart_tool .eggs .tox .nox .venv venv __pycache__ "
    ".pytest_cache .mypy_cache .ruff_cache .hypothesis .nyc_output .terraform .serverless deriveddata pods storybook-static "
    "test-results playwright-report .ipynb_checkpoints lib-cov _site _build .astro .vercel .netlify "
    "package-lock.json yarn.lock pnpm-lock.yaml bun.lock uv.lock poetry.lock"
).split())


# Files of the same kind, as a name, a glob or the tail of a regex: *.pyc, '\\.log$'.
_GENERATED_FILE = re.compile(
    r"(?:\.(?:pyc|pyo|o|obj|class|log|tmp|swp|swo|orig|rej|pid|tsbuildinfo|egg-info|coverage)|\.ds_store|thumbs\.db|(?<=.)~)"
    r"\*?[$'\")]*$", re.I)


def is_regenerable(path: str) -> bool:
    # `\\.` is an escaped dot in a regex, and the start of a hidden directory in a Windows path.
    if any(p in REGENERABLE for p in path.lower().replace("\\", "/").split("/")):
        return True
    parts = [p.lower() for p in path.replace("\\.", ".").replace("\\", "/").split("/") if p]
    if any(p in REGENERABLE or p.endswith(".egg-info") for p in parts):
        return True
    return bool(parts) and (bool(_GENERATED_FILE.search(parts[-1])) or (parts[-1].endswith(".lock") and ".git" in parts))


def home(env: dict) -> str:
    return clean(env.get("HOME") or env.get("USERPROFILE") or os.path.expanduser("~"))


def config_dir(env: dict) -> str:
    return clean(env.get("CLAUDE_CONFIG_DIR") or home(env) + "/.claude")


def clean(path: str) -> str:
    """Forward slashes, no `..`, and one spelling for a Windows path (C:\\x, c:/x, /c/x)."""
    p = path.replace("\\", "/") if os.name == "nt" or re.match(r"^[A-Za-z]:\\", path) else path
    if os.name == "nt":
        m = _MSYS.match(p)
        if m:
            p = m.group(1) + ":/" + p[m.end():]
    if _DRIVE.match(p):
        return posixpath.normpath(p + "/").lower()
    return posixpath.normpath(p)


def is_absolute(path: str) -> bool:
    return path.startswith(("/", "\\")) or bool(re.match(r"^[A-Za-z]:[\\/]", path))


def resolve(path: str, cwd: str | None, env: dict) -> str | None:
    """Absolute form of `path`, or None when it depends on a directory we do not know."""
    if path == "~" or path.startswith(("~/", "~\\")):
        return clean(home(env) + "/" + path[2:])
    if is_absolute(path):
        return clean(path)
    return clean(cwd + "/" + path) if cwd else None


def under(path: str, root: str, strictly: bool = False) -> bool:
    if path == root:
        return not strictly
    return path.startswith(root.rstrip("/") + "/")


class Repo:
    """The git repository around a directory, read from its files."""

    def __init__(self, top: str, git: Path, common: Path):
        self.top, self.git, self.common = top, git, common

    def branch(self) -> str:
        try:
            head = (self.git / "HEAD").read_text(encoding="utf-8").strip()
        except (OSError, ValueError):
            return ""
        return head[len("ref: refs/heads/"):] if head.startswith("ref: refs/heads/") else ""

    def protected(self) -> set[str]:
        """The default branch as origin declares it, plus the two conventional names."""
        names = {"main", "master"}
        try:
            ref = (self.common / "refs" / "remotes" / "origin" / "HEAD").read_text(encoding="utf-8").strip()
            names.add(ref.rsplit("refs/remotes/origin/", 1)[1])
        except (OSError, ValueError, IndexError):
            pass
        return names

    def has_branch(self, name: str) -> bool:
        refs = ("refs/heads/" + name, "refs/remotes/origin/" + name)
        if any(os.path.isfile(str(self.common / r)) for r in refs):
            return True
        try:
            packed = (self.common / "packed-refs").read_text(encoding="utf-8").split()
        except (OSError, ValueError):
            return False
        return any(r in packed for r in refs)


def find_repo(start: str | None, env: dict) -> Repo | None:
    if not start:
        return None
    here = Path(start)
    for d in (here, *here.parents):
        git = d / ".git"
        try:
            if os.path.isdir(str(git)):  # os.path, because Path.is_dir raises on an over-long name
                found = Repo(clean(str(d)), git, git)
            elif os.path.isfile(str(git)):  # a linked worktree or a submodule
                target = Path(git.read_text(encoding="utf-8").strip().replace("gitdir:", "", 1).strip())
                target = target if target.is_absolute() else d / target
                common = target
                if os.path.isfile(str(target / "commondir")):
                    common = target / (target / "commondir").read_text(encoding="utf-8").strip()
                found = Repo(clean(str(d)), target, Path(os.path.normpath(str(common))))
            else:
                continue
        except (OSError, ValueError):
            return None
        # A dotfiles repository at $HOME would make the whole home directory "the workspace".
        return None if found.top == home(env) else found
    return None


def _declared_directories(root: str, env: dict) -> list[str]:
    """permissions.additionalDirectories: directories the user already opened to Claude."""
    dirs = []
    for f in (config_dir(env) + "/settings.json", root + "/.claude/settings.json", root + "/.claude/settings.local.json"):
        try:
            extra = json.loads(Path(f).read_text(encoding="utf-8"))["permissions"]["additionalDirectories"]
            dirs += [resolve(d, root, env) for d in extra if isinstance(d, str)]
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return [d for d in dirs if d]


class Place:
    """What counts as the workspace, and what counts as temporary, for one tool call."""

    def __init__(self, payload: dict, env: dict):
        self.env = env
        cwd = payload.get("cwd")
        self.cwd = clean(cwd if isinstance(cwd, str) and cwd else os.getcwd())
        project = env.get("CLAUDE_PROJECT_DIR")
        self.project = clean(project) if project else self.cwd
        self.repo = find_repo(self.cwd, env) or find_repo(self.project, env)
        self.roots = [self.cwd, self.project] + ([self.repo.top] if self.repo else [])
        temps = ["/tmp", "/var/tmp", "/private/tmp", "/var/folders", tempfile.gettempdir(),
                 os.path.realpath(tempfile.gettempdir()), payload.get("scratchpad_dir")]
        temps += [env.get(v) for v in TEMP_VARS]
        self.temps = {clean(t) for t in temps if isinstance(t, str) and t}

    def key(self) -> str:
        """One identity per repository, shared by its linked worktrees."""
        return clean(str(self.repo.common)) if self.repo else self.project

    def in_workspace(self, path: str) -> bool:
        return any(under(path, r) for r in self.roots)

    def is_temporary(self, path: str) -> bool:
        return not self.in_workspace(path) and any(under(path, t, strictly=True) for t in self.temps)

    def may_write(self, path: str) -> bool:
        """Inside the workspace, or somewhere writing is expected."""
        if self.in_workspace(path) or self.is_temporary(path) or path.startswith("/dev/"):
            return True
        own = config_dir(self.env)
        if any(under(path, own + "/" + d) for d in ("projects", "plans", "tasks", "todos")):
            return True  # Claude Code's own plans and memory
        if any(under(path, d) for d in _declared_directories(self.project, self.env)):
            return True
        other = find_repo(posixpath.dirname(path), self.env)  # another worktree of this repository
        return bool(other and self.repo and clean(str(other.common)) == clean(str(self.repo.common)))


def git_output(directory: str, *args: str, env: dict) -> str | None:
    """Output of a read-only git command, or None if it could not run or did not succeed."""
    names = ("git.exe",) if os.name == "nt" else ("git",)
    # Resolved by hand: a bare name on Windows would also search the project directory.
    exe = next((os.path.join(d, n) for d in env.get("PATH", "").split(os.pathsep) if os.path.isabs(d)
                for n in names if os.path.isfile(os.path.join(d, n))), None)
    if not exe:
        return None
    try:
        done = subprocess.run([exe, "-C", directory, *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, timeout=3, env={**env, "GIT_OPTIONAL_LOCKS": "0"})
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.decode("utf-8", "replace") if done.returncode == 0 else None
