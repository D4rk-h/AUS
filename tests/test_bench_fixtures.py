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

from bench.fixtures import Expected, Fixture, commit_time, load_fixture
from conftest import REPO_ROOT

GIT_ID = ["-c", "user.name=t", "-c", "user.email=t@t.invalid", "-c", "commit.gpgsign=false"]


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


def test_expected_was_committed_before_the_kb(first_fixture):
    # Review Focus 4: the brief must not have been written knowing the answer.
    assert commit_time(first_fixture / "expected.md") < commit_time(first_fixture / "kb")


def test_the_brief_writer_never_touched_the_answer_key(first_fixture):
    """The kb was written by a session whose workdir had no expected.md. Its full
    transcript is kept; if it so much as names the answer key, the build was not
    blind."""
    transcript = (first_fixture / "build" / "brief-session.jsonl").read_text(encoding="utf-8")
    assert transcript.strip(), "the brief session's transcript is missing"
    assert "expected.md" not in transcript
    assert "bench/fixtures" not in transcript.replace("\\\\", "/").replace("\\", "/")
    listing = json.loads((first_fixture / "meta.json").read_text(encoding="utf-8"))["brief_session"]["workdir_listing"]
    assert listing, "the brief session's workdir listing was not recorded"
    assert not any(Path(p).name == "expected.md" for p in listing)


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
