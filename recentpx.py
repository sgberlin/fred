#!/usr/bin/env python3
"""
Recent prices: each stock's last regular-hours trade on the previous trading day, and what Keel's ratings did next.

Source: IEX Historical Data (iex.io/legal/hist-data-terms), free to redistribute with the credit in CREDIT, which must
appear with its link wherever the prices do. The files cover trades on that one exchange, come out the next morning and
stay up for five trading days. Tested Dec 28, 2026 on the Dec 24 file: 17 of 17 published closes matched within 0.1%
(median 0.04%), and 87% of Keel's stocks had a last sale on a half day.

These prices are shown beside the ratings and measure them (results.json). They are NOT part of the Keel Score: its
formula needs a year of prices for the chart checks, so pricesrc.py stays off and scores stay comparable.

  python recentpx.py fetch site     download the days not stored yet into site/pxhist.json
  python recentpx.py build site     write site/recent.json and site/results.json from what is stored

pxhist.json  {"dates": [...], "c": {T: [last price or null, one per date]}}
recent.json  {"asOf", "credit", "terms", "v": {T: [price, date, 1 day %, 5 days %, 1 month %, 3 months %, 12 months %, market value]}}
results.json {"start", "asOf", "groups", "n", "series": [[date, cumulative % per group...]]}
"""
import concurrent.futures as cf, csv, datetime as dt, glob, io, json, os, re, subprocess, sys, tempfile, urllib.request
from zoneinfo import ZoneInfo
import status   # the trading calendar

ET = ZoneInfo("America/New_York")
ROOT = os.path.dirname(os.path.abspath(__file__))
BASE = "https://marketdata.iex.io/equities/pcaps/"
TERMS = "https://www.iex.io/legal/hist-data-terms"
CREDIT = "Data provided for free by IEX. By accessing or using IEX Historical Data, you agree to the IEX Historical Data Terms of Use."
UA = "Mozilla/5.0 (compatible; Keel)"
EARLY = {"2026-11-27", "2026-12-24", "2027-11-26", "2028-07-03", "2028-11-24"}   # the market closes at 1pm
KEEP = 1000          # trading days stored: about four years
DAY_SECONDS = 900    # the longest one day's file may take

def _load(p, empty):
    try:
        with open(p) as fh: return json.load(fh)
    except (OSError, ValueError): return empty

def _save(obj, p):
    with open(p + ".tmp", "w") as fh: json.dump(obj, fh, separators=(",", ":"))
    os.replace(p + ".tmp", p)

def spellings(t):
    """Keel writes BRK-B and AHL-PD; the exchange writes BRK.B and AHL-D."""
    return [t, t.replace("-", "."), re.sub(r"-P([A-Z])$", r"-\1", t)]

def usable(r, close):
    """The day's last sale, if it still stood for the price at the close: made in the last hour, or within 2% of the
    closing quote. Otherwise None: an old trade in a thin stock is not a closing price."""
    px, bid, ask = float(r["last"]), float(r["bid"]), float(r["ask"])
    if px <= 0: return None
    if close - int(r["last_ts"]) <= 3600 or (bid > 0 and ask > bid and bid * .98 <= px <= ask * 1.02):
        return round(px, 2 if px >= 1 else 4)
    return None

def hours(day):
    d = dt.date.fromisoformat(day); at = lambda h, m: int(dt.datetime(d.year, d.month, d.day, h, m, tzinfo=ET).timestamp())
    return at(9, 30), at(13 if day in EARLY else 16, 0)

def parse(text, day, tickers):
    """{ticker: price} from the reader's output, or ValueError if the day looks wrong."""
    close = hours(day)[1]
    R = {r["sym"]: r for r in csv.DictReader(io.StringIO(text))}
    out = {}
    for t in tickers:
        r = next((R[k] for k in spellings(t) if k in R), None)
        p = usable(r, close) if r else None
        if p: out[t] = p
    if "SPY" not in out or len(out) < .6 * len(tickers):
        raise ValueError(f"{day}: only {len(out)} of {len(tickers)} stocks have a price")
    return out

def add(H, day, px):
    """Put one day's prices into the store, in date order."""
    if day in H["dates"]: return
    H["dates"].append(day); H["dates"].sort(); i = H["dates"].index(day); n = len(H["dates"])
    for t in set(H["c"]) | set(px):
        c = H["c"].setdefault(t, [None] * (n - 1)); c.insert(i, px.get(t))
    if n > KEEP:
        H["dates"] = H["dates"][-KEEP:]
        H["c"] = {t: c[-KEEP:] for t, c in H["c"].items() if any(c[-KEEP:])}

def read_day(day, tool, tickers):
    k = day.replace("-", ""); o, c = hours(day)
    url = f"{BASE}{k[:4]}/{k[4:6]}/{k}_IEXTP1_TOPS1.6.pcap.gz"
    # streamed straight through the reader: the file (4 to 8 GB) is never written to disk
    p = subprocess.run(["bash", "-c", 'set -o pipefail; curl -sS --fail -m "$5" -A "$4" "$0" | gzip -dc | "$1" "$2" "$3"', url, tool, str(o), str(c), UA, str(DAY_SECONDS)],
                       capture_output=True, text=True, timeout=DAY_SECONDS + 60)
    m = re.search(r"unreadable (\d+) sequence gaps (\d+)", p.stderr)
    if p.returncode or not m or int(m[1]) or int(m[2]):
        raise ValueError(f"{day}: incomplete file ({p.stderr.strip()[-200:]})")
    return parse(p.stdout, day, tickers)

def seed(H):
    """The first five days (Dec 18 to 24, 2026) are kept in the repository: the exchange has since removed the files."""
    if not H["dates"]:
        S = _load(os.path.join(ROOT, "record", "px_seed.json"), None)
        if S: H.update(S)
    return H

def fetch(site):
    F = _load(os.path.join(site, "fundamentals.json"), {"rows": []})
    tickers = sorted({r[0] for r in F["rows"]} | {"SPY"})
    p = os.path.join(site, "pxhist.json"); H = seed(_load(p, {"dates": [], "c": {}}))
    page = urllib.request.urlopen(urllib.request.Request(BASE + "index.html?embed=1", headers={"User-Agent": UA}), timeout=60).read().decode("utf-8", "replace")
    listed = sorted({f"{d[:4]}-{d[4:6]}-{d[6:]}" for d in re.findall(r"/(\d{8})_IEXTP1_TOPS1\.6\.pcap\.gz", page)})
    want = [d for d in listed if d not in H["dates"]]
    print(f"recentpx: {len(H['dates'])} days stored, {len(want)} to read {want}", flush=True)
    if want:
        with tempfile.TemporaryDirectory() as tmp:
            tool = os.path.join(tmp, "tops")
            subprocess.run(["cc", "-O2", "-o", tool, os.path.join(ROOT, "tops.c")], check=True)
            with cf.ThreadPoolExecutor(2) as ex:
                jobs = {ex.submit(read_day, d, tool, tickers): d for d in want}
                for f in cf.as_completed(jobs):
                    try: px = f.result(); add(H, jobs[f], px); print(f"  {jobs[f]}: {len(px)} prices", flush=True)
                    except Exception as e: print(f"  {jobs[f]} skipped: {e}", flush=True)
    if H["dates"]: _save(dict(H, credit=CREDIT, terms=TERMS), p)   # the credit travels with the data

# ---------- what is shown ----------
def ratio(a, b):
    """b / a, with a stock split taken out: a day's move past +60% or -38% that lands within 3% of a whole-number split."""
    r = b / a
    if r > 1.6 or r < .62:
        k = r if r > 1 else 1 / r
        for m in [1.5] + list(range(2, 51)):
            if abs(k / m - 1) <= .03: return r / m if r > 1 else r * m
    return r

def chain(c, i, j):
    """Growth from the last price at or before day i to the last one at or before day j; None without a price by day i."""
    prev = next((c[k] for k in range(i, -1, -1) if c[k]), None)
    if not prev: return None
    g = 1.0
    for k in range(i + 1, j + 1):
        if c[k]: g *= ratio(prev, c[k]); prev = c[k]
    return g

def recent(H, sec, sec_sym=None):
    """The latest price per stock, its moves, and an approximate market value from the SEC's share counts (delayed.json)."""
    D = H["dates"]; n = len(D); V = sec.get("v") or {}; v = {}
    past = (sec_sym or {}).get("c") or {}
    def before(t, day, days, slack):
        """The SEC's close about `days` before `day` (or this store's own), for the longer moves."""
        want = dt.date.fromisoformat(day) - dt.timedelta(days=days)
        S = past.get(t) or past.get(t.replace("-", "")) or {}
        best = min((d for d in S if abs((dt.date.fromisoformat(d) - want).days) <= slack), key=lambda d: abs((dt.date.fromisoformat(d) - want).days), default=None)
        return S[best] if best else None
    for t, c in H["c"].items():
        i = next((k for k in range(n - 1, max(-1, n - 4), -1) if c[k]), None)   # no older than three sessions
        if i is None: continue
        px, day = c[i], D[i]
        # a "1 day" move needs the session right before, and "5 days" the fifth one back: never across a missing day
        back = lambda k: i >= k and c[i - k] and D[i - k] == status.prev_trading(dt.date.fromisoformat(day), k).isoformat()
        g1 = chain(c, i - 1, i) if back(1) else None
        g5 = chain(c, i - 5, i) if back(5) else None
        mv = []
        for days, slack in ((30, 6), (91, 10), (365, 15)):
            b = before(t, day, days, slack)
            # against another source, so a move that could be a split is left out rather than guessed
            mv.append(round((px / b - 1) * 100, 2) if b and .4 < px / b < 2.5 else None)
        s = V.get(t); cap = None
        if s and s[5] and s[0] and .4 < px / s[0] < 2.5: cap = round(s[5] / s[0] * px)
        pc = lambda g: round((g - 1) * 100, 2) if g is not None else None
        v[t] = [px, day, pc(g1), pc(g5)] + mv + [cap]
    return {"asOf": D[-1] if D else None, "credit": CREDIT, "terms": TERMS, "f": ["px", "date", "d1", "d5", "m1", "m3", "m12", "cap"], "v": v}

GROUPS = ["Flagship", "Steady", "Sound", "Fair", "Choppy", "Rough"]
SHARES = [.02, .10, .35, .65, .85]   # refresh_prices.py LABELS

def rate(rows):
    """{rating: [tickers]} worked out from the frozen scores, by the published rule. Not read from the files' rating
    column: through Dec 28, 2026 it called the bottom 15% "Choppy" too (tools/record.py, fixed since); scores were right."""
    s = sorted(r[1] for r in rows); n = len(s)
    cuts = [s[max(0, min(n - 1, int(n * (1 - x))))] for x in SHARES]
    g = {k: [] for k in GROUPS}
    for r in rows: g[next((k for k, c in zip(GROUPS, cuts) if r[1] >= c), "Rough")].append(r[0])
    return g

def results(H, rec):
    """How each rating did after it was published. Every list comes from the frozen public record (record/DATE.json,
    fingerprinted and stamped that morning), so nothing can be picked with hindsight: held from the close of the day it
    was published, a price a reader could have traded at, to the next close; equal weights, no costs or dividends."""
    lists = {}
    for p in sorted(glob.glob(os.path.join(rec, "20??-??-??.json"))):
        J = _load(p, None)
        if not J: continue
        lists[J["date"]] = rate(J["rows"])
    D = H["dates"]; cols = GROUPS + ["top", "all", "spy"]
    out = {"groups": cols, "series": [], "n": {}, "start": None, "asOf": None}
    first = next((i for i, d in enumerate(D) if d in lists), None)
    if first is None: return out
    cum = [1.0] * len(cols); out["series"].append([D[first]] + [0] * len(cols)); out["start"] = D[first]
    for i in range(first, len(D) - 1):
        L = lists[max(d for d in lists if d <= D[i])]
        L = dict(L, top=L["Flagship"] + L["Steady"], all=[t for k in GROUPS for t in L[k]], spy=["SPY"])
        for j, k in enumerate(cols):
            g = [x for x in (chain(H["c"][t], i, i + 1) for t in L[k] if t in H["c"]) if x is not None]
            if g: cum[j] *= sum(g) / len(g)
            out["n"][k] = len(g)
        out["series"].append([D[i + 1]] + [round((x - 1) * 100, 3) for x in cum])
    out["asOf"] = D[-1]
    return out

def build(site, rec=None):
    H = seed(_load(os.path.join(site, "pxhist.json"), {"dates": [], "c": {}}))
    if not H["dates"]: print("recentpx: no prices stored"); return
    R = recent(H, _load(os.path.join(site, "delayed.json"), {}), _load(os.path.join(site, "secpx.json"), {}))
    _save(R, os.path.join(site, "recent.json"))
    X = results(H, rec or os.path.join(ROOT, "record")); _save(X, os.path.join(site, "results.json"))
    print(f"recentpx: {len(R['v'])} stocks priced at {R['asOf']}; ratings measured over {max(0, len(X['series']) - 1)} sessions since {X['start']}", flush=True)

if __name__ == "__main__":
    site = sys.argv[2] if len(sys.argv) > 2 else "site"
    {"fetch": fetch, "build": build}[sys.argv[1]](site)
