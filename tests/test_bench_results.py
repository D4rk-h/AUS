"""The published result is what the harness produces, and says what it must say."""

import json
import re

import pytest

from bench.matrix import inputs_digest_at, load_results
from bench.prereg import load_prereg
from bench.report import build_report
from conftest import BENCH_README, RESULT_FILE, RESULTS


@pytest.fixture(scope="module")
def report():
    return build_report(load_results(RESULTS, load_prereg()), load_prereg())


def _flat(path):
    return re.sub(r"\s+", " ", path.read_text(encoding="utf-8"))


def test_the_published_result_matches_what_the_harness_produces(report):
    """Regraded from the committed transcripts: editing a number here, or a transcript
    there, breaks it."""
    assert report.render().strip() in RESULT_FILE.read_text(encoding="utf-8")


def test_a_result_that_is_not_publishable_says_so_first(report):
    text = RESULT_FILE.read_text(encoding="utf-8")
    assert ("NOT PUBLISHABLE" in text) is (not report.publishable)
    before = text.split(report.render().strip())[0]
    assert "token" not in before.lower(), "a figure or claim appears ahead of the report's own lead"


def test_every_linked_transcript_is_there(report):
    assert len(report.runs) == 18
    for r in report.runs:
        assert (RESULT_FILE.parent / r.transcript).is_file()


@pytest.mark.parametrize("path", [RESULT_FILE, BENCH_README], ids=lambda p: p.name)
@pytest.mark.parametrize("phrase", [
    "The nudge was never exercised",
    "lower bound", "Only the brief was tested",
    "the project's README names the next feature first",
    "The work session was told where to stop",
    "`CLAUDE_CODE_DISABLE_AUTO_MEMORY`", "`--max-turns`",
    "Nothing in a result is estimated from characters",
])
def test_the_mandatory_disclosures_are_in_both_places(path, phrase):
    assert phrase in _flat(path)


def test_the_result_says_no_person_checked_it():
    text = _flat(RESULT_FILE)
    assert "**No person made this check.**" in text and "The author of AUS has not reviewed it" in text


def test_the_recorded_inputs_are_those_of_the_recorded_commit():
    """The plugin has changed since the run. What was measured is checked against the
    commit it was measured at, and not against today's files."""
    records = [json.loads(p.read_text(encoding="utf-8")) for p in (RESULTS / "records").glob("*.json")]
    ((commit, digest),) = {(r["harness_commit"], r["inputs_sha256"]) for r in records}
    assert inputs_digest_at(commit, load_prereg()) == digest
    # Another commit's plugin does not pass: this is the last one before the fixtures were done.
    assert inputs_digest_at("12a6362", load_prereg()) != digest
    for path in (RESULT_FILE, BENCH_README):
        assert commit[:7] in _flat(path), "a reader must be told which version was measured"
        assert "do not describe the current version" in _flat(path)
