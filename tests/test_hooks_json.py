"""Guards hooks/hooks.json so a future edit cannot silently drop a registration."""

import json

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
    (entry,) = hooks["PreToolUse"]
    assert entry["matcher"] == "Read|Glob|Grep"
    assert entry["hooks"][0]["command"].endswith("run-hook.cmd\" pre-tool-use")
