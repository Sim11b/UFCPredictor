"""Scrape upcoming UFC cards and fighter histories from UFCStats.com.

Writes web/data/data.json, which the web app reads. Run by GitHub Actions
(.github/workflows/refresh.yml) and can be run by hand: python scrape.py
"""
from __future__ import annotations

import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup

BASE = "https://www.ufcstats.com"
OUT = Path(__file__).parent / "web" / "data" / "data.json"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-GB,en;q=0.9",
}
WORKERS = 4          # be polite: a few requests at a time
MIN_FIGHTERS = 20
RESULT = {"win": "Win", "loss": "Loss", "draw": "Draw", "nc": "NC"}    # refuse to overwrite good data with a broken scrape

session = requests.Session()
session.headers.update(HEADERS)


def T(s: str | None) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def last_id(href: str) -> str:
    return href.rstrip("/").split("/")[-1]


def get(path: str) -> str:
    url = path if path.startswith("http") else BASE + path
    for attempt in range(4):
        try:
            r = session.get(url, timeout=30)
            if r.ok:
                return r.text
        except requests.RequestException:
            pass
        time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"Could not fetch {url}")


def parse_events(html: str) -> list[dict]:
    d = BeautifulSoup(html, "html.parser")
    events = []
    for row in d.select("tr.b-statistics__table-row"):
        a = row.find("a")
        if not a:
            continue
        tds = row.find_all("td")
        date = row.select_one(".b-statistics__date")
        events.append({
            "name": T(a.get_text()),
            "id": last_id(a["href"]),
            "date": T(date.get_text() if date else ""),
            "loc": T(tds[1].get_text() if len(tds) > 1 else ""),
        })
    return events


def parse_event(html: str) -> list[dict]:
    d = BeautifulSoup(html, "html.parser")
    bouts = []
    for row in d.select("tr.b-fight-details__table-row")[1:]:
        tds = row.find_all("td")
        if len(tds) < 7:
            continue
        links = tds[1].find_all("a")
        if len(links) < 2:
            continue
        bouts.append({"f": [last_id(a["href"]) for a in links[:2]], "wc": T(tds[6].get_text())})
    return bouts


def parse_fighter(fid: str, html: str) -> dict:
    d = BeautifulSoup(html, "html.parser")
    sel = lambda c: T(d.select_one(c).get_text()) if d.select_one(c) else ""
    f = {"id": fid, "name": sel(".b-content__title-highlight"), "nick": sel(".b-content__Nickname"),
         "rec": sel(".b-content__title-record").replace("Record: ", ""), "s": {}, "h": []}
    for li in d.select("li.b-list__box-list-item"):
        t = T(li.get_text())
        if ":" in t:
            k, v = t.split(":", 1)
            f["s"][k.strip()] = v.strip()
    for row in d.select("tr.b-fight-details__table-row")[1:]:
        c = [[T(p.get_text()) for p in td.find_all("p")] for td in row.find_all("td")]
        if len(c) < 10 or not c[0] or c[0][0] == "Next":
            continue
        g = lambda i, j=0: c[i][j] if len(c[i]) > j else ""
        f["h"].append({"r": RESULT.get(g(0).lower(), g(0)), "opp": g(1, 1),
                       "kd": c[2], "str": c[3], "td": c[4], "sub": c[5],
                       "ev": g(6), "dt": g(6, 1), "m": " · ".join(x for x in c[7] if x),
                       "rd": g(8), "tm": g(9)})
    return f


def main() -> int:
    events, r = [], None
    for base in (BASE, "http://ufcstats.com"):
        try:
            r = session.get(base + "/statistics/events/upcoming", timeout=30)
        except requests.RequestException as e:
            print(f"{base}: {e}", file=sys.stderr)
            continue
        events = parse_events(r.text) if r.ok else []
        print(f"{r.url} -> HTTP {r.status_code}, {len(r.text)} bytes, {len(events)} events")
        if events:
            break
    if not events:
        if r is None:
            return 1
        title = BeautifulSoup(r.text, "html.parser").title
        print("Page title:", T(title.get_text() if title else ""), file=sys.stderr)
        print("Start of page:", T(r.text[:600]), file=sys.stderr)
        print("UFCStats returned no events; keeping the old data.", file=sys.stderr)
        return 1
    ids: list[str] = []
    for ev in events:
        ev["bouts"] = parse_event(get("/event-details/" + ev["id"]))
        for b in ev["bouts"]:
            ids += [i for i in b["f"] if i not in ids]
    with ThreadPoolExecutor(WORKERS) as ex:
        fighters = {f["id"]: f for f in ex.map(lambda i: parse_fighter(i, get("/fighter-details/" + i)), ids)}
    if len(fighters) < MIN_FIGHTERS or not all(f["name"] for f in fighters.values()):
        print(f"Scrape looks broken ({len(fighters)} fighters); keeping the old data.", file=sys.stderr)
        return 1
    data = {"generated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "events": events, "fighters": fighters}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {OUT}: {len(events)} events, {sum(len(e['bouts']) for e in events)} bouts, {len(fighters)} fighters")
    return 0


if __name__ == "__main__":
    sys.exit(main())
