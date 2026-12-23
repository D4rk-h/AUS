"""What would an earlier compaction have saved? Replay recorded sessions; no model runs.

    python -m bench.replay          print the published replay and draw its plots
    python -m bench.replay --mine   the same sums over your own sessions, printed only

Every model call processes the whole context again, so the input tokens of a session are
the sum of its context over its calls. The replay takes the context of each recorded call
and lowers it, from the first call after the window is reached, by what a compaction drops.

It is a SIMULATION. It assumes that the session would have made the same calls afterwards,
and it cannot see whether the work would have been as good. What Claude reads again after
compacting is unknown, so every figure is given for a range of it (REREAD).
`--mine` reads only the token counters of your transcripts, and sends and saves nothing.
"""

import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path

from bench.plots import _BG, _GRID, _INK, _MUTED, _W, _svg, _text

HERE = Path(__file__).resolve().parent / "early_compaction"
WINDOWS = (100_000, 120_000, 150_000, 200_000)
RECOMMENDED = 120_000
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
    lines = ["| compacts at | compactions | input tokens | change | change in cost |", "|---|---|---|---|---|",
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


def draw() -> dict[str, str]:
    contexts, c = load()
    return {"context-per-call.svg": _context_plot(contexts, c), "total-input.svg": _total_plot(table([contexts], c))}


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
    if args == ["--mine"]:
        mine = my_sessions(Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects")
        if not mine:
            print("no recorded sessions found")
            return 1
        long = [s for s in mine if max(s) > RECOMMENDED]
        print(f"{len(mine)} sessions, {len(long)} of them over {RECOMMENDED:,} tokens of context; the largest reached {max(map(max, mine)):,}.\n")
        print(render(table(mine, c)))
        return 0
    if args:
        print(__doc__)
        return 2
    (HERE / "plots").mkdir(exist_ok=True)
    for name, svg in draw().items():
        (HERE / "plots" / name).write_bytes(svg.encode("utf-8"))
    print(render(table([contexts], c)))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
