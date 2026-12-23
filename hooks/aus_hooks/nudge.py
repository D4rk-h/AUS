"""Deny the first raw read of a session and point at `graphify query` instead.

Minimum Python is 3.7 (`from __future__ import annotations`).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

if __name__ == "__main__":
    # python -I drops the script directory from sys.path; restore only the hooks dir.
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aus_hooks import hookio, sessionstate  # noqa: E402

NUDGED_TOOLS = ("Read", "Glob", "Grep")

# The knowledge base's own paths, which the nudge must never redirect: the graph
# does not contain them (the brief is in .graphifyignore, checkpoint.md and
# .kb-archive/ are outside kb/ entirely), so denying a read of one points the
# model at an index that cannot answer it. These are top-level names in the
# project: directories and, for checkpoint.md, a file.
#
# DUPLICATED LITERAL: the same set is `KB_PATHS` in eval/context_economy.py.
# hooks/ is importable only through the hook wrapper's sys.path handling while
# eval/ must stay importable on its own, so neither can import the other without
# breaking a documented entry point. tests/test_nudge.py asserts the two agree.
EXEMPT_PATHS = ("kb", "graphify-out", ".kb-archive", "checkpoint.md")

GRAPH_REL = Path("graphify-out") / "graph.json"

# The reason is the only thing a user ever sees from this plugin, so it names the
# plugin that produced it and where the off-switch is written down. Spec §11.3
# made the same call for the guard layer: without the name, nothing tells the
# model or the user which thing to go and read.
REASON = (
    "[AUS] This project has a knowledge graph. Before reading raw files, run "
    '`graphify query "<your question>"` in the shell (add `--budget 1500` to cap the answer) '
    "and read only the files it points to. This is a one-time redirect: "
    "repeat your original Read/Glob/Grep afterwards if the graph did not answer it. "
    "To stop this happening at all, see \"The three hooks\" in AUS's docs/reference.md."
)


def _classify(raw: str, root: Path) -> str:
    """'exempt' (an EXEMPT_PATHS path), 'outside' (not under the project root) or 'inside'."""
    p = raw.replace("\\", "/")
    if os.path.isabs(p) or os.path.isabs(raw):
        full = os.path.normpath(raw)
        try:
            rel = os.path.relpath(full, str(root))
        except ValueError:  # different drive on Windows
            return "outside"
    else:
        rel = os.path.normpath(p)  # resolves "src/../kb" to "kb"
    rel = rel.replace("\\", "/")
    if os.path.normcase(rel) == "..":
        return "outside"
    parts = [s for s in rel.split("/") if s not in ("", ".")]
    if parts and parts[0] == "..":
        return "outside"
    if parts and parts[0].casefold() in EXEMPT_PATHS:
        return "exempt"
    return "inside"


# Which tool_input keys hold a path (or a path glob). Grep's `pattern` is a regex, not a path.
PATH_KEYS = {
    "Read": ("file_path",),
    "Glob": ("pattern", "path"),
    "Grep": ("path", "glob"),
}


def should_nudge(tool_name: str, tool_input: dict, graph_path: Path | None, already_fired: bool) -> bool:
    if already_fired or graph_path is None or tool_name not in NUDGED_TOOLS:
        return False
    if not isinstance(tool_input, dict):
        return False
    root = Path(graph_path).parent.parent
    for key in PATH_KEYS[tool_name]:
        value = tool_input.get(key)
        if isinstance(value, str) and value and _classify(value, root) != "inside":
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
        # Claim atomically BEFORE denying: only the one caller that wins the claim denies, so
        # parallel Reads cannot all fire. If state cannot be saved, OSError lands in the except
        # below and we allow, rather than repeating the nudge forever.
        if not sessionstate.mark_fired(session_id):
            return _allow()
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
