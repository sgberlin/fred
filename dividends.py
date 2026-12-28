"""Dividends from SEC XBRL frames (no key): dividend per share by year, years of raises, payout.

Companies tag their yearly dividend per share as "declared" or "paid". The SEC's frames API returns
each tag for every company and calendar year, so 11 years of history take 22 requests. The yield is
worked out in the browser from the live price.

Writes site/dividends.json:
  {"asOf": "2026-12-11", "year": 2025, "v": {TICKER: [dps, year, years_of_raises, years_paid, payout %]}}
Refreshes at most once a week.
Usage: python dividends.py site
"""
import json, os, sys, time, urllib.request
from datetime import date

SITE = sys.argv[1] if len(sys.argv) > 1 else "site"
UA = {"User-Agent": os.environ.get("SEC_USER_AGENT") or "Keel stock scanner info@keelratings.com"}
TAGS = ["CommonStockDividendsPerShareDeclared", "CommonStockDividendsPerShareCashPaid"]

def frame(tag, year):
    url = f"https://data.sec.gov/api/xbrl/frames/us-gaap/{tag}/USD-per-shares/CY{year}.json"
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                return json.load(r)["data"]
        except urllib.error.HTTPError as e:
            if e.code == 404: return []
            time.sleep(2 + attempt * 3)
        except Exception:
            time.sleep(2 + attempt * 3)
    return []

def main():
    path = os.path.join(SITE, "dividends.json")
    try:
        with open(path) as f: old = json.load(f)
        if old.get("v") and (date.today() - date.fromisoformat(old["asOf"])).days < 7:
            print(f"dividends: fresh ({old['asOf']})"); return
    except (OSError, ValueError, KeyError):
        pass
    with open(os.path.join(SITE, "fundamentals.json")) as f:
        FD = json.load(f)
    fi = {k: i for i, k in enumerate(FD["fields"])}
    by_cik = {}
    for r in FD["rows"]:
        if r[fi["currency"]] in (None, "USD"): by_cik.setdefault(r[fi["cik"]], []).append(r)
    last = date.today().year - 1
    years = list(range(last - 10, last + 1))
    dps = {}                                  # cik -> {year: value}
    for y in years:
        for tag in TAGS:
            for x in frame(tag, y):
                v = x.get("val")
                if v is None or v < 0 or v > 1000: continue
                d = dps.setdefault(x["cik"], {})
                d.setdefault(y, v)            # "declared" wins when a company tags both
        time.sleep(0.25)
    v = {}
    for cik, rows in by_cik.items():
        d = dps.get(cik)
        if not d: continue
        latest = max(d)
        if latest < last - 1 or d[latest] <= 0: continue     # stopped paying
        # a one-off special dividend would overstate the yield: use the regular amount instead
        prior = sorted(d[y] for y in d if latest - 3 <= y < latest and d[y] > 0)
        regular = d[latest]
        if prior and regular > 2.5 * prior[len(prior) // 2]: regular = prior[len(prior) // 2]
        d = dict(d); d[latest] = regular
        streak, y = 0, latest
        while y - 1 in d and d[y] > d[y - 1] * 1.001:
            streak += 1; y -= 1
        paid, y = 0, latest
        while y in d and d[y] > 0:
            paid += 1; y -= 1
        for r in rows:
            eps = r[fi["eps"]]
            payout = round(d[latest] / eps * 100) if eps and eps > 0 else None
            v[r[fi["ticker"]]] = [round(d[latest], 4), latest, streak, paid, payout]
    out = {"asOf": date.today().isoformat(), "year": last, "v": v}
    with open(path, "w") as f: json.dump(out, f, separators=(",", ":"))
    print(f"dividends: {len(v)} payers, latest year {last}", flush=True)

if __name__ == "__main__":
    main()
