"""Hook stdin/stdout plumbing. Standard library only."""

import json

DECISIONS = ("allow", "ask", "deny")


def read_payload(stream) -> dict:
    """Parse the hook payload; anything that is not a JSON object becomes {}."""
    try:
        data = json.loads(stream.read())
    except (ValueError, OSError):
        return {}
    return data if isinstance(data, dict) else {}


def pre_tool_use_output(decision: str, reason: str) -> str:
    if decision not in DECISIONS:
        raise ValueError(f"decision must be one of {DECISIONS}, got {decision!r}")
    return json.dumps(_output(decision, reason))


def _output(decision: str, reason: str) -> dict:
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": decision,
            "permissionDecisionReason": reason,
        }
    }
