"""Hook stdin/stdout plumbing. Standard library only.

Minimum Python is 3.7 (`from __future__ import annotations`).
"""

from __future__ import annotations

import json

DECISIONS = ("allow", "ask", "deny")


def read_payload(stream) -> dict:
    """Parse the hook payload; anything that is not a JSON object becomes {}."""
    try:
        # Claude Code sends UTF-8; a piped text stream would decode with the Windows
        # codepage and turn an accented path into mojibake.
        raw = stream.buffer.read().decode("utf-8") if hasattr(stream, "buffer") else stream.read()
        data = json.loads(raw)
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
