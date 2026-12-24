"""What would an earlier compaction have saved? Replay recorded sessions; no model runs.

    python -m bench.replay                    print the published results and draw their plots
    python -m bench.replay --mine [FILE]      the same sums over your own sessions; FILE.svg gets a plot, FILE.json the totals

Every model call processes the whole context again, so the input tokens of a session are
the sum of its context over its calls. The replay takes the context of each recorded call
and lowers it, from the first call after the window is reached, by what a compaction drops.

It is a SIMULATION. It assumes that the session would have made the same calls afterwards,
and it cannot see whether the work would have been as good. What Claude reads again after
compacting is unknown, so every figure is given for a range of it (REREAD).
`--mine` reads only the token counters of your transcripts. It sends nothing, and saves only FILE.

What a compaction loses is MEASURED, not simulated: 35 questions about the recorded
conversation against the summary that the real /compact wrote and
against what `recall` finds.
"""

import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from statistics import median

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hooks"))
from aus_hooks import recall  # noqa: E402
from bench.plots import _BG, _EMPTY, _GRID, _INK, _MUTED, _W, _svg, _text  # noqa: E402

HERE = Path(__file__).resolve().parent / "early_compaction"
WINDOWS = (100_000, 120_000, 150_000, 200_000)
RECOMMENDED = 120_000
DEFAULT = 400_000                   # about where models with a 1M window compact if nobody changes it
REREAD = (0, 20_000, 40_000)        # tokens read again after each compaction: none, some, a lot
# Prices relative to one uncached input token (Anthropic's published ratios).
READ, WRITE, OUTPUT = 0.1, 1.25, 5.0
_BEFORE, _AFTER = "#f47230", "#257de0"


@dataclass(frozen=True)
class Compaction:
    after: int              # context right after a compaction
    summary: int            # tokens of the summary it writes


@dataclass(frozen=True)
class Replay:
    contexts: list[int]     # context of each call, compaction calls included
    compactions: int
    cost: float             # input and summaries, in uncached input tokens

    @property
    def tokens(self) -> int:
        return sum(self.contexts)


def replay(contexts: list[int], window: int | None, reread: int, c: Compaction) -> Replay:
    out, n, cost, dropped = [], 0, 0.0, 0
    for i, real in enumerate(contexts):
        if i and real < 0.6 * contexts[i - 1]:
            dropped = 0                     # the session really compacted or was cleared here
        now, last = real - dropped, out[-1] if out else 0
        if window and i and last >= window and real >= contexts[i - 1]:
            n += 1
            out.append(last)                # the call that writes the summary reads everything once
            cost += last * READ + c.summary * OUTPUT
            dropped = contexts[i - 1] - c.after - reread
            now = real - dropped
            cost += now * WRITE             # a new context, so nothing of it is cached
        else:
            cost += min(last, now) * READ + max(now - last, 0) * WRITE
        out.append(now)
    return Replay(out, n, cost)


def table(sessions: list[list[int]], c: Compaction) -> list[dict]:
    base = [replay(s, None, 0, c) for s in sessions]
    tokens, cost = sum(b.tokens for b in base), sum(b.cost for b in base)
    rows = [{"window": None, "tokens": [tokens] * len(REREAD), "cost": [1.0] * len(REREAD), "compactions": [0] * len(REREAD)}]
    for w in WINDOWS:
        runs = [[replay(s, w, r, c) for s in sessions] for r in REREAD]
        rows.append({"window": w, "tokens": [sum(x.tokens for x in run) for run in runs],
                     "cost": [sum(x.cost for x in run) / cost for run in runs],
                     "compactions": [sum(x.compactions for x in run) for run in runs]})
    return rows


def render(rows: list[dict]) -> str:
    base = rows[0]["tokens"][0]
    lines = ["| compacts at | compactions | input tokens | change | change in input cost |", "|---|---|---|---|---|",
             f"| as recorded | 0 | {base:,} | | |"]
    for r in rows[1:]:
        pct = [100 * t / base - 100 for t in r["tokens"]]
        cost = [100 * x - 100 for x in r["cost"]]
        lines.append(f"| {r['window']:,} | {r['compactions'][0]} to {r['compactions'][-1]} | {r['tokens'][1]:,} | "
                     f"{pct[1]:+.0f}% ({min(pct):+.0f}% to {max(pct):+.0f}%) | {cost[1]:+.0f}% ({min(cost):+.0f}% to {max(cost):+.0f}%) |")
    return "\n".join(lines + ["", f"Main figure: {REREAD[1]:,} tokens read again after each compaction. "
                              f"In brackets: the range from {REREAD[0]} to {REREAD[2]:,}."])


def load() -> tuple[list[int], Compaction]:
    data = json.loads((HERE / "session.json").read_text(encoding="utf-8"))
    return data["contexts"], Compaction(**data["compaction"])


def _context_plot(contexts: list[int], c: Compaction) -> str:
    r = replay(contexts, RECOMMENDED, REREAD[1], c)
    left, right, top, bottom, end = 80, 610, 100, 360, 300_000
    y = lambda v: bottom - (bottom - top) * v / end
    body = [_text(24, 56, "Context processed at each call. The area under a line is the total input.", fill=_MUTED)]
    for v in range(0, end + 1, 100_000):
        body += [f'<line x1="{left}" x2="{right}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="{_GRID}"/>',
                 _text(left - 10, y(v) + 4, f"{v // 1000}K" if v else "0", 12, _MUTED, "end")]
    ends = []
    for values, color in ((contexts, _BEFORE), (r.contexts, _AFTER)):
        x = lambda i: left + (right - left) * i / (len(r.contexts) - 1)
        pts = [(x(i), y(v)) for i, v in enumerate(values)]
        line = " ".join(f"{a:.1f},{b:.1f}" for a, b in pts)
        body += [f'<polygon points="{pts[0][0]:.1f},{bottom} {line} {pts[-1][0]:.1f},{bottom}" fill="{color}" fill-opacity="0.12"/>',
                 f'<polyline points="{line}" fill="none" stroke="{color}" stroke-width="2" stroke-linejoin="round"/>']
        ends.append(pts[-1])
    for (px, py), color, head, total in ((ends[0], _BEFORE, "As recorded", sum(contexts)), (ends[1], _AFTER, "Compacts at 120K", r.tokens)):
        body += [f'<circle cx="{px:.1f}" cy="{py:.1f}" r="4" fill="{color}"/>', _text(px + 10, py, head, 13, weight=600),
                 _text(px + 10, py + 17, f"{total / 1e6:.1f}M in total", 12, _MUTED)]
    body.append(_text((left + right) / 2, bottom + 22, f"model calls of the session ({len(contexts)} recorded)", 12, _MUTED, "middle"))
    for i, note in enumerate(("Orange is measured on one recorded session. Blue is SIMULATED from it: same calls, and 20,000 tokens read again",
                              "after each compaction. It does not show whether the work would have been as good.")):
        body.append(_text(24, bottom + 54 + 18 * i, note, 12, _MUTED))
    return _svg("A long session carries everything it has seen", f"As recorded {sum(contexts):,} input tokens; "
                f"compacting at {RECOMMENDED:,}, simulated, {r.tokens:,}.", bottom + 88, body)


def _total_plot(rows: list[dict]) -> str:
    left, right, base = 180, 600, rows[0]["tokens"][0]
    end = 12_000_000
    x = lambda v: left + (right - left) * v / end
    bottom = 84 + 46 * len(rows)
    body = [_text(24, 56, "Total input tokens of the same session, by the size at which it compacts. Lower is better.", fill=_MUTED)]
    for v in range(0, end + 1, 3_000_000):
        body += [f'<line x1="{x(v):.1f}" x2="{x(v):.1f}" y1="78" y2="{bottom}" stroke="{_GRID}"/>',
                 _text(round(x(v), 1), bottom + 18, f"{v // 1_000_000}M" if v else "0", 12, _MUTED, "middle")]
    said = []
    for i, r in enumerate(rows):
        mid, low, main, high = 84 + 46 * i + 21, min(r["tokens"]), r["tokens"][1], max(r["tokens"])
        name = "As recorded" if r["window"] is None else f"At {r['window'] // 1000}K" + (" (AUS)" if r["window"] == RECOMMENDED else "")
        w = x(main) - left
        body += [_text(left - 14, mid + 4, name, anchor="end", weight=600 if r["window"] == RECOMMENDED else 400),
                 f'<path d="M{left},{mid - 11} h{w - 4:.1f} q4,0 4,4 v14 q0,4 -4,4 h-{w - 4:.1f} z" fill="{_BEFORE if r["window"] is None else _AFTER}"/>']
        if low != high:
            body += [f'<line x1="{x(low):.1f}" x2="{x(high):.1f}" y1="{mid}" y2="{mid}" stroke="{_BG}" stroke-width="4"/>',
                     f'<line x1="{x(low):.1f}" x2="{x(high):.1f}" y1="{mid}" y2="{mid}" stroke="{_INK}" stroke-width="2"/>']
        change = "" if r["window"] is None else f"  {100 * main / base - 100:+.0f}%"
        body.append(_text(_W - 24, mid + 4, f"{main / 1e6:.1f}M{change}", weight=600, anchor="end"))
        said.append(f"{name}: {main:,}")
    for i, note in enumerate(("SIMULATED, except the first bar. One session. Each bar assumes 20,000 tokens read again after each compaction;",
                              "the black line runs from none to 40,000. Tokens are not price: cached tokens cost a tenth, so money falls less.")):
        body.append(_text(24, bottom + 50 + 18 * i, note, 12, _MUTED))
    return _svg("What compacting earlier would have saved", "; ".join(said) + ".", bottom + 84, body)


def by_length(contexts: list[int], ends: list[int], c: Compaction) -> list[dict]:
    """The same session, had it ended after each user turn: its size, and the share of input saved."""
    out = []
    for end in ends:
        part = contexts[:end]
        saved = [1 - replay(part, RECOMMENDED, r, c).tokens / sum(part) for r in REREAD]
        out.append({"size": part[-1], "saved": saved})
    return out


def _length_plot(rows: list[dict]) -> str:
    left, right, top, bottom, end = 80, 700, 100, 330, 300_000
    x, y = lambda v: left + (right - left) * v / end, lambda s: bottom - (bottom - top) * s / 0.6
    body = [_text(24, 56, "Input tokens saved by compacting at 120K, had the session ended after each of its nine turns.", fill=_MUTED)]
    for s in (0, 0.2, 0.4, 0.6):
        body += [f'<line x1="{left}" x2="{right}" y1="{y(s):.1f}" y2="{y(s):.1f}" stroke="{_GRID}"/>', _text(left - 10, y(s) + 4, f"{s:.0%}", 12, _MUTED, "end")]
    for v in range(0, end + 1, 50_000):
        body.append(_text(round(x(v), 1), bottom + 20, f"{v // 1000}K" if v else "0", 12, _MUTED, "middle"))
    body += [f'<line x1="{x(RECOMMENDED):.1f}" x2="{x(RECOMMENDED):.1f}" y1="{top}" y2="{bottom}" stroke="{_MUTED}" stroke-dasharray="4 4"/>',
             _text(x(RECOMMENDED) - 8, top + 12, "never compacts: saves nothing", 12, _MUTED, "end")]
    # Nothing is saved up to the window, so the line stays at zero until it.
    path = [r for r in rows if r["size"] < RECOMMENDED] + [{"size": RECOMMENDED, "saved": [0] * len(REREAD)}] + [r for r in rows if r["size"] >= RECOMMENDED]
    band = [f"{x(r['size']):.1f},{y(r['saved'][0]):.1f}" for r in path] + [f"{x(r['size']):.1f},{y(r['saved'][-1]):.1f}" for r in reversed(path)]
    line = " ".join(f"{x(r['size']):.1f},{y(r['saved'][1]):.1f}" for r in path)
    body += [f'<polygon points="{" ".join(band)}" fill="{_AFTER}" fill-opacity="0.15"/>', f'<polyline points="{line}" fill="none" stroke="{_AFTER}" stroke-width="2"/>']
    body += [f'<circle cx="{x(r["size"]):.1f}" cy="{y(r["saved"][1]):.1f}" r="4.5" fill="{_AFTER}" stroke="{_BG}" stroke-width="1.5"/>' for r in rows]
    last = rows[-1]
    body += [_text(x(last["size"]) + 10, y(last["saved"][1]) + 6, f"{last['saved'][1]:.0%}", 18, weight=600),
             _text((left + right) / 2, bottom + 42, "context when the session ends", 12, _MUTED, "middle")]
    for i, note in enumerate(("SIMULATED from one recorded session. The line assumes 20,000 tokens read again after each compaction;",
                              "the band runs from none (top) to 40,000 (bottom).")):
        body.append(_text(24, bottom + 74 + 18 * i, note, 12, _MUTED))
    return _svg("The longer the session, the more it saves", "; ".join(f"{r['size']:,} tokens: {r['saved'][1]:.0%}" for r in rows) + ".", bottom + 106, body)


def kept() -> dict:
    """Per question: is the answer in the real summary, and does `recall` find it."""
    questions = json.loads((HERE / "questions.json").read_text(encoding="utf-8"))
    quotes = json.loads((HERE / "judged.json").read_text(encoding="utf-8"))["quotes"]
    items = recall.passages(HERE / "conversation.jsonl")
    printed = [recall.render(recall.search(items, q["question"])) for q in questions]
    return {"questions": questions, "summary": [bool(q) for q in quotes],
            "recall": [q["said"] in out for q, out in zip(questions, printed)],
            "recall_chars": round(sum(map(len, printed)) / len(printed))}


def _kept_plot(k: dict, contexts: list[int], c: Compaction) -> str:
    n, first = len(k["questions"]), sum(q["about"] == "next step" for q in k["questions"])
    both = [a or b for a, b in zip(k["summary"], k["recall"])]
    rows = (("Whole conversation", f"{contexts[-1]:,} tokens in context", [True] * n, _BEFORE),
            ("/compact summary", f"{c.after:,} tokens in context", k["summary"], _AFTER),
            ("Summary + recall", f"plus about {round(k['recall_chars'] / 4, -2):.0f} per search", both, _AFTER))
    left, step = 206, 13.2
    body = [_text(24, 56, f"{n} questions about what was said. A filled square is an answer that can still be found.", fill=_MUTED),
            _text(left, 88, "about the next step", 12, _MUTED), _text(left + step * first + 8, 88, "about the rest of the session", 12, _MUTED)]
    said = []
    for i, (name, cost, good, color) in enumerate(rows):
        y = 100 + 54 * i
        body += [_text(24, y + 13, name, 14, weight=600), _text(24, y + 30, cost, 12, _MUTED), _text(_W - 24, y + 18, f"{sum(good)} of {n}", 14, weight=600, anchor="end")]
        body += [f'<rect x="{left + step * j + (8 if j >= first else 0):.1f}" y="{y + 2}" width="11" height="22" rx="2" fill="{color if g else _EMPTY}"/>' for j, g in enumerate(good)]
        said.append(f"{name}: {sum(good)} of {n}")
    y = 100 + 54 * len(rows) + 14
    for i, note in enumerate(("MEASURED on one session with a real /compact. The Claude agent that works on AUS wrote the questions, 24 of them before looking,",
                              "and judged the summary. It shows whether the answer is there, not whether Claude would look for it.")):
        body.append(_text(24, y + 18 * i, note, 12, _MUTED))
    return _svg("What is left after compacting", "; ".join(said) + ".", y + 32, body)


BUCKETS = ((0, 120_000, "under 120K"), (120_000, 200_000, "120K to 200K"), (200_000, 400_000, "200K to 400K"), (400_000, 10**9, "over 400K"))


def totals(sessions: list[list[int]], c: Compaction) -> dict:
    """Counts only: what these sessions take at Claude Code's default window, and at AUS's."""
    rows = []
    for low, high, name in BUCKETS:
        group = [s for s in sessions if low <= max(s) < high]
        at = lambda w: sum(replay(s, w, REREAD[1], c).tokens for s in group)
        rows.append({"name": name, "sessions": len(group), "recorded": sum(map(sum, group)), "default": at(DEFAULT), "aus": at(RECOMMENDED)})
    def saved(group: list[list[int]], what: str) -> list[float]:
        both = lambda w, r: sum(getattr(replay(s, w, r, c), what) for s in group)
        return [round(1 - both(RECOMMENDED, r) / both(DEFAULT, r), 4) for r in REREAD]
    big = sorted(sessions, key=sum, reverse=True)
    # One [largest context, share saved] per session, rounded, in order of size: nothing says which or when.
    each = sorted([round(max(s), -3), round(1 - replay(s, RECOMMENDED, REREAD[1], c).tokens / replay(s, DEFAULT, REREAD[1], c).tokens, 2)] for s in sessions)
    return {"rows": rows, "each": each, "saved_tokens": saved(sessions, "tokens"), "saved_input_cost": saved(sessions, "cost"),
            "largest_5_share": round(sum(map(sum, big[:5])) / sum(map(sum, big)), 4),
            "saved_tokens_without_largest_5": saved(big[5:], "tokens") if big[5:] else None}


def _mine_plot(t: dict) -> str:
    rows = t["rows"]
    left, right, end = 180, 590, max(r["default"] for r in rows) or 1
    w = lambda v: (right - left) * v / end
    show = lambda v: f"{v / 1e6:,.0f}M" if v >= 1e7 else f"{v / 1e6:.1f}M"
    default, aus = sum(r["default"] for r in rows), sum(r["aus"] for r in rows)
    body = [_text(24, 56, f"Input tokens of {sum(r['sessions'] for r in rows)} real sessions, by the largest context each one reached.", fill=_MUTED)]
    for x, color, label in ((24, _BEFORE, "Claude Code's default, about 400K"), (264, _AFTER, "compacting at 120K")):
        body += [f'<rect x="{x}" y="72" width="12" height="12" rx="2" fill="{color}"/>', _text(x + 18, 82, label, 12)]
    for i, r in enumerate(rows):
        y = 104 + 62 * i
        body += [_text(left - 14, y + 17, r["name"], anchor="end", weight=600), _text(left - 14, y + 34, f"{r['sessions']} sessions", 12, _MUTED, "end")]
        for j, (v, color) in enumerate(((r["default"], _BEFORE), (r["aus"], _AFTER))):
            body += [f'<rect x="{left}" y="{y + 21 * j}" width="{max(w(v), 1):.1f}" height="19" rx="3" fill="{color}"/>', _text(left + w(v) + 8, y + 21 * j + 14, show(v), 12)]
        change = 100 * r["aus"] / r["default"] - 100 if r["default"] else 0
        body.append(_text(_W - 24, y + 26, f"{change:+.0f}%" if round(change) else "no change", 14, weight=600, anchor="end"))
    y = 104 + 62 * len(rows) + 22
    low, high = 100 * min(t["saved_input_cost"]), 100 * max(t["saved_input_cost"])
    for i, note in enumerate((f"All together: {show(default)} to {show(aus)}, {100 * aus / default - 100:+.0f}%. Input cost falls less, {low:.0f}% to {high:.0f}%, because cached tokens are cheap.",
                              "SIMULATED from recorded token counts: the same calls, and 20,000 tokens read again after each compaction.",
                              f"The 5 largest sessions hold {t['largest_5_share']:.0%} of the recorded tokens.")):
        body.append(_text(24, y + 18 * i, note, 12, _MUTED))
    return _svg("Compacting at 120K against the default", "; ".join(f"{r['name']}: {r['default']:,} to {r['aus']:,}" for r in rows) + ".", y + 50, body)


def _each_plot(each: list[list[float]]) -> str:
    left, right, top, bottom = 80, 700, 96, 340
    x, y = lambda v: left + (right - left) * min(v, 1e6) / 1e6, lambda s: bottom - (bottom - top) * (s + 0.1) / 0.9
    long = [s for size, s in each if size >= RECOMMENDED]
    body = [_text(24, 56, f"Input tokens saved against Claude Code's default. One dot per session, {len(each)} real sessions.", fill=_MUTED)]
    for s in (0, 0.2, 0.4, 0.6, 0.8):
        body += [f'<line x1="{left}" x2="{right}" y1="{y(s):.1f}" y2="{y(s):.1f}" stroke="{_GRID}"/>', _text(left - 10, y(s) + 4, f"{s:.0%}", 12, _MUTED, "end")]
    for v in range(0, 1_000_001, 200_000):
        body.append(_text(round(x(v), 1), bottom + 20, f"{v // 1000}K" if v else "0", 12, _MUTED, "middle"))
    body += [f'<line x1="{x(RECOMMENDED):.1f}" x2="{x(RECOMMENDED):.1f}" y1="{top - 14}" y2="{bottom}" stroke="{_MUTED}" stroke-dasharray="4 4"/>', _text(x(RECOMMENDED) + 8, top - 6, "compacts from here", 12, _MUTED)]
    body += [f'<circle cx="{x(size):.1f}" cy="{y(s):.1f}" r="4" fill="{_AFTER}" fill-opacity="0.55"/>' for size, s in each]
    body.append(_text((left + right) / 2, bottom + 42, "largest context the session reached", 12, _MUTED, "middle"))
    for i, note in enumerate((f"SIMULATED from recorded token counts of one person. {len(each) - len(long)} sessions under 120K save nothing.",
                              f"The other {len(long)} save {median(long):.0%} in the middle case; {sum(s < 0 for s in long)} would have used slightly more.")):
        body.append(_text(24, bottom + 72 + 18 * i, note, 12, _MUTED))
    return _svg("The longer the session, the more it saves", f"{len(each)} sessions; the {len(long)} over 120K save {median(long):.0%} in the middle case.", bottom + 106, body)


def _all_kept_plot(t: dict) -> str:
    left, wide = 210, 440
    x = lambda v: left + wide * v
    rows = (("Summary alone", t["summary"], _AFTER), ("Summary + recall", t["either"], _AFTER), ("Summary + random search", t["either_by_luck"], "#8a8f98"))
    body = [_text(24, 56, f"Facts used again after {t['measured']} real compactions: how many could still be found.", fill=_MUTED)]
    for i, (name, v, color) in enumerate(rows):
        y, (low, high) = 82 + 50 * i, v["ci95"]
        body += [_text(left - 14, y + 20, name, anchor="end", weight=600), f'<rect x="{left}" y="{y}" width="{wide}" height="30" rx="4" fill="{_EMPTY}"/>',
                 f'<rect x="{left}" y="{y}" width="{wide * v["mean"]:.1f}" height="30" rx="4" fill="{color}"/>',
                 f'<line x1="{x(low):.1f}" x2="{x(high):.1f}" y1="{y + 15}" y2="{y + 15}" stroke="{_INK}" stroke-width="2"/>', _text(_W - 24, y + 20, f"{v['mean']:.0%}", 16, weight=600, anchor="end")]
    y = 82 + 50 * len(rows) + 20
    for i, note in enumerate(("MEASURED on one person's sessions, by a fixed rule. A fact is a file, identifier, link or number. The black line is the 95% interval.",
                              "It shows whether a fact can be found, not whether Claude would look for it. recall was improved on these same sessions.")):
        body.append(_text(24, y + 18 * i, note, 12, _MUTED))
    return _svg("What can still be found after compacting", "; ".join(f"{n}: {v['mean']:.0%}" for n, v, _ in rows) + ".", y + 32, body)


def draw() -> dict[str, str]:
    contexts, c = load()
    ends = json.loads((HERE / "session.json").read_text(encoding="utf-8"))["turn_ends"]
    own = json.loads((HERE / "own_sessions.json").read_text(encoding="utf-8"))
    return {"own-sessions.svg": _mine_plot(own), "saved-by-session.svg": _each_plot(own["each"]),
            "kept-all-sessions.svg": _all_kept_plot(json.loads((HERE / "own_kept.json").read_text(encoding="utf-8"))),
            "savings-by-length.svg": _length_plot(by_length(contexts, ends, c)), "what-is-kept.svg": _kept_plot(kept(), contexts, c),
            "context-per-call.svg": _context_plot(contexts, c), "total-input.svg": _total_plot(table([contexts], c))}


def my_sessions(root: Path) -> list[list[int]]:
    """The context of every call in every transcript. A call copied into a forked session counts once."""
    seen, out = set(), []
    pre = "\\\\?\\" if os.name == "nt" else ""
    for folder, _, names in os.walk(pre + os.path.abspath(root)):
        for name in sorted(n for n in names if n.endswith(".jsonl")):
            main_calls, side_calls = [], []         # a subagent has a context of its own
            with open(os.path.join(folder, name), encoding="utf-8", errors="replace") as f:
                for line in f:
                    if '"usage"' not in line:
                        continue
                    try:
                        e = json.loads(line)
                    except ValueError:
                        continue
                    m = e.get("message") or {}
                    u = m.get("usage")
                    if e.get("type") != "assistant" or not u or m.get("id") in seen:
                        continue
                    seen.add(m.get("id"))
                    size = sum(u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
                    if size:
                        (side_calls if e.get("isSidechain") else main_calls).append(size)
            out += [s for s in (main_calls, side_calls) if s]
    return out


def main(args: list[str]) -> int:
    contexts, c = load()
    if args[:1] == ["--mine"] and len(args) <= 2:
        mine = my_sessions(Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects")
        if not mine:
            print("no recorded sessions found")
            return 1
        long = [s for s in mine if max(s) > RECOMMENDED]
        print(f"{len(mine)} sessions, {len(long)} of them over {RECOMMENDED:,} tokens of context; the largest reached {max(map(max, mine)):,}.\n")
        print(render(table(mine, c)))
        t = totals(mine, c)
        pct = lambda v: f"{v[1]:.0%} ({min(v):.0%} to {max(v):.0%})"
        print(f"\nAgainst the default of about {DEFAULT:,}: {pct(t['saved_tokens'])} fewer input tokens, {pct(t['saved_input_cost'])} less input cost.")
        if len(args) == 2:
            text = json.dumps(t, indent=1) if args[1].endswith(".json") else _mine_plot(t)
            Path(args[1]).write_bytes(text.encode("utf-8"))
            print(f"\nsaved: {args[1]}")
        return 0
    if args:
        print(__doc__)
        return 2
    (HERE / "plots").mkdir(exist_ok=True)
    for name, svg in draw().items():
        (HERE / "plots" / name).write_bytes(svg.encode("utf-8"))
    print(render(table([contexts], c)))
    k = kept()
    both = sum(a or b for a, b in zip(k["summary"], k["recall"]))
    print(f"\nAnswers left after the real compaction, of {len(k['questions'])}: summary {sum(k['summary'])}, "
          f"recall {sum(k['recall'])}, either {both}. A search prints {k['recall_chars']:,} characters on average.")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
