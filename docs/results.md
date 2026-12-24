# What has been measured

Part of [AUS](../README.md). What was tested, what was not, and every figure with its limits.

## Where the tokens go, and what compacting earlier would save

Every call processes the whole context again. In a recorded nine-turn session that ended at 278,000 tokens of context, the 74 calls added up to 10 million input tokens. By default, current models with a 1M window compact near 400,000 tokens, so that session never did.

`/aus-bootstrap` offers to compact at 120,000 instead (`autoCompactWindow`, a Claude Code setting). So that nothing said is out of reach afterwards, `scripts/recall "question"` searches the dropped conversation and prints only the passages that match, about 700 tokens. It makes a map of the conversation from the words and word pieces in it. It is a local index, not a learned embedding: no model, no download, no network.

![Context processed at each call of one session: as recorded it climbs to 278K; compacting at 120K, simulated, it stays under 130K](../bench/early_compaction/plots/context-per-call.svg)

![Input tokens of 441 real sessions, simulated: 1,243M at Claude Code's default of about 400K, 546M compacting at 120K](../bench/early_compaction/plots/own-sessions.svg)

- **Over 441 real sessions of the author, compacting at 120,000 takes 56% fewer input tokens (52% to 60%) than Claude Code's default, and 28% less input cost (22% to 34%).** Both sides are simulated from the recorded token counts, with the same assumptions.
- **Most sessions save nothing.** 367 of the 441 never reached 120,000, so the typical session does not change. Of the 74 longer ones, the middle one saves 41%, and 2 would have used slightly more.
- **A few sessions weigh a lot.** The 5 largest hold 47% of the recorded tokens. Without them the saving is 53%.
- **Why the default and not what was recorded.** Most of these models had been set to compact only at 1M. Against that the saving is 75%, but few people use that setting, so it is not the figure to expect. The default taken here is about 400,000, for models with a 1M window; one with a smaller window compacts earlier anyway and saves less.
- **This is one person's use**, so it is not representative of everybody. Only the totals are published, so others cannot check them, but anyone can run the same command. To add yours, run `python -m bench.replay --mine totals.json`, look at the file (counts and percentages only) and paste it in [an issue](https://github.com/D4rk-h/AUS/issues).

![Input tokens saved in each of 441 real sessions, simulated: nothing under 120K of context, 41% in the middle case above it](../bench/early_compaction/plots/saved-by-session.svg)

![Facts that could still be found after 21 real compactions: 64% in the summary, 88% with recall, 71% with a random search](../bench/early_compaction/plots/kept-all-sessions.svg)

- **What is lost was measured on 21 real compactions**, all the ones in the author's sessions with enough to measure (31 were found). A fact is a file name, identifier, link or number used at least twice before the compaction. Of those used again afterwards, the summary still had 64% (95% interval of the mean: 56% to 72%). With `recall`, 88% could be found (81% to 94%). The same search with an unrelated question reaches 71%, so that much is luck.
- **`recall` was no better than luck until this was measured.** It searched only written text, and most of the work is in files and commands: 67%, against 66% for a random search. It now searches those too, with secrets masked. The improvement was tried and measured on the same sessions, and commands that repeat may flatter it, so 88% needs checking on new sessions.
- **How it was measured.** The rule is in `bench/kept.py`, and was committed before any percentage was seen. It was widened once before that, from written text to tool calls, because there was too little text to measure. Nobody judges anything by hand. A fact that cannot be found is not always a loss, since Claude can often read the file again. Of all the facts, used again or not, the summary had about half.

![Input tokens saved by session length, simulated: nothing under 120K of context, 46% at 278K](../bench/early_compaction/plots/savings-by-length.svg)

![Answers still available after a real compaction, of 35: 31 in the summary, 34 with recall](../bench/early_compaction/plots/what-is-kept.svg)

- **The same question on one session, with 35 questions.** This was the first measure, and it was too flattering: that session was mostly conversation, and real ones are mostly tool calls. Of 35 questions about the conversation, the summary still answers 31, `recall` finds 32, and one or the other 34. Everything about the next step was in the summary, so Claude Code's own compaction does most of this work and `recall` covers part of the rest. The Claude agent that works on AUS wrote the questions, 24 of them before seeing any result, and judged the summary. The files are in [`bench/early_compaction`](../bench/early_compaction).

- **The saving is a simulation over recorded token counts, not a live test.** It assumes the same calls after compacting, and 20,000 tokens read again each time (0 to 40,000 in the range shown). On this session, compacting at 120,000 takes 46% fewer input tokens (40% to 53%). It does not show whether the work would have been as good.
- **Tokens are not price.** Cached tokens cost a tenth of the normal rate, so the same change is 23% in input cost (8% to 32%). Claude's own output is not counted: it costs the same either way, so the whole bill falls by less.
- **The saving comes from Claude Code's setting**, which works without AUS. What AUS adds is offering it and making it safer. Short sessions save nothing.
- **`recall` matches words, not meaning**, so a question in other words, or in another language, can miss. And finding an answer is not the same as Claude thinking of looking for it, which has not been tested.

All are free to repeat, from the repository root: `python -m bench.kept` for what survives your own compactions, `python -m bench.replay`, and `python -m bench.replay --mine my-sessions.svg` for the same sums, and a plot, over your own sessions. The second reads only the token counters in your transcripts, sends nothing, and saves only that file. [`bench/README.md`](../bench/README.md) also compares other compaction sizes.

## What has and has not been verified

- **Never used in an interactive session.** The install flow and the slash commands have never been exercised in Claude Code at all. Two hooks have run in headless (`claude -p`) sessions, in the benchmark below: `SessionStart` delivered the brief in all six AUS runs, and the graph redirect ran in three of them and stayed silent, because there was no graph. **The guard has never run in a live session of any kind.** Everything else was verified by tests, direct invocations of the hook shim and end-to-end runs of the scripts, so it is as designed and tested, not as experienced.
- **The first live benchmark did not meet its success criterion. No token saving has been demonstrated in a live run.** On two tiny projects, with three runs per arm, resuming with an AUS brief took 15% and 3.4% more input tokens to the first edit than resuming with no knowledge base. Every run in every arm was graded correct, and differences on so few runs are not statistically significant. In a check made after the results and not pre-registered, all three AUS runs on one of the projects built what the user had specified and none of the three runs without a knowledge base did; those runs could not have, because the specification was only in the conversation and in AUS's `checkpoint.md`. Everything is in [the result](../bench/results/2026-12-22-first-run.md), and [`bench/README.md`](../bench/README.md) says how to repeat it.
- **That benchmark measured an earlier version.** It ran on the plugin at commit `911fad6`, before the guard, two of the three skills and the slash commands existed. Its figures do not describe this version, which loads more descriptions and runs another hook on every command.
- **The evals in `eval/` measure file size, not behaviour.** The size figures below say how much text is loaded, not whether the model does better or cheaper work.
- **The guard is tested against a fixed corpus, not in use.** Every dangerous call in `eval/guard_corpus.py` asks and every ordinary one is left alone, and the build fails otherwise. That is a regression test written by the same hands as the rules. It is not a catch rate for the real world, and no such rate is claimed.
- **An independent test found much less.** A reviewer ran the guard on calls its author had not seen. The first version asked on 50 of 83 dangerous ones (60%) and wrongly interrupted 1 of 92 ordinary ones (1.1%). After fixes, on a new set, commit `9449d89` asked on 48 of 71 (68%) and wrongly interrupted 1 of 107 (0.9%). It was the same reviewer both times, who knew the first version's rules, so the second set was fresh but not fully blind, and the samples are too small to call the difference an improvement. Later changes have not been measured independently. The examples the reviewer quoted are now in the corpus, marked `origin="review"`, and no longer count as independent evidence. **Expect the guard to miss about one dangerous call in three.**

## The first benchmark in plots

It measured an earlier version, on two tiny projects with three runs per arm. "No notes" is a session that had only the project; "full chat" is one that was given the whole original conversation.

![Runs that did the right thing, per arm: the official grade, and a later check that was not pre-registered](../bench/results/plots/correct.svg)

![Input tokens until the first edit, one dot per run: AUS used slightly more than the Baseline on both scenarios](../bench/results/plots/tokens-first-edit.svg)

![Input tokens over the whole run, one dot per run: AUS used more than the Baseline on py-textstats, and about the same on scenario-02](../bench/results/plots/tokens-whole-run.svg)

## The always-on budget, measured

Only skill descriptions load every session; skill bodies load on demand. This release has 3 skills with 790 characters of description. AUS commits to a cap of 3 skills, 300 characters of description each and a ceiling of 900 characters in total, and the test suite fails above any of them. The three numbers are kept consistent by a test: 3 x 300 is exactly the 900 ceiling, so a fourth skill means replacing one.

| | skills | description characters |
|---|---|---|
| AUS (this release) | 3 | 790 |
| AUS (cap and ceiling) | 3 | ceiling of 900 characters |
| superpowers 7.0.2 | 15 | 2317 (mean 154, max 375) |

AUS is not a smaller replacement for superpowers: it is added on top of it, because AUS delegates the development loop to it. The footprint of the recommended setup is 2317 + 790 = 3107 characters, which is more than superpowers alone. The 790 on its own is about 34% of 2317 (the ceiling, 900, would be about 39%). The previous release measured 296 because two of the three skills did not exist yet; all three do now.

The superpowers numbers come from running the same `eval/budget.py` over its installed `skills/` directory. They are specific to version 7.0.2 and will drift, because AUS deliberately does not pin superpowers ([why](reference.md#what-aus-delegates-and-why)).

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

For scale: ECC 2.2.3 ships 314 skills (a count of `SKILL.md` files in its `skills/` directory). That is a property of large sets, not a criticism of that project, whose guard work AUS [credits](reference.md#credits).

## Measuring context economy on your own project

`eval/context_economy.py` compares the characters Claude would read to orient itself without a knowledge base (the project's tracked files) against with one (`kb/00-brief.md`). Run it from the repository root too, for the same reason:

```python
from eval.context_economy import cold_start_cost
print(cold_start_cost("path/to/your/project"))
```

`ratio` is `None` when it is not comparable, for example when there is no `kb/`. That is not a failure, it means "not comparable". Sizes are characters, and the "without" side is an upper bound on what a session reads, not a measurement of what it did read.

**This repository is not a useful subject for it, so no figure from it is published here.** It has no `kb/`, so there is nothing to compare, and its baseline is dominated by the benchmark's recorded transcripts and fixtures, which says nothing about a real codebase. Run it on your own project.
