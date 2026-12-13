"""ETFs scored from what they hold. Free data only:

  - Holdings: each fund's latest public SEC Form N-PORT filing (funds file monthly; the last month of each
    quarter is made public about 60 days later). Found through EDGAR full-text search by the fund's series ID,
    from the SEC's list of fund tickers (company_tickers_mf.json). SPY and DIA are unit trusts that don't file
    N-PORT, so SPY uses IVV's holdings (same index) and DIA isn't covered.
  - Holdings are matched to Keel tickers by the ticker in the filing when there is one, otherwise by company
    name confirmed by price (value / shares must match the stock's close on the filing date, allowing splits).
  - Prices: Nasdaq's public quote API, every run.

The ETF's Keel Score is the holdings-weighted average Keel Score of the stocks Keel rates, with the share of the
fund that is covered. Holdings refresh weekly (they change slowly); scores and prices refresh with every run.

  python etfs.py site          writes site/etfs.json (public) and site/etf_holdings.json (kept between runs)
"""
import html, json, os, re, sys, time, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

SITE = sys.argv[1] if len(sys.argv) > 1 else "site"
UA = {"User-Agent": os.environ.get("SEC_USER_AGENT") or "Keel stock ratings info@keelratings.com"}
REFRESH_DAYS = 6
NAMES = {"SPY": "SPDR S&P 500 ETF Trust"}   # funds shown with another fund's holdings keep their own name

# (ticker shown, ticker whose filing holds the holdings, short description)
ETFS = [
    ("SPY", "IVV", "S&P 500"), ("IVV", "IVV", "S&P 500"), ("VOO", "VOO", "S&P 500"), ("SPLG", "SPLG", "S&P 500"), ("RSP", "RSP", "S&P 500, equal weight"),
    ("VTI", "VTI", "Total US market"), ("SCHX", "SCHX", "US large caps"), ("QQQ", "QQQ", "Nasdaq-100"), ("QQQM", "QQQM", "Nasdaq-100"),
    ("IWM", "IWM", "Russell 2000 small caps"), ("IJH", "IJH", "S&P 400 mid caps"), ("IJR", "IJR", "S&P 600 small caps"), ("VB", "VB", "US small caps"), ("VO", "VO", "US mid caps"),
    ("VUG", "VUG", "US large-cap growth"), ("SCHG", "SCHG", "US large-cap growth"), ("IWF", "IWF", "Russell 1000 growth"), ("VTV", "VTV", "US large-cap value"), ("IWD", "IWD", "Russell 1000 value"), ("VBR", "VBR", "US small-cap value"),
    ("SCHD", "SCHD", "Dividend payers"), ("VIG", "VIG", "Dividend growers"), ("VYM", "VYM", "High dividend yield"), ("DGRO", "DGRO", "Dividend growth"), ("NOBL", "NOBL", "S&P 500 Dividend Aristocrats"), ("JEPI", "JEPI", "Equity income"),
    ("MTUM", "MTUM", "Momentum factor"), ("QUAL", "QUAL", "Quality factor"), ("USMV", "USMV", "Minimum volatility"), ("COWZ", "COWZ", "Free cash flow yield"),
    ("XLK", "XLK", "Technology sector"), ("VGT", "VGT", "Technology sector"), ("XLF", "XLF", "Financials sector"), ("XLV", "XLV", "Health care sector"), ("XLE", "XLE", "Energy sector"),
    ("XLY", "XLY", "Consumer discretionary"), ("XLP", "XLP", "Consumer staples"), ("XLI", "XLI", "Industrials sector"), ("XLU", "XLU", "Utilities sector"), ("XLB", "XLB", "Materials sector"),
    ("XLRE", "XLRE", "Real estate sector"), ("XLC", "XLC", "Communication services"), ("SMH", "SMH", "Semiconductors"), ("SOXX", "SOXX", "Semiconductors"),
    ("IBB", "IBB", "Biotechnology"), ("XBI", "XBI", "Biotechnology, equal weight"), ("KRE", "KRE", "Regional banks"), ("ITA", "ITA", "Aerospace and defense"), ("ARKK", "ARKK", "Disruptive innovation (active)"),
]

def get(url, timeout=60, tries=3):
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as ex:
            if k == tries - 1: raise
            time.sleep(1.5 * (k + 1))

def load(name, default=None):
    try:
        with open(os.path.join(SITE, name)) as f: return json.load(f)
    except Exception: return default

def latest_nport(cik, series):
    since = (datetime.now(timezone.utc) - timedelta(days=240)).strftime("%Y-%m-%d")
    q = urllib.parse.urlencode({"q": series, "forms": "NPORT-P", "dateRange": "custom", "startdt": since,
                                "enddt": datetime.now(timezone.utc).strftime("%Y-%m-%d")})
    hits = json.loads(get("https://efts.sec.gov/LATEST/search-index?" + q))["hits"]["hits"]
    hits = [h for h in hits if h["_source"].get("form") == "NPORT-P"]
    if not hits: return None
    h = max(hits, key=lambda h: (h["_source"].get("period_ending") or "", h["_source"].get("file_date") or ""))
    adsh = h["_id"].split(":")[0]
    return {"adsh": adsh, "period": h["_source"].get("period_ending"), "filed": h["_source"].get("file_date"),
            "url": f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{adsh.replace('-', '')}/primary_doc.xml"}

TAG = lambda name: re.compile(rf"<{name}>(.*?)</{name}>", re.S)
T_BLOCK, T_NAME, T_BAL, T_VAL, T_PCT, T_CAT = TAG("invstOrSec"), TAG("name"), TAG("balance"), TAG("valUSD"), TAG("pctVal"), TAG("assetCat")
T_TICK = re.compile(r'<ticker value="([^"]+)"')

def parse(xml):
    out = []
    for b in T_BLOCK.findall(xml):
        cat = (T_CAT.search(b) or [None, ""])[1] if T_CAT.search(b) else ""
        try:
            pct = float(T_PCT.search(b).group(1)); bal = float(T_BAL.search(b).group(1)); val = float(T_VAL.search(b).group(1))
        except Exception:
            continue
        tk = T_TICK.search(b)
        out.append({"name": html.unescape(T_NAME.search(b).group(1) if T_NAME.search(b) else "").strip(), "pct": pct, "bal": bal, "val": val,
                    "eq": cat in ("EC", "EP"), "tk": tk.group(1).upper().replace(".", "-").replace("/", "-") if tk else None})
    m = re.search(r"<seriesName>(.*?)</seriesName>", xml)
    return out, (html.unescape(m.group(1)).strip() if m else "")

def matcher(stocks, H, period):
    """Name -> ticker index, using funds.py's name keys, confirmed by the price on the filing date."""
    import funds as F
    dates = H.get("dates") or []
    qi = max((i for i, d in enumerate(dates) if d <= period), default=None)
    close = {t: c[qi] for t, c in (H.get("c") or {}).items() if qi is not None and qi < len(c) and c[qi]}
    idx = [dict() for _ in range(4)]
    for t, s in sorted(stocks.items(), key=lambda kv: kv[1]["cap"] or 0):     # bigger companies win name clashes
        for i, k in enumerate(F.keys(s["name"])):
            if k: idx[i][k] = t
    def match(h):
        if h["tk"] and h["tk"] in stocks: return h["tk"]
        implied = h["val"] / h["bal"] if h["bal"] else None
        for i, k in enumerate(F.keys(h["name"])):
            t = idx[i].get(k) if k else None
            if not t: continue
            px = close.get(t)
            if implied and px and F.factor(implied, px): return t
            if not px and i <= 1: return t
        return None
    return match

def refresh_holdings(stocks, H, log):
    mf = json.loads(get("https://www.sec.gov/files/company_tickers_mf.json"))
    by_sym = {r[3]: r for r in mf["data"]}
    keep = load("etf_holdings.json", {}) or {}
    done = {}
    for src in sorted({s for _, s, _ in ETFS}):
        r = by_sym.get(src)
        if not r: log(f"  {src}: not in the SEC fund list"); continue
        try:
            f = latest_nport(r[0], r[1])
            if not f: log(f"  {src}: no N-PORT filing found"); continue
            if keep.get(src, {}).get("adsh") == f["adsh"] and "u" in keep[src]: done[src] = keep[src]; continue
            hold, sname = parse(get(f["url"], timeout=120).decode("utf-8", "replace"))
            match = matcher(stocks, H, f["period"] or "")
            agg, eqw, unmatched = {}, 0.0, []
            for h in hold:
                if not h["eq"] or h["pct"] <= 0: continue
                eqw += h["pct"]; t = match(h)
                if t: agg[t] = agg.get(t, 0) + h["pct"]
                else: unmatched.append([h["name"], h["tk"], round(h["pct"], 4), h["val"], h["bal"]])
            done[src] = {"adsh": f["adsh"], "period": f["period"], "filed": f["filed"], "series": sname, "n": len(hold),
                         "eq": round(eqw, 3), "other": round(100 - sum(h["pct"] for h in hold if h["eq"]), 3),
                         "h": sorted(([t, round(p, 4)] for t, p in agg.items()), key=lambda x: -x[1]),
                         # stocks Keel didn't score at the time: retried every run (see rematch)
                         "u": sorted(unmatched, key=lambda x: -x[2])}
            log(f"  {src}: {len(hold)} holdings, {len(agg)} matched, {sum(agg.values()):.1f}% of assets, period {f['period']}")
            time.sleep(0.25)
        except Exception as ex:
            log(f"  {src}: skipped ({ex})")
            if src in keep: done[src] = keep[src]
    return done

def rematch(hold, stocks, log):
    """Retry each fund's unmatched holdings against today's scored stocks. A company Keel starts scoring
    mid-quarter (a new listing, or Exxon Mobil after its holding-company move) joins its funds on the
    next run instead of waiting months for the next N-PORT filing. Returns True if anything changed."""
    H, matchers, changed = None, {}, False
    for src, h in hold.items():
        if src.startswith("_") or not isinstance(h, dict) or not h.get("u"): continue
        if H is None: H = load("history.json", {}) or {}
        period = h.get("period") or ""
        if period not in matchers: matchers[period] = matcher(stocks, H, period)
        match = matchers[period]
        agg, still = {t: p for t, p in h["h"]}, []
        for u in h["u"]:
            t = match({"name": u[0], "tk": u[1], "pct": u[2], "val": u[3], "bal": u[4]})
            if t: agg[t] = round(agg.get(t, 0) + u[2], 4)
            else: still.append(u)
        if len(still) < len(h["u"]):
            log(f"  {src}: {len(h['u']) - len(still)} more holdings now scored ({sum(u[2] for u in h['u']) - sum(u[2] for u in still):.1f}% of assets)")
            h["h"] = sorted(([t, p] for t, p in agg.items()), key=lambda x: -x[1]); h["u"] = still; changed = True
    return changed

def etf_quotes(syms):
    out = {}
    for i in range(0, len(syms), 20):
        part = "&".join("symbol=" + urllib.parse.quote(s.lower() + "|etf") for s in syms[i:i + 20])
        try:
            req = urllib.request.Request("https://api.nasdaq.com/api/quote/watchlist?" + part, headers={"User-Agent": "KeelRatings/1.0 (+https://keelratings.com; info@keelratings.com)", "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as r:
                d = json.loads(r.read())
            for q in d.get("data") or []:
                num = lambda v: float(re.sub(r"[^0-9.\-]", "", v)) if v and re.sub(r"[^0-9.\-]", "", v) not in ("", "-", ".") else None
                px = num(q.get("lastSalePrice"))
                chg = num(q.get("percentageChange"))
                if q.get("marketStatus") == "After Hours":      # today's close, not the after-hours trade
                    import refresh_prices
                    px, chg = refresh_prices.session_close(px, num(q.get("netChange")), q.get("previousClosePrice"), chg)
                if chg is not None and abs(chg) > 25: chg = None      # a garbled change is left out rather than shown wrong
                if px: out[q["symbol"].upper()] = {"px": px, "chg": chg}
        except Exception:
            pass
    return out

def main():
    log = lambda m: print(m, flush=True)
    D = load("scores.json")
    if not D: sys.exit("etfs: no scores.json yet")
    ix = {k: i for i, k in enumerate(D["fields"])}
    stocks = {r[ix["t"]]: {"name": r[ix["n"]], "cap": r[ix["cap"]] or 0, "score": r[ix["score"]], "px": r[ix["px"]], "s": r[ix["s"]]} for r in D["rows"]}
    labels = D.get("labels") or []
    label = lambda v: next((r for r, c in labels if v >= c), "Rough")
    hold = load("etf_holdings.json", {}) or {}
    stamp = hold.get("_checked")
    fresh = stamp and (datetime.now(timezone.utc) - datetime.fromisoformat(stamp)).days < REFRESH_DAYS
    old_format = any(isinstance(h, dict) and "u" not in h for k, h in hold.items() if not k.startswith("_"))
    if not fresh or old_format or os.environ.get("KEEL_ETF_REFRESH"):
        log("etfs: reading holdings from SEC N-PORT filings")
        H = load("history.json", {}) or {}
        new = refresh_holdings(stocks, H, log)
        if new:
            hold = dict(new); hold["_checked"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            with open(os.path.join(SITE, "etf_holdings.json"), "w") as f: json.dump(hold, f, separators=(",", ":"))
    elif rematch(hold, stocks, log):
        with open(os.path.join(SITE, "etf_holdings.json"), "w") as f: json.dump(hold, f, separators=(",", ":"))
    q = etf_quotes([t for t, _, _ in ETFS])
    v = {}
    for t, src, what in ETFS:
        h = hold.get(src)
        if not h or not h.get("h"): continue
        rated = [(s, p) for s, p in h["h"] if s in stocks]
        w = sum(p for _, p in rated)
        if w <= 0: continue
        score = round(sum(stocks[s]["score"] * p for s, p in rated) / w, 1)
        mix = {}
        for s, p in rated: r = label(stocks[s]["score"]); mix[r] = mix.get(r, 0) + p
        sectors = {}
        for s, p in rated: k = stocks[s]["s"] or "Other"; sectors[k] = sectors.get(k, 0) + p
        v[t] = {"what": what, "src": src, "name": NAMES.get(t) or (h.get("series") if src == t else t), "px": (q.get(t) or {}).get("px"), "chg": (q.get(t) or {}).get("chg"),
                "score": score, "rating": label(score), "cov": round(w / max(h["eq"], 1e-9) * 100, 1), "n": len(rated), "holdings": h["n"],
                "period": h["period"], "filed": h["filed"],
                "mix": {k: round(p / w * 100, 1) for k, p in mix.items()},
                "sectors": sorted(([k, round(p / w * 100, 1)] for k, p in sectors.items()), key=lambda x: -x[1])[:8],
                "top": [[s, round(p, 2)] for s, p in rated[:15]]}
    out = {"asOf": D.get("asOf"), "source": "SEC Form N-PORT; prices from Nasdaq", "v": v}
    with open(os.path.join(SITE, "etfs.json"), "w") as f: json.dump(out, f, separators=(",", ":"))
    log(f"etfs: {len(v)} ETFs scored")

if __name__ == "__main__":
    main()
