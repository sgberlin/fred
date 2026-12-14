"""
Keel company facts from the SEC only (public domain): industry, earnings report dates and shares outstanding.
Replaces the Nasdaq screener (sector, industry, market value) and earnings calendar, whose terms allow
personal use only.

  Industry      each company's SIC code and its SEC description (data.sec.gov/submissions)
  Sector        the SIC code's sector, from tools/sic_sectors.json (Keel's own table, see build_sic_table)
  Earnings      past report dates: 8-K filings with Item 2.02 (results of operations), with the time
                they were accepted (before the open / after the close). The next date is an estimate:
                the report a year earlier, plus 52 weeks, so it falls on the same weekday. Labeled as such.
  Shares        dei:EntityCommonStockSharesOutstanding (cover page of each 10-K/10-Q), from the XBRL frames

  secmeta.json  {"asOf", "c": {cik: {"sic", "ind", "name", "fye", "ed": [[date, "before open"|"after close"|""], ...],
                                     "at": fetched date}}, "sh": {cik: [shares, as-of date]}}
Company records are re-read about once a month (oldest first), and sooner right after a new 8-K or 10-Q,
time-boxed per run (SECMETA_SECONDS). The SEC asks for at most 10 requests a second with contact details.
"""
import datetime as dt, json, os, time, urllib.request, gzip

UA = os.environ.get("SEC_USER_AGENT") or "KeelRatings/1.0 info@keelratings.com"
ROOT = os.path.dirname(os.path.abspath(__file__))
ET_OPEN, ET_CLOSE = (9, 30), (16, 0)

def _get(url, tries=3):
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=40) as r:
                b = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    b = gzip.decompress(b)
                return json.loads(b)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            time.sleep(1 + 2 * k)
        except Exception:
            time.sleep(1 + 2 * k)
    return None

def load(path):
    try:
        with open(path) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {"c": {}, "sh": {}}

def save(M, path):
    M["asOf"] = dt.date.today().isoformat()
    with open(path + ".tmp", "w") as fh:
        json.dump(M, fh, separators=(",", ":"))
    os.replace(path + ".tmp", path)

def _when(accepted):
    """Before the open or after the close, from the SEC acceptance time (UTC) converted to New York time."""
    try:
        from zoneinfo import ZoneInfo
        t = dt.datetime.fromisoformat(accepted.replace("Z", "+00:00")).astimezone(ZoneInfo("America/New_York"))
    except (ValueError, AttributeError):
        return ""
    hm = (t.hour, t.minute)
    return "before open" if hm < ET_OPEN else "after close" if hm >= ET_CLOSE else ""

def parse(sub):
    r = (sub.get("filings") or {}).get("recent") or {}
    ed = []
    for i, form in enumerate(r.get("form") or []):
        if form in ("8-K", "8-K/A") and "2.02" in (r["items"][i] or "").split(","):
            d = r["filingDate"][i]
            if not ed or ed[-1][0] != d:
                ed.append([d, _when(r["acceptanceDateTime"][i])])
    # foreign private issuers file 20-F/40-F annual reports and 6-K; their US shares are often ADSs worth several
    # ordinary shares, so the cover-page share count can't be multiplied by the US price
    forms = set(r.get("form") or [])
    fpi = bool(forms & {"20-F", "20-F/A", "40-F", "40-F/A", "6-K"})
    return {"sic": sub.get("sic") or "", "ind": sub.get("sicDescription") or "", "name": sub.get("name") or "",
            "fye": sub.get("fiscalYearEnd") or "", "ed": ed[:12], "fpi": fpi}

def update(M, ciks, fresh=(), seconds=None, log=print):
    """Read the SEC company record for new companies first, then those with a new filing (fresh), then the
    oldest. ciks: every company Keel follows."""
    seconds = int(os.environ.get("SECMETA_SECONDS", "600")) if seconds is None else seconds
    C = M.setdefault("c", {})
    today = dt.date.today()
    stale = (today - dt.timedelta(days=30)).isoformat()
    order = [c for c in ciks if str(c) not in C] + [c for c in ciks if str(c) in C and "fpi" not in C[str(c)]] + \
            [c for c in fresh if str(c) in C] + \
            sorted((c for c in ciks if str(c) in C and C[str(c)].get("at", "") < stale), key=lambda c: C[str(c)].get("at", ""))
    t0, n, seen = time.time(), 0, set()
    for cik in order:
        if cik in seen: continue
        seen.add(cik)
        if time.time() - t0 > seconds: break
        sub = _get(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json")
        time.sleep(0.12)
        if not sub: continue
        C[str(cik)] = dict(parse(sub), at=today.isoformat())
        n += 1
    log(f"  SEC company records: {n} read in {time.time() - t0:.0f}s, {len(C)} kept")
    return n

def update_shares(M, log=print):
    """Cover-page shares outstanding for every filer, from the newest quarterly frames (4 requests)."""
    S = M.setdefault("sh", {})
    today = dt.date.today()
    periods = []
    y, q = today.year, (today.month - 1) // 3 + 1
    for _ in range(4):
        q -= 1
        if q == 0: y, q = y - 1, 4
        periods.append(f"CY{y}Q{q}I")
    got = 0
    for per in reversed(periods):   # oldest first, so newer values win
        d = _get(f"https://data.sec.gov/api/xbrl/frames/dei/EntityCommonStockSharesOutstanding/shares/{per}.json")
        time.sleep(0.12)
        for x in (d or {}).get("data") or []:
            k = str(x["cik"])
            if x.get("val") and (k not in S or x["end"] >= S[k][1]):
                S[k] = [x["val"], x["end"]]; got += 1
    log(f"  shares outstanding for {len(S)} companies")

def sectors():
    """Keel's own SIC-to-sector rules (tools/sic_sectors.json), written from the public SIC manual."""
    try:
        with open(os.path.join(ROOT, "tools", "sic_sectors.json")) as fh:
            return json.load(fh)["ranges"]
    except (OSError, ValueError, KeyError):
        return []

def sector_of(sic, table=None):
    """Sector for a SIC code: the first range in the table that contains it."""
    table = table if table is not None else sectors()
    try: c = int(sic)
    except (TypeError, ValueError): return ""
    return next((s for lo, hi, s in table if lo <= c <= hi), "")

def short_ind(desc):
    """SEC industry descriptions are upper case with abbreviations: make them readable."""
    if not desc: return ""
    words = desc.replace("&", "and").split()
    keep = {"REIT", "REITs", "TV", "US", "II"}
    out = []
    for w in words:
        out.append(w if w in keep else w.capitalize() if out == [] else w.lower())
    s = " ".join(out)
    for a, b in ((", nec", ""), (" (no manufacturing)", ""), ("Services-", "Services: "), ("Wholesale-", "Wholesale: "),
                 ("Retail-", "Retail: "), ("services-", "services: "), ("wholesale-", "wholesale: "), ("retail-", "retail: ")):
        s = s.replace(a, b)
    return s.strip(" ,")

# Plainer names for SEC industry codes whose official wording reads oddly today. Same code, same group: only the label
# changes (for example Netflix's 7841 is still "video tape rental" in the SEC's 1987 code list).
PLAIN = {
    "7370": "Internet, data processing and programming", "7371": "Computer programming services",
    "7372": "Software", "7374": "Data processing and hosting", "7373": "IT systems design and integration",
    "5961": "Online and mail-order retail", "7841": "Video streaming and rental",
    "3559": "Specialty industrial machinery", "7389": "Business services", "6199": "Financial services",
    "6798": "Real estate investment trusts (REITs)", "4813": "Telephone and internet communications",
    "3663": "Radio, TV and wireless communications equipment",
}
# Companies whose SEC code no longer describes their business, moved to a group Keel names itself. Kept short and
# published in the methodology. Chipmaking-equipment makers are filed under machinery, optics, test instruments or
# chips; together they are one industry.
SEMI_EQUIP = {"707549", "319201", "6951", "97210", "937966", "1113232", "1680062", "103145", "21535", "704532",
              "1109345", "1109138", "1039399", "56978", "1275014", "1652535"}
GROUPS = {c: ("3674", "Semiconductor equipment") for c in SEMI_EQUIP}

def classify(cik, meta):
    """(SIC code used for the sector, readable industry name) for a company."""
    cik = str(cik or "")
    if cik in GROUPS:
        return GROUPS[cik]
    sic = (meta or {}).get("sic") or ""
    return sic, PLAIN.get(sic) or short_ind((meta or {}).get("ind"))

def next_report(ed, today=None):
    """The next earnings report, estimated from the one a year earlier (+52 weeks, same weekday). ed: newest first.
    Returns [date, when, "est"] or None. Only dates within the next 90 days."""
    today = today or dt.date.today()
    best = None
    for d, when in ed:
        try:
            nd = dt.date.fromisoformat(d) + dt.timedelta(weeks=52)
        except ValueError:
            continue
        if today <= nd <= today + dt.timedelta(days=90) and (best is None or nd < best[0]):
            # skip if a report already came out in the 60 days before the estimate (it moved earlier)
            if any(abs((dt.date.fromisoformat(x) - nd).days) < 60 and dt.date.fromisoformat(x) <= today for x, _ in ed):
                continue
            best = (nd, when)
    return [best[0].isoformat(), best[1], "est"] if best else None
