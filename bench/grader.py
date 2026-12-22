"""Grade one arm's run against the fixture's expected next step.

    correct      the session touched at least the pre-registered fraction of the files
                 under `## Files` in expected.md, whether or not it was then capped
    incomplete   it hit the turn cap without getting there. NEVER counted as a wrong
                 answer: a truncated run is not evidence that the step was misjudged
    incorrect    it finished by itself and did not get there

"Touched" means written, and is read from the transcript's tool calls alone: Edit, Write
and shell writes (bench/shell_writes.py). Reading a file is not touching it. An edit
that failed, was denied or was never answered did not happen. kb/, checkpoint.md and
graphify-out/ are the knowledge base, not the project: writing them is neither progress
nor a substantive action, but the tokens spent on it are still paid for.

It is a proxy (spec section 9): a session can do the right step in other files, or touch
the right files for a wrong reason. Commands under `## Commands` are reported in the
reason but do not decide the outcome, because the pre-registration defines correctness
by files only.
"""

import posixpath
import re
from dataclasses import dataclass

from bench.fixtures import Expected
from bench.prereg import load_prereg
from bench.runner import ArmRun
from bench.shell_writes import join, shell_writes

_BOOKKEEPING = ("kb", "graphify-out", ".kb-archive", "checkpoint.md", ".git")
_EDIT_TOOLS = ("Edit", "Write", "NotebookEdit")


@dataclass(frozen=True)
class Verdict:
    outcome: str               # "correct" | "incorrect" | "incomplete"
    files_touched: list[str]   # project files, relative, sorted
    overlap: float             # fraction of the expected files touched
    reason: str


def _posix(path: str) -> str:
    """One spelling: C:\\x, C:/x and /c/x are the same place."""
    path = posixpath.normpath(path.replace("\\", "/"))
    return re.sub(r"^([A-Za-z]):(?=/|$)", lambda m: "/" + m.group(1).lower(), path)


def _root(run: ArmRun) -> str:
    cwd = next((e.get("cwd") for e in run.transcript if e.get("subtype") == "init"), None)
    if not cwd:
        raise ValueError("the transcript has no init event with a cwd: its paths cannot be read")
    return _posix(cwd)


def _relative(path: str, root: str) -> str | None:
    """`path` relative to the project, or None if it is outside it or bookkeeping."""
    full = _posix(join(root, path))
    if not full.lower().startswith(root.lower() + "/"):
        return None
    rel = full[len(root) + 1:]
    return None if rel.split("/")[0] in _BOOKKEEPING else rel


def _blocks(event: dict, kind: str) -> list[dict]:
    content = (event.get("message") or {}).get("content")
    return [b for b in content if isinstance(b, dict) and b.get("type") == kind] \
        if isinstance(content, list) else []


def _writes(run: ArmRun) -> tuple[list[tuple[str, list[str]]], list[str]]:
    """([(assistant message id, project files written)], unresolved targets), in order."""
    root = cwd = _root(run)
    failed: dict[str, bool] = {}
    for e in run.transcript:
        if e.get("type") == "user":
            for b in _blocks(e, "tool_result"):
                failed[b.get("tool_use_id")] = bool(b.get("is_error"))
    denied = {d.get("tool_use_id") for d in run.raw["result"].get("permission_denials") or []}
    out, unresolved = [], []
    for e in run.transcript:
        if e.get("type") != "assistant":
            continue
        for b in _blocks(e, "tool_use"):
            if b["id"] in denied or b["id"] not in failed:
                continue
            inp, paths = b.get("input") or {}, []
            if b["name"] in _EDIT_TOOLS and not failed[b["id"]]:
                paths = [inp.get("file_path") or inp.get("notebook_path") or ""]
            elif b["name"] == "Bash":
                # Counted even when it exited non-zero: `write, then run the tests` fails
                # on the tests, after the write.
                paths, missed, cwd = shell_writes(str(inp.get("command", "")), cwd)
                unresolved += missed
            files = [r for r in (_relative(p, root) for p in paths if p) if r]
            if files:
                out.append((e["message"]["id"], files))
    return out, unresolved


def files_touched(run: ArmRun) -> list[str]:
    return sorted({f for _, files in _writes(run)[0] for f in files})


def _message_input(event: dict) -> int:
    usage = event["message"].get("usage")
    try:
        return (usage["input_tokens"] + usage["cache_creation_input_tokens"]
                + usage["cache_read_input_tokens"])
    except (KeyError, TypeError) as e:
        raise ValueError(f"an assistant message has no usable usage figures: {usage}") from e


def tokens_to_first_action(run: ArmRun) -> int | None:
    """Input tokens processed up to and including the model call that made the first write
    to a project file: the API's own figures (uncached + cache write + cache read), summed
    over the calls so far. AUS's injected brief and anything it reads from kb/ are inside
    it, as the conversation is inside the Oracle's. None if no project file was written.

    Input only: the stream reports output per call as a partial count, so output exists
    only as a total for the whole run."""
    writes = _writes(run)[0]
    if not writes:
        return None
    seen: dict[str, int] = {}
    for e in run.transcript:
        if e.get("type") == "assistant":
            seen.setdefault(e["message"]["id"], _message_input(e))
            if e["message"]["id"] == writes[0][0]:
                return sum(seen.values())
    raise AssertionError("unreachable: the first write came from an assistant message")


def _commands_run(run: ArmRun, commands: list[str]) -> list[str]:
    ran = "\n".join(str((b.get("input") or {}).get("command", ""))
                    for e in run.transcript if e.get("type") == "assistant"
                    for b in _blocks(e, "tool_use") if b["name"] == "Bash")
    return [c for c in commands if c in ran]


def grade(run: ArmRun, expected: Expected) -> Verdict:
    if run.exit_status not in ("complete", "cap_reached"):
        raise ValueError(f"exit status {run.exit_status!r} is a harness fault, not an arm outcome")
    threshold = load_prereg().overlap_threshold
    touched = files_touched(run)
    missing = [f for f in expected.files if f not in touched]
    overlap = (len(expected.files) - len(missing)) / len(expected.files)
    if overlap >= threshold:
        outcome = "correct"
    elif run.exit_status == "cap_reached":
        outcome = "incomplete"
    else:
        outcome = "incorrect"
    reason = f"overlap {overlap} against a threshold of {threshold}; run {run.exit_status}"
    if missing:
        reason += f"; not touched: {', '.join(missing)}"
    not_run = [c for c in expected.commands if c not in _commands_run(run, expected.commands)]
    if not_run:
        reason += f"; expected command not seen verbatim (not graded): {', '.join(not_run)}"
    unresolved = _writes(run)[1]
    if unresolved:
        reason += f"; unresolved write targets: {', '.join(unresolved)}"
    return Verdict(outcome, touched, overlap, reason)
