"""Single home for every repository path the test suite uses."""

import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

PLUGIN_PATH = REPO_ROOT / ".claude-plugin" / "plugin.json"
MARKETPLACE_PATH = REPO_ROOT / ".claude-plugin" / "marketplace.json"
NOTICE_PATH = REPO_ROOT / "NOTICE"
LICENSE_PATH = REPO_ROOT / "LICENSE"
SKILLS_DIR = REPO_ROOT / "skills"
COMMANDS_DIR = REPO_ROOT / "commands"
BASELINE_PATH = REPO_ROOT / "eval" / "baseline.json"
README_PATH = REPO_ROOT / "README.md"
# The detail lives here; the README only summarises it.
DOC_PATHS = [REPO_ROOT / "docs" / n for n in ("guard.md", "results.md", "reference.md")]

_HOOK_DIR = REPO_ROOT / "hooks" / "aus_hooks"
HOOK_MODULES = sorted(_HOOK_DIR.glob("*.py")) if _HOOK_DIR.is_dir() else []


def baseline():
    """eval/baseline.json: the one home for the always-on caps and the ceiling.

    Three test files used to carry their own copies of these numbers, and one of
    them disagreed with the others (a 400-character per-skill cap against a
    900-character ceiling for three skills). Read them from here instead.
    """
    return json.loads(BASELINE_PATH.read_text(encoding="utf-8"))


import pytest


@pytest.fixture
def aus_plugin_root():
    """The AUS plugin root. The repository root is the plugin root, because
    .claude-plugin/plugin.json lives directly under it."""
    return REPO_ROOT


@pytest.fixture
def clean_plugin(tmp_path):
    """A clean temp copy of the plugin parts: run_arm refuses the repository itself."""
    from bench.arms import ARMS
    return ARMS["aus"].stage_plugin(tmp_path / "plugin")


FIXTURES_DIR = REPO_ROOT / "bench" / "fixtures"
# The id is deliberately neutral: it travels with the fixture, and a name that
# described the next step would hand the answer to any arm that saw it.
FIRST_FIXTURE_ID = "py-textstats"


@pytest.fixture
def first_fixture():
    """The first benchmark scenario, built by bench/build_fixture.py."""
    return FIXTURES_DIR / FIRST_FIXTURE_ID


# The pre-registration: scenarios, arms, budgets and thresholds, committed before
# any result exists. Its git timestamp is the evidence (spec section 7, control 9).
PREREG = REPO_ROOT / "bench" / "preregistration.md"
# Where every result file lives, transcripts included. Each must be first committed
# after the pre-registration's last commit.
RESULTS = REPO_ROOT / "bench" / "results"
RESULT_FILE = RESULTS / "2026-12-22-first-run.md"
BENCH_README = REPO_ROOT / "bench" / "README.md"

# Identity for the throwaway git repositories tests build. Signing is off only there:
# those repositories are deleted with tmp_path and never reach this one.
GIT_ID = ["-c", "user.name=t", "-c", "user.email=t@t.invalid", "-c", "commit.gpgsign=false"]


LIVE_ENV = "AUS_LIVE_BENCH"


def pytest_collection_modifyitems(config, items):
    """`live` tests launch the real claude CLI and spend model usage. They run only
    when AUS_LIVE_BENCH=1 is set and the CLI is on PATH, so the default suite costs
    nothing and passes on a machine (or CI runner) with no Claude login."""
    import os
    import shutil

    if os.environ.get(LIVE_ENV) == "1" and shutil.which("claude"):
        return
    skip = pytest.mark.skip(reason=f"live: set {LIVE_ENV}=1 with the claude CLI on PATH")
    for item in items:
        if "live" in item.keywords:
            item.add_marker(skip)
