"""
Keel insider buying: open-market purchases by company officers and directors (SEC Form 4).

Each morning, the SEC's daily filing index for the last session lists every Form 4. We read
only the ones filed for companies we score (about 400 a day), keep the open-market purchases
(transaction code "P") and drop everything else (grants, option exercises, sales).

Kept in site/insiders.json for 90 days:
  {"days": ["2026-12-04", ...], "buys": [[ticker, date, name, title, shares, price, owner CIK], ...]}
  (rows before Dec 12, 2026 have no owner CIK)

The same filings carry the freshest public-domain prices there are: what insiders paid or got per share, filed within
two business days. site/f4px.json keeps them for 90 days (secprices.py turns them into each stock's newest one):
  {"days": [...], "c": {ticker: {trade date: {code: [shares, dollars]}}}}
  codes: F = shares withheld for tax (valued at the market price), S = sale, P = purchase
"""
import concurrent.futures as cf, datetime as dt, html, json, os, re, time, urllib.request

KEEP_DAYS = 90

def _get(url, ua, tries=3):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": ua}), timeout=40) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            time.sleep(2 * (i + 1))
        except Exception:
            time.sleep(2 * (i + 1))
    return None

def _tag(x, name):
    m = re.search(rf"<{name}>\s*(?:<value>)?\s*(.*?)\s*(?:</value>)?\s*</{name}>", x, re.S)
    return html.unescape(m.group(1).strip()) if m else None

def issuer(txt):
    """(CIK, trading symbol) of the company whose shares were traded. The SEC's index lists a Form 4 under its owner
    too, so a filing found under Blackstone may be about a fund Blackstone bought into."""
    c = _tag(txt or "", "issuerCik") or ""
    return (int(c) if c.isdigit() else None), _tag(txt or "", "issuerTradingSymbol") or ""

_norm = lambda s: re.sub(r"[^A-Z0-9]", "", s.upper().split(":")[-1])
_COMMON = re.compile(r"common|class a|ordinary|share|stock", re.I)
_OTHER = re.compile(r"prefer|warrant|unit|note|option|right", re.I)

def trades(txt, ticker, filed):
    """Per-share prices in one Form 4: [(trade date, code, shares, price)], common stock of `ticker` only."""
    if _norm(issuer(txt)[1]) != _norm(ticker): return []
    out = []
    for tr in re.findall(r"<nonDerivativeTransaction>(.*?)</nonDerivativeTransaction>", txt or "", re.S):
        code, kind = _tag(tr, "transactionCode"), _tag(tr, "securityTitle") or ""
        if code not in ("F", "S", "P") or not _COMMON.search(kind) or _OTHER.search(kind): continue
        d = (_tag(tr, "transactionDate") or "")[:10]
        try: sh, px = _num(tr, "transactionShares"), _num(tr, "transactionPricePerShare")
        except ValueError: continue
        if sh > 0 and px > 0 and d and d <= filed: out.append((d, code, sh, px))
    return out

def _num(tr, name):
    m = re.search(rf"<{name}>.*?<value>\s*([^<]*?)\s*</value>", tr, re.S)
    return float(m.group(1)) if m and m.group(1) else 0.0

def add_trades(store, ticker, rows):
    for d, code, sh, px in rows:
        x = store.setdefault("c", {}).setdefault(ticker, {}).setdefault(d, {}).setdefault(code, [0, 0])
        x[0] = round(x[0] + sh, 2); x[1] = round(x[1] + sh * px, 2)

def parse(txt):
    """Open-market purchases in one Form 4: [(name, title, shares, price, date, owner CIK)]."""
    m = re.search(r"<XML>(.*?)</XML>", txt or "", re.S)
    if not m:
        return []
    x = m.group(1)
    name = _tag(x, "rptOwnerName") or ""
    ocik = _tag(x, "rptOwnerCik") or ""
    title = _tag(x, "officerTitle") or ("Director" if _tag(x, "isDirector") in ("1", "true") else
                                        "10% owner" if _tag(x, "isTenPercentOwner") in ("1", "true") else "Insider")
    out = []
    for tr in re.findall(r"<nonDerivativeTransaction>(.*?)</nonDerivativeTransaction>", x, re.S):
        if _tag(tr, "transactionCode") != "P":
            continue
        try:
            sh = float(_tag(tr, "transactionShares") or 0)
            px = float(_tag(tr, "transactionPricePerShare") or 0)
        except ValueError:
            continue
        d = _tag(tr, "transactionDate") or ""
        if sh > 0 and px > 0:
            out.append((name.title() if name.isupper() else name, title, round(sh), round(px, 4), d[:10], ocik.lstrip("0")))
    return out

def day_index(day, ua):
    """The day's Form 4 filings as [(cik, file name)], or None if the SEC hasn't published the day (holiday, or not yet).
    The SEC stopped publishing form.YYYYMMDD.idx after Dec 4, 2026; index.YYYYMMDD.json and company.YYYYMMDD.idx
    carry the same rows. Try the JSON first, then the two text indexes."""
    q = (day.month - 1) // 3 + 1
    base = f"https://www.sec.gov/Archives/edgar/daily-index/{day.year}/QTR{q}/"
    txt = _get(base + f"index.{day:%Y%m%d}.json", ua)
    if txt:
        try:
            return [(int(r["cik"]), r["fileName"]) for r in json.loads(txt) if r.get("formType") == "4" and r.get("fileName")]
        except (ValueError, KeyError, TypeError):
            pass
    for name in (f"form.{day:%Y%m%d}.idx", f"company.{day:%Y%m%d}.idx"):
        txt = _get(base + name, ua)
        if not txt:
            continue
        out = []
        for line in txt.splitlines():
            f = re.split(r"\s{2,}", line.strip())
            # form.idx: form, company, cik, date, file; company.idx: company, form, cik, date, file
            if len(f) >= 5 and f[-1].startswith("edgar/") and "4" in (f[0], f[1]) and f[-3].isdigit():
                out.append((int(f[-3]), f[-1]))
        return out
    return None

def update(path_or_obj, cik2t, ua, upto=None, max_days=5, workers=4, log=print, px=None):
    """Add any trading days not yet read (up to max_days back), then trim to KEEP_DAYS. Prices go to `px` (f4px.json)."""
    px = px if px is not None else {}
    pdays = set(px.setdefault("days", []))
    I = path_or_obj if isinstance(path_or_obj, dict) else _load(path_or_obj)
    upto = upto or dt.date.today() - dt.timedelta(days=1)
    seen = set(I["days"])
    todo = []
    d = upto
    while len(todo) < max_days and d > upto - dt.timedelta(days=max_days * 2 + 4):
        if d.weekday() < 5 and (d.isoformat() not in seen or d.isoformat() not in pdays):
            todo.append(d)
        d -= dt.timedelta(days=1)
    for day in sorted(todo):
        idx = day_index(day, ua)
        if idx is None:
            continue  # holiday or not published yet
        files = sorted({(cik, fn) for cik, fn in idx if cik in cik2t})
        t0 = time.time()
        def one(item):
            cik, fn = item
            time.sleep(0.15)  # keep well under the SEC's 10 requests a second
            txt = _get("https://www.sec.gov/Archives/" + fn, ua)
            if issuer(txt)[0] != cik: return cik2t[cik], [], []      # this company is the owner, not the stock traded
            return cik2t[cik], parse(txt), trades(txt, cik2t[cik], day.isoformat())
        n = 0
        with cf.ThreadPoolExecutor(workers) as ex:
            for t, buys, tr in ex.map(one, files):
                if day.isoformat() not in pdays: add_trades(px, t, tr)
                if day.isoformat() in seen: continue
                for name, title, sh, each, td, ocik in buys:
                    # a transaction date after the filing day is a typo in the filing: use the filing day
                    I["buys"].append([t, td if td and td <= day.isoformat() else day.isoformat(), name, title, sh, each, ocik])
                    n += 1
        I["days"].append(day.isoformat()); px["days"].append(day.isoformat())
        log(f"  insiders {day}: {len(files)} filings, {n} purchases ({time.time() - t0:.0f}s)")
    cutoff = (upto - dt.timedelta(days=KEEP_DAYS)).isoformat()
    I["days"] = sorted(x for x in set(I["days"]) if x >= cutoff)
    px["days"] = sorted(x for x in set(px["days"]) if x >= cutoff)
    px["c"] = {t: k for t, v in px.get("c", {}).items() if (k := {d: x for d, x in v.items() if d >= cutoff})}
    today = dt.date.today().isoformat()
    uniq = {tuple(b) for b in I["buys"] if cutoff <= b[1] <= today}   # drop filing typos dated in the future
    I["buys"] = sorted(uniq, key=lambda b: (b[1], b[0]), reverse=True)
    return I

def clean(I, closes, sec_symbol, near):
    """Once (Dec 26, 2026): drop purchases recorded under the buyer instead of the company bought. They are entities'
    purchases ("10% owner") at a price nowhere near the SEC's close for the stock at the time."""
    if I.get("cleaned"): return 0
    def wrong(b):
        k = sec_symbol(b[0], closes); s = closes[k] if k else None
        if not s or b[3] != "10% owner": return False
        c = near(s, b[1], 12)
        if c: return not 1 / 1.6 <= b[5] / c <= 1.6
        return b[1] > max(s) and not 1 / 2.5 <= b[5] / s[max(s)] <= 2.5     # newer than the SEC's closes: a wider margin
    n = len(I["buys"]); I["buys"] = [b for b in I["buys"] if not wrong(b)]; I["cleaned"] = "2026-12-26"
    return n - len(I["buys"])

def _load(p):
    try:
        if p.startswith("http"):
            with urllib.request.urlopen(urllib.request.Request(p, headers={"User-Agent": "Keel"}), timeout=60) as r:
                return json.loads(r.read())
        with open(p) as fh:
            return json.load(fh)
    except Exception:
        return {"days": [], "buys": []}

def summary(I, tickers, today, window=30):
    """Per stock over the last `window` days: [buyers, dollars, last date]."""
    cutoff = (today - dt.timedelta(days=window)).isoformat()
    out = {}
    for b in I["buys"]:
        t, d, name, title, sh, px = b[:6]
        if d >= cutoff and t in tickers:
            s = out.setdefault(t, [set(), 0.0, d])
            s[0].add(name); s[1] += sh * px; s[2] = max(s[2], d)
    return {t: [len(v[0]), round(v[1]), v[2]] for t, v in out.items()}

def save(I, path):
    with open(path + ".tmp", "w") as fh:
        json.dump(I, fh, separators=(",", ":"))
    os.replace(path + ".tmp", path)
