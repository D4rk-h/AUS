import json

from conftest import LICENSE_PATH, MARKETPLACE_PATH, NOTICE_PATH, PLUGIN_PATH, REPO_ROOT


def test_plugin_manifest_declares_required_fields():
    m = json.loads(PLUGIN_PATH.read_text(encoding="utf-8"))
    assert m["name"] == "aus"
    # The declared license must agree with the LICENSE file on disk.
    assert m["license"] == "AGPL-3.0"
    assert "AFFERO GENERAL PUBLIC LICENSE" in LICENSE_PATH.read_text(encoding="utf-8")
    assert m["repository"] == "https://github.com/D4rk-h/AUS"

def test_marketplace_colists_superpowers_from_obra():
    entries = json.loads(MARKETPLACE_PATH.read_text(encoding="utf-8"))["plugins"]
    names = {e["name"] for e in entries}
    assert names == {"aus", "superpowers"}
    by_name = {e["name"]: e for e in entries}
    sp = by_name["superpowers"]
    assert sp["source"] == {"source": "url", "url": "https://github.com/obra/superpowers.git"}
    assert "version" not in sp
    assert sp["author"]["name"] == "Jesse Vincent"
    assert by_name["aus"]["source"] == "./"

def test_notice_credits_every_upstream():
    text = NOTICE_PATH.read_text(encoding="utf-8")
    for who in ("Jesse Vincent", "Safi Shamsi", "Affaan Mustafa", "D4rk-h"):
        assert who in text

def test_notice_says_the_bootstrap_only_offers_graphify():
    """/aus-bootstrap exists now, and it installs nothing without a yes."""
    text = NOTICE_PATH.read_text(encoding="utf-8")
    assert "pip install graphifyy" in text
    assert "installed as an external dependency by the AUS bootstrap" not in text
    assert "/aus-bootstrap checks for it and offers to run that command" in text
    assert "only after the user agrees" in text
    # And the reference already says the user installs it; the two must not disagree.
    readme = (REPO_ROOT / "docs" / "reference.md").read_text(encoding="utf-8")
    assert "you install yourself with `pip install graphifyy`" in readme


def test_pytest_puts_every_import_root_on_the_path():
    """No test inserts sys.path by hand; pyproject.toml is the single home."""
    import re

    toml = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    pythonpath = re.search(r"^pythonpath = \[(.*)\]$", toml, re.M).group(1)
    assert {s.strip().strip('"') for s in pythonpath.split(",")} == {".", "tests", "hooks"}
    for test_file in sorted((REPO_ROOT / "tests").glob("*.py")):
        text = test_file.read_text(encoding="utf-8")
        hand_rolled = re.search(r"^\s*sys\.path\.(insert|append)\(", text, re.M)
        assert not hand_rolled, f"{test_file}: {hand_rolled.group(0).strip()}"
