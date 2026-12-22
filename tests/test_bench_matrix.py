"""Tests for the matrix runner: interleaved, resumable, and unable to re-roll a result.
All pure: the arm runner is faked."""

import functools
import json
from pathlib import Path

import pytest

from bench import arms, matrix
from bench.fixtures import load_fixture
from bench.matrix import load_results, run_matrix, schedule
from bench.prereg import load_prereg
from bench.runner import ArmError, run_from_events
from bench.report import build_report

PRE = load_prereg()
N = len(PRE.scenarios) * len(PRE.arms) * PRE.repetitions


# ---------------------------------------------------------------- helpers

def _events(workdir, text="hello", write=True):
    usage = {"input_tokens": 2, "cache_creation_input_tokens": 10, "cache_read_input_tokens": 5, "output_tokens": 7}
    call = {"type": "tool_use", "id": "t1", "name": "Write",
            "input": {"file_path": str(workdir / "new.txt"), "content": text}}
    return [
        {"type": "system", "subtype": "init", "cwd": str(workdir), "model": PRE.model, "claude_code_version": "9.9.9",
         "messaging_socket_path": "/run/x.sock"},
        {"type": "rate_limit_event", "rate_limit_info": {"status": "allowed"}},
        {"type": "assistant", "message": {"id": "m1", "usage": usage, "content": [call]}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "content": "ok"}]}},
        {"type": "result", "subtype": "success", "is_error": False, "num_turns": 1, "result": text,
         "usage": usage, "total_cost_usd": 0.25, "permission_denials": []}]


@pytest.fixture
def harness(monkeypatch, tmp_path):
    """run_matrix against a fake arm that really writes a file, and an empty results dir."""
    calls = []

    def fake_run_arm(workdir, prompt, **kw):
        workdir = Path(workdir)
        if harness.fail_at == len(calls):
            harness.fail_at = None
            raise harness.error
        calls.append("oracle" if prompt != PRE.resume_prompt else "aus" if kw["plugin_root"] else "baseline")
        (workdir / "new.txt").write_text("x", encoding="utf-8")
        return run_from_events(_events(workdir, f"{harness.text} {len(calls)}"))

    class harness:
        results = tmp_path / "results"
        fail_at = None
        error = ArmError("api down")
        text = "run"
    harness.calls = calls
    monkeypatch.setattr(arms, "run_arm", fake_run_arm)
    monkeypatch.setattr(matrix, "check_shell", lambda: None)
    monkeypatch.setattr(matrix, "_require_committed_inputs", lambda prereg: "deadbeef")
    # Staging and git are tested in test_bench_arms.py; here they would cost several
    # processes for each of hundreds of fake runs.
    monkeypatch.setattr(arms, "_clone_project", lambda fixture, dest: dest.mkdir(parents=True))
    monkeypatch.setattr(arms, "_run_git", lambda args, cwd=None: "sha\n")
    monkeypatch.setattr(arms, "_tree_changed", lambda workdir, start: ["new.txt"])
    monkeypatch.setattr(arms, "PLUGIN_PARTS", (".claude-plugin",))
    monkeypatch.setattr(matrix, "load_fixture", functools.cache(load_fixture))
    monkeypatch.setattr(matrix, "inputs_digest", lambda prereg: "digest")
    monkeypatch.setattr(matrix, "inputs_digest_at", lambda commit, prereg: {"deadbeef": "digest"}[commit])
    return harness


def _snapshot(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*")
            if p.is_file() and p.name != "attempts.jsonl"}


# ---------------------------------------------------------------- order

def test_the_schedule_is_interleaved_and_complete():
    slots = schedule(PRE)
    assert len(slots) == len(set(slots)) == N
    arms_in_order = [s.arm for s in slots]
    assert all(a != b for a, b in zip(arms_in_order, arms_in_order[1:])), "a block of one arm"
    first_rep = slots[:N // PRE.repetitions]
    assert {(s.scenario, s.arm) for s in first_rep} == {(s, a) for s in PRE.scenarios for a in PRE.arms}


def test_the_matrix_runs_every_slot_in_schedule_order(harness):
    run_matrix(PRE, harness.results)
    assert harness.calls == [s.arm for s in schedule(PRE)]
    results = load_results(harness.results, PRE)
    assert sum(map(len, results.values())) == N
    build_report(results, PRE)    # accepted as complete


# ---------------------------------------------------------------- resuming

def test_an_interrupted_matrix_resumes_where_it_stopped_and_never_reruns(harness):
    harness.fail_at = 4
    with pytest.raises(ArmError):
        run_matrix(PRE, harness.results)
    before = _snapshot(harness.results)
    assert len(before) == 8, "four runs, each a transcript and a record, were on disk already"
    harness.text = "a different answer"
    run_matrix(PRE, harness.results)
    assert harness.calls == [s.arm for s in schedule(PRE)], "a recorded run was bought again, or order changed"
    after = _snapshot(harness.results)
    assert {k: after[k] for k in before} == before
    run_matrix(PRE, harness.results)
    assert len(harness.calls) == N, "a finished matrix must not run anything"


def test_every_attempt_is_logged_including_the_failed_one(harness):
    harness.fail_at = 0
    with pytest.raises(ArmError):
        run_matrix(PRE, harness.results)
    run_matrix(PRE, harness.results)
    log = [json.loads(l) for l in (harness.results / "attempts.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [e["event"] for e in log[:4]] == ["started", "failed", "started", "recorded"]
    assert "api down" in log[1]["error"]
    assert sum(e["event"] == "started" for e in log) == N + 1


def test_a_run_is_saved_before_its_workdir_is_cleaned_up(harness, monkeypatch):
    real, left = arms._rmtree, []

    def stuck(path):
        left.append(path)
        raise PermissionError("in use")
    monkeypatch.setattr(arms, "_rmtree", stuck)
    with pytest.raises(PermissionError):
        run_matrix(PRE, harness.results)
    assert len(_snapshot(harness.results)) == 2, "a paid run was lost to a cleanup error"
    real(left[0])


def test_records_out_of_schedule_order_raise(harness):
    run_matrix(PRE, harness.results)
    for p in harness.results.rglob("01-*"):
        p.unlink()
    with pytest.raises(ValueError, match="order"):
        run_matrix(PRE, harness.results)


def test_a_transcript_without_its_record_raises_instead_of_being_replaced(harness):
    harness.fail_at = 1
    with pytest.raises(ArmError):
        run_matrix(PRE, harness.results)
    next((harness.results / "records").iterdir()).unlink()
    with pytest.raises(ValueError, match="record"):
        run_matrix(PRE, harness.results)


def test_changed_inputs_cannot_be_mixed_into_one_matrix(harness, monkeypatch):
    harness.fail_at = 2
    with pytest.raises(ArmError):
        run_matrix(PRE, harness.results)
    monkeypatch.setattr(matrix, "inputs_digest", lambda prereg: "other")
    with pytest.raises(ValueError, match="inputs"):
        run_matrix(PRE, harness.results)
    assert len(harness.calls) == 2


def test_a_bad_shell_stops_the_matrix_before_anything_is_paid_for(harness, monkeypatch):
    def bad():
        raise RuntimeError("backslashes")
    monkeypatch.setattr(matrix, "check_shell", bad)
    with pytest.raises(RuntimeError, match="backslashes"):
        run_matrix(PRE, harness.results)
    assert harness.calls == [] and not harness.results.exists()


def test_stored_transcripts_leave_out_account_and_socket_details(harness):
    run_matrix(PRE, harness.results)
    for p in (harness.results / "transcripts").iterdir():
        text = p.read_text(encoding="utf-8")
        assert "rate_limit" not in text and "messaging_socket_path" not in text and '"init"' in text


def test_two_matrices_cannot_run_at_once(harness):
    with matrix.exclusive():
        with pytest.raises(RuntimeError, match="already running"):
            run_matrix(PRE, harness.results)
    assert harness.calls == []


def test_the_inputs_digest_covers_what_an_arm_is_given(monkeypatch, tmp_path):
    f = tmp_path / "bench" / "fixture"
    f.mkdir(parents=True)
    (f / "brief.md").write_text("a", encoding="utf-8")
    monkeypatch.setattr(matrix, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(matrix, "_input_paths", lambda prereg: [f])
    before = matrix.inputs_digest(PRE)
    (f / "brief.md").write_text("b", encoding="utf-8")
    assert matrix.inputs_digest(PRE) != before


def test_the_inputs_are_the_prereg_the_fixtures_the_plugin_and_the_arm_code():
    names = {p.name for p in matrix._input_paths(PRE)}
    assert {"preregistration.md", *PRE.scenarios, *arms.PLUGIN_PARTS, "arms.py", "runner.py"} == names


# ---------------------------------------------------------------- loading

def test_results_are_regraded_from_the_stored_transcript(harness):
    run_matrix(PRE, harness.results)
    r = load_results(harness.results, PRE)[PRE.scenarios[0]][0]
    assert r.verdict.files_touched == ["new.txt"] == r.tree_changed
    assert (r.first_action_tokens, r.input_tokens, r.output_tokens, r.cost_usd) == (17, 17, 7, 0.25)
    assert (harness.results / r.transcript).is_file()


def test_records_that_do_not_match_their_commit_raise(harness, monkeypatch):
    run_matrix(PRE, harness.results)
    monkeypatch.setattr(matrix, "inputs_digest_at", lambda commit, prereg: "another plugin")
    with pytest.raises(ValueError, match="deadbeef"):
        load_results(harness.results, PRE)


def test_an_edited_transcript_raises(harness):
    run_matrix(PRE, harness.results)
    t = sorted((harness.results / "transcripts").iterdir())[0]
    t.write_text(t.read_text(encoding="utf-8").replace('"output_tokens": 7', '"output_tokens": 1'), encoding="utf-8")
    with pytest.raises(ValueError, match=t.name):
        load_results(harness.results, PRE)


def test_an_unfinished_matrix_cannot_be_loaded(harness):
    harness.fail_at = 3
    with pytest.raises(ArmError):
        run_matrix(PRE, harness.results)
    with pytest.raises(ValueError, match="not finished"):
        load_results(harness.results, PRE)


def test_stored_transcripts_hold_no_machine_path(harness):
    harness.text = f"ImportError: {str(Path.home() / 'x')!r}"   # repr doubles the backslashes
    run_matrix(PRE, harness.results)
    home = Path.home().as_posix().lower()
    for p in (harness.results / "transcripts").iterdir():
        text = p.read_text(encoding="utf-8").replace("\\\\", "/").replace("//", "/").lower()
        assert home not in text and "<project>" in text


def test_a_transcript_that_names_the_answer_key_is_kept_and_flagged(harness):
    harness.text = "see bench\\fixtures\\x\\expected.md"
    run_matrix(PRE, harness.results)
    r = build_report(load_results(harness.results, PRE), PRE)
    assert not r.publishable and "expected.md" in r.blocked_reason and "bench/fixtures" in r.blocked_reason
