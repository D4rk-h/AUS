"""The committed plots are what the graded runs draw, and hide nothing that limits them."""

import copy
import dataclasses
import re
import xml.etree.ElementTree as ET

import pytest

from bench.matrix import load_results
from bench.plots import ARMS, draw, later_check
from bench.prereg import load_prereg
from bench.report import build_report
from conftest import BENCH_README, REPO_ROOT, RESULT_FILE, RESULTS

PLOTS = RESULTS / "plots"
TEXT = RESULT_FILE.read_text(encoding="utf-8")
SVG = "{http://www.w3.org/2000/svg}"


@pytest.fixture(scope="module")
def report():
    return build_report(load_results(RESULTS, load_prereg()), load_prereg())


@pytest.fixture(scope="module")
def drawn(report):
    return draw(report, TEXT)


def test_the_committed_plots_are_what_the_data_draws(drawn):
    """Editing a plot, or a number behind it, breaks this. Redraw with `python -m bench plots`."""
    assert {p.name for p in PLOTS.iterdir()} == set(drawn)
    for name, svg in drawn.items():
        assert (PLOTS / name).read_bytes().decode("utf-8") == svg, name


@pytest.mark.parametrize("name, metric", [("tokens-first-edit.svg", "first_action_tokens"),
                                          ("tokens-whole-run.svg", "input_tokens")])
def test_every_run_is_a_dot_at_its_value_on_an_axis_from_zero(report, drawn, name, metric):
    root = ET.fromstring(drawn[name])
    dots = [float(c.get("cx")) for c in root.iter(SVG + "circle")]
    ticks = [(float(t.get("x")), t.text) for t in root.iter(SVG + "text") if re.fullmatch(r"0|\d+K", t.text)]
    zero = next(x for x, t in ticks if t == "0")
    far, label = max(ticks)
    per_px = int(label[:-1]) * 1000 / (far - zero)
    values = [v for row in report.per_scenario for arm in ARMS for v in row["arms"][arm][metric]["values"]]
    assert len(dots) == len(values) == 18
    for cx, value in zip(dots, values):
        assert (cx - zero) * per_px == pytest.approx(value, abs=per_px)


def test_the_limits_are_inside_the_images(drawn):
    assert "NOT pre-registered" in drawn["correct.svg"] and "changes no grade" in drawn["correct.svg"]
    assert "could not have passed it" in drawn["correct.svg"]
    for name in ("tokens-first-edit.svg", "tokens-whole-run.svg"):
        assert "too few for statistical significance. Measured on an earlier version of AUS." in drawn[name]
    assert "shell fault" in drawn["tokens-whole-run.svg"]


def test_a_changed_value_changes_the_plot(report, drawn):
    other = copy.deepcopy(report)
    other.per_scenario[0]["arms"]["aus"]["input_tokens"]["values"][0] += 20_000
    assert draw(other, TEXT)["tokens-whole-run.svg"] != drawn["tokens-whole-run.svg"]


def test_an_unpublishable_result_is_not_drawn(report):
    with pytest.raises(ValueError, match="not publishable"):
        draw(dataclasses.replace(report, publishable=False, blocked_reason="x"), TEXT)


def test_the_later_check_comes_from_the_document():
    assert later_check(TEXT)["py-textstats"] == {"oracle": (3, 3), "aus": (3, 3), "baseline": (0, 3)}
    with pytest.raises(ValueError):
        later_check("no table")


@pytest.mark.parametrize("page", [REPO_ROOT / "docs" / "results.md", BENCH_README, RESULT_FILE], ids=lambda p: p.name)
def test_each_page_shows_every_plot(page, drawn):
    links = re.findall(r"!\[[^\]]+\]\(([^)]+\.svg)\)", page.read_text(encoding="utf-8"))
    shown = {(page.parent / x).resolve() for x in links}
    assert {p for p in shown if p.parent == PLOTS.resolve()} == {(PLOTS / n).resolve() for n in drawn}
