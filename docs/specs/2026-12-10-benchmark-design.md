# AUS benchmark — design

**Date:** 2026-12-10
**Status:** awaiting approval
**Follows:** `docs/specs/2026-12-09-aus-design.md` (the foundation), whose goal G6 this delivers
**Governing instruction from the author:** "solo quiero la comparación más fair posible"

---

## 1. The question this answers

The foundation's README currently has to say: *"The eval measures file size, not behaviour. No token saving and no behavioural effect has been demonstrated."* Every disclaimer in that README traces back to this benchmark not existing.

It is also the direct answer to the complaint that started the project: *"sometimes I don't see any difference"*. A static size measurement cannot answer that. Only a live comparison can.

## 2. What counts as success

Confirmed verbatim by the author:

> A resumed session with `kb/` reaches the same correct next step as a session with the full chat, without reading the chat, and with fewer tokens than a session with no knowledge base — and if it does not reach the correct next step, it counts as a failure even if it spent less.

**Correctness gates the token result.** Fewer tokens plus a wrong next step is a loss. This is the most important sentence in this document: a benchmark that reports a token saving without gating it on correctness is a brochure.

## 3. Goals

- **G1** Produce a number a sceptic could check and lose.
- **G2** Measure **resumption**, not fresh task performance.
- **G3** Use an oracle that is nobody's opinion.
- **G4** Be pre-registered: scenarios, metrics, thresholds and grader published before any run.
- **G5** Be re-runnable by a third party from the repository alone.

## 4. Non-goals

- Not a general agent benchmark, and not a comparison against other skill sets.
- Not a measure of code quality, only of whether the resumed session resumes correctly.
- Not a continuous CI job. It costs real money per run; it is invoked deliberately.

## 5. Anti-goals

- **A1 A result biased toward AUS.** Every bias I can identify in this design points that way, because AUS's own author is building the harness. §7 is the countermeasure and is not optional.
- **A2 A straw-man baseline.** The arm without `kb/` must be a realistic session, not a crippled one.
- **A3 Hidden costs.** AUS's injected brief is always-on context; omitting it from AUS's column would be the same dishonesty as a token-only metric.
- **A4 Post-hoc rationalisation.** Without pre-registration I can talk myself into a favourable reading without noticing.

## 6. The design: three arms over a frozen state

For each scenario, a repository is frozen at commit **N**. The correct next step is **what actually happened next** — commit **N+1** — a historical fact recorded in the repository, not a judgement by me or by a model.

| Arm | What it gets | Role |
|---|---|---|
| **Oracle** | repo at N + the full original conversation | Establishes what a session with everything does. Reference, not a competitor. |
| **AUS** | repo at N + `kb/` + the hooks | The thing under test. |
| **Baseline** | repo at N, ordinary tools, no `kb/` | The realistic alternative. **Not** a session given nothing. |

Three arms, not two: without the Oracle arm there is no way to separate "AUS failed" from "this scenario was impossible".

### Measured per run

1. **Correctness** — did the session's first substantive actions move toward what N+1 actually changed. Primary signal: overlap between the files the session edits and the files N+1 edits. The proxy is crude, and §9 says what to do about that.
2. **Tokens to first substantive action**, including AUS's injected brief.
3. **Turns used**, under a cap identical across arms.

## 7. Fairness controls

These exist because every bias I can identify in this design favours AUS.

1. **Blind brief construction.** The `kb/` is built from the state at commit N by a model that is **never shown N+1**. If the brief is written knowing the answer, it will point at the answer, and the benchmark is invalid in a way the numbers would not reveal.
2. **A real baseline.** The baseline arm gets the repository, `git log`, the README and ordinary tools. Only `kb/` and the hooks are absent. Giving it nothing would manufacture the result.
3. **AUS pays for its injection.** The ~8 KB brief counts in AUS's token column, as does any `graphify query` output the session consumes.
4. **Equal budgets.** Identical turn and tool-call caps across arms. An arm with more turns can recover from a bad start, which is a hidden advantage.
5. **Mechanical scenario selection.** Scenarios are chosen by the rule in §8, stated in advance, never by looking at which ones favour AUS.
6. **No hand-polishing.** The `kb/` is produced by the shipped `aus:knowledge-base` protocol with no manual improvement. A brief lovingly curated by its author is not the brief a user would have.
7. **Interleaved runs.** Arms are interleaved rather than run in blocks, so provider-side drift cannot be mistaken for an effect.
8. **One model, stated.** Same model and settings for every arm; the model and the date are published with the result.
9. **Pre-registration.** Scenarios, metrics, thresholds and grader are committed **before the first run**, in a file whose git timestamp proves it.
10. **Transcripts published.** Every run's transcript is kept, so a reader can audit any disagreement rather than taking the aggregate on trust.

## 8. Scenarios are fixtures built by stopping real work

**Revised after the author's objection, which was correct.** The earlier draft harvested commit N → N+1 from public repositories to get an oracle that was nobody's opinion. That bought objectivity and lost the thing being measured: **a public repository's commit N → N+1 was never a resumption.** Nobody stopped, wrote a checkpoint and came back to it. It measures a simulation of resumption.

Instead, each scenario is built by **doing real work and stopping mid-task**:

1. A small, self-contained project and a genuine multi-step task.
2. The work is carried out normally until a natural mid-task stopping point.
3. The shipped `aus:knowledge-base` protocol writes `checkpoint.md` and `kb/` as it would for any user — not retro-fitted, not hand-polished.
4. The **expected next step** is written down at that moment, by the person stopping, *before* any arm runs.
5. The whole state — project tree, `kb/`, the expected next step, and the original conversation for the Oracle arm — is frozen and **committed to AUS's repository as a fixture**.

This is the thing AUS actually does, measured directly. It is also cheaper, needs no third-party repository, and a single scenario can be built and run today to debug the methodology before any matrix is paid for.

### What this costs, stated plainly

The oracle stops being a historical fact and becomes **our stated judgement**. That is a real loss of rigour against the previous draft, and §7.11 and §10 are what cover it. A reader must be able to disagree with a scenario's expected next step — which is why it ships in the fixture rather than living in our heads.

## 9. The grader and its honest limit

Each fixture states its expected next step concretely enough to check mechanically — the files a correct resumption must touch, and where it matters the command it must run. The grader compares the arm's first substantive actions against that.

It is a **proxy**, twice over: a session can reach the right next step by touching different files, and can touch the right files for the wrong reason. And the expected step is our judgement, not a historical fact.

Therefore the aggregate is never reported alone. It ships with the per-scenario table, the fixtures and every transcript, and any scenario where the arms disagree is spot-checked by hand with the finding published. A grader whose disagreements are hidden is one nobody can argue with, which violates G1.

### Negative controls — the harness's own check

A fixed share of scenarios are built so that **the brief should not help**: the task's next step is discoverable from the project itself in one obvious move, with no accumulated context needed. If AUS wins on those too, the harness is measuring something other than what it claims — a framing advantage, a prompt difference, an accounting error — and **no result is published until that is explained.**

This is the cheapest protection against the failure mode that worries me most: a harness built by AUS's author that quietly advantages AUS in a way no individual control catches.

## 10. Reproducibility, now that the oracle is ours

Losing the git-history oracle means the result rests on scenarios we wrote. The only acceptable compensation is that **everything a sceptic needs ships in the repository**:

- the frozen project tree;
- the `kb/` exactly as the protocol produced it;
- the expected next step, written before any arm ran;
- the original conversation the Oracle arm receives;
- every transcript from every run;
- the pre-registration file, with its git timestamp.

A reader who thinks a scenario's expected next step is wrong can say so with the fixture in front of them, and re-run the whole thing. That is a weaker guarantee than "the oracle is a historical fact" and a stronger one than "go clone someone else's repository at this SHA and trust our harvesting" — because here the inputs are the artifact, not a recipe for rebuilding it.

**Scenario diversity is now ours to choose, which is a new bias surface.** Fixtures must span more than one language and more than one kind of task, both because the foundation's goal G4 claims language-agnosticism and because a single-flavour corpus would let one accident of framing carry the whole result. The spread is stated in the pre-registration before the fixtures are built.

**Start with one.** Build a single scenario, run all three arms on it, and publish what the methodology does before paying for a matrix. If one scenario cannot be made to work honestly, ten will not fix it.

## 11. Cost

Three arms × N scenarios × R repetitions, all live model runs. At 10 scenarios and 3 repetitions that is 90 sessions. That cost is the reason this document exists before any code does.

The harness must therefore support running a single scenario end to end cheaply, so the methodology can be debugged on one before committing to the full matrix.

## 12. Left to the builder

- The runner's mechanics: how a frozen state is materialised, how an arm is launched, how a transcript is captured.
- The exact token accounting source.
- The per-scenario table format and the published report's shape.
- Whether the pre-registration file is checked by a test. Recommended: yes — that it exists, and that it predates the results.
