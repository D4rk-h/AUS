"""`recall` finds what was said, prints little, and leaves out what it should."""

import json
import os
import shutil
import subprocess

import pytest

from aus_hooks import recall
from conftest import REPO_ROOT

CONVERSATION = REPO_ROOT / "bench" / "early_compaction" / "conversation.jsonl"
# What the user said about a later command, scattered over nine turns, and a question for each.
FACTS = {
    "which keys does the reorder --json output have": "exactly these keys",
    "does reorder look at on hand or available stock": "not at on hand",
    "is a product exactly at its minimum listed in reorder": "Exactly at the minimum is fine",
    "how much should reorder order, up to what level": "whatever was issued in the last 30 days",
    "does the last 30 days include today and day 30": "31 days ago is out",
    "do stocktake corrections count as issues for reorder": "corrections do not count",
    "rounding of reorder quantities to packs": "rounded up to full packs",
    "discontinued products in the reorder list": "never list anything discontinued",
    "how is the reorder list grouped and sorted by supplier": "suppliers in alphabetical order",
    "what does reorder show for products without a supplier": "show `(none)`",
    "what to print when there is nothing to buy": "Nothing to reorder.",
}


@pytest.fixture(scope="module")
def items():
    return recall.passages(CONVERSATION)


@pytest.mark.parametrize("question", FACTS)
def test_finds_what_was_only_said_in_the_conversation(items, question):
    out = recall.render(recall.search(items, question))
    assert FACTS[question] in out
    assert len(out) <= recall.MAX_CHARS < CONVERSATION.stat().st_size / 10


def test_a_question_about_nothing_in_it_finds_nothing(items):
    assert recall.search(items, "zzyzx qwyjibo") == []


def _line(kind, content, **extra):
    return json.dumps({"type": kind, "message": {"content": content}, **extra}) + "\n"


def _write(root, cwd_slug, session, *lines):
    d = root / "projects" / cwd_slug
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{session}.jsonl").write_text("".join(lines), encoding="utf-8")


def test_what_was_said_and_run_is_searched_and_nothing_else(tmp_path):
    f = tmp_path / "t.jsonl"
    f.write_text(
        _line("user", "The walrus deadline is on Friday the 3rd")
        + _line("user", "walrus summary that a compaction wrote, long enough", isCompactSummary=True)
        + _line("user", "walrus said by a subagent, long enough to count", isSidechain=True)
        + _line("user", [{"type": "tool_result", "content": "walrus in the output of a tool"}])
        + _line("assistant", [{"type": "tool_use", "name": "Bash", "input": {"command": "python walrus.py --count", "content": "walrus file contents"}}])
        + _line("user", "<system-reminder>walrus reminder, long enough to count</system-reminder>")
        + "not json\n", encoding="utf-8")
    assert recall.passages(f) == [("User", "The walrus deadline is on Friday the 3rd"), ("Claude, Bash", "python walrus.py --count")]


def test_a_command_is_masked_before_it_is_cut():
    """Cut first, a secret that crosses the limit loses its shape and is printed in part."""
    key = "ghp_" + "a1B2c3D4e5F6g7H8i9J0" * 2
    for pad in range(recall.CALL - 60, recall.CALL + 5):
        done = recall.call({"type": "tool_use", "input": {"command": "x" * pad + " " + key}})
        assert "ghp_" not in done and "a1B2" not in done and len(done) <= recall.CALL
    done = recall.call({"type": "tool_use", "input": {"command": "curl -u admin:hunter2secret https://bob:p4ss@example.org/x"}})
    assert "hunter2secret" not in done and "p4ss" not in done and "example.org" in done


def test_a_file_that_was_only_opened_can_be_found_again(tmp_path):
    f = tmp_path / "t.jsonl"
    f.write_text(_line("assistant", [{"type": "tool_use", "name": "Read", "input": {"file_path": "/work/app/billing/invoice_totals.py"}}])
                 + _line("user", "Something else that is long enough to count as a passage"), encoding="utf-8")
    assert "invoice_totals.py" in recall.render(recall.search(recall.passages(f), "where are the invoice totals computed"))


def test_a_secret_that_was_typed_is_not_printed_again():
    key = "ghp_" + "a1B2c3D4e5F6g7H8i9J0" * 2
    out = recall.render([("User", f"the deploy token is {key} for now")])
    assert key not in out and "deploy" in out


def test_sessions_are_found_by_id_or_by_directory(tmp_path):
    env = {"CLAUDE_CONFIG_DIR": str(tmp_path)}
    _write(tmp_path, "C--work-app", "aaa", _line("user", "one"))
    _write(tmp_path, "C--work-app", "bbb", _line("user", "two"))
    _write(tmp_path, "C--other", "ccc", _line("user", "three"))
    assert [f.stem for f in recall.transcripts("ccc", "x", env)] == ["ccc"]
    assert {f.stem for f in recall.transcripts(None, r"C:\work\app", env)} == {"aaa", "bbb"}
    assert recall.transcripts("../C--other/ccc", "x", env) == []
    assert recall.transcripts(None, r"C:\nowhere", env) == []


@pytest.mark.skipif(not shutil.which("bash"), reason="bash not available")
def test_the_command_runs_as_the_skill_writes_it(tmp_path):
    _write(tmp_path, "p", "s-1", _line("user", "We agreed to ship on a Tuesday, never on a Friday"))
    done = subprocess.run([shutil.which("bash"), (REPO_ROOT / "scripts" / "recall").as_posix(), "--session", "s-1", "which day do we ship"],
                          capture_output=True, encoding="utf-8", cwd=tmp_path, env={**os.environ, "CLAUDE_CONFIG_DIR": str(tmp_path)})
    assert done.returncode == 0, done.stderr
    assert "never on a Friday" in done.stdout and "the later one wins" in done.stdout
