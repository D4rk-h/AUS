"""Draw the published result as SVG files, with the standard library only.

Every token figure comes from the graded runs, and every run is a mark: with three runs
per arm a bar of means would hide how few there are. Axes start at zero. A result that is
not publishable is not drawn. The check made after the runs is read from the table in the
result document, and its panel says that it was not pre-registered.
"""

import re
from pathlib import Path
from xml.sax.saxutils import escape

from bench.report import Report

ARMS = {"oracle": ("Full chat (Oracle)", "#00b894"), "aus": ("AUS", "#257de0"),
        "baseline": ("No notes (Baseline)", "#f47230")}
KINDS = {"positive": "AUS's notes should help here", "negative": "control: the notes should not help here"}
_BG, _INK, _MUTED, _GRID, _EMPTY = "#ffffff", "#191919", "#666666", "#e3e3e3", "#ececec"
_W, _LEFT, _RIGHT = 760, 180, 640       # the plot runs from _LEFT to _RIGHT; means sit right of it
_ROW = 44


def _text(x, y, s, size=13, fill=_INK, anchor="start", weight=400) -> str:
    return (f'<text x="{x:g}" y="{y:g}" font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(s)}</text>')


def _svg(title: str, desc: str, height: int, body: list[str]) -> str:
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {_W} {height}" width="{_W}" height="{height}" '
        'role="img" aria-labelledby="t d" font-family="system-ui, -apple-system, Segoe UI, Helvetica, Arial, sans-serif">',
        f'<title id="t">{escape(title)}</title>', f'<desc id="d">{escape(desc)}</desc>',
        f'<rect width="{_W}" height="{height}" rx="6" fill="{_BG}"/>', _text(24, 34, title, 18, weight=600),
        *body, "</svg>"]) + "\n"


def _step(top: float) -> int:
    return next(s for s in (5_000, 10_000, 20_000, 50_000, 100_000, 200_000, 500_000) if top / s <= 6)


def _tokens(report: Report, metric: str, title: str, notes: list[str]) -> str:
    cells = [row["arms"][arm][metric] for row in report.per_scenario for arm in ARMS]
    top = max(max(c["values"]) for c in cells if c)
    step = _step(top)
    end = -(-top // step) * step
    x = lambda v: _LEFT + (_RIGHT - _LEFT) * v / end
    body = [_text(24, 56, "Lower is better. Each dot is one run; the vertical line is the mean of the arm's correct runs.",
                  fill=_MUTED)]
    y, said = 92, []
    for row in report.per_scenario:
        body += [_text(24, y, row["scenario"], 14, weight=600),
                 _text(24 + 9 * len(row["scenario"]), y, KINDS[row["kind"]], fill=_MUTED),
                 _text(_W - 24, y, "mean", 12, _MUTED, "end")]
        y0, y1 = y + 12, y + 12 + _ROW * len(ARMS)
        for v in range(0, end + 1, step):
            body += [f'<line x1="{x(v):.1f}" x2="{x(v):.1f}" y1="{y0}" y2="{y1}" stroke="{_GRID}"/>',
                     _text(round(x(v), 1), y1 + 17, f"{v // 1000}K" if v else "0", 12, _MUTED, "middle")]
        for i, (arm, (label, color)) in enumerate(ARMS.items()):
            mid, cell = y0 + _ROW * i + _ROW / 2, row["arms"][arm][metric]
            body.append(_text(_LEFT - 14, mid + 4, label, anchor="end"))
            mean = f"{cell['mean']:,.0f}" if cell else "none correct"
            said.append(f"{row['scenario']}, {label}: {mean}")
            body.append(_text(_W - 24, mid + 4, mean, weight=600, anchor="end"))
            if not cell:
                continue
            body.append(f'<line x1="{x(cell["mean"]):.1f}" x2="{x(cell["mean"]):.1f}" y1="{mid - 17:g}" '
                        f'y2="{mid + 17:g}" stroke="{_INK}" stroke-width="2"/>')
            # One height per run, so that runs with nearly the same value stay visible.
            spread = 11 * (len(cell["values"]) - 1) / 2
            body += [f'<circle cx="{x(v):.1f}" cy="{mid - spread + 11 * n:g}" r="5" fill="{color}" '
                     f'stroke="{_BG}" stroke-width="1.5"/>' for n, v in enumerate(cell["values"])]
        y = y1 + 54
    for note in notes:
        body.append(_text(24, y - 14, note, 12, _MUTED))
        y += 18
    return _svg(title, "Means. " + "; ".join(said) + ".", y - 6, body)


def later_check(result_text: str) -> dict[str, dict[str, tuple[int, int]]]:
    """The behavioural check's table in the result document: scenario, arm, (passed, runs)."""
    rows = re.findall(r"^\| `([\w-]+)`: runs that behave as .*? \| (\d)/(\d) \| (\d)/(\d) \| (\d)/(\d) \|$",
                      result_text, re.M)
    if not rows:
        raise ValueError("the result document has no table of the behavioural check")
    return {r[0]: {arm: (int(r[1 + 2 * i]), int(r[2 + 2 * i])) for i, arm in enumerate(ARMS)} for r in rows}


def _correct(report: Report, check: dict) -> str:
    graded = {r["scenario"]: {a: (r["arms"][a]["correct"], r["arms"][a]["runs"]) for a in ARMS}
              for r in report.per_scenario}
    if set(check) != set(graded):
        raise ValueError(f"the behavioural check covers {sorted(check)}, the result {sorted(graded)}")
    panels = [(_LEFT + 10, "Official grade", "right files edited, pre-registered", graded),
              (_LEFT + 290, "Later check", "right behaviour, NOT pre-registered", check)]
    body = [_text(24, 56, "Each square is one run; filled means it passed.", fill=_MUTED)]
    for x0, head, sub, _ in panels:
        body += [_text(x0, 90, head, 14, weight=600), _text(x0, 108, sub, 12, _MUTED)]
    y, said = 142, []
    for row in report.per_scenario:
        s = row["scenario"]
        body += [_text(24, y, s, 14, weight=600)]
        for i, (arm, (label, color)) in enumerate(ARMS.items()):
            mid = y + 26 + 32 * i
            body.append(_text(_LEFT - 14, mid + 4, label, anchor="end"))
            for x0, head, _, data in panels:
                good, runs = data[s][arm]
                said.append(f"{head}, {s}, {label}: {good} of {runs}")
                body += [f'<rect x="{x0 + 26 * n}" y="{mid - 10:g}" width="20" height="20" rx="4" '
                         f'fill="{color if n < good else _EMPTY}"/>' for n in range(runs)]
                body.append(_text(x0 + 26 * runs + 6, mid + 4, f"{good} of {runs}"))
        y += 26 + 32 * len(ARMS) + 24
    for note in ("The later check was made by Claude agents after the results were known, and changes no grade.",
                 "On py-textstats the Baseline could not have passed it: the specification was only in the chat and in AUS's notes."):
        body.append(_text(24, y - 8, note, 12, _MUTED))
        y += 18
    return _svg("Did the resumed session do the right thing?", "; ".join(said) + ".", y, body)


def draw(report: Report, result_text: str) -> dict[str, str]:
    """File name to SVG text."""
    if not report.publishable:
        raise ValueError(f"a result that is not publishable is not drawn: {report.blocked_reason}")
    few = f"{report.prereg.repetitions} runs per arm: too few for statistical significance. Measured on an earlier version of AUS."
    return {
        "correct.svg": _correct(report, later_check(result_text)),
        "tokens-first-edit.svg": _tokens(report, "first_action_tokens", "Input tokens until the first edit", [
            few, "About 30,000 tokens of each AUS and Baseline figure are the fixed cost of Claude Code itself."]),
        "tokens-whole-run.svg": _tokens(report, "input_tokens", "Input tokens over the whole run", [
            few, "On py-textstats a shell fault on the test machine caused about 78% of AUS's excess over the Baseline;",
            "without it AUS was still about 36% above. The same fault hit two Oracle runs, and one Baseline run on scenario-02."]),
    }


def write(report: Report, result_file: Path, out: Path) -> list[Path]:
    drawn = draw(report, result_file.read_text(encoding="utf-8"))
    out.mkdir(parents=True, exist_ok=True)
    for name, svg in drawn.items():
        (out / name).write_bytes(svg.encode("utf-8"))
    return [out / name for name in drawn]
