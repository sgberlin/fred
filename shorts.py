"""Short selling from FINRA's daily short sale volume files (free, no key).

For each trading day FINRA publishes, per stock, how many of the shares traded off-exchange and on
its reporting facilities were sold short. Market makers sell short all day to fill buy orders, so
most stocks run around 40-50%; what tells you something is a stock's short share moving well above
its own normal. Keel keeps 20 trading days per stock.

Writes site/shorts.json:
  {"asOf": "2026-12-10", "days": [...20 dates], "v": {TICKER: [today %, 20-day avg %, 5-day avg %, [20 daily %]]}}
and keeps the raw counts in site/shorts_raw.json so the next run only fetches new days.
Usage: python shorts.py site
"""
import json, os, sys, urllib.request
from datetime import date, timedelta

SITE = sys.argv[1] if len(sys.argv) > 1 else "site"
URL = "https://cdn.finra.org/equity/regsho/daily/CNMSshvol{}.txt"
KEEP = 20

def load(name, default):
    try:
        with open(os.path.join(SITE, name)) as f: return json.load(f)
    except (OSError, ValueError):
        return default

def fetch(day):
    try:
        req = urllib.request.Request(URL.format(day.strftime("%Y%m%d")), headers={"User-Agent": "KeelRatings/1.0 (+https://keelratings.com; info@keelratings.com)"})
        with urllib.request.urlopen(req, timeout=60) as r:
            text = r.read().decode("utf-8", "replace")
    except Exception:
        return None
    out = {}
    for line in text.splitlines()[1:]:
        p = line.split("|")
        if len(p) < 5: continue
        try:
            short, total = float(p[2]), float(p[4])
        except ValueError:
            continue
        if total > 0: out[p[1].replace("/", "-")] = [round(short), round(total)]
    return out or None

def main():
    with open(os.path.join(SITE, "scores.json")) as f:
        D = json.load(f)
    ti = D["fields"].index("t")
    tickers = {r[ti] for r in D["rows"]}
    raw = load("shorts_raw.json", {"days": {}})
    days = raw["days"]
    # look back up to 40 calendar days for files we don't have yet (weekends and holidays have none)
    d, tried = date.today(), 0
    while tried < 40 and len([k for k in days if k >= (date.today() - timedelta(days=40)).isoformat()]) < KEEP + 2:
        k = d.isoformat()
        if d.weekday() < 5 and k not in days:
            got = fetch(d)
            if got: days[k] = {t: v for t, v in got.items() if t in tickers}
        d -= timedelta(days=1); tried += 1
    keep = sorted(days)[-KEEP:]
    raw["days"] = {k: days[k] for k in keep}
    with open(os.path.join(SITE, "shorts_raw.json"), "w") as f: json.dump(raw, f, separators=(",", ":"))
    v = {}
    for t in tickers:
        series = [raw["days"][k].get(t) for k in keep]
        pct = [round(s[0] / s[1] * 100) if s and s[1] >= 1000 else None for s in series]
        have = [x for x in pct if x is not None]
        if len(have) < 5 or pct[-1] is None: continue
        last5 = [x for x in pct[-5:] if x is not None]
        v[t] = [pct[-1], round(sum(have) / len(have), 1), round(sum(last5) / len(last5), 1), pct]
    out = {"asOf": keep[-1] if keep else None, "days": keep, "v": v}
    with open(os.path.join(SITE, "shorts.json"), "w") as f: json.dump(out, f, separators=(",", ":"))
    print(f"shorts: {len(v)} stocks, {len(keep)} days to {out['asOf']}", flush=True)

if __name__ == "__main__":
    main()
