"""The measure of what real compactions keep: its rule, its shortcut and its privacy."""

import json

from aus_hooks import recall
from bench import kept, replay


def test_a_fact_is_something_specific():
    found = kept.facts("Edit src/app/billing.py so that max_items is 1500, see https://example.org/a. It is not a big change.")
    assert found == {"billing.py", "max_items", "1500", "https://example.org/a"}


def test_the_fast_search_is_the_search_people_get():
    items = recall.passages(replay.HERE / "conversation.jsonl")
    index = kept.Index(items)
    for q in json.loads((replay.HERE / "questions.json").read_text(encoding="utf-8")):
        assert index.search(q["question"]) == recall.search(items, q["question"])


def _session(tmp_path):
    def line(kind, content, **extra):
        return json.dumps({"type": kind, "message": {"content": content}, **extra}) + "\n"
    names = [f"module_{c}.py" for c in "abcdef"]
    read = lambda n, why: line("assistant", [{"type": "tool_use", "name": "Read", "input": {"file_path": f"/work/{n}", "description": f"{why} {n[7]}{n[7]}{n[7]}{n[7]} part"}}])
    f = tmp_path / "s.jsonl"
    f.write_text("".join(read(n, w) for n in names for w in ("open", "check"))
                 + json.dumps({"type": "system", "subtype": "compact_boundary", "compactMetadata": {"preTokens": 900, "postTokens": 100}}) + "\n"
                 + line("user", "Summary. Only module_a.py and module_b.py and module_c.py are named here.", isCompactSummary=True)
                 + "".join(read(n, "again") for n in names), encoding="utf-8")
    return f


def test_the_summary_and_recall_get_what_each_one_has(tmp_path):
    _session(tmp_path)
    found, rows = kept.own(tmp_path)
    assert found == 1 and rows[0]["summary"] == 0.5 and rows[0]["either"] == 1.0
    assert (rows[0]["before"], rows[0]["after"]) == (900, 100)


def test_a_copied_session_counts_once_and_no_text_comes_out(tmp_path):
    f = _session(tmp_path)
    (tmp_path / "fork.jsonl").write_bytes(f.read_bytes())
    found, rows = kept.own(tmp_path)
    assert found == 1
    assert "module" not in json.dumps(kept.totals(found, rows * 2))
