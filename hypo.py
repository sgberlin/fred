"""Keel Hypothetical: price history for "what if I had bought..." scenarios, from the SEC's public-domain closes.

Source: the SEC's fails-to-deliver files (https://www.sec.gov/data-research/sec-markets-data/fails-deliver-data). For
each security with a failed delivery on a settlement date they give the previous trading day's close. Prices are in
the files from 2007 on (older files have none); 2007 to mid-2009 come as quarterly files, then two files a month.
A stock shows up only on days it had fails, so some months have no price.

Securities are followed by CUSIP, not ticker, so a reused ticker can't mix two companies; the current ticker comes
from the newest files. A CUSIP usually changes at a reverse split or a merger, so such a history starts there.

Splits: the files aren't adjusted. Keel takes the split ratios companies report in their XBRL filings (us-gaap
StockholdersEquityNoteStockSplitConversionRatio1), for every company at once from the SEC's frames API and company by
company where a jump is unexplained, and matches each reported split to the price drop of that size near the date it
was reported. A jump that looks like a split (2, 3, 4, 5, 10... or the inverse, within 3% over under 20 days, or 3x
and more month to month) that no filing reports is flagged and left as it is for a stock: a real 50% fall looks
exactly like a 2-for-1 split. Funds file no ratios; for the index funds on Keel's ETF list (none leveraged) such a
jump is taken as a split, since a broad index fund doesn't halve in a few weeks.

Covered: the stocks Keel rates and the ETFs it scores (SPY serves as the free S&P 500 benchmark).
Prices only, dividends not included.

  HYPO_SECONDS=900 python hypo.py site
    store: site/hyp_store.json (private): {"files": [...], "c": {cusip: {...}}, "targets": {...}, "sf": {cik: {"at", "v"}}, "fr": {frame: [[cik, end, ratio]]}}
    output: site/hyp/<TICKER>.json {"t", "m": [[YYYY-MM-DD, close], ...] month by month, then every price in the last
            400 days, split-adjusted; "s": splits applied; "f": unconfirmed jumps;
            "sp": fund splits taken from the price pattern; "from"}, site/hyp/index.json
"""
import datetime as dt, io, json, os, re, sys, time, urllib.error, urllib.request, zipfile
import status

UA = os.environ.get("SEC_USER_AGENT") or "KeelRatings/1.0 info@keelratings.com"
PAGE = "https://www.sec.gov/data-research/sec-markets-data/fails-deliver-data"
BUDGET = float(os.environ.get("HYPO_SECONDS", "240"))
RECENT = 400
SPLITS = (2, 3, 4, 5, 6, 7, 8, 10, 15, 20, 25, 30, 40, 50, 100, 1.5)
CONCEPT = "us-gaap/StockholdersEquityNoteStockSplitConversionRatio1"

def get(url, js=False):
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "identity"}), timeout=120) as r:
                b = r.read()
            time.sleep(0.15)
            return json.loads(b) if js else b
        except urllib.error.HTTPError as e:
            if e.code in (403, 404): return None
            time.sleep(2 + 3 * i)
        except Exception:
            time.sleep(2 + 3 * i)
    return None

def file_list():
    page = (get(PAGE) or b"").decode("latin-1")
    links = sorted(set(re.findall(r'href="(/files/[^"]*?(?:cnsfails\d{6}[ab]|cnsp_sec_fails_\d{4}q\d)\.zip)"', page)))
    def key(u):
        m = re.search(r"cnsfails(\d{4})(\d{2})([ab])", u)
        if m: return f"{m.group(1)}-{m.group(2)}-{'1' if m.group(3) == 'a' else '2'}"
        m = re.search(r"cnsp_sec_fails_(\d{4})q(\d)", u)
        return f"{m.group(1)}-{(int(m.group(2)) - 1) * 3 + 1:02d}-0"
    return sorted(((key(u), u) for u in links), key=lambda x: x[0])

def rows(raw):
    """[(price date, cusip, symbol, close)] from one file (a quarterly file holds three monthly text files)."""
    out = []
    z = zipfile.ZipFile(io.BytesIO(raw))
    for n in sorted(z.namelist()):
        for line in z.read(n).decode("latin-1").splitlines()[1:]:
            p = line.split("|")
            if len(p) < 6: continue
            try:
                d = dt.date(int(p[0][:4]), int(p[0][4:6]), int(p[0][6:8])); px = float(p[5])
            except ValueError:
                continue
            if px <= 0: continue
            out.append((status.prev_trading(d).isoformat(), p[1].strip(), p[2].strip().upper().replace("/", "-").replace(".", "-"), px))
    out.sort()
    return out

def split_k(r):
    """The split factor a price ratio new/old matches, or None (2-for-1: r = 0.5 -> 2; 1-for-10: r = 10 -> 0.1)."""
    for k in SPLITS:
        if abs(r * k - 1) <= 0.03: return k
        if abs(r / k - 1) <= 0.03: return 1 / k
    return None

def main(site):
    t0 = time.time(); today = dt.date.today()
    sp = os.path.join(site, "hyp_store.json")
    try: S = json.load(open(sp))
    except Exception: S = {"files": [], "c": {}, "targets": {}, "sf": {}}
    files = file_list()
    if not files:
        print("hypo: SEC file list not reachable, skipped", flush=True); return
    # what to follow: Keel's rated stocks and scored ETFs, by the CUSIP their ticker has in the newest files
    want = set()
    try: want |= {r[0] for r in json.load(open(os.path.join(site, "scores.json")))["rows"]}
    except Exception: pass
    try:
        E = json.load(open(os.path.join(site, "etfs.json")))
        want |= set((E.get("v") or E.get("etfs") or {}).keys()) if isinstance(E, dict) else set()
    except Exception: pass
    want |= {"SPY", "QQQ", "DIA", "IWM"}
    T = S["targets"]
    for _, u in files[-4:]:
        raw = get("https://www.sec.gov" + u)
        if not raw: continue
        for d, cus, sym, px in rows(raw):
            if sym in want: T[cus] = sym                       # the newest file wins
    C = S["c"]; done = set(S["files"]); n_new = 0
    cut = (today - dt.timedelta(days=RECENT)).isoformat()
    for k, u in files:                                         # oldest first, so jumps are seen in order
        if u in done and k < files[-3][0]: continue
        if time.time() - t0 > BUDGET: break
        raw = get("https://www.sec.gov" + u)
        if not raw: continue
        try: rs = rows(raw)
        except zipfile.BadZipFile: continue
        for d, cus, sym, px in rs:
            if cus not in T: continue
            c = C.setdefault(cus, {"m": {}, "r": {}, "j": [], "last": None})
            last = c["last"]
            if last and d <= last[0]:
                if d == last[0]: continue
                c["r"][d] = px if d >= cut else c["r"].get(d)    # a re-read file: keep the record, don't re-test jumps
                continue
            if last and (dt.date.fromisoformat(d) - dt.date.fromisoformat(last[0])).days <= 20:
                kk = split_k(px / last[1])
                if kk and abs(px / last[1] - 1) > 0.25 and [d, kk] not in c["j"]: c["j"].append([d, kk])
            c["last"] = [d, px]
            c["m"][d[:7]] = [d, px]
            if d >= cut: c["r"][d] = px
        if u not in done: done.add(u); n_new += 1
    S["files"] = sorted(done)
    for c in C.values(): c["r"] = {d: p for d, p in c["r"].items() if p is not None and d >= cut}
    # the split ratios companies report in their filings: every company at once from the XBRL frames (about 160
    # requests, cached; the last two years refreshed weekly), and company by company for any stock with an unexplained jump
    try:
        F = json.load(open(os.path.join(site, "fundamentals.json")))
        cik = {r[0]: int(r[9]) for r in F["rows"] if len(r) > 9 and r[9]}
    except Exception: cik = {}
    FR = S.setdefault("fr", {}); FRAT = S.setdefault("fr_at", {})
    for y in range(2009, today.year + 1):
        for f in [f"CY{y}"] + [f"CY{y}Q{q}{i}" for q in range(1, 5) for i in ("", "I")]:
            if f in FR and (y < today.year - 1 or FRAT.get(f, "") >= (today - dt.timedelta(days=7)).isoformat()): continue
            if time.time() - t0 > BUDGET + 60: break
            j = get(f"https://data.sec.gov/api/xbrl/frames/{CONCEPT}/pure/{f}.json", js=True)
            FR[f] = [[x["cik"], x["end"], x["val"]] for x in (j or {}).get("data", [])]; FRAT[f] = today.isoformat()
    FACTS = {}
    for L in FR.values():
        for c_, e, v in L: FACTS.setdefault(c_, set()).add((e, v))
    SF = S["sf"]
    for k_, v_ in list(SF.items()):
        if isinstance(v_, list): SF[k_] = {"at": today.isoformat(), "v": v_}
    def facts_of(t):
        if t not in cik: return []
        return sorted(FACTS.get(cik[t], set()) | {tuple(x) for x in SF.get(str(cik[t]), {}).get("v", [])})
    D = dt.date.fromisoformat
    try: FUNDS = set(json.load(open(os.path.join(site, "etfs.json")))["v"])   # Keel's list: index funds, none leveraged
    except Exception: FUNDS = set()
    def clusters(fs):
        """one entry per split: (ratio >= 1, first and last period end that reports it)"""
        by = {}
        for e, v in fs:
            if not v or v <= 0 or abs(v - 1) < 0.2: continue
            by.setdefault(round(v if v >= 1 else 1 / v, 4), []).append(e)
        out = []
        for v, ends in by.items():
            ends = sorted(set(ends)); cl = [ends[0]]
            for e in ends[1:]:
                if (D(e) - D(cl[-1])).days > 400: out.append((v, cl[0], cl[-1])); cl = [e]
                else: cl.append(e)
            out.append((v, cl[0], cl[-1]))
        return out
    def build(cus, c, t):
        pts = {d: p for d, p in c["m"].values() if d < cut}
        pts.update(c["r"])
        ser = sorted(pts.items())
        conf, used = [], set()
        for v, e0, e1 in sorted(clusters(facts_of(t)), key=lambda x: x[1]):
            lo, hi, best = D(e0) - dt.timedelta(days=400), D(e1) + dt.timedelta(days=125), None
            for i in range(1, len(ser)):
                d = D(ser[i][0])
                if i in used or not lo <= d <= hi or (d - D(ser[i - 1][0])).days > 70: continue
                r = ser[i][1] / ser[i - 1][1]
                for k in (v, 1 / v):
                    err = abs(r * k - 1)
                    if err <= 0.35 and abs(r - 1) > 0.2:
                        sc = err + abs((d - D(e0)).days) / 3650
                        if not best or sc < best[0]: best = (sc, i, k)
            if best: used.add(best[1]); conf.append([ser[best[1]][0], round(best[2], 6)])
        # jumps that look like a split but no filing confirms: flagged, never adjusted
        cand = [[d, k] for d, k in c["j"]]
        for i in range(1, len(ser)):                         # month to month: only moves no ordinary month makes (3x and more)
            if (D(ser[i][0]) - D(ser[i - 1][0])).days > 45: continue
            r = ser[i][1] / ser[i - 1][1]
            for k in SPLITS:
                if k >= 3 and (abs(r * k - 1) <= 0.05 or abs(r / k - 1) <= 0.05): cand.append([ser[i][0], k if r < 1 else round(1 / k, 6)]); break
        flag = []
        for d, k in sorted(cand):
            if max(k, 1 / k) < 1.9: continue                    # a 3-for-2 ratio is too close to a real big move
            if any(abs((D(d) - D(x)).days) <= 60 for x, _ in conf + flag): continue
            flag.append([d, k])
        if t in FUNDS and flag:                              # a broad, unleveraged index fund doesn't halve in a few weeks: a split
            return ser, sorted(conf + flag), [], flag
        return ser, sorted(conf), flag, []
    # look up, company by company, the stocks whose jumps the frames don't explain
    need = []
    for cus, c in C.items():
        t = T.get(cus)
        if t in cik and c["last"] and SF.get(str(cik[t]), {}).get("at", "") < (today - dt.timedelta(days=30)).isoformat() and build(cus, c, t)[2]: need.append(cik[t])
    for k_ in sorted(set(need)):
        if time.time() - t0 > BUDGET + 240: break
        j = get(f"https://data.sec.gov/api/xbrl/companyconcept/CIK{k_:010d}/{CONCEPT}.json", js=True)
        SF[str(k_)] = {"at": today.isoformat(), "v": sorted({(u["end"], u["val"]) for u in ((j or {}).get("units") or {}).get("pure", [])})}
    json.dump(S, open(sp, "w"), separators=(",", ":"))
    # one file per ticker, split-adjusted where confirmed
    out_dir = os.path.join(site, "hyp"); os.makedirs(out_dir, exist_ok=True)
    idx = {}
    for cus, c in C.items():
        t = T.get(cus)
        if not t or not c["last"]: continue
        ser, conf, flag, seen = build(cus, c, t)
        if len(ser) < 2: continue
        adj = []
        for d, p in ser:
            f = 1.0
            for sd, kk in conf:
                if d < sd: f *= kk                           # before a 2-for-1 split, one old share = 2 new ones
            adj.append([d, round(p / f, 4)])
        if t in idx and idx[t]["from"] < adj[0][0]: continue    # two CUSIPs for one ticker: keep the longer history
        json.dump({"t": t, "m": adj, "s": conf, "f": flag, "sp": seen, "from": adj[0][0], "to": adj[-1][0]},
                  open(os.path.join(out_dir, f"{t}.json"), "w"), separators=(",", ":"))
        idx[t] = {"from": adj[0][0], "to": adj[-1][0], "n": len(adj), "f": len(flag)}
    for f in os.listdir(out_dir):
        if f.endswith(".json") and f != "index.json" and f[:-5] not in idx: os.remove(os.path.join(out_dir, f))
    todo = [u for _, u in files if u not in done]
    json.dump({"asOf": today.isoformat(), "pending": len(todo), "source": "SEC fails-to-deliver data (closing prices, public domain)", "v": idx},
              open(os.path.join(out_dir, "index.json"), "w"), separators=(",", ":"))
    print(f"hypo: {len(idx)} histories ({sum(1 for v in idx.values() if v['from'] < '2010')} from before 2010), {n_new} new files, "
          f"{len(todo)} still to read, {len(FACTS)} companies' split ratios, {sum(1 for v in idx.values() if v['f'])} with an unconfirmed jump ({time.time() - t0:.0f}s)", flush=True)

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "site")
