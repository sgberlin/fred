"""
Keel chart checks: what a year of prices says about each stock.

Each morning, base() turns the price history into a handful of numbers per stock (moving averages,
52-week range, older prices, RSI, volume). Every 15 minutes, checks() compares those with the
live price, so the chart checks move during the day without downloading any history.
"""

# the 14 chart checks, in order (also listed on the page)
CHECKS = [
    "Above its 20-day average", "Above its 50-day average", "Above its 200-day average",
    "20-day average above the 50-day", "50-day average above the 200-day",
    "200-day average rising", "50-day average rising",
    "Within 15% of its 52-week high", "At least 30% above its 52-week low",
    "Up over 3 months", "Up over 6 months", "Beating the S&P 500 over 6 months",
    "Healthy momentum (RSI 40 to 75)", "More volume on up days than down days",
]

def _avg(xs):
    return sum(xs) / len(xs) if xs else None

def _clean(c, v):
    pairs = [(x, y) for x, y in zip(c, v) if x]
    return [p[0] for p in pairs], [p[1] or 0 for p in pairs]

def rsi(closes, n=14):
    if len(closes) < n + 1:
        return None
    window = closes[-(min(len(closes), 200)):]
    ag = al = 0.0
    for i in range(1, n + 1):
        d = window[i] - window[i - 1]
        ag += max(d, 0); al += max(-d, 0)
    ag, al = ag / n, al / n
    for i in range(n + 1, len(window)):
        d = window[i] - window[i - 1]
        ag = (ag * (n - 1) + max(d, 0)) / n
        al = (al * (n - 1) + max(-d, 0)) / n
    return 100.0 if al == 0 else round(100 - 100 / (1 + ag / al), 1)

def base(c, v):
    """Numbers the live checks need. c, v: closes and volumes (thousands), oldest first, None for gaps."""
    c, v = _clean(c, v)
    n = len(c)
    if n < 25:
        return None
    ma = lambda k, end=n: round(_avg(c[end - k:end]), 4) if end >= k else None
    up = sum(y for x0, x1, y in zip(c[-51:-1], c[-50:], v[-50:]) if x1 > x0)
    dn = sum(y for x0, x1, y in zip(c[-51:-1], c[-50:], v[-50:]) if x1 < x0)
    return {
        "ma20": ma(20), "ma50": ma(50), "ma200": ma(200),
        "ma50p": ma(50, n - 20) if n >= 70 else None, "ma200p": ma(200, n - 20) if n >= 220 else None,
        "hi": max(c[-252:]), "lo": min(c[-252:]),
        "c63": c[-64] if n >= 64 else None, "c126": c[-127] if n >= 127 else None,
        "rsi": rsi(c), "acc": round(up / dn, 2) if dn else (2.0 if up else None),
        "av": round(_avg(v[-20:]) or 0), "n": n,
    }

def spark(c, points=42):
    """Last ~6 months of closes, shrunk to `points` values scaled 0-99, plus the low and high."""
    c = [x for x in c if x][-126:]
    if len(c) < 10:
        return None
    step = (len(c) - 1) / (points - 1)
    pts = [c[round(i * step)] for i in range(points)]
    lo, hi = min(pts), max(pts)
    rng = (hi - lo) or 1
    return [round(lo, 2), round(hi, 2), [round((p - lo) / rng * 99) for p in pts]]

def checks(b, px, spy_ratio):
    """14 pass/fail chart checks for a live price. Returns (bits, passed, ret6m)."""
    if not b or not px:
        return 0, None, None
    hi = max(b["hi"], px)
    r6 = (px / b["c126"] - 1) if b.get("c126") else None
    t = [
        b["ma20"] is not None and px > b["ma20"],
        b["ma50"] is not None and px > b["ma50"],
        b["ma200"] is not None and px > b["ma200"],
        None not in (b["ma20"], b["ma50"]) and b["ma20"] > b["ma50"],
        None not in (b["ma50"], b["ma200"]) and b["ma50"] > b["ma200"],
        None not in (b["ma200"], b["ma200p"]) and b["ma200"] > b["ma200p"],
        None not in (b["ma50"], b["ma50p"]) and b["ma50"] > b["ma50p"],
        px >= 0.85 * hi,
        px >= 1.3 * b["lo"],
        b.get("c63") is not None and px > b["c63"],
        r6 is not None and r6 > 0,
        r6 is not None and spy_ratio is not None and (1 + r6) > spy_ratio,
        b["rsi"] is not None and 40 <= b["rsi"] <= 75,
        b["acc"] is not None and b["acc"] > 1,
    ]
    bits = sum(1 << i for i, ok in enumerate(t) if ok)
    return bits, sum(t), (round(r6 * 100, 1) if r6 is not None else None)

def trend(passed):
    if passed is None:
        return ""
    return "up" if passed >= 10 else "down" if passed <= 4 else "sideways"
