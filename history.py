#!/usr/bin/env python3
"""
Keel price history: about a year of daily closes and volumes for every scored stock.

Closes come only from a source that is free to republish (pricesrc.py). With none available (Dec 13, 2026),
the stored history is kept as it is and nothing is appended; the site shows the date of the last close.
When a source returns, each session's closes are appended on the NYSE calendar (status.py).

Stored as site/history.json:
  {"dates": ["2025-12-08", ...], "c": {"AAPL": [closes...]}, "v": {"AAPL": [volume in thousands...]}}
"""
import datetime as dt, json, os, sys, urllib.request

KEEP = 260  # trading days, about a year

def load(path_or_url):
    try:
        if path_or_url.startswith("http"):
            with urllib.request.urlopen(urllib.request.Request(path_or_url, headers={"User-Agent": "Keel"}), timeout=120) as r:
                return json.loads(r.read())
        with open(path_or_url) as fh:
            return json.load(fh)
    except Exception:
        return {"dates": [], "c": {}, "v": {}}

def _put(H, sym, rows):
    """Lay one stock's downloaded rows onto the shared date list."""
    idx = {d: i for i, d in enumerate(H["dates"])}
    c, v = [None] * len(H["dates"]), [None] * len(H["dates"])
    for d, close, vol in rows:
        if d in idx:
            c[idx[d]], v[idx[d]] = close, vol
    H["c"][sym], H["v"][sym] = c, v

def update(H, tickers, quotes, day, log=print):
    """Append session `day` (ISO date) from quotes {sym: {"px", "vol"}}. A price that moves by more than 40%
    against the previous close is held back (likely a split or a bad print) and logged."""
    if not quotes:
        log("  no free price source today: history kept as it is")
        return H
    dates = H.setdefault("dates", [])
    if dates and day <= dates[-1]:
        return H
    dates.append(day)
    held = []
    for key in ("c", "v"):
        for sym in H.setdefault(key, {}):
            H[key][sym].append(None)
    for sym, q in quotes.items():
        c = H["c"].setdefault(sym, [None] * len(dates)); v = H["v"].setdefault(sym, [None] * len(dates))
        prev = next((x for x in reversed(c[:-1]) if x), None)
        if prev and not (0.6 < q["px"] / prev < 1.6):
            held.append(sym); continue
        c[-1], v[-1] = q["px"], round((q.get("vol") or 0) / 1000)
    if len(dates) > KEEP:
        cut = len(dates) - KEEP
        H["dates"] = dates[cut:]
        for key in ("c", "v"):
            for sym in H[key]:
                H[key][sym] = H[key][sym][cut:]
    keep = set(tickers) | {"SPY"}
    for key in ("c", "v"):
        for sym in [s for s in H[key] if s not in keep]:
            del H[key][sym]
    H["asOf"] = day
    if held: log(f"  held back {len(held)} closes that moved over 40% (split?): {', '.join(held[:12])}")
    return H

def save(H, path):
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(H, fh, separators=(",", ":"))
    os.replace(tmp, path)

if __name__ == "__main__":
    # append the last session by hand: python history.py site
    site = sys.argv[1] if len(sys.argv) > 1 else "site"
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import pricesrc, status
    F = json.load(open(os.path.join(site, "fundamentals.json")))
    tickers = [r[0] for r in F["rows"]]
    from zoneinfo import ZoneInfo
    day = status.last_session(dt.datetime.now(ZoneInfo("America/New_York"))).isoformat()
    H = load(os.path.join(site, "history.json"))
    update(H, tickers, pricesrc.closes(tickers + ["SPY"], day), day, log=lambda m: print(m, flush=True))
    save(H, os.path.join(site, "history.json"))
