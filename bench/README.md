# The AUS benchmark

Does a session resumed from AUS's `kb/` take the correct next step, and does it get
there with fewer tokens than a session that has only the project?

**Correctness gates tokens.** A run that spends less and does the wrong thing is a
failure, and its token count is left out of the figures instead of improving them.

**First result (2026-12-22, `claude-sonnet-5-5`): the criterion was not met.** All three
arms were scored correct in every run, and AUS used more input tokens than the Baseline,
not fewer. A later check by two Claude agents, not by a person, found that the grader was
too lenient with the Baseline on one scenario, and that most of AUS's extra whole-run tokens
there came from a shell fault on the test machine. All of it is in
[`results/2026-12-22-first-run.md`](results/2026-12-22-first-run.md).

![Runs that did the right thing, per arm: the official grade, and a later check that was not pre-registered](results/plots/correct.svg)

![Input tokens until the first edit, one dot per run: AUS used slightly more than the Baseline on both scenarios](results/plots/tokens-first-edit.svg)

![Input tokens over the whole run, one dot per run: AUS used more than the Baseline on py-textstats, and about the same on scenario-02](results/plots/tokens-whole-run.svg)

Design: [`docs/specs/2026-12-10-benchmark-design.md`](../docs/specs/2026-12-10-benchmark-design.md).
What was fixed before any run: [`preregistration.md`](preregistration.md).

**These figures do not describe the current version of AUS.** They were measured on the
plugin at commit `911fad6`, before the guard, `aus:using-aus`, `aus:guard` and the slash
commands existed. The current version loads more descriptions and runs another hook on
every command.

## What it does

Each scenario in `fixtures/` is real work stopped half way: the project with its git
history, the conversation, the `kb/` that the shipped `aus:knowledge-base` protocol
wrote, and `expected.md`, the next step, committed before the `kb/` existed. Three arms
resume it as real headless Claude Code sessions, with the same prompt, model, tools and
turn cap:

| arm | gets |
|---|---|
| Oracle | the project and the whole original conversation |
| AUS | the project, `kb/`, `checkpoint.md` and the AUS plugin |
| Baseline | the project with its git history and ordinary tools |

A run is correct when it wrote at least the pre-registered fraction of the files that
`expected.md` lists. Hitting the turn cap first is `incomplete`, not `incorrect`.

`scenario-02` is a **negative control**: its next step is one file away for anyone, so a
brief should not help. If AUS is correct there in two or more runs (of three) more than
the Baseline, the report refuses to publish.

## What it does not show

- **Only the brief was tested, plus `checkpoint.md` on one scenario.** No run opened a note
  in `kb/`, loaded the `aus:knowledge-base` skill or updated `kb/` afterwards. The AUS
  column is a lower bound on what the full protocol costs.
- **The nudge was never exercised.** Neither fixture has a knowledge graph (building one
  needs an API key the harness does not have), and without one the `PreToolUse` hook stays
  silent.
- **`py-textstats` is an easy resumption.** The work session was told where to stop, and
  the project's README names the next feature first, so the Baseline can guess the step.
  Differences there were expected mainly in tokens, and that was written down before any
  run.
- **Two small scenarios, three runs per arm.** One Python and one JavaScript project, each
  a few files long, both written for this benchmark by Claude agents working for the author of AUS. That supports no
  claim about large projects or long conversations, and no claim of statistical
  significance.
- **The cost of writing the `kb/` is not in the AUS column.** It is a one-off cost paid by
  the session that stops; each fixture's `meta.json` records it.
- **The grader is a proxy.** It looks at which files were written, not at what is in them,
  and the first run showed that this can pass a wrong design. It reads them from the transcript's tool calls, and each report lists every run
  where that differs from what changed in the working tree.
- **The arms are not sandboxed.** The answer key is not in their directory, their history
  or their environment, but they have a shell on the machine that holds this repository. A
  transcript that names the answer key blocks publication.
- **No arm sees a `CLAUDE.md`**, and user settings, plugins and MCP servers are off.

## Tokens and characters

Tokens are the API's own counts. "Input tokens" is everything the model processed, summed
over its calls: uncached, cache write and cache read. Cached input is billed at a lower
rate, so input tokens are not proportional to cost, and the cost of each run is listed
separately. Nothing in a result is estimated from characters. The size figures in the
repository's top-level README are characters and are a different measurement.

## Running it again

You need the `claude` CLI on `PATH`, logged in; Python 3.10+; git; and Node.js 20+ for
`scenario-02`.

```bash
python -m bench report     # recompute the published report from the transcripts: free
python -m bench run        # run every pre-registered run that has no record: costs money
```

`run` saves each run before it starts the next. If it is interrupted, run it again: it
goes on where it stopped and never repeats a recorded run. `results/attempts.jsonl` logs
every launch, including failed ones. To measure from scratch, work in a copy of the
repository with `bench/results/` removed. The first matrix, 18 runs, cost $1.40 at list price and
took about 11 minutes; building `scenario-02` cost another $0.25.

The harness relies on parts of the CLI that `claude --help` does not document:
`--max-turns`, and the environment variables `CLAUDE_CODE_DISABLE_CLAUDE_MDS` and
`CLAUDE_CODE_DISABLE_AUTO_MEMORY`. If a later version changes them the harness may stop
working or stop isolating the arms; the result names the version it ran on. `run` also
refuses to start if the shell does not keep backslashes in a heredoc, as Git Bash did not on
the machine of the first run. The live
checks are `AUS_LIVE_BENCH=1 python -m pytest tests/test_bench_runner.py -m live`.

A new scenario is built with `bench/build_fixture.py`, whose docstring gives the order
that keeps the brief writer from seeing the answer.

## The free replay: compacting earlier

`python -m bench.replay` runs no model. It takes the context of every call of one recorded session and works out what an earlier compaction would have saved, for several sizes. [`docs/results.md`](../docs/results.md) explains the result and its limits.

![Total input tokens of the same session by compaction size: 10.0M as recorded, 5.4M at 120K, simulated](early_compaction/plots/total-input.svg)

`early_compaction/` holds the data: the token counts (`session.json`), the conversation, the summary the real `/compact` wrote, the questions, and which words of the summary were taken as answering each one (`judged.json`), so that every judgement can be checked.
