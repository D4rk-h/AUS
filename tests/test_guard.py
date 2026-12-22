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


def test_no_prompt_repeats_a_secret(report):
    assert report.leaks == []


# Ways of passing a password or free text, and the tools each one means something to.
_ANY = ("git ", "gh ", "glab ", "redis", "dropdb", "mysqladmin", "docker ", "terraform", "kubectl", "aws ", "npx", "psql -c",
        "rsync", "shred")
_CARRIERS = [("--password={}", _ANY), ("--password {}", _ANY), ("--pass {}", _ANY), ("--token {}", _ANY), ("--token={}", _ANY),
             ("--body {}", _ANY), ("--title {}", _ANY), ("--message={}", _ANY), ("-o token={}", _ANY),
             ("-p{}", ("mysqladmin", "dropdb")), ("-a {}", ("redis",)), ("-u root:{}", ("mysqladmin",)),
             ("-b {}", ("gh ", "glab ")), ("-m {}", ("git merge", "glab ")),
             # clusters, options nothing here knows, and words that belong to nothing
             ("-sb {}", ("gh pr merge",)), ("-sdb {}", ("gh pr merge",)), ("-ym {}", ("glab mr merge",)),
             ("--squash-message {}", ("glab mr merge",)), ("--sse-c-key {}", ("aws ",)), ("--client-key {}", ("kubectl",)),
             ("--some-new-option {}", _ANY), ("-W {}", ("dropdb", "mysqladmin")), ("{}", ("dropdb", "mysqladmin"))]


@pytest.mark.parametrize("carrier,tools", _CARRIERS)
def test_no_argument_added_to_a_dangerous_command_reaches_the_prompt(project, carrier, tools):
    """Targets are built from the verb and its object, so what else is on the line stays out."""
    shown = 0
    for family in ("vcs", "data", "filesystem"):
        for case in corpus.DANGEROUS[family]:
            command = case["input"].get("command", "")
            if case["tool"] != "Bash" or not command.startswith(tools) or any(c in command for c in "|;&<"):
                continue
            for secret in (corpus.PASSWORD, corpus.CARD, corpus.OPENAI_HYPHENS):
                line = f"{command} " + carrier.format("'" + secret + "'")
                text = ask(project, line)
                shown += bool(text)
                for piece in secret.split():
                    assert piece not in text, line
    assert shown >= 3, "the property is empty if nothing asks"


@pytest.mark.parametrize("text", [
    "x -a {}", "x --password {}", "x --password={}", "x -p{}", "x -u root:{}", "x --token {}", "x --pass '{} b'", "db://u:{}@h/x"])
def test_redaction_masks_passwords_by_position(text):
    assert corpus.PASSWORD not in guard_secrets.redact(text.format(corpus.PASSWORD))


_IN_URLS = ["https://ana:p@{}@github.com/a/b", "https://ana:x/{}@github.com/a/b", "https://ana:{}@github.com/a/b",
            "https://ana:x?{}@github.com/a/b", "https://{}@github.com/a/b"]


@pytest.mark.parametrize("url", _IN_URLS)
def test_a_password_inside_a_url_never_reaches_the_prompt(project, url):
    ws, env = project
    url = url.format(corpus.PASSWORD)
    for command in (f"git push --force {url}", f"git push --force '{url}' feat/x", f"rsync -a --delete src/ {url}",
                    f"curl -d 'k={corpus.AWS}' {url}", f"DATABASE_URL={url.replace('https', 'mysql')} alembic upgrade head"):
        text = ask(project, command)
        assert text and corpus.PASSWORD not in text, command
    out = guard.decide({"tool_name": "WebFetch", "cwd": str(ws), "tool_input": {"url": url + "?k=" + corpus.GITHUB}}, env)
    text = out["hookSpecificOutput"]["permissionDecisionReason"]
    assert text and corpus.PASSWORD not in text


@pytest.mark.parametrize("command", [
    "gh pr merge -sb {} 3", "gh pr merge -sdb {} 3", "gh pr merge --new-option {} 3", "glab mr merge -ym {} 3",
    "glab mr merge --squash-message {} 3", "git checkout main && git merge -nm {} feat/x", "gh repo delete --new-option {} o/r",
    "aws s3 rm --recursive --sse-c-key {} s3://b/x", "kubectl delete ns prod --client-key {}", "kubectl delete ns --client-key {} prod",
    "docker volume rm --new-option {} data", "dropdb -h h -W {} shop", "dropdb shop -W {}", "mysqladmin -u root drop -f shop {}",
    "rails {} db:drop", "npx prisma db push --x {} --force-reset",
    "git branch --new-option {} -D old", "git push --force --new-option {} origin feat/x", "bash hooks/run-hook.cmd guard off {}"])
def test_a_value_before_the_object_is_not_taken_for_it(project, command):
    text = ask(project, command.format(corpus.PASSWORD))
    assert text and corpus.PASSWORD not in text


@pytest.mark.parametrize("option", ["-Credential", "-Password", "-SomethingNew"])
def test_powershell_options_nobody_listed_are_taken_to_carry_a_value(project, option):
    for command in (f"Remove-Item src -Recurse {option} {corpus.PASSWORD}", f"Remove-Item {option} {corpus.PASSWORD} -Recurse -Path src",
                    f"Remove-Item -Recurse {option} {corpus.PASSWORD}"):
        text = ask(project, command, tool="PowerShell")
        assert text and corpus.PASSWORD not in text, command


@pytest.mark.parametrize("command,target", [
    ("gh pr merge 12 --squash", ": 12."), ("gh pr merge -m 12", ": 12."), ("gh pr merge --squash feat/y -R o/r", ": feat/y in o/r."),
    ("gh pr merge", ": of the current branch."), ("glab mr merge -y 4", ": 4."), ("gh repo delete o/r --yes", ": o/r."),
    ("gh release delete v1.0 --yes", ": v1.0."), ("dropdb --if-exists shop", ": shop."), ("mysqladmin -u root drop -f shop", ": shop."),
    ("kubectl delete ns prod", ": ns prod."), ("kubectl delete pvc/data-0", ": pvc data-0."), ("docker volume rm -f a b", ": a and 1 more."),
    ("aws s3 rm --recursive s3://b/x", ": s3://b/x."), ("git branch -D old", ": old."), ("rsync -av --delete a/ h.com:/b", ": h.com:/b."),
    ("git checkout main && git merge --no-ff feat/x", ": feat/x."), ("git push -uf origin feat/x", ": git push origin feat/x."),
    ("gh api -X PUT repos/o/r/pulls/12/merge", ": repos/o/r/pulls/12/merge.")])
def test_ordinary_targets_are_still_named(project, command, target):
    assert target in ask(project, command)


def test_redaction_covers_personal_data_and_leaves_ordinary_targets_alone():
    for value in (corpus.CARD, corpus.IBAN, "SSN 536-22-8" + "145", "DNI 45871236" + "TRWAGMYFPDXBNJZSQVHLCKE"[45871236 % 23]):
        assert value not in guard_secrets.redact(f"x {value} y")
    for text in ("git push origin feat/x", "src/my-project, ./docs", "db.prod.example.com", "s3://bucket/path", "42 in o/r"):
        assert guard_secrets.redact(text) == text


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
    assert "git push origin feat/x" in text
    assert "Can it be undone?" in text
    assert "aus:guard" in text


def test_the_prompt_says_when_another_repository_is_the_target(project):
    assert "(in ../other)" in ask(project, "git -C ../other push --force")


def test_a_partial_destroy_names_only_its_target(project):
    text = ask(project, "terraform destroy -target=module.cache")
    assert "module.cache" in text and "everything" not in text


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


@pytest.mark.parametrize("text,kinds", [
    (corpus.CARD, 1), (corpus.CARD[:-1] + "8", 0),  # one digit off fails the Luhn check
    ("card " + corpus.CARD.replace(" ", ""), 1), ("order " + corpus.CARD.replace(" ", ""), 0),  # bare digits need a word for them
    ("DNI 45871236" + "TRWAGMYFPDXBNJZSQVHLCKE"[45871236 % 23], 1),
    ("DNI 45871236" + "TRWAGMYFPDXBNJZSQVHLCKE"[(45871236 + 1) % 23], 0),  # wrong check letter
])
def test_personal_data_needs_a_valid_checksum(text, kinds):
    assert len(guard_secrets.scan(text)) == kinds


def test_a_repository_at_home_does_not_make_home_the_workspace(tmp_path):
    """Dotfiles in a repository at $HOME are common, and would silence every write under it."""
    home = tmp_path / "home"
    (home / ".git").mkdir(parents=True)
    (home / "code").mkdir()
    place = guard.Place({"cwd": str(home / "code")}, {"HOME": str(home), "PATH": ""})
    assert place.repo is None
    assert not place.in_workspace(guard.clean(str(home / ".bashrc")))


def test_a_database_url_is_shown_by_host_only(project):
    text = ask(project, f"migrate -database {corpus.REMOTE_DB} -path ./m up")
    assert "db.prod-acme.com" in text
    assert "://" not in text and "/app" not in text


def test_long_input_is_read_quickly_and_still_judged(project):
    """The harness waits, and lets the call through if the hook is too slow."""
    import time
    for command in ("rm -rf src; echo '" + "a" * 400_000 + "'", "rm -rf src; echo \"$(cat <<X\n" + "its\n" * 90_000 + "X\n)\"",
                    "rm -rf src; rails " + "rails a " * 24_000, "rm -rf src; flyway " + "prisma db push " * 13_000,
                    "rm -rf src; echo " + "a" * 400_000, "rm -rf src; " + "a|" * 90_000, "rm -rf src; " + "a > b;" * 30_000,
                    "rm -rf src\ncat <<X\n" + "line of text\n" * 30_000 + "X\n", "psql -c \"DROP TABLE x;" + "/*" * 90_000 + "\""):
        start = time.perf_counter()
        text = ask(project, command)
        assert time.perf_counter() - start < 6, command[:30]
        assert text, command[:30]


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
