"""
Keel insider signals (Pro): which insider purchases carry information.

Cohen, Malloy & Pomorski (2012), "Decoding Inside Information": insiders who trade in the same calendar month year
after year ("routine" traders) carry no signal; trades by everyone else with a trading history ("opportunistic")
predict returns. Keel follows their definition: an insider who traded the company's stock on the open market in
each of the three calendar years before the purchase is routine if those trades fell in the same calendar month in
all three years, otherwise opportunistic. Insiders without three years of trading are "not classified".
Also: cluster buying, three or more different insiders buying on the open market within 30 days.

Each insider's history comes from their own Form 4 filings (SEC submissions by reporting-owner CIK, then each
Form 4's XML: open-market purchases "P" and sales "S" in this company). Reading it takes several SEC requests per
insider, so it rotates with a time budget and is kept in site/insider_hist.json; nothing is ever back-filled into
Keel's own records.

  INSIDER_SECONDS=240 python insider_hist.py site   -> site/insider_sig.json (read by the API; not served directly)
"""
import datetime as dt, json, os, re, sys, time, urllib.request

UA = os.environ.get("SEC_USER_AGENT") or "Keel stock ratings info@keelratings.com"
YEARS = 3

def get(url, raw=False):
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "identity"}), timeout=40) as r:
                b = r.read()
            time.sleep(0.12)
            return b.decode("utf-8", "replace") if raw else json.loads(b)
        except urllib.error.HTTPError as e:
            if e.code == 404: return None
            time.sleep(2 * (i + 1))
        except Exception:
            time.sleep(2 * (i + 1))
    return None

def load(site, f, d):
    try: return json.load(open(os.path.join(site, f)))
    except Exception: return d

def trades_in(xml, issuer):
    """Months (YYYY-MM) of open-market purchases or sales of `issuer` in one Form 4."""
    m = re.search(r"<issuerCik>\s*0*(\d+)\s*</issuerCik>", xml or "")
    if not m or m.group(1) != str(issuer): return []
    out = []
    for tr in re.findall(r"<nonDerivativeTransaction>(.*?)</nonDerivativeTransaction>", xml, re.S):
        code = re.search(r"<transactionCode>\s*([A-Z])\s*</transactionCode>", tr)
        d = re.search(r"<transactionDate>\s*(?:<value>)?\s*(\d{4}-\d{2})", tr)
        if code and d and code.group(1) in ("P", "S"): out.append(d.group(1))
    return out

def history(ocik, issuer, since):
    """All months with open-market trades by this insider in this company since `since` (from their Form 4s)."""
    sub = get(f"https://data.sec.gov/submissions/CIK{int(ocik):010d}.json")
    if not sub: return None
    rec = sub.get("filings", {}).get("recent", {})
    months = set()
    rows = list(zip(rec.get("form", []), rec.get("filingDate", []), rec.get("accessionNumber", []), rec.get("primaryDocument", [])))
    for form, fd, acc, doc in rows[:80]:
        if form != "4" or fd < since: continue
        doc = doc.split("/")[-1]
        xml = get(f"https://www.sec.gov/Archives/edgar/data/{int(ocik)}/{acc.replace('-', '')}/{doc}", raw=True)
        months.update(trades_in(xml, issuer))
    return sorted(months)

def classify(months, buy_date):
    """routine / opportunistic / None, for a purchase on buy_date, from the insider's trading months."""
    y = int(buy_date[:4])
    by_year = {yy: {m[5:7] for m in months if m.startswith(str(yy))} for yy in range(y - YEARS, y)}
    if not all(by_year.values()): return None
    common = set.intersection(*by_year.values())
    return "routine" if common else "opportunistic"

def main(site):
    t0 = time.time(); budget = float(os.environ.get("INSIDER_SECONDS", "120"))
    I = load(site, "insiders.json", {"buys": []}); F = load(site, "fundamentals.json", {"rows": []})
    H = load(site, "insider_hist.json", {})
    cik = {row[0]: row[9] for row in F.get("rows", []) if len(row) > 9 and row[9]}
    today = dt.date.today()
    since = f"{today.year - YEARS - 1}-01-01"
    todo = []
    for b in I.get("buys", []):
        if len(b) > 6 and b[6] and b[0] in cik:
            k = f"{b[6]}|{b[0]}"
            h = H.get(k)
            if not h or h.get("d", "") < (today - dt.timedelta(days=60)).isoformat(): todo.append((k, b[6], b[0]))
    seen, n = set(), 0
    for k, ocik, t in todo:
        if k in seen: continue
        seen.add(k)
        if time.time() - t0 > budget: break
        m = history(ocik, cik[t], since)
        if m is not None: H[k] = {"m": m, "d": today.isoformat()}; n += 1
    with open(os.path.join(site, "insider_hist.json"), "w") as fh: json.dump(H, fh, separators=(",", ":"))
    # signals per stock, last 90 days of purchases
    sig = {}
    cut30 = (today - dt.timedelta(days=30)).isoformat()
    for b in I.get("buys", []):
        t, d, name, title, sh, px = b[:6]
        oc = b[6] if len(b) > 6 else None
        h = H.get(f"{oc}|{t}") if oc else None
        cls = classify(h["m"], d) if h else None
        s = sig.setdefault(t, {"buys": [], "who30": set()})
        s["buys"].append([d, name, title, round(sh * px), cls if cls else ("unclassified" if h else "pending")])
        if d >= cut30: s["who30"].add(name)
    out = {}
    for t, s in sig.items():
        opp = sum(1 for x in s["buys"] if x[4] == "opportunistic")
        out[t] = {"cluster": len(s["who30"]) >= 3, "buyers30": len(s["who30"]), "opp": opp,
                  "routine": sum(1 for x in s["buys"] if x[4] == "routine"), "buys": sorted(s["buys"], reverse=True)[:20]}
    with open(os.path.join(site, "insider_sig.json"), "w") as fh:
        json.dump({"asOf": today.isoformat(), "v": out}, fh, separators=(",", ":"))
    print(f"insider signals: {len(out)} stocks, {sum(1 for x in out.values() if x['cluster'])} clusters, "
          f"{sum(x['opp'] for x in out.values())} opportunistic buys; {n} histories read, {len(todo) - n} waiting ({time.time() - t0:.0f}s)", flush=True)

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "site")
