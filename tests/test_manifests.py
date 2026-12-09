import json

from conftest import LICENSE_PATH, MARKETPLACE_PATH, NOTICE_PATH, PLUGIN_PATH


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

def test_notice_does_not_credit_a_bootstrap_that_does_not_exist():
    """/aus-bootstrap is designed and deferred; the user installs graphify."""
    text = NOTICE_PATH.read_text(encoding="utf-8")
    assert "pip install graphifyy" in text
    assert "installed as an external dependency by the AUS bootstrap" not in text
    assert "/aus-bootstrap is designed but not in" in text
    # And the README already says the user installs it; the two must not disagree.
    readme = (NOTICE_PATH.parent / "README.md").read_text(encoding="utf-8")
    assert "you install yourself with `pip install graphifyy`" in readme


def test_pytest_puts_every_import_root_on_the_path():
    """No test inserts sys.path by hand; pyproject.toml is the single home."""
    import re

    toml = (NOTICE_PATH.parent / "pyproject.toml").read_text(encoding="utf-8")
    pythonpath = re.search(r"^pythonpath = \[(.*)\]$", toml, re.M).group(1)
    assert {s.strip().strip('"') for s in pythonpath.split(",")} == {".", "tests", "hooks"}
    for test_file in sorted((NOTICE_PATH.parent / "tests").glob("*.py")):
        text = test_file.read_text(encoding="utf-8")
        hand_rolled = re.search(r"^\s*sys\.path\.(insert|append)\(", text, re.M)
        assert not hand_rolled, f"{test_file}: {hand_rolled.group(0).strip()}"
