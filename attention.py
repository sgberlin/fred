"""
Keel attention: how many people are reading each company's Wikipedia article, and whether that
is spiking. A sudden jump in readers often comes with news, earnings surprises or a stock that is
about to be talked about. Attention isn't good or bad, so it isn't part of the score: it is
shown as a signal.

Free, no key: Wikimedia's pageview statistics. Stocks are matched to articles once (Wikipedia
search, limited to articles with a company infobox and checked against the company name), kept
in site/wikimap.json, and only new stocks are looked up on later runs. Wikimedia asks for a
descriptive User-Agent and polite request rates; we stay at about one request a second.
"""
import concurrent.futures as cf, datetime as dt, json, os, re, time, urllib.parse, urllib.request

UA = os.environ.get("WIKI_USER_AGENT") or ("KeelStockScanner/1.0 (" + (os.environ.get("SEC_USER_AGENT") or "contact@example.com") + ")")
STOP = {"inc", "corp", "corporation", "company", "co", "holdings", "holding", "group", "plc", "ltd", "limited", "the",
        "nv", "sa", "se", "ag", "class", "common", "stock", "shares", "ordinary", "american", "depositary", "and", "of",
        "technologies", "international", "bancorp", "financial", "trust"}

def _get(url, tries=5):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=30) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code == 429:
                time.sleep(10 * (i + 1)); continue
            time.sleep(2 * (i + 1))
        except Exception:
            time.sleep(2 * (i + 1))
    return None

def _words(s):
    return {w for w in re.findall(r"[a-z0-9]+", s.lower()) if w not in STOP and len(w) > 1}

def _search(q):
    d = _get("https://en.wikipedia.org/w/api.php?action=query&list=search&format=json&srlimit=3&srprop=&srsearch="
             + urllib.parse.quote(q))
    return [h["title"] for h in ((d or {}).get("query") or {}).get("search", [])]

def find_article(name, ticker):
    """Best Wikipedia title for a company, or None. Only accept a title that shares a real word with the name."""
    want = _words(name)
    if not want:
        return None
    for q in (f'{name} hastemplate:"Infobox company"', f'{name} {ticker} company'):
        for title in _search(q):
            if want & _words(title.split("(")[0]):
                return title
        time.sleep(1.1)
    return None

def update_map(wmap, stocks, budget=500, log=print):
    """stocks: [(ticker, name)], largest first. Looks up at most `budget` stocks not yet tried."""
    todo = [(t, n) for t, n in stocks if t not in wmap][:budget]
    t0 = time.time()
    for k, (t, n) in enumerate(todo, 1):
        wmap[t] = find_article(n, t) or ""      # "" = looked, not found (retried after 30 days by clearing)
        time.sleep(1.1)
        if k % 50 == 0:
            log(f"    matched {k}/{len(todo)} ({time.time() - t0:.0f}s)")
    log(f"  wikipedia: {sum(1 for v in wmap.values() if v)} stocks matched, {len(todo)} looked up this run")
    return wmap

def views(title, days=63):
    end = dt.date.today() - dt.timedelta(days=1)
    start = end - dt.timedelta(days=days - 1)
    d = _get("https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user/"
             f"{urllib.parse.quote(title.replace(' ', '_'), safe='')}/daily/{start:%Y%m%d}/{end:%Y%m%d}")
    if not d:
        return None
    return [it["views"] for it in d.get("items", [])]

def build(wmap, workers=4, log=print):
    """{ticker: [avg daily readers last 7 days, ratio vs the 8 weeks before, 30-day sparkline 0-99]}"""
    items = [(t, a) for t, a in wmap.items() if a]
    out, t0 = {}, time.time()
    def one(item):
        t, a = item
        time.sleep(0.3)
        return t, views(a)
    with cf.ThreadPoolExecutor(workers) as ex:
        for t, v in ex.map(one, items):
            if not v or len(v) < 30:
                continue
            last7 = sum(v[-7:]) / 7
            base = sum(v[:-7]) / max(1, len(v) - 7)
            pts = v[-30:]
            lo, hi = min(pts), max(pts)
            out[t] = [round(last7), round(last7 / base, 2) if base >= 20 else None,
                      [round((p - lo) / ((hi - lo) or 1) * 99) for p in pts]]
    log(f"  attention for {len(out)} stocks ({time.time() - t0:.0f}s)")
    return out

def load(p):
    try:
        if p.startswith("http"):
            with urllib.request.urlopen(urllib.request.Request(p, headers={"User-Agent": "Keel"}), timeout=60) as r:
                return json.loads(r.read())
        with open(p) as fh:
            return json.load(fh)
    except Exception:
        return {}
