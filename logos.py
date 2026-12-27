"""Company logos that are in the public domain, so a stock shows its mark instead of a letter where that is free.

Rules (owner's decision, Dec 13, 2026):
  - Only images that carry no copyright: Wikimedia Commons files licensed "pd" (in the US, logos made only of
    text and simple shapes are not copyrightable: PD-textlogo, PD-ineligible) or CC0. Checked from each
    file's own license data at every run; anything else gets the letter tile.
  - Used only to identify the company, small and the same size everywhere, next to its name (nominative use;
    Keel isn't affiliated with or endorsed by any company, as the footer says). Remove on any owner's request:
    add the ticker to logos/blocked.json.
  - Square tiles (lists) take only compact marks: squeezed into a square, a wide word-mark can't be read. Wide marks
    get their own file and show at full width where there's room, in the header of a stock's page and panel.

How: Wikidata links a company's SEC Central Index Key (P5531) to its logo images (P154) and small icon (P8972);
Commons says each file's license. Every image is re-encoded here: 96x96 for tiles, up to 360x72 for wide marks.

Writes site/logos/<TICKER>.png, logos/index.json (which exist), logos/wide/<TICKER>.png, logos/wide.json
({ticker: [width, height]}), logos/sources.json (file and license for each),
and site/logos.tar, which the next run restores. Icons from earlier sources are removed.
Usage: python logos.py site
"""
import io, json, os, re, sys, tarfile, time, urllib.error, urllib.parse, urllib.request
from datetime import date, timedelta

from PIL import Image

Image.MAX_IMAGE_PIXELS = 4_000_000
SITE = sys.argv[1] if len(sys.argv) > 1 else "site"
DIR = os.path.join(SITE, "logos")
UA = {"User-Agent": "KeelRatings/1.0 (https://keelratings.com; info@keelratings.com)", "Accept": "*/*"}
TICKER = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,9}$")
FREE = {"pd", "cc0"}
SIZE = 96
MAX_ASPECT = 2.2
WIDE = (360, 72)
MAX_WIDE = 12     # wider than this is a line of text too small to read
VERSION = 2       # raise to re-check every logo once

def load(name, default):
    try:
        with open(os.path.join(DIR, name)) as f: return json.load(f)
    except (OSError, ValueError):
        return default

def get(url, limit=3_000_000, timeout=60, accept=None):
    h = dict(UA); h["Accept"] = accept or h["Accept"]
    for i in range(6):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout) as r:
                return r.read(limit + 1)[:limit]
        except urllib.error.HTTPError as ex:              # busy: wait as long as Wikimedia asks, then try again
            wait = ex.headers.get("Retry-After") or ""
            if ex.code not in (429, 503) or i == 5: raise
            time.sleep(min(int(wait), 90) + 1 if wait.isdigit() else 15)

def wikidata_logos():
    """{cik: [Commons file names]}, best first (small icons, then preferred, then other logos still in use), for every
    company with an SEC CIK on Wikidata (one query)."""
    q = """SELECT ?cik ?logo ?o WHERE { ?item wdt:P5531 ?cik .
      { ?item wdt:P8972 ?logo . BIND(0 AS ?o) } UNION { ?item wdt:P154 ?logo . BIND(1 AS ?o) } UNION
      { ?item p:P154 ?s . ?s ps:P154 ?logo ; wikibase:rank wikibase:NormalRank . FILTER NOT EXISTS { ?s pq:P582 ?end } BIND(2 AS ?o) } }"""
    d = json.loads(get("https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"query": q}),
                       limit=50_000_000, timeout=120, accept="application/sparql-results+json"))
    out = {}
    for b in sorted(d["results"]["bindings"], key=lambda b: int(b["o"]["value"])):
        v = b["cik"]["value"].strip()
        if not v.isdigit(): continue
        cik = int(v)
        name = urllib.parse.unquote(b["logo"]["value"].rsplit("/", 1)[-1])
        f, L = "File:" + name.replace("_", " "), out.setdefault(cik, [])
        if f not in L: L.append(f)
    return out

def licenses(files):
    """{file: (license, thumbnail url, width, height)} from Commons, 50 files per request."""
    out = {}
    files = list(dict.fromkeys(files))
    for i in range(0, len(files), 50):
        base = {"action": "query", "format": "json", "prop": "imageinfo", "iiprop": "extmetadata|url|size",
                "iiurlwidth": 500, "iiextmetadatafilter": "License|Copyrighted", "titles": "|".join(files[i:i + 50])}
        cont = {}
        for _ in range(60):   # Commons answers metadata a few files at a time: follow "continue"
            try:
                d = json.loads(get("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode({**base, **cont})))
            except Exception:
                time.sleep(2); break
            norm = {n["to"]: n["from"] for n in (d.get("query") or {}).get("normalized") or []}
            for p in ((d.get("query") or {}).get("pages") or {}).values():
                ii = (p.get("imageinfo") or [{}])[0]
                lic = ((ii.get("extmetadata") or {}).get("License") or {}).get("value", "")
                if lic or ii.get("thumburl"):
                    k = norm.get(p["title"], p["title"])
                    old = out.get(k) or ("", "", 0, 0)
                    out[k] = (lic.lower() or old[0], ii.get("thumburl") or old[1], ii.get("width") or old[2], ii.get("height") or old[3])
            if "continue" not in d: break
            cont = d["continue"]; time.sleep(0.3)
        time.sleep(0.3)
    return out

def mark(raw):
    """Decode and crop the empty margins; None if unreadable, tiny, or white (it would vanish on the white tile)."""
    if not raw: return None
    try:
        im = Image.open(io.BytesIO(raw)); im.load()
    except Exception:
        return None
    im = im.convert("RGBA")
    box = im.getchannel("A").getbbox()
    if box: im = im.crop(box)
    if min(im.size) < 8: return None
    s = im.copy(); s.thumbnail((64, 64))
    ink = [p for p in s.getdata() if p[3] > 128]
    if not ink or sum(min(p[:3]) > 225 for p in ink) > 0.9 * len(ink): return None
    return im

def _png(im):
    out = io.BytesIO(); im.save(out, "PNG")
    return out.getvalue()

def wide_png(im):
    """A wide mark scaled into 360x72."""
    k = min(WIDE[0] / im.width, WIDE[1] / im.height)
    im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
    return _png(im), im.size

def to_png(im):
    """A compact mark fitted into a 96x96 square; None if too wide or one flat colour."""
    if max(im.size) / min(im.size) > MAX_ASPECT: return None
    side = max(im.size)
    sq = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    sq.paste(im, ((side - im.width) // 2, (side - im.height) // 2))
    sq = sq.resize((SIZE, SIZE), Image.LANCZOS)
    if len(set(sq.getdata())) < 4: return None
    return _png(sq)

def main():
    t0 = time.time()
    WD = os.path.join(DIR, "wide"); os.makedirs(WD, exist_ok=True)
    budget = int(os.environ.get("LOGO_SECONDS") or 600)
    sources, blocked, state = load("sources.json", {}), set(load("blocked.json", [])), load("state.json", {})
    wide = load("wide.json", {})
    # icons from earlier sources (company sites, DuckDuckGo, CoinGecko) go: only checked public-domain files stay
    for f in os.listdir(DIR):
        if f.endswith(".png") and f[:-4] not in sources:
            os.remove(os.path.join(DIR, f))
    for name in ("domains.json", "tried.json"):
        if os.path.exists(os.path.join(DIR, name)): os.remove(os.path.join(DIR, name))

    with open(os.path.join(SITE, "fundamentals.json")) as f:
        F = json.load(f)
    ff = {k: i for i, k in enumerate(F["fields"])}
    rows = sorted(([r[ff["ticker"]], r[ff["cik"]], r[ff["lastMarketCap"]] or r[ff["revenueUSD"]] or 0] for r in F["rows"]
                   if TICKER.match(r[ff["ticker"]]) and r[ff["cik"]]), key=lambda r: -r[2])
    # licences change rarely: the full Wikidata/Commons check (about 3.5 minutes) runs once a week (LOGO_FORCE=1 to run now)
    last = state.get("done", "") if state.get("version") == VERSION else ""
    if last and last > (date.today() - timedelta(days=7)).isoformat() and not os.environ.get("LOGO_FORCE"):
        print(f"logos: {len(sources)} public-domain logos, last checked {last}: next check after a week", flush=True)
        wd = None
    else:
        try:
            wd = wikidata_logos()
        except Exception as ex:
            print("logos: Wikidata unreachable, keeping the current set:", ex, flush=True); wd = None
    if wd is not None:
        files = [f for t, cik, _ in rows for f in wd.get(cik, [])]
        lic = licenses(files)
        if len(lic) < 0.8 * len(set(files)):
            print(f"logos: Commons answered for only {len(lic)} of {len(set(files))} files, keeping the current set", flush=True); wd = None
    if wd is not None:
        got = got_wide = 0; done = True
        for t, cik, _ in rows:
            if t in blocked:
                sources.pop(t, None); wide.pop(t, None); continue
            old = sources.get(t, {})
            if old.get("v") == VERSION and old.get("checked", "") > (date.today() - timedelta(days=6)).isoformat():
                got += 1; continue                          # read by an earlier run that ran out of time
            if time.time() - t0 > budget: done = False; break
            sq = wd_ = None; failed = False
            for f in wd.get(cik, []):
                if f not in lic: failed = True; continue      # Commons didn't answer for this file
                if lic[f][0] not in FREE or not lic[f][1]: continue
                try: im = mark(get(lic[f][1]))
                except Exception: failed = True; continue
                finally: time.sleep(0.2)
                if im is None: continue
                if im.width / im.height > MAX_ASPECT:
                    if not wd_ and im.width / im.height <= MAX_WIDE: wd_ = (f, wide_png(im))
                elif not sq and (png := to_png(im)): sq = (f, png)
                if sq: break
            if failed and not sq: done = False; continue   # not reachable just now: keep what's there, try again
            if sq or wd_:
                f = (sq or wd_)[0]
                sources[t] = {"file": f, "license": lic[f][0], "checked": date.today().isoformat(), "v": VERSION}
            else: sources.pop(t, None)
            path = os.path.join(DIR, t + ".png")
            if sq:
                with open(path, "wb") as fh: fh.write(sq[1])
                wide.pop(t, None); got += 1
            elif os.path.exists(path): os.remove(path)
            if wd_ and not sq:
                with open(os.path.join(WD, t + ".png"), "wb") as fh: fh.write(wd_[1][0])
                wide[t] = list(wd_[1][1]); got_wide += 1
        for f in os.listdir(DIR):
            if f.endswith(".png") and f[:-4] not in sources: os.remove(os.path.join(DIR, f))
        for f in os.listdir(WD):
            if f[:-4] not in wide: os.remove(os.path.join(WD, f))
        wide = {t: s for t, s in wide.items() if os.path.exists(os.path.join(WD, t + ".png"))}
        if done: state = {"version": VERSION, "done": date.today().isoformat()}
        print(f"logos: {got} square, {got_wide} wide public-domain logos{'' if done else ' (more next run)'}, {time.time() - t0:.0f}s", flush=True)

    have = sorted(f[:-4] for f in os.listdir(DIR) if f.endswith(".png"))
    with open(os.path.join(DIR, "sources.json"), "w") as f: json.dump(sources, f, separators=(",", ":"), sort_keys=True)
    with open(os.path.join(DIR, "index.json"), "w") as f: json.dump(have, f, separators=(",", ":"))
    with open(os.path.join(DIR, "wide.json"), "w") as f: json.dump(wide, f, separators=(",", ":"))
    with open(os.path.join(DIR, "state.json"), "w") as f: json.dump(state, f)
    with tarfile.open(os.path.join(SITE, "logos.tar"), "w") as tar:
        tar.add(DIR, arcname="logos")

if __name__ == "__main__":
    main()
