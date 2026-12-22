"""Always-on context budget: how many characters of description load every session.

Skills and slash commands are measured separately, because they are written to
different ends: a skill's description has to carry the trigger that makes the model
use it, a command's only has to remind the person typing it.

Only a skill's description is budgeted; the body loads on demand. (``name`` is also
listed but is a few characters, bounded by the three-skill cap, and is not counted.) Sizes are in characters, not
tokens: no tokenizer ships in the standard library.
"""

from dataclasses import dataclass
from pathlib import Path

from eval.frontmatter import parse_frontmatter


@dataclass
class BudgetReport:
    skill_count: int
    total_description_chars: int
    per_skill: dict[str, int]


@dataclass
class CommandReport:
    command_count: int
    total_description_chars: int
    per_command: dict[str, int]


def measure_commands(commands_dir: Path) -> CommandReport:
    """Description sizes of a plugin's commands/ directory.

    Counted whether or not the command sets `disable-model-invocation: true`. The
    Claude Code docs say such a description stays out of context, so for a command
    that sets it this is the worst case, not the expected cost.
    """
    per_command: dict[str, int] = {}
    for f in sorted(Path(commands_dir).rglob("*.md")):
        description = parse_frontmatter(f).get("description", "")
        if not description.strip():
            raise ValueError(f"{f}: missing or empty description")
        per_command[f.relative_to(commands_dir).with_suffix("").as_posix()] = len(description)
    if not per_command:
        raise ValueError(f"{commands_dir}: no command files")
    return CommandReport(len(per_command), sum(per_command.values()), per_command)


def measure_always_on(skills_dir: Path) -> BudgetReport:
    per_skill: dict[str, int] = {}
    for d in sorted(Path(skills_dir).iterdir()):
        if not d.is_dir():
            continue
        skill_md = d / "SKILL.md"
        if not skill_md.is_file():
            raise ValueError(f"{d}: skill directory has no SKILL.md")
        fm = parse_frontmatter(skill_md)
        if not fm.get("description", "").strip():
            raise ValueError(f"{skill_md}: missing or empty description")
        per_skill[d.name] = len(fm["description"])
    return BudgetReport(len(per_skill), sum(per_skill.values()), per_skill)
