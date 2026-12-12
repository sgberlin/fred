"""
Keel finance lenses: published finance models applied to every stock with today's interest rates. Not part of the
Keel Score; summaries free, numbers for Pro (site/lenses.json is read by the API; it is not served directly).

C1 What the price assumes (reverse discounted cash flow; Rappaport & Mauboussin, "Expectations Investing", 2001)
   Today's market value = the present value of free cash flow growing at g for 10 years, then at 2.5% a year for good.
   Keel solves for g. Discount rate r = the 10-year Treasury yield + beta x 5% (the equity risk premium), with beta
   from a year of daily returns against the S&P 500, held between 0.5 and 2. Starting cash flow = last fiscal year's
   free cash flow (operating cash flow minus capital spending, SEC filings). Compared with the company's sales growth
   (more than 8 points above it: "demanding"; more than 8 below: "modest"); analysts' expected earnings growth for
   the current fiscal year is shown alongside.
C2 Interest-rate sensitivity (implied equity duration; Dechow, Sloan & Soliman, 2004)
   The cash-flow-weighted average time of those same cash flows: like a bond's duration, it says how much the value
   moves when rates move. Value change for a 1-point rise in rates ~ -duration / (1 + r).

  python lenses.py site   -> site/lenses.json {"asOf", "m": {rf, erp, gT, rfDate}, "v": {T: {...}}}
"""
import datetime as dt, json, os, sys

ERP, GT, YEARS = 5.0, 2.5, 10

def load(site, f):
    try: return json.load(open(os.path.join(site, f)))
    except Exception: return None

def value(fcf0, g, r):
    """Present value and duration of fcf0 growing at g for YEARS, then at GT forever (rates as fractions)."""
    pv = dur = 0.0; cf = fcf0
    for t in range(1, YEARS + 1):
        cf *= 1 + g; d = cf / (1 + r) ** t
        pv += d; dur += t * d
    tv = cf * (1 + GT / 100) / (r - GT / 100) / (1 + r) ** YEARS
    dur += (YEARS + (1 + r) / (r - GT / 100)) * tv
    pv += tv
    return pv, dur / pv

def implied_growth(cap, fcf0, r):
    lo, hi = -0.30, 0.60
    if value(fcf0, lo, r)[0] > cap: return lo, True
    if value(fcf0, hi, r)[0] < cap: return hi, True
    for _ in range(60):
        mid = (lo + hi) / 2
        if value(fcf0, mid, r)[0] < cap: lo = mid
        else: hi = mid
    return (lo + hi) / 2, False

def main(site):
    S, ST, O, M, F = (load(site, f) for f in ("scores.json", "stats.json", "outlook.json", "macro.json", "fundamentals.json"))
    if not (S and ST and M and (M.get("s") or {}).get("DGS10")):
        print("lenses: missing inputs, skipped", flush=True); return
    rf_date, rf = M["s"]["DGS10"][-1]
    ix = {k: i for i, k in enumerate(S["fields"])}
    eps_ly = {row[0]: row[5] for row in (F or {}).get("rows", []) if len(row) > 5}
    out = {}
    for row in S["rows"]:
        t, cap, f = row[ix["t"]], row[ix["cap"]], row[ix["f"]]
        st = (ST.get("v") or {}).get(t) or {}
        fy = (st.get("val") or {}).get("fy")            # free-cash-flow yield, % (US-dollar reporters)
        beta = (st.get("r") or [None, None, None])[2]
        if not cap or fy is None or fy <= 0 or beta is None: continue
        b = min(2.0, max(0.5, beta))
        r = (rf + b * ERP) / 100
        fcf0 = fy / 100 * cap
        g, edge = implied_growth(cap, fcf0, r)
        _, dur = value(fcf0, g, r)
        sales = f[1][1] if f and f[1] else None
        rec = ((O or {}).get("v") or {}).get(t) or {}
        e0 = eps_ly.get(t); y = (rec.get("y") or [None])[0]
        exp = round((y / e0 - 1) * 100, 1) if y is not None and e0 and e0 > 0 else None
        anchor = sales   # the business's own growth; one year's earnings growth swings too much to anchor on
        gap = None if anchor is None else round(g * 100 - anchor, 1)
        label = None if gap is None else "demanding" if gap > 8 else "modest" if gap < -8 else "in line"
        sens = dur / (1 + r)
        out[t] = {"g": round(g * 100, 1), "edge": edge, "r": round(r * 100, 2), "beta": round(b, 2), "fy": fy,
                  "sales": sales, "exp": exp, "gap": gap, "x": label,
                  "dur": round(dur, 1), "rate": round(sens, 1), "rl": "high" if sens > 19 else "low" if sens < 13 else "medium"}
    with open(os.path.join(site, "lenses.json"), "w") as fh:
        json.dump({"asOf": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                   "m": {"rf": rf, "rfDate": rf_date, "erp": ERP, "gT": GT, "years": YEARS}, "v": out}, fh, separators=(",", ":"))
    print(f"lenses: {len(out)} stocks (10-year Treasury {rf}% on {rf_date})", flush=True)

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "site")
