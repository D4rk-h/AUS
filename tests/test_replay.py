"""The replay adds up, its plots are what the data draws, and the README says what they are."""

import json

from bench import replay
from bench.replay import Compaction, REREAD
from conftest import REPO_ROOT

C = Compaction(after=10, summary=2)
README = (REPO_ROOT / "README.md").read_text(encoding="utf-8")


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
        assert "SIMULATED" in svg
        assert f"bench/early_compaction/plots/{name}" in README


def test_the_readme_states_the_replayed_figures_and_their_limits():
    s, c = replay.load()
    row = next(r for r in replay.table([s], c) if r["window"] == replay.RECOMMENDED)
    pct = [round(100 - 100 * t / sum(s)) for t in row["tokens"]]
    cost = [round(100 - 100 * x) for x in row["cost"]]
    assert f"{pct[1]}% fewer input tokens ({pct[2]}% to {pct[0]}%)" in README
    assert f"{cost[1]}% in cost ({cost[2]}% to {cost[0]}%)" in README
    assert "**This is a simulation over recorded token counts, not a live test.**" in README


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
