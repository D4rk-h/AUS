"""Tests for the pre-registration. All pure: no model calls, no login.

The pre-registration fixes scenarios, arms, budgets and thresholds before any
result exists (spec section 7, control 9). Its git history is the evidence, so
the central test here is the ordering guard: every result file must be first
committed after the pre-registration was last committed, by time and by
ancestry. The synthetic cases build throwaway repositories to show the guard
fails when that order is broken, since in this repository no result exists yet
and the real check is vacuous until one does.
"""

import os
import re
import subprocess
from pathlib import Path

import pytest

from bench import runner
from bench.fixtures import commit_time, is_building, load_fixture
from bench.prereg import Prereg, check_predates, load_prereg, results_files
from conftest import FIXTURES_DIR, GIT_ID, PREREG, RESULTS


# ---------------------------------------------------------------- the real file

def test_prereg_declares_everything_a_rerunner_needs():
    p = load_prereg()
    assert p.arms == ["oracle", "aus", "baseline"]
    assert p.repetitions >= 3 and p.model and 0 < p.overlap_threshold <= 1
    assert "negative" in p.negative_control_rule.lower()
    assert p.turns > 0 and p.resume_prompt


def test_prereg_predates_every_result_file():
    # G4: the git timestamp is the proof. Stated plainly: while bench/results/
    # holds no file this is vacuously true. Once the first result exists it is a
    # real check, and the synthetic cases below show it failing when the order is
    # broken. An uncommitted result file makes it raise, not pass.
    files = results_files(RESULTS)
    assert all(commit_time(f) > commit_time(PREREG) for f in files)
    check_predates(PREREG, files)   # first commit of each result, and ancestry


def test_prereg_declares_a_kind_for_every_scenario_and_a_negative_control():
    p = load_prereg()
    assert set(p.kinds) == set(p.scenarios)
    assert "positive" in p.kinds.values() and "negative" in p.kinds.values()


def test_every_built_scenario_agrees_with_its_declared_kind():
    # A fixture that exists must be the kind the pre-registration said it would be.
    p = load_prereg()
    built = [s for s in p.scenarios if (FIXTURES_DIR / s / "meta.json").is_file()
             and not is_building(FIXTURES_DIR / s)]
    assert built, "at least the first scenario is already built"
    for s in built:
        assert load_fixture(FIXTURES_DIR / s).kind == p.kinds[s], s


def test_the_runner_requests_exactly_the_pre_registered_model():
    # B22: an alias can be re-pointed mid-run; every arm must request the pinned id.
    assert runner.BENCH_MODEL == load_prereg().model
    assert runner.build_command("claude", 1, None)[
        runner.build_command("claude", 1, None).index("--model") + 1] == load_prereg().model


def test_the_resume_prompt_hands_no_arm_the_answer():
    # B20: no step number and no file of any built scenario's answer key.
    prompt = load_prereg().resume_prompt
    assert not re.search(r"\d", prompt)
    for d in sorted(FIXTURES_DIR.iterdir()):
        if (d / "expected.md").is_file() and not is_building(d):
            for f in load_fixture(d).expected.files:
                assert Path(f).name not in prompt and Path(f).stem not in prompt, f


def test_prereg_discloses_what_the_first_scenario_cannot_show():
    text = PREREG.read_text(encoding="utf-8")
    # The graph was not built, so the nudge is never exercised.
    assert '"graph": false' in text and "PreToolUse" in text
    # The README names the next feature first, so the Baseline may guess it.
    assert "README lists the next feature first" in text


# ---------------------------------------------------------------- fail loud

_GOOD = """---
scenarios: a-1 (positive), b-2 (negative)
arms: oracle, aus, baseline
repetitions: 3
turns: 20
model: claude-test-1
overlap_threshold: 0.75
resume_prompt: "Go on."
negative_control_rule: blocked if AUS wins a negative control
---

Body.
"""


def _write(tmp_path, text):
    f = tmp_path / "preregistration.md"
    f.write_text(text, encoding="utf-8")
    return f


def test_a_well_formed_file_loads(tmp_path):
    p = load_prereg(_write(tmp_path, _GOOD))
    assert isinstance(p, Prereg)
    assert p.scenarios == ["a-1", "b-2"] and p.kinds == {"a-1": "positive", "b-2": "negative"}
    assert p.repetitions == 3 and p.turns == 20 and p.overlap_threshold == 0.75
    assert p.resume_prompt == "Go on." and p.model == "claude-test-1"


@pytest.mark.parametrize("field", ["scenarios", "arms", "repetitions", "turns", "model",
                                   "overlap_threshold", "resume_prompt", "negative_control_rule"])
def test_a_missing_field_raises_naming_the_file_and_field(tmp_path, field):
    text = re.sub(rf"^{field}:.*\n", "", _GOOD, flags=re.M)
    f = _write(tmp_path, text)
    with pytest.raises(ValueError, match=re.escape(str(f)) + ".*" + field):
        load_prereg(f)


@pytest.mark.parametrize("line, bad", [
    ("repetitions: 3", "repetitions: three"),
    ("repetitions: 3", "repetitions: 0"),
    ("turns: 20", "turns: 2.5"),
    ("overlap_threshold: 0.75", "overlap_threshold: 0"),
    ("overlap_threshold: 0.75", "overlap_threshold: 1.5"),
    ("overlap_threshold: 0.75", "overlap_threshold: most"),
    ("arms: oracle, aus, baseline", "arms: oracle, aus"),
    ("arms: oracle, aus, baseline", "arms: oracle, aus, aus"),
    ("arms: oracle, aus, baseline", "arms: oracle, aus, nothing"),
    ("model: claude-test-1", "model: sonnet"),
    ("scenarios: a-1 (positive), b-2 (negative)", "scenarios: a-1, b-2"),
    ("scenarios: a-1 (positive), b-2 (negative)", "scenarios: a-1 (positive), b-2 (maybe)"),
    ("scenarios: a-1 (positive), b-2 (negative)", "scenarios: a-1 (positive), a-1 (negative)"),
    ('resume_prompt: "Go on."', 'resume_prompt: ""'),
])
def test_a_malformed_field_raises_naming_the_file(tmp_path, line, bad):
    assert line in _GOOD
    f = _write(tmp_path, _GOOD.replace(line, bad))
    with pytest.raises(ValueError, match=re.escape(str(f))):
        load_prereg(f)


@pytest.mark.parametrize("extra", ["repetitions: 5", "stray line with no key",
                                   "  continued: on an indented line", "unknown_field: 1"])
def test_a_line_that_would_be_silently_dropped_or_overridden_raises(tmp_path, extra):
    # parse_frontmatter skips such lines, or lets a later key win; here they raise.
    f = _write(tmp_path, _GOOD.replace("turns: 20\n", f"turns: 20\n{extra}\n"))
    with pytest.raises(ValueError, match=re.escape(str(f))):
        load_prereg(f)


def test_a_missing_file_raises_naming_it(tmp_path):
    with pytest.raises(ValueError, match=re.escape(str(tmp_path / "nope.md"))):
        load_prereg(tmp_path / "nope.md")


# ---------------------------------------------------------------- the ordering guard

def _git(repo, *args, when=None):
    env = {**os.environ}
    if when is not None:
        env["GIT_COMMITTER_DATE"] = env["GIT_AUTHOR_DATE"] = f"{when} +0000"
    return subprocess.run(["git", *GIT_ID, *args], cwd=repo, check=True,
                          capture_output=True, text=True, env=env).stdout


def _commit(repo, rel, when, text="x\n"):
    f = repo / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8")
    _git(repo, "add", rel)
    _git(repo, "commit", "-q", "-m", rel, when=when)
    return f


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    _git(r, "init", "-q")
    return r


def test_guard_passes_when_the_prereg_comes_first(repo):
    pre = _commit(repo, "prereg.md", 1_700_000_000)
    res = _commit(repo, "results/run.md", 1_700_000_100)
    assert results_files(repo / "results") == [res]
    check_predates(pre, [res])


def test_guard_fails_when_a_result_was_committed_before_the_prereg(repo):
    res = _commit(repo, "results/run.md", 1_700_000_000)
    pre = _commit(repo, "prereg.md", 1_700_000_100)
    # The brief's own one-line check catches it...
    assert not all(commit_time(f) > commit_time(pre) for f in [res])
    # ...and so does the full guard.
    with pytest.raises(ValueError, match="run.md"):
        check_predates(pre, [res])


def test_guard_fails_when_a_result_predates_the_prereg_and_is_touched_again_after(repo):
    # Last-against-last would pass this: the result's latest commit is after the
    # pre-registration, but the result first existed before it.
    res = _commit(repo, "results/run.md", 1_700_000_000)
    pre = _commit(repo, "prereg.md", 1_700_000_100)
    _commit(repo, "results/run.md", 1_700_000_200, text="edited\n")
    assert all(commit_time(f) > commit_time(pre) for f in [res])   # the naive check is fooled
    with pytest.raises(ValueError, match="run.md"):
        check_predates(pre, [res])


def test_guard_fails_when_the_prereg_is_edited_after_a_result(repo):
    # Tuning a threshold after seeing a number moves the prereg's last commit.
    pre = _commit(repo, "prereg.md", 1_700_000_000)
    res = _commit(repo, "results/run.md", 1_700_000_100)
    _commit(repo, "prereg.md", 1_700_000_200, text="tuned\n")
    with pytest.raises(ValueError, match="run.md"):
        check_predates(pre, [res])


def test_guard_fails_on_a_forged_timestamp(repo):
    # The result is committed first but dated later: ancestry still convicts it.
    res = _commit(repo, "results/run.md", 1_700_000_900)
    pre = _commit(repo, "prereg.md", 1_700_000_100)
    with pytest.raises(ValueError, match="ancestor"):
        check_predates(pre, [res])


def test_guard_fails_when_both_arrive_in_one_commit(repo):
    (repo / "results").mkdir()
    (repo / "prereg.md").write_text("p\n", encoding="utf-8")
    (repo / "results" / "run.md").write_text("r\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "both", when=1_700_000_000)
    with pytest.raises(ValueError, match="run.md"):
        check_predates(repo / "prereg.md", [repo / "results" / "run.md"])


def test_guard_fails_on_an_uncommitted_result(repo):
    pre = _commit(repo, "prereg.md", 1_700_000_000)
    res = repo / "results" / "run.md"
    res.parent.mkdir()
    res.write_text("r\n", encoding="utf-8")
    assert results_files(repo / "results") == [res]
    with pytest.raises(ValueError, match="untracked"):
        check_predates(pre, [res])


def test_no_results_directory_means_no_result_files(tmp_path):
    assert results_files(tmp_path / "absent") == []
