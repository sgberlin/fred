#!/usr/bin/env python3
"""
Keel Score builder: free data only, no API keys.

Sources
  - SEC EDGAR XBRL "frames" (data.sec.gov): official company financials, free, no key.
    The SEC asks for a User-Agent with contact info and at most 10 requests/second.
  - Nasdaq stock screener (api.nasdaq.com): last price, market cap and sector for
    every listed stock in one request. Public but unofficial: if it fails, the build
    still runs and the valuation check is skipped.

Output (in the site folder)
  fundamentals.json  financial checks per stock; changes only when companies file
  scores.json, live.json  written by refresh_prices.py, which this script runs at the end
Run every weekday morning; refresh_prices.py alone runs every 15 minutes in market hours (see .github/workflows).
"""
import json, math, os, sys, time, datetime as dt
import urllib.request

UA = (os.environ.get("SEC_USER_AGENT") or "Keel stock scanner contact@example.com")
SITE = sys.argv[1] if len(sys.argv) > 1 else "site"   # folder the website is published from
CACHE = os.environ.get("KEEL_CACHE")  # optional folder to cache raw downloads

def get(url, headers=None, tries=4):
    if CACHE:
        os.makedirs(CACHE, exist_ok=True)
        fn = os.path.join(CACHE, url.split("//", 1)[1].replace("/", "_").replace("?", "_")[:180])
        if os.path.exists(fn):
            with open(fn, "rb") as f:
                return json.loads(f.read())
    h = {"User-Agent": UA, "Accept": "application/json", "Accept-Encoding": "identity"}
    h.update(headers or {})
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=60) as r:
                raw = r.read()
            if CACHE:
                with open(fn, "wb") as f:
                    f.write(raw)
            time.sleep(0.15)  # stay well under the SEC's 10 requests/second
            return json.loads(raw)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            time.sleep(2 * (i + 1))
        except Exception:
            time.sleep(2 * (i + 1))
    return None

def frame(concept, period, unit="USD"):
    """{cik: value} for one concept and period, across every filer."""
    d = get(f"https://data.sec.gov/api/xbrl/frames/us-gaap/{concept}/{unit}/{period}.json")
    return {r["cik"]: (r["val"], r["end"]) for r in (d or {}).get("data", [])}

def first_of(concepts, period, unit="USD", combine="first"):
    out = {}
    for c in concepts:
        for cik, v in frame(c, period, unit).items():
            if combine == "max":
                out[cik] = max(out.get(cik, v), v, key=lambda x: x[0])
            else:
                out.setdefault(cik, v)
    return out

# ---------- which periods ----------
today = dt.date.today()
Y = today.year
ANNUAL = [f"CY{Y}", f"CY{Y-1}", f"CY{Y-2}", f"CY{Y-3}"]
INSTANT = [f"CY{y}Q{q}I" for y in (Y, Y - 1) for q in (4, 3, 2, 1)]

C = {
  "rev": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
          "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet",
          "RevenuesNetOfInterestExpense"],   # banks and brokers
  "ni":  ["NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic", "ProfitLoss"],
  "eps": ["EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted", "EarningsPerShareBasic"],
  "ocf": ["NetCashProvidedByUsedInOperatingActivities"],
  "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"],
  "opi": ["OperatingIncomeLoss"],
  "da":  ["DepreciationDepletionAndAmortization", "DepreciationAndAmortization",
          "DepreciationAmortizationAndAccretionNet", "Depreciation"],
  "shares": ["WeightedAverageNumberOfDilutedSharesOutstanding"],
  "int":  ["InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt", "InterestPaidNet",
           "RepaymentsOfLongTermDebt", "ProceedsFromIssuanceOfLongTermDebt", "RepaymentsOfDebt"],
}
UNITS = {"eps": "USD-per-shares", "shares": "shares"}

print("Downloading annual frames from SEC...", flush=True)
A = {}  # A[key][period] = {cik: (val, end)}
for k, concepts in C.items():
    A[k] = {}
    for p in ANNUAL:
        A[k][p] = first_of(concepts, p, UNITS.get(k, "USD"), combine="max" if k in ("rev", "int") else "first")
    print(f"  {k}: " + ", ".join(f"{p}={len(A[k][p])}" for p in ANNUAL), flush=True)

RV = {c: {p: frame(c, p) for p in ANNUAL} for c in C["rev"]}  # per-tag revenue (cached by get)

print("Downloading balance-sheet frames...", flush=True)
# Each group lists alternative tags for the same line item, most common first.
BC = {
  "debt_total": ["LongTermDebt", "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities",
                 "DebtLongtermAndShorttermCombinedAmount"],
  "debt_nc": ["LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations"],
  "debt_c":  ["LongTermDebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent", "DebtCurrent"],
  "stb":     ["ShortTermBorrowings", "CommercialPaper", "OtherShortTermBorrowings"],
  "cash":    ["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"],
  "sti":     ["ShortTermInvestments", "MarketableSecuritiesCurrent", "AvailableForSaleSecuritiesDebtSecuritiesCurrent"],
}
BS = {}  # BS[period][group] = {cik: value}
for p in INSTANT:
    BS[p] = {g: {c: v[0] for c, v in first_of(cs, p).items()} for g, cs in BC.items()}
print("  periods: " + ", ".join(f"{p}={len(BS[p]['cash'])}" for p in INSTANT), flush=True)

def balance(cik, interest=None, revenue=None):
    """(net debt, period) from the newest quarter where cash is reported; debt from that same quarter."""
    for p in INSTANT:
        b = BS[p]
        if cik not in b["cash"]:
            continue
        cash = b["cash"][cik] + b["sti"].get(cik, 0)
        if cik in b["debt_total"]:
            debt = b["debt_total"][cik]
        else:
            debt = b["debt_nc"].get(cik, 0) + b["debt_c"].get(cik, 0)
        debt += b["stb"].get(cik, 0) if cik not in b["debt_c"] else 0
        any_debt_tag = any(cik in b[g] for g in ("debt_total", "debt_nc", "debt_c", "stb"))
        if not any_debt_tag:
            # no debt tagged this quarter: count it as debt-free only if no debt shows in any recent quarter
            if any(cik in BS[q][g] for q in INSTANT for g in ("debt_total", "debt_nc", "debt_c")):
                return None
            # never tags debt: trust "debt-free" only if it shows little interest or borrowing
            if interest and revenue and interest > 0.005 * revenue:
                return None
        return debt - cash
    return None

print("Downloading ticker list and prices...", flush=True)
tx = get("https://www.sec.gov/files/company_tickers_exchange.json")
nq = get("https://api.nasdaq.com/api/screener/stocks?tableonly=true&download=true",
         headers={"User-Agent": "Mozilla/5.0", "Origin": "https://www.nasdaq.com", "Referer": "https://www.nasdaq.com/"})
import re
def clean_name(n):
    n = re.split(r"\s+(?:Class [A-Z]\b|Series [A-Z]\b|Common Stock|Common Shares|Ordinary Shares|American Depositary|"
                 r"Depositary Shares|Shares of Beneficial|Units?\b|Warrants?\b|\(The\))", n)[0]
    return n.strip(" ,")

prices = {}
for r in ((nq or {}).get("data") or {}).get("rows", []) or []:
    try:
        sym = r["symbol"].replace("/", "-").strip()
        prices[sym] = {"px": float(r["lastsale"].replace("$", "").replace(",", "")),
                       "cap": float(r["marketCap"] or 0), "sec": r.get("sector") or "",
                       "name": clean_name(r.get("name") or "")}
    except (ValueError, KeyError, AttributeError):
        pass
print(f"  {len(tx['data'])} SEC tickers, {len(prices)} Nasdaq prices", flush=True)

# ---------- scoring ----------
def latest_pair(series, cik):
    """(now, prev, end) from the newest year that has both it and the year before."""
    for i in range(len(ANNUAL) - 1):
        a, b = series[ANNUAL[i]].get(cik), series[ANNUAL[i + 1]].get(cik)
        if a:
            return a[0], (b[0] if b else None), a[1]
    return None, None, None

def latest(series, cik, year_end):
    for p in ANNUAL:
        v = series[p].get(cik)
        if v and v[1] == year_end:
            return v[0]
    return None

def growth(now, prev):
    if now is None or prev is None or prev <= 0:
        return None
    return (now / prev - 1) * 100

def pts_eps(now, prev):
    if now is None or prev is None:
        return None
    if prev <= 0:
        return 2 if now > 0 else (-1 if now > prev else -3)
    g = growth(now, prev)
    return 4 if g >= 40 else 3 if g >= 20 else 2 if g >= 10 else 1 if g >= 0 else -1 if g >= -15 else -3

def band(v, cuts, pts):
    for c, p in zip(cuts, pts):
        if v >= c:
            return p
    return pts[-1]

def _days(a, b):
    return (dt.date.fromisoformat(a) - dt.date.fromisoformat(b)).days

def year_before(series_by_period, cik, end):
    """Value for the fiscal year that ended about a year before `end`, in whichever yearly
    frame the SEC filed it (52/53-week years can skip a calendar frame)."""
    best = None
    for p in ANNUAL:
        v = series_by_period[p].get(cik)
        if v and 330 <= _days(end, v[1]) <= 400:
            best = v[0]
            break
    return best

# Holding-company reorganizations: the SEC moves the ticker to a new CIK, but the company's XBRL history stays
# with the old CIK until the new entity files a full annual report of its own. Until then, score from the old one.
PREDECESSOR = {2115436: 34088}   # ExxonMobil Holdings Corp (2026) -> Exxon Mobil Corp
def has_revenue(c):
    return any(RV[t][p].get(c) for t in C["rev"] for p in ANNUAL[:2])

rows, seen, why = [], set(), {}
for cik, name, ticker, exch in tx["data"]:
    if cik in seen or exch not in ("Nasdaq", "NYSE", "CBOE") or not ticker:
        continue
    if cik in PREDECESSOR and not has_revenue(cik):
        cik = PREDECESSOR[cik]
    # newest fiscal year with revenue, then the same revenue tag a year earlier
    cands = []
    for c in C["rev"]:
        for per in ANNUAL:
            v = RV[c][per].get(cik)
            if v and v[0] > 0:
                cands.append((v[1], v[0], year_before(RV[c], cik, v[1]), c))
                break
    if not cands:
        why[ticker] = "no revenue"; continue
    end = max(c[0] for c in cands)
    same = [c for c in cands if c[0] == end]
    with_prior = [c for c in same if c[2]]
    rev, rev0 = max(((c[1], c[2]) for c in (with_prior or same)), key=lambda x: x[0])
    ni = latest(A["ni"], cik, end)
    if ni is None:
        why[ticker] = "no net income"; continue
    eps = latest(A["eps"], cik, end)
    eps0 = year_before(A["eps"], cik, end) if eps is not None else None
    ni0 = year_before(A["ni"], cik, end)
    sh, sh0 = latest(A["shares"], cik, end), year_before(A["shares"], cik, end)
    ocf, capex = latest(A["ocf"], cik, end), latest(A["capex"], cik, end)
    opi, da = latest(A["opi"], cik, end), latest(A["da"], cik, end)

    f = [None] * 7
    if eps is not None and pts_eps(eps, eps0) is not None:
        f[0] = [pts_eps(eps, eps0), round(eps, 2), None if eps0 is None else round(eps0, 2)]
    elif ni0 is not None and pts_eps(ni, ni0) is not None:
        # no per-share figure (e.g. several share classes): use total net income, in $ millions
        f[0] = [pts_eps(ni, ni0), round(ni / 1e6), round(ni0 / 1e6), "ni"]
    g = growth(rev, rev0)
    f[1] = [band(g, [25, 10, 3, -3], [3, 2, 1, 0, -2]), round(g, 1)] if g is not None else None
    m = ni / rev * 100
    f[2] = [band(m, [25, 15, 5, 0], [3, 2, 1, 0, -2]), round(m, 1)]
    if ocf is not None and capex is not None:
        fm = (ocf - capex) / rev * 100
        f[3] = [band(fm, [20, 10, 3, 0], [3, 2, 1, 0, -2]), round(fm, 1)]
    debt_signal = max([A["int"][p][cik][0] for p in ANNUAL[:3] if cik in A["int"][p]] or [0])
    nd = balance(cik, debt_signal, rev)
    if nd is not None and opi is not None:
        ebitda = opi + (da or 0)
        if nd <= 0:
            f[4] = [3, None]
        elif ebitda <= 0:
            f[4] = [-3, -1]
        else:
            x = nd / ebitda
            f[4] = [3 if x <= 0 else 2 if x <= 1 else 1 if x <= 2.5 else -1 if x <= 4 else -3, round(x, 1)]
    p = prices.get(ticker.replace(".", "-"))
    f[5] = [0, None]  # placeholder: the price refresh fills in the valuation check
    sg = growth(sh, sh0)
    if sg is not None:
        f[6] = [3 if sg <= -2 else 2 if sg <= 0 else 1 if sg <= 2 else -1 if sg <= 5 else -3, round(sg, 1)]

    if sum(x is not None for x in f) < 5:
        why[ticker] = "too little data"; continue
    if prices and not p:
        why[ticker] = "no price"; continue
    seen.add(cik)
    p = p or {"name": "", "sec": "", "cap": 0, "px": 0}
    rows.append({"t": ticker, "n": p["name"] or name, "s": p["sec"], "cap": round(p["cap"]), "px": p["px"],
                 "fy": end, "f": f, "score": 0, "eps": None if eps is None else round(eps, 4), "ni": ni,
                 "cik": cik, "ccy": "USD"})

for t in (os.environ.get("KEEL_WHY") or "").split(","):
    if t:
        print(f"  why {t}: {why.get(t, 'scored' if any(r['t'] == t for r in rows) else 'not considered')}", flush=True)
print(f"Scored {len(rows)} companies from US-format filings", flush=True)
# make gaps visible: large companies that couldn't be scored, and why
big_missing = sorted(((p["cap"], t) for t, p in prices.items() if p["cap"] >= 2e10 and t in why), reverse=True)
if big_missing:
    print("  large companies not scored (US-format pass): " + ", ".join(f"{t} ({why[t]})" for _, t in big_missing[:25]), flush=True)
if len(rows) < 1000:
    sys.exit(f"Only {len(rows)} stocks scored: something upstream failed, so nothing was overwritten.")

# ---------- foreign and other-currency companies (per-company SEC data, re-read weekly) ----------
import foreign, fx as fxmod
FX = fxmod.build()
if FX:
    with open(os.path.join(SITE, "fx.json"), "w") as fh:
        json.dump({k: v for k, v in FX.items() if k != "toUSD"}, fh, separators=(",", ":"))
FS = foreign.load(os.environ.get("KEEL_FOREIGN") or os.path.join(SITE, "foreign.json"))
fc = foreign.candidates(tx, {r["t"] for r in rows}, prices)
print(f"Reading foreign/other-currency companies ({len(fc)} candidates)...", flush=True)
foreign.update(FS, fc, UA, log=lambda m: print(m, flush=True))
foreign.save(FS, os.path.join(SITE, "foreign.json"))
nf = 0
for t, cik, name in fc:
    d = (FS.get(str(cik)) or {}).get("d")
    p = prices.get(t)
    if not d or not p or not d.get("rev") or d["rev"] <= 0 or d.get("ni") is None:
        continue
    f = [None] * 7
    ccy = d["ccy"]
    if d.get("eps") is not None and pts_eps(d["eps"], d.get("eps0")) is not None:
        f[0] = [pts_eps(d["eps"], d["eps0"]), round(d["eps"], 2), None if d["eps0"] is None else round(d["eps0"], 2), ccy]
    elif d.get("ni0") is not None and pts_eps(d["ni"], d["ni0"]) is not None:
        f[0] = [pts_eps(d["ni"], d["ni0"]), round(d["ni"] / 1e6), round(d["ni0"] / 1e6), "ni:" + ccy]
    g = growth(d["rev"], d.get("rev0"))
    f[1] = [band(g, [25, 10, 3, -3], [3, 2, 1, 0, -2]), round(g, 1)] if g is not None else None
    m = d["ni"] / d["rev"] * 100
    f[2] = [band(m, [25, 15, 5, 0], [3, 2, 1, 0, -2]), round(m, 1)]
    if d.get("ocf") is not None and d.get("capex") is not None:
        fm = (d["ocf"] - abs(d["capex"])) / d["rev"] * 100
        f[3] = [band(fm, [20, 10, 3, 0], [3, 2, 1, 0, -2]), round(fm, 1)]
    if d.get("nd") is not None and d.get("opi") is not None:
        ebitda = d["opi"] + (d.get("da") or 0)
        if d["nd"] <= 0:
            f[4] = [3, None]
        elif ebitda <= 0:
            f[4] = [-3, -1]
        else:
            x = d["nd"] / ebitda
            f[4] = [3 if x <= 0 else 2 if x <= 1 else 1 if x <= 2.5 else -1 if x <= 4 else -3, round(x, 1)]
    f[5] = [0, None]
    sg = growth(d.get("shares"), d.get("shares0"))
    if sg is not None:
        f[6] = [3 if sg <= -2 else 2 if sg <= 0 else 1 if sg <= 2 else -1 if sg <= 5 else -3, round(sg, 1)]
    if sum(x is not None for x in f) < 5:
        continue
    rows.append({"t": t, "n": p["name"] or name, "s": p["sec"], "cap": round(p["cap"]), "px": p["px"],
                 "fy": d["end"], "f": f, "score": 0, "eps": None, "ni": d["ni"], "cik": cik, "ccy": ccy})
    nf += 1
print(f"  added {nf} foreign/other-currency companies; {len(rows)} in all", flush=True)

# ---------- upcoming earnings dates (Nasdaq calendar, one request per weekday) ----------
# Nasdaq can take ~10 s to answer each day, so the ~54 days are fetched 6 at a time (about 1.5 min, not 9).
import concurrent.futures as cf
print("Downloading earnings calendar...", flush=True)
t0 = time.time()
days = [today + dt.timedelta(days=k) for k in range(76) if (today + dt.timedelta(days=k)).weekday() < 5]
def _cal(d):
    return d, get(f"https://api.nasdaq.com/api/calendar/earnings?date={d.isoformat()}",
                  headers={"User-Agent": "Mozilla/5.0", "Origin": "https://www.nasdaq.com", "Referer": "https://www.nasdaq.com/"})
earnings = {}
with cf.ThreadPoolExecutor(6) as ex:
    for d, cal in ex.map(_cal, days):          # in date order, so each stock keeps its soonest date
        for r in (((cal or {}).get("data") or {}).get("rows") or []):
            sym = (r.get("symbol") or "").replace("/", "-")
            when = {"time-pre-market": "before open", "time-after-hours": "after close"}.get(r.get("time"), "")
            earnings.setdefault(sym, [d.isoformat(), when])
print(f"  {len(earnings)} upcoming earnings dates ({time.time() - t0:.0f}s)", flush=True)

# ---------- price history and chart-check inputs ----------
import history, technicals, refresh_prices
H = history.load(os.environ.get("KEEL_HISTORY") or os.path.join(SITE, "history.json"))
print("Updating price history...", flush=True)
tick = [r["t"] for r in rows]
day, quotes = history.last_session(tick, refresh_prices.screener(), refresh_prices.live_quotes(tick, log=lambda m: print(m, flush=True)))
history.update(H, tick, quotes, day or today.isoformat(), log=lambda m: print(m, flush=True))
history.save(H, os.path.join(SITE, "history.json"))
tech, sparks = {}, {}
for r in rows:
    c, v = H["c"].get(r["t"]), H["v"].get(r["t"])
    if c:
        b = technicals.base(c, v)
        if b:
            tech[r["t"]] = b
            sp = technicals.spark(c)
            if sp:
                sparks[r["t"]] = sp
spy_base = technicals.base(H["c"].get("SPY") or [], H["v"].get("SPY") or [])
with open(os.path.join(SITE, "spark.json"), "w") as fh:
    json.dump({"asOf": today.isoformat(), "s": sparks}, fh, separators=(",", ":"))
print(f"  chart-check inputs for {len(tech)} stocks", flush=True)

# fundamentals.json: everything that only changes when companies file. The 15-minute
# refresh (refresh_prices.py) adds prices, the valuation check and ranks on top of it.
fund = {"asOf": today.isoformat(),
        "fields": ["ticker", "name", "sector", "fiscalYearEnd", "factors", "eps", "lastPrice", "lastMarketCap", "netIncome", "cik", "currency"],
        "rows": [[r["t"], r["n"], r["s"], r["fy"], r["f"], r["eps"], r["px"], round(r["cap"]), r["ni"], r["cik"], r["ccy"]] for r in rows],
        "earnings": {r["t"]: earnings[r["t"]] for r in rows if r["t"] in earnings},
        "tech": tech, "spy": spy_base, "fx": (FX or {}).get("toUSD", {})}
os.makedirs(SITE, exist_ok=True)
with open(os.path.join(SITE, "fundamentals.json"), "w") as fh:
    json.dump(fund, fh, separators=(",", ":"))
print(f"Wrote fundamentals for {len(rows)} stocks", flush=True)

# ---------- insider buying (SEC Form 4) ----------
import insiders
print("Reading insider filings...", flush=True)
I = insiders.update(os.environ.get("KEEL_INSIDERS") or os.path.join(SITE, "insiders.json"),
                    {r["cik"]: r["t"] for r in rows}, UA, max_days=5, log=lambda m: print(m, flush=True))
insiders.save(I, os.path.join(SITE, "insiders.json"))

import refresh_prices
refresh_prices.main(SITE)

# ---------- track record and score history (once per session) ----------
import track
with open(os.path.join(SITE, "scores.json")) as fh:
    S = json.load(fh)
ix = {k: i for i, k in enumerate(S["fields"])}
TR = track.load(os.environ.get("KEEL_TRACK") or os.path.join(SITE, "track.json"), {"series": []})
SH = track.load(os.environ.get("KEEL_SCOREHIST") or os.path.join(SITE, "scorehist.json"), {})
track.update(TR, SH, {r[ix["t"]]: r[ix["score"]] for r in S["rows"]}, H, H["dates"][-1])
CS = track.load(os.path.join(SITE, "chksnap.json"), {})
track.update_checks(TR, S, H, H["dates"][-1], CS)   # each grade's own live record (B5)
track.save(CS, os.path.join(SITE, "chksnap.json"))
track.save(TR, os.path.join(SITE, "track.json"))
track.save(SH, os.path.join(SITE, "scorehist.json"))
PH = track.load(os.path.join(SITE, "parthist.json"), {})   # each stock's checks per morning: why ratings change, what a new filing changed
track.update_parts(PH, S, H["dates"][-1])
track.save(PH, os.path.join(SITE, "parthist.json"))
print(f"Track record: {len(TR['series'])} sessions since {TR.get('start')}", flush=True)
refresh_prices.main(SITE)   # once more, so "what changed" sees today's score history

# ---------- economy (FRED, needs a free key) and attention (Wikipedia readers) ----------
import economy, attention
ec = economy.build(os.environ.get("FRED_API_KEY"), log=lambda m: print(m, flush=True))
if ec:
    with open(os.path.join(SITE, "economy.json"), "w") as fh:
        json.dump(ec, fh, separators=(",", ":"))
WM = attention.load(os.environ.get("KEEL_WIKIMAP") or os.path.join(SITE, "wikimap.json"))
by_cap = sorted(rows, key=lambda r: -r["cap"])
print("Matching stocks to Wikipedia articles...", flush=True)
# Both Wikipedia steps are time-boxed (Wikimedia throttles bursts): about 4 minutes of new matches and
# 5 minutes of reader counts per run. ATTENTION_SECONDS / ATTENTION_VIEW_SECONDS override.
attention.update_map(WM, [(r["t"], r["n"]) for r in by_cap], budget=int(os.environ.get("ATTENTION_BUDGET", "500")),
                     seconds=int(os.environ.get("ATTENTION_SECONDS", "240")), log=lambda m: print(m, flush=True))
with open(os.path.join(SITE, "wikimap.json"), "w") as fh:
    json.dump(WM, fh, separators=(",", ":"))
AT, AD = attention.build(WM, prev=attention.load(os.path.join(SITE, "attention.json")), order=[r["t"] for r in by_cap],
                         seconds=int(os.environ.get("ATTENTION_VIEW_SECONDS", "300")), log=lambda m: print(m, flush=True))
with open(os.path.join(SITE, "attention.json"), "w") as fh:
    json.dump({"asOf": today.isoformat(), "a": AT, "d": AD}, fh, separators=(",", ":"))

import vendors
vendors.build(SITE)   # does nothing until vendor-spend data access is set up (see vendors.py)

# ---------- crypto ----------
import crypto
cr = crypto.build()
if cr:
    with open(os.path.join(SITE, "crypto.json"), "w") as fh:
        json.dump(cr, fh, separators=(",", ":"))
    print(f"Crypto: {len(cr['coins'])} coins", flush=True)
