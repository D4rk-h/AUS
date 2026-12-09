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


def test_bare_project_reports_zero_rather_than_dividing_by_zero(tmp_path):
    r = cold_start_cost(tmp_path)
    assert (r.with_kb_chars, r.without_kb_chars, r.ratio) == (0, 0, 0.0)


def test_kb_without_a_brief_is_malformed_and_raises_naming_the_path(tmp_path):
    _write(tmp_path / "kb" / "history.md", "h" * 10)
    with pytest.raises(ValueError, match="kb"):
        cold_start_cost(tmp_path)


def test_bare_project_still_returns_zero_when_no_kb_dir(tmp_path):
    assert cold_start_cost(tmp_path).ratio == 0.0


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
