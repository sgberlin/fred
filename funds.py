"""Fund ownership from SEC Form 13F: who holds each stock and what they did last quarter.

Every investment manager with over $100M must file its US stock holdings each quarter (Form 13F).
The SEC publishes all of them as quarterly data sets (no key). This script takes the two newest
data sets, keeps each manager's original filing for the quarter, and adds up holders and shares
for every stock.

The filings name stocks by CUSIP and a short issuer name, not by ticker. A ticker is matched to a
CUSIP by company name, and the match is kept only if the price the funds reported (value / shares)
is within 12% of the stock's own closing price on the quarter's last day.

Writes site/funds.json:
  {"asOf": "2026-06-30", "prev": "2026-03-31", "source": "<data set>", "filers": n,
   "v": {TICKER: [holders, holders_prev, shares, shares_prev, value, pct_of_shares, opened, closed, top]}}
  top = [[manager, shares, change % vs prior quarter or null if new], ...] (five largest holders)
It reruns only when the SEC posts a new data set (about every three months).
Usage: python funds.py site
"""
import collections, csv, io, json, os, re, sys, tempfile, time, urllib.request, zipfile
from datetime import datetime

SITE = sys.argv[1] if len(sys.argv) > 1 else "site"
UA = {"User-Agent": os.environ.get("SEC_USER_AGENT") or "Keel stock scanner info@keelratings.com"}
INDEX = "https://www.sec.gov/data-research/sec-markets-data/form-13f-data-sets"
PRICE_TOL = 0.12
BAD_CLASS = re.compile(r"\b(PUT|CALL|NOTE|NOTES|PFD|PREF|PREFERRED|WT|WTS|WARRANT|DEBT|BOND|RIGHT|RTS|UNIT|DEP SH|DEPOSITARY SH)\b")
SUFFIX = {"INC", "INCORPORATED", "CORP", "CORPORATION", "CO", "COMPANY", "LTD", "LIMITED", "PLC", "LP", "LLC", "L", "P",
          "HOLDINGS", "HOLDING", "HLDGS", "HLDG", "GROUP", "GRP", "NV", "SA", "SE", "AG", "THE", "NEW", "DEL", "DE", "COM",
          "CL", "A", "B", "C", "CLASS", "ADR", "ADS", "SPONSORED", "SPON", "ORD", "SHS", "TRUST", "TR", "INTL", "INTERNATIONAL"}

csv.field_size_limit(10_000_000)

# 13F filings abbreviate; both sides are brought to the same short forms
ABBR = {"COMPANIES": "COS", "FINANCIAL": "FINL", "SERVICES": "SVCS", "SERVICE": "SVCS", "RESOURCES": "RES",
        "INDUSTRIES": "INDS", "PROPERTIES": "PPTYS", "REALTY": "RLTY", "MANUFACTURING": "MFG", "MATERIALS": "MATLS",
        "LABORATORIES": "LABS", "PRODUCTS": "PRODS", "ENTERTAINMENT": "ENTMT", "TECHNOLOGIES": "TECH", "TECHNOLOGY": "TECH",
        "SYSTEMS": "SYS", "MEDICAL": "MED", "AMERICAN": "AMERN", "AMERICA": "AMER", "COMMUNICATIONS": "COMMUNICATION",
        "PHARMACEUTICALS": "PHARMACEUTICAL", "BANCORPORATION": "BANCORP", "SEMICONDUCTORS": "SEMICONDUCTOR",
        "NATIONAL": "NATL", "MANAGEMENT": "MGMT", "INVESTMENT": "INVT", "INVESTMENTS": "INVTS", "PARTNERS": "PARTNERS",
        "ENERGY": "ENERGY", "SCIENCES": "SCIENCES", "INSURANCE": "INS", "GENERAL": "GEN", "ELECTRIC": "ELEC",
        "HEALTHCARE": "HEALTHCARE", "BANCSHARES": "BANCSHARES", "MORTGAGE": "MTG", "CAPITAL": "CAP", "INDUSTRIAL": "INDL",
        "SOLUTIONS": "SOLUTIONS", "UNITED": "UTD", "SECURITIES": "SECS", "DEVELOPMENT": "DEV", "ENTERPRISES": "ENTERPRISES"}

def norm(name):
    t = re.sub(r"[^A-Z0-9 ]", " ", (name or "").upper().replace("&", " AND ").replace("'", "").replace("\u2019", ""))
    t = re.sub(r"\bNEW YORK REGISTRY\b|\bREGISTRY SHARES\b|\bSPONSORED\b", " ", t)
    return [ABBR.get(w, w) for w in t.split() if w not in SUFFIX and len(w) > 1]

def keys(name):
    w = norm(name)
    return (" ".join(w), " ".join(sorted(w)), " ".join(w[:2]), "".join(w)[:8]) if w else ("", "", "", "")

def factor(ip, px):
    """Funds' price over ours: 1 when they agree, a whole-number split ratio (2-for-1, 25-for-1, 1-for-10...)
    when the stock has split since, because our price history is split-adjusted."""
    if not ip or not px: return None
    r = ip / px
    if abs(r - 1) <= PRICE_TOL: return 1
    k = round(r) if r > 1 else 1 / round(1 / r)
    if (r > 1 and 2 <= round(r) <= 100 or r < 1 and 2 <= round(1 / r) <= 100) and abs(r / k - 1) <= 0.04: return k
    return None

def get(url, path=None, timeout=600):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        if path is None: return r.read()
        with open(path, "wb") as f:
            while True:
                b = r.read(1 << 20)
                if not b: break
                f.write(b)

def datasets():
    html = get(INDEX).decode("utf-8", "replace")
    links = re.findall(r'href="(/files/[^"]*form-13f-data-sets/(\d{2}[a-z]{3}\d{4})-\d{2}[a-z]{3}\d{4}_form13f\.zip)"', html)
    links = sorted({(datetime.strptime(d, "%d%b%Y"), u) for u, d in links}, reverse=True)
    return ["https://www.sec.gov" + u for _, u in links[:2]]

def read_quarter(path):
    """-> period, {accession: (cik, manager)} for each manager's latest original filing, and a row reader."""
    z = zipfile.ZipFile(path)
    def rows(name):
        f = io.TextIOWrapper(z.open(name), encoding="utf-8", errors="replace", newline="")
        r = csv.reader(f, delimiter="\t"); h = next(r)
        ix = {k: i for i, k in enumerate(h)}
        for row in r:
            if len(row) >= len(h): yield ix, row
    subs = [(row[ix["ACCESSION_NUMBER"]], row[ix["CIK"]], row[ix["PERIODOFREPORT"]], row[ix["FILING_DATE"]])
            for ix, row in rows("SUBMISSION.tsv") if row[ix["SUBMISSIONTYPE"]] == "13F-HR"]
    period = collections.Counter(s[2] for s in subs).most_common(1)[0][0]
    latest = {}
    for acc, cik, per, filed in subs:
        if per != period: continue
        d = datetime.strptime(filed, "%d-%b-%Y")
        if cik not in latest or d > latest[cik][1]: latest[cik] = (acc, d)
    keep = {acc: cik for cik, (acc, _) in latest.items()}
    names = {}
    for ix, row in rows("COVERPAGE.tsv"):
        acc = row[ix["ACCESSION_NUMBER"]]
        if acc in keep: names[keep[acc]] = row[ix["FILINGMANAGER_NAME"]].strip()
    def holdings():
        for ix, row in rows("INFOTABLE.tsv"):
            acc = row[ix["ACCESSION_NUMBER"]]
            if acc not in keep or row[ix["SSHPRNAMTTYPE"]] != "SH" or row[ix["PUTCALL"]].strip(): continue
            if BAD_CLASS.search(row[ix["TITLEOFCLASS"]].upper()): continue
            try:
                sh = int(float(row[ix["SSHPRNAMT"]])); val = int(float(row[ix["VALUE"]]))
            except ValueError:
                continue
            if sh <= 0: continue
            yield row[ix["CUSIP"]].upper().strip(), row[ix["NAMEOFISSUER"]], keep[acc], sh, val
    return datetime.strptime(period, "%d-%b-%Y").date().isoformat(), names, holdings

def main():
    t0 = time.time()
    out_path = os.path.join(SITE, "funds.json")
    try:
        with open(out_path) as f: old = json.load(f)
    except (OSError, ValueError):
        old = {}
    urls = datasets()
    if len(urls) < 2: print("funds: data sets not found"); return
    if old.get("source") == urls[0].rsplit("/", 1)[1] and old.get("v"):
        print(f"funds: up to date ({old['asOf']})"); return

    with open(os.path.join(SITE, "scores.json")) as f: D = json.load(f)
    fi = {k: i for i, k in enumerate(D["fields"])}
    try:   # stored daily closes, when Keel has a price source (they confirm CUSIP matches and spot splits)
        with open(os.path.join(SITE, "history.json")) as f: H = json.load(f)
    except (OSError, ValueError):
        H = {"dates": [], "c": {}}
    try:   # shares outstanding from SEC cover pages (secmeta.py), by CIK
        with open(os.path.join(SITE, "secmeta.json")) as f: SH = json.load(f).get("sh", {})
    except (OSError, ValueError):
        SH = {}
    try:
        with open(os.path.join(SITE, "fundamentals.json")) as f: FD = json.load(f)
        names = {r[0]: r[1] for r in FD["rows"]}
        ciks = {r[0]: r[9] for r in FD["rows"] if len(r) > 9}
    except (OSError, ValueError, KeyError):
        names, ciks = {}, {}
    rv = fi.get("rev")
    stocks = {r[fi["t"]]: {"name": names.get(r[fi["t"]], r[fi["n"]]), "cap": r[fi["cap"]] or (r[rv] if rv is not None else 0) or 0, "px": r[fi["px"]],
                           "sh": (SH.get(str(ciks.get(r[fi["t"]]) or "").lstrip("0")) or SH.get(str(ciks.get(r[fi["t"]]) or "")) or [None])[0]} for r in D["rows"]}

    tmp = tempfile.mkdtemp(prefix="13f-")
    paths = []
    for u in urls:
        p = os.path.join(tmp, u.rsplit("/", 1)[1]); get(u, p); paths.append(p)
    print(f"funds: downloaded 2 data sets in {time.time()-t0:.0f}s", flush=True)

    per_now, mgr_now, rows_now = read_quarter(paths[0])
    per_prev, mgr_prev, rows_prev = read_quarter(paths[1])
    # closing price on the quarter's last trading day
    dates = H["dates"]; qi = max((i for i, d in enumerate(dates) if d <= per_now), default=None)
    close = {t: c[qi] for t, c in H["c"].items() if qi is not None and qi < len(c) and c[qi]}

    # pass 1: totals per CUSIP for the current quarter
    # names, shares, holders, sample of per-filing prices (some filers still report value in thousands,
    # so the median of value/shares is used, not the total)
    agg = collections.defaultdict(lambda: [collections.Counter(), 0, 0, []])
    for cusip, issuer, cik, sh, val in rows_now():
        a = agg[cusip]; a[0][issuer] += 1; a[1] += sh; a[2] += 1
        if len(a[3]) < 401 and sh >= 100: a[3].append(val / sh)
    def implied(c):
        xs = sorted(agg[c][3]); return xs[len(xs) // 2] if xs else 0
    by_key = [collections.defaultdict(list) for _ in range(4)]
    for cusip, (nm, sh, nh, _) in agg.items():
        if nh < 5 or sh < 10_000: continue
        k = keys(nm.most_common(1)[0][0])
        for i in range(4):
            if k[i]: by_key[i][k[i]].append(cusip)

    # match tickers to CUSIPs: by name, confirmed by price
    match, split, used = {}, {}, collections.defaultdict(list)
    for t, s in sorted(stocks.items(), key=lambda kv: -kv[1]["cap"]):
        k = keys(s["name"]); px = close.get(t)
        for level in range(4):
            cands = by_key[level].get(k[level], []) if k[level] else []
            ok = []
            for c in cands:
                f = factor(implied(c), px)
                if f: ok.append((f != 1, round(abs(implied(c) / (px * f) - 1), 2), -agg[c][2], c, f))
                elif not px and level <= 1: ok.append((True, 1, -agg[c][2], c, 1))
            if ok:
                ok.sort(); free = [o for o in ok if o[3] not in used] or ok[:1]
                match[t], split[t] = free[0][3], free[0][4]; used[free[0][3]].append(t); break
    print(f"funds: matched {len(match)} of {len(stocks)} stocks to 13F holdings", flush=True)

    want = set(match.values())
    def holders(rows):
        """Shares per manager. A row whose value/shares is far from the stock's typical price has a garbled share
        count (often the dollar value typed as shares) and is dropped; value reported in thousands is fine."""
        h, prices = collections.defaultdict(dict), collections.defaultdict(list)
        kept = []
        for cusip, _, cik, sh, val in rows():
            if cusip in want:
                kept.append((cusip, cik, sh, val))
                if len(prices[cusip]) < 401 and sh >= 100: prices[cusip].append(val / sh)
        med = {c: sorted(v)[len(v) // 2] for c, v in prices.items() if v}
        for cusip, cik, sh, val in kept:
            m = med.get(cusip)
            if m and sh >= 100:
                p = val / sh
                if not (0.6 <= p / m <= 1.6 or 0.6 <= p * 1000 / m <= 1.6): continue
            h[cusip][cik] = h[cusip].get(cik, 0) + sh
        return h, med
    (now, _), (prev, med_prev) = holders(rows_now), holders(rows_prev)
    pi = max((i for i, d in enumerate(dates) if d <= per_prev), default=None)
    v = {}
    for t, c in match.items():
        n, p = now.get(c, {}), prev.get(c, {})
        if not n: continue
        # restate both quarters in today's share units when the stock has split since
        f_now = split.get(t) or 1
        pc = H["c"].get(t, [])
        f_prev = factor(med_prev.get(c), pc[pi] if pi is not None and pi < len(pc) else None) or f_now
        n = {k: q * f_now for k, q in n.items()}; p = {k: q * f_prev for k, q in p.items()}
        sh, shp = sum(n.values()), sum(p.values())
        s = stocks[t]; out_sh = s["sh"] or (s["cap"] / s["px"] if s["cap"] and s["px"] else 0)
        pct = round(min(100.0, sh / out_sh * 100), 1) if out_sh else None
        top = []
        for cik, q in sorted(n.items(), key=lambda kv: -kv[1])[:5]:
            was = p.get(cik)
            top.append([mgr_now.get(cik, "Unknown manager"), round(q), round((q / was - 1) * 100, 1) if was else None])
        qpx = close.get(t) or implied(c) / f_now
        v[t] = [len(n), len(p), round(sh), round(shp), round(sh * qpx), pct, len(n.keys() - p.keys()), len(p.keys() - n.keys()), top]
    out = {"asOf": per_now, "prev": per_prev, "source": urls[0].rsplit("/", 1)[1], "filers": len(mgr_now), "v": v}
    with open(out_path + ".tmp", "w") as f: json.dump(out, f, separators=(",", ":"))
    os.replace(out_path + ".tmp", out_path)
    for p in paths: os.remove(p)
    print(f"funds: {len(v)} stocks, {len(mgr_now)} managers, quarter {per_now} vs {per_prev}, {time.time()-t0:.0f}s", flush=True)

if __name__ == "__main__":
    main()
