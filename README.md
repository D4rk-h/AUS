# AUS: Amazingly Useful Skill-set

A small Claude Code plugin for **context economy**. Large skill sets put many descriptions in front of the model every session, and their effect is hard to see. For scale: ECC 2.2.3 ships 314 skills (a count of `SKILL.md` files in its `skills/` directory). That is a property of large sets, not a criticism of that project, whose guard work AUS credits below. AUS stays small and ships a tool to measure its own size.

## The guard layer is not in this release

The design plans a stop-and-ask hook pack for destructive agent actions (force-push, PR merge, destructive SQL, secret and personal-data egress), plus `aus:using-aus`, `/aus-bootstrap`, `/aus-guard`, `/aus-sync` and a live A/B eval harness. **None of that exists yet.** This release gives you no protection against destructive agent actions. Do not install it expecting any.

## What has and has not been verified

- **Never run in a live session.** The plugin, its hooks and the install flow have never been exercised inside a live Claude Code session. Nothing here has been installed and used; it was verified by tests, direct invocations of the hook shim and end-to-end runs of the scripts. The hook behaviours and install command below are as designed and tested, not as experienced.
- **The eval measures file size, not behaviour.** No token saving and no behavioural effect has been demonstrated, because the live A/B harness is deferred. The numbers below say how much text is loaded, not whether the model does better or cheaper work.

## What is in this release

- `skills/knowledge-base/SKILL.md`: one skill that keeps a `kb/` folder of short notes, with `kb/00-brief.md` as the entry point.
- A SessionStart hook that injects `kb/00-brief.md`.
- A PreToolUse hook that denies the first raw file read of a session and points to `graphify query` instead.
- `eval/`: two measurements, described below.

## The two hooks

**`SessionStart` injects the brief, under two caps.** When `kb/00-brief.md` exists, the hook puts it into the session before your first message. It injects at most **60 lines and at most 8192 bytes** of it, whichever comes first, and stops reading the file there. A brief over either cap arrives truncated with a notice saying which cap it hit; the notice does not say how much was left out, because the hook does not read the rest to find out. The bound is in bytes as well as lines because 60 lines can be one 2 MB line, and because the file is read before any locale is guaranteed to be set up. AUS's own source header and truncation notice are added on top of those 8192 bytes and are a few hundred bytes more.

**That brief is repository content, and it arrives before you say anything.** `kb/` is meant to be committed, and the skill tells you to commit it. So installing AUS means any repository you open can put text of its choosing into your session before your first message, and that text is not always written by the person opening the session. The injected block is prefixed with a header naming its source and saying it is data rather than an instruction; read it that way. It comes from your own working tree by design, which is why this is a disclosure and not a defect, but it is worth knowing before you clone a stranger's repository with AUS installed.

**Known limitation: a brief that is not valid UTF-8 injects nothing.** The hook escapes the brief using shell builtins only, because a `SessionStart` hook can be spawned before `PATH` is usable; that leaves it no cheap way to validate UTF-8. A brief containing invalid UTF-8 bytes therefore produces a payload Claude Code cannot parse, so the injection is dropped — silently, exit 0, with nothing on stderr, every session. The brief is written by AUS's own skill, so UTF-8 is the expected case, but if an existing brief never appears in a session, check its encoding first. Truncation at the byte cap does not cause this: a cut landing inside a multi-byte character is walked back to a character boundary.

**`PreToolUse` denies the first raw read of a session.** When `graphify-out/graph.json` exists, the first `Read`, `Glob` or `Grep` of a session is denied exactly once, with a reason that starts with `[AUS]` and says to run `graphify query` instead. Repeat the original call and it goes through. It never fires on the knowledge base's own paths (`kb/`, `graphify-out/`, `.kb-archive/`, `checkpoint.md`), never on paths outside the project, and it allows the operation whenever anything is unexpected — no graph, a malformed payload, state it cannot write, any error at all.

**How to switch a hook off.** Claude Code has no per-hook toggle, so these are the real options and there is no fourth:

1. **Remove the registration.** Delete the `SessionStart` or `PreToolUse` entry from `hooks/hooks.json` in the installed plugin directory. This is per-machine and editing an installed plugin is not a supported workflow, so a plugin update may put it back.
2. **Take away what it acts on.** The `SessionStart` hook does nothing without `kb/00-brief.md`; the `PreToolUse` hook does nothing without `graphify-out/graph.json`. Both are per-project and need no plugin surgery.
3. **Uninstall AUS** with `/plugin`.

AUS deliberately ships no setting that disables a hook while leaving it registered, and this release has no slash command to do it either.

## The always-on budget, measured

Only skill descriptions load every session; skill bodies load on demand. This release has 1 skill with 296 characters of description. AUS commits to a cap of 3 skills, 300 characters of description each and a ceiling of 900 characters in total, and the test suite fails above any of them. The three numbers are kept consistent by a test: 3 x 300 is exactly the 900 ceiling, so a second skill means shortening the first.

| | skills | description characters |
|---|---|---|
| AUS (this release) | 1 | 296 |
| AUS (cap and ceiling) | 3 | ceiling of 900 characters |
| superpowers 7.0.2 | 15 | 2317 (mean 154, max 375) |

AUS is not a smaller replacement for superpowers: it is added on top of it, because AUS delegates the development loop to it. The footprint of the recommended setup is 2317 + 296 = 2613 characters, which is more than superpowers alone. The 296 on its own is about 13% of 2317 (the ceiling, 900, would be about 39%), but that share will grow as the guard, the slash commands and `aus:using-aus` ship, so the current number is partly an artifact of what is not built yet, not a permanent property.

The superpowers numbers come from running the same `eval/budget.py` over its installed `skills/` directory. They are specific to version 7.0.2 and will drift, because AUS deliberately does not pin superpowers (see below).

What the figure counts, exactly:

- It counts skill descriptions only.
- It is measured in characters, which are not tokens. No tokenizer ships in the Python standard library, so characters are a proxy, and the ratio between two sets is more trustworthy than any single number.
- A skill's `name` is also always-on and is not counted. The three-skill cap bounds how many names there are, not how long they are.
- When AUS later adds slash commands, their descriptions are also always-on and are not in this figure.

Measure it yourself, from the repository root (the `eval` package is not installed, so it is imported from the working directory):

```
python -c "from eval.budget import measure_always_on; print(measure_always_on('skills'))"
```

## Measuring context economy on your own project

`eval/context_economy.py` compares the characters Claude would read to orient itself without a knowledge base (the project's tracked files) against with one (`kb/00-brief.md`). Run it from the repository root too, for the same reason:

```python
from eval.context_economy import cold_start_cost
print(cold_start_cost("path/to/your/project"))
```

`ratio` is `None` when it is not comparable, for example when there is no `kb/`. That is not a failure, it means "not comparable". Sizes are characters, and the "without" side is an upper bound on what a session reads, not a measurement of what it did read.

**This repository is not a useful subject for it, so no figure from it is published here.** It has no `kb/`, so there is nothing to compare, and its baseline is dominated by the licence file plus a few documentation and skill files, which says nothing about a real codebase. Run it on your own project.

## What AUS delegates, and why

AUS reimplements none of the development loop. Brainstorming, planning, TDD, debugging and review come from **superpowers**, which AUS co-lists in its marketplace. Duplicating a maintained set would add descriptions, which is the problem AUS exists to avoid.

**Supply-chain trade-off.** `marketplace.json` lists superpowers from Jesse Vincent's repository unpinned, on purpose, so you track his maintained releases instead of a snapshot AUS would have to keep bumping. This means the co-listed plugin is fetched from Jesse Vincent's repository at install time, and AUS does not pin it. Review what you install.

## Install

In Claude Code (the only supported target in this release):

```
/plugin marketplace add D4rk-h/AUS
```

then install `aus`, and `superpowers` if you want the development loop. The knowledge-base skill depends on graphify, which you install yourself with `pip install graphifyy` (a plugin cannot pip-install for you). AUS depends on it and never vendors it.

**Do not also run `graphify claude install`.** graphify ships a pre-Glob/Grep nudge of its own, and with `--strict` it stops the first raw file read: the same job as AUS's `PreToolUse` hook. Install both and you get two redirects on the same read, which is noise, and noise is what gets a gate switched off (anti-goal A3). AUS's hook supersedes graphify's here, because it is the one with tests behind it: it fires exactly once per session, exempts the knowledge base's own paths, stays inside the project root, and allows the operation on any unexpected condition. If you would rather keep graphify's, remove the `PreToolUse` entry from AUS's `hooks/hooks.json` first, so only one of the two is active. `graphify claude install` also writes a reminder into `CLAUDE.md`, which is independent of the redirect and harmless.

## Known limitation: no migration from the original skills

The knowledge-base skill uses English note keys and `F-` for findings. The author's original Spanish skills used `H-` (*hallazgo*). AUS does not migrate an existing Spanish-format `kb/`. The author's `checkpoint-md` and `checkpoint-kb` skills remain installed and untouched, so existing projects keep working on those.

## Run the tests

```
pip install -r requirements-dev.txt
bash scripts/run-tests
```

Run these from the repository root: `requirements-dev.txt` is a relative path. `scripts/run-tests` itself works from anywhere, because it changes to the repository root first. It resolves a Python interpreter (`python3` or `python`, whichever the host has), runs `pytest tests -q`, then `bash tests/test_session_start.sh`, and exits non-zero if either fails. `pyproject.toml` anchors pytest to this repository, so `scripts/run-tests`, and pytest runs given paths inside the repository, work from any directory. A bare `pytest` run from elsewhere (your home directory, say) with no path would still adopt that directory's config. The budget tests are a build gate: `.github/workflows/tests.yml` runs `scripts/run-tests` on every push and pull request, so exceeding the skill cap or the description ceiling fails CI rather than passing unnoticed.

## How this repository is built

`docs/conventions.md` states the rules the code is held to: hooks fail open and
silent, evals and the build fail loud, where the line between them is and the one
place it is deliberately bent, where the constants live, and the standing rule
that a test which would still pass after the behaviour is removed is decoration.
Read it before changing a hook.

## Credits

- **superpowers**, by Jesse Vincent (obra), MIT: [github.com/obra/superpowers](https://github.com/obra/superpowers). Co-listed here and relied on for the whole development loop. `hooks/run-hook.cmd` is vendored from it under MIT with its attribution header intact (see `NOTICE`).
- **graphify**, by Safi Shamsi, PyPI package `graphifyy`: [github.com/sponsors/safishamsi](https://github.com/sponsors/safishamsi). You install it yourself with `pip install graphifyy`; AUS never vendors it. If it is useful to you, consider sponsoring him.
- **ECC**, by Affaan Mustafa, MIT: [github.com/affaan-m/ECC](https://github.com/affaan-m/ECC). Prior art for the guard hook design and the direct inspiration for the eval harness.
- **checkpoint-md / checkpoint-kb**, by D4rk-h. The knowledge-base skill is a port and generalisation of these.

AUS is licensed under AGPL-3.0 (see `LICENSE`).
