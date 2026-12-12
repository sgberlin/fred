"""
Keel red flags: classic warning tests from academic accounting research, computed from each company's last two
annual SEC filings (XBRL "frames", every filer at once). Not part of the Keel Score; shown on each stock (Pro).

  Sloan (1996) accruals          profits not backed by cash: (net income - operating cash flow) / average assets
  Beneish (1999) M-score         the 8-variable earnings-manipulation model; above -1.78 flags
  Altman (1968) Z-score          bankruptcy risk: below 1.81 distress, 1.81-2.99 grey zone (not for banks, insurers, REITs)
  Piotroski (2000) F-score       nine yes/no tests of financial strength, 0-9
  Dilution                       diluted share count up more than 10% in a year
  Receivables vs sales           receivables growing 15+ points faster than sales (and at least 5% of sales)
  Debt due within a year         current debt above cash and short-term investments, and above 10% of assets

  python redflags.py site        (the morning rebuild; about 150 SEC requests)

Writes site/redflags.json: {"asOf", "v": {TICKER: {...}}}; every input keeps the filing it came from (accession number),
so each figure links to the SEC filing.
"""
import datetime as dt, json, os, sys, time, urllib.request

UA = os.environ.get("SEC_USER_AGENT") or "Keel stock ratings info@keelratings.com"
FIN = {"Finance", "Real Estate"}   # Altman and Beneish don't fit banks, insurers and property trusts

def get(url, tries=4):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "identity"}), timeout=90) as r:
                raw = r.read()
            time.sleep(0.15)
            return json.loads(raw)
        except urllib.error.HTTPError as e:
            if e.code == 404: return None
            time.sleep(2 * (i + 1))
        except Exception:
            time.sleep(2 * (i + 1))
    return None

def frame(concept, period, unit="USD"):
    d = get(f"https://data.sec.gov/api/xbrl/frames/us-gaap/{concept}/{unit}/{period}.json")
    return {r["cik"]: (r["val"], r["end"], r["accn"]) for r in (d or {}).get("data", [])}

def first_of(concepts, period, unit="USD"):
    out = {}
    for c in concepts:
        for cik, v in frame(c, period, unit).items(): out.setdefault(cik, v)
    return out

DUR = {
    "rev": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet"],
    "cogs": ["CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold"],
    "sga": ["SellingGeneralAndAdministrativeExpense"],
    "ni": ["NetIncomeLoss", "ProfitLoss"],
    "ocf": ["NetCashProvidedByUsedInOperatingActivities"],
    "dep": ["DepreciationDepletionAndAmortization", "DepreciationAndAmortization", "Depreciation"],
    "ebit": ["OperatingIncomeLoss"],
    "sh": (["WeightedAverageNumberOfDilutedSharesOutstanding"], "shares"),
}
INS = {
    "ta": ["Assets"], "ca": ["AssetsCurrent"], "cl": ["LiabilitiesCurrent"], "tl": ["Liabilities"],
    "ar": ["AccountsReceivableNetCurrent", "ReceivablesNetCurrent"], "ppe": ["PropertyPlantAndEquipmentNet"],
    "re": ["RetainedEarningsAccumulatedDeficit"], "ltd": ["LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations"],
    "dc": ["LongTermDebtCurrent", "DebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent"],
    "cash": ["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"],
    "sti": ["ShortTermInvestments", "MarketableSecuritiesCurrent"],
}

def download(today):
    Y = today.year
    years = [Y, Y - 1, Y - 2, Y - 3]
    D = {}
    for k, v in DUR.items():
        concepts, unit = v if isinstance(v, tuple) else (v, "USD")
        D[k] = {y: first_of(concepts, f"CY{y}", unit) for y in years}
    I = {k: {f"{y}Q{q}": first_of(v, f"CY{y}Q{q}I") for y in years[:3] for q in (1, 2, 3, 4)} for k, v in INS.items()}
    return D, I, years

def quarter_of(end):
    d = dt.date.fromisoformat(end)
    return f"{d.year}Q{(d.month - 1) // 3 + 1}"

def tests(cik, D, I, years, cap, sector):
    # the latest fiscal year with revenue, and the one before
    y = next((y for y in years[:-1] if cik in D["rev"][y] and cik in D["rev"][y - 1]), None)
    if y is None: return None
    g = lambda k, yy: (D[k][yy].get(cik) or (None,))[0]
    end0, end1 = D["rev"][y][cik][1], D["rev"][y - 1][cik][1]
    q0, q1 = quarter_of(end0), quarter_of(end1)
    b = lambda k, q: (I[k].get(q, {}).get(cik) or (None,))[0]
    src = D["rev"][y][cik][2]
    S0, S1 = g("rev", y), g("rev", y - 1)
    NI0, NI1, OCF0, OCF1 = g("ni", y), g("ni", y - 1), g("ocf", y), g("ocf", y - 1)
    TA0, TA1 = b("ta", q0), b("ta", q1)
    if not (S0 and S1 and TA0 and TA1) or S0 <= 0 or S1 <= 0: return None
    out = {"fy": end0, "src": src, "cik": cik, "flags": []}
    fin = sector in FIN
    # Sloan accruals
    if NI0 is not None and OCF0 is not None:
        acc = (NI0 - OCF0) / ((TA0 + TA1) / 2) * 100
        out["acc"] = round(acc, 1)
        if acc > 10: out["flags"].append("accruals")
    # Beneish M-score (missing parts set to 1, the neutral value; needs receivables and cash flow)
    AR0, AR1 = b("ar", q0), b("ar", q1)
    if not fin and AR0 and AR1 and NI0 is not None and OCF0 is not None:
        ratio = lambda a, c: a / c if a is not None and c else None
        C0, C1 = g("cogs", y), g("cogs", y - 1)
        gm0 = (S0 - C0) / S0 if C0 is not None else None; gm1 = (S1 - C1) / S1 if C1 is not None else None
        CA0, CA1, P0, P1 = b("ca", q0), b("ca", q1), b("ppe", q0), b("ppe", q1)
        DP0, DP1, SG0, SG1 = g("dep", y), g("dep", y - 1), g("sga", y), g("sga", y - 1)
        CL0, CL1, LT0, LT1 = b("cl", q0), b("cl", q1), b("ltd", q0) or 0, b("ltd", q1) or 0
        v = {
            "dsri": ratio(AR0 / S0, AR1 / S1),
            "gmi": ratio(gm1, gm0) if gm0 and gm1 and gm0 > 0 else None,
            "aqi": ratio(1 - (CA0 + P0) / TA0, 1 - (CA1 + P1) / TA1) if None not in (CA0, CA1, P0, P1) and (1 - (CA1 + P1) / TA1) else None,
            "sgi": S0 / S1,
            "depi": ratio(DP1 / (DP1 + P1), DP0 / (DP0 + P0)) if None not in (DP0, DP1, P0, P1) and DP0 + P0 and DP1 + P1 and DP0 else None,
            "sgai": ratio(SG0 / S0, SG1 / S1) if SG0 and SG1 else None,
            "lvgi": ratio((CL0 + LT0) / TA0, (CL1 + LT1) / TA1) if CL0 is not None and CL1 is not None and (CL1 + LT1) else None,
            "tata": (NI0 - OCF0) / TA0,
        }
        w = {"dsri": .920, "gmi": .528, "aqi": .404, "sgi": .892, "depi": .115, "sgai": -.172, "tata": 4.679, "lvgi": -.327}
        m = -4.84 + sum(w[k] * (v[k] if v[k] is not None else (0 if k == "tata" else 1)) for k in w)
        out["m"] = round(m, 2); out["mn"] = sum(1 for k in w if v[k] is not None)
        if m > -1.78: out["flags"].append("beneish")
    # Altman Z (original), non-financial companies with a market value
    WC = (b("ca", q0) - b("cl", q0)) if b("ca", q0) is not None and b("cl", q0) is not None else None
    RE, EB, TL = b("re", q0), g("ebit", y), b("tl", q0)
    if not fin and None not in (WC, RE, EB) and TL and cap:
        z = 1.2 * WC / TA0 + 1.4 * RE / TA0 + 3.3 * EB / TA0 + 0.6 * cap / TL + 1.0 * S0 / TA0
        out["z"] = round(z, 2)
        if z < 1.81: out["flags"].append("altman")
    # Piotroski F
    if NI0 is not None and NI1 is not None and OCF0 is not None:
        roa0, roa1 = NI0 / TA1, NI1 / (b("ta", quarter_of(D["rev"][y - 1][cik][1])) or TA1)
        L0, L1 = b("ltd", q0), b("ltd", q1)
        cr = lambda q: (b("ca", q) / b("cl", q)) if b("ca", q) and b("cl", q) else None
        C0, C1 = g("cogs", y), g("cogs", y - 1)
        sh0, sh1 = g("sh", y), g("sh", y - 1)
        f = [roa0 > 0, OCF0 > 0, roa0 > roa1, OCF0 > NI0,
             (L0 / TA0 < L1 / TA1) if L0 is not None and L1 is not None else None,
             (cr(q0) > cr(q1)) if cr(q0) and cr(q1) else None,
             (sh0 <= sh1) if sh0 and sh1 else None,
             ((S0 - C0) / S0 > (S1 - C1) / S1) if C0 is not None and C1 is not None else None,
             (S0 / TA0 > S1 / TA1)]
        out["fs"] = sum(1 for x in f if x); out["fn"] = sum(1 for x in f if x is not None)
        out["fb"] = "".join("1" if x else "0" if x is not None else "-" for x in f)
    # dilution
    sh0, sh1 = g("sh", y), g("sh", y - 1)
    if sh0 and sh1:
        d = (sh0 / sh1 - 1) * 100; out["dil"] = round(d, 1)
        if d > 10: out["flags"].append("dilution")
    # receivables vs sales
    if AR0 and AR1:
        arg, sg = (AR0 / AR1 - 1) * 100, (S0 / S1 - 1) * 100
        out["ar"] = [round(arg, 1), round(sg, 1)]
        if arg - sg >= 15 and AR0 >= 0.05 * S0: out["flags"].append("receivables")
    # debt due within a year
    DC = b("dc", q0)
    if DC:
        liquid = (b("cash", q0) or 0) + (b("sti", q0) or 0)
        out["due"] = [round(DC / 1e6), round(liquid / 1e6)]
        if not fin and DC > liquid and DC > 0.10 * TA0: out["flags"].append("debtdue")
    return out

def main(site):
    t0 = time.time()
    F = json.load(open(os.path.join(site, "fundamentals.json")))
    S = json.load(open(os.path.join(site, "scores.json")))
    ix = {k: i for i, k in enumerate(S["fields"])}
    meta = {r[ix["t"]]: (r[ix["cap"]], r[ix["s"]]) for r in S["rows"]}
    cik = {row[0]: row[9] for row in F["rows"] if len(row) > 9 and row[9]}
    D, I, years = download(dt.date.today())
    v = {}
    for t, c in cik.items():
        if t not in meta: continue
        try:
            r = tests(int(c), D, I, years, *meta[t])
        except (ZeroDivisionError, TypeError):
            r = None
        if r: v[t] = r
    with open(os.path.join(site, "redflags.json"), "w") as fh:
        json.dump({"asOf": dt.date.today().isoformat(), "v": v}, fh, separators=(",", ":"))
    n = sum(1 for x in v.values() if x["flags"])
    print(f"red flags: {len(v)} companies tested, {n} with at least one flag ({time.time() - t0:.0f}s)", flush=True)

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "site")
