"""
Keel outlook: what analysts expect, and how those expectations are moving.

For each scored stock, from Nasdaq's free analyst pages:
  - estimate momentum: the consensus earnings-per-share forecast for the current fiscal quarter and fiscal year,
    now, a week ago and a month ago (revisions to these forecasts are among the best-studied signals in investing)
  - earnings surprises: the last four quarters' reported EPS against the consensus forecast before the report,
    with the day each was reported
  - analysts' range: the full-year forecast's consensus, highest and lowest estimate and how many analysts (weekly);
    the spread between them is how much analysts disagree (the Surprise Drift lens)

Shown on each stock (not part of the Keel Score; the public track record will show whether it should be).
Fetching all ~4,000 stocks takes about an hour, so each run spends a time budget on the stocks that need it
most: never fetched, then the stalest, largest companies first. Surprises are re-read only after a company
reports (or monthly). Values older than STALE_DAYS are dropped rather than shown as current.

  python outlook.py <site dir>            # budget from OUTLOOK_SECONDS (default 75)
Writes <site>/outlook.json:
  {"asOf": iso, "v": {T: {"d": date, "fy": "Sep 2027", "y": [now, 1w, 1m], "fq": "Dec 2026", "q": [now, 1w, 1m],
                          "s": [[quarter, eps, estimate, surprise %, reported], ... newest first], "sd": date,
                          "fc": [fiscal year, consensus, high, low, estimates], "fd": date}}}
"""
import datetime as dt, json, os, re, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor

STALE_DAYS = 10
WORKERS = 6
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36",
      "Accept": "application/json", "Origin": "https://www.nasdaq.com", "Referer": "https://www.nasdaq.com/"}


def _get(url, deadline):
    if time.time() > deadline:
        return None
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=15) as r:
            return json.loads(r.read())
    except Exception:
        return None


def _num(x):
    try:
        return float(str(x).replace(",", "").replace("$", ""))
    except (TypeError, ValueError):
        return None


def _period(text):   # "Fiscal Year End Sep 2027" / "Fiscal QE Dec 2026" -> "Sep 2027"
    m = re.search(r"([A-Z][a-z]{2})\w*\s+(\d{4})", text or "")
    return f"{m.group(1)} {m.group(2)}" if m else ""


def momentum(sym, deadline):
    d = _get(f"https://api.nasdaq.com/api/analyst/{sym}/estimate-momentum", deadline)
    if d is None:
        return None                      # network trouble or out of time: try again later
    c = ((d.get("data") or {}).get("changeInConsensus")) or {}
    if not c:
        return {}                         # Nasdaq has no estimates for this stock
    cur, wk, mo = c.get("currentData") or {}, c.get("weekData") or {}, c.get("monthData") or {}
    out = {"fy": _period(c.get("fiscalYearEndText")), "fq": _period(c.get("fiscalQtrEndText")),
           "y": [_num(cur.get("yrMean")), _num(wk.get("yrMean")), _num(mo.get("yrMean"))],
           "q": [_num(cur.get("qtrMean")), _num(wk.get("qtrMean")), _num(mo.get("qtrMean"))]}
    return out if any(v is not None for v in out["y"] + out["q"]) else {}


def surprises(sym, deadline):
    d = _get(f"https://api.nasdaq.com/api/company/{sym}/earnings-surprise", deadline)
    if d is None:
        return None
    rows = ((((d.get("data") or {}).get("earningsSurpriseTable")) or {}).get("rows")) or []
    out = []
    for r in rows[:4]:
        eps, est, pct = _num(r.get("eps")), _num(r.get("consensusForecast")), _num(r.get("percentageSurprise"))
        if eps is None or est is None:
            continue
        rep = None
        m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", str(r.get("dateReported") or ""))
        if m: rep = f"{m.group(3)}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"
        out.append([_period(r.get("fiscalQtrEnd")), eps, est, pct, rep])
    return out


def forecast(sym, deadline):
    """The current fiscal year's consensus, highest and lowest estimate and number of analysts."""
    d = _get(f"https://api.nasdaq.com/api/analyst/{sym}/earnings-forecast", deadline)
    if d is None:
        return None
    rows = ((((d.get("data") or {}).get("yearlyForecast")) or {}).get("rows")) or []
    if not rows:
        return []
    r = rows[0]
    c, h, l, n = _num(r.get("consensusEPSForecast")), _num(r.get("highEPSForecast")), _num(r.get("lowEPSForecast")), _num(r.get("noOfEstimates"))
    return [r.get("fiscalEnd") or "", c, h, l, int(n) if n is not None else None] if c is not None else []


def update(site, seconds):
    t0 = time.time(); deadline = t0 + seconds
    today = dt.date.today().isoformat()
    path = os.path.join(site, "outlook.json")
    try:
        store = json.load(open(path))
    except Exception:
        store = {"v": {}}
    V = store.get("v") or {}
    try:
        S = json.load(open(os.path.join(site, "scores.json")))
        ix = {k: i for i, k in enumerate(S["fields"])}
        rows = [(r[ix["t"]], r[ix["cap"]] or 0, (r[ix["e"]] or [None])[0] if "e" in ix else None) for r in S["rows"]]
    except Exception as e:
        print(f"outlook: no scores ({e})", flush=True); return
    live = {t for t, *_ in rows}
    # drop stocks no longer scored and values too old to call current
    cutoff = (dt.date.today() - dt.timedelta(days=STALE_DAYS)).isoformat()
    V = {t: v for t, v in V.items() if t in live and (v.get("d") or "") >= cutoff}
    # most in need first: never fetched, then oldest; larger companies first within a day
    order = sorted(rows, key=lambda r: ((V.get(r[0]) or {}).get("d") or "", -r[1]))
    # due: not checked today, or still missing the report dates / analysts' range (added Dec 13, 2026)
    lacks = lambda v: any(len(x) < 5 for x in v.get("s") or []) or (v.get("y") and "fc" not in v)
    order = [r for r in order if (V.get(r[0]) or {}).get("d") != today or lacks(V.get(r[0]) or {})]

    def job(r):
        t, cap, nxt = r
        sym = t.replace("-", ".")
        m = momentum(sym, deadline)
        if m is None:
            return t, None
        old = V.get(t) or {}
        rec = dict(m, d=today) if m else {"d": today}
        # surprises change only when a company reports: re-read monthly or once a report has passed
        last_s = old.get("sd") or ""
        no_dates = any(len(x) < 5 for x in old.get("s") or [])   # stored before report dates were kept: read again once
        if m and (no_dates or not last_s or last_s < (dt.date.today() - dt.timedelta(days=30)).isoformat() or (nxt and last_s < nxt <= today)):
            s = surprises(sym, deadline)
            if s is not None:
                rec["s"], rec["sd"] = s, today
            elif "s" in old:
                rec["s"], rec["sd"] = old["s"], last_s
        elif "s" in old:
            rec["s"], rec["sd"] = old["s"], last_s
        # analysts' range: weekly
        last_f = old.get("fd") or ""
        if m and (not last_f or last_f < (dt.date.today() - dt.timedelta(days=7)).isoformat()):
            f = forecast(sym, deadline)
            if f is not None:
                rec["fc"], rec["fd"] = f, today
            elif "fc" in old:
                rec["fc"], rec["fd"] = old["fc"], last_f
        elif "fc" in old:
            rec["fc"], rec["fd"] = old["fc"], last_f
        return t, rec

    done = 0
    with ThreadPoolExecutor(WORKERS) as ex:
        for t, rec in ex.map(job, order):
            if rec is not None:
                V[t] = rec; done += 1
    store = {"asOf": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "v": V}
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(store, fh, separators=(",", ":"))
    os.replace(tmp, path)
    have = sum(1 for v in V.values() if v.get("y"))
    print(f"outlook: {done} stocks refreshed in {time.time()-t0:.0f}s; {have} of {len(live)} have analyst estimates "
          f"({len(V)} checked in the last {STALE_DAYS} days)", flush=True)


def signal(rec):
    """(direction, % change of the full-year consensus over the past month) or (None, None).
    Rising/falling at 1% or more; small or near-zero bases give a direction only."""
    if not rec or not rec.get("y"):
        return None, None
    now, _, mo = rec["y"]
    if now is None or mo is None:
        return None, None
    if abs(mo) < 0.05:
        return ("rising" if now > mo + 0.01 else "falling" if now < mo - 0.01 else "steady"), None
    pct = (now - mo) / abs(mo) * 100
    return ("rising" if pct >= 1 else "falling" if pct <= -1 else "steady"), round(pct, 1)


if __name__ == "__main__":
    update(sys.argv[1] if len(sys.argv) > 1 else "site", float(os.environ.get("OUTLOOK_SECONDS", "75")))
