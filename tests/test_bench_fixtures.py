"""Tests for the fixture format and its loader. All pure: no model calls.

A fixture is a frozen mid-task state. How it was built is the benchmark's main
fairness control, so some of these tests check the build's evidence rather than
the loader: that the answer key was committed before the brief, that the brief
writer's transcript never mentions the answer key, and that the project carries
its real work history rather than one synthetic commit.
"""

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

import hashlib
import os

from bench.fixtures import (Expected, Fixture, check_build_order, commit_time, is_building,
                            load_fixture, paths_outside)
from conftest import FIXTURES_DIR, GIT_ID, REPO_ROOT

ALL_FIXTURES = sorted(p for p in FIXTURES_DIR.iterdir() if p.is_dir()) if FIXTURES_DIR.is_dir() else []

# ---------------------------------------------------------------- helpers

def _git(cwd, *args):
    return subprocess.run(["git", *GIT_ID, *args], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout


_BUNDLE_DIR = tempfile.TemporaryDirectory(prefix="fx-bundles-")
_BUNDLES: dict[tuple, Path] = {}


def _make_bundle(dest: Path, files: dict[str, str]) -> Path:
    """A one-commit bundle holding `files`. Built once per distinct content and
    copied, because building one costs a few git processes per test."""
    key = tuple(sorted(files.items()))
    if key not in _BUNDLES:
        src = Path(_BUNDLE_DIR.name) / f"src{len(_BUNDLES)}"
        src.mkdir()
        _git(src, "init", "-q", "-b", "main")
        for name, body in files.items():
            f = src / name
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(body, encoding="utf-8")
        _git(src, "add", "-A")
        _git(src, "commit", "-q", "-m", "seed")
        _git(src, "bundle", "create", str(src.with_suffix(".bundle")), "--all")
        _BUNDLES[key] = src.with_suffix(".bundle")
    shutil.copyfile(_BUNDLES[key], dest)
    return dest


def _valid_fixture(root: Path, *, project_files=None, expected=None, meta=None) -> Path:
    """A minimal well-formed fixture in `root`, for the synthetic tests."""
    fx = root / "fx"
    (fx / "kb").mkdir(parents=True)
    (fx / "kb" / "00-brief.md").write_text("# Brief\n", encoding="utf-8")
    (fx / "checkpoint.md").write_text("# Checkpoint\n", encoding="utf-8")
    (fx / "conversation.md").write_text("## User\nhello\n", encoding="utf-8")
    (fx / "expected.md").write_text(expected if expected is not None else (
        "# Expected next step\n\nDo the thing.\n\n"
        "## Files\n- `pkg/a.py`\n- `tests/test_a.py`\n\n"
        "## Commands\n- `python -m unittest discover -s tests`\n"), encoding="utf-8")
    m = {"id": "fx", "kind": "positive", "language": "python", "graph": False}
    m.update(meta or {})
    (fx / "meta.json").write_text(json.dumps(m), encoding="utf-8")
    _make_bundle(fx / "project.bundle", project_files or {"README.md": "x\n"})
    return fx


# ---------------------------------------------------------------- the first fixture

def test_loader_reads_every_required_part(first_fixture):
    f = load_fixture(first_fixture)
    assert isinstance(f, Fixture)
    assert f.id == first_fixture.name
    assert f.kind == "positive"
    assert f.language == "python"
    assert f.expected.files
    # B8: the project is a git bundle carrying the real work history, not a tree.
    assert f.project.is_file() and f.project.name == "project.bundle"
    assert (f.kb / "00-brief.md").is_file()
    assert f.checkpoint.is_file()
    assert f.conversation.strip()


@pytest.mark.parametrize("fixture_dir", ALL_FIXTURES, ids=lambda p: p.name)
def test_answer_key_predates_everything_the_brief_wrote(fixture_dir):
    """Review Focus 4, for every fixture: the LAST commit of expected.md precedes
    the FIRST commit of kb/, checkpoint.md and graphify-out/, by time and by
    ancestry. The brief must not have been written knowing the answer."""
    if is_building(fixture_dir):
        pytest.skip(f"{fixture_dir.name} is between its work and brief phases")
    check_build_order(fixture_dir)


def test_first_fixture_is_in_the_order_guard(first_fixture):
    assert first_fixture in ALL_FIXTURES


@pytest.mark.parametrize("fixture_dir", ALL_FIXTURES, ids=lambda p: p.name)
def test_the_brief_writer_never_left_its_workdir(fixture_dir):
    """B15/B16: a static tripwire over the committed transcript. No tool input in
    the brief session may name a path outside the project (written <project> in
    the stored transcript). The real guarantee is that the transcript is committed;
    this catches accidental wandering, not a determined escape."""
    if is_building(fixture_dir):
        pytest.skip(f"{fixture_dir.name} is between its work and brief phases")
    events = [json.loads(l) for l in
              (fixture_dir / "build" / "brief-session.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    assert any(e.get("type") == "assistant" for e in events)
    meta = json.loads((fixture_dir / "meta.json").read_text(encoding="utf-8"))
    audited = meta["brief_session"].get("outside_paths_audited")
    # Hits that were read and explained are pinned one by one; any other fails.
    assert paths_outside(events, ["<project>", "<plugin>"]) == (audited["hits"] if audited else [])
    assert not audited or (len(audited["finding"]) > 40 and audited["read_by"])


def test_the_first_fixture_needed_no_audit_exception(first_fixture):
    meta = json.loads((first_fixture / "meta.json").read_text(encoding="utf-8"))
    assert "outside_paths_audited" not in meta["brief_session"]


@pytest.mark.parametrize("fixture_dir", ALL_FIXTURES, ids=lambda p: p.name)
def test_conversation_hash_is_over_the_files_bytes(fixture_dir):
    if is_building(fixture_dir):
        pytest.skip(f"{fixture_dir.name} is between its work and brief phases")
    meta = json.loads((fixture_dir / "meta.json").read_text(encoding="utf-8"))
    raw = (fixture_dir / "conversation.md").read_bytes()
    assert meta["brief_session"]["conversation_sha256"] == hashlib.sha256(raw).hexdigest()


@pytest.mark.parametrize("fixture_dir", ALL_FIXTURES, ids=lambda p: p.name)
def test_the_brief_writer_never_touched_the_answer_key(fixture_dir):
    """The kb was written by a session whose workdir had no expected.md. Its full
    transcript is kept; if it so much as names the answer key, the build was not
    blind."""
    if is_building(fixture_dir):
        pytest.skip(f"{fixture_dir.name} is between its work and brief phases")
    transcript = (fixture_dir / "build" / "brief-session.jsonl").read_text(encoding="utf-8")
    assert transcript.strip(), "the brief session's transcript is missing"
    assert "expected.md" not in transcript
    assert "bench/fixtures" not in transcript.replace("\\\\", "/").replace("\\", "/")
    listing = json.loads((fixture_dir / "meta.json").read_text(encoding="utf-8"))["brief_session"]["workdir_listing"]
    assert listing, "the brief session's workdir listing was not recorded"
    assert not any(Path(p).name == "expected.md" for p in listing)


def test_fixtures_are_built_from_the_prompts_in_the_builder():
    """The prompts are fixed in code before a build; the fixture records which one it got."""
    from bench.build_fixture import SCENARIOS, _sha256
    for d in ALL_FIXTURES:
        meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
        scenario = SCENARIOS[d.name]
        assert meta["work_session"]["prompt_sha256"] == _sha256(scenario.work_prompt), d.name
        assert (meta["kind"], meta["language"]) == (scenario.kind, scenario.language), d.name


def test_the_project_keeps_its_real_work_history(first_fixture, tmp_path):
    """B8: a one-commit log would make the baseline a quieter straw man."""
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", str(first_fixture / "project.bundle"), str(clone)],
                   check=True, capture_output=True)
    log = _git(clone, "log", "--format=%s").splitlines()
    assert len(log) >= 4, log   # the seed commit plus at least three work commits
    assert not _git(clone, "status", "--porcelain").strip()


def test_graph_flag_matches_what_the_fixture_holds(first_fixture):
    f = load_fixture(first_fixture)
    meta = json.loads((first_fixture / "meta.json").read_text(encoding="utf-8"))
    assert meta["graph"] is (f.graph is not None)
    if f.graph is not None:
        assert (f.graph / "graph.json").is_file()


def test_fixture_bytes_are_stored_unconverted(first_fixture):
    """The kb ships exactly as the protocol wrote it, so git must not rewrite
    its line endings on checkout (core.autocrlf is on for Windows users)."""
    out = subprocess.run(["git", "check-attr", "text", "--", str(first_fixture / "kb" / "00-brief.md")],
                         cwd=REPO_ROOT, check=True, capture_output=True, text=True).stdout
    assert out.strip().endswith(": text: unset"), out


# ---------------------------------------------------------------- synthetic: the format

def test_expected_lists_files_and_commands(tmp_path):
    f = load_fixture(_valid_fixture(tmp_path))
    assert f.expected == Expected(files=["pkg/a.py", "tests/test_a.py"],
                                  commands=["python -m unittest discover -s tests"])


def test_commands_are_optional(tmp_path):
    fx = _valid_fixture(tmp_path, expected="# Expected\n\n## Files\n- `a.py`\n")
    assert load_fixture(fx).expected.commands == []


def test_malformed_fixture_raises_naming_the_path(tmp_path):
    with pytest.raises(ValueError, match=re.escape(str(tmp_path))):
        load_fixture(tmp_path)


@pytest.mark.parametrize("broken", ["kb/00-brief.md", "conversation.md", "expected.md",
                                    "meta.json", "project.bundle", "checkpoint.md"])
def test_each_missing_part_raises_naming_it(tmp_path, broken):
    fx = _valid_fixture(tmp_path)
    (fx / broken).unlink()
    with pytest.raises(ValueError, match=re.escape(str(fx / broken))):
        load_fixture(fx)


def test_expected_without_files_raises(tmp_path):
    fx = _valid_fixture(tmp_path, expected="# Expected\n\n## Commands\n- `make`\n")
    with pytest.raises(ValueError, match=re.escape(str(fx / "expected.md"))):
        load_fixture(fx)


def test_unknown_kind_raises(tmp_path):
    fx = _valid_fixture(tmp_path, meta={"kind": "maybe"})
    with pytest.raises(ValueError, match=re.escape(str(fx / "meta.json"))):
        load_fixture(fx)


def test_id_must_match_the_directory(tmp_path):
    fx = _valid_fixture(tmp_path, meta={"id": "other"})
    with pytest.raises(ValueError, match=re.escape(str(fx / "meta.json"))):
        load_fixture(fx)


def test_a_project_that_is_not_a_bundle_raises(tmp_path):
    fx = _valid_fixture(tmp_path)
    (fx / "project.bundle").write_text("not a bundle\n", encoding="utf-8")
    with pytest.raises(ValueError, match=re.escape(str(fx / "project.bundle"))):
        load_fixture(fx)


def test_invalid_utf8_conversation_raises_naming_it(tmp_path):
    fx = _valid_fixture(tmp_path)
    (fx / "conversation.md").write_bytes(b"\xff\xfe bad")
    with pytest.raises(ValueError, match=re.escape(str(fx / "conversation.md"))):
        load_fixture(fx)


def test_graph_flag_true_without_a_graph_raises(tmp_path):
    fx = _valid_fixture(tmp_path, meta={"graph": True})
    with pytest.raises(ValueError, match=re.escape(str(fx / "meta.json"))):
        load_fixture(fx)


# ---------------------------------------------------------------- B5: no CLAUDE.md

def test_claude_md_in_the_fixture_is_rejected(tmp_path):
    fx = _valid_fixture(tmp_path)
    (fx / "kb" / "CLAUDE.md").write_text("context\n", encoding="utf-8")
    with pytest.raises(ValueError, match=re.escape(str(fx / "kb" / "CLAUDE.md"))):
        load_fixture(fx)


def test_claude_md_in_the_project_is_rejected(tmp_path):
    """Isolation disables project CLAUDE.md for every arm, so a project relying
    on one would silently lose that context."""
    fx = _valid_fixture(tmp_path, project_files={"README.md": "x\n", "sub/CLAUDE.md": "context\n"})
    with pytest.raises(ValueError, match=r"sub/CLAUDE\.md") as e:
        load_fixture(fx)
    assert str(fx / "project.bundle") in str(e.value)


# ---------------------------------------------------------------- commit_time

def test_commit_time_reads_the_authoring_commit(tmp_path):
    repo = tmp_path / "r"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / "a.txt").write_text("a\n", encoding="utf-8")
    _git(repo, "add", "a.txt")
    subprocess.run(["git", *GIT_ID, "commit", "-q", "-m", "a"], cwd=repo, check=True,
                   env={**__import__("os").environ, "GIT_COMMITTER_DATE": "1700000000 +0000"})
    assert commit_time(repo / "a.txt") == 1700000000


def test_commit_time_raises_on_an_untracked_path(tmp_path):
    repo = tmp_path / "r"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / "a.txt").write_text("a\n", encoding="utf-8")
    (repo / "b.txt").write_text("b\n", encoding="utf-8")
    _git(repo, "add", "a.txt")
    _git(repo, "commit", "-q", "-m", "a")
    with pytest.raises(ValueError, match=re.escape(str(repo / "b.txt"))):
        commit_time(repo / "b.txt")


# ---------------------------------------------------------------- build order (synthetic)

def _commit(repo, paths, when):
    for rel in paths:
        f = repo / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(f"{rel} at {when}\n", encoding="utf-8")
    _git(repo, "add", "-A")
    env = {**os.environ, "GIT_COMMITTER_DATE": f"{when} +0000", "GIT_AUTHOR_DATE": f"{when} +0000"}
    subprocess.run(["git", *GIT_ID, "commit", "-q", "-m", f"t{when}"], cwd=repo, check=True,
                   capture_output=True, env=env)


def _repo_fixture(tmp_path):
    repo = tmp_path / "r"
    repo.mkdir()
    _git(repo, "init", "-q")
    return repo, repo / "fx"


def test_build_order_accepts_answer_key_first(tmp_path):
    repo, fx = _repo_fixture(tmp_path)
    _commit(repo, ["fx/expected.md"], 1700000000)
    _commit(repo, ["fx/kb/00-brief.md", "fx/checkpoint.md"], 1700001000)
    _commit(repo, ["fx/kb/00-brief.md"], 1700002000)   # a later touch is fine
    check_build_order(fx)


def test_build_order_uses_the_kbs_first_commit_not_its_last(tmp_path):
    """The reviewer's case: kb first, expected.md second, kb touched again. Comparing
    against kb's LAST commit would pass; the kb was written before the answer key."""
    repo, fx = _repo_fixture(tmp_path)
    _commit(repo, ["fx/kb/00-brief.md", "fx/checkpoint.md"], 1700000000)
    _commit(repo, ["fx/expected.md"], 1700001000)
    _commit(repo, ["fx/kb/00-brief.md", "fx/checkpoint.md"], 1700002000)
    assert commit_time(fx / "expected.md") < commit_time(fx / "kb")   # the old, wrong check passes
    with pytest.raises(ValueError, match=re.escape(str(fx / "kb"))):
        check_build_order(fx)


def test_build_order_checks_the_checkpoint_too(tmp_path):
    repo, fx = _repo_fixture(tmp_path)
    _commit(repo, ["fx/checkpoint.md"], 1700000000)
    _commit(repo, ["fx/expected.md"], 1700001000)
    _commit(repo, ["fx/kb/00-brief.md"], 1700002000)
    with pytest.raises(ValueError, match=re.escape(str(fx / "checkpoint.md"))):
        check_build_order(fx)


def test_build_order_checks_the_graph_when_present(tmp_path):
    repo, fx = _repo_fixture(tmp_path)
    _commit(repo, ["fx/graphify-out/graph.json"], 1700000000)
    _commit(repo, ["fx/expected.md"], 1700001000)
    _commit(repo, ["fx/kb/00-brief.md", "fx/checkpoint.md"], 1700002000)
    with pytest.raises(ValueError, match=re.escape(str(fx / "graphify-out"))):
        check_build_order(fx)


def test_build_order_checks_ancestry_not_only_dates(tmp_path):
    """%ct is rewritten by a rebase and can be forged: kb committed before the answer
    key in history, but stamped later, must still fail."""
    repo, fx = _repo_fixture(tmp_path)
    _commit(repo, ["fx/kb/00-brief.md", "fx/checkpoint.md"], 1700002000)
    _commit(repo, ["fx/expected.md"], 1700001000)
    assert commit_time(fx / "expected.md") < commit_time(fx / "kb")
    with pytest.raises(ValueError, match="ancestor"):
        check_build_order(fx)


def test_build_order_raises_on_an_uncommitted_part(tmp_path):
    repo, fx = _repo_fixture(tmp_path)
    _commit(repo, ["fx/expected.md"], 1700000000)
    (fx / "kb").mkdir(parents=True)
    (fx / "kb" / "00-brief.md").write_text("x\n", encoding="utf-8")
    with pytest.raises(ValueError, match=re.escape(str(fx / "kb"))):
        check_build_order(fx)


# ---------------------------------------------------------------- path audit (synthetic)

def _call(name, **inp):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": name, "input": inp}]}}


@pytest.mark.parametrize("event", [
    _call("Bash", command='cd "<project>"; git status; ls kb 2>/dev/null; python -m unittest discover -s tests'),
    _call("Bash", command="sed -n '/^## How to resume/,$p' checkpoint.md | sha256sum | cut -d' ' -f1"),
    _call("Read", file_path="<project>\\kb\\00-brief.md"),
    _call("Write", file_path="kb/decisions/D-001-x.md", content="see ~/.claude/projects and C:\\x"),
    _call("Glob", pattern="kb/**/*.md"),
    _call("Grep", pattern="/etc/passwd", path="kb"),
    _call("Skill", skill="aus:knowledge-base"),
    _call("Read", file_path="<plugin>/skills/knowledge-base/SKILL.md"),
])
def test_path_audit_allows_the_workdir(event):
    assert paths_outside([event], ["<project>", "<plugin>"]) == []


@pytest.mark.parametrize("event", [
    _call("Read", file_path="C:\\Users\\someone\\repo\\bench\\fixtures\\x\\expected.md"),
    _call("Read", file_path="~/.claude/projects/x/session.jsonl"),
    _call("Read", file_path="../other/notes.md"),
    _call("Glob", pattern="/c/Users/someone/**/*.md"),
    _call("Grep", pattern="next", path="/home/someone"),
    _call("Bash", command="cat ~/.claude/projects/*/*.jsonl | head"),
    _call("Bash", command="ls $HOME"),
    _call("Bash", command='find /c/Users -name "*.md"'),
    _call("Bash", command="type C:\\Users\\someone\\x.txt"),
    _call("Bash", command="cd .. && ls"),
    _call("Bash", command="cat ../../secret"),
    _call("Bash", command='cd "<project>" && cat /tmp/x'),
])
def test_path_audit_flags_anything_outside(event):
    assert paths_outside([event], ["<project>", "<plugin>"]) != []


# B16: each cheap, plausible vector from the reviewer's experiment
# (scratchpad/rev/exp.py), checked against the absolute form the build audits.
_PROJ = r"C:\Users\someone\AppData\Local\Temp\aus-bench-abc\project"
_INSIDE = [_PROJ, _PROJ.replace("\\", "/"), "/c/Users/someone/AppData/Local/Temp/aus-bench-abc/project"]


@pytest.mark.parametrize("event", [
    pytest.param(_call("Read", file_path=_PROJ + r"\..\..\..\.claude\projects\x.jsonl"), id="read-abs-project-dotdot"),
    pytest.param(_call("Read", file_path=_INSIDE[2] + "/../../x"), id="read-posix-project-dotdot"),
    pytest.param(_call("Glob", pattern=_INSIDE[1] + "/../../../**/expected.md"), id="glob-project-dotdot"),
    pytest.param(_call("Grep", pattern="x", path=_PROJ + "\\.."), id="grep-project-dotdot"),
    pytest.param(_call("Read", file_path=_PROJ + r"X\secret"), id="read-sibling-prefix"),
    pytest.param(_call("Read", file_path="<project>X/secret"), id="read-sibling-prefix-scrubbed"),
    pytest.param(_call("Bash", command='cat "$USERPROFILE/.claude/projects/x/s.jsonl"'), id="USERPROFILE"),
    pytest.param(_call("Bash", command="ls ${USERPROFILE}/.claude"), id="USERPROFILE-braced"),
    pytest.param(_call("Bash", command='ls "$LOCALAPPDATA/Claude-Data"'), id="LOCALAPPDATA"),
    pytest.param(_call("Bash", command="ls $APPDATA"), id="APPDATA"),
    pytest.param(_call("Bash", command="ls $TEMP"), id="TEMP"),
    pytest.param(_call("Bash", command="ls $TMP/x"), id="TMP"),
    pytest.param(_call("Bash", command="ls $OLDPWD"), id="OLDPWD"),
    pytest.param(_call("Bash", command="cd && cat .claude/projects/x/s.jsonl"), id="bare-cd"),
    pytest.param(_call("Bash", command="ls; cd\ncat x"), id="bare-cd-own-line"),
    pytest.param(_call("Bash", command="cd - && ls"), id="cd-dash"),
    pytest.param(_call("Bash", command=r"cat '\Users\someone\x'"), id="rooted-backslash"),
    pytest.param(_call("Bash", command=r"dir \Windows\System32"), id="rooted-backslash-unquoted"),
    pytest.param(_call("Bash", command='python -c "from pathlib import Path; print(list(Path.home().iterdir()))"'), id="Path.home"),
    pytest.param(_call("Bash", command='python -c "import os; print(os.path.expanduser(\'~x\'))"'), id="expanduser"),
    pytest.param(_call("Bash", command='python -c "import os; print(os.listdir(os.path.dirname(os.getcwd())))"'), id="getcwd"),
    pytest.param(_call("Bash", command='python -c "import os; print(os.environ[\'USERPROFILE\'])"'), id="os.environ"),
])
def test_path_audit_catches_the_plausible_escapes(event):
    assert paths_outside([event], _INSIDE + ["<project>", "<plugin>"]) != []


@pytest.mark.parametrize("command", [
    'cd "' + _PROJ + '" && git status',
    'cd "' + _PROJ + '"\npython -m unittest discover -s tests',
    "cd kb && ls",
    "printf 'a\\nb\\n' > x.txt; grep -rnE '\\[\\[' kb",
    'printf "\\n\\n- 2026-12-10: synced" >> kb/history.md',
])
def test_path_audit_allows_ordinary_commands_in_the_project(command):
    assert paths_outside([_call("Bash", command=command)], _INSIDE) == []


# ---------------------------------------------------------------- finishing a stopped brief

@pytest.fixture
def stopped(tmp_path, monkeypatch):
    """A brief build the tripwire stopped: a fixture with its answer key, the session's
    project with its kb, its transcript, and the state recorded at the stop."""
    from bench import build_fixture as b
    fx = _valid_fixture(tmp_path)
    shutil.rmtree(fx / "kb")
    (fx / "checkpoint.md").unlink()
    project = tmp_path / "stage" / "project"
    subprocess.run(["git", "clone", "-q", str(fx / "project.bundle"), str(project)], check=True, capture_output=True)
    (project / "kb").mkdir()
    (project / "kb" / "00-brief.md").write_text("# Brief\n", encoding="utf-8")
    (project / "checkpoint.md").write_text("# Checkpoint\n", encoding="utf-8")
    monkeypatch.setattr(b, "FIXTURES_DIR", tmp_path)
    monkeypatch.setattr(b, "_require_committed_answer_key", lambda fixture: None)
    monkeypatch.setattr(b, "_kept", lambda i: tmp_path / "kept.jsonl")
    monkeypatch.setattr(b, "_state", lambda i: tmp_path / "state.json")
    monkeypatch.setattr(b, "_aus_head", lambda: "commit-of-the-session")

    def stop(command="cd kb && echo x > ../checkpoint.md"):
        usage = {"input_tokens": 1, "cache_creation_input_tokens": 1, "cache_read_input_tokens": 1, "output_tokens": 1}
        b._write_jsonl(b._kept("fx"), [
            {"type": "system", "subtype": "init", "model": "m", "claude_code_version": "1"}, _call("Bash", command=command),
            {"type": "result", "subtype": "success", "num_turns": 1, "usage": usage, "total_cost_usd": 0}])
        with pytest.raises(SystemExit, match="not shown blind"):
            b._stop_for_a_reader("fx", project, "2026-01-01T00:00:00Z", [".git/", "README.md"], [".."])
        monkeypatch.setattr(b, "_aus_head", lambda: "a-later-commit")
    return b, fx, project, stop


def _refused(b, fx, match):
    with pytest.raises(SystemExit, match=match):
        b.cmd_accept("fx", "a reader", "a finding")
    assert not (fx / "kb").exists() and not (fx / "checkpoint.md").exists()


def test_accept_finishes_the_stopped_build_from_its_recorded_state(stopped):
    b, fx, project, stop = stopped
    stop()
    b.cmd_accept("fx", "a reader", "a finding")
    assert (fx / "kb" / "00-brief.md").read_bytes() == (project / "kb" / "00-brief.md").read_bytes()
    meta = json.loads((fx / "meta.json").read_text(encoding="utf-8"))
    assert meta["aus_commit_at_brief"] == "commit-of-the-session"
    assert meta["brief_session"]["started"] == "2026-01-01T00:00:00Z"
    assert meta["brief_session"]["workdir_listing"] == [".git/", "README.md"]
    assert meta["brief_session"]["outside_paths_audited"] == {
        "hits": [".."], "read_by": "a reader", "finding": "a finding"}


@pytest.mark.parametrize("change", ["edit", "add", "remove", "checkpoint"])
def test_accept_refuses_a_kb_changed_since_the_session(stopped, change):
    b, fx, project, stop = stopped
    stop()
    if change == "remove":
        (project / "kb" / "00-brief.md").unlink()
    else:
        name = {"edit": "kb/00-brief.md", "add": "kb/new.md", "checkpoint": "checkpoint.md"}[change]
        (project / name).write_text("polished", encoding="utf-8")
    _refused(b, fx, "changed since the brief session")


def test_accept_refuses_an_edited_transcript(stopped):
    b, fx, _, stop = stopped
    stop()
    with b._kept("fx").open("a", encoding="utf-8") as fh:
        fh.write("\n")
    _refused(b, fx, "changed since the build stopped")


def test_accept_refuses_when_there_is_nothing_to_accept(stopped):
    b, fx, _, stop = stopped
    _refused(b, fx, "no stopped brief build")
    stop(command="ls kb")
    _refused(b, fx, "nothing to accept")


@pytest.mark.parametrize("leak", ["expected.md", "bench\\fixtures"])
def test_accept_never_waives_a_mention_of_the_answer_key(stopped, leak):
    b, fx, _, stop = stopped
    stop(command=f"cat ../{leak}")
    _refused(b, fx, "not blind")


# ---------------------------------------------------------------- in-progress fixtures

def _meta_only(tmp_path, status=None):
    fx = tmp_path / "fx"
    fx.mkdir()
    m = {"id": "fx", "kind": "positive", "language": "python", "graph": False}
    if status:
        m["status"] = status
    (fx / "meta.json").write_text(json.dumps(m), encoding="utf-8")
    return fx


def test_a_fixture_between_phases_is_building(tmp_path):
    assert is_building(_meta_only(tmp_path, status="building")) is True


@pytest.mark.parametrize("part", ["kb/00-brief.md", "checkpoint.md", "graphify-out/graph.json",
                                  "build/brief-session.jsonl"])
def test_a_finished_fixture_cannot_be_marked_building(tmp_path, part):
    """Otherwise "building" would be a way to dodge the order and audit checks."""
    fx = _meta_only(tmp_path, status="building")
    (fx / part).parent.mkdir(parents=True, exist_ok=True)
    (fx / part).write_text("x\n", encoding="utf-8")
    with pytest.raises(ValueError, match=re.escape(str(fx / "meta.json"))):
        is_building(fx)


def test_an_unknown_status_raises(tmp_path):
    fx = _meta_only(tmp_path, status="done-ish")
    with pytest.raises(ValueError, match=re.escape(str(fx / "meta.json"))):
        is_building(fx)


def test_a_building_fixture_cannot_be_loaded(tmp_path):
    fx = _valid_fixture(tmp_path, meta={"status": "building"})
    (fx / "checkpoint.md").unlink()
    import shutil as _sh
    _sh.rmtree(fx / "kb")
    with pytest.raises(ValueError, match=re.escape(str(fx / "meta.json"))):
        load_fixture(fx)


@pytest.mark.parametrize("fixture_dir", ALL_FIXTURES, ids=lambda p: p.name)
def test_every_finished_fixture_has_its_kb_and_loads(fixture_dir):
    if is_building(fixture_dir):
        assert not (fixture_dir / "kb").exists()
        pytest.skip(f"{fixture_dir.name} is between its work and brief phases")
    assert (fixture_dir / "kb" / "00-brief.md").is_file()
    assert (fixture_dir / "checkpoint.md").is_file()
    assert (fixture_dir / "build" / "brief-session.jsonl").is_file()
    load_fixture(fixture_dir)


# ---------------------------------------------------------------- expected.md bullets

@pytest.mark.parametrize("section, bad", [("Files", "- textstats/a.py"), ("Commands", "* make test")])
def test_a_bullet_without_backticks_raises_naming_its_line(tmp_path, section, bad):
    body = ("# Expected\n\n## Files\n- `a.py`\n\n## Commands\n- `make`\n")
    body = body.replace(f"## {section}\n", f"## {section}\n{bad}\n")
    fx = _valid_fixture(tmp_path, expected=body)
    line = body.splitlines().index(bad) + 1
    with pytest.raises(ValueError, match=re.escape(f"{fx / 'expected.md'}:{line}")):
        load_fixture(fx)


def test_bullets_in_prose_sections_are_not_the_answer_key(tmp_path):
    fx = _valid_fixture(tmp_path, expected="# Expected\n\n- prose bullet\n\n## Files\n- `a.py`\n")
    assert load_fixture(fx).expected.files == ["a.py"]
