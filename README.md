# AUS: Amazingly Useful Skill-set

A small Claude Code plugin for **context economy**. Large skill sets load hundreds of descriptions into every session (one popular set ships 314 skills), and their effect is hard to see. AUS stays small and ships the tool to measure itself.

## The guard layer is not in this release

The design plans a stop-and-ask hook pack for destructive agent actions (force-push, PR merge, destructive SQL, secret and personal-data egress), plus `aus:using-aus`, `/aus-bootstrap`, `/aus-guard`, `/aus-sync` and a live A/B eval harness. **None of that exists yet.** This release gives you no protection against destructive agent actions. Do not install it expecting any.

## What is in this release

- `skills/knowledge-base/SKILL.md`: one skill that keeps a `kb/` folder of short notes, with `kb/00-brief.md` as the entry point.
- A SessionStart hook that injects `kb/00-brief.md`.
- A PreToolUse hook that denies the first raw file read of a session and points to `graphify query` instead.
- `eval/`: two measurements, described below.

## The always-on budget, measured

Only skill descriptions load every session; skill bodies load on demand. This release has 1 skill with 296 characters of description. AUS commits to a cap of 3 skills and a ceiling of 900 characters of description in total, and the test suite fails above either.

| | skills | description characters |
|---|---|---|
| AUS (this release) | 1 | 296 |
| AUS (cap and ceiling) | 3 | ceiling of 900 characters |
| superpowers 7.0.2 | 15 | 2317 (mean 154, max 375) |

So AUS measures about 13% of the superpowers figure today (296 of 2317) and is allowed at most about 39% (900 of 2317), with a fifth of the skills at the cap. The superpowers numbers come from running the same `eval/budget.py` over its installed `skills/` directory.

What the figure counts, exactly:

- It counts skill descriptions only.
- It is measured in characters, which are not tokens. No tokenizer ships in the Python standard library, so characters are a proxy, and the ratio between two sets is more trustworthy than any single number.
- A skill's `name` is also always-on and is not counted. The three-skill cap bounds how many names there are, not how long they are.
- When AUS later adds slash commands, their descriptions are also always-on and are not in this figure.

Measure it yourself: `python -c "from eval.budget import measure_always_on; print(measure_always_on('skills'))"`.

## Measuring context economy on your own project

`eval/context_economy.py` compares the characters Claude would read to orient itself without a knowledge base (the project's tracked files) against with one (`kb/00-brief.md`):

```python
from eval.context_economy import cold_start_cost
print(cold_start_cost("path/to/your/project"))
```

`ratio` is `None` when it is not comparable, for example when there is no `kb/`. That is not a failure. Sizes are characters, and the "without" side is an upper bound on what a session reads, not a measurement of what it did read.

**This repository is not a useful subject for it, so no figure from it is published here.** It has no `kb/`, so there is nothing to compare, and its baseline is dominated by the licence file plus a few documentation and skill files, which says nothing about a real codebase. Run it on your own project.

## What AUS delegates, and why

AUS reimplements none of the development loop. Brainstorming, planning, TDD, debugging and review come from **superpowers**, which AUS co-lists in its marketplace. Duplicating a maintained set would add descriptions, which is the problem AUS exists to avoid.

**Supply-chain trade-off.** `marketplace.json` lists superpowers from Jesse Vincent's repository unpinned, on purpose, so you track his maintained releases instead of a snapshot AUS would have to keep bumping. This means the co-listed plugin is fetched from Jesse Vincent's repository at install time, and AUS does not pin it. Review what you install.

## Install

In Claude Code (the only supported target in this release):

```
/plugin marketplace add D4rk-h/AUS
```

then install `aus`, and `superpowers` if you want the development loop. The knowledge-base skill depends on graphify (`pip install graphifyy`), which is installed as a dependency and never vendored.

## Known limitation: no migration from the original skills

The knowledge-base skill uses English note keys and `F-` for findings. The author's original Spanish skills used `H-` (*hallazgo*). AUS does not migrate an existing Spanish-format `kb/`. The author's `checkpoint-md` and `checkpoint-kb` skills remain installed and untouched, so existing projects keep working on those.

## Run the tests

```
pip install -r requirements-dev.txt
bash scripts/run-tests
```

This runs `python -m pytest tests -q`, then `bash tests/test_session_start.sh`, and exits non-zero if either fails. `pyproject.toml` anchors pytest to this repository, so it works from any directory. The budget tests are a build gate.

## Credits

- **superpowers**, by Jesse Vincent (obra), MIT: [github.com/obra/superpowers](https://github.com/obra/superpowers). Co-listed here and relied on for the whole development loop. `hooks/run-hook.cmd` is vendored from it under MIT with its attribution header intact (see `NOTICE`).
- **graphify**, by Safi Shamsi, PyPI package `graphifyy`: [github.com/sponsors/safishamsi](https://github.com/sponsors/safishamsi). Installed as a dependency, never vendored. If it is useful to you, consider sponsoring him.
- **ECC**, by Affaan Mustafa, MIT: [github.com/affaan-m/ECC](https://github.com/affaan-m/ECC). Prior art for the guard hook design and the direct inspiration for the eval harness.
- **checkpoint-md / checkpoint-kb**, by D4rk-h. The knowledge-base skill is a port and generalisation of these.

AUS is licensed under AGPL-3.0 (see `LICENSE`).
