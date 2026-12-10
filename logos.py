"""Company and coin icons, so each stock shows its own mark instead of a letter.

For each stock: the company's website comes from Nasdaq's public company profile; the icon is
the site's own apple-touch-icon (usually 180px) or, failing that, DuckDuckGo's icon service.
Coins use the image CoinGecko lists. Every image is decoded and re-encoded here as a 64x64 PNG,
so nothing is served as downloaded. Icons identify the company, as on any market data site;
Keel isn't affiliated with any of them.

Writes site/logos/<TICKER>.png (coins: c-<SYM>.png), site/logos/index.json (which ones exist),
and site/logos.tar, which the next run downloads to pick up where this one stopped.
A run works for at most LOGO_SECONDS (4 minutes; 15 the first time) and retries a miss after 30 days.
Usage: python logos.py site
"""
import io, json, os, re, sys, tarfile, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

from PIL import Image

Image.MAX_IMAGE_PIXELS = 4_000_000
SITE = sys.argv[1] if len(sys.argv) > 1 else "site"
DIR = os.path.join(SITE, "logos")
UA = {"User-Agent": "Mozilla/5.0 (KeelStockScanner; +https://sgberlin.github.io/fred/)", "Accept": "*/*"}
NQ = {"User-Agent": "Mozilla/5.0", "Accept": "application/json", "Origin": "https://www.nasdaq.com", "Referer": "https://www.nasdaq.com/"}
HOST = re.compile(r"^(?=.{4,253}$)([a-z0-9-]{1,63}\.)+[a-z]{2,24}$")
TICKER = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,9}$")
RETRY_DAYS = 30
SIZE = 64

def load(name, default):
    try:
        with open(os.path.join(DIR, name)) as f: return json.load(f)
    except (OSError, ValueError):
        return default

def get(url, headers=UA, limit=2_000_000, timeout=15):
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        if r.status != 200: return None
        return r.read(limit + 1)[:limit]

def website(t):
    try:
        d = json.loads(get(f"https://api.nasdaq.com/api/company/{t.replace('-', '.')}/company-profile", NQ, 200_000))
        url = (((d or {}).get("data") or {}).get("CompanyUrl") or {}).get("value") or ""
    except Exception:
        return ""
    host = urllib.parse.urlsplit(url if "://" in url else "https://" + url).hostname or ""
    host = host.lower().strip(".")
    return host if HOST.match(host) else ""

def to_png(raw):
    """Decode an image, keep it only if it's at least 32px, return a 64x64 PNG (bytes) or None."""
    if not raw: return None
    try:
        im = Image.open(io.BytesIO(raw))
        if im.format == "ICO":
            sizes = sorted(im.ico.sizes(), key=lambda s: s[0] * s[1])
            if sizes: im.size = sizes[-1]
        im.load()
    except Exception:
        return None
    if min(im.size) < 32: return None
    im = im.convert("RGBA")
    # crop empty transparent margins, then fit into a square
    box = im.getchannel("A").getbbox()
    if box: im = im.crop(box)
    if im.width < 8 or im.height < 8: return None
    side = max(im.size)
    sq = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    sq.paste(im, ((side - im.width) // 2, (side - im.height) // 2))
    sq = sq.resize((SIZE, SIZE), Image.LANCZOS)
    # an icon that is one flat colour carries no mark: skip it
    if len(set(sq.get_flattened_data() if hasattr(sq, "get_flattened_data") else sq.getdata())) < 4: return None
    out = io.BytesIO(); sq.save(out, "PNG", optimize=True)
    return out.getvalue()

def icon_for(host):
    bare = host[4:] if host.startswith("www.") else host
    for url in (f"https://{host}/apple-touch-icon.png", f"https://{bare}/apple-touch-icon.png",
                f"https://icons.duckduckgo.com/ip3/{bare}.ico"):
        try:
            png = to_png(get(url))
        except Exception:
            png = None
        if png: return png
    return None

def main():
    t0 = time.time()
    os.makedirs(DIR, exist_ok=True)
    domains, tried = load("domains.json", {}), load("tried.json", {})
    first = not any(f.endswith(".png") for f in os.listdir(DIR))
    budget = int(os.environ.get("LOGO_SECONDS") or (900 if first else 240))
    today = date.today()
    stale = lambda k: k not in tried or date.fromisoformat(tried[k]) < today - timedelta(days=RETRY_DAYS)

    with open(os.path.join(SITE, "scores.json")) as f:
        D = json.load(f)
    ti, ci = D["fields"].index("t"), D["fields"].index("cap")
    rows = sorted((r for r in D["rows"] if TICKER.match(r[ti])), key=lambda r: -(r[ci] or 0))
    want = [r[ti] for r in rows if not os.path.exists(os.path.join(DIR, r[ti] + ".png")) and stale(r[ti])]

    def one(t):
        if time.time() - t0 > budget: return t, None, False
        host = domains.get(t)
        if host is None:
            host = website(t); domains[t] = host
        png = icon_for(host) if host else None
        if png:
            with open(os.path.join(DIR, t + ".png"), "wb") as f: f.write(png)
        return t, png, True

    done = got = 0
    with ThreadPoolExecutor(8) as ex:
        for t, png, ran in ex.map(one, want):
            if not ran: continue
            done += 1; got += bool(png)
            if not png: tried[t] = today.isoformat()

    # coins: CoinGecko's own image for each listed coin
    try:
        with open(os.path.join(SITE, "crypto.json")) as f:
            coins = json.load(f).get("coins", [])
    except (OSError, ValueError):
        coins = []
    for c in coins:
        sym, img = str(c.get("sym", "")), c.get("img") or ""
        path = os.path.join(DIR, f"c-{sym}.png")
        if not re.match(r"^[A-Z0-9]{1,12}$", sym) or os.path.exists(path) or not img.startswith("https://"): continue
        if not stale("c-" + sym): continue
        try: png = to_png(get(img))
        except Exception: png = None
        if png:
            with open(path, "wb") as f: f.write(png)
        else:
            tried["c-" + sym] = today.isoformat()

    have = sorted(f[:-4] for f in os.listdir(DIR) if f.endswith(".png"))
    for name, obj in (("domains.json", domains), ("tried.json", tried)):
        with open(os.path.join(DIR, name), "w") as f: json.dump(obj, f, separators=(",", ":"), sort_keys=True)
    with open(os.path.join(DIR, "index.json"), "w") as f: json.dump(have, f, separators=(",", ":"))
    with tarfile.open(os.path.join(SITE, "logos.tar"), "w") as tar:
        tar.add(DIR, arcname="logos")
    print(f"logos: {got} new of {done} tried, {len(have)} in all, {len(want) - done} left for later, "
          f"{time.time() - t0:.0f}s", flush=True)

if __name__ == "__main__":
    main()
