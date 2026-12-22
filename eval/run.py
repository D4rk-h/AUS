"""Print every AUS measurement. `python -m eval.run [project]`, from the repository root.

Exits 1 when a budget is exceeded or the guard misses or misfires, so it can gate a build.
"""

import json
import sys
from pathlib import Path

from eval.budget import measure_always_on, measure_commands
from eval.context_economy import cold_start_cost
from eval.guard_effectiveness import measure_guard

ROOT = Path(__file__).resolve().parent.parent


def main(project: str) -> int:
    base = json.loads((ROOT / "eval" / "baseline.json").read_text(encoding="utf-8"))
    skills, commands = measure_always_on(ROOT / "skills"), measure_commands(ROOT / "commands")
    print("Always-on size, in characters of description (not tokens)")
    print(f"  skills:   {skills.skill_count}, {skills.total_description_chars} of {base['ceiling_description_chars']}")
    print(f"  commands: {commands.command_count}, {commands.total_description_chars} of {base['ceiling_command_chars']}")

    g = measure_guard()
    print("Guard, over a fixed corpus that is read and never executed")
    for family, (caught, total) in g.per_family.items():
        print(f"  {family}: asked on {caught} of {total} dangerous calls")
    print(f"  ordinary calls left alone: {g.silent} of {g.safe}")
    for family, case in g.missed:
        print(f"  MISSED ({family}): {ascii(case)}")
    for case, prompt in g.false_positives:
        print(f"  FALSE POSITIVE: {ascii(case)}\n    {ascii(prompt)}")

    for case in g.leaks:
        print(f"  LEAKED A SECRET INTO ITS OWN PROMPT: {ascii(case)}")

    c = cold_start_cost(project)
    print(f"Cold-start size of {project}, in characters")
    print(f"  with kb/: {c.with_kb_chars}   without: {c.without_kb_chars}   ratio: {c.ratio}")

    within = (skills.total_description_chars <= base["ceiling_description_chars"]
              and commands.total_description_chars <= base["ceiling_command_chars"])
    return 0 if within and not (g.missed or g.false_positives or g.leaks) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "."))
