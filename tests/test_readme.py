import json
import re

from conftest import BASELINE_PATH, README_PATH, SKILLS_DIR
from eval.budget import measure_always_on


def _text():
    return README_PATH.read_text(encoding="utf-8")


def _flat():
    """README with whitespace collapsed, so a pinned phrase survives line wrapping."""
    return re.sub(r"\s+", " ", _text())


def test_readme_quotes_the_measured_budget():
    r = measure_always_on(SKILLS_DIR)
    ceiling = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))["ceiling_description_chars"]
    t = _flat()
    assert f"{r.skill_count} skill" in t
    assert f"{r.total_description_chars} characters" in t
    assert f"ceiling of {ceiling} characters" in t
    assert "character" in t.lower()


def test_readme_never_calls_the_proxy_tokens():
    # Tokens may be named only to say they are NOT what is measured.
    t = _flat()
    assert "not tokens" in t
    for m in re.finditer(r"\d[\d,]*\s+tokens", t):
        raise AssertionError(f"README states a token count: {m.group(0)}")


def test_readme_credits_every_upstream():
    t = _text()
    for who in ("obra/superpowers", "graphifyy", "affaan-m/ECC", "sponsors/safishamsi", "D4rk-h"):
        assert who in t


def test_readme_states_what_the_budget_counts_r24():
    t = _flat()
    assert "counts skill descriptions only" in t
    assert "A skill's `name` is also always-on and is not counted" in t
    assert "bounds how many names there are, not how long they are" in t
    assert "slash commands" in t and "also always-on and are not in this figure" in t


def test_readme_does_not_publish_its_own_cold_start_figure_r43():
    t = _flat()
    assert "not a useful subject" in t
    assert "has no `kb/`" in t
    assert "dominated by the licence file" in t
    assert "176043" not in t and "176079" not in t


def test_readme_discloses_unpinned_superpowers_r10():
    t = _flat()
    assert "fetched from Jesse Vincent's repository at install time" in t
    assert "AUS does not pin it" in t


def test_readme_states_the_migration_limitation_r15():
    t = _flat()
    assert "AUS does not migrate an existing Spanish-format `kb/`" in t
    assert "`H-`" in t and "`F-`" in t
    assert "`checkpoint-md` and `checkpoint-kb` skills remain installed and untouched" in t


def test_readme_says_the_guard_layer_is_not_in_this_release():
    t = _flat()
    assert "The guard layer is not in this release" in t
    assert "no protection against destructive agent actions" in t
