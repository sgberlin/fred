#!/usr/bin/env python3
"""
Keel price refresh: runs every 15 minutes while the market is open (and after the morning build).

Reads fundamentals.json (made each morning by build_scores.py), pulls every stock's live price
20 at a time from Nasdaq's public quote service, re-scores the price-based checks (valuation
and the chart checks), re-ranks everything, rebuilds the market strip and writes:
  scores.json : everything the page needs at load
  live.json   : just what moves (price, % change, score, rank), small enough to poll every minute

Usage: python refresh_prices.py SITE_DIR [FUNDAMENTALS_PATH_OR_URL]
"""
import bisect, datetime as dt, json, os, sys, time, urllib.request
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
NQ = {"User-Agent": "Mozilla/5.0", "Accept": "application/json",
      "Origin": "https://www.nasdaq.com", "Referer": "https://www.nasdaq.com/"}

def fetch_json(url, headers=None, timeout=60):
    req = urllib.request.Request(url, headers=headers or NQ)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())

def num(s):
    try:
        return float(str(s).replace("$", "").replace(",", "").replace("%", "").replace("+", ""))
    except ValueError:
        return None

def screener():
    d = fetch_json("https://api.nasdaq.com/api/screener/stocks?tableonly=true&download=true")
    out = {}
    for r in ((d or {}).get("data") or {}).get("rows") or []:
        px = num(r.get("lastsale"))
        if px:
            out[r["symbol"].replace("/", "-").strip()] = {
                "px": px, "chg": num(r.get("pctchange")) or 0.0, "vol": num(r.get("volume")) or 0,
                "cap": num(r.get("marketCap")) or 0, "sec": r.get("sector") or "", "ind": r.get("industry") or ""}
    return out

def session_close(px, net, prev, chg):
    """After 4 pm Nasdaq quotes the latest after-hours trade, with its change from today's close. Keel shows
    the regular session instead: today's close (price minus that change) and its change from the previous
    close. After-hours prints can be thin and wild (one showed a +21% jump that never happened)."""
    if px is None or net is None:
        return px, chg
    close = round(px - net, 4)
    prev = num(prev) if prev not in (None, "") else None
    if close <= 0:
        return px, chg
    return close, (round((close / prev - 1) * 100, 2) if prev else chg)

def live_quotes(tickers, workers=4, log=None):
    """Live price, % change, today's volume and previous close, 20 stocks per request (Nasdaq's limit)."""
    import concurrent.futures as cf, urllib.parse, time
    batches = [tickers[i:i + 20] for i in range(0, len(tickers), 20)]
    def one(batch):
        qs = "&".join("symbol=" + urllib.parse.quote(t.replace("-", "/").lower() + "|stocks") for t in batch)
        for k in range(3):
            try:
                d = fetch_json("https://api.nasdaq.com/api/quote/watchlist?" + qs, timeout=30)
                out = {}
                for q in d.get("data") or []:
                    px, chg = num(q.get("lastSalePrice")), num(q.get("percentageChange")) or 0.0
                    if q.get("marketStatus") == "After Hours":
                        px, chg = session_close(px, num(q.get("netChange")), q.get("previousClosePrice"), chg)
                    if px:
                        out[q["symbol"].replace(".", "-").replace("/", "-")] = {
                            "px": px, "chg": chg,
                            "vol": num(q.get("volume")) or 0, "prev": q.get("previousClosePrice")}
                return out
            except Exception:
                time.sleep(1 + k)
        return {}
    res, t0 = {}, time.time()
    with cf.ThreadPoolExecutor(workers) as ex:
        for part in ex.map(one, batches):
            res.update(part)
    if log:
        log(f"  live quotes for {len(res)} of {len(tickers)} stocks in {time.time() - t0:.0f}s")
    return res

def market_info():
    """Today's session times from Nasdaq, as minutes after midnight New York time."""
    try:
        m = fetch_json("https://api.nasdaq.com/api/market-info")["data"]
    except Exception:
        return None
    def at(s):
        t = dt.datetime.strptime(s.replace(" ET", ""), "%b %d, %Y %I:%M %p")
        return t.hour * 60 + t.minute
    try:
        return {
            "date": m["trade_Date"][:10],
            "business": bool(m.get("isBusinessDay")),
            "pre": [at(m["preMarketOpeningTime"]), at(m["preMarketClosingTime"])],
            "reg": [at(m["marketOpeningTime"]), at(m["marketClosingTime"])],
            "post": [at(m["afterHoursMarketOpeningTime"]), at(m["afterHoursMarketClosingTime"])],
            "next": dt.datetime.strptime(m["nextTradeDate"], "%b %d, %Y").date().isoformat(),
            "prev": dt.datetime.strptime(m["previousTradeDate"], "%b %d, %Y").date().isoformat(),
        }
    except (KeyError, ValueError):
        return None

def valuation(px, eps, cap=None, ni=None, fx=1.0):
    """P/E from price and EPS; without EPS (several share classes, foreign filers), from market cap
    and net income converted to dollars. None when neither is possible."""
    if not px:
        return None
    if eps is None:
        if not (cap and ni is not None and fx):
            return None
        if ni <= 0:
            return [-2, None]
        pe = cap / (ni * fx)
    elif eps <= 0:
        return [-2, None]
    else:
        pe = px / eps
    return [3 if pe <= 15 else 2 if pe <= 25 else 1 if pe <= 35 else 0 if pe <= 60 else -2, round(pe, 1)]

def quote(sym, assetclass):
    try:
        data = fetch_json(f"https://api.nasdaq.com/api/quote/{sym}/info?assetclass={assetclass}")["data"]
        d, s2 = data["primaryData"], data.get("secondaryData") or {}
        # after hours the primary quote is the latest extended-hours trade; today's close is the secondary one
        now = dt.datetime.now(ET)
        if s2.get("lastSalePrice") and (s2.get("lastTradeTimestamp") or "").startswith(f"Closed at {now:%b} {now.day}, {now.year}"):
            d = s2
        px, chg, net = num(d["lastSalePrice"]), num(d["percentageChange"]), num(d.get("netChange"))
        # Right at the open Nasdaq can send an empty percent change: work it out from the net change,
        # and never report a missing change as 0.00%.
        if chg is None and px and net is not None and px != net:
            chg = round(net / (px - net) * 100, 2)
        return {"px": px, "chg": chg}
    except Exception:
        return None

# A-F grades: Value, Growth, Profitability, Financial health, Momentum (fixed, published cutoffs)
def grade(v, cuts):
    if v is None:
        return "-"
    for g, c in zip("ABCD", cuts):
        if v >= c:
            return g
    return "F"

def grades(f, passed):
    pts = lambda *ix: None if all(f[i] is None for i in ix) else sum(f[i][0] for i in ix if f[i])
    return (grade(pts(5), (3, 2, 1, 0)) + grade(pts(0, 1), (6, 4, 2, 0)) + grade(pts(2, 3), (5, 3, 1, 0))
            + grade(pts(4, 6), (5, 3, 1, -1)) + grade(passed, (12, 10, 7, 5)))

# Keel ratings, by where a score falls among all stocks that day (top share); the rest are "Rough"
LABELS = [("Flagship", 0.02), ("Steady", 0.10), ("Sound", 0.35), ("Fair", 0.65), ("Choppy", 0.85)]

def label_of(score, cut):
    for lab, mn in cut:
        if score >= mn:
            return lab
    return "Rough"

def latest_filings(cik2t, ua):
    """Today's 10-K, 10-Q and 8-K filings for scored companies, from the SEC's live feed."""
    import re
    out = []
    for form in ("10-K", "10-Q", "8-K"):
        try:
            req = urllib.request.Request(
                f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type={form}&company=&dateb=&owner=include&count=100&output=atom",
                headers={"User-Agent": ua})
            with urllib.request.urlopen(req, timeout=30) as r:
                xml = r.read().decode("utf-8", "replace")
        except Exception:
            continue
        for e in re.findall(r"<entry>(.*?)</entry>", xml, re.S):
            title = re.search(r"<title>(.*?)</title>", e, re.S)
            link = re.search(r'<link[^>]*href="(.*?)"', e)
            upd = re.search(r"<updated>(.*?)</updated>", e)
            m = re.search(r"\((\d{6,10})\)", title.group(1) if title else "")
            items = re.findall(r"Item (\d\.\d\d)", e)
            if m and int(m.group(1)) in cik2t and link:
                f = title.group(1).split(" - ")[0].strip()
                if f.split("/")[0] != form:
                    continue
                out.append([cik2t[int(m.group(1))], f, (upd.group(1) if upd else "")[:19], link.group(1).replace("&amp;", "&"), items[:3]])
    seen, uniq = set(), []
    for x in sorted(out, key=lambda x: x[2], reverse=True):
        if (x[0], x[1]) not in seen:
            seen.add((x[0], x[1])); uniq.append(x)
    return uniq[:60]

def short_industry(s):
    s = (s or "").split(":")[-1].strip()
    return s[:1].upper() + s[1:] if s else ""

def main(site, fund_src=None):
    import technicals as T
    fund_src = fund_src or os.path.join(site, "fundamentals.json")
    if fund_src.startswith("http"):
        F = fetch_json(fund_src, headers={"User-Agent": "Keel refresh"})
    else:
        with open(fund_src) as fh:
            F = json.load(fh)

    prices = screener()   # market cap, sector, industry; its prices are the last session's
    if len(prices) < 1000:
        sys.exit(f"Nasdaq returned only {len(prices)} prices: keeping the last published scores.")
    market = market_info()
    live = live_quotes([r[0] for r in F["rows"]], log=lambda m: print(m, flush=True))
    for t, q in live.items():
        p = prices.get(t)
        if p:
            if p["px"]:
                p["cap"] = p["cap"] * q["px"] / p["px"]
            p.update(px=q["px"], chg=q["chg"], vol=q["vol"], live=True)
    if len(live) < len(F["rows"]) * 0.5:
        print("  warning: live quotes unavailable for most stocks; using the last session's prices", flush=True)
    now = dt.datetime.now(ET).replace(microsecond=0)
    spy, comp = quote("SPY", "etf"), quote("COMP", "index")
    tech, spyb = F.get("tech", {}), F.get("spy") or {}
    import insiders as INS, track as TRK
    ins_all = TRK.load(os.path.join(site, "insiders.json"), {"days": [], "buys": []})
    ins = INS.summary(ins_all, {r[0] for r in F["rows"]}, now.date())
    spy_ratio = (spy["px"] / spyb["c126"]) if spy and spy.get("px") and spyb.get("c126") else None
    # share of the trading day gone by, to judge volume "on pace" for the day
    mins = now.hour * 60 + now.minute
    frac = min(1.0, max(0.1, (mins - 570) / 390)) if market and market.get("business") and mins < 960 else 1.0

    # returns over a week, a month and the year so far, from the stored daily closes
    try:
        with open(os.path.join(site, "history.json")) as fh:
            HH = json.load(fh)
        hd = HH["dates"]; y0 = max((i for i, d in enumerate(hd) if d < f"{now.year}-01-01"), default=None)
    except (OSError, ValueError, KeyError):
        HH, hd, y0 = {"c": {}}, [], None
    def period(t, px):
        c = HH["c"].get(t) or []
        if not px or len(c) < 6: return None, None, None
        pick = lambda i: c[i] if -len(c) <= i < len(c) and c[i] else None
        r = lambda base: round((px / base - 1) * 100, 2) if base else None
        return r(pick(-5)), r(pick(-21)), r(pick(y0) if y0 is not None and y0 < len(c) else None)

    rows = []
    pctx = {}   # what prox.py needs to re-score a stock at another price
    fxr = F.get("fx", {})
    for row in F["rows"]:
        t, name, sec, fy, f, eps, px0, cap0 = row[:8]
        ni, ccy = (row[8], row[10]) if len(row) > 10 else (None, "USD")
        p = prices.get(t)
        px, chg, cap = (p["px"], p["chg"], p["cap"]) if p else (px0, 0.0, cap0)
        f = list(f)
        f[5] = valuation(px, eps, cap, ni, 1.0 if ccy == "USD" else fxr.get(ccy))
        b = tech.get(t)
        bits, passed, r6 = T.checks(b, px, spy_ratio)
        mom = (passed - 7) if passed is not None else 0
        total = sum(x[0] for x in f if x) + mom
        pctx[t] = (b, eps, cap, ni, 1.0 if ccy == "USD" else fxr.get(ccy))
        volx = round((p["vol"] / frac) / (b["av"] * 1000), 1) if p and p.get("live") and b and b.get("av") else None
        rows.append({"cik": row[9] if len(row) > 9 else None, "ccy": ccy, "ins": ins.get(t),
                     "t": t, "n": name, "s": (p or {}).get("sec") or sec, "i": short_industry((p or {}).get("ind")),
                     "cap": round(cap), "px": px, "chg": round(chg, 2), "fy": fy, "f": f, "score": total,
                     "bits": bits, "passed": passed, "r6": r6, "rsi": b and b.get("rsi"), "volx": volx,
                     "hi": b and max(b["hi"], px), "lo": b and min(b["lo"], px), "g": grades(f, passed),
                     "e": F.get("earnings", {}).get(t), "per": period(t, px)})

    # overall rank, label cutoffs, industry rank
    scores = sorted(r["score"] for r in rows)
    n = len(scores)
    for r in rows:
        r["under"] = bisect.bisect_left(scores, r["score"])
    cut = [[lab, scores[max(0, min(n - 1, int(n * (1 - share))))]] for lab, share in LABELS]
    try:   # how close each stock is to its next rating (prox.py)
        import prox
        prox.write(site, now.isoformat(timespec="seconds"), prox.compute(rows, pctx, cut, "Rough", T, valuation, spy_ratio))
    except Exception as ex:
        print("rating distances skipped:", ex, flush=True)
    by_ind = {}
    for r in rows:
        by_ind.setdefault(r["i"] or r["s"] or "Other", []).append(r)
    for grp in by_ind.values():
        grp.sort(key=lambda r: -r["score"])
        for k, r in enumerate(grp):
            r["ir"] = [1 + sum(1 for x in grp if x["score"] > r["score"]), len(grp)]
    rows.sort(key=lambda r: (-r["score"], -r["cap"]))

    # market health, from every scored stock plus the S&P 500 fund (SPY) and Nasdaq Composite
    with_b = [r for r in rows if r["passed"] is not None]
    pct = lambda bit: round(100 * sum(1 for r in with_b if r["bits"] >> bit & 1) / max(1, len(with_b)))
    adv = sum(1 for r in rows if r["chg"] > 0); dec = sum(1 for r in rows if r["chg"] < 0)
    highs = sum(1 for r in rows if r["hi"] and r["px"] >= r["hi"] * 0.999 and r["chg"] > 0)
    lows = sum(1 for r in rows if r["lo"] and r["px"] <= r["lo"] * 1.001 and r["chg"] < 0)
    spy_up200 = bool(spy and spyb.get("ma200") and spy["px"] > spyb["ma200"])
    a50 = pct(1)
    mood = "Healthy" if spy_up200 and a50 >= 55 else "Weak" if (not spy_up200 and a50 < 45) else "Mixed"
    wk0 = now.date() - dt.timedelta(days=now.weekday()); wk1 = wk0 + dt.timedelta(days=4)
    this_week = sorted([r for r in rows if r["e"] and wk0.isoformat() <= r["e"][0] <= wk1.isoformat()], key=lambda r: -r["cap"])
    health = {
        "mood": mood,
        "spy": spy and {**spy, "above200": spy_up200}, "comp": comp,
        "adv": adv, "dec": dec, "highs": highs, "lows": lows,
        "above": [pct(0), a50, pct(2)], "unusual": sum(1 for r in rows if (r["volx"] or 0) >= 2),
        "earningsWeek": [len(this_week), [r["t"] for r in this_week[:6]]],
    }

    # ---------- what changed today ----------
    SH = TRK.load(os.path.join(site, "scorehist.json"), {})
    base_i = -2 if len(SH.get("dates") or []) >= 2 else -1
    up, down, moves = [], [], []
    PH = TRK.load(os.path.join(site, "parthist.json"), {})
    base_parts = (PH.get("v") or {}).get((SH.get("dates") or [None])[base_i] if SH.get("dates") else None) or {}
    if SH.get("s"):
        for r in rows:
            hist = SH["s"].get(r["t"])
            old = hist[base_i] if hist and len(hist) >= abs(base_i) else None
            if old is None:
                continue
            a, b = label_of(old, cut), label_of(r["score"], cut)
            order = [l for l, _ in LABELS] + ["Rough"]
            if a != b:
                why = TRK.reasons(base_parts.get(r["t"]), [[x[0] if x else None for x in (r["f"] or [])], r["bits"], r.get("fy")], T.CHECKS)
                (up if order.index(b) < order.index(a) else down).append([r["t"], a, b, old, r["score"], why])
            if r["score"] != old:
                moves.append([r["t"], old, r["score"]])
    key = lambda x: -next(rr["cap"] for rr in rows if rr["t"] == x[0])
    up.sort(key=key); down.sort(key=key)
    moves.sort(key=lambda x: -abs(x[2] - x[1]))
    top_tiers = {l for l, _ in LABELS[:2]}
    highs_top = [r["t"] for r in sorted(rows, key=lambda r: -r["cap"])
                 if r["hi"] and r["px"] >= r["hi"] * 0.999 and label_of(r["score"], cut) in top_tiers][:12]
    cik2t = {r["cik"]: r["t"] for r in rows if r["cik"]}
    fil = latest_filings(cik2t, (os.environ.get("SEC_USER_AGENT") or "Keel stock scanner contact@example.com"))
    recent = [b for b in ins_all.get("buys", []) if b[1] >= (now.date() - dt.timedelta(days=7)).isoformat()]
    agg = {}
    for b in recent:
        t, d, nm, title, sh, px = b[:6]
        a = agg.setdefault(t, {"t": t, "n": 0, "usd": 0, "who": set(), "last": d})
        a["usd"] += sh * px; a["who"].add(f"{nm} ({title})"); a["last"] = max(a["last"], d)
    ins_week = sorted(({"t": a["t"], "usd": round(a["usd"]), "who": sorted(a["who"])[:4], "n": len(a["who"]), "last": a["last"]}
                       for a in agg.values()), key=lambda x: -x["usd"])[:25]
    day0, day1 = now.date().isoformat(), (now.date() + dt.timedelta(days=1 if now.weekday() < 4 else 3)).isoformat()
    soon = [[r["t"], r["e"][0], r["e"][1]] for r in sorted(rows, key=lambda r: -r["cap"]) if r["e"] and r["e"][0] in (day0, day1)][:30]
    today = {"asOf": now.isoformat(), "since": (SH.get("dates") or [None])[base_i] if SH.get("dates") else None,
             "up": up[:40], "down": down[:40], "moves": moves[:20], "highs": highs_top, "filings": fil,
             "insiders": ins_week, "earnings": soon}
    with open(os.path.join(site, "today.json.tmp"), "w") as fh:
        json.dump(today, fh, separators=(",", ":"))
    os.replace(os.path.join(site, "today.json.tmp"), os.path.join(site, "today.json"))

    head = {"asOf": now.isoformat(), "livePrices": len(live), "fundamentalsAsOf": F["asOf"], "count": n, "market": market,
            "refreshMinutes": 15, "labels": cut, "health": health, "checks": T.CHECKS}
    cols = ["t", "n", "s", "i", "cap", "px", "chg", "fy", "f", "score", "under", "ir", "bits", "passed",
            "r6", "rsi", "volx", "hi", "lo", "g", "e", "ins", "ccy", "per"]
    full = dict(head, fields=cols, rows=[[r[c] for c in cols] for r in rows])
    lcols = ["t", "px", "chg", "score", "under", "ir", "bits", "passed", "r6", "volx", "g"]
    live = dict(head, fields=lcols + ["pe"], r=[[r[c] for c in lcols] + [r["f"][5]] for r in rows])
    for name, obj in (("scores.json", full), ("live.json", live)):
        tmp = os.path.join(site, name + ".tmp")
        with open(tmp, "w") as fh:
            json.dump(obj, fh, separators=(",", ":"))
        os.replace(tmp, os.path.join(site, name))  # never leave a half-written file
    # economy signals change at most a few times a day: rebuild them when the copy is over 3 hours old
    ep = os.path.join(site, "economy.json")
    if os.environ.get("FRED_API_KEY") and (not os.path.exists(ep) or time.time() - os.path.getmtime(ep) > 3 * 3600):
        import economy
        ec = economy.build(os.environ["FRED_API_KEY"], log=lambda m: print(m, flush=True))
        if ec:
            with open(ep, "w") as fh:
                json.dump(ec, fh, separators=(",", ":"))
    print(f"Refreshed {n} stocks at {now:%H:%M} ET; market {mood.lower()}; "
          f"{sum(1 for r in rows if r['passed'] is not None)} with chart checks", flush=True)

if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    main(sys.argv[1] if len(sys.argv) > 1 else "site", sys.argv[2] if len(sys.argv) > 2 else None)
