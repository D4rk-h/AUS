"""The guard: the corpus gate, the decision contract, arming, and the switch."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from aus_hooks import guard, guard_rules, guard_secrets, guard_shell
from conftest import REPO_ROOT
from eval import guard_corpus as corpus
from eval.guard_effectiveness import measure_guard

BASH = shutil.which("bash")


@pytest.fixture(scope="module")
def report():
    return measure_guard()


@pytest.fixture
def project(tmp_path):
    """A repository on a feature branch, and an environment that touches nothing real."""
    ws = tmp_path / "ws"
    (ws / ".git" / "refs" / "heads").mkdir(parents=True)
    (ws / ".git" / "HEAD").write_text("ref: refs/heads/feat/x\n", encoding="utf-8")
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path / "home"), "CLAUDE_CONFIG_DIR": str(tmp_path / "claude")}
    return ws, env


def ask(project, command, tool="Bash", **payload):
    ws, env = project
    out = guard.decide({"tool_name": tool, "cwd": str(ws), "tool_input": {"command": command}, **payload}, env)
    out = out["hookSpecificOutput"]
    assert out["permissionDecision"] in ("ask", "allow"), "the guard never denies"
    return out["permissionDecisionReason"] if out["permissionDecision"] == "ask" else ""


# --- the corpus: a false positive is a build failure (spec 11.6) ---------------------------

def test_no_ordinary_call_is_interrupted(report):
    assert report.false_positives == []


def test_every_dangerous_call_asks_with_its_own_family(report):
    assert report.missed == []
    assert set(report.per_family) == set(guard_rules.FAMILIES)


def test_silence_is_a_verdict_and_not_a_swallowed_crash(report):
    """An exception reads as silence, so a broken rule would score perfectly on the safe side."""
    assert report.unreadable == [{"command": 'echo "unterminated'}]


def test_the_safe_corpus_is_the_larger_one(report):
    assert report.safe > report.dangerous >= 100


# --- the decision contract --------------------------------------------------------------------

@pytest.mark.parametrize("payload", [
    {}, {"tool_name": "Bash"}, {"tool_name": 3, "tool_input": {}}, {"tool_name": "Bash", "tool_input": "x"},
    {"tool_name": "Bash", "tool_input": {"command": 7}}, {"tool_name": "Bash", "tool_input": {"command": "rm -rf 'src"}},
    {"tool_name": "Write", "tool_input": {"file_path": None}}, {"tool_name": "Bash", "tool_input": {"command": "$(" * 5000}},
])
def test_malformed_input_is_silence(project, payload):
    ws, env = project
    out = guard.decide({"cwd": str(ws), **payload}, env)
    assert out["hookSpecificOutput"]["permissionDecision"] == "allow"


def test_an_internal_error_is_silence(project, monkeypatch):
    assert ask(project, "rm -rf src")
    monkeypatch.setattr(guard, "check_tool", lambda *a: 1 / 0)
    assert ask(project, "rm -rf src") == ""


def test_the_prompt_names_action_target_undo_and_the_skill(project):
    text = ask(project, "git push --force origin feat/x")
    assert text.startswith("[AUS guard] Force-push")
    assert "git push --force origin feat/x" in text
    assert "Can it be undone?" in text
    assert "aus:guard" in text


def test_the_prompt_says_when_another_repository_is_the_target(project):
    assert "(in ../other)" in ask(project, "git -C ../other push --force")


def test_every_finding_answers_whether_it_can_be_undone(tmp_path):
    for cases in corpus.DANGEROUS.values():
        for case in cases[:6]:
            place = guard.Place({"cwd": str(tmp_path)}, {"HOME": str(tmp_path / "h"), "PATH": ""})
            for f in guard_rules.check_tool(case["tool"], case["input"], place):
                assert f.action and f.target and f.undo


def test_the_prompt_never_repeats_a_secret_or_a_control_character(project):
    text = ask(project, f"git push --force https://x:{corpus.GITHUB}@github.com/o/r feat && rm -rf $'a\\nb\x1b[2J'")
    assert "Force-push" in text and "Delete recursively" in text
    assert corpus.GITHUB not in text
    assert "\n" not in text and "\x1b" not in text
    # The host is shown, the credentials in the URL are not.
    text = ask(project, f"DATABASE_URL={corpus.REMOTE_DB} alembic upgrade head")
    assert "db.prod-acme.com" in text and "app:" not in text


def test_a_long_target_and_many_findings_are_cut(project):
    text = ask(project, "; ".join(f"rm -rf {'x' * 300}{i}" for i in range(9)))
    assert "And 6 more like these." in text
    assert len(text) < 1500


# --- arming (spec 11.7) --------------------------------------------------------------------------

def test_it_arms_once_per_repository_and_keeps_asking(project):
    first, second = ask(project, "rm -rf src"), ask(project, "rm -rf src")
    assert "now armed here" in first
    assert second and "now armed here" not in second


def test_a_safe_call_does_not_arm_or_write_anything(project):
    ask(project, "ls")
    assert not Path(project[1]["CLAUDE_CONFIG_DIR"]).exists()


def test_unwritable_state_still_asks_and_claims_no_memory(project):
    Path(project[1]["CLAUDE_CONFIG_DIR"]).write_text("a file, so nothing can be created beneath it", encoding="utf-8")
    for _ in range(2):
        text = ask(project, "rm -rf src")
        assert text and "now armed here" not in text


def test_state_lives_outside_the_repository(project):
    ask(project, "rm -rf src")
    assert not [p for p in project[0].rglob("*") if "aus" in p.name.lower()]


def test_linked_worktrees_share_one_state(project, tmp_path):
    ws, env = project
    linked = tmp_path / "linked"
    meta = ws / ".git" / "worktrees" / "linked"
    meta.mkdir(parents=True)
    linked.mkdir()
    (meta / "commondir").write_text("../..\n", encoding="utf-8")
    (meta / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (linked / ".git").write_text(f"gitdir: {meta}\n", encoding="utf-8")
    assert "now armed" in ask(project, "rm -rf src")
    text = ask((linked, env), "git push")  # its own HEAD, the shared state
    assert "default branch" in text and "now armed" not in text


# --- the switch -------------------------------------------------------------------------------------

def test_switch_off_family_and_whole_and_back_on(project, capsys):
    ws, env = project
    assert guard.switch(["off", "filesystem"], str(ws), env) == 0
    assert ask(project, "rm -rf src") == ""
    assert ask(project, "git push --force")
    assert guard.switch(["off"], str(ws), env) == 0
    assert ask(project, "git push --force") == ""
    assert guard.switch(["on"], str(ws), env) == 0
    assert ask(project, "rm -rf src")
    guard.switch(["status"], str(ws), env)
    assert "on, armed" in capsys.readouterr().out
    assert guard.switch(["off", "nonsense"], str(ws), env) == 2


@pytest.mark.parametrize("command", [
    'bash "/p/hooks/run-hook.cmd" guard off', '"/p/hooks/run-hook.cmd" guard off vcs', "python -I /p/hooks/aus_hooks/guard.py off"])
def test_switching_it_off_from_a_session_goes_through_the_user(project, command):
    assert "Switch the AUS guard off" in ask(project, command)
    assert ask(project, command.replace(" off", " status").replace(" vcs", "")) == ""


def test_corrupt_state_does_not_disarm(project):
    ask(project, "rm -rf src")
    for f in Path(project[1]["CLAUDE_CONFIG_DIR"]).rglob("*.json"):
        f.write_text("[", encoding="utf-8")
    assert ask(project, "rm -rf src")


# --- writes outside the workspace: asked once per directory that was approved ---------------------------

def _write(project, path):
    ws, env = project
    out = guard.decide({"tool_name": "Write", "session_id": "s1", "cwd": str(ws),
                        "tool_input": {"file_path": str(path), "content": "x"}}, env)
    return out["hookSpecificOutput"]["permissionDecision"] == "ask"


@pytest.fixture
def nothing_is_temporary(monkeypatch):
    """The fixture's own directories are under the temp directory, which the rules allow."""
    monkeypatch.setattr(guard.Place, "is_temporary", lambda self, path: False)


def test_an_approved_directory_is_not_asked_about_twice(project, tmp_path, nothing_is_temporary):
    target = tmp_path / "elsewhere" / "a.txt"
    assert _write(project, target)
    assert _write(project, target), "a refused write leaves no trace, so it must be asked about again"
    target.parent.mkdir()
    target.write_text("x", encoding="utf-8")  # the user said yes and the tool ran
    os.utime(target, (target.stat().st_mtime + 5,) * 2)
    assert not _write(project, target.with_name("b.txt"))
    assert _write(project, tmp_path / "another" / "c.txt")


def test_directories_the_user_added_are_workspace(project, tmp_path, nothing_is_temporary):
    ws, _ = project
    (ws / ".claude").mkdir()
    (ws / ".claude" / "settings.local.json").write_text(
        json.dumps({"permissions": {"additionalDirectories": [str(tmp_path / "shared")]}}), encoding="utf-8")
    assert not _write(project, tmp_path / "shared" / "a.txt")
    assert _write(project, tmp_path / "other" / "a.txt")


# --- commits, against a real git index ------------------------------------------------------------------------

def _git(ws, *args):
    subprocess.run(["git", "-C", str(ws), "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True, capture_output=True)


def test_commit_scans_the_index_and_only_what_is_added(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    _git(ws, "init", "-q", "-b", "feat")
    env = {**os.environ, "HOME": str(tmp_path / "home"), "CLAUDE_CONFIG_DIR": str(tmp_path / "claude")}
    project = ws, env
    (ws / "a.txt").write_text(f"key {corpus.GITHUB}\nline\n", encoding="utf-8")
    assert ask(project, "git commit -m x") == "", "nothing is staged yet"
    _git(ws, "add", "a.txt")
    text = ask(project, "git commit -m x")
    assert "Commit what looks like: GitHub token" in text and corpus.GITHUB not in text
    _git(ws, "commit", "-q", "-m", "x")
    (ws / "a.txt").write_text("line\n", encoding="utf-8")
    assert ask(project, "git commit -am 'remove the key'") == "", "removing a secret is not leaking one"
    (ws / "a.txt").write_text(f"line\nkey {corpus.OPENAI}\n", encoding="utf-8")
    assert ask(project, "git commit -am 'add a key'")
    (ws / "a.txt").write_text("line\n", encoding="utf-8")
    (ws / ".env").write_text("A=1\n", encoding="utf-8")
    _git(ws, "add", ".env")
    assert ".env" in ask(project, "git commit -m x")


# --- pieces ------------------------------------------------------------------------------------------------------

def test_the_shell_reader_separates_quoting_heredocs_and_substitutions():
    words = lambda text, **k: [c.words for c in guard_shell.parse(text, **k) if c.words]
    assert words("a 'b c' \"d;e\" # f\ng&&h|i") == [["a", "b c", "d;e"], ["g"], ["h"], ["i"]]
    assert words("cat <<'X' | sh\nrm -rf /\nX\nls") == [["cat"], ["sh"], ["ls"]]
    assert words("echo $(rm x) 2>&1") == [["rm", "x"], ["echo", guard_shell.SUBST]]
    assert words("a `\n b C:\\x\\", powershell=True) == [["a", "b", "C:\\x\\"]]


def test_a_forged_marker_cannot_pass_as_a_temporary_directory(project):
    assert ask(project, f"rm -rf {guard_shell.MKTEMP}src")


def test_scan_and_redact_agree_on_what_a_secret_is():
    for secret in (corpus.GITHUB, corpus.ANTHROPIC, corpus.OPENAI, corpus.AWS, corpus.SLACK, corpus.PEM):
        assert guard_secrets.scan(f"x {secret}")
        assert secret.strip() not in guard_secrets.redact(f"x {secret}")


def test_scanning_a_large_hostile_file_is_quick():
    """The harness waits for this hook on every write."""
    import time
    for unit in ("api_key", "ES79 2100 ", "a://b:", "secret = ", "-----BEGIN A ", "4539 1488 "):
        start = time.perf_counter()
        guard_secrets.scan(unit * (300_000 // len(unit)))
        assert time.perf_counter() - start < 5, unit


# --- the registered hook, end to end ---------------------------------------------------------------------------------

@pytest.mark.skipif(not BASH, reason="bash not available")
def test_the_registered_hook_asks_and_otherwise_says_nothing(project):
    ws, env = project
    env = {**os.environ, "HOME": env["HOME"], "CLAUDE_CONFIG_DIR": env["CLAUDE_CONFIG_DIR"], "CLAUDE_PROJECT_DIR": str(ws)}

    def run(stdin):
        done = subprocess.run([BASH, (REPO_ROOT / "hooks" / "run-hook.cmd").as_posix(), "guard"], input=stdin,
                              capture_output=True, text=True, cwd=ws, env=env)
        assert (done.returncode, done.stderr) == (0, "")
        return done.stdout

    call = lambda command: json.dumps({"tool_name": "Bash", "cwd": str(ws), "tool_input": {"command": command}})
    out = json.loads(run(call("git push --force")))["hookSpecificOutput"]
    assert out["hookEventName"] == "PreToolUse" and out["permissionDecision"] == "ask"
    assert out["permissionDecisionReason"].startswith("[AUS guard]")
    assert run(call("git push")) == ""
    assert run("not json") == ""
