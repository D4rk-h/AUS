"""Single home for every repository path the test suite uses."""

import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

PLUGIN_PATH = REPO_ROOT / ".claude-plugin" / "plugin.json"
MARKETPLACE_PATH = REPO_ROOT / ".claude-plugin" / "marketplace.json"
NOTICE_PATH = REPO_ROOT / "NOTICE"
LICENSE_PATH = REPO_ROOT / "LICENSE"
SKILLS_DIR = REPO_ROOT / "skills"
BASELINE_PATH = REPO_ROOT / "eval" / "baseline.json"
README_PATH = REPO_ROOT / "README.md"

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
