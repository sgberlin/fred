"""
What would change a stock's rating: Keel's own reading of how close each stock is to its next rating.

The Keel Score adds up seven company checks, scored in fixed steps, and fourteen chart checks. So for every stock
Keel can say exactly:
  - how many points it needs for the next rating up, and how many it can lose before the rating drops;
  - the price at which the rating would change, holding everything else as it is today (the price moves the
    valuation check and the chart checks; the averages, the 52-week range and the rating cut-offs are held fixed);
  - for each company check, the value at which it gains or loses a step (these change with the next filing).

Called by refresh_prices.py every run; writes site/prox.json:
  {"asOf": ..., "v": {TICKER: [need, nextLabel, spare, lowerLabel, upPct, downPct, [[check, value, upAt, upPts, downAt, downPts], ...]]}}
"""
import json, os

# company checks: index in f, step thresholds and points, and whether higher values are better
STEPS = {
    0: ([40, 20, 10, 0, -15], [4, 3, 2, 1, -1, -3], True),     # earnings-per-share growth, % (prior year positive)
    1: ([25, 10, 3, -3], [3, 2, 1, 0, -2], True),               # sales growth, %
    2: ([25, 15, 5, 0], [3, 2, 1, 0, -2], True),                # net margin, %
    3: ([20, 10, 3, 0], [3, 2, 1, 0, -2], True),                # free-cash-flow margin, %
    4: ([0, 1, 2.5, 4], [3, 2, 1, -1, -3], False),              # net debt / EBITDA, x
    5: ([15, 25, 35, 60], [3, 2, 1, 0, -2], False),             # P/E
    6: ([-2, 0, 2, 5], [3, 2, 1, -1, -3], False),               # change in share count, %
}

def step_moves(i, value):
    """(value at which the check gains a step, points gained, value at which it loses one, points lost)."""
    cuts, pts, higher = STEPS[i]
    if value is None: return None
    if higher:
        k = next((j for j, c in enumerate(cuts) if value >= c), len(cuts))   # band index
        up = (cuts[k - 1], pts[k - 1] - pts[k]) if k > 0 else (None, 0)
        dn = (cuts[k], pts[k] - pts[k + 1]) if k < len(cuts) else (None, 0)
    else:
        k = next((j for j, c in enumerate(cuts) if value <= c), len(cuts))
        up = (cuts[k - 1], pts[k - 1] - pts[k]) if k > 0 else (None, 0)
        dn = (cuts[k], pts[k] - pts[k + 1]) if k < len(cuts) else (None, 0)
    return up[0], up[1], dn[0], dn[1]

def label_index(score, cut):
    for j, (_, mn) in enumerate(cut):
        if score >= mn: return j
    return len(cut)

def compute(rows, ctx, cut, labels_all, T, valuation, spy_ratio):
    """rows: refresh_prices rows (with f, score, px); ctx[t] = (b, eps, cap, ni, fx) as used for today's score."""
    out = {}
    names = [l for l, _ in cut] + [labels_all]
    for r in rows:
        t, px, f, score = r["t"], r["px"], r["f"], r["score"]
        if not px or not f: continue
        b, eps, cap, ni, fx = ctx.get(t, (None, None, None, None, None))
        li = label_index(score, cut)
        need = (cut[li - 1][1] - score) if li > 0 else None
        spare = (score - cut[li][1]) if li < len(cut) else None   # points it can lose and keep its rating
        # score at another price: valuation and chart checks move with it
        base = sum(x[0] for j, x in enumerate(f) if x and j != 5)
        def at(p):
            v = valuation(p, eps, cap * p / px if cap else None, ni, fx)
            _, passed, _ = T.checks(b, p, spy_ratio)
            return base + (v[0] if v else 0) + ((passed - 7) if passed is not None else 0)
        up = down = None
        if li > 0:
            for s in range(1, 101):            # up to +25%, in steps of 0.25%
                if label_index(at(px * (1 + s / 400)), cut) < li: up = round(s / 4, 2); break
        if li < len(cut):
            for s in range(1, 101):
                if label_index(at(px * (1 - s / 400)), cut) > li: down = round(s / 4, 2); break
        checks = []
        for i in STEPS:
            x = f[i]
            if not x or x[1] is None: continue
            val = x[1]
            if i == 0:   # stored as this year's and last year's EPS (or net income): the step is on growth
                if len(x) < 3 or not x[2] or x[2] <= 0: continue
                val = round((x[1] / x[2] - 1) * 100, 1)
            if i == 4 and x[0] == -3 and x[1] == -1: continue   # negative EBITDA: no ratio to move
            m = step_moves(i, val)
            if m: checks.append([i, val, m[0], m[1], m[2], m[3]])
        out[t] = [need, names[li - 1] if li > 0 else None, spare, names[li + 1] if li < len(cut) else None, up, down, checks]
    return out

def write(site, asof, v):
    with open(os.path.join(site, "prox.json"), "w") as fh:
        json.dump({"asOf": asof, "v": v}, fh, separators=(",", ":"))
