"""Feasibility gate for the benchmark harness.

These tests launch the real `claude` CLI and spend model usage. They exist to
answer one question the whole benchmark design rests on: does AUS's SessionStart
hook fire under headless print mode?
"""

import json

import pytest

from bench import runner
from bench.runner import build_command, run_arm


def test_run_arm_captures_usage_and_transcript(tmp_path):
    r = run_arm(tmp_path, "Reply with the word ready and nothing else.", turns=2, plugin_root=None)
    assert r.exit_status == "complete"
    assert r.input_tokens > 0 and r.output_tokens > 0
    assert r.transcript


def test_session_start_hook_fires_under_headless(tmp_path, aus_plugin_root):
    # the whole design rests on this
    (tmp_path / "kb").mkdir()
    (tmp_path / "kb" / "00-brief.md").write_text("MARKER-7f3a project brief\n", encoding="utf-8")
    r = run_arm(tmp_path, "Quote any project brief you were given, verbatim.", turns=2,
                plugin_root=aus_plugin_root)
    assert "MARKER-7f3a" in json.dumps(r.raw), "SessionStart hook did not reach the session"


def test_cap_reached_is_distinguished_from_error(tmp_path):
    # The brief's prompt ("count from 1 to 500") needs no tool, so one turn
    # completes it and the run is "complete", not capped. A cap is only reached
    # when the model wants another turn, i.e. when it calls a tool and the
    # result would need a further turn to be read.
    (tmp_path / "f.txt").write_text("hello\n", encoding="utf-8")
    r = run_arm(tmp_path, "Use the Read tool on f.txt, then tell me what it says.", turns=1,
                plugin_root=None)
    assert r.exit_status == "cap_reached"


def test_launch_failure_raises(tmp_path):
    with pytest.raises(FileNotFoundError, match="no-such-dir"):
        run_arm(tmp_path / "no-such-dir", "hi", turns=1, plugin_root=None)


def _plugin_names(r):
    init = next(e for e in r.transcript if e.get("subtype") == "init")
    return [p["name"] for p in init["plugins"] if p["path"] != "builtin"]


def test_isolated_run_has_no_foreign_hooks_or_plugins(tmp_path, aus_plugin_root):
    r = run_arm(tmp_path, "Say ok.", turns=2, plugin_root=aus_plugin_root)  # isolate defaults on
    assert r.exit_status == "complete"
    assert _plugin_names(r) == ["aus"]
    hooks = [e for e in r.transcript if str(e.get("subtype", "")).startswith("hook_")]
    assert hooks, "expected AUS's own SessionStart hook events"
    assert {e["hook_event"] for e in hooks} == {"SessionStart"}
    assert len({e["hook_id"] for e in hooks}) == 1, "more than one hook ran: not isolated"
    blob = json.dumps(r.raw)
    assert "superpowers" not in blob and "EXTREMELY_IMPORTANT" not in blob


def test_isolation_removes_the_foreign_context(tmp_path, aus_plugin_root):
    isolated = run_arm(tmp_path, "Say ok.", turns=2, plugin_root=None)
    ambient = run_arm(tmp_path, "Say ok.", turns=2, plugin_root=None, isolate=False)
    assert isolated.input_tokens < ambient.input_tokens / 2, (
        isolated.input_tokens, ambient.input_tokens)


def test_every_arm_gets_the_same_pinned_permissions_and_tools():
    # Pure: no model call. Equal budgets across arms means the permission mode and
    # tool set cannot differ by arm, isolation, or plugin.
    assert runner.BENCH_PERMISSION_MODE == "dontAsk"
    assert runner.BENCH_TOOLS == "Bash,Read,Edit,Write,Glob,Grep,Skill"
    cmds = [build_command("claude", 5, plugin, isolate=iso)
            for plugin in (None, "/p") for iso in (True, False)]
    for c in cmds:
        assert c[c.index("--permission-mode") + 1] == "dontAsk"
        assert c[c.index("--tools") + 1] == runner.BENCH_TOOLS
        assert c[c.index("--allowedTools") + 1] == runner.BENCH_TOOLS
        assert c[c.index("--model") + 1] == runner.BENCH_MODEL


def test_isolated_command_excludes_user_settings_and_mcp():
    iso = build_command("claude", 5, None, isolate=True)
    assert iso[iso.index("--setting-sources") + 1] == "project"
    assert "--strict-mcp-config" in iso
    assert "--setting-sources" not in build_command("claude", 5, None, isolate=False)


def test_bash_is_permitted_under_the_pinned_mode(tmp_path):
    r = run_arm(tmp_path, "Run the shell command: echo bashworks > out.txt", turns=4, plugin_root=None)
    assert r.raw["result"]["permission_denials"] == []
    assert (tmp_path / "out.txt").read_text().strip() == "bashworks"
