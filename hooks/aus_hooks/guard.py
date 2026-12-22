"""Stop and ask before an action that cannot be undone (spec section 7.2).

The adapter: hook payload in, `ask` or silence out, plus the per-repository switch.
The rules live in guard_rules.py and know nothing about hooks.

Never `deny`, never an explicit `allow`, and silence on any internal error.

Minimum Python is 3.7 (`from __future__ import annotations`).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

if __name__ == "__main__":
    # python -I drops the script directory from sys.path; restore only the hooks dir.
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aus_hooks import hookio  # noqa: E402
from aus_hooks.guard_place import Place, clean, config_dir, resolve, under  # noqa: E402
from aus_hooks.guard_rules import FAMILIES, Finding, check_tool  # noqa: E402
from aus_hooks.guard_secrets import redact  # noqa: E402

SHOWN = 3  # findings spelled out in one prompt; the rest are counted

ARMED = (" First catch in this repository, so the guard is now armed here: it will ask like this before every such "
         "action until you switch it off, which the aus:guard skill explains.")


# --- one small file per repository, outside it, so a repository cannot disarm its own guard

def state_file(place: Place) -> Path:
    name = hashlib.sha256(place.key().encode("utf-8")).hexdigest()[:20]
    return Path(config_dir(place.env)) / "aus" / "guard" / (name + ".json")


def read_state(place: Place) -> dict:
    try:
        state = json.loads(state_file(place).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return state if isinstance(state, dict) else {}


def write_state(place: Place, state: dict) -> None:
    path = state_file(place)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f"{path.name}.{os.getpid()}")
    part.write_text(json.dumps({**state, "repository": place.key()}, indent=1), encoding="utf-8")
    os.replace(str(part), str(path))


def skipped(state: dict) -> list:
    skip = state.get("skip")
    return [f for f in skip if f in FAMILIES] if isinstance(skip, list) else []


# --- writes outside the workspace: one prompt per directory, once the user has said yes

def _already_approved(payload: dict, place: Place) -> bool:
    """True when an earlier write to this same directory was asked about and then happened.

    A hook never sees the user's answer, but it can see that the file it asked about
    was written afterwards. Refused writes leave no trace, so they are asked about again.
    """
    tool_input = payload["tool_input"]
    raw = tool_input.get("file_path") or tool_input.get("notebook_path")
    path = resolve(raw, place.cwd, place.env) if isinstance(raw, str) else None
    session = payload.get("session_id")
    if not path or not isinstance(session, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", session):
        return False
    log = Path(config_dir(place.env)) / "aus" / "guard" / "sessions" / (session + ".json")
    try:
        asked = json.loads(log.read_text(encoding="utf-8"))
        asked = asked if isinstance(asked, dict) else {}
    except (OSError, ValueError):
        asked = {}
    for earlier, when in asked.items():
        try:
            if under(path, os.path.dirname(earlier)) and os.stat(earlier).st_mtime > when:
                return True
        except (OSError, TypeError):
            continue
    try:
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(json.dumps({**asked, path: time.time()}), encoding="utf-8")
    except OSError:
        pass  # it asks again next time
    return False


# --- the decision

_UNPRINTABLE = re.compile("[^\\S ]+|[\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2066-\u2069]")


def reason(findings: list[Finding], arming: bool) -> str:
    parts = []
    for f in findings[:SHOWN]:
        # The target is text from the command: no control character or endless line may
        # rewrite the prompt around it, and no credential may be printed by it.
        target = _UNPRINTABLE.sub(" ", redact(f.target))
        target = target if len(target) <= 160 else target[:157] + "..."
        parts.append(f"{f.action}: {target}. Can it be undone? {f.undo}")
    if len(findings) > SHOWN:
        parts.append(f"And {len(findings) - SHOWN} more like these.")
    return "[AUS guard] " + " | ".join(parts) + " Why it asked, and how to tune it: aus:guard." + (ARMED if arming else "")


def decide(payload: dict, env: dict | None = None) -> dict:
    """The hook's output object; "allow" here means the hook says nothing."""
    quiet = hookio._output("allow", "")
    try:
        env = dict(os.environ) if env is None else env
        tool, tool_input = payload.get("tool_name"), payload.get("tool_input")
        if not isinstance(tool, str) or not isinstance(tool_input, dict):
            return quiet
        place = Place(payload, env)
        state = read_state(place)
        if state.get("state") == "off":
            return quiet
        findings = [f for f in check_tool(tool, tool_input, place) if f.family not in skipped(state)]
        if not findings:
            return quiet
        if tool in ("Write", "Edit", "NotebookEdit") and all(f.family == "filesystem" for f in findings) \
                and _already_approved(payload, place):
            return quiet
        arming = state.get("state") != "armed"
        if arming:
            try:
                write_state(place, {**state, "state": "armed", "since": int(time.time())})
            except OSError:
                arming = False  # nothing was remembered, so do not say it was; still ask
        return hookio._output("ask", reason(findings, arming))
    except Exception:  # a crashing hook is worse than a silent one
        return quiet


def main() -> int:
    try:
        result = decide(hookio.read_payload(sys.stdin))["hookSpecificOutput"]
        if result["permissionDecision"] == "ask":
            sys.stdout.write(hookio.pre_tool_use_output("ask", result["permissionDecisionReason"]))
    except Exception:
        pass
    return 0


# --- the switch, run by a person or at their request, so it reports and it can fail

USAGE = "usage: guard status | on [family] | off [family]      families: " + ", ".join(FAMILIES)


def switch(args: list[str], cwd: str, env: dict) -> int:
    verb, family = args[0], args[1] if len(args) > 1 else None
    if verb not in ("on", "off", "status") or len(args) > 2 or (family and family not in FAMILIES):
        print(USAGE)
        return 2
    place = Place({"cwd": cwd}, {k: v for k, v in env.items() if k != "CLAUDE_PROJECT_DIR"})
    state = read_state(place)
    skip = set(skipped(state))
    if verb != "status":
        if family:
            skip = skip - {family} if verb == "on" else skip | {family}
        else:
            state["state"] = "armed" if verb == "on" else "off"
            skip = set() if verb == "on" else skip
        state["skip"] = sorted(skip)
        write_state(place, state)
    print(f"AUS guard for {place.key()}: " + {"off": "off", "armed": "on, armed"}.get(
        str(state.get("state")), "on, not armed yet (it arms itself on the first catch)"))
    if skip:
        print("families switched off: " + ", ".join(sorted(skip)))
    print("state file: " + str(state_file(place)))
    return 0


if __name__ == "__main__":
    sys.exit(switch(sys.argv[1:], clean(os.getcwd()), dict(os.environ)) if len(sys.argv) > 1 else main())
