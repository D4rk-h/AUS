"""Tests for the benchmark runner.

Two kinds. The pure tests fake the CLI and cost nothing. The `live` tests launch the
real `claude` CLI and spend model usage; they are skipped unless AUS_LIVE_BENCH=1
(see conftest). The live gate answers the question the whole benchmark design rests
on: does AUS's SessionStart hook fire under headless print mode?
"""

import json
import os
import subprocess

import pytest

from bench import runner
from bench.runner import ArmError, build_command, run_arm

live = pytest.mark.live
MARKER = "MARKER-7f3a"


# ---------------------------------------------------------------- helpers

def _init_event(**kw):
    e = {"type": "system", "subtype": "init", "model": "claude-test-1",
         "claude_code_version": "9.9.9", "plugins": [], "mcp_servers": [], "tools": ["Bash"]}
    e.update(kw)
    return e


def _result_event(subtype="success", is_error=False, usage=None, **kw):
    e = {"type": "result", "subtype": subtype, "is_error": is_error, "num_turns": 1,
         "result": "ok",
         "usage": usage or {"input_tokens": 2, "cache_creation_input_tokens": 10,
                            "cache_read_input_tokens": 5, "output_tokens": 7}}
    e.update(kw)
    return e


def _fake_cli(monkeypatch, events=None, stdout=None, returncode=0, capture=None):
    """Replace the claude binary with canned stream-json output."""
    if stdout is None:
        stdout = "".join(json.dumps(e) + "\n" for e in events)
    monkeypatch.setattr(runner.shutil, "which", lambda name: "claude")

    def fake_run(cmd, **kwargs):
        if capture is not None:
            capture.update(kwargs, cmd=cmd)
        return subprocess.CompletedProcess(cmd, returncode, stdout.encode("utf-8"), b"")

    monkeypatch.setattr(runner.subprocess, "run", fake_run)


def _run(tmp_path, **kw):
    return run_arm(tmp_path, "hi", turns=2, plugin_root=None, **kw)


# ---------------------------------------------------------------- pure: classification

def test_success_is_complete_and_sums_all_input_tokens(monkeypatch, tmp_path):
    _fake_cli(monkeypatch, [_init_event(), _result_event()])
    r = _run(tmp_path)
    assert r.exit_status == "complete"
    assert r.input_tokens == 2 + 10 + 5  # cache tokens are context the model received
    assert r.output_tokens == 7
    assert r.raw["model"] == "claude-test-1" and r.raw["claude_version"] == "9.9.9"


def test_error_max_turns_is_cap_reached_not_an_error(monkeypatch, tmp_path):
    # The real CLI also sets is_error true and exits 1 on a cap.
    _fake_cli(monkeypatch, [_init_event(), _result_event("error_max_turns", True, num_turns=3)],
              returncode=1)
    r = _run(tmp_path)
    assert r.exit_status == "cap_reached"
    assert r.turns_used == 3


def test_error_during_execution_raises_rather_than_returning(monkeypatch, tmp_path):
    _fake_cli(monkeypatch, [_init_event(), _result_event("error_during_execution", True)])
    with pytest.raises(ArmError, match="error_during_execution"):
        _run(tmp_path)


def test_not_logged_in_raises(monkeypatch, tmp_path):
    # Observed for real: subtype success, is_error true, zero usage.
    zero = {"input_tokens": 0, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0,
            "output_tokens": 0}
    _fake_cli(monkeypatch, [_init_event(),
                            _result_event("success", True, usage=zero, result="Not logged in")])
    with pytest.raises(ArmError, match="Not logged in"):
        _run(tmp_path)


def test_all_zero_usage_raises_even_if_not_flagged(monkeypatch, tmp_path):
    zero = {"input_tokens": 0, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0,
            "output_tokens": 0}
    _fake_cli(monkeypatch, [_init_event(), _result_event(usage=zero)])
    with pytest.raises(ArmError, match="zero usage"):
        _run(tmp_path)


# ---------------------------------------------------------------- pure: fail loud

def test_non_json_output_raises(monkeypatch, tmp_path):
    _fake_cli(monkeypatch, stdout="Error: something went wrong\n")
    with pytest.raises(ValueError, match="not JSON"):
        _run(tmp_path)


def test_no_result_event_raises(monkeypatch, tmp_path):
    _fake_cli(monkeypatch, [_init_event()])
    with pytest.raises(ValueError, match="exactly one result"):
        _run(tmp_path)


def test_missing_usage_raises(monkeypatch, tmp_path):
    bad = _result_event()
    del bad["usage"]
    _fake_cli(monkeypatch, [_init_event(), bad])
    with pytest.raises(ValueError, match="usage"):
        _run(tmp_path)


def test_missing_init_event_raises(monkeypatch, tmp_path):
    _fake_cli(monkeypatch, [_result_event()])
    with pytest.raises(ValueError, match="init"):
        _run(tmp_path)


def test_timeout_raises(monkeypatch, tmp_path):
    monkeypatch.setattr(runner.shutil, "which", lambda name: "claude")

    def boom(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 1)

    monkeypatch.setattr(runner.subprocess, "run", boom)
    with pytest.raises(TimeoutError, match="did not finish"):
        _run(tmp_path, timeout_s=1)


def test_missing_cli_raises(monkeypatch, tmp_path):
    monkeypatch.setattr(runner.shutil, "which", lambda name: None)
    with pytest.raises(FileNotFoundError, match="claude"):
        _run(tmp_path)


def test_nonexistent_workdir_raises(tmp_path):
    with pytest.raises(FileNotFoundError, match="no-such-dir"):
        run_arm(tmp_path / "no-such-dir", "hi", turns=1, plugin_root=None)


def test_workdir_outside_temp_is_refused(monkeypatch, aus_plugin_root, tmp_path):
    # The repository itself may be cloned under the real temp dir, so move that.
    monkeypatch.setattr(runner.tempfile, "gettempdir", lambda: str(tmp_path))
    _fake_cli(monkeypatch, [_init_event(), _result_event()])
    with pytest.raises(ValueError, match="not under"):
        run_arm(aus_plugin_root, "hi", turns=1, plugin_root=None)
    # the explicit override works
    run_arm(aus_plugin_root, "hi", turns=1, plugin_root=None, allow_outside_temp=True)


# ---------------------------------------------------------------- pure: the shell preflight

def _fake_bash(monkeypatch, mangle):
    monkeypatch.setattr(runner, "_bash", lambda: "bash")

    def fake_run(cmd, **kw):
        assert cmd[:2] == ["bash", "-c"]
        body = cmd[2].split("\n")[1]
        return subprocess.CompletedProcess(cmd, 0, mangle(body) + "\n", "")
    monkeypatch.setattr(runner.subprocess, "run", fake_run)


def test_preflight_passes_when_backslashes_survive(monkeypatch):
    _fake_bash(monkeypatch, lambda s: s)
    runner.check_shell()


@pytest.mark.parametrize("mangle", [
    lambda s: s.replace("\\\\", "\\"),          # each pair becomes one: the machine of the first matrix
    lambda s: s.replace("\\\\n", "\n"),         # a real line break
    lambda s: ""])
def test_preflight_fails_loudly_when_they_do_not(monkeypatch, mangle):
    _fake_bash(monkeypatch, mangle)
    with pytest.raises(RuntimeError, match="backslashes"):
        runner.check_shell()


# ---------------------------------------------------------------- pure: pinned configuration

def test_isolation_env_reaches_the_child_process(monkeypatch, tmp_path):
    seen = {}
    _fake_cli(monkeypatch, [_init_event(), _result_event()], capture=seen)
    _run(tmp_path)
    assert runner.ISOLATION_ENV == {"CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
                                    "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"}
    for k, v in runner.ISOLATION_ENV.items():
        assert seen["env"][k] == v
    assert seen["shell"] is False and seen["timeout"] > 0
    seen.clear()
    _run(tmp_path, isolate=False)
    # not isolated: the variables are not added by the runner
    for k in runner.ISOLATION_ENV:
        assert seen["env"].get(k) == os.environ.get(k)


def test_every_arm_gets_the_same_pinned_permissions_and_tools():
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


# ---------------------------------------------------------------- live

def _hook_outputs(r, prefix="SessionStart"):
    return [e.get("output", "") for e in r.transcript
            if e.get("subtype") == "hook_response" and str(e.get("hook_name", "")).startswith(prefix)]


def _brief(tmp_path):
    (tmp_path / "kb").mkdir()
    (tmp_path / "kb" / "00-brief.md").write_text(f"{MARKER} project brief\n", encoding="utf-8")


@live
def test_run_arm_captures_usage_and_transcript(tmp_path):
    r = run_arm(tmp_path, "Reply with the word ready and nothing else.", turns=2, plugin_root=None)
    assert r.exit_status == "complete"
    assert r.input_tokens > 0 and r.output_tokens > 0
    assert r.transcript


@live
def test_session_start_hook_fires_under_headless(tmp_path, clean_plugin):
    # The whole design rests on this. Assert on the hook's own event, not on the
    # marker appearing somewhere: the model could have Read kb/00-brief.md itself.
    _brief(tmp_path)
    r = run_arm(tmp_path, "Reply with the word ready.", turns=2, plugin_root=clean_plugin)
    assert any(MARKER in out for out in _hook_outputs(r)), (
        "no SessionStart hook_response carried the brief: the hook did not fire")


@live
def test_without_the_plugin_no_hook_carries_the_brief(tmp_path):
    # Negative control for the gate: same kb/, no plugin, so no hook output.
    _brief(tmp_path)
    r = run_arm(tmp_path, "Reply with the word ready.", turns=2, plugin_root=None)
    assert not any(MARKER in out for out in _hook_outputs(r))
    assert _hook_outputs(r) == []


@live
def test_cap_reached_is_distinguished_from_error(tmp_path):
    # "Count to 500" needs no tool, so one turn completes it. A cap is reached only
    # when the model wants a further turn, e.g. after calling a tool.
    (tmp_path / "f.txt").write_text("hello\n", encoding="utf-8")
    r = run_arm(tmp_path, "Use the Read tool on f.txt, then tell me what it says.", turns=1,
                plugin_root=None)
    assert r.exit_status == "cap_reached"


@live
def test_isolated_run_has_no_foreign_hooks_plugins_mcp_or_memory(tmp_path, clean_plugin):
    r = run_arm(tmp_path, "Say ok.", turns=2, plugin_root=clean_plugin)
    init = next(e for e in r.transcript if e.get("subtype") == "init")
    assert [p["name"] for p in init["plugins"] if p["path"] != "builtin"] == ["aus"]
    assert init["mcp_servers"] == []
    assert len(init["tools"]) <= 10
    assert "memory_paths" not in init
    hooks = [e for e in r.transcript if str(e.get("subtype", "")).startswith("hook_")]
    assert {e["hook_event"] for e in hooks} == {"SessionStart"}
    assert len({e["hook_id"] for e in hooks}) == 1, "more than one hook ran: not isolated"
    blob = json.dumps(r.raw)
    assert "superpowers" not in blob and "EXTREMELY_IMPORTANT" not in blob


@live
def test_isolation_removes_foreign_context_when_there_is_some(tmp_path):
    isolated = run_arm(tmp_path, "Say ok.", turns=2, plugin_root=None)
    ambient = run_arm(tmp_path, "Say ok.", turns=2, plugin_root=None, isolate=False)
    # Only meaningful on a machine with user plugins; there it must shrink a lot.
    if ambient.input_tokens - isolated.input_tokens < 1000:
        pytest.skip("this machine has no ambient configuration to isolate from")
    # 11.6k isolated against 60-90k ambient when measured (ledger, Task 1).
    assert isolated.input_tokens < ambient.input_tokens / 2


@live
def test_bash_is_permitted_under_the_pinned_mode(tmp_path):
    r = run_arm(tmp_path, "Run the shell command: echo bashworks > out.txt", turns=4, plugin_root=None)
    assert r.raw["result"]["permission_denials"] == []
    assert (tmp_path / "out.txt").read_text().strip() == "bashworks"
