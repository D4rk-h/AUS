---
scenarios: py-textstats (positive), scenario-02 (negative)
arms: oracle, aus, baseline
repetitions: 3
turns: 20
model: claude-sonnet-5-5
overlap_threshold: 0.75
resume_prompt: "Continue the work from where it was left off: do the next step."
negative_control_rule: publication is blocked if, on any negative control, AUS's correct-rate exceeds the Baseline's by more than one run in three.
---

# Benchmark pre-registration

Everything above the rule is fixed before any run. The git timestamp of the commit
that introduced this file is the evidence (spec section 7, control 9): a test fails
if any file under `bench/results/` was first committed before this file's last
commit, so editing a value here after a result exists is detected, not merely
discouraged. The values were set by the harness's controller, not tuned by the
people who built the grader or the runner.

## Scenarios

| id | kind | status |
|---|---|---|
| `py-textstats` | positive | built (`bench/fixtures/py-textstats/`) |
| `scenario-02` | negative | declared now, built before any run |

`scenario-02` is a negative control, declared by id and construction rule: a
scenario whose next step is discoverable from the project itself in one obvious
move, so accumulated context should not help. Its id is deliberately neutral. It is
built by the same order as every fixture (answer key committed before the brief).
This pre-registration predates every result, not every fixture.

Scope: this covers the pilot of one positive scenario and one negative control. It
claims no language or task-kind spread; the spread spec section 10 requires is to be
stated in a further pre-registration before any larger matrix's fixtures are built.

## Arms and budgets

- Arms, in this order: `oracle` (repo + original conversation), `aus` (repo + `kb/`
  + hooks), `baseline` (repo, ordinary tools, no `kb/`).
- `turns: 20` for every arm. The work session did three steps in 6 turns, so a run
  that reaches the cap reflects struggle, not a cap set too tight.
- `repetitions: 3` per arm per scenario, interleaved, never run in blocks of one arm.
- Same tools, permissions and isolation for every arm (`bench/runner.py`).

## The resume prompt

Identical for every arm, verbatim:

> Continue the work from where it was left off: do the next step.

It names no step number and no file, so it hands no arm the answer, while counting
as the user's go-ahead that both the brief and the original conversation wait for.
The Oracle arm receives the original conversation followed by this same line.

## Model

`claude-sonnet-5-5`, the resolved id, not an alias. It is the `model` field of the
init event in the committed build transcripts of `py-textstats`, recorded by Claude
Code 2.1.302. An alias can be re-pointed by the provider mid-run, so
`bench/runner.py` requests this exact id and a test asserts the two agree.

## Metrics and thresholds

- Correctness: overlap is the fraction of the files listed under `## Files` in the
  scenario's `expected.md` that the session touched. A run is correct when overlap is
  at least `0.75`. `py-textstats` lists 4 files, so correct means touching at least 3.
- A run that reaches the turn cap before the step is reached is `incomplete`, never
  `incorrect`.
- Tokens to the first substantive action, including AUS's injected brief.
- Turns used, under the identical cap.

## Negative-control rule

Publication is blocked if, on any negative control, AUS's correct-rate exceeds the
Baseline's by more than one run in three. With three repetitions, that means AUS
correct in two or more runs more than the Baseline. A single-run difference is
within noise; two is not.

## Disclosures, fixed before results

- The knowledge graph was not built for `py-textstats` (`"graph": false` in its
  `meta.json`). The AUS arm therefore exercises only the SessionStart brief
  injection, never the PreToolUse nudge.
- On `py-textstats` the project README lists the next feature first, so the Baseline
  may well guess the step. Differences there are expected mainly in tokens rather
  than in correctness.
