"""Single home for every repository path the test suite uses."""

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
