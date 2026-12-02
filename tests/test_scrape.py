"""Checks the parsers against saved UFCStats pages (no network needed)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import scrape  # noqa: E402

FX = Path(__file__).parent / "fixtures"


def test_events():
    ev = scrape.parse_events((FX / "up.html").read_text())
    assert len(ev) >= 1 and ev[0]["id"] and ev[0]["date"]


def test_event_bouts():
    b = scrape.parse_event((FX / "ev.html").read_text())
    assert len(b) >= 5 and all(len(x["f"]) == 2 and x["wc"] for x in b)


def test_fighter():
    f = scrape.parse_fighter("06734ca9d88dec3a", (FX / "f1.html").read_text())
    assert f["name"] == "Shara Magomedov" and f["rec"].startswith("17-")
    assert f["s"]["SLpM"] and f["h"] and f["h"][0]["r"] in ("Win", "Loss", "Draw", "NC")
    assert f["h"][0]["m"] and f["h"][0]["dt"]
