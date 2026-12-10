"""
Keel insider buying: open-market purchases by company officers and directors (SEC Form 4).

Each morning, the SEC's daily filing index for the last session lists every Form 4. We read
only the ones filed for companies we score (about 400 a day), keep the open-market purchases
(transaction code "P") and drop everything else (grants, option exercises, sales).

Kept in site/insiders.json for 90 days:
  {"days": ["2026-12-04", ...], "buys": [[ticker, date, name, title, shares, price], ...]}
"""
import concurrent.futures as cf, datetime as dt, json, os, re, time, urllib.request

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
    return m.group(1).strip() if m else None

def parse(txt):
    """Open-market purchases in one Form 4: [(name, title, shares, price, date)]."""
    m = re.search(r"<XML>(.*?)</XML>", txt or "", re.S)
    if not m:
        return []
    x = m.group(1)
    name = _tag(x, "rptOwnerName") or ""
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
            out.append((name.title() if name.isupper() else name, title, round(sh), round(px, 4), d[:10]))
    return out

def day_index(day, ua):
    q = (day.month - 1) // 3 + 1
    return _get(f"https://www.sec.gov/Archives/edgar/daily-index/{day.year}/QTR{q}/form.{day:%Y%m%d}.idx", ua)

def update(path_or_obj, cik2t, ua, upto=None, max_days=5, workers=4, log=print):
    """Add any trading days not yet read (up to max_days back), then trim to KEEP_DAYS."""
    I = path_or_obj if isinstance(path_or_obj, dict) else _load(path_or_obj)
    upto = upto or dt.date.today() - dt.timedelta(days=1)
    seen = set(I["days"])
    todo = []
    d = upto
    while len(todo) < max_days and d > upto - dt.timedelta(days=max_days * 2 + 4):
        if d.weekday() < 5 and d.isoformat() not in seen:
            todo.append(d)
        d -= dt.timedelta(days=1)
    for day in sorted(todo):
        idx = day_index(day, ua)
        if idx is None:
            continue  # holiday or not published yet
        files = []
        for line in idx.splitlines():
            if line.startswith("4 "):
                p = line.split()
                try:
                    cik = int(p[-3])
                except ValueError:
                    continue
                if cik in cik2t:
                    files.append((cik2t[cik], p[-1]))
        t0 = time.time()
        def one(item):
            t, fn = item
            time.sleep(0.15)  # keep well under the SEC's 10 requests a second
            return t, parse(_get("https://www.sec.gov/Archives/" + fn, ua))
        n = 0
        with cf.ThreadPoolExecutor(workers) as ex:
            for t, buys in ex.map(one, files):
                for name, title, sh, px, td in buys:
                    I["buys"].append([t, td or day.isoformat(), name, title, sh, px])
                    n += 1
        I["days"].append(day.isoformat())
        log(f"  insiders {day}: {len(files)} filings, {n} purchases ({time.time() - t0:.0f}s)")
    cutoff = (upto - dt.timedelta(days=KEEP_DAYS)).isoformat()
    I["days"] = sorted(x for x in set(I["days"]) if x >= cutoff)
    uniq = {tuple(b) for b in I["buys"] if b[1] >= cutoff}
    I["buys"] = sorted(uniq, key=lambda b: (b[1], b[0]), reverse=True)
    return I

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
    for t, d, name, title, sh, px in I["buys"]:
        if d >= cutoff and t in tickers:
            s = out.setdefault(t, [set(), 0.0, d])
            s[0].add(name); s[1] += sh * px; s[2] = max(s[2], d)
    return {t: [len(v[0]), round(v[1]), v[2]] for t, v in out.items()}

def save(I, path):
    with open(path + ".tmp", "w") as fh:
        json.dump(I, fh, separators=(",", ":"))
    os.replace(path + ".tmp", path)
