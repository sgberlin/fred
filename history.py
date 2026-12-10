#!/usr/bin/env python3
"""
Keel price history: one year of daily closes and volumes for every scored stock.

Downloading a year of prices for ~3,500 stocks takes ~3,500 requests, so it is done once
(the "bootstrap") and then kept up to date each morning: the last session's official close
(from the live quotes) and volume (from Nasdaq's stock screener) are appended for every stock.

A stock's full history is downloaded again when it is new, when its price jumps in a way
that looks like a stock split, or when it comes up in a monthly rotation (so splits and
data fixes never linger more than a month).

Stored as site/history.json:
  {"dates": ["2025-12-08", ...], "c": {"AAPL": [closes...]}, "v": {"AAPL": [volume in thousands...]}}
"""
import concurrent.futures as cf, datetime as dt, json, os, sys, time, urllib.request, zlib

NQ = {"User-Agent": "Mozilla/5.0", "Accept": "application/json",
      "Origin": "https://www.nasdaq.com", "Referer": "https://www.nasdaq.com/"}
KEEP = 260  # trading days, about a year

def _num(s):
    try:
        return float(str(s).replace("$", "").replace(",", ""))
    except ValueError:
        return None

def fetch_one(sym, assetclass="stocks", tries=3):
    """[(iso_date, close, volume_thousands)] oldest first, or None."""
    to = dt.date.today()
    url = (f"https://api.nasdaq.com/api/quote/{sym.replace('-', '%2F')}/historical?assetclass={assetclass}"
           f"&fromdate={(to - dt.timedelta(days=400)).isoformat()}&limit=400&todate={to.isoformat()}")
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=NQ), timeout=40) as r:
                d = json.loads(r.read())
            rows = (((d or {}).get("data") or {}).get("tradesTable") or {}).get("rows") or []
            out = []
            for row in rows:
                m, dd, y = row["date"].split("/")
                c, v = _num(row["close"]), _num(row["volume"])
                if c:
                    out.append((f"{y}-{m}-{dd}", c, round((v or 0) / 1000)))
            return sorted(out)
        except Exception:
            time.sleep(1.5 * (i + 1))
    return None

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

def update(H, tickers, quotes, today, workers=6, rotate=30, log=print):
    """
    tickers: symbols to keep. quotes: {sym: {"px":..., "vol":...}} from today's screener.
    today: ISO date of the session that just closed (only append on trading days).
    """
    # 1. shared calendar: take it from SPY, which trades every market day
    spy = fetch_one("SPY", "etf")
    if spy:
        cal = [d for d, _, _ in spy][-KEEP:]
        if today not in cal and today > cal[-1] and quotes:
            cal = (cal + [today])[-KEEP:]
        old = H.get("dates") or []
        if old != cal:  # re-align everything stored to the new calendar
            oi = {d: i for i, d in enumerate(old)}
            for key in ("c", "v"):
                for sym, arr in H[key].items():
                    H[key][sym] = [arr[oi[d]] if d in oi and oi[d] < len(arr) else None for d in cal]
            H["dates"] = cal
        H["c"]["SPY"], H["v"]["SPY"] = None, None
        _put(H, "SPY", spy)
    dates = H["dates"]
    if not dates:
        raise SystemExit("No market calendar: could not download SPY history.")
    last = len(dates) - 1

    # 2. today's close from the screener (one request already made by the caller)
    need = []
    day_no = dt.date.fromisoformat(today).toordinal()
    for sym in tickers:
        c, q = H["c"].get(sym), quotes.get(sym)
        if c is None or sum(x is not None for x in c) < 30:
            need.append(sym); continue
        lastk = max((i for i, x in enumerate(c) if x is not None), default=-1)
        if lastk < last - 5:   # more than a week of missing days: start this stock over
            need.append(sym); continue
        if q and dates[last] == today:
            prev = next((x for x in reversed(c[:last]) if x), None)
            c[last], H["v"][sym][last] = q["px"], round((q.get("vol") or 0) / 1000)
            if prev and not (0.6 < q["px"] / prev < 1.6):   # looks like a split: re-download
                need.append(sym); continue
        if zlib.crc32(sym.encode()) % rotate == day_no % rotate:  # monthly refresh
            need.append(sym)

    # 3. download full histories where needed
    if need:
        log(f"  downloading full history for {len(need)} stocks...")
        t0, done = time.time(), 0
        with cf.ThreadPoolExecutor(workers) as ex:
            for sym, rows in zip(need, ex.map(fetch_one, need)):
                done += 1
                if rows:
                    _put(H, sym, rows)
                    if quotes.get(sym) and dates[last] == today:
                        H["c"][sym][last] = quotes[sym]["px"]
                        H["v"][sym][last] = round((quotes[sym].get("vol") or 0) / 1000)
                if done % 250 == 0:
                    log(f"    {done}/{len(need)} ({time.time() - t0:.0f}s)")
    # drop stocks no longer scored
    keep = set(tickers) | {"SPY"}
    for key in ("c", "v"):
        for sym in [s for s in H[key] if s not in keep]:
            del H[key][sym]
    H["asOf"] = today
    return H

def save(H, path):
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(H, fh, separators=(",", ":"))
    os.replace(tmp, path)

def last_session(tickers, screener_rows, live):
    """(date, {sym: {px, vol}}) for the most recent completed session: official previous close
    from the live quote, that session's volume from the screener."""
    import refresh_prices
    mk = refresh_prices.market_info() or {}
    day = mk.get("prev")
    out = {}
    for t in tickers:
        q, s = live.get(t), screener_rows.get(t)
        px = refresh_prices.num(q["prev"]) if q and q.get("prev") else None
        if px and s:
            out[t] = {"px": px, "vol": s.get("vol") or 0}
    return day, out

if __name__ == "__main__":
    # bootstrap/update by hand: python history.py site
    site = sys.argv[1] if len(sys.argv) > 1 else "site"
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import refresh_prices
    F = json.load(open(os.path.join(site, "fundamentals.json")))
    tickers = [r[0] for r in F["rows"]]
    scr = refresh_prices.screener()
    day, quotes = last_session(tickers, scr, refresh_prices.live_quotes(tickers))
    H = load(os.path.join(site, "history.json"))
    update(H, tickers, quotes, day, log=lambda m: print(m, flush=True))
    save(H, os.path.join(site, "history.json"))
    print(f"history: {len(H['dates'])} days, {len(H['c'])} stocks", flush=True)
