"""Company logos that are in the public domain, so a stock shows its mark instead of a letter where that is free.

Rules (owner's decision, Dec 13, 2026):
  - Only images that carry no copyright: Wikimedia Commons files licensed "pd" (in the US, logos made only of
    text and simple shapes are not copyrightable: PD-textlogo, PD-ineligible) or CC0. Checked from each
    file's own license data at every run; anything else gets the letter tile.
  - Used only to identify the company, small and the same size everywhere, next to its name (nominative use;
    Keel isn't affiliated with or endorsed by any company, as the footer says). Remove on any owner's request:
    add the ticker to logos/blocked.json.
  - Wide word-marks are skipped: squeezed into a square they can't be read.

How: Wikidata links a company's SEC Central Index Key (P5531) to its logo image (P154); Commons says each
file's license. Every image is re-encoded here as a 64x64 PNG.

Writes site/logos/<TICKER>.png, logos/index.json (which exist), logos/sources.json (file and license for each),
and site/logos.tar, which the next run restores. Icons from earlier sources are removed.
Usage: python logos.py site
"""
import io, json, os, re, sys, tarfile, time, urllib.parse, urllib.request
from datetime import date, timedelta

from PIL import Image

Image.MAX_IMAGE_PIXELS = 4_000_000
SITE = sys.argv[1] if len(sys.argv) > 1 else "site"
DIR = os.path.join(SITE, "logos")
UA = {"User-Agent": "KeelRatings/1.0 (https://keelratings.com; info@keelratings.com)", "Accept": "*/*"}
TICKER = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,9}$")
FREE = {"pd", "cc0"}
SIZE = 64
MAX_ASPECT = 2.2

def load(name, default):
    try:
        with open(os.path.join(DIR, name)) as f: return json.load(f)
    except (OSError, ValueError):
        return default

def get(url, limit=3_000_000, timeout=60, accept=None):
    h = dict(UA); h["Accept"] = accept or h["Accept"]
    with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout) as r:
        return r.read(limit + 1)[:limit]

def wikidata_logos():
    """{cik: [Commons file names]} for every company with an SEC CIK and a logo on Wikidata (one query)."""
    q = "SELECT ?cik ?logo WHERE { ?item wdt:P5531 ?cik . ?item wdt:P154 ?logo }"
    d = json.loads(get("https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"query": q}),
                       limit=50_000_000, timeout=120, accept="application/sparql-results+json"))
    out = {}
    for b in d["results"]["bindings"]:
        v = b["cik"]["value"].strip()
        if not v.isdigit(): continue
        cik = int(v)
        name = urllib.parse.unquote(b["logo"]["value"].rsplit("/", 1)[-1])
        out.setdefault(cik, []).append("File:" + name.replace("_", " "))
    return out

def licenses(files):
    """{file: (license, thumbnail url, width, height)} from Commons, 50 files per request."""
    out = {}
    files = list(dict.fromkeys(files))
    for i in range(0, len(files), 50):
        base = {"action": "query", "format": "json", "prop": "imageinfo", "iiprop": "extmetadata|url|size",
                "iiurlwidth": 256, "iiextmetadatafilter": "License|Copyrighted", "titles": "|".join(files[i:i + 50])}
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

def to_png(raw):
    """Decode, crop empty margins, fit into a square, 64x64 PNG; None if too small, too wide or one flat colour."""
    if not raw: return None
    try:
        im = Image.open(io.BytesIO(raw)); im.load()
    except Exception:
        return None
    im = im.convert("RGBA")
    box = im.getchannel("A").getbbox()
    if box: im = im.crop(box)
    if min(im.size) < 8 or max(im.size) / min(im.size) > MAX_ASPECT: return None
    side = max(im.size)
    sq = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    sq.paste(im, ((side - im.width) // 2, (side - im.height) // 2))
    sq = sq.resize((SIZE, SIZE), Image.LANCZOS)
    if len(set(sq.getdata())) < 4: return None
    out = io.BytesIO(); sq.save(out, "PNG")
    return out.getvalue()

def main():
    t0 = time.time()
    os.makedirs(DIR, exist_ok=True)
    budget = int(os.environ.get("LOGO_SECONDS") or 600)
    sources, blocked = load("sources.json", {}), set(load("blocked.json", []))
    # icons from earlier sources (company sites, DuckDuckGo, CoinGecko) go: only checked public-domain files stay
    for f in os.listdir(DIR):
        if f.endswith(".png") and f[:-4] not in sources:
            os.remove(os.path.join(DIR, f))
    for name in ("domains.json", "tried.json"):
        if os.path.exists(os.path.join(DIR, name)): os.remove(os.path.join(DIR, name))

    with open(os.path.join(SITE, "fundamentals.json")) as f:
        F = json.load(f)
    ff = {k: i for i, k in enumerate(F["fields"])}
    rows = sorted(([r[ff["ticker"]], r[ff["cik"]], r[ff["lastMarketCap"]] or 0] for r in F["rows"]
                   if TICKER.match(r[ff["ticker"]]) and r[ff["cik"]]), key=lambda r: -r[2])
    # licences change rarely: the full Wikidata/Commons check (about 3.5 minutes) runs once a week (LOGO_FORCE=1 to run now)
    last = max((v.get("checked", "") for v in sources.values()), default="")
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
        got = changed = 0
        for t, cik, _ in rows:
            if time.time() - t0 > budget: break
            if t in blocked:
                sources.pop(t, None); continue
            pick = next(((f, lic[f]) for f in wd.get(cik, []) if f in lic and lic[f][0] in FREE and lic[f][1]), None)
            path = os.path.join(DIR, t + ".png")
            if not pick:
                if t in sources: sources.pop(t); changed += 1
                continue
            f, (l, thumb, w, h) = pick
            if sources.get(t, {}).get("file") == f and os.path.exists(path):
                sources[t]["checked"] = date.today().isoformat(); got += 1; continue
            try: png = to_png(get(thumb))
            except Exception: png = None
            if png:
                with open(path, "wb") as fh: fh.write(png)
                sources[t] = {"file": f, "license": l, "checked": date.today().isoformat()}; got += 1; changed += 1
            elif t in sources:
                sources.pop(t); changed += 1
            time.sleep(0.2)
        for f in os.listdir(DIR):
            if f.endswith(".png") and f[:-4] not in sources:
                os.remove(os.path.join(DIR, f))
        print(f"logos: {got} public-domain logos ({changed} changed), {time.time() - t0:.0f}s", flush=True)

    have = sorted(f[:-4] for f in os.listdir(DIR) if f.endswith(".png"))
    with open(os.path.join(DIR, "sources.json"), "w") as f: json.dump(sources, f, separators=(",", ":"), sort_keys=True)
    with open(os.path.join(DIR, "index.json"), "w") as f: json.dump(have, f, separators=(",", ":"))
    with tarfile.open(os.path.join(SITE, "logos.tar"), "w") as tar:
        tar.add(DIR, arcname="logos")

if __name__ == "__main__":
    main()
