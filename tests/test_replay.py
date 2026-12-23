"""The replay adds up, its plots are what the data draws, and docs/results.md says what they are."""

import json

from bench import replay
from bench.replay import Compaction, REREAD
from conftest import REPO_ROOT

C = Compaction(after=10, summary=2)
RESULTS = (REPO_ROOT / "docs" / "results.md").read_text(encoding="utf-8")
BENCH = (REPO_ROOT / "bench" / "README.md").read_text(encoding="utf-8")


def test_without_a_window_nothing_changes():
    assert replay.replay([10, 60, 120, 130], None, 0, C).contexts == [10, 60, 120, 130]


def test_a_compaction_is_paid_for_and_then_lowers_every_later_call():
    r = replay.replay([10, 60, 120, 130, 150], 100, 5, C)
    # 120 passes the window: one more call reads those 120, then the session goes on from 10 + 5.
    assert r.contexts == [10, 60, 120, 120, 25, 45]
    assert r.compactions == 1


def test_a_real_compaction_in_the_recording_is_kept():
    r = replay.replay([90, 110, 120, 20, 30], 100, 0, C)
    assert r.contexts[-2:] == [20, 30]


def test_reading_again_costs_more():
    s, c = replay.load()
    runs = [replay.replay(s, replay.RECOMMENDED, r, c) for r in REREAD]
    assert runs[0].cost < runs[1].cost < runs[2].cost
    assert runs[0].tokens < runs[1].tokens < runs[2].tokens


def test_a_short_session_saves_nothing():
    assert replay.replay([20_000, 50_000, 90_000], replay.RECOMMENDED, 0, replay.load()[1]).tokens == 160_000


def test_the_committed_plots_are_what_the_data_draws():
    drawn = replay.draw()
    plots = replay.HERE / "plots"
    assert {p.name for p in plots.iterdir()} == set(drawn)
    for name, svg in drawn.items():
        assert (plots / name).read_bytes().decode("utf-8") == svg, name
        assert "SIMULATED" in svg or "MEASURED on one session" in svg
        assert f"early_compaction/plots/{name}" in RESULTS + BENCH


def test_the_results_page_states_the_replayed_figures_and_their_limits():
    s, c = replay.load()
    row = next(r for r in replay.table([s], c) if r["window"] == replay.RECOMMENDED)
    pct = [round(100 - 100 * t / sum(s)) for t in row["tokens"]]
    cost = [round(100 - 100 * x) for x in row["cost"]]
    assert f"{pct[1]}% fewer input tokens ({pct[2]}% to {pct[0]}%)" in RESULTS
    assert f"{cost[1]}% in cost ({cost[2]}% to {cost[0]}%)" in RESULTS
    assert "**The saving is a simulation over recorded token counts, not a live test.**" in RESULTS


def test_the_setting_offered_is_the_one_replayed():
    for page in ("commands/aus-bootstrap.md", "skills/knowledge-base/references/setup.md"):
        assert f'"autoCompactWindow": {replay.RECOMMENDED}' in (REPO_ROOT / page).read_text(encoding="utf-8")


def test_own_sessions_count_a_copied_call_once_and_a_subagent_apart(tmp_path):
    def call(i, n, side=False):
        return json.dumps({"type": "assistant", "isSidechain": side, "message": {"id": i, "usage": {
            "input_tokens": 1, "cache_creation_input_tokens": n - 1, "cache_read_input_tokens": 0}}}) + "\n"
    (tmp_path / "a.jsonl").write_text(call("m1", 100) + call("m1", 100) + call("s1", 7, True) + call("m2", 200), encoding="utf-8")
    (tmp_path / "b.jsonl").write_text(call("m1", 100) + call("m3", 50), encoding="utf-8")
    assert replay.my_sessions(tmp_path) == [[100, 200], [7], [50]]


def test_every_judgement_quotes_the_real_summary():
    data = replay.HERE
    summary = (data / "summary.txt").read_text(encoding="utf-8")
    quotes = json.loads((data / "judged.json").read_text(encoding="utf-8"))["quotes"]
    questions = json.loads((data / "questions.json").read_text(encoding="utf-8"))
    said = [t for _, t in replay.recall.passages(data / "conversation.jsonl")]
    assert len(quotes) == len(questions) == 35
    assert all(q is None or q in summary for q in quotes)
    assert all(any(q["said"] in t for t in said) for q in questions)


def test_the_results_page_states_what_was_kept():
    k = replay.kept()
    both = sum(a or b for a, b in zip(k["summary"], k["recall"]))
    assert f"the summary still answers {sum(k['summary'])}, `recall` finds {sum(k['recall'])}, and one or the other {both}" in RESULTS
    assert all(k["summary"][:11]), "the page says that nothing about the next step was lost"


def test_the_results_page_states_the_totals_of_the_real_sessions():
    rows = json.loads((replay.HERE / "own_sessions.json").read_text(encoding="utf-8"))["rows"]
    assert set(rows[0]) == {"name", "sessions", "before", "after"}, "totals only"
    before, after, big = sum(r["before"] for r in rows), sum(r["after"] for r in rows), rows[-1]
    assert f"In {sum(r['sessions'] for r in rows)} real sessions of the author, {big['sessions']} that went over 400K" in RESULTS
    assert f"used {100 * big['before'] / before:.0f}% of all input tokens" in RESULTS
    assert f"taken {100 - 100 * after / before:.0f}% off the total, and {100 - 100 * big['after'] / big['before']:.0f}% off those {big['sessions']}" in RESULTS


def test_a_session_under_the_window_is_drawn_as_saving_nothing():
    s, c = replay.load()
    ends = json.loads((replay.HERE / "session.json").read_text(encoding="utf-8"))["turn_ends"]
    rows = replay.by_length(s, ends, c)
    assert ends[-1] == len(s)
    for r in rows:
        assert (r["saved"][1] == 0) == (r["size"] < replay.RECOMMENDED)


def test_own_sessions_are_grouped_by_the_largest_context_they_reached():
    rows = replay.buckets([[50_000, 60_000], [100_000, 150_000, 160_000], [390_000, 500_000, 510_000]], replay.load()[1])
    assert [r["sessions"] for r in rows] == [1, 1, 0, 1]
    assert rows[0]["before"] == rows[0]["after"] and rows[3]["after"] < rows[3]["before"]
    svg = replay._mine_plot(rows)
    assert "3 recorded sessions" in svg and "SIMULATED" in svg
