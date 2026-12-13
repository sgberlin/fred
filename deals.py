"""Keel deal flow: mergers, IPOs and offerings, private raises and activist stakes, from the SEC's own filing indexes.

Everything here is public domain (SEC EDGAR). Each weekday the SEC publishes a daily index of every filing by form type
(https://www.sec.gov/Archives/edgar/daily-index/). Keel reads the forms that mark corporate-finance events:

  Mergers and acquisitions
    DEFM14A, PREM14A   merger proxy statement (the target asks its shareholders to approve a merger)
    S-4, F-4           registration of shares issued in a merger or exchange offer
    SC TO-T, SC 14D9   third-party tender offer, and the target's response
    SC 13E3            going-private transaction
    425                communications about a business combination (one line per company, the latest)
  IPOs and offerings
    S-1, F-1           registration statement (an IPO when the company isn't listed yet)
    424B4              final prospectus of a priced offering
    S-3, S-3ASR, F-3   shelf registration (lets a listed company sell securities later)
    424B5              a sale off a shelf ("takedown")
    10-12B             registration of a class of shares, usually a spin-off
  Private raises
    D                  Form D, notice of an exempt offering (Regulation D): amount sold, offering size, investors,
                       industry group; read from the filing's own XML
  Activist and large stakes
    SCHEDULE 13D       a new holder of more than 5% who may seek to influence the company; percentage, holder and
                       source of funds from the filing's XML (no addresses are kept)

Days already read are kept in deals_store.json (private, on Keel's server); new days are read each run, and the Form D
and 13D details are fetched a few minutes at a time (DEALS_SECONDS), so a backfill spreads over a few runs.
deals.json (public) holds the last 90 days: one row per filing, newest first, built into links to the SEC; Form D
raises of $1 million or more by companies (pooled investment funds left out) go to deals_pvt.json.

  DEALS_SECONDS=300 python deals.py site
"""
import datetime as dt, json, os, re, sys, threading, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
import xml.etree.ElementTree as ET

UA = os.environ.get("SEC_USER_AGENT") or "Keel stock ratings info@keelratings.com"
DAYS = 90
BUDGET = float(os.environ.get("DEALS_SECONDS", "240"))
KIND = {
    "DEFM14A": ("ma", "Merger vote (final proxy)"), "PREM14A": ("ma", "Merger vote (preliminary proxy)"),
    "S-4": ("ma", "Shares issued in a merger"), "F-4": ("ma", "Shares issued in a merger"),
    "SC TO-T": ("ma", "Tender offer"), "SC 14D9": ("ma", "Response to a tender offer"), "SC 13E3": ("ma", "Going private"),
    "425": ("ma", "Merger communication"),
    "S-1": ("ipo", "Registration"), "F-1": ("ipo", "Registration"), "424B4": ("ipo", "Priced offering"),
    "S-3": ("ipo", "Shelf registration"), "S-3ASR": ("ipo", "Shelf registration"), "F-3": ("ipo", "Shelf registration"),
    "F-3ASR": ("ipo", "Shelf registration"), "424B5": ("ipo", "Shelf sale"), "10-12B": ("ipo", "Spin-off or new listing"),
    "D": ("pvt", "Private raise"),
    "SCHEDULE 13D": ("act", "New stake above 5%"),
}
ROW = re.compile(r"^(\S.*?)\s{2,}(\S.*?)\s{2,}(\d+)\s+(\d{8})\s+(edgar/\S+)")

_lock = threading.Lock(); _last = [0.0]
def _pace():
    """At most 8 requests a second to the SEC (its fair-access limit is 10)."""
    with _lock:
        wait = _last[0] + 0.125 - time.time()
        if wait > 0: time.sleep(wait)
        _last[0] = time.time()

def get(url, raw=False, tries=3):
    for i in range(tries):
        _pace()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "identity"}), timeout=60) as r:
                b = r.read()
            return b if raw else b.decode("latin-1")
        except urllib.error.HTTPError as e:
            if e.code in (403, 404): return None
            time.sleep(2 * (i + 1))
        except Exception:
            time.sleep(2 * (i + 1))
    return None

def load(path, default):
    try: return json.load(open(path))
    except Exception: return default

def day_rows(d):
    q = (d.month - 1) // 3 + 1
    txt = get(f"https://www.sec.gov/Archives/edgar/daily-index/{d.year}/QTR{q}/form.{d:%Y%m%d}.idx")
    if txt is None: return None
    out = []
    for line in txt.splitlines():
        m = ROW.match(line)
        if m and m.group(1).strip() in KIND:
            form, name, cik, date, path = m.groups()
            acc = path.rsplit("/", 1)[1].replace(".txt", "")
            out.append({"f": form.strip(), "n": " ".join(name.split()), "cik": int(cik), "d": f"{date[:4]}-{date[4:6]}-{date[6:]}", "a": acc})
    return out

def strip_ns(root):
    for el in root.iter():
        if "}" in el.tag: el.tag = el.tag.split("}", 1)[1]
    return root

def num(x):
    try: return float(str(x).replace(",", ""))
    except (TypeError, ValueError): return None

def form_d(cik, acc):
    b = get(f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/primary_doc.xml", raw=True)
    if not b: return None
    try: r = strip_ns(ET.fromstring(b))
    except ET.ParseError: return None
    t = lambda p: (r.findtext(p) or "").strip()
    if t(".//isAmendment") == "true": return {"amend": True}
    sold, total = num(t(".//totalAmountSold")), t(".//totalOfferingAmount")
    return {"ind": t(".//industryGroupType"), "st": t(".//issuerAddress/stateOrCountry"), "sold": sold,
            "size": num(total) if total.lower() != "indefinite" else None, "inv": num(t(".//totalNumberAlreadyInvested")),
            "eq": t(".//isEquityType") == "true", "debt": t(".//isDebtType") == "true", "first": t(".//dateOfFirstSale/value"),
            "rev": t(".//revenueRange"), "bc": t(".//isBusinessCombinationTransaction") == "true"}

def form_13d(cik, acc):
    b = get(f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/primary_doc.xml", raw=True)
    if not b: return None
    try: r = strip_ns(ET.fromstring(b))
    except ET.ParseError: return None
    who = []
    for p in r.iter("reportingPersonInfo"):
        nm, pc = (p.findtext("reportingPersonName") or "").strip(), num(p.findtext("percentOfClass"))
        if nm: who.append([nm, pc, (p.findtext("typeOfReportingPerson") or "").strip()])
    pct = max([w[1] for w in who if w[1] is not None], default=None)
    funds = sorted({(x.text or "").strip() for x in r.iter("fundType") if x.text})
    return {"issuer": (r.findtext(".//issuerName") or "").strip(), "icik": int(num(r.findtext(".//issuerCIK")) or 0) or None,
            "pct": pct, "who": who[:4], "funds": funds, "ev": (r.findtext(".//dateOfEvent") or "").strip()}

def main(site):
    t0 = time.time()
    store_path = os.path.join(site, "deals_store.json")
    S = load(store_path, {"days": {}, "rows": []})
    F = load(os.path.join(site, "fundamentals.json"), {"rows": []})
    tick = {int(r[9]): r[0] for r in F.get("rows", []) if len(r) > 9 and r[9]}
    today = dt.date.today(); first = today - dt.timedelta(days=DAYS)
    have = {r["a"] + "|" + str(r["cik"]) for r in S["rows"]}
    d = today
    while d >= first and time.time() - t0 < BUDGET:      # newest days first, so a short run still gets the latest
        k = d.isoformat()
        if d.weekday() < 5 and (k not in S["days"] or (today - d).days <= 3):
            rows = day_rows(d)
            if rows is not None:
                for r in rows:
                    if r["a"] + "|" + str(r["cik"]) not in have: S["rows"].append(r); have.add(r["a"] + "|" + str(r["cik"]))
                S["days"][k] = len(rows)
        d -= dt.timedelta(days=1)
    # details from the filings' own XML: Form D and Schedule 13D, newest first, within the time budget
    todo = [r for r in S["rows"] if "x" not in r and r["f"] in ("D", "SCHEDULE 13D")]
    todo.sort(key=lambda r: r["d"], reverse=True); todo.sort(key=lambda r: r["f"] != "SCHEDULE 13D")   # 13Ds first, then newest first
    def one(r):
        if time.time() - t0 > BUDGET: return
        r["x"] = (form_d if r["f"] == "D" else form_13d)(r["cik"], r["a"]) or {}
    with ThreadPoolExecutor(6) as ex: list(ex.map(one, todo))
    S["rows"] = [r for r in S["rows"] if r["d"] >= first.isoformat()]
    S["days"] = {k: v for k, v in S["days"].items() if k >= first.isoformat()}
    json.dump(S, open(store_path, "w"), separators=(",", ":"))
    # public file: one row per filing (parties of the same filing together), newest first
    by = {}
    for r in S["rows"]:
        k = r["a"]
        if r["f"] == "D" and (r.get("x") or {}).get("amend"): continue
        g = by.setdefault(k, {"f": r["f"], "d": r["d"], "a": k, "k": KIND[r["f"]][0], "w": KIND[r["f"]][1], "p": [], "cik": r["cik"]})
        if [r["n"], tick.get(r["cik"])] not in g["p"]: g["p"].append([r["n"], tick.get(r["cik"])])
        if r.get("x"): g["x"] = r["x"]
    out = []
    for g in by.values():
        x = g.get("x") or {}
        if g["f"] == "SCHEDULE 13D" and x.get("icik"):
            g["p"] = [[x.get("issuer") or g["p"][0][0], tick.get(x["icik"])]]
            g["cik"] = x["icik"]
        if g["f"] in ("S-1", "F-1"):
            g["w"] = "Registration (listed company)" if any(p[1] for p in g["p"]) else "IPO filing"
        g["u"] = f"https://www.sec.gov/Archives/edgar/data/{g['cik']}/{g['a'].replace('-', '')}/{g['a']}-index.htm"
        out.append(g)
    # merger communications (425): keep only the latest per company, they come in bursts
    seen = set(); rows = []
    for g in sorted(out, key=lambda g: g["d"], reverse=True):
        if g["f"] == "425":
            key = tuple(sorted(p[0] for p in g["p"]))
            if key in seen: continue
            seen.add(key)
        rows.append(g)
    def slim(g):
        o = {"f": g["f"], "d": g["d"], "k": g["k"], "w": g["w"], "p": g["p"], "c": g["cik"], "a": g["a"]}
        x = g.get("x") or {}
        if g["f"] == "SCHEDULE 13D" and x: o["x"] = {"pct": x.get("pct"), "who": [w[0] for w in x.get("who", [])][:3], "funds": x.get("funds")}
        if g["f"] == "D" and x: o["x"] = {k: x.get(k) for k in ("ind", "st", "sold", "size", "inv", "first")}
        return o
    pvt = [slim(g) for g in rows if g["k"] == "pvt" and g.get("x") and g["x"].get("ind") != "Pooled Investment Fund"
           and max(g["x"].get("sold") or 0, g["x"].get("size") or 0) >= 1e6]
    main_rows = [slim(g) for g in rows if g["k"] != "pvt"]
    n = {k: sum(1 for g in main_rows if g["k"] == k) for k in ("ma", "ipo", "act")}; n["pvt"] = len(pvt)
    pending = sum(1 for r in S["rows"] if r["f"] in ("D", "SCHEDULE 13D") and "x" not in r)
    meta = {"asOf": today.isoformat(), "from": first.isoformat(), "days": len(S["days"]), "latest": max(S["days"]) if S["days"] else None,
            "pending": pending, "n": n, "source": "SEC EDGAR daily indexes and filings (public domain)"}
    json.dump({**meta, "rows": main_rows}, open(os.path.join(site, "deals.json"), "w"), separators=(",", ":"))
    json.dump({**meta, "rows": pvt}, open(os.path.join(site, "deals_pvt.json"), "w"), separators=(",", ":"))
    print(f"deals: {len(rows)} filings over {len(S['days'])} days {n}; {pending} details still to read ({time.time() - t0:.0f}s)", flush=True)

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "site")
