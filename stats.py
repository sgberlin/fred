"""Styles, risk statistics and cross-references for every stock, written to site/stats.json:

  - Risk and return over the last year of daily closes: return, volatility, beta and correlation to the S&P 500
    (SPY), and the deepest drop from a high (max drawdown). Each also as a percentile among all stocks.
  - Styles: plain-English presets built from the Keel checks, dividends, fund filings and the risk numbers, e.g.
    "Quality compounders" or "Dividend growers". The app's preset screens and the list pages use them.
  - Cross-references: which of the ETFs Keel covers hold each stock, and how much ETFs overlap with each other.
  - Market statistics for the analysis page: score distribution, ratings by sector and size, how scores line up
    with the last year's return and volatility.

  python stats.py site
"""
import json, math, os, sys, statistics as st
from datetime import datetime, timezone

SITE = sys.argv[1] if len(sys.argv) > 1 else "site"

def load(n, d=None):
    try:
        with open(os.path.join(SITE, n)) as f: return json.load(f)
    except Exception: return d

# the presets: key, name, one-line description, rule(stock) -> bool. Order is the order shown in the app.
def styles_for(s, r, ctx):
    f = s["f"] or [None] * 7
    pts = lambda i: f[i][0] if f[i] else None
    val = lambda i: f[i][1] if f[i] and len(f[i]) > 1 else None
    g = (s.get("g") or "-----")
    d = ctx["div"].get(s["t"]); y = ctx["yield"](s)
    fv = ctx["funds"].get(s["t"])
    out = []
    if g[2] == "A" and g[3] in "AB" and g[1] in "AB": out.append("quality")
    if g[0] == "A" and (pts(2) or -1) >= 0 and (pts(3) or -1) >= 0: out.append("value")
    if g[1] == "A": out.append("growth")
    if (s.get("passed") or 0) >= 12: out.append("momentum")
    if y and y >= 3 and (d[4] is None or d[4] <= 85): out.append("income")
    if d and d[2] >= 10: out.append("dividend_growers")
    if f[0] and len(f[0]) > 2 and f[0][2] is not None and f[0][2] <= 0 < (f[0][1] or 0): out.append("turnaround")
    if r and r["vol"] is not None and r["vol"] <= ctx["vol_lo"]: out.append("low_volatility")
    if f[4] and f[4][0] == 3 and f[4][1] is None and (pts(2) or -1) >= 0: out.append("net_cash")
    if val(6) is not None and val(6) <= -2: out.append("buybacks")
    if s.get("ins"): out.append("insider_buying")
    if fv and fv[1] >= 20 and fv[3] and 10 <= (fv[2] / fv[3] - 1) * 100 <= 300 and fv[0] > fv[1] and (s["cap"] or 0) >= 2e9: out.append("funds_buying")
    if r and ((r["vol"] or 0) >= ctx["vol_hi"] or ((pts(2) or 0) < 0 and (pts(3) or 0) < 0 and (r["vol"] or 0) >= ctx["vol_mid"])): out.append("high_risk")
    return out

STYLES = [
    ("quality", "Quality compounders", "Highly profitable, healthy balance sheets, still growing"),
    ("value", "Cheap and profitable", "Low P/E, with real profits and cash flow"),
    ("growth", "Fast growers", "Earnings and sales growing fast"),
    ("momentum", "Momentum leaders", "Passing 12 or more of 14 chart checks"),
    ("income", "High income", "Yield of 3% or more, paying out no more than it can afford"),
    ("dividend_growers", "Dividend growers", "Raised the dividend 10 years or more in a row"),
    ("low_volatility", "Steady movers", "The calmest fifth of stocks over the last year"),
    ("net_cash", "Cash-rich", "Profitable, with more cash than debt"),
    ("buybacks", "Buying back shares", "Share count down 2% or more in a year"),
    ("turnaround", "Turnarounds", "Swung from a loss to a profit"),
    ("insider_buying", "Insiders buying", "Officers or directors bought shares in the last 30 days"),
    ("funds_buying", "Funds piling in", "More funds held more shares last quarter"),
    ("high_risk", "Higher risk", "The most volatile tenth, or losing money, burning cash and swinging hard"),
]

def pct_rank(values):
    """value -> percentile (0-100) among values (higher value, higher percentile)."""
    xs = sorted(v for v in values if v is not None)
    n = len(xs)
    import bisect
    return lambda v: None if v is None or not n else round(100 * bisect.bisect_left(xs, v) / max(1, n - 1)) if n > 1 else 50

def valuation(S, C, dates):
    """Per stock: P/E, price to sales and free-cash-flow yield, each with how cheap it is against its industry
    (its sector when the industry has fewer than 8 comparable companies) and against all stocks, plus the P/E
    about a year ago (the price then over the previous fiscal year's earnings per share).
    Cheaper means a lower P/E or price to sales, or a higher free-cash-flow yield. Loss-makers have no P/E.
    Price to sales and FCF yield need figures in dollars, so companies reporting in another currency get P/E only.
      {T: {"pe", "ps", "fy", "pe1y", "g": group name, "n": companies in the group,
           "c": [cheaper than % of group: pe, ps, fy], "m": [cheaper than % of all stocks: pe, ps, fy], "md": group median pe}}"""
    F = {r[0]: r for r in (load("fundamentals.json", {}) or {}).get("rows", [])}
    fx = (load("fundamentals.json", {}) or {}).get("fields") or []
    i_ni = fx.index("netIncome") if "netIncome" in fx else None
    raw = {}
    for s in S:
        f = s["f"] or [None] * 7
        pe = f[5][1] if f[5] and len(f[5]) > 1 and f[5][1] and f[5][1] > 0 else None
        usd = s.get("ccy") in (None, "USD")
        ni = F.get(s["t"], [None] * 11)[i_ni] if i_ni is not None and s["t"] in F else None
        margin = f[2][1] if f[2] and len(f[2]) > 1 else None
        fcfm = f[3][1] if f[3] and len(f[3]) > 1 else None
        rev = ni / (margin / 100) if usd and ni and margin and abs(margin) >= 0.5 else None
        ps = s["cap"] / rev if rev and rev > 0 and s.get("cap") else None
        fy = fcfm / 100 * rev / s["cap"] * 100 if rev and rev > 0 and fcfm is not None and s.get("cap") else None
        pe1y = None
        cl = C.get(s["t"]); eps0 = f[0][2] if f[0] and len(f[0]) > 2 else None
        if usd and cl and eps0 and eps0 > 0:
            then = next((x for x in cl if x), None)
            if then: pe1y = round(then / eps0, 1)
        if ps is not None and not (0 < ps < 500): ps = None
        if fy is not None and not (-100 < fy < 100): fy = None
        raw[s["t"]] = {"pe": pe, "ps": round(ps, 2) if ps else None, "fy": round(fy, 1) if fy is not None else None,
                       "pe1y": pe1y if pe1y and pe1y < 1000 else None, "_i": s.get("i"), "_s": s.get("s")}
    def cheaper(vals, low_is_cheap):   # value -> % of the others it is cheaper than
        xs = sorted(x for x in vals if x is not None); n = len(xs)
        import bisect
        def f(x):
            if x is None or n < 2: return None
            below = bisect.bisect_left(xs, x); above = n - bisect.bisect_right(xs, x)
            return round(100 * (above if low_is_cheap else below) / (n - 1))
        return f
    keys = [("pe", True), ("ps", True), ("fy", False)]
    market = {k: cheaper([r[k] for r in raw.values()], low) for k, low in keys}
    groups = {}
    for t, r in raw.items():
        groups.setdefault(("i", r["_i"]), []).append(t); groups.setdefault(("s", r["_s"]), []).append(t)
    gfun = {}
    def group_of(r):
        g = ("i", r["_i"])
        if r["_i"] and sum(1 for t in groups[g] if raw[t]["pe"] is not None) >= 8: return g
        return ("s", r["_s"])
    out = {}
    for t, r in raw.items():
        if r["pe"] is None and r["ps"] is None and r["fy"] is None: continue
        g = group_of(r)
        if g not in gfun:
            members = groups.get(g, [])
            pes = sorted(raw[m]["pe"] for m in members if raw[m]["pe"] is not None)
            gfun[g] = ({k: cheaper([raw[m][k] for m in members], low) for k, low in keys}, len(members), pes[len(pes) // 2] if pes else None)
        fn, n, med = gfun[g]
        out[t] = {"pe": r["pe"], "ps": r["ps"], "fy": r["fy"], "pe1y": r["pe1y"], "g": g[1] or "", "n": n,
                  "c": [fn[k](r[k]) for k, _ in keys], "m": [market[k](r[k]) for k, _ in keys], "md": med}
    return out

# flags a saved screen can require, as bits; names are the app's URL flags (?only=ins,est)
SCREEN_FLAGS = ["ins", "earn", "foreign", "att", "div", "fb", "sr", "est", "cheap"]

def write_screen_facts(S, v, label):
    """screenfacts.json: what the hourly alert job needs to run a saved screen the way the app does.
    {asOf, flags: [names], v: {T: [sector, market cap, rating, trend, grades, flag bits, styles]}}
    Each flag uses the app's own rule (site/app.html): keep the two in step."""
    import outlook as OL
    from zoneinfo import ZoneInfo
    from datetime import date, timedelta
    att = (load("attention.json", {}) or {}).get("a", {})
    funds = (load("funds.json", {}) or {}).get("v", {})
    shorts = (load("shorts.json", {}) or {}).get("v", {})
    out_l = (load("outlook.json", {}) or {}).get("v", {})
    today = datetime.now(ZoneInfo("America/New_York")).date()
    mon = today - timedelta(days=today.weekday()); sun = mon + timedelta(days=6)
    def fbuy(t):
        f = funds.get(t)
        if not f or f[1] < 20 or not (f[3] > 0): return None
        c = (f[2] / f[3] - 1) * 100
        return c if c <= 300 else None
    facts = {}
    for s in S:
        t = s["t"]; x = v.get(t, {})
        a = att.get(t); f = funds.get(t); sh = shorts.get(t)
        e0 = (s.get("e") or [None])[0]
        ok = {
            "ins": bool(s.get("ins")),
            "earn": bool(e0) and mon.isoformat() <= e0 <= sun.isoformat(),
            "foreign": bool(s.get("ccy")) and s.get("ccy") != "USD",
            "att": bool(a) and a[1] is not None and a[1] >= 2 and a[0] >= 300,
            "div": x.get("y") is not None,
            "fb": bool(f) and fbuy(t) is not None and f[0] > f[1] and fbuy(t) >= 10,
            "sr": bool(sh) and sh[2] >= 55 and sh[2] - sh[1] >= 8,
            "est": OL.signal(out_l.get(t))[0] == "rising",
            "cheap": ((x.get("val") or {}).get("c") or [None])[0] is not None and x["val"]["c"][0] >= 70,
        }
        p = s.get("passed")
        trend = "" if p is None else "up" if p >= 10 else "down" if p <= 4 else "sideways"
        facts[t] = [s.get("s") or "", s.get("cap") or 0, label(s["score"]), trend, s.get("g") or "-----",
                    sum(1 << i for i, k in enumerate(SCREEN_FLAGS) if ok[k]), x.get("st") or []]
    with open(os.path.join(SITE, "screenfacts.json"), "w") as fh:
        json.dump({"asOf": datetime.now(timezone.utc).isoformat(timespec="seconds"), "flags": SCREEN_FLAGS, "v": facts}, fh, separators=(",", ":"))

def main():
    D = load("scores.json"); H = load("history.json", {}) or {}
    if not D: sys.exit("stats: no scores.json")
    ix = {k: i for i, k in enumerate(D["fields"])}
    S = [{k: r[i] for k, i in ix.items()} for r in D["rows"]]
    labels = D.get("labels") or []
    label = lambda v: next((r for r, c in labels if v >= c), "Rough")
    # ---------- risk and return from a year of daily closes ----------
    C = H.get("c") or {}
    spy = C.get("SPY") or []
    def rets(cl):
        out = []
        for a, b in zip(cl, cl[1:]):
            out.append(math.log(b / a) if a and b and a > 0 and b > 0 else None)
        return out
    rs = rets(spy)
    risk = {}
    for s in S:
        cl = C.get(s["t"])
        if not cl or sum(1 for x in cl if x) < 120: continue
        n = min(len(cl), len(spy))
        cl2, sp2 = cl[-n:], spy[-n:]
        r1, r2 = rets(cl2), rets(sp2)
        pairs = [(a, b) for a, b in zip(r1, r2) if a is not None and b is not None and abs(a) < 1.5]
        if len(pairs) < 100: continue
        xa, xb = [p[0] for p in pairs], [p[1] for p in pairs]
        ma, mb = st.fmean(xa), st.fmean(xb)
        va = st.pvariance(xa, ma); vb = st.pvariance(xb, mb)
        cov = sum((a - ma) * (b - mb) for a, b in pairs) / len(pairs)
        first = next((x for x in cl2 if x), None); last = next((x for x in reversed(cl2) if x), None)
        peak, mdd = 0, 0
        for x in cl2:
            if not x: continue
            peak = max(peak, x); mdd = min(mdd, x / peak - 1)
        risk[s["t"]] = {"r1y": round((last / first - 1) * 100, 1) if first and last else None,
                        "vol": round(math.sqrt(va * 252) * 100, 1), "beta": round(cov / vb, 2) if vb else None,
                        "corr": round(cov / math.sqrt(va * vb), 2) if va and vb else None, "mdd": round(mdd * 100, 1)}
    vols = sorted(r["vol"] for r in risk.values())
    ctx = {"div": (load("dividends.json", {}) or {}).get("v", {}), "funds": (load("funds.json", {}) or {}).get("v", {}),
           "vol_lo": vols[len(vols) // 5] if vols else 0, "vol_mid": vols[len(vols) * 7 // 10] if vols else 999, "vol_hi": vols[len(vols) * 9 // 10] if vols else 999}
    def dy(s):
        d = ctx["div"].get(s["t"])
        if not d or not s["px"] or (s.get("ccy") and s["ccy"] != "USD"): return None
        y = d[0] / s["px"] * 100
        return y if 0 < y <= 20 else None
    ctx["yield"] = dy
    P_vol, P_r1y, P_beta = pct_rank([r["vol"] for r in risk.values()]), pct_rank([r["r1y"] for r in risk.values()]), pct_rank([r["beta"] for r in risk.values()])
    # ---------- percentiles within each sector ----------
    by_sec = {}
    for s in S: by_sec.setdefault(s["s"] or "Other", []).append(s)
    secp = {}
    for sec, L in by_sec.items():
        fsc = pct_rank([x["score"] for x in L])
        fm = pct_rank([x["f"][2][1] if x["f"] and x["f"][2] else None for x in L])
        fg = pct_rank([x["f"][1][1] if x["f"] and x["f"][1] else None for x in L])
        for x in L:
            secp[x["t"]] = [fsc(x["score"]), fm(x["f"][2][1] if x["f"] and x["f"][2] else None), fg(x["f"][1][1] if x["f"] and x["f"][1] else None), len(L)]
    # ---------- ETFs that hold each stock, and ETF overlap ----------
    EH = load("etf_holdings.json", {}) or {}
    E = (load("etfs.json", {}) or {}).get("v", {})
    show_src = {}
    for t, x in E.items(): show_src.setdefault(x["src"], t)          # SPY -> IVV is shown as SPY, IVV as IVV
    held = {}
    weights = {}
    for t, x in E.items():
        h = EH.get(x["src"]) or {}
        tot = sum(p for _, p in h.get("h", [])) or 1
        weights[t] = {s: p / tot for s, p in h.get("h", [])}
        for s, p in h.get("h", []): held.setdefault(s, []).append([t, round(p, 2)])
    for s in held: held[s] = sorted(held[s], key=lambda x: -x[1])[:10]
    overlap = {}
    tickers = sorted(weights)
    for i, a in enumerate(tickers):
        for b in tickers[i + 1:]:
            wa, wb = weights[a], weights[b]
            o = sum(min(w, wb[s]) for s, w in wa.items() if s in wb)
            if o >= 0.05: overlap.setdefault(a, []).append([b, round(o * 100)]); overlap.setdefault(b, []).append([a, round(o * 100)])
    for a in overlap: overlap[a] = sorted(overlap[a], key=lambda x: -x[1])[:6]
    # ---------- valuation: against the stock's industry, the whole market and itself a year ago ----------
    val = valuation(S, C, H.get("dates") or [])
    # ---------- per-stock output ----------
    v, counts = {}, {k: 0 for k, _, _ in STYLES}
    for s in S:
        r = risk.get(s["t"])
        sty = styles_for(s, r, ctx)
        for k in sty: counts[k] += 1
        v[s["t"]] = {"st": sty, "y": round(dy(s), 2) if dy(s) else None,
                     **({"r": [r["r1y"], r["vol"], r["beta"], r["corr"], r["mdd"], P_r1y(r["r1y"]), P_vol(r["vol"])]} if r else {}),
                     "sp": secp.get(s["t"]), **({"etf": held[s["t"]]} if s["t"] in held else {}),
                     **({"val": val[s["t"]]} if s["t"] in val else {})}
    # ---------- market statistics for the analysis page ----------
    for s in S: s["rating"] = label(s["score"])
    bins = {}
    for s in S: b = int(math.floor(s["score"] / 2) * 2); bins[b] = bins.get(b, 0) + 1
    order = ["Flagship", "Steady", "Sound", "Fair", "Choppy", "Rough"]
    def mix(L): return {k: sum(1 for x in L if x["rating"] == k) for k in order}
    sectors = sorted(([sec, len(L), round(st.median(x["score"] for x in L), 1), mix(L),
                       round(st.median([risk[x["t"]]["r1y"] for x in L if x["t"] in risk and risk[x["t"]]["r1y"] is not None] or [0]), 1),
                       round(st.median([risk[x["t"]]["vol"] for x in L if x["t"] in risk] or [0]), 1)] for sec, L in by_sec.items() if len(L) >= 10), key=lambda x: -x[2])
    sizes = [("Mega ($200B+)", 2e11, 1e99), ("Large ($10B to $200B)", 1e10, 2e11), ("Mid ($2B to $10B)", 2e9, 1e10), ("Small ($300M to $2B)", 3e8, 2e9), ("Micro (under $300M)", 0, 3e8)]
    size_rows = []
    for name, lo, hi in sizes:
        L = [x for x in S if lo <= (x["cap"] or 0) < hi]
        if L: size_rows.append([name, len(L), round(st.median(x["score"] for x in L), 1), mix(L)])
    by_rating = []
    for k in order:
        L = [risk[x["t"]] for x in S if x["rating"] == k and x["t"] in risk]
        if L: by_rating.append([k, len(L), round(st.median(r["r1y"] for r in L if r["r1y"] is not None), 1), round(st.median(r["vol"] for r in L), 1), round(st.median(r["mdd"] for r in L), 1), round(st.median(r["beta"] for r in L if r["beta"] is not None), 2)])
    def ranks(xs):
        o = sorted(range(len(xs)), key=lambda i: xs[i]); r = [0.0] * len(xs); i = 0
        while i < len(o):
            j = i
            while j + 1 < len(o) and xs[o[j + 1]] == xs[o[i]]: j += 1
            for k in range(i, j + 1): r[o[k]] = (i + j) / 2
            i = j + 1
        return r
    def corr(xs, ys):
        """Spearman rank correlation: robust to the few stocks that rose 1,000%."""
        p = [(a, b) for a, b in zip(xs, ys) if a is not None and b is not None]
        if len(p) < 30: return None
        ra, rb = ranks([a for a, _ in p]), ranks([b for _, b in p]); p = list(zip(ra, rb))
        ma, mb = st.fmean(a for a, _ in p), st.fmean(b for _, b in p)
        sa = math.sqrt(sum((a - ma) ** 2 for a, _ in p)); sb = math.sqrt(sum((b - mb) ** 2 for _, b in p))
        return round(sum((a - ma) * (b - mb) for a, b in p) / (sa * sb), 2) if sa and sb else None
    RS = [x for x in S if x["t"] in risk]
    g = lambda x, i: None if not x["f"] or not x["f"][i] else x["f"][i][0]
    rel = {"score_vs_r1y": corr([x["score"] for x in RS], [risk[x["t"]]["r1y"] for x in RS]),
           "score_vs_vol": corr([x["score"] for x in RS], [risk[x["t"]]["vol"] for x in RS]),
           "company_pts_vs_r1y": corr([sum(p[0] for p in x["f"] if p) if x["f"] else None for x in RS], [risk[x["t"]]["r1y"] for x in RS]),
           "chart_pts_vs_r1y": corr([(x["passed"] - 7) if x["passed"] is not None else None for x in RS], [risk[x["t"]]["r1y"] for x in RS]),
           "checks": [[name, corr([g(x, i) for x in RS], [risk[x["t"]]["r1y"] for x in RS]), corr([g(x, i) for x in RS], [risk[x["t"]]["vol"] for x in RS])]
                      for i, name in enumerate(["Earnings growth", "Sales growth", "Profitability", "Cash generation", "Balance sheet", "Valuation", "Share count"])]}
    out = {"asOf": D.get("asOf"), "fields": ["st: styles", "y: dividend yield %", "r: [1y return %, volatility %, beta, correlation to SPY, max drawdown %, return percentile, volatility percentile]",
                                             "sp: [score, margin, growth percentile within sector, stocks in sector]", "etf: [[ETF, weight %]]"],
           "styles": [[k, n, d, counts[k]] for k, n, d in STYLES], "v": v, "overlap": overlap,
           "market": {"n": len(S), "with_risk": len(risk), "bins": sorted(bins.items()), "sectors": sectors, "sizes": size_rows, "by_rating": by_rating, "rel": rel,
                      "median_vol": round(st.median(vols), 1) if vols else None,
                      # the S&P 500's (SPY) volatility over the same year: the app's portfolio X-ray needs it
                      "spy_vol": round(math.sqrt(st.pvariance([x for x in rs if x is not None]) * 252) * 100, 1) if sum(1 for x in rs if x is not None) > 100 else None}}
    with open(os.path.join(SITE, "stats.json"), "w") as f: json.dump(out, f, separators=(",", ":"))
    write_screen_facts(S, v, label)
    print(f"stats: {len(risk)} stocks with a year of prices; styles " + ", ".join(f"{k} {counts[k]}" for k, _, _ in STYLES), flush=True)

if __name__ == "__main__":
    main()
