"""
Keel track record: how the highest- and lowest-scored stocks actually did afterwards.

Every morning, before the open, we note the top 10% and bottom 10% of stocks by Keel Score
(scored on data up to the previous close). The next morning we look up how each of those
stocks did over that session, from official closing prices, and add the average to a running
total next to the S&P 500 (SPY) and the average of all scored stocks. Equal weights, no
trading costs. Nothing is back-filled: the record starts the day the site does, so it can
never benefit from hindsight.

Also keeps each stock's score for the last 260 mornings, about a year (score history and "what changed").
"""
import json, os, urllib.request

KEEP = 260   # mornings of score history kept per stock: about a year of trading days

def load(p, empty):
    try:
        if p.startswith("http"):
            with urllib.request.urlopen(urllib.request.Request(p, headers={"User-Agent": "Keel"}), timeout=60) as r:
                return json.loads(r.read())
        with open(p) as fh:
            return json.load(fh)
    except Exception:
        return empty

def update(TR, SH, scores, H, day):
    """scores: {ticker: score} this morning. H: price history (with `day`'s closes). day: last session."""
    dates = H["dates"]
    idx = {d: i for i, d in enumerate(dates)}
    snap = TR.get("snap")
    if snap and snap["date"] in idx and day in idx and day > snap["date"]:
        a, b = idx[snap["date"]], idx[day]
        def ret(tickers):
            rs = []
            for t in tickers:
                c = H["c"].get(t)
                if c and c[a] and c[b]:
                    rs.append(c[b] / c[a] - 1)
            return sum(rs) / len(rs) if rs else 0.0
        r = {"top": ret(snap["top"]), "bottom": ret(snap["bottom"]), "all": ret(snap["all"]), "spy": ret(["SPY"])}
        last = TR["series"][-1] if TR["series"] else [snap["date"], 0, 0, 0, 0]
        cum = [round(((1 + last[i + 1] / 100) * (1 + r[k]) - 1) * 100, 3) for i, k in enumerate(("top", "bottom", "all", "spy"))]
        TR["series"].append([day] + cum)
    if not TR.get("series"):
        TR["series"] = [[day, 0, 0, 0, 0]]
        TR["start"] = day
    ranked = sorted(scores, key=lambda t: -scores[t])
    k = max(1, len(ranked) // 10)
    if not snap or snap["date"] != day:
        TR["snap"] = {"date": day, "top": ranked[:k], "bottom": ranked[-k:], "all": ranked}
    TR["topNow"] = ranked[:k][:12]
    # score history
    if not SH.get("dates") or SH["dates"][-1] != day:
        SH.setdefault("dates", []).append(day)
        n = len(SH["dates"])
        s = SH.setdefault("s", {})
        for t in list(s):
            s[t].append(scores.get(t))
        for t, v in scores.items():
            if t not in s:
                s[t] = [None] * (n - 1) + [v]
        if n > KEEP:
            SH["dates"] = SH["dates"][-KEEP:]
            for t in s:
                s[t] = s[t][-KEEP:]
    return TR, SH

def save(obj, p):
    with open(p + ".tmp", "w") as fh:
        json.dump(obj, fh, separators=(",", ":"))
    os.replace(p + ".tmp", p)
