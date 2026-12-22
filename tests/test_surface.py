"""The router, the guard skill and the three commands: they must point at real things."""

import re
import shutil
import subprocess

import pytest

from aus_hooks import guard_rules
from conftest import COMMANDS_DIR, REPO_ROOT, SKILLS_DIR
from eval.frontmatter import parse_frontmatter

SURFACE = sorted(SKILLS_DIR.glob("*/SKILL.md")) + sorted(COMMANDS_DIR.glob("*.md"))


def read(path):
    return path.read_text(encoding="utf-8")


def skill(name):
    return read(SKILLS_DIR / name / "SKILL.md")


def label(path):
    return f"{path.parent.name}/{path.name}"


def test_the_surface_is_exactly_what_the_design_allows():
    assert {p.name for p in SKILLS_DIR.iterdir()} == {"using-aus", "knowledge-base", "guard"}
    assert {p.name for p in COMMANDS_DIR.iterdir()} == {"aus-bootstrap.md", "aus-sync.md", "aus-eval.md"}


@pytest.mark.parametrize("path", SURFACE, ids=label)
def test_frontmatter_is_valid_yaml_and_agrees_with_our_reader(path):
    """An unquoted ": " inside a description is invalid YAML and reads fine to a line parser."""
    import yaml
    head = read(path).split("---\n")[1]
    assert yaml.safe_load(head)["description"] == parse_frontmatter(path)["description"]


@pytest.mark.parametrize("path", SURFACE, ids=label)
def test_every_aus_name_and_plugin_path_mentioned_exists(path):
    text = read(path)
    for name in re.findall(r"\baus:([a-z][a-z-]+)", text):
        assert (SKILLS_DIR / name).is_dir() or (COMMANDS_DIR / f"{name}.md").is_file(), name
    for name in re.findall(r"`/(aus-[a-z]+)`", text):
        assert (COMMANDS_DIR / f"{name}.md").is_file(), name
    for rel in re.findall(r"\$\{CLAUDE_PLUGIN_ROOT\}/([\w./-]+)", text):
        assert (REPO_ROOT / rel).is_file(), rel


def test_the_router_dispatches_every_stage_and_restates_none():
    body = skill("using-aus")
    for target in ("superpowers:brainstorming", "superpowers:writing-plans", "superpowers:test-driven-development",
                   "superpowers:systematic-debugging", "superpowers:requesting-code-review",
                   "superpowers:finishing-a-development-branch", "aus:knowledge-base", "aus:guard"):
        assert f"`{target}`" in body, target
    assert len(body) < 4000, "a router this long is duplicating what it routes to"


def test_the_guard_skill_is_complete_advice_without_the_hook():
    body = skill("guard")
    assert "That is the rule whether or not anything else reminds you" in body
    assert "Its silence is not permission" in body
    for family in guard_rules.FAMILIES:
        assert f"| `{family}` |" in body, family
    assert "**not a sandbox**" in body
    assert "Do not retry another way" in body
    assert "Only at the user's request" in body


def test_bootstrap_offers_and_never_edits_silently():
    body = read(COMMANDS_DIR / "aus-bootstrap.md")
    assert "Edit nothing the user has not agreed to in this conversation" in body
    for step in ("graphifyy", "`kb/`", "`CLAUDE.md` block", "`permissions.deny`", "superpowers"):
        assert step in body, step
    assert "never replacing it" in body
    assert "`kb/` and `checkpoint.md` included" in body
    assert "Typing this command is not that agreement" in body


@pytest.mark.skipif(not shutil.which("bash"), reason="bash not available")
def test_the_eval_command_runs_from_another_directory(tmp_path):
    (tmp_path / "a.txt").write_text("hello", encoding="utf-8")
    done = subprocess.run([shutil.which("bash"), (REPO_ROOT / "scripts" / "run-evals").as_posix(), tmp_path.as_posix()],
                          capture_output=True, text=True, cwd=tmp_path)
    assert done.returncode == 0, done.stdout + done.stderr
    for heading in ("Always-on size", "Guard, over a fixed corpus", "Cold-start size", "ratio: None"):
        assert heading in done.stdout
