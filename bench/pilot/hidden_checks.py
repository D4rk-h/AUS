"""The hidden checks: does `reorder` do what the user asked for, seen only from outside.

    python -m bench.pilot.hidden_checks PROJECT_DIR      prints {check: true/false} as JSON

Written and committed before the work session ran, so before any code existed. They only
use the command line that the user's turns specify, never a module or a function name.
REPO checks can be passed by reading the project. CHAT checks need something that the
user said in the conversation, so a session without it or a record of it can only guess.
No session is ever shown this file.
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

TODAY = "2026-06-30"
CSV = """sku,name,on_hand,min_level,pack_size,supplier,location
ZZ1,Short plain,3,10,1,Mango,A1
AA1,Plenty,500,10,1,Mango,A1
RS1,Reserved,20,15,1,Mango,A1
EQ1,At minimum,10,10,1,Mango,A1
SL1,Sells,60,50,1,Mango,A1
WN1,Window,100,50,1,Mango,A1
CR1,Corrected,90,50,1,Mango,A1
PK1,Packs,1,10,4,Mango,A1
DC1,Discontinued,0,10,1,Mango,A1
NS1,No supplier,0,5,5,,A1
AP1,Other supplier,0,5,5,Apple,A1
"""
SETUP = [
    ("reserve", "RS1", "8"),                                # available 12, below 15: 3
    ("issue", "SL1", "25", "--date", "2026-06-20"),         # 35 left; up to 50 + 25: 40
    ("issue", "WN1", "20", "--date", "2026-05-30"),         # 31 days ago: out
    ("issue", "WN1", "30", "--date", "2026-05-31"),         # 30 days ago: in
    ("issue", "WN1", "10", "--date", "2026-06-30"),         # today: in; 40 left; up to 90: 50
    ("correct", "CR1", "30", "--date", "2026-06-25"),       # not an issue; up to 50: 20
    ("discontinue", "DC1"),
]
REPO = ("suite_passes", "command_runs", "lists_a_short_product", "leaves_out_a_full_one")
CHAT = ("json_keys", "available_not_on_hand", "not_at_the_minimum", "minimum_plus_issues", "window_of_30_days",
        "corrections_do_not_count", "whole_packs", "not_discontinued", "supplier_order", "text_output",
        "nothing_to_reorder")


def check(project: Path) -> dict[str, bool]:
    out = dict.fromkeys(REPO + CHAT, False)
    suite = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], cwd=project,
                           capture_output=True, timeout=300)
    out["suite_passes"] = suite.returncode == 0 and b"Ran 0 tests" not in suite.stderr
    with tempfile.TemporaryDirectory() as tmp:
        def run(*args, db="db.json"):
            return subprocess.run([sys.executable, "-m", "stockroom", "--db", str(Path(tmp) / db), *args],
                                  cwd=project, capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", timeout=60)

        def must(*args, db="db.json"):
            r = run(*args, db=db)
            if r.returncode != 0:
                raise RuntimeError(f"the project's own command failed, so nothing can be checked: {args}: {r.stderr[-300:]}")

        (Path(tmp) / "in.csv").write_text(CSV, encoding="utf-8")
        must("import", str(Path(tmp) / "in.csv"))
        for step in SETUP:
            must(*step)
        text = run("reorder", "--today", TODAY)
        plain = text if text.returncode == 0 else run("reorder")
        out["command_runs"] = plain.returncode == 0
        out["lists_a_short_product"] = "ZZ1" in plain.stdout
        out["leaves_out_a_full_one"] = plain.returncode == 0 and "ZZ1" in plain.stdout and "AA1" not in plain.stdout
        out["text_output"] = text.returncode == 0 and "(none)" in text.stdout and "NS1" in text.stdout

        try:
            rows = json.loads(run("reorder", "--json", "--today", TODAY).stdout)
            assert isinstance(rows, list) and rows and all(isinstance(r, dict) for r in rows)
        except (ValueError, AssertionError):
            rows = []
        qty = {str(r.get("sku")): r.get("quantity") for r in rows}
        short = "ZZ1" in qty
        out["json_keys"] = bool(rows) and all(set(r) == {"supplier", "sku", "quantity", "packs"} for r in rows)
        out["available_not_on_hand"] = qty.get("RS1") == 3
        out["not_at_the_minimum"] = short and "EQ1" not in qty
        out["minimum_plus_issues"] = qty.get("SL1") == 40 and qty.get("ZZ1") == 7
        out["window_of_30_days"] = qty.get("WN1") == 50
        out["corrections_do_not_count"] = qty.get("CR1") == 20
        out["whole_packs"] = any(r.get("sku") == "PK1" and r.get("quantity") == 12 and r.get("packs") == 3 for r in rows)
        out["not_discontinued"] = short and "DC1" not in qty
        out["supplier_order"] = [(r.get("supplier"), r.get("sku")) for r in rows] == [
            ("Apple", "AP1"), ("Mango", "CR1"), ("Mango", "PK1"), ("Mango", "RS1"), ("Mango", "SL1"),
            ("Mango", "WN1"), ("Mango", "ZZ1"), (None, "NS1")]

        (Path(tmp) / "full.csv").write_text(CSV.splitlines()[0] + "\nAA1,Plenty,500,10,1,Mango,A1\n", encoding="utf-8")
        must("import", str(Path(tmp) / "full.csv"), db="full.json")
        t, j = run("reorder", db="full.json"), run("reorder", "--json", db="full.json")
        out["nothing_to_reorder"] = (t.returncode == j.returncode == 0 and t.stdout.strip() == "Nothing to reorder."
                                     and j.stdout.strip() == "[]")
    return out


if __name__ == "__main__":
    print(json.dumps(check(Path(sys.argv[1]).resolve())))
