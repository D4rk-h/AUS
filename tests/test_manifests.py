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
    sp = next(e for e in entries if e["name"] == "superpowers")
    assert "obra/superpowers" in json.dumps(sp["source"])
    assert sp["author"]["name"] == "Jesse Vincent"

def test_notice_credits_every_upstream():
    text = NOTICE_PATH.read_text(encoding="utf-8")
    for who in ("Jesse Vincent", "Safi Shamsi", "Affaan Mustafa", "D4rk-h"):
        assert who in text
