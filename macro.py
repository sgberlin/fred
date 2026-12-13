"""
Keel market data for the finance lenses: daily series from the Federal Reserve Bank of St. Louis (FRED), which
republishes the Treasury, Federal Reserve and ICE figures. No key needed (the public CSV download).

  DGS3MO, DGS2, DGS10   Treasury yields, 3 months, 2 and 10 years (%)
  DFII10                10-year Treasury real yield, TIPS (%)
  BAMLH0A0HYM2          high-yield corporate bond spread over Treasuries (percentage points, ICE BofA)
  DTWEXBGS              the dollar against a broad basket of currencies (index)
  DCOILWTICO            oil, West Texas Intermediate ($ a barrel)
  INDPRO, PERMIT, ICSA  industrial production, building permits, weekly jobless claims (Cycle Compass: growth)
  CPIAUCSL              consumer prices (Cycle Compass: inflation)

  python macro.py site      -> site/macro.json {"asOf", "s": {id: [[date, value], ...]}} (last ~3 years)
Keeps the previous file if FRED can't be reached.
"""
import csv, datetime as dt, io, json, os, sys, time, urllib.request

SERIES = ["DGS3MO", "DGS2", "DGS10", "DFII10", "BAMLH0A0HYM2", "DTWEXBGS", "DCOILWTICO", "INDPRO", "PERMIT", "ICSA", "CPIAUCSL"]

def fetch(sid, start):
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}&cosd={start}"
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "curl/8.5.0"}), timeout=60) as r:
                rows = list(csv.reader(io.StringIO(r.read().decode())))
            out = []
            for d, v in rows[1:]:
                try: out.append([d, round(float(v), 4)])
                except ValueError: pass   # "." marks a holiday
            return out
        except Exception:
            time.sleep(3 * (i + 1))
    return None

def main(site):
    path = os.path.join(site, "macro.json")
    try: old = json.load(open(path))
    except Exception: old = {"s": {}}
    start = (dt.date.today() - dt.timedelta(days=4 * 366)).isoformat()   # 4 years: a year-on-year change needs a year before the 3 shown
    s, got = dict(old.get("s") or {}), 0
    for sid in SERIES:
        x = fetch(sid, start)
        if x: s[sid] = x; got += 1
    if not got:
        print("macro: FRED unreachable, kept the last data", flush=True); return
    with open(path, "w") as fh:
        json.dump({"asOf": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "s": s}, fh, separators=(",", ":"))
    last = {k: v[-1] for k, v in s.items() if v}
    print("macro: " + ", ".join(f"{k} {v[1]} ({v[0]})" for k, v in last.items()), flush=True)

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "site")
