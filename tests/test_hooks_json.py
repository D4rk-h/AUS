"""Guards hooks/hooks.json so a future edit cannot silently drop a registration."""

import json
import re

import pytest

from conftest import REPO_ROOT

HOOKS_JSON = REPO_ROOT / "hooks" / "hooks.json"


@pytest.fixture(scope="module")
def hooks():
    return json.loads(HOOKS_JSON.read_text(encoding="utf-8"))["hooks"]


@pytest.mark.parametrize("event", ["SessionStart", "PreToolUse"])
def test_event_is_registered_with_full_command_shape(hooks, event):
    entries = hooks[event]
    assert entries
    for entry in entries:
        for h in entry["hooks"]:
            for key in ("type", "command", "powershell", "shell"):
                assert key in h, f"{event} hook lacks {key}"


def test_session_start_matcher_is_unchanged(hooks):
    assert [e["matcher"] for e in hooks["SessionStart"]] == ["startup|clear|compact"]


def test_pre_tool_use_matcher_and_target(hooks):
    nudge, guard = hooks["PreToolUse"]
    assert nudge["matcher"] == "Read|Glob|Grep"
    assert nudge["hooks"][0]["command"].endswith("run-hook.cmd\" pre-tool-use")
    assert guard["hooks"][0]["command"].endswith("run-hook.cmd\" guard")
    assert guard["hooks"][0]["powershell"].endswith("run-hook.cmd\" guard")
    # A slow guard must give up long before the harness's 600-second default.
    assert 0 < guard["hooks"][0]["timeout"] <= 30


@pytest.mark.parametrize("tool,guarded", [
    ("Bash", True), ("PowerShell", True), ("Monitor", True), ("Write", True), ("Edit", True), ("NotebookEdit", True),
    ("WebFetch", True), ("WebSearch", True), ("mcp__github__merge_pull_request", True),
    ("Read", False), ("TodoWrite", False), ("BashOutput", False), ("mcp__github__get_pull_request", False),
])
def test_guard_matcher_selects_the_tools_the_rules_handle(hooks, tool, guarded):
    """A matcher with regex characters is searched unanchored, hence ^( )$."""
    matcher = hooks["PreToolUse"][1]["matcher"]
    assert bool(re.search(matcher, tool)) is guarded
