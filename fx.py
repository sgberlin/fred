"""
Keel currencies: daily reference rates from the European Central Bank, via the free
Frankfurter service (no key). One request a day for a year of history.

Also works out a US dollar index with the same formula and weights as the well-known ICE
index (euro 57.6%, yen 13.6%, pound 11.9%, Canadian dollar 9.1%, krona 4.2%, franc 3.6%),
from ECB rates, so it can differ slightly from the traded index.
"""
import datetime as dt, json, urllib.request

MAJORS = ["EUR", "JPY", "GBP", "CNY", "CAD", "CHF", "AUD", "MXN", "INR", "KRW"]
DXY_W = {"EUR": 0.576, "JPY": 0.136, "GBP": 0.119, "CAD": 0.091, "SEK": 0.042, "CHF": 0.036}

def _get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Keel"}), timeout=40) as r:
        return json.loads(r.read())

def build(today=None):
    today = today or dt.date.today()
    start = (today - dt.timedelta(days=380)).isoformat()
    try:
        ts = _get(f"https://api.frankfurter.dev/v1/{start}..?base=USD")
        latest = _get("https://api.frankfurter.dev/v1/latest?base=USD")
    except Exception:
        return None
    days = sorted(ts["rates"])
    if latest["date"] not in ts["rates"]:
        ts["rates"][latest["date"]] = latest["rates"]; days.append(latest["date"])
    series = lambda c: [ts["rates"][d].get(c) for d in days]
    def dxy(rates):
        try:
            v = 50.14348112
            for c, w in DXY_W.items():
                v *= rates[c] ** w
            return v
        except (KeyError, TypeError):
            return None
    dx = [dxy(ts["rates"][d]) for d in days]
    def summarize(vals, invert=False):
        vals = [v for v in vals if v]
        if len(vals) < 70:
            return None
        if invert:                         # show as dollars per unit (EUR/USD style)
            vals = [1 / v for v in vals]
        last, prev = vals[-1], vals[-2]
        old = vals[-64] if len(vals) >= 64 else vals[0]
        pts = vals[-126:]
        step = (len(pts) - 1) / 41
        sp = [pts[round(i * step)] for i in range(42)]
        lo, hi = min(sp), max(sp)
        return {"v": round(last, 4), "d1": round((last / prev - 1) * 100, 2),
                "m3": round((last / old - 1) * 100, 1),
                "spark": [round(lo, 5), round(hi, 5), [round((p - lo) / ((hi - lo) or 1) * 99) for p in sp]]}
    out = {"asOf": latest["date"], "dollar": summarize(dx), "pairs": {}}
    # EUR, GBP, AUD are quoted as dollars per unit; the rest as units per dollar (market habit)
    for c in MAJORS:
        inv = c in ("EUR", "GBP", "AUD")
        s = summarize(series(c), invert=inv)
        if s:
            s["label"] = f"{c}/USD" if inv else f"USD/{c}"
            out["pairs"][c] = s
    # dollars per one unit of each currency, for converting foreign profits
    out["toUSD"] = {c: round(1 / r, 8) for c, r in latest["rates"].items() if r}
    out["toUSD"]["USD"] = 1.0
    return out
