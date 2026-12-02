"""Build web/data/data.json from ESPN's public UFC data.

Gets the upcoming UFC cards, then for every fighter their profile, full fight
history (opponent, result, method, round, time) and per-fight striking and
grappling numbers, and works out career rates in the same shape the app
expects. Run by GitHub Actions (.github/workflows/refresh.yml) or by hand:

    python scrape.py

UFCStats.com was the first source, but it sends automated visitors a browser
check that GitHub's servers can't pass, so the cloud refresh uses ESPN.
"""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

SITE = "https://site.api.espn.com/apis/site/v2/sports/mma/ufc"
WEB = "https://site.web.api.espn.com/apis/common/v3/sports/mma/athletes"
CORE = "https://sports.core.api.espn.com/v2/sports/mma"
OUT = Path(__file__).parent / "web" / "data" / "data.json"
MAX_EVENTS = 8
WORKERS = 8
MIN_FIGHTERS = 20
RECENT = 10       # fights used for per-minute rates and shown with strike/takedown counts   # refuse to overwrite good data with a broken scrape

session = requests.Session()
session.headers.update({"User-Agent": "Mozilla/5.0 (personal UFC fight predictor)", "Accept": "application/json"})

# ---------------------------------------------------------------- fetching
# UFC_CACHE=<file> makes every request come from a saved {url: json} file
# instead of the network (used by the tests); missing urls are listed.
_CACHE_FILE = os.environ.get("UFC_CACHE")
_cache: dict = json.loads(Path(_CACHE_FILE).read_text()) if _CACHE_FILE else {}
_missing: set = set()
_lock = threading.Lock()
_memo: dict = {}


def norm(url: str) -> str:
    url = url.replace("http://", "https://").replace(".espn.pvt", ".espn.com")
    return re.sub(r"[?&](lang|region)=[^&]*", "", url).replace("?&", "?").rstrip("?&")


def get(url: str):
    url = norm(url)
    with _lock:
        if url in _memo:
            return _memo[url]
    if _CACHE_FILE:
        data = _cache.get(url)
        if data is None:
            _missing.add(url)
    else:
        data = None
        for attempt in range(4):
            try:
                r = session.get(url, timeout=30)
                if r.status_code == 404:
                    break
                if r.ok:
                    data = r.json()
                    break
            except (requests.RequestException, ValueError):
                pass
            time.sleep(1.5 * (attempt + 1))
    with _lock:
        _memo[url] = data
    return data


# ---------------------------------------------------------------- helpers
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def iso(s: str) -> datetime | None:
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None


def long_date(d: datetime) -> str:          # "December 05, 2026" (event list)
    return d.strftime("%B %d, %Y")


def short_date(d: datetime) -> str:         # "Dec. 05, 2026" (fight history)
    return f"{MONTHS[d.month - 1]}. {d.day:02d}, {d.year}"


def dob(s: str) -> str:                     # ESPN "27/10/1991" -> "Oct 27, 1991"
    m = re.match(r"(\d+)/(\d+)/(\d{4})", s or "")
    return f"{MONTHS[int(m[2]) - 1]} {int(m[1]):02d}, {m[3]}" if m else ""


def pair(v: str) -> tuple[float, float]:    # "12/30" -> (12, 30)
    m = re.match(r"\s*([\d.]+)\s*/\s*([\d.]+)", str(v or ""))
    return (float(m[1]), float(m[2])) if m else (0.0, 0.0)


def num(v) -> float:
    try:
        return float(str(v).replace("%", ""))
    except ValueError:
        return 0.0


def method_label(result: dict) -> str:
    name = (result or {}).get("displayName", "") or ""
    low = name.lower()
    if "draw" in low:
        short = "DRAW"
    elif "unanimous" in low:
        short = "U-DEC"
    elif "split" in low:
        short = "S-DEC"
    elif "majority" in low:
        short = "M-DEC"
    elif "decision" in low:
        short = "DEC"
    elif "submission" in low:
        short = "SUB"
    elif "ko" in low:
        short = "KO/TKO"
    elif "disqual" in low:
        short = "DQ"
    else:
        short = name or "–"
    plain = {"submission", "ko/tko", "tko", "ko", "decision"}
    detail = name if short not in (name, "–", "U-DEC", "S-DEC", "M-DEC") and low not in plain else ""
    return " · ".join(x for x in (short, detail) if x)


# ---------------------------------------------------------------- events
def upcoming_events() -> list[dict]:
    now = iso(os.environ["UFC_NOW"]) if os.environ.get("UFC_NOW") else datetime.now(timezone.utc)
    seen, cal = set(), []
    for year in (now.year, now.year + 1):
        sb = get(f"{SITE}/scoreboard?dates={year}") or {}
        for c in (sb.get("leagues") or [{}])[0].get("calendar", []):
            eid = re.search(r"events/(\d+)", (c.get("event") or {}).get("$ref", ""))
            start = iso(c.get("startDate", ""))
            if eid and start and start > now - timedelta(hours=12) and eid[1] not in seen:
                seen.add(eid[1])
                cal.append((start, eid[1], c.get("label", "")))
    cal.sort()
    events = []
    for start, eid, label in cal[:MAX_EVENTS]:
        day = start - timedelta(hours=12)
        sb = get(f"{SITE}/scoreboard?dates={day:%Y%m%d}-{day + timedelta(days=1):%Y%m%d}") or {}
        ev = next((e for e in sb.get("events", []) if e.get("id") == eid), None)
        if not ev:
            continue
        comps = ev.get("competitions", [])
        venue = (ev.get("venues") or [comps[0].get("venue") if comps else {}] or [{}])[0] or {}
        addr = venue.get("address", {})
        bouts = []
        for c in reversed(comps):                       # ESPN lists the main event last
            cs = sorted(c.get("competitors", []), key=lambda x: x.get("order", 9))
            if len(cs) == 2:
                bouts.append({"f": [cs[0]["id"], cs[1]["id"]], "wc": (c.get("type") or {}).get("abbreviation", "")})
        events.append({"name": ev.get("name") or label, "id": eid, "date": long_date(start),
                       "loc": ", ".join(x for x in (addr.get("city"), addr.get("state"), addr.get("country")) if x),
                       "bouts": bouts})
    return events


# ---------------------------------------------------------------- fighters
def stat_rows(aid: str) -> dict:
    """Per-fight stats for one athlete, keyed by competition id."""
    st = get(f"{WEB}/{aid}/stats") or {}
    rows: dict = {}
    for cat in st.get("categories", []):
        labels = [l.strip() for l in cat.get("labels", [])]
        for s in cat.get("statistics", []):
            cid = s.get("uid", "").split("~c:")[-1]
            rows.setdefault(cid, {}).update(dict(zip(labels, s.get("stats", []))))
    return rows


def fight_numbers(r: dict) -> dict:
    ssl, ssa = num(r.get("SSL")), num(r.get("SSA"))
    tdl, tda = num(r.get("TDL")), num(r.get("TDA"))
    return {"ssl": ssl, "ssa": ssa, "tdl": tdl, "tda": tda, "kd": num(r.get("KD")), "sm": num(r.get("SM"))}


def eventlog(aid: str) -> list[dict]:
    items, page = [], 1
    while True:
        el = get(f"{CORE}/athletes/{aid}/eventlog?page={page}" if page > 1 else f"{CORE}/athletes/{aid}/eventlog") or {}
        ev = el.get("events", {})
        items += ev.get("items", [])
        if page >= ev.get("pageCount", 1) or page >= 4:
            return items
        page += 1


def athlete_name(aid: str) -> str:
    a = get(f"{CORE}/athletes/{aid}") or {}
    return a.get("displayName") or a.get("fullName") or ""


def fighter(aid: str) -> dict:
    base = (get(f"{WEB}/{aid}") or {}).get("athlete", {})
    summ = {s.get("abbreviation"): s.get("displayValue") for s in (base.get("statsSummary") or {}).get("statistics", [])}
    mine = stat_rows(aid)
    hist, tot = [], {"secs": 0.0, "ssl": 0, "ssa": 0, "tdl": 0, "tda": 0, "sm": 0, "o_ssl": 0, "o_ssa": 0, "o_tdl": 0, "o_tda": 0}
    comps = []
    for it in eventlog(aid):
        cref = (it.get("competition") or {}).get("$ref", "")
        if it.get("played") and "/leagues/ufc/" in cref:     # UFC (and Contender Series) fights only
            comp = get(cref) or {}
            comps.append((iso(comp.get("date", "")) or datetime.min.replace(tzinfo=timezone.utc), cref, comp))
    comps.sort(key=lambda x: x[0], reverse=True)
    for n, (when, cref, comp) in enumerate(comps):
        sref = (comp.get("status") or {}).get("$ref")
        status = (get(sref) if sref else comp.get("status")) or {}
        if not (status.get("type") or {}).get("completed"):
            continue
        cs = comp.get("competitors", [])
        me = next((c for c in cs if str(c.get("id")) == str(aid)), None)
        opp = next((c for c in cs if str(c.get("id")) != str(aid)), None)
        if not me or not opp:
            continue
        result = status.get("result") or {}
        if me.get("winner"):
            r = "Win"
        elif opp.get("winner"):
            r = "Loss"
        elif "draw" in (result.get("name", "") + result.get("displayName", "")).lower():
            r = "Draw"
        else:
            r = "NC"
        evm = re.search(r"events/(\d+)", cref)
        evj = get(f"{CORE}/leagues/ufc/events/{evm[1]}") if evm else {}
        cid = str(comp.get("id", ""))
        has = cid in mine
        a = fight_numbers(mine.get(cid, {}))
        # Career rates use the last RECENT fights, which keeps the request count sensible
        recent = has and n < RECENT
        o = fight_numbers(stat_rows(str(opp["id"])).get(cid, {})) if recent else fight_numbers({})
        period, clock = int(status.get("period") or 0), float(status.get("clock") or 0)
        secs = max(0.0, (period - 1) * 300 + clock) if period else 0.0
        if recent and secs > 0:
            tot["secs"] += secs
            for k in ("ssl", "ssa", "tdl", "tda", "sm"):
                tot[k] += a[k]
            for k in ("ssl", "ssa", "tdl", "tda"):
                tot["o_" + k] += o[k]
        hist.append({"r": r, "opp": athlete_name(str(opp["id"])),
                     "kd": [str(int(a["kd"])), str(int(o["kd"]))] if recent else [],
                     "str": [str(int(a["ssl"])), str(int(o["ssl"]))] if recent else [],
                     "td": [str(int(a["tdl"])), str(int(o["tdl"]))] if recent else [],
                     "sub": [str(int(a["sm"])), str(int(o["sm"]))] if recent else [],
                     "ev": (evj or {}).get("name", ""), "dt": short_date(when) if when.year > 1 else "",
                     "m": method_label(result), "rd": str(period or ""), "tm": status.get("displayClock", "")})
    mins = tot["secs"] / 60
    pct = lambda a, b: f"{round(100 * a / b)}%" if b else "0%"
    s = {"Height": base.get("displayHeight", ""), "Weight": base.get("displayWeight", ""),
         "Reach": base.get("displayReach", ""), "STANCE": (base.get("stance") or {}).get("text", ""),
         "DOB": dob(base.get("displayDOB", "")), "Style": base.get("displayFightingStyle", ""),
         "SLpM": f"{tot['ssl'] / mins:.2f}" if mins else "0.00", "Str. Acc.": pct(tot["ssl"], tot["ssa"]),
         "SApM": f"{tot['o_ssl'] / mins:.2f}" if mins else "0.00",
         "Str. Def": pct(tot["o_ssa"] - tot["o_ssl"], tot["o_ssa"]),
         "TD Avg.": f"{tot['tdl'] / mins * 15:.2f}" if mins else "0.00", "TD Acc.": pct(tot["tdl"], tot["tda"]),
         "TD Def.": pct(tot["o_tda"] - tot["o_tdl"], tot["o_tda"]),
         "Sub. Avg.": f"{tot['sm'] / mins * 15:.1f}" if mins else "0.0"}
    return {"id": aid, "name": base.get("displayName", "") or athlete_name(aid), "nick": base.get("nickname", "") or "",
            "rec": summ.get("W-L-D", "") or "", "s": s, "h": hist}


def report_missing() -> bool:
    if _CACHE_FILE and _missing:
        Path(_CACHE_FILE + ".missing").write_text("\n".join(sorted(_missing)))
        print(f"{len(_missing)} urls missing from the cache", file=sys.stderr)
        return True
    return False


def main() -> int:
    events = upcoming_events()
    if report_missing():
        return 2
    limit = int(os.environ.get("UFC_BOUT_LIMIT", "0"))
    if limit:
        events = events[:1]
        events[0]["bouts"] = events[0]["bouts"][:limit]
    ids = list(dict.fromkeys(i for e in events for b in e["bouts"] for i in b["f"]))
    with ThreadPoolExecutor(WORKERS) as ex:
        fighters = {f["id"]: f for f in ex.map(fighter, ids)}
    if report_missing():
        return 2
    if not limit and (len(fighters) < MIN_FIGHTERS or not all(f["name"] for f in fighters.values())):
        print(f"Scrape looks broken ({len(events)} events, {len(fighters)} fighters); keeping the old data.", file=sys.stderr)
        return 1
    data = {"generated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "source": "ESPN",
            "events": events, "fighters": fighters}
    out = Path(os.environ.get("UFC_OUT", OUT))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {out}: {len(events)} events, {sum(len(e['bouts']) for e in events)} bouts, {len(fighters)} fighters")
    return 0


if __name__ == "__main__":
    sys.exit(main())
