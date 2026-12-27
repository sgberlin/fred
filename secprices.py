"""
Keel delayed prices from the SEC (public domain).

No source of daily US stock prices may be republished for free (exchanges sell their closing prices; IEX's free
downloads stopped in Nov 2026). The one public-domain record is the SEC's fails-to-deliver data
(https://www.sec.gov/data-research/sec-markets-data/fails-deliver-data): for every stock with any failed delivery on
a settlement date, the SEC lists that stock's closing price on the previous day. It comes out twice a month (the
first half of a month at the end of that month, the second half around the 15th of the next), so these prices
run two to six weeks behind, and a stock appears only on days it had fails (most stocks several times a month).

  python secprices.py site
    reads new SEC files into site/secpx.json  {"files": [...], "c": {ticker: [[YYYY-MM-DD, close], ...]}} (last ~400 days)
    writes site/delayed.json {"asOf", "source", "f": [...], "v": {ticker: [close, date, 1m %, 3m %, 12m %, market value]},
                             "n": {ticker: [price, date, code]}}  newest insider trade (Form 4, f4px.json) after that close
"""
import collections, datetime as dt, io, json, os, sys, time, urllib.error, urllib.request, zipfile
import status

UA = os.environ.get("SEC_USER_AGENT") or "KeelRatings/1.0 info@keelratings.com"
BASE = "https://www.sec.gov/files/data/fails-deliver-data/"
KEEP_DAYS = 400
SOURCE = "SEC fails-to-deliver data (closing prices, public domain)"

def _get(url):
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (403, 404): return None
            time.sleep(2 + i * 3)
        except Exception:
            time.sleep(2 + i * 3)
    return None

def names(today, months=13):
    """File names from the newest possible back `months` months: cnsfailsYYYYMMa/b.zip (a = 1st-15th, b = 16th-end)."""
    out, y, m = [], today.year, today.month
    for _ in range(months + 1):
        for h in ("b", "a"): out.append(f"cnsfails{y}{m:02d}{h}.zip")
        m -= 1
        if m == 0: y, m = y - 1, 12
    return out

def parse(raw):
    """[(price date, symbol, close)]; the price is the close on the trading day before the settlement date."""
    z = zipfile.ZipFile(io.BytesIO(raw)); txt = z.read(z.namelist()[0]).decode("latin-1")
    out = []
    for line in txt.splitlines()[1:]:
        p = line.split("|")
        if len(p) < 6: continue
        try:
            d = dt.date(int(p[0][:4]), int(p[0][4:6]), int(p[0][6:8])); px = float(p[5])
        except ValueError:
            continue
        sym = p[2].strip().upper().replace("/", "-").replace(".", "-")
        if sym and px > 0: out.append((status.prev_trading(d).isoformat(), sym, px))
    return out

def update(store, today, log=print):
    done, C, new = set(store.get("files", [])), store.setdefault("c", {}), 0
    # the newest two half-months may not be out yet: always re-check them, never mark a missing file as done
    for i, n in enumerate(names(today)):
        if n in done and i > 3: continue
        raw = _get(BASE + n)
        if raw is None: continue
        if n in done: continue
        try: rows = parse(raw)
        except zipfile.BadZipFile: continue
        for d, sym, px in rows:
            C.setdefault(sym, {})[d] = px
        done.add(n); new += 1
        log(f"  {n}: {len(rows)} prices")
        time.sleep(0.2)
    store["files"] = sorted(done)
    cut = (today - dt.timedelta(days=KEEP_DAYS)).isoformat()
    for sym in list(C):
        C[sym] = {d: p for d, p in C[sym].items() if d >= cut}
        if not C[sym]: del C[sym]
    return new

def _near(series, target, slack):
    """Close nearest to `target` (a date string) within `slack` days, from a {date: price} map."""
    t = dt.date.fromisoformat(target); best = None
    for d, p in series.items():
        gap = abs((dt.date.fromisoformat(d) - t).days)
        if gap <= slack and (best is None or gap < best[0]): best = (gap, p)
    return best[1] if best else None

def _chg(now, then):
    """Percent change, or None when the ratio looks like a stock split (the SEC's prices aren't adjusted)."""
    if not now or not then: return None
    r = now / then
    if abs(r - 1) > 0.4:
        for k in (2, 3, 4, 5, 8, 10, 15, 20, 25, 30, 40, 50, 100, 1.5):
            if abs(r * k - 1) < 0.06 or abs(r / k - 1) < 0.06: return None
    return round((r - 1) * 100, 2)

def sec_symbol(t, C):
    """The SEC file writes class shares without a separator (BRKB for BRK-B)."""
    return t if t in C else t.replace("-", "") if t.replace("-", "") in C else None

def build(store, shares=None, tickers=None, sales=None):
    """Latest close per ticker with its 1-, 3- and 12-month change and an approximate market value."""
    v, latest, C = {}, "", store.get("c", {})
    for sym in (tickers if tickers is not None else list(C)):
        k = sec_symbol(sym, C)
        if not k: continue
        s = C[k]; d = max(s); px = s[d]; t = dt.date.fromisoformat(d)
        ago = lambda days, slack: _near(s, (t - dt.timedelta(days=days)).isoformat(), slack)
        sh = (shares or {}).get(sym); cap = round(px * sh) if sh else None
        rv = (sales or {}).get(sym)
        if cap and rv and rv > 1e9 and cap / rv > 80: cap = None   # an ADS worth several shares, counted as one
        v[sym] = [px, d, _chg(px, ago(30, 6)), _chg(px, ago(91, 10)), _chg(px, ago(365, 15)), cap]
        latest = max(latest, d)
    return {"asOf": latest or None, "source": SOURCE, "f": ["px", "date", "m1", "m3", "m12", "cap"], "v": v}

def newest_trades(f4, v, skip=()):
    """{ticker: [price, date, code]}: the newest price in an insider's Form 4, where it is newer than the SEC's close.
    One day's trades are averaged by shares; tax withholding (F) is used first because it is valued at the market
    price, then sales, then purchases. A price less than half or more than twice the last close is left out: a
    split, another share class or a private deal. Checked Dec 26, 2026 on 561 stock-days where the SEC's close is
    known: half are within 1.1% of that day's close, 88% within 5%."""
    out = {}
    for t, days in (f4.get("c") or {}).items():
        x = v.get(t)
        if not x or t in skip or "-" in t: continue
        for d in sorted(days, reverse=True):
            if d <= x[1]: break
            code = next((c for c in "FSP" if days[d].get(c, [0])[0] > 0), None)
            if not code: continue
            p = days[d][code][1] / days[d][code][0]
            if 0.5 <= p / x[0] <= 2:
                out[t] = [round(p, 2 if p >= 1 else 4), d, code]; break
    return out

def main(site):
    p = os.path.join(site, "secpx.json")
    try: store = json.load(open(p))
    except (OSError, ValueError): store = {"files": [], "c": {}}
    today = dt.date.today()
    n = update(store, today)
    # shares outstanding (SEC cover pages, secmeta.json) by ticker, for an approximate market value
    shares, tickers, sales, skip = {}, None, {}, set()
    try:
        S = json.load(open(os.path.join(site, "scores.json"))); ix = {k: i for i, k in enumerate(S["fields"])}
        F = json.load(open(os.path.join(site, "fundamentals.json"))); cik = {r[0]: r[9] for r in F["rows"] if len(r) > 9}
        SM = json.load(open(os.path.join(site, "secmeta.json"))); M, meta = SM.get("sh", {}), SM.get("c", {})
        try: foreign = set(json.load(open(os.path.join(site, "foreign.json"))))
        except (OSError, ValueError): foreign = set()
        ccy = {r[0]: (r[10] if len(r) > 10 else "USD") for r in F["rows"]}
        tickers = {r[ix["t"]] for r in S["rows"]}
        if "rev" in ix: sales = {r[ix["t"]]: r[ix["rev"]] for r in S["rows"]}
        many = collections.Counter(cik.values())       # several share classes under one company
        for t in tickers:
            c = cik.get(t)
            sh = M.get(str(c)) if c else None
            m = meta.get(str(c)) or {}
            # no market value for foreign private issuers: their US shares (ADSs) often stand for several ordinary
            # shares, and the cover page counts ordinary shares. Unknown yet: judge by the foreign-filer list.
            fpi = m["fpi"] if "fpi" in m else (str(c) in foreign or ccy.get(t, "USD") != "USD")
            if sh and not fpi: shares[t] = sh[0]
            if fpi or not c or many[c] > 1: skip.add(t)   # insider prices may be for another share or currency
    except (OSError, ValueError, KeyError):
        pass
    # keep only what Keel uses: scored stocks and the ETFs it covers
    try: etfs = set((json.load(open(os.path.join(site, "etfs.json"))).get("v") or {}))
    except (OSError, ValueError): etfs = set()
    if tickers:
        C = store["c"]; want = {sec_symbol(t, C) for t in tickers | etfs | {"SPY"}} - {None}
        store["c"] = {k: v for k, v in C.items() if k in want}
    with open(p + ".tmp", "w") as fh: json.dump(store, fh, separators=(",", ":"))
    os.replace(p + ".tmp", p)
    out = build(store, shares, (tickers | etfs) if tickers else None, sales)
    try: out["n"] = newest_trades(json.load(open(os.path.join(site, "f4px.json"))), out["v"], skip) if tickers else {}
    except (OSError, ValueError): out["n"] = {}
    with open(os.path.join(site, "delayed.json"), "w") as fh: json.dump(out, fh, separators=(",", ":"))
    print(f"secprices: {n} new SEC files; {len(out['v'])} stocks with a delayed close, latest {out['asOf']}; {len(out['n'])} with a newer insider trade", flush=True)

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "site")
