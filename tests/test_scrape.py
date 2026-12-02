"""Checks the ESPN scraper against saved ESPN responses (no network needed)."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
import scrape  # noqa: E402

CACHE = Path(__file__).parent / "fixtures" / "espn_cache.json"


def test_helpers():
    assert scrape.method_label({"displayName": "Decision - Unanimous"}) == "U-DEC"
    assert scrape.method_label({"displayName": "Submission"}) == "SUB"
    assert scrape.method_label({"displayName": "KO/TKO"}) == "KO/TKO"
    assert scrape.method_label({"displayName": "Draw - Majority"}).startswith("DRAW")
    assert scrape.dob("27/10/1991") == "Oct 27, 1991"


def test_one_bout_end_to_end(tmp_path):
    out = tmp_path / "data.json"
    env = {**os.environ, "UFC_CACHE": str(CACHE), "UFC_BOUT_LIMIT": "1", "UFC_OUT": str(out),
           "UFC_NOW": "2026-12-02T12:00:00+00:00"}
    r = subprocess.run([sys.executable, str(ROOT / "scrape.py")], env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    d = json.loads(out.read_text())
    ev = d["events"][0]
    assert ev["name"].startswith("UFC Fight Night: Adesanya") and ev["date"] == "December 05, 2026"
    f = {x["name"]: x for x in d["fighters"].values()}
    mago = f["Shara Magomedov"]
    assert mago["rec"].startswith("17-1") and mago["s"]["SLpM"] == "5.55" and mago["s"]["Str. Def"] == "45%"
    izzy = f["Israel Adesanya"]
    assert len(izzy["h"]) >= 15 and izzy["h"][0]["r"] in ("Win", "Loss", "Draw", "NC")
    assert all(h["opp"] and h["dt"] and h["m"] for h in izzy["h"])
