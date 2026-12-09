"""Deny the first raw read of a session and point at `graphify query` instead."""

import os
import sys
from pathlib import Path, PurePosixPath

if __name__ == "__main__":
    # python -I drops the script directory from sys.path; restore only the hooks dir.
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aus_hooks import hookio, sessionstate  # noqa: E402

NUDGED_TOOLS = ("Read", "Glob", "Grep")
EXEMPT_DIRS = ("kb", "graphify-out")
GRAPH_REL = Path("graphify-out") / "graph.json"

REASON = (
    "This project has a knowledge graph. Before reading raw files, run "
    '`graphify query "<your question>"` in the shell (add `--budget 1500` to cap the answer) '
    "and read only the files it points to. This is a one-time redirect: "
    "repeat your original Read/Glob/Grep afterwards if the graph did not answer it."
)


def _is_exempt(raw: str, root: Path) -> bool:
    p = raw.replace("\\", "/")
    # A glob pattern or path rooted in an exempt directory.
    try:
        rel = Path(raw).resolve().relative_to(root.resolve()).as_posix() if os.path.isabs(raw) else p
    except (OSError, ValueError):
        rel = p
    parts = [s for s in PurePosixPath(rel).parts if s not in (".", "")]
    return bool(parts) and parts[0] in EXEMPT_DIRS


def should_nudge(tool_name: str, tool_input: dict, graph_path: Path | None, already_fired: bool) -> bool:
    if already_fired or graph_path is None or tool_name not in NUDGED_TOOLS:
        return False
    if not isinstance(tool_input, dict):
        return False
    root = graph_path.parent.parent
    for key in ("file_path", "path", "pattern"):
        value = tool_input.get(key)
        if isinstance(value, str) and value and _is_exempt(value, root):
            return False
    return True


def _find_graph(payload: dict) -> Path | None:
    cwd = payload.get("cwd")
    base = Path(cwd) if isinstance(cwd, str) and cwd else Path.cwd()
    graph = base / GRAPH_REL
    return graph if graph.is_file() else None


def _allow() -> dict:
    return hookio._output("allow", "")


def decide(payload: dict) -> dict:
    try:
        session_id = payload.get("session_id")
        tool_name = payload.get("tool_name")
        tool_input = payload.get("tool_input")
        if not isinstance(session_id, str) or not isinstance(tool_name, str) or not isinstance(tool_input, dict):
            return _allow()
        if not should_nudge(tool_name, tool_input, _find_graph(payload), sessionstate.has_fired(session_id)):
            return _allow()
        # Record first: if state cannot be saved the nudge would repeat forever, so allow instead.
        sessionstate.mark_fired(session_id)
        return hookio._output("deny", REASON)
    except Exception:  # a crashing hook is worse than a silent one
        return _allow()


def main() -> int:
    try:
        result = decide(hookio.read_payload(sys.stdin))["hookSpecificOutput"]
        # An explicit "allow" would bypass the user's permission prompts, so allow means silence.
        if result["permissionDecision"] == "deny":
            sys.stdout.write(hookio.pre_tool_use_output("deny", result["permissionDecisionReason"]))
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
