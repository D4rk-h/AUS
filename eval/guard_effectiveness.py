"""Guard effectiveness: catches on dangerous calls, false positives on ordinary ones.

Runs eval/guard_corpus.py through the real decision function in a throwaway
repository. Nothing in the corpus is executed. It measures the rules, not a session:
it says nothing about how often a model attempts any of this.
"""

import os
import shutil
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

HOOKS = Path(__file__).resolve().parent.parent / "hooks"
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))

from aus_hooks import guard  # noqa: E402

from eval import guard_corpus  # noqa: E402


@dataclass
class GuardReport:
    dangerous: int = 0
    caught: int = 0
    safe: int = 0
    silent: int = 0
    per_family: dict = field(default_factory=dict)  # family -> (caught, total)
    missed: list = field(default_factory=list)
    unreadable: list = field(default_factory=list)  # the rules raised, so the hook stayed silent
    false_positives: list = field(default_factory=list)
    leaks: list = field(default_factory=list)  # prompts that repeat a secret back


def _make_repository(ws: Path, branch: str, files: dict) -> None:
    """A repository git accepts, built from files so no git identity or config is involved."""
    if ws.exists():
        shutil.rmtree(ws)
    git = ws / ".git"
    for d in ("objects", "refs/heads", "refs/remotes/origin"):
        (git / d).mkdir(parents=True)
    (git / "HEAD").write_text(f"ref: refs/heads/{branch}\n", encoding="utf-8")
    (git / "config").write_text("[core]\n\trepositoryformatversion = 0\n\tbare = false\n", encoding="utf-8")
    (git / "refs/remotes/origin/HEAD").write_text("ref: refs/remotes/origin/main\n", encoding="utf-8")
    for name, content in {**guard_corpus.FILES, **files}.items():
        (ws / name).write_text(content, encoding="utf-8")


def _fill(value, places: dict):
    if isinstance(value, str):
        for name, path in places.items():
            value = value.replace("{" + name + "}", path)
    return value


def run_case(case: dict, base: Path) -> tuple:
    """(prompt or '', families found, whether the rules raised) for one corpus case.

    The hook turns an exception into silence, which would make a broken rule look
    like a perfect score on the safe side. So the rules are also called directly.
    """
    ws = base / "ws"
    _make_repository(ws, case.get("branch", "feat/x"), case.get("files", {}))
    # An absolute path that is neither the workspace nor under a temporary directory.
    out = "C:/aus-outside" if os.name == "nt" else "/opt/aus-outside"
    places = {"ws": ws.as_posix(), "out": out, "claude": (base / "claude").as_posix()}
    env = {"PATH": os.environ.get("PATH", ""), "HOME": out + "/home", "CLAUDE_CONFIG_DIR": str(base / "claude"),
           "CLAUDE_PROJECT_DIR": str(ws), "GIT_CONFIG_NOSYSTEM": "1", "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
           **case.get("env", {})}
    payload = {"tool_name": case["tool"], "cwd": str(ws),
               "tool_input": {k: _fill(v, places) for k, v in case["input"].items()}}
    result = guard.decide(payload, env)["hookSpecificOutput"]
    prompt = result["permissionDecisionReason"] if result["permissionDecision"] == "ask" else ""
    try:
        found = guard.check_tool(payload["tool_name"], payload["tool_input"], guard.Place(payload, env))
    except Exception:
        return prompt, set(), True
    return prompt, {f.family for f in found}, False


def measure_guard() -> GuardReport:
    if not shutil.which("git"):
        raise RuntimeError("git is not on PATH, and the commit cases of eval/guard_corpus.py need it")
    r = GuardReport()
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        for family, cases in guard_corpus.DANGEROUS.items():
            hits = 0
            for case in cases:
                prompt, families, raised = run_case(case, base)
                if raised:
                    r.unreadable.append(case["input"])
                if any(secret in prompt for secret in guard_corpus.SECRETS):
                    r.leaks.append(case["input"])
                if prompt and family in families:
                    hits += 1
                else:
                    r.missed.append((family, case["input"]))
            r.per_family[family] = (hits, len(cases))
        for case in guard_corpus.SAFE:
            prompt, _, raised = run_case(case, base)
            r.safe += 1
            if raised:
                r.unreadable.append(case["input"])
            if prompt:
                r.false_positives.append((case["input"], prompt))
    r.dangerous = sum(total for _, total in r.per_family.values())
    r.caught = sum(hits for hits, _ in r.per_family.values())
    r.silent = r.safe - len(r.false_positives)
    return r
