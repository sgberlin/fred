"""Static pages for search engines and link previews, plus RSS feeds of rating changes.

Writes, inside the site folder:
  s/<TICKER>/index.html   one page per stock: score, rating, grades, the checks in plain words
  s/<TICKER>/feed.xml     that stock's rating changes (only for stocks that have had one)
  og/<TICKER>.png         link-preview image for the largest stocks; og/keel.png for the rest
  feed.xml                every upgrade and downgrade, newest first
  feeds.json              the stored history of rating changes (kept between runs)
  sitemap.xml, robots.txt

Runs after every refresh, in a few seconds. Usage: python pages.py site
The site's public address comes from SITE_URL (the workflow passes the Pages address, which
follows a custom domain automatically).
"""
import html, json, os, re, sys, time
import tidynames
import chrome   # the one header and footer every page shares
from urllib.parse import urlparse
from datetime import datetime, timezone, timedelta
from email.utils import format_datetime

SITE = sys.argv[1] if len(sys.argv) > 1 else "site"
BASE = (os.environ.get("SITE_URL") or "https://sgberlin.github.io/fred").rstrip("/")
OG_TOP = int(os.environ.get("OG_TOP", "600"))       # preview images for this many largest stocks
KEEP_DAYS = 120
HERE = os.path.dirname(os.path.abspath(__file__))
FONTS = os.path.join(HERE, "fonts")

RATINGS = ["Flagship", "Steady", "Sound", "Fair", "Choppy", "Rough"]
RHELP = {"Flagship": "top 2%", "Steady": "next 8%", "Sound": "top 35%", "Fair": "middle 30%",
         "Choppy": "next 20%", "Rough": "bottom 15%"}
GRADES = ["Value", "Growth", "Profitability", "Health", "Momentum"]
RULES = ["Earnings growth", "Sales growth", "Profitability", "Cash generation", "Balance sheet", "Valuation", "Share count"]
TICKER = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,9}$")
e = lambda s: html.escape(str(s), quote=True)

# ---------- formatting, matching the site's own formatters ----------
MINUS = "−"
def p1(v): return f"{abs(v):.1f}%" if abs(v) < 10 else f"{abs(v):.0f}%"
def money(v, ccy=None):
    sign = MINUS if v < 0 else ""
    return f"{ccy} {sign}{abs(v):,.2f}" if ccy and ccy != "USD" else f"{sign}${abs(v):,.2f}"
def mil(v, ccy="USD"):
    a = abs(v); s = f"{a/1000:.1f}B" if a >= 1000 else f"{a:,.0f}M"
    return (MINUS if v < 0 else "") + (f"{ccy} " if ccy and ccy != "USD" else "$") + s
def price(v):
    if v is None: return "–"
    return f"${v:,.4f}" if v < 1 else f"${v:,.2f}"
def capf(c):
    if not c: return "–"
    return f"${c/1e12:.2f}T" if c >= 1e12 else f"${c/1e9:.1f}B" if c >= 1e9 else f"${c/1e6:.0f}M" if c >= 1e6 else f"${c:,.0f}"
def pct(v, d=2):
    if v is None: return "–"
    t = f"{abs(v):.{d}f}"
    sign = "" if float(t) == 0 else ("+" if v > 0 else MINUS)
    return f"{sign}{t}%"
def signed(n): return f"+{n}" if n > 0 else (f"{MINUS}{-n}" if n < 0 else "0")
def score_txt(v): return (str(v) if float(v).is_integer() else f"{v:.1f}").replace("-", MINUS)
def ordinal(n): return f"{n}{'th' if 10 <= n % 100 <= 20 else {1:'st',2:'nd',3:'rd'}.get(n % 10, 'th')}"
SUF = re.compile(r",?\s+(Inc\.?|Incorporated|Corporation|Corp\.?|Company|Co\.?|plc|PLC|Ltd\.?|Limited|Holdings|Group|N\.V\.|NV|S\.A\.|SA|SE|AG|ASA|A/S|L\.P\.|LP)$", re.I)
SHARECLASS = re.compile(r"\s+(common stock|common shares|(subordinate |multiple |restricted )?voting shares|ordinary shares|class [a-c] (common|ordinary) (stock|shares)|american depositary shares?( \(.*\))?|new york registry shares|sponsored adr( \([^)]*\))?|adrs?|ads)$", re.I)
def clean_name(n):   # "Anheuser-Busch Inbev SA Sponsored ADR (Belgium)" -> "Anheuser-Busch Inbev SA"
    s = re.sub(r",?\s+\(?each represent.*$|\s+(sponsored\s+)?ad[rs]s?\s+represent.*$", "", re.sub(r"\s+", " ", n or "").strip(), flags=re.I)
    w = s.split()   # some filings repeat the name ("Grupo Aeroportuario ... S.A. B. de C.V. Grupo Aeroportuario ..."): keep the first
    for i in range(3, len(w) - 2):
        if w[i:i + 3] == w[:3]: s = " ".join(w[:i]); break
    while True:
        c = SHARECLASS.sub("", s).rstrip(" ,")
        if c == s or len(c) < 3: return s
        s = c

def short(n):
    s = re.sub(r"^The\s+", "", clean_name(n))
    while True:
        c = re.sub(r"\s+(&|and)$", "", SUF.sub("", re.sub(r"\s*\((Holding Company|The)\)$", "", s)))
        if c == s or len(c) < 3: return s
        s = c

def say(i, x):
    """The site's plain-English line for company check i; x = [points, a, b, unit?]."""
    a = x[1] if len(x) > 1 else None; b = x[2] if len(x) > 2 else None; m = x[3] if len(x) > 3 else None
    if i == 0:
        if m and str(m).startswith("ni"):
            c = (str(m).split(":") + ["USD"])[1] or "USD"
            if b > 0 and a < 0: return f"Swung to a loss of {mil(-a, c)}"
            if b > 0: return f"Net income {'up' if a >= b else 'down'} {p1((a/b-1)*100)}, to {mil(a, c)}"
            return f"Swung to a profit of {mil(a, c)}" if a > 0 else ("Losses narrowed" if a > b else "Losses widened")
        if b > 0 and a < 0: return f"Swung to a loss: {money(a, m)} a share"
        if b > 0: return f"Earnings per share {'up' if a >= b else 'down'} {p1((a/b-1)*100)}, to {money(a, m)}"
        if a > 0: return f"Swung to a profit: {money(a, m)} a share"
        return f"Loss {'narrowed' if a > b else 'widened'} to {money(a, m)} a share"
    if i == 1: return f"Sales {'grew' if a >= 0 else 'shrank'} {p1(a)} in a year"
    if i == 2: return f"Keeps {p1(a)} of sales as profit" if a >= 0 else f"Lost money: {p1(a)} of sales"
    if i == 3: return f"Turns {p1(a)} of sales into free cash" if a >= 0 else f"Burns cash: {p1(a)} of sales"
    if i == 4:
        if a is None: return "More cash than debt"
        return "Debt with negative operating earnings" if a < 0 else f"Net debt {a:.1f}× a year of operating earnings"
    if i == 5: return "Lost money last year, so no P/E" if a is None else f"Trades at {round(a)}× last year's earnings"
    return f"Share count down {p1(a)} (buybacks)" if a <= 0 else f"Share count up {p1(a)} (new shares)"

def label_of(score, cut):
    for lab, mn in cut:
        if score >= mn: return lab
    return "Rough"

# ---------- data ----------
def load(name, default=None):
    try:
        with open(os.path.join(SITE, name)) as f: return json.load(f)
    except (OSError, ValueError):
        return default

def write(path, text):
    full = os.path.join(SITE, path)
    os.makedirs(os.path.dirname(full) or ".", exist_ok=True)
    if path.endswith(".html"): text = chrome.no_widows(text)
    with open(full + ".tmp", "w") as f: f.write(text)
    os.replace(full + ".tmp", full)

def stocks():
    D = load("scores.json")
    ix = {k: i for i, k in enumerate(D["fields"])}
    rows = [{k: r[i] for k, i in ix.items()} for r in D["rows"] if TICKER.match(r[ix["t"]])]
    scores = sorted((r["score"] for r in rows), reverse=True)
    higher = {}
    for i, sc in enumerate(scores):
        higher.setdefault(sc, i)
    for r in rows:
        r["rank"] = higher[r["score"]] + 1
        r["rating"] = label_of(r["score"], D["labels"])
    return D, rows

# ---------- rating-change history and feeds ----------
def update_feed_store(D, rows):
    store = load("feeds.json", {"items": []})
    for it in store["items"]: it["n"] = tidynames.tidy(it.get("n"))   # changes stored before names were cleaned
    T = load("today.json") or {}
    names = {r["t"]: r["n"] for r in rows}
    have = {(it["t"], it["since"], it["to"]) for it in store["items"]}
    when = T.get("asOf") or D.get("asOf")
    for kind in ("up", "down"):
        for x in T.get(kind, []):
            t, frm, to, s0, s1 = x[:5]
            why = x[5] if len(x) > 5 else []
            key = (t, T.get("since"), to)
            if key in have or frm == to: continue
            store["items"].append({"t": t, "n": names.get(t, t), "from": frm, "to": to, "s0": s0, "s1": s1,
                                   "kind": kind, "since": T.get("since"), "at": when, "why": why})
            have.add(key)
    cutoff = (datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS)).isoformat()
    store["items"] = sorted((it for it in store["items"] if (it["at"] or "") >= cutoff[:10]),
                            key=lambda it: it["at"] or "", reverse=True)
    store["asOf"] = D.get("asOf")
    write("feeds.json", json.dumps(store, separators=(",", ":")))
    return store["items"]

def rfc822(iso):
    try: return format_datetime(datetime.fromisoformat(iso))
    except (TypeError, ValueError): return format_datetime(datetime.now(timezone.utc))

def rss(title, link, desc, items, self_url):
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel>',
           f"<title>{e(title)}</title><link>{e(link)}</link><description>{e(desc)}</description>",
           f'<atom:link href="{e(self_url)}" rel="self" type="application/rss+xml"/><language>en-us</language><ttl>60</ttl>']
    for it in items:
        verb = "upgraded" if it["kind"] == "up" else "downgraded"
        page = f"{BASE}/stocks/{it['t']}/"
        out.append(f"<item><title>{e(it['t'])} {verb} to {e(it['to'])} ({e(short(it['n']))})</title>"
                   f"<link>{e(page)}</link><guid isPermaLink=\"false\">{e(it['t'])}-{e(it['since'])}-{e(it['to'])}</guid>"
                   f"<pubDate>{rfc822(it['at'])}</pubDate>"
                   f"<description>{e(clean_name(it['n']))} moved from {e(it['from'])} to {e(it['to'])}: Keel Score "
                   f"{e(score_txt(it['s0']))} to {e(score_txt(it['s1']))}.{(' Why: ' + e('; '.join(it['why'])) + '.') if it.get('why') else ''} Ratings rank every US-listed stock each day; "
                   f"this is not investment advice.</description></item>")
    out.append("</channel></rss>")
    return "\n".join(out)

# ---------- preview images ----------
_OGV = {}
def og_url(name):   # preview image address with a content version, so Facebook, LinkedIn and X fetch a changed image anew
    if name not in _OGV:
        try:
            import hashlib
            with open(os.path.join(SITE, "og", name), "rb") as f: _OGV[name] = "?v=" + hashlib.md5(f.read()).hexdigest()[:8]
        except OSError: _OGV[name] = ""
    return f"{BASE}/og/{name}{_OGV[name]}"

def og_images(rows, D):
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        print("Pillow missing: skipping preview images", flush=True); return set()
    sans = os.path.join(FONTS, "InstrumentSans.ttf"); serif = os.path.join(FONTS, "InstrumentSerif-Regular.ttf")
    def font(path, size, wght=None):
        f = ImageFont.truetype(path, size)
        if wght:
            try: f.set_variation_by_axes([100, wght])
            except Exception: pass
        return f
    F = {"brand": font(sans, 34, 700), "tk": font(sans, 92, 700), "name": font(sans, 38, 500), "lab": font(sans, 28, 600),
         "small": font(sans, 26, 500), "num": font(serif, 150), "grade": font(sans, 44, 700), "pill": font(sans, 34, 600)}
    BG, CARD, INK, MUT, LINE = "#0b1020", "#121a2e", "#e8ecf4", "#8f9bb3", "#24304a"
    TEAL, CORAL, SLATE, BRASS = "#45c48e", "#ff7b72", "#9fb0d0", "#dcae4f"
    PILL = {"Flagship": (BRASS, "#151004"), "Steady": ("#182238", INK), "Sound": ("#182238", "#c3cbdb"),
            "Fair": ("#182238", MUT), "Choppy": ("#35191a", CORAL), "Rough": (CORAL, BG)}
    GCOL = {"A": INK, "B": INK, "C": MUT, "D": CORAL, "F": CORAL, "-": MUT}
    os.makedirs(os.path.join(SITE, "og"), exist_ok=True)
    total = len(rows)

    def canvas():
        im = Image.new("RGB", (1200, 630), BG); d = ImageDraw.Draw(im)
        k, ox, oy = 52 / 34, 60, 52          # the site's brand mark, drawn from its 34x34 SVG
        P = lambda x, y: (ox + x * k, oy + y * k)
        d.rounded_rectangle((ox, oy, ox + 52, oy + 52), 14, fill=BRASS)
        d.polygon([P(6, 13), P(28, 13), P(24.5, 20.5), P(9.5, 20.5)], fill="#151004")
        d.line([P(17, 22.2), P(17, 28.5)], fill="#151004", width=4)
        d.line([P(17, 6), P(17, 12.2)], fill="#151004", width=3)
        d.polygon([P(17, 6), P(22.5, 12.2), P(17, 12.2)], fill="#151004")
        d.text((128, 78), "Keel Ratings", font=F["brand"], fill=INK, anchor="lm")
        d.text((1140, 78), "the open stock score", font=F["small"], fill=MUT, anchor="rm")
        return im, d

    # the site-wide preview, centred: one-line headline and subtitle, today's three top-rated stocks as equal
    # tiles (fresh every run), and a footer that mirrors the header, as on the stock previews
    im, d = canvas()
    d.text((600, 226), "Every US stock, scored. Every point shown.", font=font(serif, 72), fill=INK, anchor="ms")
    d.text((600, 288), f"{total:,} US stocks rated every weekday from their SEC filings.", font=F["small"], fill=MUT, anchor="ms")
    d.text((600, 354), "TOP RATED TODAY", font=font(sans, 20, 700), fill=BRASS, anchor="ms")
    top = sorted(rows, key=lambda r: (r["rank"], -(r["cap"] or r.get("rev") or 0)))[:3]
    tkf, nmf, scf = font(sans, 34, 700), font(sans, 22, 500), font(serif, 36)
    tw_, gap, ty0, ty1 = 340, 30, 376, 488
    for i, r in enumerate(top):
        x0 = 60 + i * (tw_ + gap); cy = (ty0 + ty1) // 2
        d.rounded_rectangle((x0, ty0, x0 + tw_, ty1), 20, fill=CARD, outline=LINE, width=2)
        rr = 32; sx = x0 + 28 + rr
        ring = BRASS if r["rating"] == "Flagship" else "#c3cbdb"
        d.ellipse((sx - rr, cy - rr, sx + rr, cy + rr), outline=ring, width=5)
        d.text((sx, cy + 2), score_txt(r["score"]), font=scf, fill=INK, anchor="mm")
        tx = sx + rr + 22
        d.text((tx, cy - 6), r["t"], font=tkf, fill=INK, anchor="ls")
        nm = short(r["n"])
        if d.textlength(nm, font=nmf) > x0 + tw_ - 24 - tx:
            while d.textlength(nm + "…", font=nmf) > x0 + tw_ - 24 - tx and len(nm) > 4: nm = nm[:-1]
            nm = nm.rstrip() + "…"
        d.text((tx, cy + 26), nm, font=nmf, fill=MUT, anchor="ls")
    d.line([(60, 548), (1140, 548)], fill=LINE, width=2)
    d.text((60, 590), "keelratings.com", font=font(sans, 28, 700), fill=BRASS, anchor="ls")
    d.text((1140, 590), "Free to use", font=F["small"], fill=MUT, anchor="rs")
    im.save(os.path.join(SITE, "og", "keel.png"))

    made = set()
    for r in sorted(rows, key=lambda r: -(r["cap"] or r.get("rev") or 0))[:OG_TOP]:
        im, d = canvas()
        pctile = 1 - (r["rank"] - 1) / total
        col = BRASS if r["rating"] == "Flagship" else CORAL if r["rating"] == "Rough" else "#c3cbdb"
        cx, cy, R = 200, 360, 120
        d.ellipse((cx-R, cy-R, cx+R, cy+R), outline=LINE, width=18)
        d.arc((cx-R, cy-R, cx+R, cy+R), -90, -90 + 360 * pctile, fill=col, width=18)
        d.text((cx, cy + 4), score_txt(r["score"]), font=F["num"], fill=INK, anchor="mm")
        x = 380
        d.text((x, 225), r["t"], font=F["tk"], fill=INK, anchor="ls")
        name = short(r["n"])
        if d.textlength(name, font=F["name"]) > 760:
            while d.textlength(name + "…", font=F["name"]) > 760 and len(name) > 4: name = name[:-1]
            name = name.rstrip() + "…"
        d.text((x, 280), name, font=F["name"], fill=MUT, anchor="ls")
        bg, fg = PILL[r["rating"]]
        tw = d.textlength(r["rating"], font=F["pill"])
        d.rounded_rectangle((x, 315, x + tw + 48, 371), 28, fill=bg)
        d.text((x + 24 + tw / 2, 343), r["rating"], font=F["pill"], fill=fg, anchor="mm")
        d.text((x + tw + 72, 343), f"Ranks {ordinal(r['rank'])} of {total:,}", font=F["small"], fill=MUT, anchor="lm")
        gx = x
        for i, (g, lab) in enumerate(zip(r["g"] or "-----", ["Value", "Growth", "Profit", "Health", "Momentum"])):
            if r.get("px") is None and i in (0, 4): continue   # Value and Momentum need prices
            d.text((gx, 455), g if g != "-" else "–", font=F["grade"], fill=GCOL.get(g, MUT), anchor="ls")
            d.text((gx, 492), lab, font=F["small"], fill=MUT, anchor="ls")
            gx += 150
        d.line([(60, 548), (1140, 548)], fill=LINE, width=2)
        if r.get("px") is not None:
            d.text((60, 590), price(r["px"]), font=F["small"], fill=INK, anchor="ls")
            cp = pct(r["chg"])
            d.text((60 + d.textlength(price(r["px"]) + "  ", font=F["small"]), 590), cp, font=F["small"],
                   fill=TEAL if cp.startswith("+") else CORAL if cp.startswith(MINUS) else MUT, anchor="ls")
        else:
            d.text((60, 590), "Rated from SEC filings", font=F["small"], fill=INK, anchor="ls")
        d.text((1140, 590), "Free · every point shown", font=F["small"], fill=MUT, anchor="rs")
        im.save(os.path.join(SITE, "og", f"{r['t']}.png"), compress_level=6)
        made.add(r["t"])
    return made

# ---------- pictures for the Pro section of the Monday email ----------
EMAIL_SAMPLE = ["AAPL", "MSFT", "JNJ", "KO", "XOM", "PG", "PEP", "JPM", "HD"]   # familiar names: the first 5 with dividend data, $10,000 each
def email_pro_images(rows, asof_txt):
    """Two pictures made from this run's real data, shown to free accounts in the Monday email: a portfolio X-ray of a
    sample portfolio, and one large company's last four earnings reports against forecasts. og/email-pro.json says
    what they show (alt text) and when; cron.php reads it. Large type, so they stay readable on a phone.
    (The earnings picture was dropped Dec 13, 2026: analyst forecasts came from Nasdaq, whose terms don't allow republishing.)"""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return
    sans = os.path.join(FONTS, "InstrumentSans.ttf"); serif = os.path.join(FONTS, "InstrumentSerif-Regular.ttf")
    def font(path, size, wght=None):
        f = ImageFont.truetype(path, size)
        if wght:
            try: f.set_variation_by_axes([100, wght])
            except Exception: pass
        return f
    BG, CARD, INK, MUT, LINE, TEAL, CORAL, BRASS = "#0b1020", "#121a2e", "#e8ecf4", "#8f9bb3", "#24304a", "#45c48e", "#ff7b72", "#dcae4f"
    R = {r["t"]: r for r in rows}
    DIV = (EXTRA.get("div") or {}).get("v", {}); RISK = (EXTRA.get("stats") or {}).get("v", {})
    H = load("etf_holdings.json") or {}
    etf = next((k for k in ("IVV", "VOO") if k in H), None)
    W = {t: w for t, w in (H.get(etf, {}).get("h") or [])} if etf else {}
    W_, H_ = 1200, 640
    def canvas(label):
        im = Image.new("RGB", (W_, H_), BG); d = ImageDraw.Draw(im)
        k, ox, oy = 44 / 34, 56, 44
        P = lambda x, y: (ox + x * k, oy + y * k)
        d.rounded_rectangle((ox, oy, ox + 44, oy + 44), 12, fill=BRASS)
        d.polygon([P(6, 13), P(28, 13), P(24.5, 20.5), P(9.5, 20.5)], fill="#151004")
        d.line([P(17, 22.2), P(17, 28.5)], fill="#151004", width=4)
        d.line([P(17, 6), P(17, 12.2)], fill="#151004", width=3)
        d.polygon([P(17, 6), P(22.5, 12.2), P(17, 12.2)], fill="#151004")
        d.text((114, 66), "Keel Pro", font=font(sans, 32, 700), fill=INK, anchor="lm")
        d.text((W_ - 56, 66), label, font=font(sans, 26, 700), fill=BRASS, anchor="rm")
        d.line([(56, H_ - 76), (W_ - 56, H_ - 76)], fill=LINE, width=2)
        d.text((56, H_ - 36), f"Real data as of {asof_txt}", font=font(sans, 26, 500), fill=MUT, anchor="ls")
        d.text((W_ - 56, H_ - 36), "keelratings.com", font=font(sans, 26, 700), fill=BRASS, anchor="rs")
        return im, d
    info = {"date": asof_txt}
    os.makedirs(os.path.join(SITE, "og"), exist_ok=True)

    # 1. portfolio X-ray of the sample: yearly dividends, how much of an S&P 500 fund it already is, how much it moves with the market
    pf = [t for t in EMAIL_SAMPLE if t in R and R[t]["px"] and (DIV.get(t) or [0])[0]][:5]
    if len(pf) == 5:
        inc = sum(10000 / R[t]["px"] * DIV[t][0] for t in pf if t in DIV and DIV[t] and DIV[t][0])
        share = sum(W.get(t, 0) for t in pf)
        betas = [((RISK.get(t) or {}).get("r") or [None, None, None])[2] for t in pf]
        beta = sum(betas) / len(betas) if all(b is not None for b in betas) else None
        im, d = canvas("PORTFOLIO X-RAY")
        d.text((56, 160), "Sample: $10,000 each in " + ", ".join(pf[:-1]) + " and " + pf[-1], font=font(sans, 30, 500), fill=MUT, anchor="ls")
        tiles = [(f"${inc:,.0f}", "in dividends", "a year"),
                 (f"{share:.1f}%", "of the S&P 500", "is these 5 stocks"),
                 (f"{beta:.2f}×" if beta is not None else "–", "the market's moves", "last year (beta)")]
        tw, gap, y0, y1 = 344, 32, 200, 520
        for i, (big, l1, l2) in enumerate(tiles):
            x0 = 56 + i * (tw + gap)
            d.rounded_rectangle((x0, y0, x0 + tw, y1), 24, fill=CARD, outline=LINE, width=2)
            d.text((x0 + tw / 2, 350), big, font=font(serif, 104), fill=INK, anchor="ms")
            d.text((x0 + tw / 2, 420), l1, font=font(sans, 32, 600), fill=INK, anchor="ms")
            d.text((x0 + tw / 2, 462), l2, font=font(sans, 30, 500), fill=MUT, anchor="ms")
        im.save(os.path.join(SITE, "og", "email-pro-xray.png"), compress_level=6)
        info["xray"] = {"file": "email-pro-xray.png", "alt": f"Portfolio X-ray of a sample portfolio ($10,000 each in {', '.join(pf)}): "
                        f"${inc:,.0f} a year in dividends; these 5 stocks are {share:.1f}% of the S&P 500 (by {etf}'s holdings); together they move {tiles[2][0]} as much as the S&P 500 (beta, last year).",
                        "inc": round(inc), "share": round(share, 1), "pf": pf}

    for k in ("xray", "earnings"):
        if k in info: info[k]["url"] = og_url(info[k]["file"])
    write("og/email-pro.json", json.dumps(info, separators=(",", ":")))

# ---------- stock pages ----------
CSS = """:root{color-scheme:dark;--bg:light-dark(#f5f6f9,#0b1020);--card:light-dark(#fff,#121a2e);--card2:light-dark(#eef1f6,#182238);--ink:light-dark(#121826,#e8ecf4);--soft:light-dark(#3a4356,#c3cbdb);--mut:light-dark(#5f6b82,#8f9bb3);--line:light-dark(#dfe3ec,#24304a);--line2:light-dark(#cfd5e2,#2f3d5a);--brand:light-dark(#b7862b,#dcae4f);--brand-fill:#dcae4f;--brand-fill-hi:#e8bf66;--brand-ink:light-dark(#8a5f0e,#e2b75c);--brandbg:light-dark(#f6ecd6,#2a2513);--brand2:light-dark(#7a5410,#efcd84);--on-brand:#151004;--teal:light-dark(#12805f,#45c48e);--teal2:light-dark(#0b5e46,#7fd9ae);--tealbg:light-dark(#e1f3ea,#12291f);--coral:light-dark(#b8432a,#ff7b72);--coralbg:light-dark(#fbe8e2,#35191a);--amb:light-dark(#a8551a,#f2a46b);--slate:light-dark(#4c5d7d,#9fb0d0);--slatebg:light-dark(#e6ebf4,#1c2540);--on-solid:light-dark(#fff,#0b1020)}
:root[data-theme=light]{color-scheme:light}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 "Instrument Sans",system-ui,sans-serif;-webkit-font-smoothing:antialiased}
a{color:var(--brand-ink)}
main.wrap{padding-top:clamp(36px,5vw,64px);padding-bottom:80px}h1{font:400 clamp(36px,5vw,56px)/1.05 "Instrument Serif",Georgia,serif;margin:0 0 10px;letter-spacing:-.01em;text-wrap:balance}h2,h3{text-wrap:balance}p,li,dd,td{text-wrap:pretty}a{text-decoration:none}a:not([class]):hover{color:var(--ink)}
h2{font-size:18px;margin:28px 0 10px}
h1 .lgw{display:block;box-sizing:border-box;width:auto;height:auto;max-width:200px;max-height:48px;padding:10px 14px;border-radius:11px;background:#fff;margin:0 0 12px;box-shadow:inset 0 0 0 1px var(--line)}h1 .lg{width:44px;height:44px;border-radius:11px;background:#fff;object-fit:contain;vertical-align:-6px;margin-right:12px;box-shadow:inset 0 0 0 1px var(--line)}.mut{color:var(--mut)}.up{color:var(--teal)}.dn{color:var(--coral)}.num{font-variant-numeric:tabular-nums}
.kread{margin:16px 0 0;padding:12px 16px;border:1px solid var(--line);border-left:3px solid var(--brand);border-radius:12px;background:var(--card);font-size:15.5px;line-height:1.5;max-width:880px;text-wrap:pretty}.kread b{display:block;font-size:12px;letter-spacing:.04em;text-transform:uppercase;color:var(--brand-ink,var(--brand));margin-bottom:2px}.hero{display:flex;gap:22px;align-items:center;flex-wrap:wrap;margin-top:18px}.hero>div:last-child{flex:1 1 200px;min-width:0}
.ring{position:relative;width:96px;height:96px;flex:none}.ring svg{position:absolute;inset:0}
.ring span{position:absolute;inset:0;display:grid;place-items:center;font:400 44px/1 "Instrument Serif",Georgia,serif}
.rt{display:inline-flex;align-items:center;justify-content:center;height:32px;padding:0 14px;border-radius:999px;font-size:15px;font-weight:600;line-height:1}
.r-flag{background:var(--brand-fill);color:var(--on-brand)}.r-steady{background:var(--card2);color:var(--ink);box-shadow:inset 0 0 0 1px var(--line2)}.r-sound{background:var(--card2);color:var(--soft)}.r-fair{background:transparent;color:var(--mut);box-shadow:inset 0 0 0 1px var(--line2)}.r-choppy{background:var(--coralbg);color:var(--coral)}.r-rough{background:var(--coral);color:var(--on-solid)}
.grades{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:1px;background:var(--line);border:1px solid var(--line);border-radius:14px;overflow:hidden;margin-top:22px}
.grades div{background:var(--card);padding:12px;text-align:center}.grades b{display:block;font-size:26px;line-height:1.1}.grades span{font-size:12px;color:var(--mut);font-weight:600}
.gA{color:var(--ink)}.gB{color:var(--ink)}.gC{color:var(--mut)}.gD,.gF{color:var(--coral)}.g-{color:var(--mut)}
ul.list{list-style:none;margin:0;padding:4px 14px;background:var(--card);border:1px solid var(--line);border-radius:14px}
ul.list li{display:flex;gap:10px;padding:9px 2px;border-top:1px solid var(--line);align-items:baseline}ul.list li:first-child{border-top:0}
ul.list .pt{margin-left:auto;font-variant-numeric:tabular-nums;font-weight:600}
ul.checks{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));column-gap:18px}ul.checks li:nth-child(2){border-top:0}
@media(min-width:1000px) and (max-width:1400px){ul.checks{grid-template-columns:minmax(0,1fr)}ul.checks li:nth-child(2){border-top:1px solid var(--line)}}ul.checks li>span:first-child{font-weight:700;width:14px;flex:none}
@media(max-width:560px){ul.checks{grid-template-columns:minmax(0,1fr)}ul.checks li:nth-child(2){border-top:1px solid var(--line)}}
.cta{display:inline-flex;align-items:center;justify-content:center;gap:8px;min-height:44px;padding:0 20px;border-radius:10px;background:var(--brand-fill);color:var(--on-brand);font-weight:600;text-decoration:none;line-height:1}
.btn2{display:inline-flex;align-items:center;justify-content:center;min-height:44px;padding:0 16px;border:1px solid var(--line2);border-radius:10px;color:var(--soft);text-decoration:none;font-weight:500;line-height:1}
.row{display:flex;gap:10px;flex-wrap:wrap;margin-top:22px}
.cols{display:grid;grid-template-columns:minmax(0,1fr);column-gap:28px;align-items:start}
@media(min-width:1000px){.cols{grid-template-columns:repeat(2,minmax(0,1fr))}.top{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);column-gap:28px;align-items:end}.top .grades{margin-top:0}}
@media(max-width:560px){.grades div{padding:10px 4px}.grades b{font-size:22px}.grades span{font-size:11px}}"""

BRAND = ('<svg width="32" height="32" viewBox="0 0 34 34" aria-hidden="true"><rect width="34" height="34" rx="9" fill="var(--brand)"/>'
         '<path d="M6 13h22l-3.5 7.5a3 3 0 0 1-2.7 1.7H12.2a3 3 0 0 1-2.7-1.7Z" fill="var(--on-brand)"/>'
         '<path d="M17 22.2v6.3" stroke="var(--on-brand)" stroke-width="2.6" stroke-linecap="round"/>'
         '<path d="M17 6v6.2M17 6l5.5 6.2H17" fill="var(--on-brand)" stroke="var(--on-brand)" stroke-width="1.4" stroke-linejoin="round"/></svg>')
RCLS = {"Flagship": "r-flag", "Steady": "r-steady", "Sound": "r-sound", "Fair": "r-fair", "Choppy": "r-choppy", "Rough": "r-rough"}

def ring(r, total):
    size, R = 96, 43
    C = 2 * 3.14159265 * R
    pctile = 1 - (r["rank"] - 1) / total
    col = "var(--brand)" if r["rating"] == "Flagship" else "var(--coral)" if r["rating"] == "Rough" else "var(--soft)"
    return (f'<div class="ring" role="img" aria-label="Keel Score {e(score_txt(r["score"]))}, {e(r["rating"])}">'
            f'<svg viewBox="0 0 {size} {size}"><circle cx="48" cy="48" r="{R}" fill="none" stroke="var(--card2)" stroke-width="6"/>'
            f'<circle cx="48" cy="48" r="{R}" fill="none" stroke="{col}" stroke-width="6" stroke-linecap="round" '
            f'stroke-dasharray="{C*pctile:.1f} {C:.1f}" transform="rotate(-90 48 48)"/></svg><span>{e(score_txt(r["score"]))}</span></div>')

EXTRA = {}

def recent_line(x, up="../../"):
    """The previous session's last trade (recentpx.py), with the source's required credit in the page's footnote."""
    px, d, d1, d5, m1, m3, m12, cap = x
    when = datetime.fromisoformat(d).strftime("%b %-d, %Y")
    moves = " · ".join(f"{lab} {pct(v, 1)}" for lab, v in (("1 day", d1), ("1 month", m1), ("3 months", m3), ("12 months", m12)) if v is not None)
    return (f'<p class="num" style="margin:4px 0 0;font-size:17px"><b>{e(price(px))}</b><sup><a href="#pxnote" aria-label="About this price">1</a></sup> <span class="mut" style="font-size:15px">{e(when)}'
            + (f" · {e(moves)}" if moves else "") + (f" · about {e(capf(cap))} market value" if cap else "") + '</span></p>')

def px_note(t, up="../../"):
    R = EXTRA.get("recent") or {}
    if t not in (R.get("v") or {}): return ""
    return (f'<p class="mut" id="pxnote" style="font-size:12px;margin-top:14px"><sup>1</sup> Last trade of the session on one US exchange, so it can differ slightly from the official close. '
            f'Not part of the Keel Score. <a href="{up}methodology#prices">About the prices</a>. <a href="{e(R["terms"])}" rel="noopener">{e(R["credit"])}</a></p>')

def delayed_line(t, up="../../"):
    """The last closing price the SEC has published for the stock (fails-to-deliver data, weeks behind), or ""."""
    D = EXTRA.get("delayed") or {}; x = (D.get("v") or {}).get(t)
    if not x:
        rc = ((EXTRA.get("recent") or {}).get("v") or {}).get(t)
        return recent_line(rc, up) if rc else ""
    rc = ((EXTRA.get("recent") or {}).get("v") or {}).get(t)
    if rc and rc[1] > x[1]: return recent_line(rc, up)
    px, d, m1, m3, m12, cap = x
    when = datetime.fromisoformat(d).strftime("%b %-d, %Y")
    moves = " · ".join(f"{lab} {pct(v, 1)}" for lab, v in (("1 month", m1), ("3 months", m3), ("12 months", m12)) if v is not None)
    nt = (D.get("n") or {}).get(t); newer = ""
    if nt:
        nd = datetime.fromisoformat(nt[1]).strftime("%b %-d, %Y")
        newer = (f'<p class="num" style="margin:4px 0 0;font-size:15px"><b style="font-weight:600">{e(price(nt[0]))}</b> <span class="mut">'
                 f'insider trade, {e(nd)} · {e(pct((nt[0] / px - 1) * 100, 1))} from the close below · <a href="{up}methodology#insiderpx">what this is</a></span></p>')
    return newer + (f'<p class="num" style="margin:4px 0 0;font-size:15px"><b style="font-weight:600">{e(price(px))}</b> <span class="mut">SEC close, {e(when)}'
            + (f" · {e(moves)}" if moves else "") + (f" · about {e(capf(cap))} market value" if cap else "")
            + f' · <a href="{up}methodology#delayed">delayed SEC data</a></span></p>')

def eps_txt(v):
    return "–" if v is None else (MINUS if v < 0 else "") + f"${abs(v):.2f}"

def _chg_txt(now, old):
    if now is None or old is None: return ""
    if abs(now - old) < 0.005: return '<span class="mut">unchanged</span>'
    up = now > old
    p = f" {abs((now - old) / abs(old) * 100):.1f}%" if abs(old) >= 0.05 else ""
    return f'<span class="{"up" if up else "dn"}">{"up" if up else "down"}{p}</span> from {eps_txt(old)}'

def outlook_section(t):
    """What analysts expect: consensus forecasts now vs a month ago, and the last four earnings surprises (outlook.py)."""
    import outlook as OL
    rec = ((EXTRA.get("outlook") or {}).get("v") or {}).get(t)
    when = ""
    if rec and rec.get("d"):
        wd = datetime.fromisoformat(rec["d"]); when = f", checked {wd.strftime('%b')} {wd.day}"
    head = f'<h2>What analysts expect <span class="mut" style="font-weight:400;font-size:13px">consensus forecasts, Nasdaq{when} · not part of the score</span></h2>'
    if not rec:
        return head + '<p class="mut">Analyst estimates for this stock are being collected and should appear within a day.</p>'
    if not rec.get("y"):
        return head + '<p class="mut">No analyst estimates are published for this stock.</p>'
    sig, _ = OL.signal(rec)
    chip = f'<span class="rt sm {"r-steady" if sig == "rising" else "r-choppy" if sig == "falling" else "r-fair"}" style="margin-right:6px">Estimates {sig}</span>' if sig else ""
    y, q = rec["y"], rec.get("q") or [None, None, None]
    li = [f'<li><span>{chip}For the fiscal year ending {e(rec.get("fy") or "")}, analysts expect <b>{eps_txt(y[0])}</b> a share, {_chg_txt(y[0], y[2])} a month ago.</span></li>']
    if q[0] is not None:
        li.append(f'<li><span>For the quarter ending {e(rec.get("fq") or "")}: <b>{eps_txt(q[0])}</b>, {_chg_txt(q[0], q[2])} a month ago.</span></li>')
    sv = rec.get("s") or []
    if sv:
        beats = sum(1 for x in sv if x[3] is not None and x[3] > 0)
        avg = sum((x[3] or 0) for x in sv) / len(sv)
        li.append(f'<li><span>Beat the forecast in <b>{beats} of the last {len(sv)}</b> quarters, by {MINUS if avg < 0 else ""}{abs(avg):.1f}% on average.</span></li>')
        tbl = '<p class="mut" style="font-size:13px;margin:8px 0 0">Quarter by quarter (reported, expected, surprise) is part of <a href="../../pricing">Keel Pro</a>.</p>'
    else:
        tbl = ""
    return head + f'<ul class="list">{"".join(li)}</ul>' + tbl

CHECK_UNITS = {0: "%", 1: "%", 2: "%", 3: "%", 4: "x", 5: "", 6: "%"}
PROX_NAMES = {0: "Earnings growth", 1: "Sales growth", 2: "Net margin", 3: "Free-cash-flow margin", 4: "Net debt to EBITDA", 5: "P/E", 6: "Change in share count"}
def prox_lines(p, px):
    """The free part of 'what would change this rating' (prox.py): points to the next rating and the prices that change it."""
    need, nxt, spare, lower, up, down, _ = p
    li = []
    if nxt:
        keep = f" It can lose {spare} point{'s' if spare != 1 else ''} and stay where it is." if spare is not None else ""
        li.append(f"<b>{need} point{'s' if need != 1 else ''}</b> from {e(nxt)}.{keep}")
    else:
        li.append(f"Keel's top rating. It can lose {spare} point{'s' if spare != 1 else ''} and stay Flagship." if spare else "Keel's top rating, right at the cut-off: losing a point would make it Steady.")
    pm = []
    if up is not None and nxt: pm.append(f"a rise of <b>{up:g}%</b> (to {e(price(px * (1 + up / 100)))}) would make it {e(nxt)}")
    if down is not None and lower: pm.append(f"a fall of <b>{down:g}%</b> (to {e(price(px * (1 - down / 100)))}) would make it {e(lower)}")
    if px is not None:
        li.append(("By price alone: " + "; ".join(pm) + ".") if pm else "No price move within 25% changes the rating on its own; it takes new filings.")
    return li

FLAG_TESTS = [("accruals", "Profits backed by cash", "Sloan accruals"), ("beneish", "Beneish M-score", "Beneish M-score"),
              ("altman", "Bankruptcy risk", "Altman Z-score"), ("dilution", "Dilution", "share count"), ("receivables", "Receivables vs sales", "receivables"),
              ("debtdue", "Debt due within a year", "current debt vs cash")]
def filing_url(cik, accn):
    return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accn.replace('-', '')}/{accn}-index.htm"

def flags_section(t):
    """Red flags from the filings (redflags.py): free shows how many tests raise a flag; the details are Pro."""
    x = ((EXTRA.get("flags") or {}).get("v") or {}).get(t)
    if not x: return ""
    fy = datetime.fromisoformat(x["fy"]).strftime("%b %Y")
    head = (f'<h2>Fault Lines: red flags from the filings <span class="mut" style="font-weight:400;font-size:13px">annual report for the year ended {e(fy)}, '
            f'<a href="{e(filing_url(x["cik"], x["src"]))}" target="_blank" rel="noopener">SEC filing</a> · not part of the score</span></h2>')
    n = len(x["flags"]); ran = [name for k, name, _ in FLAG_TESTS if k != "altman" or "z" in x]
    lead = (f'<b>{n} of {len(ran)}</b> warning tests raise a flag.' if n else f'<b>None</b> of the {len(ran)} warning tests raises a flag.')
    fs = f' Financial strength (Piotroski): <b>{x["fs"]} of 9</b>.' if x.get("fs") is not None and x.get("fn") == 9 else ""
    return (head + f'<ul class="list"><li><span>{lead}{fs}</span></li><li><span class="mut">Tests: {e(", ".join(ran))}.</span></li></ul>'
            '<p class="mut" style="font-size:13px;margin:8px 0 0">Which tests flag, the numbers behind each and what they mean are part of <a href="../../pricing">Keel Pro</a>. '
            'A flag is a reason to look closer, not a verdict.</p>')

LENS_X = {"demanding": "more than", "in line": "about the same as", "modest": "less than"}
LENS_R = {"high": "its value leans on profits far in the future, so rising interest rates weigh on it more than on most stocks",
          "medium": "about average among stocks",
          "low": "more of its value comes from profits in the next few years, so interest rates move it less than most stocks"}
def lens_lines(ln):
    li = []
    if ln.get("x"):
        li.append(f'What the price assumes: <b>{e(ln["x"])}</b> growth, {LENS_X[ln["x"]]} the company\'s recent sales growth.')
    li.append(f'Interest-rate sensitivity: <b>{e(ln["rl"])}</b>; {LENS_R[ln["rl"]]}.')
    return li

def insider_section(t):
    s = ((EXTRA.get("isig") or {}).get("v") or {}).get(t)
    if not s: return ""
    head = '<h2>Insider Conviction: insider signals <span class="mut" style="font-weight:400;font-size:13px">open-market purchases, last 90 days (SEC Form 4) · not part of the score</span></h2>'
    li = [f'{"<b>Cluster buying:</b> " if s["cluster"] else ""}{s["buyers30"]} insider{"s" if s["buyers30"] != 1 else ""} bought in the last 30 days; {len(s["buys"])} purchase{"s" if len(s["buys"]) != 1 else ""} in 90 days.']
    if s["opp"] or s["routine"]:
        li.append(f'{s["opp"]} opportunistic and {s["routine"]} routine purchase{"s" if s["opp"] + s["routine"] != 1 else ""}, judged by each buyer\'s own trading pattern.')
    body = "".join(f"<li><span>{x}</span></li>" for x in li)
    return (head + f'<ul class="list">{body}</ul><p class="mut" style="font-size:13px;margin:8px 0 0">Routine buyers trade in the same month every year and carry little information; '
            'purchases that break a buyer\'s pattern have historically carried more (Cohen, Malloy and Pomorski, 2012). Who bought, how much and which kind each purchase was are part of '
            '<a href=\"../../pricing\">Keel Pro</a>.</p>')

def lens_section(t):
    ln = ((EXTRA.get("lenses") or {}).get("v") or {}).get(t)
    if not ln: return ""
    m = (EXTRA.get("lenses") or {}).get("m") or {}
    pxd = ln.get("pxDate"); pxd = datetime.fromisoformat(pxd).strftime("%b %-d") if pxd else ""
    head = f'<h2>Price Promise: what the price assumes <span class="mut" style="font-weight:400;font-size:13px">at the SEC\'s close of {pxd} and today\'s interest rates (10-year Treasury {m.get("rf", "")}%) · not part of the score</span></h2>'
    li = "".join(f"<li><span>{x}</span></li>" for x in lens_lines(ln))
    return (head + f'<ul class="list">{li}</ul><p class="mut" style="font-size:13px;margin:8px 0 0">From a reverse discounted-cash-flow model and the cash flows\' duration, explained in the '
            '<a href="../../methodology#extra">methodology</a>. The growth rate the price implies, the discount rate behind it and how much the value moves with each point of interest rates are part of '
            '<a href=\"../../pricing\">Keel Pro</a>.</p>')

CREDIT_X = {"very low": "the stock market sees almost no chance of default in the next year",
            "low": "a small chance of default in the next year",
            "elevated": "a real chance of default in the next year by this model: worth a close look at its debt",
            "high": "a high chance of default in the next year by this model: its debt deserves a close look",
            "no debt": "no debt on its latest balance sheet, so nothing to default on"}

FIL_RULES = ["Earnings growth", "Sales growth", "Profitability", "Cash generation", "Balance sheet", "Valuation", "Share count"]
def latest_filing(t):
    f = ((EXTRA.get("parthist") or {}).get("fil") or {}).get(t)
    if not f or not f.get("ch"): return None
    try:
        if (datetime.now(timezone.utc).date() - datetime.fromisoformat(f["d"]).date()).days > 120: return None
    except (TypeError, ValueError): return None
    return f

def filing_section(t):
    f = latest_filing(t)
    if not f: return ""
    fy = datetime.fromisoformat(f["fy"]).strftime("%b %Y")
    pts = lambda a, b: "" if a is None or b is None else f'<span class="pt {"up" if b > a else "dn"}">{"+" if b > a else "−"}{abs(b - a)}</span>'
    li = "".join(f'<li><span>{e(FIL_RULES[i])}: {"" if op is None else e(str(op)) + " → "}<b>{e(str(np))}</b> point{"s" if np not in (1, -1) else ""}</span>{pts(op, np)}</li>' for i, op, np, *_ in f["ch"] if i < len(FIL_RULES))
    head = f'<h2>What changed in the latest filing <span class="mut" style="font-weight:400;font-size:13px">annual report for the year ended {e(fy)}, picked up {e(datetime.fromisoformat(f["d"]).strftime("%b %-d"))}</span></h2>'
    return head + f'<ul class="list">{li}</ul><p class="mut" style="font-size:13px;margin:8px 0 0">The company checks this report moved. The figures behind each, before and after, are part of <a href="../../pricing">Keel Pro</a>.</p>'

# A4: the annual report a stock's company checks come from (the accession number Fault Lines keeps), when it is the same fiscal year
def source_link(t, fy):
    x = ((EXTRA.get("flags") or {}).get("v") or {}).get(t)
    if not (x and fy and x.get("src") and x.get("cik") and x.get("fy")): return ""
    try:
        if abs((datetime.fromisoformat(x["fy"]) - datetime.fromisoformat(str(fy)[:10])).days) > 10: return ""
    except ValueError: return ""
    return f' · <a href="{e(filing_url(x["cik"], x["src"]))}" target="_blank" rel="noopener" title="SEC accession {e(x["src"])}">the annual report</a>'

def credit_section(t):
    c = ((EXTRA.get("credit") or {}).get("v") or {}).get(t)
    if not c: return ""
    head = f'<h2>Credit Mirror: default risk read from the stock <span class="mut" style="font-weight:400;font-size:13px">with the SEC\'s delayed closes · not part of the score</span></h2>'
    li = f'<li><span>Default risk: <b>{e(c["x"])}</b>; {CREDIT_X[c["x"]]}.</span></li>'
    return (head + f'<ul class="list">{li}</ul><p class="mut" style="font-size:13px;margin:8px 0 0">Keel\'s lens built on the Merton (1974) model and Bharath and Shumway\'s (2008) distance to default, '
            'explained in the <a href="../../methodology#lenses">methodology</a>. The distance to default, the one-year probability, where it ranks and the inputs behind it are part of '
            '<a href=\"../../pricing\">Keel Pro</a>.</p>')

# Earnings Surprise (surprise.py, SEC filings only): the labels are public; the numbers are Pro
SD_S = {"large upside": "<b>far above</b> the company's own trend, among the top 10% of reports this season", "upside": "<b>above</b> the company's own trend",
        "in line": "<b>in line</b> with the company's own trend", "downside": "<b>below</b> the company's own trend",
        "large downside": "<b>far below</b> the company's own trend, among the bottom 10% of reports this season"}
def sd_lab(t): return ((EXTRA.get("sur") or {}).get("lab") or {}).get(t)
def sd_lines(l):
    out = [f"Last quarter's earnings per share: {SD_S[l[0]]}."]
    if l[0].startswith("large"):
        out.append(f'About {l[1]} of the 60 trading days left in which prices have tended to keep drifting the way of a large surprise.' if l[1] else 'The 60-day drift window after the report has closed.')
    return out
def sd_section(t):
    l = sd_lab(t)
    if not l or l[0] not in SD_S: return ""
    head = '<h2>Earnings Surprise: last quarter against the company\'s own trend <span class="mut" style="font-weight:400;font-size:13px">from SEC filings · not part of the score</span></h2>'
    return (head + '<ul class="list">' + "".join(f"<li><span>{x}</span></li>" for x in sd_lines(l)) + '</ul><p class="mut" style="font-size:13px;margin:8px 0 0">Keel\'s lens on standardized unexpected earnings, with no analysts\' forecasts (Foster, Olsen and Shevlin, 1984), and the drift that has tended to follow (Bernard and Thomas, 1989), explained in the '
            '<a href="../../methodology#lenses">methodology</a>. The earnings behind it, the size of the surprise, where it ranks this season and the company\'s record are part of <a href="../../pricing">Keel Pro</a>.</p>')

# Earnings Outlook (forecast.py, SEC filings only): the direction and the model's own hit rates are public; the numbers are Pro
FC_X = {"likely to rise": "next year's earnings per share are <b>likely to rise</b> by more than 10%",
        "likely to fall": "next year's earnings per share are <b>likely to fall</b> by more than 10%",
        "about flat": "next year's earnings per share are likely to be <b>about flat</b>, within 10%",
        "into a loss": "the model expects next year to turn <b>into a loss</b>",
        "back to profit": "the model expects next year to be <b>back to profit</b>",
        "loss narrowing": "the model expects the loss to <b>narrow</b> next year",
        "loss widening": "the model expects the loss to <b>widen</b> next year"}
def fc_lab(t): return ((EXTRA.get("fc") or {}).get("lab") or {}).get(t)
def fc_record():
    ch = ((EXTRA.get("fc") or {}).get("m") or {}).get("check") or []
    if not ch: return ""
    up = ", ".join(f'{c["upHit"]:.0f}% in {c["year"]}' for c in ch); dn = ", ".join(f'{c["downHit"]:.0f}% in {c["year"]}' for c in ch)
    bu = ", ".join(f'{c["baseUp"]:.0f}%' for c in ch); bd = ", ".join(f'{100 - c["baseUp"]:.0f}%' for c in ch)
    return (f" Checked on data that existed at the time: when it called a rise of more than 10%, earnings rose {up} (against {bu} of all companies); "
            f"when it called a fall, they fell {dn} (against {bd}). A direction, not a promise.")
def fc_section(t):
    l = fc_lab(t)
    if not l or l not in FC_X: return ""
    head = '<h2>Earnings Outlook: next year, from the filings <span class="mut" style="font-weight:400;font-size:13px">a statistical model, no analysts · not part of the score</span></h2>'
    return (head + f'<ul class="list"><li><span>By Keel\'s model, {FC_X[l]}.</span></li></ul><p class="mut" style="font-size:13px;margin:8px 0 0">One regression fitted on 10 years of SEC filings for all companies (Hou, van Dijk and Zhang, 2012; Li and Mohanram, 2014), explained in the '
            '<a href="../../methodology#lenses">methodology</a>.' + fc_record() + ' The forecast, the figures behind it and a model P/E are part of <a href="../../pricing">Keel Pro</a>.</p>')

# Deal Lens (corpfin.py): the debt maturity ladder (facts) and the comps and buyout readings are public; the numbers are Pro
def bigmoney(v):
    return "–" if v is None else f"${v / 1e9:.1f}B" if v >= 1e9 else f"${v / 1e6:.0f}M" if v >= 1e6 else f"${v:,.0f}"
DL_C = {"cheaper than peers": "valued at least 25% below its closest peers", "richer than peers": "valued at least 25% above its closest peers", "in line with peers": "valued in line with its closest peers"}
DL_B = {"fits a buyout": "a buyer could take it over with debt and likely earn 20% a year or more by Keel's simple model",
        "possible": "a leveraged buyout could earn 15 to 20% a year by Keel's simple model", "hard": "a leveraged buyout wouldn't pay by Keel's simple model"}
def deal_section(t):
    o = ((EXTRA.get("cf") or {}).get("v") or {}).get(t) or {}
    c, b, lad = (o.get("comps") or {}).get("x"), (o.get("lbo") or {}).get("x"), o.get("ladder")
    if not (c or b or lad): return ""
    li = []
    if c: li.append(f"Against its peers: <b>{e(c)}</b>, {DL_C[c]}.")
    if b: li.append(f"Buyout screen: <b>{e(b)}</b>; {DL_B[b]}.")
    if lad:
        names = ["next 12 months", "year 2", "year 3", "year 4", "year 5", "after year 5"]
        li.append("Debt coming due: " + ", ".join(f"{bigmoney(v)} {n}" for v, n in zip(lad["due"], names) if v) + (f"; cash {bigmoney(lad['cash'])}" if lad.get("cash") is not None else "") + ".")
    head = '<h2>Deal Lens: debt, peers and buyout math <span class="mut" style="font-weight:400;font-size:13px">SEC filings and the SEC\'s delayed closes · not part of the score</span></h2>'
    return (head + '<ul class="list">' + "".join(f"<li><span>{x}</span></li>" for x in li) + '</ul><p class="mut" style="font-size:13px;margin:8px 0 0">Peers are up to 8 companies in the same industry, closest in sales; the buyout screen is a simple published leveraged-buyout model, explained in the '
            '<a href="../../methodology#lenses">methodology</a>. The peer table with every multiple and the buyout numbers are part of <a href="../../pricing">Keel Pro</a>. Mergers, offerings, private raises and activist stakes are on <a href="../../app#deals">Deals</a>.</p>')

# Macro Fingerprint (fingerprint.py): the strongest clear link is public; the numbers are Pro
FP_NAMES = ["rates", "dollar", "oil", "credit"]
FP_WHEN = {"rates": "interest rates rise", "dollar": "the dollar strengthens", "oil": "oil prices rise", "credit": "credit gets tighter (junk-bond spreads widen)"}
def fp_top(t):
    v = ((EXTRA.get("fp") or {}).get("v") or {}).get(t)
    if not v: return None
    j = max(range(4), key=lambda i: abs(v[i][1]))
    return [FP_NAMES[j], 1 if v[j][0] > 0 else -1] if abs(v[j][1]) >= 2 else ["none", 0]
def fp_line(top):
    if top[0] == "none": return "No clear link to interest rates, the dollar, oil or credit over the past year: beyond the market, it moves on its own news."
    return f'Strongest link: it tends to <b>{"rise" if top[1] > 0 else "fall"}</b> when {FP_WHEN[top[0]]}, beyond what the market\'s own move explains.'
def fp_section(t):
    top = fp_top(t)
    if not top: return ""
    head = '<h2>Macro Fingerprint: what moves it besides the market <span class="mut" style="font-weight:400;font-size:13px">the past year of daily moves · not part of the score</span></h2>'
    return (head + f'<ul class="list"><li><span>{fp_line(top)}</span></li></ul><p class="mut" style="font-size:13px;margin:8px 0 0">Keel\'s lens on multi-factor pricing (Ross, 1976; Chen, Roll and Ross, 1986), explained in the '
            '<a href="../../methodology#lenses">methodology</a>. How much it moves for a given change in rates, the dollar, oil and credit, and your portfolio\'s hidden bets, are part of <a href="../../pricing">Keel Pro</a>.</p>')

# Cycle Compass (cycle.py): the phase is public (compass.json); each stock's own record is Pro
CYCLE_TILT = {1: "usually leads", -1: "usually lags", 0: "has no usual lean"}
def cycle_fit(sector):
    C = EXTRA.get("compass") or {}
    if not C.get("phase") or not sector or sector == "Miscellaneous": return None
    return 1 if sector in C["fav"] else -1 if sector in C["lag"] else 0
def cycle_section(t, sector):
    C = EXTRA.get("compass") or {}; fit = cycle_fit(sector)
    if fit is None: return ""
    sr = next((x for x in C.get("sectors") or [] if x[0] == sector), None)
    did = (f' Over the past year, in the {sr[2]} months of this phase, {e(sector)} stocks did <b>{"+" if sr[1] >= 0 else "−"}{abs(sr[1]):.1f}%</b> a month '
           f'{"better" if sr[1] >= 0 else "worse"} than all stocks, on average.') if sr else ""
    head = f'<h2>Cycle Compass: the business cycle <span class="mut" style="font-weight:400;font-size:13px">economy now: <b>{e(C["phase"])}</b> · not part of the score</span></h2>'
    li = f'<li><span>In this phase {e(sector)} {CYCLE_TILT[fit]}.{did}</span></li>'
    return (head + f'<ul class="list">{li}</ul><p class="mut" style="font-size:13px;margin:8px 0 0">{e(C["say"])} Keel\'s lens on the Investment Clock, explained in the '
            '<a href="../../methodology#lenses">methodology</a>; the whole picture is on the <a href="../../app#economy">Economy</a> page.'
            + (' How this stock itself did in these months is part of <a href="../../pricing">Keel Pro</a>.' if sr else "") + '</p>')

# The Keel Read: one plain sentence per stock from fixed rules (grades, chart, lens summaries); the same rules as keelRead() in app.html
READ_POS = [(2, "highly profitable"), (1, "fast-growing"), (3, "financially strong"), (0, "cheaply priced")]
READ_NEG = [(2, "weak profits"), (1, "shrinking sales or earnings"), (3, "a stretched balance sheet"), (0, "an expensive price")]
READ_X = {"demanding": "the price assumes more growth than it has been delivering", "modest": "the price assumes less growth than it has been delivering",
          "in line": "the price assumes about the growth it has been delivering"}
def keel_read(g, passed, x=None, nflags=None, credit=None, cluster=False):
    g = g or "-----"
    pos = [w for i, w in READ_POS if g[i] == "A"][:2]
    neg = [w for i, w in READ_NEG if g[i] in "DF"]
    lead = f"A {', '.join(pos)} company" if pos else (f"A company with {' and '.join(neg[:2])}" if neg else "A middle-of-the-pack company on the fundamentals")
    parts = [lead]
    if x in READ_X: parts.append(READ_X[x])
    if passed is not None: parts.append("the chart is trending up" if passed >= 10 else "the chart is trending down" if passed <= 4 else "the chart is mixed")
    out = "; ".join(parts) + "."
    watch = (neg[:2] if pos else []) + ([f"{nflags} accounting red flags"] if nflags and nflags >= 2 else []) + (["a high default risk"] if credit == "high" else [])
    if watch: out += " Watch: " + (", ".join(watch[:-1]) + " and " + watch[-1] if len(watch) > 1 else watch[0]) + "."
    if cluster: out += " Several insiders have been buying together."
    return out

def stock_read(r):
    t = r["t"]
    ln = ((EXTRA.get("lenses") or {}).get("v") or {}).get(t) or {}
    fl = ((EXTRA.get("flags") or {}).get("v") or {}).get(t) or {}
    cr = ((EXTRA.get("credit") or {}).get("v") or {}).get(t) or {}
    si = ((EXTRA.get("isig") or {}).get("v") or {}).get(t) or {}
    return keel_read(r.get("g"), r.get("passed"), ln.get("x"), len(fl.get("flags") or []) if fl else None, cr.get("x"), bool(si.get("cluster")))

def prox_section(t, px):
    p = ((EXTRA.get("prox") or {}).get("v") or {}).get(t)
    if not p: return ""
    head = '<h2>Tipping Point: what would change this rating <span class="mut" style="font-weight:400;font-size:13px">at today\'s numbers</span></h2>'
    li = "".join(f"<li><span>{x}</span></li>" for x in prox_lines(p, px))
    note = ("Holds each company\'s filings, its moving averages and 52-week range, and today\'s rating cut-offs as they are. " if px is not None
            else "Holds each company\'s filings and today\'s rating cut-offs as they are. ")
    return (head + f'<ul class="list">{li}</ul><p class="mut" style="font-size:13px;margin:8px 0 0">{note}'
            'Check by check, the values that add or take away a point at the next filing, and alerts when a stock you follow is one point from a new rating, are part of <a href="../../pricing">Keel Pro</a>.</p>')

def valuation_section(t):
    """Valuation against its industry, all stocks and itself a year ago (stats.py)."""
    v = (((EXTRA.get("stats") or {}).get("v") or {}).get(t) or {}).get("val")
    head = '<h2>Valuation <span class="mut" style="font-weight:400;font-size:13px">latest annual filing and today\'s price</span></h2>'
    if not v:
        return head + '<p class="mut">Not enough filing data to compare this stock\'s valuation.</p>'
    grp = e(v["g"]) + " stocks"
    li = []
    if v.get("pe") is not None:
        md = f' (median {v["md"]:.1f})' if v.get("md") else ""
        ago = f' About a year ago: {v["pe1y"]:.1f}.' if v.get("pe1y") else ""
        li.append(f'<li><span><b>P/E {v["pe"]:.1f}.</b> Cheaper than {v["c"][0]}% of {grp}{md} and {v["m"][0]}% of all stocks.{ago}</span></li>')
    else:
        li.append('<li><span class="mut">No P/E: the company lost money in its last fiscal year.</span></li>')
    if v.get("ps") is not None:
        li.append(f'<li><span><b>Price to sales {v["ps"]:.1f}.</b> Cheaper than {v["c"][1]}% of {grp} and {v["m"][1]}% of all stocks.</span></li>')
    if v.get("fy") is not None:
        li.append(f'<li><span><b>Free-cash-flow yield {v["fy"]:.1f}%.</b> Higher than {v["c"][2]}% of {grp} and {v["m"][2]}% of all stocks.</span></li>')
    return head + f'<ul class="list">{"".join(li)}</ul><p class="mut" style="font-size:13px;margin:8px 0 0">Compared with {v["n"]:,} {grp}. Cheap isn\'t automatically good: a low price often reflects real problems.</p>'

def fit(*parts, limit=160):
    """A search-result description: the first part, then each further part that still fits within the limit."""
    out = parts[0]
    for p in parts[1:]:
        if len(out) + 1 + len(p) <= limit: out += " " + p
    return out

def stock_title(t, nm, r):
    """Under about 65 characters, so search results show it whole: the short company name, then without it."""
    s = f"{t} Keel Score: {score_txt(r['score'])} ({r['rating']})"
    for cand in (f"{s} · {nm} stock rating", f"{s} · {nm} stock", f"{s} · {t} stock rating"):
        if len(cand) <= 65: return cand
    return f"{s} · {t} stock rating"

def stock_desc(t, nm, r, total):
    """What the search result says: the rating, then the checks that moved the score most (on a tie, those that point the
    way the rating does), in the page's own words. A margin over 100% needs the page's context, so it stays out."""
    way = 1 if r["score"] >= 0 else -1
    facts = [say(i, x) + "." for i, x in sorted(((i, x) for i, x in enumerate(r["f"]) if x and x[0] and i != 5 and not (i in (2, 3) and abs(x[1] or 0) > 100)), key=lambda c: (-abs(c[1][0]), -way * c[1][0]))]
    rank = f"{r['rank']:,}" + re.sub(r"\d", "", ordinal(r["rank"]))
    return fit(f"{nm} ({t}) is rated {r['rating']}: Keel Score {score_txt(r['score'])}, {rank} of {total:,} US stocks.", *facts[:3], "Every point shown, free.")

# ---------- sitemap dates ----------
MONTHS = r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec|Mon|Tue|Wed|Thu|Fri|Sat|Sun|AM|PM|ET)\b"
def page_words(path, digits=False):
    """A page's visible words, without dates, times and (unless asked) numbers, which move every day on their own."""
    try:
        with open(os.path.join(SITE, path.strip("/"), "index.html") if path.endswith("/") else os.path.join(SITE, path.strip("/") + ".html")) as fh: s = fh.read()
    except OSError: return path
    m = re.search(r"<main.*?</main>", s, re.S)
    s = re.sub(r"<(script|style|svg)\b.*?</\1>|<[^>]+>", " ", m.group(0) if m else s, flags=re.S)
    if not digits: s = re.sub(MONTHS, " ", re.sub(r"\d(?:st|nd|rd|th)\b|[\d.,:%]+", " ", s))
    return " ".join(s.split())

def lastmods(day, rows, paths):
    """The day each page last really changed, for the sitemap: search engines ignore dates that move every day.
    A stock page changes with its name, rating, checks, insider buying, red flags, funds or dividends; a new rank, price or
    interest rate alone doesn't count. sitemap_dates.json keeps {path: [fingerprint, day]} between runs."""
    import hashlib
    old = load("sitemap_dates.json", {}) or {}
    ex = lambda k, t: ((EXTRA.get(k) or {}).get("v") or {}).get(t)
    sig = {}
    for r in rows:
        t = r["t"]; fl, dv, fd = ex("flags", t), ex("div", t), ex("funds", t)
        sig[t] = [r["n"], r["s"], r.get("i"), r["score"], r["rating"], r["f"], r.get("fy"), (r.get("ins") or [None])[:2],
                  [fl.get("fy"), sorted(map(str, fl.get("flags") or []))] if fl else None, dv[:3] if dv else None, fd[0] if fd else None]
    out = {}
    for p in paths:
        kind = p.strip("/").split("/")
        if p in ("/", "/app", "/status"): what = day                                          # the day's ratings and data are the page
        elif kind[0] == "stocks" and len(kind) == 2 and kind[1] in sig: what = sig[kind[1]]
        elif kind[0] == "compare" and len(kind) == 2: what = [sig.get(x) for x in kind[1].upper().split("-VS-")]
        else: what = page_words(p, digits=p in ("/record/", "/analysis/") or not p.endswith("/"))
        h = hashlib.sha256(json.dumps(what, sort_keys=True, default=str).encode()).hexdigest()[:12]
        out[p] = [h, old[p][1] if p in old and old[p][0] == h else day]
    write("sitemap_dates.json", json.dumps(out, separators=(",", ":")))
    return {p: d for p, (_, d) in out.items()}

def page(r, D, total, events, has_og, has_feed, asof_txt, has_logo=False, wide=None):
    t, nm = r["t"], short(r["n"])
    url = f"{BASE}/stocks/{t}/"
    desc = stock_desc(t, nm, r, total)
    img = og_url(f"{t}.png") if has_og else og_url("keel.png")
    comp = []
    for i, x in enumerate(r["f"]):
        if not x: continue
        p = x[0]; cls = "up" if p > 0 else "dn" if p < 0 else "mut"
        comp.append(f'<li><span><b>{e(RULES[i])}.</b> {e(say(i, x))}</span><span class="pt {cls}">{signed(p)}</span></li>')
    missing = [RULES[i] for i, x in enumerate(r["f"]) if not x and (i != 5 or r.get("px") is not None)]   # valuation is paused without prices
    chk = r["passed"]
    chart_pts = chk - 7 if chk is not None else None
    checks = D.get("checks") or []
    passed_names = [c for i, c in enumerate(checks) if r["bits"] is not None and r["bits"] >> i & 1]
    failed_names = [c for i, c in enumerate(checks) if r["bits"] is not None and not r["bits"] >> i & 1]
    extra = []
    if r.get("ins"):
        n, usd = r["ins"][0], r["ins"][1]
        extra.append(f"<li><span><b>Insider buying.</b> {n} insider{'s' if n != 1 else ''} bought {e(capf(usd))} of stock on the open market in the last 90 days (SEC Form 4).{EXTRA.get('ins_late', '')}</span></li>")
    if r.get("e"):
        d = datetime.fromisoformat(r["e"][0])
        extra.append(f"<li><span><b>Next earnings.</b> {d.strftime('%B')} {d.day}, {d.year}{(', ' + e(r['e'][1])) if r['e'][1] else ''}{' (estimated: 52 weeks after the report a year earlier, from SEC filings; the company sets the date)' if len(r['e']) > 2 else ''}.</span></li>")
    dv = (EXTRA.get("div") or {}).get("v", {}).get(t)
    if dv and r.get("px") and (r.get("ccy") in (None, "USD")) and 0 < dv[0] / r["px"] * 100 <= 20:
        raises = "10 or more years in a row" if dv[2] >= 10 else f"{dv[2]} year{'s' if dv[2] != 1 else ''} in a row" if dv[2] else "not last year"
        extra.append(f"<li><span><b>Dividends.</b> Paid {e(money(dv[0]))} a share in {dv[1]}, a {dv[0] / r['px'] * 100:.2f}% yield at this price; "
                     f"raised {raises}{f', paying out {dv[4]}% of earnings' if dv[4] is not None else ''} (SEC filings).</span></li>")
    fd = (EXTRA.get("funds") or {}).get("v", {}).get(t)
    if fd:
        n, np_, sh, shp, val, pc, op, cl, top = fd
        ch = (sh / shp - 1) * 100 if np_ >= 20 and shp > 0 and sh / shp <= 4 else None
        try:
            wd = datetime.fromisoformat(EXTRA["funds"]["asOf"]); when = f"{wd.strftime('%B')} {wd.day}, {wd.year}"
        except (KeyError, ValueError):
            when = "the latest quarter's end"
        holders = ", ".join(x[0] for x in top[:3])
        shares = "" if ch is None else f", with {abs(ch):.1f}% {'more' if ch >= 0 else 'fewer'} shares"
        extra.append(f"<li><span><b>Fund ownership.</b> {n:,} funds held it on {e(when)} ({'+' if n >= np_ else MINUS}{abs(n - np_):,} from the quarter before){shares}. "
                     f"Largest holders: {e(holders)} (SEC Form 13F).</span></li>")
    sv = (EXTRA.get("shorts") or {}).get("v", {}).get(t)
    if sv:
        extra.append(f"<li><span><b>Short selling.</b> {sv[2]}% of reported trades over the last 5 days were short sales, against a 20-day normal of {sv[1]}% "
                     f"(FINRA daily short volume; most stocks run 40-55%).</span></li>")
    if r.get("r6") is not None:
        extra.append(f"<li><span><b>Last 6 months.</b> The price is {'up' if r['r6'] >= 0 else 'down'} {p1(r['r6'])}.</span></li>")
    hist = "".join(
        f"<li><span>{e(datetime.fromisoformat(ev['at']).strftime('%b %-d, %Y'))}: {'upgraded' if ev['kind']=='up' else 'downgraded'} "
        f"from {e(ev['from'])} to <b>{e(ev['to'])}</b>{('<br><span class=\"mut\" style=\"font-size:13px\">Why: ' + e('; '.join(ev['why'])) + '</span>') if ev.get('why') else ''}</span><span class=\"pt mut\">{e(score_txt(ev['s0']))} → {e(score_txt(ev['s1']))}</span></li>"
        for ev in events[:12])
    ir = r.get("ir")
    ind = f" · {ordinal(ir[0])} of {ir[1]} in {e(r['i'])}" if ir and r.get("i") else ""
    chg_cls = "up" if (r["chg"] or 0) > 0 and pct(r["chg"]) != "0.00%" else "dn" if (r["chg"] or 0) < 0 and pct(r["chg"]) != "0.00%" else "mut"
    fy = datetime.fromisoformat(r["fy"]) if r.get("fy") else None
    feed_link = f'<link rel="alternate" type="application/rss+xml" title="{e(t)} rating changes" href="feed.xml">' if has_feed else ""
    ld = {"@context": "https://schema.org", "@type": "WebPage", "name": f"{nm} ({t}) Keel Score", "url": url, "description": desc,
          "about": {"@type": "Corporation", "name": r["n"], "tickerSymbol": t}, "dateModified": D.get("asOf")}
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(stock_title(t, nm, r))}</title>
<meta name="description" content="{e(desc)}">
<link rel="canonical" href="{e(url)}">
<meta property="og:type" content="website"><meta property="og:site_name" content="Keel Ratings"><meta property="og:url" content="{e(url)}">
<meta property="og:title" content="{e(t)}: Keel Score {e(score_txt(r['score']))}, {e(r['rating'])}"><meta property="og:description" content="{e(desc)}">
<meta property="og:image" content="{e(img)}"><meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<meta name="theme-color" content="#0b1020"><script>try{{if(localStorage.getItem("keel-theme")==='"light"')document.documentElement.dataset.theme="light"}}catch(e){{}}</script><link rel="icon" href="../../icons/icon-192.png"><link rel="manifest" href="../../manifest.webmanifest">
{feed_link}<link rel="alternate" type="application/rss+xml" title="Keel rating changes" href="../../feed.xml">
<link rel="preload" href="../../fonts/instrument-sans.woff2" as="font" type="font/woff2" crossorigin><link rel="stylesheet" href="../../fonts/fonts.css">
<script type="application/ld+json">{json.dumps(ld)}</script>
<link rel="stylesheet" href="../../css/chrome.css"><link rel="stylesheet" href="../page.css"><script src="../../js/share.js" defer></script><script src="../../js/site.js" defer></script><script src="../../js/nudge.js" defer></script><script src="../../js/forms.js" defer></script></head>
<body>{chrome.header("../../")}
<main class="wrap">
<p class="mut" style="margin:0 0 4px">{e(r['s'] or '')}{(' · ' + e(r['i'])) if r.get('i') else ''}</p>
<h1>{f'<img class="lg" src="../../logos/{e(t)}.png" alt="" width="44" height="44">' if has_logo else f'<img class="lgw" src="../../logos/wide/{e(t)}.png" alt="" width="{wide[0]}" height="{wide[1]}">' if wide else ''}{e(nm)} ({e(t)})</h1>
{f'<p class="num" style="margin:0;font-size:17px"><b>{e(price(r["px"]))}</b> <span class="{chg_cls}">{e(pct(r["chg"]))}</span> <span class="mut">· {e(capf(r["cap"]))} market value · as of {e(asof_txt)}</span></p>' if r.get('px') is not None else f'<p class="num" style="margin:0;font-size:17px"><b>{e(capf(r.get("rev")))}</b> <span class="mut">annual sales · rated from SEC filings · as of {e(asof_txt)}</span></p>' + delayed_line(t)}
<div class="top"><div class="hero">{ring(r, total)}<div><span class="rt {RCLS[r['rating']]}">{e(r['rating'])}</span>
<p style="margin:8px 0 0">Keel Score <b>{e(score_txt(r['score']))}</b>. Ranks <b>{ordinal(r['rank'])}</b> of {total:,} US-listed stocks{ind}.</p>
<p class="mut" style="margin:2px 0 0;font-size:13px">{e(r['rating'])} means {e(RHELP[r['rating']])} of all stocks today.</p></div></div>
<div class="grades"{' style="grid-template-columns:repeat(3,minmax(0,1fr))"' if r.get('px') is None else ''}>{''.join(f'<div><b class="g{x}">{x if x != "-" else "–"}</b><span>{g}</span></div>' for i, (g, x) in enumerate(zip(["Value", "Growth", "Profit", "Health", "Momentum"], r['g'] or '-----')) if r.get('px') is not None or i not in (0, 4))}</div></div>
<p class="kread"><b>The Keel Read</b>{e(stock_read(r))}</p>
<div class="row"><a class="cta" href="../../app?s={e(t)}">Open live in Keel</a>{share_row(url, f"{t}: Keel Score {score_txt(r['score'])}, rated {r['rating']}. Every point of the score shown:")}{'<a class="btn2" href="feed.xml">Rating alerts (RSS)</a>' if has_feed else '<a class="btn2" href="../../feed.xml">All rating alerts (RSS)</a>'}</div>
{f'<section class="proxs">{prox_section(t, r["px"])}</section>' if ((EXTRA.get("prox") or {}).get("v") or {}).get(t) else ""}
{f'<section class="proxs">{flags_section(t)}</section>' if ((EXTRA.get("flags") or {}).get("v") or {}).get(t) else ""}
{f'<section class="proxs">{lens_section(t)}</section>' if ((EXTRA.get("lenses") or {}).get("v") or {}).get(t) else ""}
{f'<section class="proxs">{filing_section(t)}</section>' if latest_filing(t) else ""}
{f'<section class="proxs">{credit_section(t)}</section>' if ((EXTRA.get("credit") or {}).get("v") or {}).get(t) else ""}
{f'<section class="proxs">{insider_section(t)}</section>' if ((EXTRA.get("isig") or {}).get("v") or {}).get(t) else ""}
{f'<section class="proxs">{sd_section(t)}</section>' if sd_lab(t) else ""}
{f'<section class="proxs">{fc_section(t)}</section>' if fc_lab(t) else ""}
{f'<section class="proxs">{deal_section(t)}</section>' if deal_section(t) else ""}
{f'<section class="proxs">{fp_section(t)}</section>' if fp_top(t) else ""}
{f'<section class="proxs">{cycle_section(t, r["s"])}</section>' if cycle_fit(r["s"]) is not None else ""}
<div class="cols"><section><h2>Company checks <span class="mut" style="font-weight:400;font-size:13px">from SEC filings{(', fiscal year ended ' + fy.strftime('%b %Y')) if fy else ''}{source_link(t, r.get('fy'))}</span></h2>
<ul class="list">{''.join(comp) or '<li class="mut">No filing data yet.</li>'}{f'<li class="mut">Not enough data for: {e(", ".join(missing))}.</li>' if missing and comp else ''}</ul>
</section><section>{'' if r.get('px') is None else ''}<h2>Chart checks <span class="mut" style="font-weight:400;font-size:13px">{f'{chk} of 14 pass, {signed(chart_pts)} points' if chk is not None else ('not enough price history' if r.get('px') is not None else 'paused')}</span></h2>{'' if r.get('px') is not None else '<p class="mut" style="margin:0">The valuation check and the 14 chart checks need about a year of prices, so they are left out of the score for now. <a href="../../methodology#prices">Why</a>.</p>'}
{('<ul class="list checks">' + "".join(f'<li><span class="up" aria-label="passes">✓</span><span>{e(c)}</span></li>' for c in passed_names) + "".join(f'<li><span class="dn" aria-label="fails">✗</span><span>{e(c)}</span></li>' for c in failed_names) + '</ul>') if chk is not None else ''}
</section></div><div class="cols"><section>{valuation_section(t) if r.get("px") is not None else ""}{f'<h2>Rating history</h2><ul class="list">{hist}</ul>' if hist else ''}</section><section>{f'<h2>Also worth knowing</h2><ul class="list">{"".join(extra)}</ul>' if extra else ''}</section></div>
{EXTRA["seo"].stock_extras(dict(r, _ev=events), url) if EXTRA.get("seo") else ""}
<p class="mut" style="margin-top:26px;font-size:13px">The Keel Score adds up six company checks from SEC filings. Ratings come from where the score falls among all US-listed stocks each day. <a href="../../app#how">How the score works</a>.</p>
{px_note(t)}
</main>
{chrome.footer("../../")}
</body></html>"""

# ---------- static pages: link-preview tags, structured data, live numbers ----------
ORG = {"@type": "Organization", "@id": "https://keelratings.com/about#org", "name": "Lordan Labs LLC", "url": "https://keelratings.com/about",
       "email": "info@keelratings.com", "founder": {"@type": "Person", "name": "Sahap Gizlen", "sameAs": "https://www.linkedin.com/in/sahapgizlen/"}}
STATIC_PAGES = {
    "index.html": ("/", "Keel Ratings · every US stock, scored in the open", "Keel rates every US-listed stock every weekday from its SEC filings and shows every point behind each score. Free to use; Pro adds Keel's research lenses in full."),
    "app.html": ("/app", "Keel Ratings · every US stock, rated", "Ratings of every US-listed stock by the Keel Score: filters, plain-English screens, market map, fund ownership, insider buying, dividends and more."),
    "pricing.html": ("/pricing", "Keel Ratings pricing · free, or Pro for $15 a month", "Keel is free without signing up. Pro, $15 a month or $129 a year, adds Keel's research lenses in full, every alert, the weekly Pro briefing and CSV export."),
    "methodology.html": ("/methodology", "How the Keel Score works · Keel Ratings methodology", "The Keel Score adds up six company checks from SEC filings. Every point, every threshold and every data source, explained."),
    "terms.html": ("/terms", "Terms of Service · Keel Ratings", "The terms for using Keel, published by Lordan Labs LLC."),
    "privacy.html": ("/privacy", "Privacy Policy · Keel Ratings", "What Keel collects, why, and your choices. No ads, and we never sell your data."),
    "disclaimer.html": ("/disclaimer", "Disclaimer · Keel Ratings", "Keel publishes general, impersonal research. It is not investment advice, and Lordan Labs LLC is not an investment adviser or broker-dealer."),
    "404.html": ("/404", "Page not found · Keel Ratings", "That page isn't on Keel."),
    "developers.html": ("/developers", "Keel Ratings for developers and AI", "Connect Claude, ChatGPT or any MCP client to Keel's free MCP server, or use Keel's open JSON files and score badges."),
    "about.html": ("/about", "About Keel Ratings · what it is and why it exists", "Keel Ratings scores every US stock every weekday with one published formula and shows every point, so you can see where a stock stands, why, and what would change it."),
    "status.html": ("/status", "Keel Ratings data status · every source, when it last updated", "Where Keel's data comes from, when each source last updated, how often it should, and whether it is on time. Checked on every update."),
    "help.html": ("/help", "Keel Ratings help · user guide, tips and FAQ", "How to use Keel: read a stock's score, find stocks in plain English, follow a watchlist with alerts, check your portfolio, and answers to common questions."),
    "contact.html": ("/contact", "Contact Keel Ratings", "Questions, corrections or press: write to info@keelratings.com or use the contact form."),
}
STATIC_URLS = [("/", "hourly", "1.0"), ("/app", "hourly", "0.9"), ("/pricing", "weekly", "0.8"), ("/methodology", "monthly", "0.8"), ("/help", "monthly", "0.7"),
               ("/developers", "monthly", "0.5"), ("/status", "hourly", "0.3"), ("/about", "monthly", "0.6"), ("/contact", "yearly", "0.3"), ("/terms", "yearly", "0.2"), ("/privacy", "yearly", "0.2"), ("/disclaimer", "yearly", "0.2")]
AI_BOTS = ["GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "Claude-User", "Claude-SearchBot", "PerplexityBot", "Perplexity-User",
           "Google-Extended", "Applebot-Extended", "Applebot", "Bingbot", "DuckAssistBot", "Meta-ExternalAgent", "MistralAI-User", "CCBot"]

def robots():
    # search engines and AI assistants are welcome everywhere except the account API
    out = ["# Keel welcomes search engines and AI assistants. Cite us: https://keelratings.com", "User-agent: *", "Allow: /", "Disallow: /api/", "Disallow: /admin", ""]
    for b in AI_BOTS: out += [f"User-agent: {b}", "Allow: /", "Disallow: /api/", "Disallow: /admin", ""]
    return "\n".join(out + [f"Sitemap: {BASE}/sitemap.xml", ""])

def share_row(url, text):
    from urllib.parse import quote
    u, t = quote(url, safe=""), quote(text, safe="")
    links = [("X", f"https://x.com/intent/post?text={t}&url={u}"), ("Reddit", f"https://www.reddit.com/submit?url={u}&title={t}"),
             ("LinkedIn", f"https://www.linkedin.com/sharing/share-offsite/?url={u}"), ("Facebook", f"https://www.facebook.com/sharer/sharer.php?u={u}"),
             ("WhatsApp", f"https://wa.me/?text={t}%20{u}"), ("Email", f"mailto:?subject={t}&body={u}")]
    return (f'<span class="shr" data-url="{e(url)}" data-text="{e(text)}"><button class="btn2" type="button" data-share hidden>Share</button>'
            f'<button class="btn2" type="button" data-copy>Copy link</button>'
            + "".join(f'<a class="btn2" href="{e(h)}" target="_blank" rel="noopener nofollow">{n}</a>' for n, h in links) + "</span>")

def group_pts(r):
    """Points by group, the same way the app adds them up: value, growth, profitability, health, momentum, insider buying."""
    f = r.get("f") or [None] * 7
    def add(*ix):
        return None if all(not f[i] for i in ix) else sum((f[i][0] if f[i] else 0) for i in ix)
    ins = r.get("ins")
    return [f[5][0] if f[5] else None, add(0, 1), add(2, 3), add(4, 6), None if r.get("passed") is None else r["passed"] - 7,
            (3 if ins[0] >= 3 else 2 if ins[0] >= 2 else 1) if ins else 0]

def home_data(D, rows, logos):
    """Small file for the landing page: the ticker, live counts and a quick-look index of the 1,500 largest stocks."""
    H = D.get("health") or {}
    T = load("today.json") or {}
    C = load("crypto.json") or {}
    btc = next((c for c in C.get("coins", []) if c.get("sym") == "BTC"), None)
    by = {r["t"]: r for r in rows}
    up = [x for x in T.get("up", []) if x[0] in by]
    sz = lambda r: r.get("cap") or r.get("rev") or 0   # market value, or annual sales without prices
    up.sort(key=lambda x: -sz(by[x[0]]))
    flag = sorted((r for r in rows if r["rating"] == "Flagship"), key=lambda r: -sz(r))
    big = sorted(rows, key=lambda r: -sz(r))[:1500]
    F, DV, SH = load("funds.json") or {}, load("dividends.json") or {}, load("shorts.json") or {}
    ins = load("insiders.json") or {}
    return {
        "asOf": D.get("asOf"), "total": len(rows), "labels": D.get("labels"), "market": D.get("market"), "prices": D.get("prices", True),
        "mood": H.get("mood"), "spy": H.get("spy"), "comp": H.get("comp"), "adv": H.get("adv"), "dec": H.get("dec"),
        "highs": H.get("highs"), "lows": H.get("lows"),
        "btc": None,
        "up": [[x[0], x[1], x[2]] for x in up[:10]],
        "flag": [r["t"] for r in flag[:12]],
        "stats": {"funds": F.get("filers"), "dividends": len(DV.get("v", {})), "shorts": len(SH.get("v", {})),
                  "insiders": len(ins.get("buys") or []), "checks": 21 if D.get("prices", True) else 6},
        "f": ["n", "px", "chg", "score", "rating", "rank", "g", "passed", "s", "cap", "logo", "pts"],
        "v": {r["t"]: [r["n"], r["px"], r["chg"], r["score"], r["rating"], r["rank"], r["g"], r["passed"], r["s"], r["cap"], int(r["t"] in logos), group_pts(r)]
              for r in big},
    }

def llms_txt(D, rows, total):
    flag = sorted((r for r in rows if r["rating"] == "Flagship"), key=lambda r: -(r["cap"] or r.get("rev") or 0))[:15]
    day = (D.get("asOf") or "")[:10]
    return f"""# Keel Ratings

> Keel Ratings (keelratings.com) is a free stock-rating website. Every weekday it scores {total:,} US-listed stocks with one public formula, the Keel Score, built from SEC filings (six company checks: earnings and sales growth, profitability, cash generation, debt and share count), and it shows every point behind every score. It shows no stock prices, because it uses only data that is free to republish. Ratings come from where a score falls among all stocks that day: Flagship (top 2%), Steady (next 8%), Sound (to the top 35%), Fair (middle 30%), Choppy (next 20%), Rough (bottom 15%).

Keel is published by Lordan Labs LLC. It sells information only: it is not a broker-dealer or investment adviser, never handles money or trades, and gives the same impersonal research to every reader. Ratings come from SEC filings and update every weekday morning; Keel shows no stock prices.

## Key pages
- [How the Keel Score works]({BASE}/methodology): every check, threshold, weight and data source
- [Help]({BASE}/help): user guide, plain-English search words, tips, keyboard shortcuts and FAQ
- [Live ratings]({BASE}/app): all stocks with filters, plain-English screens, fund ownership and insider buying
- [Stock pages]({BASE}/stocks/AAPL/): one page per stock at {BASE}/stocks/TICKER/ with score, rating, grades and the checks in plain words
- [Pricing]({BASE}/pricing): free without signup; free account; Pro $15 a month or $129 a year (founding members $79 a year), with a 14-day free trial
- [Rating changes feed]({BASE}/feed.xml): every upgrade and downgrade (RSS)
- [Disclaimer]({BASE}/disclaimer), [Terms]({BASE}/terms), [Privacy]({BASE}/privacy), [Contact]({BASE}/contact)

## For AI assistants
- MCP server (Streamable HTTP, no key): {BASE}/api/mcp with tools get_stock, compare_stocks, screen_stocks, get_etf, list_etfs, rating_changes, market_summary. Details: [Keel for developers]({BASE}/developers)

## Open data
- [All scores]({BASE}/scores.json): JSON, one row per stock; field names in "fields"
- [ETFs scored by their holdings]({BASE}/etfs.json), with pages at {BASE}/etfs/TICKER/
- Lists: {BASE}/lists/, sectors: {BASE}/sectors/, head-to-head comparisons: {BASE}/compare/, weekly changes: {BASE}/weekly/
- [Daily changes]({BASE}/today.json): rating changes, insider buying, new filings
- The formula, rule by rule: {BASE}/methodology

## Largest Flagship-rated companies on {day}
{chr(10).join(f"- {r['n']} ({r['t']}): Keel Score {score_txt(r['score'])}, ranked {r['rank']:,} of {total:,}" for r in flag)}

When citing Keel, link the stock page and note the date: ratings change daily. Keel ratings describe public data, are not recommendations to buy or sell, and past performance does not guarantee future results.
"""

def inject_meta(total):
    """Absolute link-preview tags, canonical address, structured data and live counts for the hand-written pages."""
    stats = {"total": f"{total:,}"}
    try:
        h = load("home.json") or {}
        st = h.get("stats") or {}
        for k in ("funds", "dividends", "shorts"):
            if st.get(k): stats[k] = f"{st[k]:,}"
    except Exception:
        pass
    for fname, (path, title, desc) in STATIC_PAGES.items():
        ip = os.path.join(SITE, fname)
        try: src = open(ip).read()
        except OSError: continue
        url = BASE + path
        ld = [dict(ORG, **{"@context": "https://schema.org"}),
              {"@context": "https://schema.org", "@type": "WebPage", "name": title, "url": url, "description": desc,
               "publisher": {"@id": ORG["@id"]}, "isPartOf": {"@type": "WebSite", "name": "Keel Ratings", "url": BASE + "/"}}]
        if fname == "index.html":
            ld.append({"@context": "https://schema.org", "@type": "WebSite", "name": "Keel Ratings", "alternateName": "Keel", "url": BASE + "/",
                       "publisher": {"@id": ORG["@id"]},
                       "potentialAction": {"@type": "SearchAction", "target": BASE + "/app?q={search_term_string}", "query-input": "required name=search_term_string"}})
        if fname in ("index.html", "pricing.html"):
            ld.append({"@context": "https://schema.org", "@type": "WebApplication", "name": "Keel Ratings", "url": BASE + "/app",
                       "applicationCategory": "FinanceApplication", "operatingSystem": "Any (web browser)", "publisher": {"@id": ORG["@id"]},
                       "description": STATIC_PAGES["index.html"][2],
                       "offers": [{"@type": "Offer", "name": "Free", "price": "0", "priceCurrency": "USD"},
                                  {"@type": "Offer", "name": "Keel Pro, monthly", "price": "15.00", "priceCurrency": "USD"},
                                  {"@type": "Offer", "name": "Keel Pro, yearly", "price": "129.00", "priceCurrency": "USD"}]})
        faq = re.findall(r'<details class="faq"[^>]*>\s*<summary>(.*?)</summary>\s*<div>(.*?)</div>\s*</details>', src, re.S)
        if faq:
            strip = lambda x: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", x))).strip()
            ld.append({"@context": "https://schema.org", "@type": "FAQPage",
                       "mainEntity": [{"@type": "Question", "name": strip(q), "acceptedAnswer": {"@type": "Answer", "text": strip(a)}} for q, a in faq]})
        img = og_url("keel.png")
        meta = (f'<!--meta--><link rel="canonical" href="{e(url)}"><meta property="og:type" content="website">'
                f'<meta property="og:site_name" content="Keel Ratings"><meta property="og:url" content="{e(url)}">'
                f'<meta property="og:title" content="{e(title)}"><meta property="og:description" content="{e(desc)}">'
                f'<meta property="og:image" content="{e(img)}"><meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">'
                f'<meta name="twitter:card" content="summary_large_image">'
                + "".join('<script type="application/ld+json">' + json.dumps(x, separators=(",", ":")).replace("</", "<\\/") + "</script>" for x in ld)
                + "<!--/meta-->")
        new = re.sub(r"<!--meta-->.*?<!--/meta-->", lambda m: meta, src, count=1, flags=re.S)
        new = re.sub(r'(<[^>]*\bdata-stat="(\w+)"[^>]*>)[^<]*', lambda m: m.group(1) + stats.get(m.group(2), ""), new) if stats else new
        new = new.replace('data-base=""', f'data-base="{e(BASE)}"')
        new = re.sub(r'<base href="[^"]*" data-keelbase>', lambda m: f'<base href="{e(urlparse(BASE).path.rstrip("/") + "/")}" data-keelbase>', new)
        if new != src: write(fname, new)

def write_htaccess():
    """Security headers for Hostinger, with a script policy that allows exactly the inline scripts the pages contain."""
    import base64, hashlib
    hashes = set()
    pages = [os.path.join(SITE, f) for f in os.listdir(SITE) if f.endswith(".html")]
    sp = os.path.join(SITE, "stocks", "AAPL", "index.html")
    if os.path.exists(sp): pages.append(sp)
    for pth in pages:
        src = open(pth).read()
        for attrs, body in re.findall(r"<script(\s[^>]*)?>(.*?)</script>", src, re.S):
            attrs = attrs or ""
            if "src=" in attrs or "ld+json" in attrs: continue
            hashes.add("'sha256-" + base64.b64encode(hashlib.sha256(body.encode()).digest()).decode() + "'")
    cfgj = load("config.json", {}) or {}
    connect = ["'self'", "https://api.massive.com"]   # a reader's own Massive account (app#myprices): their browser fetches their own closes
    if cfgj.get("relay"): connect.append(cfgj["relay"].rstrip("/"))
    if cfgj.get("api", "").startswith("http"): connect.append(cfgj["api"].rstrip("/"))
    scripts = ["'self'"] + sorted(hashes)
    imgs = ["'self'", "data:", "blob:"]
    if os.path.exists(os.path.join(SITE, "js", "tag.js")):   # Google Tag Manager and Google Analytics (Google's CSP guidance)
        scripts.append("https://*.googletagmanager.com")
        connect += ["https://*.google-analytics.com", "https://*.analytics.google.com", "https://*.googletagmanager.com"]
        imgs += ["https://*.google-analytics.com", "https://*.googletagmanager.com"]
    if cfgj.get("cfBeacon"):
        scripts.append("https://static.cloudflareinsights.com"); connect.append("https://cloudflareinsights.com")
    csp = "; ".join([
        "default-src 'self'", "script-src " + " ".join(scripts), "style-src 'self' 'unsafe-inline'", "img-src " + " ".join(imgs),
        "font-src 'self'", "connect-src " + " ".join(connect), "manifest-src 'self'", "worker-src 'self'", "frame-src 'none'",
        "frame-ancestors 'none'", "form-action 'self' https://checkout.stripe.com https://billing.stripe.com", "base-uri 'self'", "object-src 'none'",
        "upgrade-insecure-requests"])
    tpl_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "htaccess.txt")
    host = re.sub(r"^https?://", "", BASE).split("/")[0]
    write(".htaccess", open(tpl_path).read().replace("{CSP}", csp).replace("{HOST}", host))

_ASSET_RE = re.compile(r'((?:href|src)=")([^"?#]*?(?:\.css|\.js))(?:\?v=[0-9a-f]+)?"')
def version_assets():
    """Stylesheets and scripts get ?v=<content hash> in every page, so a changed file reaches every browser at once
    (they're cached for a day). Only same-site relative paths; the hash follows the file the path points to."""
    import hashlib
    hashes = {}
    def ver(path):
        if path not in hashes:
            try:
                with open(path, "rb") as f: hashes[path] = hashlib.md5(f.read()).hexdigest()[:8]
            except OSError: hashes[path] = None
        return hashes[path]
    n = 0
    tag = os.path.exists(os.path.join(SITE, "js", "tag.js"))
    for root, _, files in os.walk(SITE):
        for fn in files:
            if not fn.endswith(".html"): continue
            fp = os.path.join(root, fn)
            with open(fp, encoding="utf-8") as f: src = f.read()
            if tag and "js/tag.js" not in src and fn != "admin.html":   # Google Tag Manager loader, as early in <head> as possible (never on the owner's members page)
                rel = os.path.relpath(os.path.join(SITE, "js", "tag.js"), root).replace(os.sep, "/")
                at = r"(<base [^>]*>)" if "<base " in src else r"(<head[^>]*>)"   # after <base>, so the path resolves against it
                src = re.sub(at, lambda m: m.group(1) + f'\n<script src="{rel}"></script>', src, count=1)
                changed = True
            else: changed = False
            def sub(m):
                ref = m.group(2)
                if "://" in ref or ref.startswith("//") or "{" in ref: return m.group(0)
                target = os.path.normpath(os.path.join(SITE, ref.lstrip("/")) if ref.startswith("/") else os.path.join(root, ref))
                v = ver(target)
                return f'{m.group(1)}{ref}?v={v}"' if v else m.group(0)
            out = _ASSET_RE.sub(sub, src)
            if out != src or changed:
                with open(fp, "w", encoding="utf-8") as f: f.write(out)
                n += 1
    print(f"assets: versioned links in {n} pages", flush=True)

def main():
    t0 = time.time()
    D, rows = stocks()
    total = len(rows)
    try:   # a late source says so where its data appears
        import status
        ins = next(r for r in status.build(SITE)["sources"] if r["k"] == "insiders")
        if not ins["ok"] and ins["last"]:
            EXTRA["ins_late"] = f" Filings read through {datetime.fromisoformat(ins['last']).strftime('%b %-d')}; newer ones are late (see <a href=\"../../status\">data status</a>)."
    except Exception as ex: print("status check skipped:", ex, flush=True)
    items = update_feed_store(D, rows)
    by_t = {}
    for it in items: by_t.setdefault(it["t"], []).append(it)
    write("feed.xml", rss("Keel: rating changes", BASE + "/app#today",
                          "Every upgrade and downgrade in the Keel stock ratings, newest first.", items[:200], BASE + "/feed.xml"))
    og = og_images(rows, D)
    logos = set(load("logos/index.json", []) or [])
    wide = load("logos/wide.json", {}) or {}
    EXTRA.update(div=load("dividends.json"), funds=load("funds.json"), shorts=load("shorts.json"), outlook=load("outlook.json"), stats=load("stats.json"), prox=load("prox.json"), flags=load("redflags.json"), lenses=load("lenses.json"), isig=load("insider_sig.json"))
    EXTRA.update(fc=load("forecast.json"), cf=load("corpfin.json"))
    EXTRA.update(delayed=load("delayed.json"), recent=load("recent.json"), credit=load("credit.json"), parthist=load("parthist.json"), compass=load("compass.json"), fp=load("fingerprint.json"), sur=load("surprise.json"))
    import seo_pages
    write("stocks/page.css", CSS + seo_pages.EXTRA_CSS)
    try:
        asof_txt = datetime.fromisoformat(D["asOf"]).strftime("%b %-d, %Y %-I:%M %p ET")
    except (KeyError, ValueError):
        asof_txt = "the last refresh"
    try: email_pro_images(rows, datetime.fromisoformat(D["asOf"]).strftime("%b %-d, %Y"))
    except Exception as ex: print("email pictures skipped:", ex, flush=True)
    seo_pages.P = sys.modules[__name__]
    seo_pages.prepare(rows, D)
    seo_urls = seo_pages.build_compare(rows, total, seo_pages.make_rules(EXTRA.get("div"), EXTRA.get("funds"), EXTRA.get("shorts")), asof_txt)
    EXTRA["seo"] = seo_pages
    keep = set()
    for r in rows:
        ev = by_t.get(r["t"], [])
        if ev:
            write(f"stocks/{r['t']}/feed.xml", rss(f"Keel: {r['t']} rating changes", f"{BASE}/stocks/{r['t']}/",
                                              f"Rating changes for {r['n']} ({r['t']}).", ev[:30], f"{BASE}/stocks/{r['t']}/feed.xml"))
        write(f"stocks/{r['t']}/index.html", page(r, D, total, ev, r["t"] in og, bool(ev), asof_txt, r["t"] in logos, wide.get(r["t"])))
        px_ = ((EXTRA.get("prox") or {}).get("v") or {}).get(r["t"])
        fl_ = ((EXTRA.get("flags") or {}).get("v") or {}).get(r["t"])
        # public part only: the check-by-check distances and the flag details come from the API, for Pro
        ln_ = ((EXTRA.get("lenses") or {}).get("v") or {}).get(r["t"])
        is_ = ((EXTRA.get("isig") or {}).get("v") or {}).get(r["t"])
        fl_pub = {"fy": fl_["fy"], "cik": fl_["cik"], "src": fl_["src"], "n": len(fl_["flags"]), "z": "z" in fl_, "fs": fl_.get("fs") if fl_.get("fn") == 9 else None} if fl_ else None
        cr_ = ((EXTRA.get("credit") or {}).get("v") or {}).get(r["t"])
        lf_ = latest_filing(r["t"])
        fp_, sd_, ef_ = fp_top(r["t"]), sd_lab(r["t"]), fc_lab(r["t"])
        cf_ = ((EXTRA.get("cf") or {}).get("v") or {}).get(r["t"]) or {}
        dl_ = [(cf_.get("comps") or {}).get("x"), (cf_.get("lbo") or {}).get("x")] if cf_.get("comps") or cf_.get("lbo") else None
        lad_ = (cf_["ladder"]["due"] + [cf_["ladder"]["cash"]]) if cf_.get("ladder") else None
        if px_ or fl_ or ln_ or is_ or cr_ or lf_ or fp_ or sd_ or ef_ or dl_ or lad_: write(f"stocks/{r['t']}/near.json", json.dumps({"asOf": (EXTRA.get("prox") or {}).get("asOf"), "c": cr_["x"] if cr_ else None, "fp": fp_, "sd": sd_, "ef": ef_, "dl": dl_, "lad": lad_,
            "lf": [lf_["d"], lf_["fy"], [c[:3] for c in lf_["ch"]]] if lf_ else None, "p": px_[:6] if px_ else None, "f": fl_pub, "x": [ln_["x"], ln_["rl"]] if ln_ else None, "i": [is_["cluster"], is_["buyers30"], is_["opp"], is_["routine"], len(is_["buys"])] if is_ else None}, separators=(",", ":")))
        keep.add(r["t"])
    # drop pages for stocks no longer scored
    sdir = os.path.join(SITE, "stocks")
    for t in os.listdir(sdir):
        if t not in keep and os.path.isdir(os.path.join(sdir, t)):
            for f in os.listdir(os.path.join(sdir, t)): os.remove(os.path.join(sdir, t, f))
            os.rmdir(os.path.join(sdir, t))
    day = (D.get("asOf") or "")[:10]
    seo_urls += seo_pages.build(sys.modules[__name__], D, rows, total, asof_txt, items)
    ranked = sorted(rows, key=lambda r: -(r["cap"] or r.get("rev") or 0))
    mod = lastmods(day, rows, [p for p, _, _ in STATIC_URLS] + seo_urls + [f"/stocks/{r['t']}/" for r in ranked])
    urls = [f"<url><loc>{e(BASE)}{path}</loc><lastmod>{mod[path]}</lastmod><changefreq>{freq}</changefreq><priority>{pri}</priority></url>"
            for path, freq, pri in STATIC_URLS]
    urls += [f"<url><loc>{e(BASE)}{u}</loc><lastmod>{mod[u]}</lastmod><changefreq>daily</changefreq></url>" for u in seo_urls]
    urls += [f"<url><loc>{e(BASE)}/stocks/{e(r['t'])}/</loc><lastmod>{mod['/stocks/' + r['t'] + '/']}</lastmod><changefreq>daily</changefreq></url>"
             for r in ranked]
    write("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
          + "".join(urls) + "</urlset>")
    write("robots.txt", robots())
    write("home.json", json.dumps(home_data(D, rows, logos), separators=(",", ":")))
    write("llms.txt", llms_txt(D, rows, total))
    try:
        import status
        status.write(SITE)
    except Exception as ex: print("status skipped:", ex, flush=True)
    inject_meta(total)
    version_assets()
    write_htaccess()
    print(f"pages: {total} stock pages, {len(og)} preview images, {len(items)} rating changes in the feed, "
          f"{time.time()-t0:.1f}s", flush=True)

if __name__ == "__main__":
    main()
