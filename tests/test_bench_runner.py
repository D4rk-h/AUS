"""Feasibility gate for the benchmark harness.

These tests launch the real `claude` CLI and spend model usage. They exist to
answer one question the whole benchmark design rests on: does AUS's SessionStart
hook fire under headless print mode?
"""

import json

import pytest

from bench.runner import run_arm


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
