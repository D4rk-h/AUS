import json

import pytest

from conftest import BASELINE_PATH, SKILLS_DIR
from eval.budget import BudgetReport, measure_always_on

SKILL_CAP = 3  # spec G1, anti-goal A1


def _ceiling():
    return json.loads(BASELINE_PATH.read_text(encoding="utf-8"))["ceiling_description_chars"]


def _skill(root, name, frontmatter_body):
    d = root / name
    d.mkdir()
    (d / "SKILL.md").write_text(f"---\n{frontmatter_body}\n---\n# body\n", encoding="utf-8")


def test_skill_count_within_cap():
    assert measure_always_on(SKILLS_DIR).skill_count <= SKILL_CAP


def test_total_description_chars_within_ceiling():
    assert measure_always_on(SKILLS_DIR).total_description_chars <= _ceiling()


def test_report_accounts_for_every_skill():
    r = measure_always_on(SKILLS_DIR)
    assert isinstance(r, BudgetReport)
    assert len(r.per_skill) == r.skill_count
    assert sum(r.per_skill.values()) == r.total_description_chars


def test_baseline_records_a_ceiling_and_an_informational_measurement():
    base = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
    assert base["ceiling_description_chars"] == 900
    assert isinstance(base["measured_description_chars"], int)  # informational, never gated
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
