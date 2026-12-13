"""
Keel foreign companies: stocks listed in the US that the SEC's bulk tables miss, because they
report under international rules (IFRS: TSMC, ASML, Novo Nordisk) or in another currency
(Alibaba reports in yuan). Read one company at a time from the SEC's per-company data.

Growth, margins, cash flow, debt and share count are ratios, so the reporting currency doesn't
matter. The P/E needs net income in dollars, which uses the day's exchange rate (fx.py); for
currencies without a free rate the valuation check is left out.

Each company is re-read once a week (filings come once a year), kept in site/foreign.json.
"""
import concurrent.futures as cf, datetime as dt, json, os, time, urllib.request, zlib

TAGS = {
    "ifrs-full": {
        "rev": ["Revenue", "RevenueFromContractsWithCustomers"],
        "ni": ["ProfitLossAttributableToOwnersOfParent", "ProfitLoss"],
        "eps": ["DilutedEarningsLossPerShare", "BasicEarningsLossPerShare"],
        "ocf": ["CashFlowsFromUsedInOperatingActivities"],
        "capex": ["PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities", "PurchaseOfPropertyPlantAndEquipment"],
        "opi": ["ProfitLossFromOperatingActivities"],
        "da": ["DepreciationAndAmortisationExpense", "DepreciationAmortisationAndImpairmentLossReversalOfImpairmentLossRecognisedInProfitOrLoss"],
        "shares": ["AdjustedWeightedAverageShares", "WeightedAverageShares"],
        "debt": ["Borrowings"], "debt_nc": ["NoncurrentBorrowings", "LongtermBorrowings"],
        "debt_c": ["CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings", "CurrentBorrowings", "ShorttermBorrowings"],
        "cash": ["CashAndCashEquivalents"], "sti": ["CurrentInvestments", "ShorttermInvestments"],
    },
    "us-gaap": {
        "rev": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "RevenuesNetOfInterestExpense"],
        "ni": ["NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic", "ProfitLoss"],
        "eps": ["EarningsPerShareDiluted", "EarningsPerShareBasic"],
        "ocf": ["NetCashProvidedByUsedInOperatingActivities"],
        "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"],
        "opi": ["OperatingIncomeLoss"],
        "da": ["DepreciationDepletionAndAmortization", "DepreciationAndAmortization", "DepreciationAmortizationAndAccretionNet"],
        "shares": ["WeightedAverageNumberOfDilutedSharesOutstanding"],
        "debt": ["LongTermDebt", "DebtLongtermAndShorttermCombinedAmount"], "debt_nc": ["LongTermDebtNoncurrent"],
        "debt_c": ["LongTermDebtCurrent", "DebtCurrent", "ShortTermBorrowings"],
        "cash": ["CashAndCashEquivalentsAtCarryingValue"], "sti": ["ShortTermInvestments", "MarketableSecuritiesCurrent"],
    },
}
FLOW = {"rev", "ni", "eps", "ocf", "capex", "opi", "da", "shares"}

def _get(url, ua):
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": ua}), timeout=90) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            time.sleep(3 * (i + 1))
        except Exception:
            time.sleep(3 * (i + 1))
    return None

def _days(a, b):
    return (dt.date.fromisoformat(a) - dt.date.fromisoformat(b)).days

def extract(facts):
    """The latest fiscal year's figures (and the year before) from one company's SEC facts."""
    tax = "ifrs-full" if "ifrs-full" in facts else "us-gaap" if "us-gaap" in facts else None
    if not tax:
        return None
    F = facts[tax]
    # reporting currency: the currency of the newest yearly revenue figure
    best = None
    for tag in TAGS[tax]["rev"]:
        for unit, arr in (F.get(tag, {}).get("units") or {}).items():
            for x in arr:
                if x.get("start") and 330 <= _days(x["end"], x["start"]) <= 400 and x.get("val", 0) > 0:
                    if not best or x["end"] > best[1]:
                        best = (unit, x["end"])
    if not best:
        return None
    ccy, end = best
    def annual(key, end_date, unit=None):
        for tag in TAGS[tax][key]:
            units = F.get(tag, {}).get("units") or {}
            arr = units.get(unit or (ccy + "/shares" if key == "eps" else "shares" if key == "shares" else ccy)) or []
            vals = [x for x in arr if x.get("start") and x["end"] == end_date and 330 <= _days(x["end"], x["start"]) <= 400]
            if vals:
                return sorted(vals, key=lambda x: x.get("filed", ""))[-1]["val"]
        return None
    def prior(key):
        for tag in TAGS[tax][key]:
            units = F.get(tag, {}).get("units") or {}
            arr = units.get(ccy + "/shares" if key == "eps" else "shares" if key == "shares" else ccy) or []
            vals = [x for x in arr if x.get("start") and 330 <= _days(end, x["end"]) <= 400 and 330 <= _days(x["end"], x["start"]) <= 400]
            if vals:
                return sorted(vals, key=lambda x: x.get("filed", ""))[-1]["val"]
        return None
    def latest_instant(key):
        out = None
        for tag in TAGS[tax][key]:
            for x in (F.get(tag, {}).get("units") or {}).get(ccy) or []:
                if not x.get("start") and x["end"] <= dt.date.today().isoformat() and _days(dt.date.today().isoformat(), x["end"]) < 550:
                    if not out or x["end"] > out[1]:
                        out = (x["val"], x["end"])
            if out:
                return out
        return None
    d = {k: annual(k, end) for k in FLOW}
    d.update({k + "0": prior(k) for k in ("rev", "ni", "eps", "shares")})
    bal = {k: latest_instant(k) for k in ("debt", "debt_nc", "debt_c", "cash", "sti")}
    if bal["cash"]:
        debt = bal["debt"][0] if bal["debt"] else ((bal["debt_nc"] or (0,))[0] + (bal["debt_c"] or (0,))[0])
        has_debt_tag = any(bal[k] for k in ("debt", "debt_nc", "debt_c"))
        d["nd"] = (debt - bal["cash"][0] - (bal["sti"] or (0,))[0]) if has_debt_tag else None
    else:
        d["nd"] = None
    d.update(ccy=ccy, end=end, tax=tax)
    return d

def candidates(tx, scored, screener, min_cap=1e9, store=None):
    seen, out = set(), []
    for cik, name, t, ex in tx["data"]:
        if ex not in ("Nasdaq", "NYSE", "CBOE") or cik in seen or not t:
            continue
        seen.add(cik)
        # large companies (market value from prices), or ones already followed (without a price source)
        if t not in scored and ((screener.get(t) or {}).get("cap", 0) >= min_cap or (store is not None and str(cik) in store)):
            out.append((t, cik, name))
    return out

def update(store, cands, ua, today=None, refresh_days=7, workers=3, log=print):
    """Read companies never read, plus a seventh of the rest each day (weekly refresh)."""
    today = today or dt.date.today()
    day = today.toordinal()
    todo = [(t, cik) for t, cik, _ in cands
            if str(cik) not in store or zlib.crc32(str(cik).encode()) % refresh_days == day % refresh_days]
    t0 = time.time()
    def one(item):
        t, cik = item
        time.sleep(0.2)
        j = _get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json", ua)
        return t, cik, (extract(j["facts"]) if j and j.get("facts") else None)
    n = 0
    with cf.ThreadPoolExecutor(workers) as ex:
        for t, cik, d in ex.map(one, todo):
            store[str(cik)] = {"t": t, "read": today.isoformat(), "d": d}
            n += 1
            if n % 50 == 0:
                log(f"    {n}/{len(todo)} ({time.time() - t0:.0f}s)")
    log(f"  foreign/other-currency companies: read {len(todo)} ({time.time() - t0:.0f}s)")
    return store

def load(p):
    try:
        if p.startswith("http"):
            with urllib.request.urlopen(urllib.request.Request(p, headers={"User-Agent": "Keel"}), timeout=60) as r:
                return json.loads(r.read())
        with open(p) as fh:
            return json.load(fh)
    except Exception:
        return {}

def save(store, p):
    with open(p + ".tmp", "w") as fh:
        json.dump(store, fh, separators=(",", ":"))
    os.replace(p + ".tmp", p)
