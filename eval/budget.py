"""Always-on context budget: how many characters of skill description load every session.

Only a skill's description (plus ``when_to_use``, which Claude Code appends to it in the
skill listing) is always on; the body loads on demand. Sizes are in characters, not
tokens: no tokenizer ships in the standard library.
"""

from dataclasses import dataclass
from pathlib import Path

from eval.frontmatter import parse_frontmatter

ALWAYS_ON_FIELDS = ("description", "when_to_use")


@dataclass
class BudgetReport:
    skill_count: int
    total_description_chars: int
    per_skill: dict[str, int]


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
        per_skill[d.name] = sum(len(fm.get(f, "")) for f in ALWAYS_ON_FIELDS)
    return BudgetReport(len(per_skill), sum(per_skill.values()), per_skill)
