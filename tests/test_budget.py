import pytest

from conftest import COMMANDS_DIR, SKILLS_DIR, baseline
from eval.budget import BudgetReport, measure_always_on, measure_commands
from eval.frontmatter import parse_frontmatter

# Every cap lives in eval/baseline.json (spec G1, anti-goal A1). Nothing here
# keeps its own copy: three test files used to, and one of them disagreed.


def _ceiling():
    return baseline()["ceiling_description_chars"]


def _skill(root, name, frontmatter_body):
    d = root / name
    d.mkdir()
    (d / "SKILL.md").write_text(f"---\n{frontmatter_body}\n---\n# body\n", encoding="utf-8")


def test_skill_count_within_cap():
    assert measure_always_on(SKILLS_DIR).skill_count <= baseline()["cap_skills"]


def test_the_caps_cannot_contradict_the_ceiling():
    """3 skills at a 400-character cap pass per-skill and bust the 900 ceiling.

    That is what shipped: test_skills.py had its own DESCRIPTION_CAP = 400 while
    the ceiling here was 900. This assertion makes the combination impossible
    rather than merely unlikely.
    """
    b = baseline()
    assert b["cap_skills"] * b["cap_per_skill_chars"] <= b["ceiling_description_chars"]


def test_the_published_measurement_is_the_live_one():
    """So the figure the README quotes cannot go stale in the baseline."""
    live = measure_always_on(SKILLS_DIR).total_description_chars
    assert baseline()["measured_description_chars"] == live


def test_total_description_chars_within_ceiling():
    assert measure_always_on(SKILLS_DIR).total_description_chars <= _ceiling()


def test_report_accounts_for_every_skill():
    r = measure_always_on(SKILLS_DIR)
    assert isinstance(r, BudgetReport)
    assert len(r.per_skill) == r.skill_count
    assert sum(r.per_skill.values()) == r.total_description_chars


def test_baseline_records_every_cap_in_one_place():
    base = baseline()
    assert base["ceiling_description_chars"] == 900
    assert base["cap_skills"] == 3
    assert base["cap_per_skill_chars"] == 300
    assert isinstance(base["measured_description_chars"], int)
    assert "characters" in base["note"] and "token" not in base["note"].lower()


def test_measure_counts_characters_of_each_description(tmp_path):
    _skill(tmp_path, "a", "name: a\ndescription: hello")
    _skill(tmp_path, "b", 'name: b\ndescription: "quoted text"')
    r = measure_always_on(tmp_path)
    assert r.per_skill == {"a": 5, "b": 11}
    assert (r.skill_count, r.total_description_chars) == (2, 16)


def test_when_to_use_is_rejected_not_silently_ignored(tmp_path):
    _skill(tmp_path, "a", "name: a\ndescription: hello\nwhen_to_use: " + "w" * 2000)
    with pytest.raises(ValueError, match="when_to_use"):
        measure_always_on(tmp_path)


def test_metadata_block_does_not_break_measurement(tmp_path):
    _skill(tmp_path, "a", "name: a\ndescription: hello\nmetadata:\n  origin: x\n  tags:\n    - y")
    assert measure_always_on(tmp_path).per_skill == {"a": 5}


def test_over_ceiling_is_detectable(tmp_path):
    _skill(tmp_path, "a", "name: a\ndescription: " + "x" * 1000)
    assert measure_always_on(tmp_path).total_description_chars > _ceiling()


def test_skill_without_a_description_fails_loudly(tmp_path):
    _skill(tmp_path, "a", "name: a")
    with pytest.raises(ValueError, match="description"):
        measure_always_on(tmp_path)


def test_directory_without_skill_md_fails_loudly(tmp_path):
    (tmp_path / "orphan").mkdir()
    with pytest.raises(ValueError, match="orphan"):
        measure_always_on(tmp_path)


# --- slash commands: their own ceiling (ruling R24) -------------------------------------

def test_commands_are_within_every_cap():
    b, r = baseline(), measure_commands(COMMANDS_DIR)
    assert r.command_count <= b["cap_commands"]
    assert max(r.per_command.values()) <= b["cap_per_command_chars"]
    assert r.total_description_chars <= b["ceiling_command_chars"]
    assert b["cap_commands"] * b["cap_per_command_chars"] <= b["ceiling_command_chars"]


def test_the_published_command_measurement_is_the_live_one():
    assert baseline()["measured_command_chars"] == measure_commands(COMMANDS_DIR).total_description_chars


def test_every_command_keeps_its_description_out_of_context():
    """The README's "expected cost is zero" rests on this one line of frontmatter."""
    for f in COMMANDS_DIR.glob("*.md"):
        assert parse_frontmatter(f)["disable-model-invocation"] == "true", f


def test_measure_commands_counts_characters_and_includes_subdirectories(tmp_path):
    (tmp_path / "a.md").write_text("---\ndescription: hello\n---\nbody\n", encoding="utf-8")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b.md").write_text('---\ndescription: "a: b"\n---\n', encoding="utf-8")
    r = measure_commands(tmp_path)
    assert (r.command_count, r.total_description_chars, r.per_command) == (2, 9, {"a": 5, "sub/b": 4})


@pytest.mark.parametrize("text", ["---\nmodel: x\n---\n", "no frontmatter\n"])
def test_a_command_without_a_description_fails_loudly(tmp_path, text):
    (tmp_path / "bad.md").write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match="bad.md"):
        measure_commands(tmp_path)


def test_an_empty_commands_directory_is_not_a_zero(tmp_path):
    with pytest.raises(ValueError, match="no command files"):
        measure_commands(tmp_path)
