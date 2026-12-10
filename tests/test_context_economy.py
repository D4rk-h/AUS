import os
import re
import subprocess

import pytest

import eval.context_economy as ce
from eval.context_economy import CostReport, cold_start_cost


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="")


def expected_brief_plus_three_notes(project):
    """Test arithmetic: brief + the three largest other notes, from the fixture."""
    kb = project / "kb"
    brief = len((kb / "00-brief.md").read_text(encoding="utf-8"))
    others = sorted(
        (len(p.read_text(encoding="utf-8")) for p in kb.rglob("*.md") if p.name != "00-brief.md"),
        reverse=True,
    )
    return brief + sum(others[:3])


@pytest.fixture
def project_with_kb(tmp_path):
    _write(tmp_path / "kb" / "00-brief.md", "b" * 100)
    _write(tmp_path / "kb" / "history.md", "h" * 10)
    _write(tmp_path / "kb" / "decisions" / "D-001-a.md", "d" * 500)
    _write(tmp_path / "kb" / "findings" / "F-001-b.md", "f" * 300)
    _write(tmp_path / "kb" / "files.md", "x" * 200)
    _write(tmp_path / "kb" / "glossary.md", "g" * 20)
    _write(tmp_path / "checkpoint.md", "c" * 5000)
    _write(tmp_path / "src" / "app.py", "s" * 4000)
    return tmp_path


@pytest.fixture
def project_with_checkpoint_only(tmp_path):
    _write(tmp_path / "checkpoint.md", "c" * 1234)
    _write(tmp_path / "src" / "app.py", "s" * 9999)
    return tmp_path


def test_with_kb_counts_brief_plus_three_notes(project_with_kb):
    r = cold_start_cost(project_with_kb)
    assert r.with_kb_chars == expected_brief_plus_three_notes(project_with_kb) == 1100


def test_three_largest_notes_not_smallest(project_with_kb):
    # 500 + 300 + 200 chosen; the 20- and 10-char notes are left out.
    assert cold_start_cost(project_with_kb).with_kb_chars == 100 + 500 + 300 + 200


def test_without_kb_counts_the_whole_checkpoint(project_with_checkpoint_only):
    r = cold_start_cost(project_with_checkpoint_only)
    assert r.without_kb_chars == (project_with_checkpoint_only / "checkpoint.md").stat().st_size


def test_without_kb_falls_back_to_source_files_excluding_kb(tmp_path):
    _write(tmp_path / "src" / "a.py", "a" * 70)
    _write(tmp_path / "README.md", "r" * 30)
    _write(tmp_path / "kb" / "00-brief.md", "b" * 40)
    _write(tmp_path / ".git" / "config", "g" * 999)
    (tmp_path / "logo.png").write_bytes(b"\x89PNG\x00\xff\xfe")
    r = cold_start_cost(tmp_path)
    assert r.without_kb_chars == 100
    assert r.with_kb_chars == 40


def test_ratio_is_reported_and_below_one_for_a_realistic_project(project_with_kb):
    r = cold_start_cost(project_with_kb)
    assert isinstance(r, CostReport)
    assert 0 < r.ratio < 1
    assert r.ratio == r.with_kb_chars / r.without_kb_chars


def test_bare_project_is_not_comparable_rather_than_dividing_by_zero(tmp_path):
    r = cold_start_cost(tmp_path)
    assert (r.with_kb_chars, r.without_kb_chars, r.ratio) == (0, 0, None)
    assert r.kb_present is False


def test_kb_without_a_brief_is_malformed_and_raises_naming_the_path(tmp_path):
    _write(tmp_path / "kb" / "history.md", "h" * 10)
    with pytest.raises(ValueError, match=re.escape(str(tmp_path / "kb"))):
        cold_start_cost(tmp_path)


def test_ratio_is_never_zero_and_none_marks_each_incomparable_case(tmp_path_factory):
    # 1. bare project
    bare = tmp_path_factory.mktemp("bare")
    # 2. no kb/, real source
    nokb = tmp_path_factory.mktemp("nokb")
    _write(nokb / "a.py", "a" * 50)
    # 3. kb/ with an empty brief and no notes, real source
    emptybrief = tmp_path_factory.mktemp("emptybrief")
    _write(emptybrief / "kb" / "00-brief.md", "")
    _write(emptybrief / "a.py", "a" * 50)
    # 4. kb/ with no checkpoint and no source
    nosrc = tmp_path_factory.mktemp("nosrc")
    _write(nosrc / "kb" / "00-brief.md", "b" * 20)
    reports = [cold_start_cost(p) for p in (bare, nokb, emptybrief, nosrc)]
    assert [r.ratio for r in reports] == [None] * 4
    assert [r.kb_present for r in reports] == [False, False, True, True]


def test_non_utf8_brief_or_checkpoint_raises_instead_of_counting_zero(tmp_path):
    _write(tmp_path / "kb" / "00-brief.md", "b")
    (tmp_path / "kb" / "00-brief.md").write_bytes(b"\xff\xfe\x80")
    with pytest.raises(ValueError, match=re.escape(str(tmp_path / "kb" / "00-brief.md"))):
        cold_start_cost(tmp_path)
    other = tmp_path / "other"
    (other).mkdir()
    (other / "checkpoint.md").write_bytes(b"\xff\xfe\x80")
    with pytest.raises(ValueError, match="checkpoint.md"):
        cold_start_cost(other)


def test_skipped_files_are_counted_not_silent(tmp_path):
    _write(tmp_path / "kb" / "00-brief.md", "b" * 5)
    (tmp_path / "kb" / "bad.md").write_bytes(b"\xff\xfe\x80")
    _write(tmp_path / "a.py", "a" * 9)
    (tmp_path / "logo.png").write_bytes(b"\x89PNG\x00\xff")
    r = cold_start_cost(tmp_path)
    assert (r.with_kb_skipped, r.without_kb_skipped) == (1, 1)


def test_top_contributors_are_reported_largest_first(tmp_path):
    for i, n in enumerate([10, 70, 30, 50, 20, 60, 40]):
        _write(tmp_path / f"f{i}.txt", "x" * n)
    top = cold_start_cost(tmp_path).without_kb_top
    assert top == [("f1.txt", 70), ("f5.txt", 60), ("f3.txt", 50), ("f6.txt", 40), ("f2.txt", 30)]


def test_git_timeout_falls_back_to_walk_with_a_distinct_marker(tmp_path, monkeypatch):
    _write(tmp_path / "a.py", "a" * 12)

    def hang(*a, **k):
        assert k["stdin"] is subprocess.DEVNULL and k["timeout"] > 0
        raise subprocess.TimeoutExpired(a[0], k["timeout"])

    monkeypatch.setattr(ce.subprocess, "run", hang)
    r = cold_start_cost(tmp_path)
    assert (r.without_kb_chars, r.without_kb_source) == (12, "walk-git-abandoned")


def test_empty_git_index_falls_back_to_walk(tmp_path):
    _git(tmp_path, "init", "-q")
    _write(tmp_path / "a.py", "a" * 12)  # untracked
    r = cold_start_cost(tmp_path)
    assert (r.without_kb_chars, r.without_kb_source) == (12, "walk-git-empty")


def _link_dir(link, target):
    """Make `link` a directory link to `target`, or skip if the host forbids it."""
    try:
        os.symlink(str(target), str(link), target_is_directory=True)
        return
    except (OSError, NotImplementedError, AttributeError):
        pass
    if os.name != "nt":
        pytest.skip("cannot create a directory symlink here")
    # Windows symlinks need a privilege; a junction does not.
    r = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)],
                       capture_output=True, text=True)
    if r.returncode != 0 or not os.path.isdir(str(link)):
        pytest.skip("cannot create a directory link here")


def test_a_symlink_cycle_terminates_instead_of_looping_forever(tmp_path):
    _write(tmp_path / "src" / "a.py", "a" * 10)
    _link_dir(tmp_path / "src" / "loop", tmp_path)
    # Without the visited set the walk recurses into itself. Measured: it does
    # NOT hang here -- it fails in under a second once the repeated path exceeds
    # the OS limit -- so the assertions below, not a timeout, are what catch it.
    # The workflow sets timeout-minutes so that a real hang fails CI anyway.
    files = ce._walk_files(tmp_path)
    assert [p.name for p in files] == ["a.py"]
    assert cold_start_cost(tmp_path).without_kb_chars == 10


def test_a_symlink_to_a_sibling_is_still_followed_once(tmp_path):
    _write(tmp_path / "src" / "a.py", "a" * 10)
    _write(tmp_path / "other" / "b.py", "b" * 5)
    _link_dir(tmp_path / "src" / "to_other", tmp_path / "other")
    total = cold_start_cost(tmp_path).without_kb_chars
    assert total in (15, 20)  # 20 if b.py is reached through both paths, 15 if once
    assert total != 10, "the linked directory was skipped entirely"


def test_kb_paths_are_excluded_at_the_top_level_only_in_the_walk(tmp_path):
    # Top-level kb/ and graphify-out/ are the knowledge base and are excluded.
    _write(tmp_path / "kb" / "00-brief.md", "b" * 40)
    _write(tmp_path / "graphify-out" / "graph.json", "g" * 400)
    # A directory called kb deep in a source tree is the user's own code.
    _write(tmp_path / "src" / "kb" / "store.txt", "s" * 7)
    _write(tmp_path / "src" / "graphify-out" / "x.txt", "x" * 3)
    r = cold_start_cost(tmp_path)
    assert (r.without_kb_chars, r.without_kb_source) == (10, "walk")


def test_git_and_walk_exclude_kb_paths_at_the_same_depth(tmp_path):
    """The two listings disagreed: git excluded top level, the walk any depth."""
    _write(tmp_path / "src" / "kb" / "store.txt", "s" * 7)
    _write(tmp_path / "kb" / "00-brief.md", "b" * 40)
    walked = cold_start_cost(tmp_path).without_kb_chars
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", "src", "kb")
    tracked = cold_start_cost(tmp_path)
    assert (tracked.without_kb_source, tracked.without_kb_chars) == ("git", walked) == ("git", 7)


def test_walk_excludes_generated_directories(tmp_path):
    _write(tmp_path / "src" / "a.py", "a" * 10)
    for d in ("dist", "build", "target", "out", "coverage"):
        _write(tmp_path / d / "gen.js", "g" * 500)
    r = cold_start_cost(tmp_path)
    assert (r.without_kb_chars, r.without_kb_source) == (10, "walk")


def _git(path, *args):
    subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True)


def test_git_repo_counts_only_tracked_files_and_reports_git(tmp_path):
    _git(tmp_path, "init", "-q")
    _write(tmp_path / "src" / "a.py", "a" * 10)
    _write(tmp_path / "kb" / "00-brief.md", "b" * 5)
    _write(tmp_path / "dist" / "gen.js", "g" * 500)  # untracked
    _write(tmp_path / "tracked_build" / "x.txt", "x" * 7)  # tracked, not in walk skip list
    _git(tmp_path, "add", "src", "kb", "tracked_build")
    r = cold_start_cost(tmp_path)
    assert (r.without_kb_chars, r.without_kb_source) == (17, "git")


def test_subdirectory_of_a_repo_falls_back_to_walk(tmp_path):
    _git(tmp_path, "init", "-q")
    sub = tmp_path / "proj"
    _write(sub / "a.py", "a" * 10)
    assert cold_start_cost(sub).without_kb_source == "walk"


def test_source_label_for_checkpoint(project_with_checkpoint_only):
    assert cold_start_cost(project_with_checkpoint_only).without_kb_source == "checkpoint"


def test_docstring_admits_query_output_is_excluded_and_understates():
    doc = " ".join((ce.__doc__ or "").split()).lower()
    assert "excludes the text ``graphify query`` itself prints" in doc
    assert "understates the with-knowledge-base side" in doc
    assert "characters, not tokens" in doc
    assert "task 3's always-on skill-description cost" in doc
    assert "0.0 is never returned" in doc
