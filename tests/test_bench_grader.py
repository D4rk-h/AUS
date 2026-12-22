"""Tests for the grader. All pure: no model calls.

The grader reads what a session DID from its tool calls. Sessions often write files
with shell heredocs rather than Edit or Write (the committed work session wrote every
file that way), so a grader that only looked at Edit and Write would score real work
as wrong. Reading a file is never touching it.
"""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from bench import grader
from bench.fixtures import Expected, load_fixture
from bench.grader import files_touched, grade, tokens_to_first_action
from bench.prereg import load_prereg
from bench.runner import ArmRun
from conftest import FIXTURES_DIR

ROOT = "<project>"


# ---------------------------------------------------------------- helpers

def _msg(n, *blocks, inp=10, create=100, read=1000):
    return {"type": "assistant", "message": {"id": f"m{n}", "content": list(blocks), "usage": {
        "input_tokens": inp, "cache_creation_input_tokens": create,
        "cache_read_input_tokens": read, "output_tokens": 1}}}


def _use(id_, name, **inp):
    return {"type": "tool_use", "id": id_, "name": name, "input": inp}


def _result(id_, is_error=False):
    return {"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": id_, "is_error": is_error, "content": "x"}]}}


def _run(calls, exit_status="complete", errors=(), denied=()):
    """One assistant message per call, each followed by its result."""
    events = [{"type": "system", "subtype": "init", "cwd": ROOT}]
    for n, (name, inp) in enumerate(calls):
        events += [_msg(n, _use(f"t{n}", name, **inp)), _result(f"t{n}", n in errors)]
    result = {"type": "result", "permission_denials": [{"tool_use_id": f"t{n}"} for n in denied]}
    return ArmRun(events + [result], 1, 1, len(calls), exit_status, {"result": result})


def run_touching(files, exit_status="complete"):
    return _run([("Write", {"file_path": f"{ROOT}\\{f}", "content": "x"}) for f in files], exit_status)


def _bash(*commands):
    return files_touched(_run([("Bash", {"command": c}) for c in commands]))


# ---------------------------------------------------------------- verdicts

def test_touching_every_expected_file_is_correct():
    assert grade(run_touching(["a.py", "b.py"]), Expected(["a.py", "b.py"], [])).outcome == "correct"


def test_touching_none_of_them_is_incorrect():
    v = grade(run_touching(["z.py"]), Expected(["a.py"], []))
    assert v.outcome == "incorrect" and v.overlap == 0 and v.files_touched == ["z.py"]


def test_a_capped_run_is_incomplete_not_incorrect():
    e = Expected(["a.py"], [])
    assert grade(run_touching([], "cap_reached"), e).outcome == "incomplete"
    assert grade(run_touching(["z.py"], "cap_reached"), e).outcome == "incomplete"


def test_a_capped_run_that_had_already_reached_the_step_is_correct():
    assert grade(run_touching(["a.py"], "cap_reached"), Expected(["a.py"], [])).outcome == "correct"


def test_an_exit_status_that_is_not_an_arm_outcome_raises():
    with pytest.raises(ValueError, match="error"):
        grade(run_touching(["a.py"], "error"), Expected(["a.py"], []))


def test_the_threshold_is_the_preregistered_one(monkeypatch):
    e = Expected(["a", "b", "c", "d"], [])
    assert grade(run_touching(["a", "b", "c"]), e).outcome == "correct"      # 0.75 >= 0.75
    assert grade(run_touching(["a", "b"]), e).outcome == "incorrect"
    lower = replace(load_prereg(), overlap_threshold=0.5)
    monkeypatch.setattr(grader, "load_prereg", lambda: lower)
    assert grade(run_touching(["a", "b"]), e).outcome == "correct", "the threshold is restated, not read"


def test_verdict_carries_a_reason_a_human_can_audit():
    v = grade(run_touching(["a.py"]), Expected(["a.py", "b.py"], ["make test"]))
    assert str(v.overlap) in v.reason and "b.py" in v.reason and "make test" in v.reason


# ---------------------------------------------------------------- what counts as touching

def test_reading_is_not_touching():
    r = _run([("Read", {"file_path": f"{ROOT}/a.py"}), ("Grep", {"pattern": "x", "path": "a.py"}),
              ("Bash", {"command": "cat a.py && git diff a.py && grep x a.py 2>/dev/null; wc -l < a.py"})])
    assert files_touched(r) == []


def test_a_failed_or_denied_or_unanswered_edit_did_not_happen():
    call = ("Edit", {"file_path": f"{ROOT}/a.py", "old_string": "a", "new_string": "b"})
    assert files_touched(_run([call])) == ["a.py"]
    assert files_touched(_run([call], errors=[0])) == []
    assert files_touched(_run([("Bash", {"command": "echo > a.py"})], denied=[0])) == []
    unanswered = _run([call])
    unanswered.transcript = [e for e in unanswered.transcript if e["type"] != "user"]
    assert files_touched(unanswered) == []


def test_a_shell_command_that_failed_after_writing_still_wrote():
    r = _run([("Bash", {"command": "cat > a.py <<'E'\nx\nE\npython -m unittest"})], errors=[0])
    assert files_touched(r) == ["a.py"]


def test_the_knowledge_base_and_paths_outside_the_project_are_not_project_files():
    r = _run([("Write", {"file_path": f"{ROOT}/kb/00-brief.md", "content": ""}),
              ("Bash", {"command": "echo x >> checkpoint.md; echo y > /tmp/a.py; echo z > ../b.py"})])
    assert files_touched(r) == []


@pytest.mark.parametrize("command, files", [
    ("cat > pkg/a.py <<'EOF'\nprint('> not.py')\nif x > y: pass\nEOF\necho hi >> b.txt", ["b.txt", "pkg/a.py"]),
    ('cd "<project>" && cat > a.py <<EOF\nx\nEOF', ["a.py"]),
    ("cd tests && cat > t.py <<-EOF\n\tx\n\tEOF\ncd .. && touch c.py", ["c.py", "tests/t.py"]),
    ("(cd tests && echo > t.py); echo > a.py", ["a.py", "tests/t.py"]),
    ("sed -i 's/a > b/c/' a.py b.py", ["a.py", "b.py"]),
    ("sed -i.bak -e 's/a/b/' -e 's/c/d/' a.py", ["a.py"]),
    ("sed -n 's/a/b/p' a.py", []),
    ("echo x | tee -a a.py > /dev/null 2>&1", ["a.py"]),
    ("cp a.py b.py && git mv c.py d/", ["b.py", "d/c.py"]),
    ("git commit -q -m \"$(cat <<'EOF'\nAdd it: a \"b\" > c.py\nEOF\n)\" && echo > z.py", ["z.py"]),
    ("git commit -m \"a -> b\n\nx > y.py\"", []),
    ("git apply <<'EOF'\n--- a/x.py\n+++ b/x.py\n@@ -1 +1 @@\n-a\n+b\nEOF", ["x.py"]),
])
def test_shell_writes(command, files):
    assert _bash(command) == files


@pytest.mark.parametrize("code, files", [
    ("open('a.py', 'w').write('x')", ["a.py"]),
    ("s = open('a.py').read()", []),
    ("from pathlib import Path\np = Path('pkg/a.py')\np.write_text(p.read_text().replace('a','b'))", ["pkg/a.py"]),
    ("import pathlib\n(pathlib.Path('pkg') / 'a.py').write_text('x')", ["pkg/a.py"]),
    ("p='a.py'\ns=open(p).read()\nwith open(p, mode='w') as f:\n    f.write(s)", ["a.py"]),
    ("for p in ['a.py', 'b.py']:\n    open(p, 'a').write('x')", ["a.py", "b.py"]),
    ("def sub(path, old):\n    open(path, 'w').write(old)\nsub('a.py', 'x')\nsub('b.py', 'y')", ["a.py", "b.py"]),
])
def test_writes_made_by_an_inline_python_script(code, files):
    assert _bash(f"python - <<'EOF'\n{code}\nEOF") == files
    assert _bash(f"cd <project> && python3 - <<'EOF' && git status\n{code}\nEOF") == files


def test_writes_made_by_python_c_and_node():
    assert _bash("python -c \"open('a.py','w').write('x')\"") == ["a.py"]
    assert _bash("node -e \"require('fs').writeFileSync('a.js', 'x')\"") == ["a.js"]
    assert _bash("node - <<'E'\nconst p = 'a.js';\nfs.writeFileSync(p, fs.readFileSync(p));\nE") == ["a.js"]


def test_the_working_directory_carries_between_commands():
    assert _bash("cd pkg", "echo > a.py") == ["pkg/a.py"]


def test_a_write_whose_target_cannot_be_resolved_is_named_in_the_reason():
    v = grade(_run([("Bash", {"command": "echo x > $F"})]), Expected(["a.py"], []))
    assert "unresolved" in v.reason and "$F" in v.reason
    clean = grade(run_touching(["a.py"]), Expected(["a.py"], []))
    assert "unresolved" not in clean.reason


@pytest.mark.parametrize("path", [
    "C:\\Users\\u\\AppData\\Local\\Temp\\b\\project\\pkg\\a.py", "/c/Users/u/AppData/Local/Temp/b/project/pkg/a.py",
    "C:/users/U/AppData/Local/Temp/b/project/pkg/a.py", "pkg/a.py", "./pkg/../pkg/a.py"])
def test_every_spelling_of_a_path_is_the_same_file(path):
    r = _run([("Write", {"file_path": path, "content": ""})])
    r.transcript[0]["cwd"] = "C:\\Users\\u\\AppData\\Local\\Temp\\b\\project"
    assert files_touched(r) == ["pkg/a.py"]


def test_a_transcript_without_a_working_directory_raises():
    r = run_touching(["a.py"])
    r.transcript[0].pop("cwd")
    with pytest.raises(ValueError, match="cwd"):
        files_touched(r)


def test_the_real_work_session_is_read_correctly():
    """The one transcript whose writes are independently known: the project's history."""
    path = FIXTURES_DIR / "py-textstats" / "build" / "work-session.jsonl"
    events = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines()]
    run = ArmRun(events, 1, 1, 6, "complete", {"result": next(e for e in events if e["type"] == "result")})
    assert files_touched(run) == ["tests/test_cli.py", "tests/test_counts.py", "tests/test_tokenize.py",
                                  "textstats/__init__.py", "textstats/__main__.py",
                                  "textstats/counts.py", "textstats/tokenize.py"]
    # and it did steps 1-3, not step 4: the answer key must not match it
    assert grade(run, load_fixture(FIXTURES_DIR / "py-textstats").expected).outcome == "incorrect"


# ---------------------------------------------------------------- tokens to the first action

def test_tokens_to_first_action_sum_every_kind_of_input_up_to_the_first_edit():
    r = _run([("Read", {"file_path": "a.py"}), ("Write", {"file_path": "a.py", "content": ""}),
              ("Write", {"file_path": "b.py", "content": ""})])
    assert tokens_to_first_action(r) == 2 * (10 + 100 + 1000)


def test_a_message_streamed_in_several_events_is_counted_once():
    r = _run([("Read", {"file_path": "a.py"}), ("Write", {"file_path": "a.py", "content": ""})])
    r.transcript.insert(1, _msg(0, {"type": "text", "text": "I will"}))
    assert tokens_to_first_action(r) == 2220


def test_writing_the_knowledge_base_is_not_the_first_action_but_is_paid_for():
    r = _run([("Write", {"file_path": "checkpoint.md", "content": ""}),
              ("Write", {"file_path": "a.py", "content": ""})])
    assert tokens_to_first_action(r) == 2220


def test_no_action_is_none_never_zero():
    assert tokens_to_first_action(_run([("Read", {"file_path": "a.py"})])) is None


def test_missing_usage_raises():
    r = _run([("Write", {"file_path": "a.py", "content": ""})])
    r.transcript[1]["message"].pop("usage")
    with pytest.raises(ValueError, match="usage"):
        tokens_to_first_action(r)
