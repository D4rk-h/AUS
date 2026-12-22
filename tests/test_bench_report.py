"""Tests for the report and its refusal to publish. All pure: no model calls."""

import re
from dataclasses import replace

import pytest

from bench.grader import Verdict
from bench.prereg import load_prereg
from bench.report import RunResult, build_report

PRE = load_prereg()
POS = next(s for s in PRE.scenarios if PRE.kinds[s] == "positive")
NEG = next(s for s in PRE.scenarios if PRE.kinds[s] == "negative")


# ---------------------------------------------------------------- helpers

def _one(scenario, arm, rep, outcome="correct", first=50_000, **kw):
    fields = dict(
        scenario=scenario, arm=arm, repetition=rep,
        verdict=Verdict(outcome, ["a.py"], 1.0 if outcome == "correct" else 0.0, "why"),
        first_action_tokens=first + rep, input_tokens=200_000 + rep, output_tokens=3_000, turns_used=7,
        cost_usd=0.1, model=PRE.model, claude_version="1.2.3", date="2026-01-02",
        transcript=f"transcripts/{scenario}-r{rep}-{arm}.jsonl", tree_changed=["a.py"], leaks=[])
    fields.update(kw)
    return RunResult(**fields)


def sample_results(correct=None, tokens=None):
    """`correct[(scenario, arm)]` = how many of the repetitions are correct (default all);
    `tokens[(scenario, arm)]` = input tokens to the first edit."""
    correct, tokens = correct or {}, tokens or {}
    return {s: [_one(s, arm, rep,
                     "correct" if rep <= correct.get((s, arm), PRE.repetitions) else "incorrect",
                     tokens.get((s, arm), 50_000))
                for rep in range(1, PRE.repetitions + 1) for arm in PRE.arms]
            for s in PRE.scenarios}


def _tables(text):
    """[(header cells, [row cells])] for every markdown table in `text`."""
    out = []
    for block in re.findall(r"(?:^\|.*\n)+", text + "\n", re.M):
        rows = [[c.strip() for c in l.strip("|").split("|")] for l in block.strip().splitlines()]
        out.append((rows[0], rows[2:]))
    return out


# ---------------------------------------------------------------- correctness beside tokens

def test_no_table_shows_tokens_without_a_correctness_column():
    tables = _tables(build_report(sample_results(), PRE).render())
    with_tokens = [h for h, _ in tables if any("token" in c.lower() for c in h)]
    assert with_tokens
    for header in with_tokens:
        assert any("correct" in c.lower() or "outcome" in c.lower() for c in header), header


def test_token_figures_are_those_of_correct_runs_only():
    """Fewer tokens with a wrong next step is a failure, so a cheap wrong run must not
    lower an arm's token figure."""
    results = sample_results()
    cheap_wrong = _one(POS, "aus", 1, "incorrect", first=7)
    results[POS] = [cheap_wrong if (r.arm, r.repetition) == ("aus", 1) else r for r in results[POS]]
    row = build_report(results, PRE).per_scenario[0]["arms"]["aus"]
    assert row["correct"] == 2
    assert row["first_action_tokens"]["values"] == [50_002, 50_003]


def test_an_arm_that_is_never_correct_shows_no_token_figure():
    r = build_report(sample_results({(POS, "aus"): 0}), PRE)
    assert r.per_scenario[0]["arms"]["aus"]["first_action_tokens"] is None
    line = next(l for l in r.render().splitlines() if l.startswith("| aus "))
    assert "0/3" in line and "50," not in line


# ---------------------------------------------------------------- the negative control

@pytest.mark.parametrize("aus, baseline, publishable", [
    (3, 3, True), (3, 2, True), (3, 1, False), (2, 0, False), (1, 0, True), (0, 3, True)])
def test_a_negative_control_blocks_at_two_runs_more(aus, baseline, publishable):
    r = build_report(sample_results({(NEG, "aus"): aus, (NEG, "baseline"): baseline}), PRE)
    assert r.publishable is publishable
    if publishable:
        assert r.blocked_reason is None
    else:
        assert "negative control" in r.blocked_reason.lower() and NEG in r.blocked_reason
        assert f"{aus}/3" in r.blocked_reason and f"{baseline}/3" in r.blocked_reason


def test_winning_a_positive_scenario_does_not_block():
    assert build_report(sample_results({(POS, "baseline"): 0}), PRE).publishable


def test_the_margin_implemented_is_the_one_preregistered():
    assert "more than one run in three" in PRE.negative_control_rule


def test_a_blocked_report_leads_with_the_refusal_and_withholds_the_aggregate():
    text = build_report(sample_results({(NEG, "baseline"): 0}), PRE).render()
    assert text.splitlines()[0].startswith("**NOT PUBLISHABLE")
    assert "## Aggregate" not in text and "Success criterion" not in text
    ok = build_report(sample_results(), PRE).render()
    assert "NOT PUBLISHABLE" not in ok and "## Aggregate" in ok


def test_a_transcript_that_names_the_answer_key_blocks_publication():
    results = sample_results()
    results[POS][0] = replace(results[POS][0], leaks=["expected.md"])
    r = build_report(results, PRE)
    assert not r.publishable and results[POS][0].transcript in r.blocked_reason


def test_a_run_by_another_model_blocks_publication():
    results = sample_results()
    results[POS][0] = replace(results[POS][0], model="claude-other")
    r = build_report(results, PRE)
    assert not r.publishable and "claude-other" in r.blocked_reason


def test_cheaper_aus_on_a_negative_control_is_said_even_though_it_does_not_block():
    cheap = build_report(sample_results(tokens={(NEG, "aus"): 10_000}), PRE)
    assert cheap.publishable and "fewer input tokens on a negative control" in cheap.render()
    assert "fewer input tokens on a negative control" not in build_report(sample_results(), PRE).render()


# ---------------------------------------------------------------- everything is there

def test_report_carries_every_scenario_and_every_transcript():
    results = sample_results()
    r = build_report(results, PRE)
    assert [row["scenario"] for row in r.per_scenario] == PRE.scenarios
    text = r.render()
    for runs in results.values():
        for run in runs:
            assert run.transcript in text
    assert all(len(row["transcript"]) == 9 for row in r.per_scenario)


@pytest.mark.parametrize("damage", ["scenario", "run", "duplicate"])
def test_an_incomplete_or_doubled_matrix_raises(damage):
    results = sample_results()
    if damage == "scenario":
        del results[NEG]
    elif damage == "run":
        results[NEG].pop()
    else:
        results[NEG].append(results[NEG][0])
    with pytest.raises(ValueError, match=NEG):
        build_report(results, PRE)


def test_variance_is_reported_beside_the_aggregate():
    r = build_report(sample_results(), PRE)
    v = r.aggregate["variance"][POS]["aus"]
    assert v == {"n": 3, "min": 50_001, "max": 50_003, "stdev": 1.0}
    header, rows = next(t for t in _tables(r.render()) if "stdev" in " ".join(t[0]))
    assert any("50,001" in " ".join(row) and "50,003" in " ".join(row) for row in rows)


def test_the_resolved_model_cli_version_date_and_cost_are_published():
    text = build_report(sample_results(), PRE).render()
    assert PRE.model in text and "1.2.3" in text and "2026-01-02" in text and "$1.80" in text


def test_incomplete_runs_are_shown_apart_from_incorrect_ones():
    results = sample_results()
    results[POS][0] = _one(POS, "oracle", 1, "incomplete")
    row = build_report(results, PRE).per_scenario[0]["arms"]["oracle"]
    assert (row["correct"], row["incomplete"], row["incorrect"]) == (2, 1, 0)


def test_a_file_the_grader_missed_is_reported():
    results = sample_results()
    results[POS][0] = replace(results[POS][0], tree_changed=["a.py", "missed.py"])
    assert "missed.py" in build_report(results, PRE).render()
    assert "agrees with" in build_report(sample_results(), PRE).render()


# ---------------------------------------------------------------- the reading

@pytest.mark.parametrize("correct, tokens, words", [
    ({}, {(POS, "aus"): 20_000}, "met"),
    ({}, {(POS, "aus"): 90_000}, "not met"),
    ({(POS, "aus"): 2}, {(POS, "aus"): 20_000}, "not met"),       # cheaper but less often right
    ({(POS, "aus"): 0, (POS, "baseline"): 0, (POS, "oracle"): 0}, {}, "not met"),
    ({}, {(POS, "aus"): 49_999}, "not shown"),                     # inside run-to-run spread
    ({(POS, "baseline"): 0}, {}, "no token comparison"),
])
def test_the_success_criterion_is_gated_on_correctness(correct, tokens, words):
    r = build_report(sample_results(correct, tokens), PRE)
    line = next(l for l in r.render().splitlines() if l.startswith(f"- `{POS}`"))
    assert f"**{words}**" in line, line
