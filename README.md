# AUS: Amazingly Useful Skill-set

A small Claude Code plugin for **context economy**. Large skill sets put many descriptions in front of the model every session, and their effect is hard to see. For scale: ECC 2.2.3 ships 314 skills (a count of `SKILL.md` files in its `skills/` directory). That is a property of large sets, not a criticism of that project, whose guard work AUS credits below. AUS stays small and ships a tool to measure its own size.

## The guard: what it covers and what it does not

A `PreToolUse` hook stops and **asks you** before an action that is hard or impossible to undo. It never refuses on its own and never approves on your behalf. Each prompt starts with `[AUS guard]` and names the action, its target and whether it can be undone.

**It is a tripwire for common destructive commands, not a sandbox.** It reads the command about to run and recognises known shapes. It does not contain anything, and a determined or unusual command gets past it. Keep your backups, your branch protection and your permission rules.

| Family | It asks before | It does not see |
|---|---|---|
| Version control | force-push, `--force-with-lease` included; push to the default branch; `gh pr merge`, and a local `git merge` while on the default branch; `git branch -D`; deleting a remote branch, a release or a repository; `git reset --hard`; discarding every change (`git checkout -- .`, `git restore .`); `git stash clear`; `git worktree remove --force`; `git filter-branch`, `git reflog expire`; making a GitHub repository public | `git branch -d`, which git itself guards; discarding named files or directories, `git checkout HEAD -- <dir>` included; `git stash drop`; `git rebase`; `git pull` of another branch; `git update-ref -d` |
| Filesystem | recursive deletes; `find -delete`, `xargs rm` and piped `Remove-Item`; `git clean -f`; `rsync --delete`; `shred`; `truncate -s 0`; writes outside the workspace through the file tools, a redirect or `tee` | a plain `rm` of named files or a glob; `cp`, `mv` or a `>` redirect over an existing file; disk tools; files inside a container |
| Data | `DROP` of a table, schema, database or column; `TRUNCATE`; `DELETE` and `UPDATE` without `WHERE`; common database resets; common migration tools pointed at a non-local database URL; `docker compose down -v` and volume deletion; `terraform destroy`; `kubectl delete namespace`; recursive `aws s3 rm`; deleting an RDS or DynamoDB database | writing a migration file that contains `DROP TABLE`, and running one through a script such as `npm run migrate`; SQL run from a program, a console or an MCP server; Redis keys deleted one by one, `xargs redis-cli DEL` included; other cloud and cluster deletions |
| Secrets and personal data | known key formats, private keys, random-looking labelled credentials, payment cards, IBANs, US social security numbers and Spanish DNIs, going into a file, a commit, a `kb/` note or an outbound request; sending `.env`, a private key, `~/.aws`, `~/.ssh`, `~/.kube/config` or `secrets.yml`, by name or through `$(cat ...)` | keys in other formats, short passwords; secrets or files first stored in a variable, or read by a PowerShell `(Get-Content ...)`; **archives and database dumps sent out**, such as `tar` piped into `ssh` or `pg_dump` piped into `curl`; names, emails, phone numbers and addresses |

A redirect that empties an existing file is on that list on purpose: regenerating a file with `>` is constant, ordinary work, and no rule tried here could tell the two apart. Nor does it see what a script, a build target, a git alias or an interpreter one-liner does once it has started. It is deliberately silent on things that look dangerous and are routine: `rm -rf node_modules`, temporary directories, migrations on a local database, a key sent to the service that issued it, a secret written to a git-ignored file.

**It arms itself once per repository.** The first catch in a repository says so, and it keeps asking there from then on. That is remembered in a small file under `~/.claude/aus/guard/`, outside the repository, so a repository cannot switch off its own guard. 

**What happens to the question depends on the permission mode:**

- **Default and `acceptEdits`**: you are shown the prompt.
- **Auto**: normally you are shown the prompt too, but the mode's classifier can deny the action first, and then there is no question.
- **`dontAsk`**: whatever would prompt is denied, so the guard's question is a refusal.
- **Non-interactive (`-p`)**: refused, with the reason given to Claude, unless a permission host answers (an SDK `canUseTool` callback or `--permission-prompt-tool`).
- **`bypassPermissions`: do not rely on the guard.** That mode turns most prompts off, and only a hook's `deny` is documented to hold there. This guard returns `ask`.

**What it costs.** It starts a Python process on every shell command, file write and web fetch: about half a second each on the Windows machine it was written on. **If it cannot run, it says nothing**: with no Python on `PATH`, on input it cannot parse, or if it takes longer than its 15-second timeout, the action goes ahead under your ordinary permission settings.

**To switch it off** in one repository, run this inside it, with the path of the installed plugin (or ask Claude, which will find the path in the `aus:guard` skill):

```
bash <aus>/hooks/run-hook.cmd guard off              # everything; "guard on" undoes it
bash <aus>/hooks/run-hook.cmd guard off filesystem   # one family: vcs, filesystem, data, secrets
bash <aus>/hooks/run-hook.cmd guard status
```

## What has and has not been verified

- **Never used in an interactive session.** The install flow and the slash commands have never been exercised in Claude Code at all. Two hooks have run in headless (`claude -p`) sessions, in the benchmark below: `SessionStart` delivered the brief in all six AUS runs, and the graph redirect ran in three of them and stayed silent, because there was no graph. **The guard has never run in a live session of any kind.** Everything else was verified by tests, direct invocations of the hook shim and end-to-end runs of the scripts, so it is as designed and tested, not as experienced.
- **The first live benchmark did not meet its success criterion. No token saving has been demonstrated in a live run.** On two tiny projects, with three runs per arm, resuming with an AUS brief took 15% and 3.4% more input tokens to the first edit than resuming with no knowledge base. Every run in every arm was graded correct, and differences on so few runs are not statistically significant. In a check made after the results and not pre-registered, all three AUS runs on one of the projects built what the user had specified and none of the three runs without a knowledge base did; those runs could not have, because the specification was only in the conversation and in AUS's `checkpoint.md`. Everything is in [the result](bench/results/2026-12-22-first-run.md), and [`bench/README.md`](bench/README.md) says how to repeat it.
- **That benchmark measured an earlier version.** It ran on the plugin at commit `911fad6`, before the guard, two of the three skills and the slash commands existed. Its figures do not describe this version, which loads more descriptions and runs another hook on every command.
- **The evals in `eval/` measure file size, not behaviour.** The size figures below say how much text is loaded, not whether the model does better or cheaper work.
- **The guard is tested against a fixed corpus, not in use.** Every dangerous call in `eval/guard_corpus.py` asks and every ordinary one is left alone, and the build fails otherwise. That is a regression test written by the same hands as the rules. It is not a catch rate for the real world, and no such rate is claimed.
- **An independent test found much less.** A reviewer ran the guard on calls its author had not seen. The first version asked on 50 of 83 dangerous ones (60%) and wrongly interrupted 1 of 92 ordinary ones (1.1%). After fixes, on a new set, commit `9449d89` asked on 48 of 71 (68%) and wrongly interrupted 1 of 107 (0.9%). It was the same reviewer both times, who knew the first version's rules, so the second set was fresh but not fully blind, and the samples are too small to call the difference an improvement. Later changes have not been measured independently. The examples the reviewer quoted are now in the corpus, marked `origin="review"`, and no longer count as independent evidence. **Expect the guard to miss about one dangerous call in three.**

### Where the tokens go, and what compacting earlier would save

Every call processes the whole context again. In a recorded nine-turn session that ended at 278,000 tokens of context, the 74 calls added up to 10 million input tokens. By default, current models with a 1M window compact near 400,000 tokens, so that session never did.

`/aus-bootstrap` offers to compact at 120,000 instead (`autoCompactWindow`, a Claude Code setting). So that nothing said is out of reach afterwards, `scripts/recall "question"` searches the dropped conversation and prints only the passages that match, about 700 tokens. It makes a map of the conversation from the words and word pieces in it. It is a local index, not a learned embedding: no model, no download, no network.

![Context processed at each call of one session: as recorded it climbs to 278K; compacting at 120K, simulated, it stays under 130K](bench/early_compaction/plots/context-per-call.svg)

![Input tokens of 439 real sessions by the largest context each reached: 2,164M as recorded, 539M compacting at 120K, simulated](bench/early_compaction/plots/own-sessions.svg)

- **In 439 real sessions of the author, 18 that went over 400K of context used 76% of all input tokens.** Compacting at 120,000 would have taken 75% off the total, and 83% off those 18. The amounts recorded are real and the reduction is simulated. Most of these models had been set to compact only at 1M, so somebody on the default of about 400K would save less. One person's use, and only the totals are published, so others cannot check them, but anyone can run the same command on their own sessions.

![Input tokens saved by session length, simulated: nothing under 120K of context, 46% at 278K](bench/early_compaction/plots/savings-by-length.svg)

![Answers still available after a real compaction, of 35: 31 in the summary, 34 with recall](bench/early_compaction/plots/what-is-kept.svg)

- **What is lost was measured, on one session with a real `/compact`.** Of 35 questions about the conversation, the summary still answers 31, `recall` finds 32, and one or the other 34. Everything about the next step was in the summary, so Claude Code's own compaction does most of this work and `recall` covers part of the rest. The Claude agent that works on AUS wrote the questions, 24 of them before seeing any result, and judged the summary. The files are in [`bench/early_compaction`](bench/early_compaction).

- **The saving is a simulation over recorded token counts, not a live test.** It assumes the same calls after compacting, and 20,000 tokens read again each time (0 to 40,000 in the range shown). On this session, compacting at 120,000 takes 46% fewer input tokens (40% to 53%). It does not show whether the work would have been as good.
- **Tokens are not price.** Cached tokens cost a tenth of the normal rate, so the same change is 23% in cost (8% to 32%).
- **The saving comes from Claude Code's setting**, which works without AUS. What AUS adds is offering it and making it safer. Short sessions save nothing.
- **`recall` matches words, not meaning**, so a question in other words, or in another language, can miss. And finding an answer is not the same as Claude thinking of looking for it, which has not been tested.

Both are free to repeat, from the repository root: `python -m bench.replay`, and `python -m bench.replay --mine my-sessions.svg` for the same sums, and a plot, over your own sessions. The second reads only the token counters in your transcripts, sends nothing, and saves only the plot. [`bench/README.md`](bench/README.md) also compares other compaction sizes.

### The first benchmark in plots

It measured an earlier version, on two tiny projects with three runs per arm. "No notes" is a session that had only the project; "full chat" is one that was given the whole original conversation.

![Runs that did the right thing, per arm: the official grade, and a later check that was not pre-registered](bench/results/plots/correct.svg)

![Input tokens until the first edit, one dot per run: AUS used slightly more than the Baseline on both scenarios](bench/results/plots/tokens-first-edit.svg)

![Input tokens over the whole run, one dot per run: AUS used more than the Baseline on py-textstats, and about the same on scenario-02](bench/results/plots/tokens-whole-run.svg)

## What is in this release

- `aus:knowledge-base`: keeps a `kb/` folder of short notes, with `kb/00-brief.md` as the entry point.
- `aus:using-aus`: the router. It says which skill fits the moment, superpowers' included.
- `aus:guard`: what to check before an irreversible action, and how to tune the guard. It reads as complete advice even where no hook runs.
- `/aus-bootstrap`, `/aus-sync`, `/aus-eval`: set a project up (asking before each change), force a checkpoint and sync, print the measurements. Claude Code may list them as `/aus:aus-bootstrap` and so on.
- A SessionStart hook that injects `kb/00-brief.md`.
- A PreToolUse hook that denies the first raw file read of a session and points to `graphify query` instead.
- A PreToolUse hook that is the guard.
- `eval/`: three measurements: always-on size, guard accuracy over a fixed corpus, and cold-start size.
- `bench/`: the live benchmark, with its fixtures, transcripts and first result. It costs money to run and is not part of the test suite.

## The three hooks

The guard is described above. These are the other two.

**`SessionStart` injects the brief, under two caps.** When `kb/00-brief.md` exists, the hook puts it into the session before your first message. It injects at most **60 lines and at most 8192 bytes** of it, whichever comes first, and stops reading the file there. The metadata block at the top of the file (checksum, dates, graph path) is left out, because only the sync needs it. A brief over either cap arrives truncated with a notice saying which cap it hit; the notice does not say how much was left out, because the hook does not read the rest to find out. The bound is in bytes as well as lines because 60 lines can be one 2 MB line, and because the file is read before any locale is guaranteed to be set up. AUS's own source header and truncation notice are added on top of those 8192 bytes and are a few hundred bytes more.

**That brief is repository content, and it arrives before you say anything.** `kb/` is meant to be committed, and the skill tells you to commit it. So installing AUS means any repository you open can put text of its choosing into your session before your first message, and that text is not always written by the person opening the session. The injected block is prefixed with a header naming its source and saying it is data rather than an instruction; read it that way. It comes from your own working tree by design, which is why this is a disclosure and not a defect, but it is worth knowing before you clone a stranger's repository with AUS installed.

**Known limitation: a brief that is not valid UTF-8 injects nothing.** The hook escapes the brief using shell builtins only, because a `SessionStart` hook can be spawned before `PATH` is usable; that leaves it no cheap way to validate UTF-8. A brief containing invalid UTF-8 bytes therefore produces a payload Claude Code cannot parse, so the injection is dropped — silently, exit 0, with nothing on stderr, every session. The brief is written by AUS's own skill, so UTF-8 is the expected case, but if an existing brief never appears in a session, check its encoding first. Truncation at the byte cap does not cause this: a cut landing inside a multi-byte character is walked back to a character boundary.

**`PreToolUse` denies the first raw read of a session.** When `graphify-out/graph.json` exists, the first `Read`, `Glob` or `Grep` of a session is denied exactly once, with a reason that starts with `[AUS]` and says to run `graphify query` instead. Repeat the original call and it goes through. It never fires on the knowledge base's own paths (`kb/`, `graphify-out/`, `.kb-archive/`, `checkpoint.md`), never on paths outside the project, and it allows the operation whenever anything is unexpected — no graph, a malformed payload, state it cannot write, any error at all.

**How to switch a hook off.** Claude Code has no per-hook toggle, so these are the real options and there is no fourth:

1. **Remove the registration.** There are two `PreToolUse` entries: `pre-tool-use` is the graph redirect and `guard` is the guard. Delete the `SessionStart` or `PreToolUse` entry from `hooks/hooks.json` in the installed plugin directory. This is per-machine and editing an installed plugin is not a supported workflow, so a plugin update may put it back.
2. **Take away what it acts on.** The `SessionStart` hook does nothing without `kb/00-brief.md`; the `PreToolUse` hook does nothing without `graphify-out/graph.json`. Both are per-project and need no plugin surgery.
3. **Uninstall AUS** with `/plugin`.

For these two, AUS deliberately ships no setting that disables a hook while leaving it registered. The guard is the exception, with the per-repository switch shown above, because a gate that cannot be tuned gets uninstalled.

## The always-on budget, measured

Only skill descriptions load every session; skill bodies load on demand. This release has 3 skills with 790 characters of description. AUS commits to a cap of 3 skills, 300 characters of description each and a ceiling of 900 characters in total, and the test suite fails above any of them. The three numbers are kept consistent by a test: 3 x 300 is exactly the 900 ceiling, so a fourth skill means replacing one.

| | skills | description characters |
|---|---|---|
| AUS (this release) | 3 | 790 |
| AUS (cap and ceiling) | 3 | ceiling of 900 characters |
| superpowers 7.0.2 | 15 | 2317 (mean 154, max 375) |

AUS is not a smaller replacement for superpowers: it is added on top of it, because AUS delegates the development loop to it. The footprint of the recommended setup is 2317 + 790 = 3107 characters, which is more than superpowers alone. The 790 on its own is about 34% of 2317 (the ceiling, 900, would be about 39%). The previous release measured 296 because two of the three skills did not exist yet; all three do now.

The superpowers numbers come from running the same `eval/budget.py` over its installed `skills/` directory. They are specific to version 7.0.2 and will drift, because AUS deliberately does not pin superpowers (see below).

What the figure counts, exactly:

- It counts skill descriptions only.
- It is measured in characters, which are not tokens. No tokenizer ships in the Python standard library, so characters are a proxy, and the ratio between two sets is more trustworthy than any single number.
- A skill's `name` is also always-on and is not counted. The three-skill cap bounds how many names there are, not how long they are.
- The three slash commands are measured apart, with their own ceiling: 250 characters of description, against a ceiling of 300 characters. They all set `disable-model-invocation: true`, which Claude Code documents as keeping a description out of context, so the expected cost is zero and 250 is the worst case. If they were listed, the recommended setup would come to 3357 characters.

Measure it yourself, from the repository root (the `eval` package is not installed, so it is imported from the working directory):

```
python -c "from eval.budget import measure_always_on; print(measure_always_on('skills'))"
```

or print everything at once, for any project, with `bash scripts/run-evals path/to/your/project`. That is what `/aus-eval` runs.

## Measuring context economy on your own project

`eval/context_economy.py` compares the characters Claude would read to orient itself without a knowledge base (the project's tracked files) against with one (`kb/00-brief.md`). Run it from the repository root too, for the same reason:

```python
from eval.context_economy import cold_start_cost
print(cold_start_cost("path/to/your/project"))
```

`ratio` is `None` when it is not comparable, for example when there is no `kb/`. That is not a failure, it means "not comparable". Sizes are characters, and the "without" side is an upper bound on what a session reads, not a measurement of what it did read.

**This repository is not a useful subject for it, so no figure from it is published here.** It has no `kb/`, so there is nothing to compare, and its baseline is dominated by the benchmark's recorded transcripts and fixtures, which says nothing about a real codebase. Run it on your own project.

## What AUS delegates, and why

AUS reimplements none of the development loop. Brainstorming, planning, TDD, debugging and review come from **superpowers**, which AUS co-lists in its marketplace. Duplicating a maintained set would add descriptions, which is the problem AUS exists to avoid.

**Supply-chain trade-off.** `marketplace.json` lists superpowers from Jesse Vincent's repository unpinned, on purpose, so you track his maintained releases instead of a snapshot AUS would have to keep bumping. This means the co-listed plugin is fetched from Jesse Vincent's repository at install time, and AUS does not pin it. Review what you install.

## Install

In Claude Code (the only supported target in this release):

```
/plugin marketplace add D4rk-h/AUS
```

then install `aus`, and `superpowers` if you want the development loop. The knowledge-base skill depends on graphify, which you install yourself with `pip install graphifyy` (a plugin cannot pip-install for you). `/aus-bootstrap` checks for it and offers to run that, and sets up the rest of a project the same way: it asks first, every time. AUS depends on it and never vendors it.

**Do not also run `graphify claude install`.** graphify ships a pre-Glob/Grep nudge of its own, and with `--strict` it stops the first raw file read: the same job as AUS's `PreToolUse` hook. Install both and you get two redirects on the same read, which is noise, and noise is what gets a gate switched off (anti-goal A3). AUS's hook supersedes graphify's here, because it is the one with tests behind it: it fires exactly once per session, exempts the knowledge base's own paths, stays inside the project root, and allows the operation on any unexpected condition. If you would rather keep graphify's, remove the `PreToolUse` entry from AUS's `hooks/hooks.json` first (the `pre-tool-use` one; leave `guard`), so only one of the two is active. `graphify claude install` also writes a reminder into `CLAUDE.md`, which is independent of the redirect and harmless.

## Known limitation: no migration from the original skills

The knowledge-base skill uses English note keys and `F-` for findings. The author's original Spanish skills used `H-` (*hallazgo*). AUS does not migrate an existing Spanish-format `kb/`. The author's `checkpoint-md` and `checkpoint-kb` skills remain installed and untouched, so existing projects keep working on those.

## Run the tests

```
pip install -r requirements-dev.txt
bash scripts/run-tests
```

Run these from the repository root: `requirements-dev.txt` is a relative path. `scripts/run-tests` itself works from anywhere, because it changes to the repository root first. It resolves a Python interpreter (`python3` or `python`, whichever the host has), runs `pytest tests -q`, then `bash tests/test_session_start.sh`, and exits non-zero if either fails. `pyproject.toml` anchors pytest to this repository, so `scripts/run-tests`, and pytest runs given paths inside the repository, work from any directory. A bare `pytest` run from elsewhere (your home directory, say) with no path would still adopt that directory's config. The budget tests are a build gate: `.github/workflows/tests.yml` runs `scripts/run-tests` on every push and pull request, so exceeding the skill cap or a description ceiling, or a single guard miss or false positive, fails CI rather than passing unnoticed.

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
