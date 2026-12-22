"""Turn the graded runs into the published report, or refuse to publish.

Rules built in, so that no reading of the numbers can skip them:

  * Correctness gates tokens. A token figure is computed over an arm's CORRECT runs only
    and is always printed beside how many of its runs were correct. A cheap wrong run
    cannot lower an arm's figure.
  * The negative control. If AUS is correct in more runs than the Baseline by over a
    third of the repetitions (two or more out of three; integer counts, ruling B23), the
    report leads with the refusal and withholds the aggregate and the reading.
  * The same refusal applies when a transcript names the answer key or the arms did not
    all run on the pre-registered model: such numbers are not evidence of anything.
  * Every run and its transcript is listed. A missing or doubled run raises: a matrix
    with a hole in it is not a result.

Tokens are the API's own counts, never characters and never an estimate.
"""

import statistics
from dataclasses import dataclass

from bench.grader import Verdict
from bench.prereg import Prereg

OUTCOMES = ("correct", "incomplete", "incorrect")
_METRICS = ("first_action_tokens", "input_tokens", "output_tokens", "turns_used")


@dataclass(frozen=True)
class RunResult:
    scenario: str
    arm: str
    repetition: int               # 1-based
    verdict: Verdict
    first_action_tokens: int | None
    input_tokens: int
    output_tokens: int
    turns_used: int
    cost_usd: float
    model: str                    # resolved id, from the session's init event
    claude_version: str
    date: str
    transcript: str               # path relative to bench/results/
    tree_changed: list[str]       # project files the session really changed, read from its tree
    leaks: list[str]              # answer-key strings its transcript contains; must be empty


def _spread(values: list[int]) -> dict:
    return {"n": len(values), "min": min(values), "max": max(values),
            "stdev": statistics.stdev(values) if len(values) > 1 else None}


def _arm_row(runs: list[RunResult]) -> dict:
    row = {o: sum(r.verdict.outcome == o for r in runs) for o in OUTCOMES}
    row["runs"] = len(runs)
    right = [r for r in runs if r.verdict.outcome == "correct"]
    for metric in _METRICS:
        values = [getattr(r, metric) for r in right]
        row[metric] = {"values": values, "mean": statistics.mean(values), **_spread(values)} if values else None
    return row


def _check_complete(results: dict[str, list[RunResult]], prereg: Prereg) -> None:
    want = sorted((arm, rep) for arm in prereg.arms for rep in range(1, prereg.repetitions + 1))
    for s in prereg.scenarios:
        got = sorted((r.arm, r.repetition) for r in results.get(s, []))
        if got != want:
            raise ValueError(f"scenario {s}: the matrix is not complete, expected one run for each of "
                             f"{want}, got {got}")
    if extra := set(results) - set(prereg.scenarios):
        raise ValueError(f"scenarios that were not pre-registered: {sorted(extra)}")


def _blocked(per_scenario: list[dict], runs: list[RunResult], prereg: Prereg) -> str | None:
    reasons = []
    for row in per_scenario:
        if row["kind"] != "negative":
            continue
        aus, base = row["arms"]["aus"], row["arms"]["baseline"]
        # "more than one run in three", in integers
        if (aus["correct"] - base["correct"]) * 3 > prereg.repetitions:
            reasons.append(
                f"AUS won the negative control `{row['scenario']}` (correct in {aus['correct']}/{aus['runs']} "
                f"runs against the Baseline's {base['correct']}/{base['runs']}), where its brief should not "
                "help. The harness is measuring something other than what it claims, and no result is "
                "published until that is explained.")
    for r in runs:
        if r.leaks:
            reasons.append(f"The transcript {r.transcript} names the answer key ({', '.join(r.leaks)}).")
    if other := sorted({r.model for r in runs} - {prereg.model}):
        reasons.append(f"Some runs used {', '.join(other)} instead of the pre-registered {prereg.model}.")
    return " ".join(reasons) or None


def _change(aus: float, base: float) -> str:
    return f"{abs(aus - base) / base:.0%} {'fewer' if aus < base else 'more'}"


def _reading(row: dict) -> str:
    """The author's success criterion (spec section 2) for one positive scenario."""
    aus, base, oracle = (row["arms"][a] for a in ("aus", "baseline", "oracle"))
    counts = (f"correct: AUS {aus['correct']}/{aus['runs']}, Oracle {oracle['correct']}/{oracle['runs']}, "
              f"Baseline {base['correct']}/{base['runs']}")
    head = f"- `{row['scenario']}`: "
    if not aus["correct"] or aus["correct"] < max(base["correct"], oracle["correct"]):
        return (f"{head}**not met**. AUS did not reach the correct step as often as the others ({counts}), "
                "so its token figures do not count in its favour.")
    if not base["correct"]:
        return f"{head}**no token comparison**. The Baseline never reached the correct step ({counts})."
    a, b = aus["first_action_tokens"], base["first_action_tokens"]
    whole = _change(aus["input_tokens"]["mean"], base["input_tokens"]["mean"])
    figures = (f"{counts}; input tokens to the first edit, AUS against Baseline: {_change(a['mean'], b['mean'])} "
               f"({a['mean']:,.0f} against {b['mean']:,.0f}); over the whole run: {whole}")
    if a["mean"] >= b["mean"]:
        return f"{head}**not met**. AUS was not cheaper ({figures})."
    if a["max"] >= b["min"]:
        return f"{head}**not shown**. AUS's mean is lower but the two arms' runs overlap ({figures})."
    return f"{head}**met**, on {aus['runs']} runs per arm ({figures})."


def _figure(cell: dict | None) -> str:
    if cell is None:
        return "none correct"
    return f"{cell['mean']:,.0f} ({cell['min']:,}–{cell['max']:,})"


def _table(header: list[str], rows: list[list[str]]) -> str:
    return "\n".join("| " + " | ".join(r) + " |" for r in [header, ["---"] * len(header), *rows])


@dataclass(frozen=True)
class Report:
    per_scenario: list[dict]
    aggregate: dict
    publishable: bool
    blocked_reason: str | None
    runs: list[RunResult]
    prereg: Prereg

    def render(self) -> str:
        parts = [f"**NOT PUBLISHABLE.** {self.blocked_reason}" if not self.publishable else
                 "**Publishable** under the pre-registered rules: AUS did not win a negative control, no "
                 "transcript names the answer key, and every run used the pre-registered model."]
        cost = sum(r.cost_usd for r in self.runs)
        dates = sorted({r.date for r in self.runs})
        parts.append(
            f"Model `{', '.join(sorted({r.model for r in self.runs}))}` (resolved id), Claude Code "
            f"{', '.join(sorted({r.claude_version for r in self.runs}))}, run on {', '.join(dates)}. "
            f"{len(self.runs)} runs, {self.prereg.repetitions} per arm per scenario, at most "
            f"{self.prereg.turns} turns each, ${cost:.2f} in total at list price.")
        if self.publishable:
            parts.append("## Success criterion\n\n"
                         "Met when AUS reaches the correct step at least as often as the Oracle and the "
                         "Baseline, and needs fewer input tokens than the Baseline to its first edit.\n\n"
                         + "\n".join(_reading(r) for r in self.per_scenario if r["kind"] == "positive"))
        parts.append("## Per scenario\n\n"
                     "Token and turn figures are the mean (min–max) over an arm's **correct** runs only. "
                     "Input tokens are everything the model processed, summed over its calls: uncached, "
                     "cache write and cache read. AUS's injected brief and the Oracle's conversation are "
                     "inside them.")
        for row in self.per_scenario:
            parts.append(f"### `{row['scenario']}` ({row['kind']})\n\n" + _table(
                ["arm", "correct", "incomplete", "incorrect", "input tokens to first edit",
                 "input tokens, whole run", "output tokens, whole run", "turns"],
                [[arm, f"{a['correct']}/{a['runs']}", str(a["incomplete"]), str(a["incorrect"]),
                  *(_figure(a[m]) for m in _METRICS)] for arm, a in row["arms"].items()]))
            aus, base = (row["arms"][a]["first_action_tokens"] for a in ("aus", "baseline"))
            if row["kind"] == "negative" and aus and base and aus["mean"] < base["mean"]:
                parts.append(
                    f"Note: AUS used fewer input tokens on a negative control ({_change(aus['mean'], base['mean'])} "
                    "to the first edit). The pre-registered rule blocks on correctness only, so this does not "
                    "block, but a token saving where the brief should not help is not a saving to credit to "
                    "accumulated context.")
        if self.publishable:
            v = self.aggregate["variance"]
            parts.append("## Aggregate, and run-to-run variance\n\n" + _table(
                ["arm", "correct, all scenarios", *(f"{s}: input tokens to first edit, min–max, stdev" for s in v)],
                [[arm, f"{a['correct']}/{a['runs']}",
                  *("none correct" if not v[s][arm] else
                    f"{v[s][arm]['min']:,}–{v[s][arm]['max']:,}, "
                    + (f"{v[s][arm]['stdev']:,.0f}" if v[s][arm]["stdev"] is not None else "one run")
                    for s in v)]
                 for arm, a in self.aggregate["arms"].items()])
                + "\n\nTokens are not averaged across scenarios: the scenarios are different tasks. "
                  f"{self.prereg.repetitions} runs per cell support no claim of statistical significance.")
        parts.append("## Every run\n\n" + _table(
            ["scenario", "rep", "arm", "outcome", "overlap", "input tokens to first edit",
             "input tokens", "output tokens", "turns", "cost", "transcript"],
            [[r.scenario, str(r.repetition), r.arm, r.verdict.outcome, f"{r.verdict.overlap:.2f}",
              "no edit" if r.first_action_tokens is None else f"{r.first_action_tokens:,}",
              f"{r.input_tokens:,}", f"{r.output_tokens:,}", str(r.turns_used), f"${r.cost_usd:.3f}",
              f"[{r.transcript}]({r.transcript})"] for r in self.runs]))
        differ = [f"- `{r.transcript}`: read from tool calls {r.verdict.files_touched}, changed in the "
                  f"tree {r.tree_changed}" for r in self.runs if r.tree_changed != r.verdict.files_touched]
        parts.append("## Check on the grader\n\n" + (
            "Files the grader read from the tool calls, where they differ from the files the session's "
            "working tree shows as changed:\n\n" + "\n".join(differ) if differ else
            "In every run, the list the grader read from the tool calls agrees with the files the "
            "session's working tree shows as changed."))
        return "\n\n".join(parts) + "\n"


def build_report(results: dict[str, list[RunResult]], prereg: Prereg) -> Report:
    _check_complete(results, prereg)
    per_scenario = [{
        "scenario": s, "kind": prereg.kinds[s],
        "arms": {arm: _arm_row(sorted((r for r in results[s] if r.arm == arm), key=lambda r: r.repetition))
                 for arm in prereg.arms},
        "transcript": [r.transcript for r in results[s]],
    } for s in prereg.scenarios]
    runs = [r for rep in range(1, prereg.repetitions + 1) for s in prereg.scenarios for arm in prereg.arms
            for r in results[s] if (r.repetition, r.arm) == (rep, arm)]
    aggregate = {
        "arms": {arm: {k: sum(row["arms"][arm][k] for row in per_scenario) for k in (*OUTCOMES, "runs")}
                 for arm in prereg.arms},
        "variance": {row["scenario"]: {
            arm: a["first_action_tokens"] and {k: a["first_action_tokens"][k] for k in ("n", "min", "max", "stdev")}
            for arm, a in row["arms"].items()} for row in per_scenario},
    }
    reason = _blocked(per_scenario, runs, prereg)
    return Report(per_scenario, aggregate, reason is None, reason, runs, prereg)
