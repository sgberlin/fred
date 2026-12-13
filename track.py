"""
Keel track record: how the highest- and lowest-scored stocks actually did afterwards.

Every morning, before the open, we note the top 10% and bottom 10% of stocks by Keel Score
(scored on data up to the previous close). Each list is held from the close of the session it
is published in (a price a reader could actually trade at) to the next close, and the average
is added to a running total next to the S&P 500 (SPY) and the average of all scored stocks.
Equal weights, no trading costs. Nothing is back-filled.
Method 2 (Dec 13, 2026): until then a list was measured from the close before it was published,
which counted an overnight move no reader could get; the record was restarted, and TR["reset"]
says so on the page.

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

METHOD = 2   # held from the first close after publication (see the note above)

def _avg(H, a, b, tickers):
    rs = []
    for t in tickers:
        c = H["c"].get(t)
        if c and c[a] and c[b]:
            rs.append(c[b] / c[a] - 1)
    return sum(rs) / len(rs) if rs else 0.0

def update(TR, SH, scores, H, day):
    """scores: {ticker: score} this morning. H: price history (with `day`'s closes). day: last session.
    TR["snap"]: the list made this morning (published before `day`'s next session); TR["held"]: the list being held,
    from the close of the session it was published in ("start") to the next close."""
    dates = H["dates"]
    idx = {d: i for i, d in enumerate(dates)}
    if TR.get("method") != METHOD:
        old = TR.get("series") or []
        TR["reset"] = {"date": day, "from": TR.get("start"), "sessions": max(0, len(old) - 1)} if len(old) > 1 else None
        TR["series"] = []; TR["method"] = METHOD
        for k_ in ("start", "held"): TR.pop(k_, None)
    snap = TR.get("snap")
    if snap and snap["date"] != day and day in idx:
        held = TR.get("held")
        if held and held["start"] in idx and idx[day] > idx[held["start"]]:
            a, b = idx[held["start"]], idx[day]
            r = {"top": _avg(H, a, b, held["top"]), "bottom": _avg(H, a, b, held["bottom"]), "all": _avg(H, a, b, held["all"]), "spy": _avg(H, a, b, ["SPY"])}
            last = TR["series"][-1]
            TR["series"].append([day] + [round(((1 + last[i + 1] / 100) * (1 + r[k_]) - 1) * 100, 3) for i, k_ in enumerate(("top", "bottom", "all", "spy"))])
        # the list made after snap["date"] was on the site during the session that has just closed: hold it from that close
        TR["held"] = {"start": day, "top": snap["top"], "bottom": snap["bottom"], "all": snap["all"]}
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

# ---------- each grade's live record (B5): forward only, started the first morning it ran ----------
# TR["chk"] = {"start": day, "keys": ["0A","0F",...], "series": [[day, cum%...]], "n": {key: stocks in the group}}
# chksnap.json = {"snap": {"date": day, "g": {key: [tickers]}}, "held": {"start": session, "g": ...}} (same holding rule as update())
GRADE_NAMES = ["Value", "Growth", "Profit", "Health", "Momentum"]
CHK_KEYS = [f"{i}{g}" for i in range(5) for g in ("A", "F")]

def update_checks(TR, S, H, day, CS):
    """CS: chksnap.json, the groups locked in each morning (kept out of track.json, which the app loads at start)."""
    ix = {f: i for i, f in enumerate(S["fields"])}
    dates = H["dates"]; idx = {d: i for i, d in enumerate(dates)}
    C = TR.setdefault("chk", {})
    C["keys"] = CHK_KEYS
    if C.get("method") != METHOD:
        C["series"] = []; C["method"] = METHOD; C.pop("start", None); CS.pop("held", None)
    snap = CS.get("snap")
    if snap and snap["date"] != day and day in idx:
        held = CS.get("held")
        if held and held["start"] in idx and idx[day] > idx[held["start"]]:
            a, b = idx[held["start"]], idx[day]
            last = C["series"][-1]
            C["series"].append([day] + [round(((1 + last[j + 1] / 100) * (1 + _avg(H, a, b, held["g"].get(k, []))) - 1) * 100, 3) for j, k in enumerate(CHK_KEYS)])
        CS["held"] = {"start": day, "g": snap["g"]}
        if not C.get("series"):
            C["series"] = [[day] + [0] * len(CHK_KEYS)]
            C["start"] = day
    if not snap or snap["date"] != day:
        g = {k: [] for k in CHK_KEYS}
        for r in S["rows"]:
            gr = r[ix["g"]] or ""
            for i, ch in enumerate(gr[:5]):
                if ch in "AF":
                    g[f"{i}{ch}"].append(r[ix["t"]])
        CS["snap"] = {"date": day, "g": g}
        C["n"] = {k: len(v) for k, v in g.items()}
    C["series"] = C["series"][-KEEP:]
    return TR

def save(obj, p):
    with open(p + ".tmp", "w") as fh:
        json.dump(obj, fh, separators=(",", ":"))
    os.replace(p + ".tmp", p)

# ---------- why ratings change: each stock's checks, kept for the last few mornings ----------
# parthist.json = {"dates": [...], "v": {date: {ticker: [[points of the 7 company checks], chart-check bits, fiscal year end, [values]]}},
#                  "fil": {ticker: {"d": morning, "fy0": old year end, "fy": new year end, "ch": [[check, old pts, new pts, old value, new value]]}}}
RULE_NAMES = ["Earnings growth", "Sales growth", "Profitability", "Cash generation", "Balance sheet", "Valuation", "Share count"]
KEEP_PARTS = 3

def parts_of(row, ix):
    f = row[ix["f"]] or []
    return [[x[0] if x else None for x in f], row[ix["bits"]], row[ix["fy"]], [x[1] if x and len(x) > 1 else None for x in f]]

def update_parts(PH, S, day):
    ix = {k: i for i, k in enumerate(S["fields"])}
    v = PH.setdefault("v", {}); fil = PH.setdefault("fil", {})
    prev_day = max((d for d in v if d < day), default=None)
    prev = v.get(prev_day) or {}
    snap = {}
    for row in S["rows"]:
        t = row[ix["t"]]; p = parts_of(row, ix); snap[t] = p
        o = prev.get(t)
        if o and o[2] and p[2] and o[2] != p[2]:   # a new annual report since the last morning
            ch = [[i, o[0][i] if i < len(o[0]) else None, p[0][i], (o[3][i] if len(o) > 3 and i < len(o[3]) else None), p[3][i]]
                  for i in range(len(p[0])) if (o[0][i] if i < len(o[0]) else None) != p[0][i]]
            fil[t] = {"d": day, "fy0": o[2], "fy": p[2], "ch": ch}
    v[day] = snap
    for d in sorted(v)[:-KEEP_PARTS]: del v[d]
    PH["dates"] = sorted(v)
    keep = set(snap)
    for t in [t for t in fil if t not in keep]: del fil[t]

def reasons(old, new, checks, limit=4):
    """Plain reasons a stock's score moved: company checks that gained or lost points, chart checks that flipped."""
    out = []
    if not old or not new: return out
    for i, (a, b) in enumerate(zip(old[0], new[0])):
        if a is not None and b is not None and a != b:
            d = b - a
            out.append((abs(d) + 1, f"{RULE_NAMES[i]} {'+' if d > 0 else '−'}{abs(d)} point{'s' if abs(d) != 1 else ''}"))
    ob, nb = old[1], new[1]
    if ob is not None and nb is not None:
        for i, name in enumerate(checks):
            a, b = ob >> i & 1, nb >> i & 1
            if a != b:
                low = name[0].lower() + name[1:]
                out.append((1, f"now {low}" if b else f"no longer {low}"))
    out.sort(key=lambda x: -x[0])
    return [s for _, s in out[:limit]]
