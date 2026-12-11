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
SUF = re.compile(r",?\s+(Inc\.?|Incorporated|Corporation|Corp\.?|Company|Co\.?|plc|PLC|Ltd\.?|Limited|Holdings|Group|N\.V\.|S\.A\.|SE|AG|ASA|A/S|L\.P\.|LP)$", re.I)
def short(n):
    s = re.sub(r"^The\s+", "", n or "")
    while True:
        c = SUF.sub("", s)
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
    T = load("today.json") or {}
    names = {r["t"]: r["n"] for r in rows}
    have = {(it["t"], it["since"], it["to"]) for it in store["items"]}
    when = T.get("asOf") or D.get("asOf")
    for kind in ("up", "down"):
        for t, frm, to, s0, s1 in T.get(kind, []):
            key = (t, T.get("since"), to)
            if key in have or frm == to: continue
            store["items"].append({"t": t, "n": names.get(t, t), "from": frm, "to": to, "s0": s0, "s1": s1,
                                   "kind": kind, "since": T.get("since"), "at": when})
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
        page = f"{BASE}/s/{it['t']}/"
        out.append(f"<item><title>{e(it['t'])} {verb} to {e(it['to'])} ({e(short(it['n']))})</title>"
                   f"<link>{e(page)}</link><guid isPermaLink=\"false\">{e(it['t'])}-{e(it['since'])}-{e(it['to'])}</guid>"
                   f"<pubDate>{rfc822(it['at'])}</pubDate>"
                   f"<description>{e(it['n'])} moved from {e(it['from'])} to {e(it['to'])}: Keel Score "
                   f"{e(score_txt(it['s0']))} to {e(score_txt(it['s1']))}. Ratings rank every US-listed stock each day; "
                   f"this is not investment advice.</description></item>")
    out.append("</channel></rss>")
    return "\n".join(out)

# ---------- preview images ----------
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
        d.text((128, 78), "Keel", font=F["brand"], fill=INK, anchor="lm")
        d.text((1140, 78), "the open stock score", font=F["small"], fill=MUT, anchor="rm")
        return im, d

    im, d = canvas()
    d.text((60, 250), "Every stock,", font=font(serif, 110), fill=INK, anchor="ls")
    d.text((60, 370), "scored in the open.", font=font(serif, 110), fill=INK, anchor="ls")
    d.text((60, 450), f"{total:,} US-listed stocks rated on 7 company checks and 14 chart checks. Free.", font=F["small"], fill=MUT, anchor="ls")
    im.save(os.path.join(SITE, "og", "keel.png"))

    made = set()
    for r in sorted(rows, key=lambda r: -(r["cap"] or 0))[:OG_TOP]:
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
        for g, lab in zip(r["g"] or "-----", ["Value", "Growth", "Profit", "Health", "Momentum"]):
            d.text((gx, 455), g if g != "-" else "–", font=F["grade"], fill=GCOL.get(g, MUT), anchor="ls")
            d.text((gx, 492), lab, font=F["small"], fill=MUT, anchor="ls")
            gx += 150
        d.line([(60, 548), (1140, 548)], fill=LINE, width=2)
        d.text((60, 590), price(r["px"]), font=F["small"], fill=INK, anchor="ls")
        cp = pct(r["chg"])
        d.text((60 + d.textlength(price(r["px"]) + "  ", font=F["small"]), 590), cp, font=F["small"],
               fill=TEAL if cp.startswith("+") else CORAL if cp.startswith(MINUS) else MUT, anchor="ls")
        d.text((1140, 590), "Free · every point shown", font=F["small"], fill=MUT, anchor="rs")
        im.save(os.path.join(SITE, "og", f"{r['t']}.png"), compress_level=6)
        made.add(r["t"])
    return made

# ---------- stock pages ----------
CSS = """:root{color-scheme:dark;--bg:light-dark(#f5f6f9,#0b1020);--card:light-dark(#fff,#121a2e);--card2:light-dark(#eef1f6,#182238);--ink:light-dark(#121826,#e8ecf4);--soft:light-dark(#3a4356,#c3cbdb);--mut:light-dark(#5f6b82,#8f9bb3);--line:light-dark(#dfe3ec,#24304a);--line2:light-dark(#cfd5e2,#2f3d5a);--brand:light-dark(#b7862b,#dcae4f);--brand-ink:light-dark(#8a5f0e,#e2b75c);--brandbg:light-dark(#f6ecd6,#2a2513);--brand2:light-dark(#7a5410,#efcd84);--on-brand:#151004;--teal:light-dark(#12805f,#45c48e);--teal2:light-dark(#0b5e46,#7fd9ae);--tealbg:light-dark(#e1f3ea,#12291f);--coral:light-dark(#b8432a,#ff7b72);--coralbg:light-dark(#fbe8e2,#35191a);--amb:light-dark(#a8551a,#f2a46b);--slate:light-dark(#4c5d7d,#9fb0d0);--slatebg:light-dark(#e6ebf4,#1c2540);--on-solid:light-dark(#fff,#0b1020)}
:root[data-theme=light]{color-scheme:light}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 "Instrument Sans",system-ui,sans-serif;-webkit-font-smoothing:antialiased}
a{color:var(--brand-ink)}.wrap{margin:0 auto;padding:0 clamp(14px,2.5vw,40px)}
header{border-bottom:1px solid var(--line)}header .wrap{display:flex;align-items:center;gap:10px;min-height:62px}
.brand{display:flex;align-items:center;gap:10px;color:inherit;text-decoration:none;font-weight:700;font-size:19px}
main{padding:26px 0 50px}h1{font:400 clamp(30px,5vw,42px)/1.1 "Instrument Serif",Georgia,serif;margin:0 0 6px;text-wrap:balance}
h2{font-size:18px;margin:28px 0 10px}
h1 .lg{width:44px;height:44px;border-radius:11px;background:#fff;object-fit:contain;vertical-align:-6px;margin-right:12px;box-shadow:inset 0 0 0 1px var(--line)}.mut{color:var(--mut)}.up{color:var(--teal)}.dn{color:var(--coral)}.num{font-variant-numeric:tabular-nums}
.hero{display:flex;gap:22px;align-items:center;flex-wrap:wrap;margin-top:18px}
.ring{position:relative;width:96px;height:96px;flex:none}.ring svg{position:absolute;inset:0}
.ring span{position:absolute;inset:0;display:grid;place-items:center;font:400 44px/1 "Instrument Serif",Georgia,serif}
.rt{display:inline-flex;align-items:center;justify-content:center;height:32px;padding:0 14px;border-radius:999px;font-size:15px;font-weight:600;line-height:1}
.r-flag{background:var(--brand);color:var(--on-brand)}.r-steady{background:var(--card2);color:var(--ink);box-shadow:inset 0 0 0 1px var(--line2)}.r-sound{background:var(--card2);color:var(--soft)}.r-fair{background:transparent;color:var(--mut);box-shadow:inset 0 0 0 1px var(--line2)}.r-choppy{background:var(--coralbg);color:var(--coral)}.r-rough{background:var(--coral);color:var(--on-solid)}
.grades{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:1px;background:var(--line);border:1px solid var(--line);border-radius:14px;overflow:hidden;margin-top:22px}
.grades div{background:var(--card);padding:12px;text-align:center}.grades b{display:block;font-size:26px;line-height:1.1}.grades span{font-size:12px;color:var(--mut);font-weight:600}
.gA{color:var(--ink)}.gB{color:var(--ink)}.gC{color:var(--mut)}.gD,.gF{color:var(--coral)}.g-{color:var(--mut)}
ul.list{list-style:none;margin:0;padding:4px 14px;background:var(--card);border:1px solid var(--line);border-radius:14px}
ul.list li{display:flex;gap:10px;padding:9px 2px;border-top:1px solid var(--line);align-items:baseline}ul.list li:first-child{border-top:0}
ul.list .pt{margin-left:auto;font-variant-numeric:tabular-nums;font-weight:600}
ul.checks{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));column-gap:18px}ul.checks li:nth-child(2){border-top:0}
@media(min-width:1000px) and (max-width:1400px){ul.checks{grid-template-columns:minmax(0,1fr)}ul.checks li:nth-child(2){border-top:1px solid var(--line)}}ul.checks li>span:first-child{font-weight:700;width:14px;flex:none}
@media(max-width:560px){ul.checks{grid-template-columns:minmax(0,1fr)}ul.checks li:nth-child(2){border-top:1px solid var(--line)}}
.cta{display:inline-flex;align-items:center;justify-content:center;gap:8px;min-height:44px;padding:0 20px;border-radius:10px;background:var(--brand);color:var(--on-brand);font-weight:600;text-decoration:none;line-height:1}
.btn2{display:inline-flex;align-items:center;justify-content:center;min-height:44px;padding:0 16px;border:1px solid var(--line2);border-radius:10px;color:var(--soft);text-decoration:none;font-weight:500;line-height:1}
.row{display:flex;gap:10px;flex-wrap:wrap;margin-top:22px}
footer{border-top:1px solid var(--line);padding:22px 0 40px;color:var(--mut);font-size:13px}footer a{color:var(--soft);text-decoration:none}footer a:hover{text-decoration:underline}
footer .fl{display:flex;flex-wrap:wrap;gap:4px 20px;font-size:14px}footer .fl a{min-height:32px;display:inline-flex;align-items:center}
footer .fb{display:flex;flex-wrap:wrap;justify-content:space-between;gap:6px 18px;border-top:1px solid var(--line);margin-top:16px;padding-top:12px}footer .fb a{color:var(--brand-ink);font-weight:600}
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

def page(r, D, total, events, has_og, has_feed, asof_txt, has_logo=False):
    t, nm = r["t"], short(r["n"])
    url = f"{BASE}/s/{t}/"
    desc = (f"{nm} ({t}) has a Keel Score of {score_txt(r['score'])}, rated {r['rating']} and ranked {ordinal(r['rank'])} "
            f"of {total:,} US-listed stocks. Grades: " + ", ".join(f"{g} {x if x != '-' else 'n/a'}" for g, x in zip(GRADES, r["g"] or "-----"))
            + ". Free, with every point shown.")
    img = f"{BASE}/og/{t}.png" if has_og else f"{BASE}/og/keel.png"
    comp = []
    for i, x in enumerate(r["f"]):
        if not x: continue
        p = x[0]; cls = "up" if p > 0 else "dn" if p < 0 else "mut"
        comp.append(f'<li><span><b>{e(RULES[i])}.</b> {e(say(i, x))}</span><span class="pt {cls}">{signed(p)}</span></li>')
    missing = [RULES[i] for i, x in enumerate(r["f"]) if not x]
    chk = r["passed"]
    chart_pts = chk - 7 if chk is not None else None
    checks = D.get("checks") or []
    passed_names = [c for i, c in enumerate(checks) if r["bits"] is not None and r["bits"] >> i & 1]
    failed_names = [c for i, c in enumerate(checks) if r["bits"] is not None and not r["bits"] >> i & 1]
    extra = []
    if r.get("ins"):
        n, usd = r["ins"][0], r["ins"][1]
        extra.append(f"<li><span><b>Insider buying.</b> {n} insider{'s' if n != 1 else ''} bought {e(capf(usd))} of stock on the open market in the last 90 days (SEC Form 4).</span></li>")
    if r.get("e"):
        d = datetime.fromisoformat(r["e"][0])
        extra.append(f"<li><span><b>Next earnings.</b> {d.strftime('%B')} {d.day}, {d.year}{(', ' + e(r['e'][1])) if r['e'][1] else ''} (Nasdaq; dates can move).</span></li>")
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
        f"from {e(ev['from'])} to <b>{e(ev['to'])}</b></span><span class=\"pt mut\">{e(score_txt(ev['s0']))} → {e(score_txt(ev['s1']))}</span></li>"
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
<title>{e(t)} Keel Score: {e(score_txt(r['score']))} ({e(r['rating'])}) · {e(nm)} stock rating</title>
<meta name="description" content="{e(desc)}">
<link rel="canonical" href="{e(url)}">
<meta property="og:type" content="website"><meta property="og:site_name" content="Keel"><meta property="og:url" content="{e(url)}">
<meta property="og:title" content="{e(t)}: Keel Score {e(score_txt(r['score']))}, {e(r['rating'])}"><meta property="og:description" content="{e(desc)}">
<meta property="og:image" content="{e(img)}"><meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<meta name="theme-color" content="#0b1020"><script>try{{if(localStorage.getItem("keel-theme")==='"light"')document.documentElement.dataset.theme="light"}}catch(e){{}}</script><link rel="icon" href="../../icons/icon-192.png"><link rel="manifest" href="../../manifest.webmanifest">
{feed_link}<link rel="alternate" type="application/rss+xml" title="Keel rating changes" href="../../feed.xml">
<link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?family=Instrument+Sans:wght@400;500;600;700&family=Instrument+Serif&display=swap" rel="stylesheet">
<script type="application/ld+json">{json.dumps(ld)}</script>
<link rel="stylesheet" href="../page.css"></head>
<body><header><div class="wrap"><a class="brand" href="../../">{BRAND}Keel</a><span class="mut" style="margin-left:auto;font-size:13px">the open stock score</span></div></header>
<main class="wrap">
<p class="mut" style="margin:0 0 4px">{e(r['s'] or '')}{(' · ' + e(r['i'])) if r.get('i') else ''}</p>
<h1>{f'<img class="lg" src="../../logos/{e(t)}.png" alt="" width="44" height="44">' if has_logo else ''}{e(nm)} ({e(t)})</h1>
<p class="num" style="margin:0;font-size:17px"><b>{e(price(r['px']))}</b> <span class="{chg_cls}">{e(pct(r['chg']))}</span> <span class="mut">· {e(capf(r['cap']))} market value · as of {e(asof_txt)}</span></p>
<div class="top"><div class="hero">{ring(r, total)}<div><span class="rt {RCLS[r['rating']]}">{e(r['rating'])}</span>
<p style="margin:8px 0 0">Keel Score <b>{e(score_txt(r['score']))}</b>. Ranks <b>{ordinal(r['rank'])}</b> of {total:,} US-listed stocks{ind}.</p>
<p class="mut" style="margin:2px 0 0;font-size:13px">{e(r['rating'])} means {e(RHELP[r['rating']])} of all stocks today.</p></div></div>
<div class="grades">{''.join(f'<div><b class="g{x}">{x if x != "-" else "–"}</b><span>{g}</span></div>' for g, x in zip(["Value", "Growth", "Profit", "Health", "Momentum"], r['g'] or '-----'))}</div></div>
<div class="row"><a class="cta" href="../../?s={e(t)}">Open live in Keel</a>{'<a class="btn2" href="feed.xml">Rating alerts (RSS)</a>' if has_feed else '<a class="btn2" href="../../feed.xml">All rating alerts (RSS)</a>'}</div>
<div class="cols"><section><h2>Company checks <span class="mut" style="font-weight:400;font-size:13px">from SEC filings{(', fiscal year ended ' + fy.strftime('%b %Y')) if fy else ''}</span></h2>
<ul class="list">{''.join(comp) or '<li class="mut">No filing data yet.</li>'}{f'<li class="mut">Not enough data for: {e(", ".join(missing))}.</li>' if missing and comp else ''}</ul>
</section><section><h2>Chart checks <span class="mut" style="font-weight:400;font-size:13px">{f'{chk} of 14 pass, {signed(chart_pts)} points' if chk is not None else 'not enough price history'}</span></h2>
{('<ul class="list checks">' + "".join(f'<li><span class="up" aria-label="passes">✓</span><span>{e(c)}</span></li>' for c in passed_names) + "".join(f'<li><span class="dn" aria-label="fails">✗</span><span>{e(c)}</span></li>' for c in failed_names) + '</ul>') if chk is not None else ''}
</section></div><div class="cols"><section>{f'<h2>Also worth knowing</h2><ul class="list">{"".join(extra)}</ul>' if extra else ''}
</section><section>{f'<h2>Rating history</h2><ul class="list">{hist}</ul>' if hist else ''}</section></div>
<p class="mut" style="margin-top:26px;font-size:13px">The Keel Score adds up seven company checks from SEC filings and fourteen chart checks. Ratings come from where the score falls among all US-listed stocks each day. <a href="../../#how">How the score works</a>.</p>
</main>
<footer><div class="wrap"><p class="fl"><a href="../../">All {total:,} stocks</a><a href="../../#today">What changed today</a><a href="../../#map">Market map</a><a href="../../feed.xml">Rating alerts (RSS)</a><a href="../../#how">How the score works</a><a href="../../#sources">Data sources</a><a href="../../#terms">Terms of use</a><a href="../../#privacy">Privacy</a><a href="../../#support">Support</a></p>
<p>Keel publishes general research from public data, not personalized investment advice; nothing here is a recommendation to buy or sell any security. Prices can be delayed.</p>
<p class="fb"><span>© {datetime.now().year} Keel</span><span>Powered by <a href="https://gizlenglobal.com/" target="_blank" rel="noopener">Gizlen Global</a></span></p></div></footer>
</body></html>"""

def main():
    t0 = time.time()
    D, rows = stocks()
    total = len(rows)
    items = update_feed_store(D, rows)
    by_t = {}
    for it in items: by_t.setdefault(it["t"], []).append(it)
    write("feed.xml", rss("Keel: rating changes", BASE + "/#today",
                          "Every upgrade and downgrade in the Keel stock ratings, newest first.", items[:200], BASE + "/feed.xml"))
    og = og_images(rows, D)
    logos = set(load("logos/index.json", []) or [])
    EXTRA.update(div=load("dividends.json"), funds=load("funds.json"), shorts=load("shorts.json"))
    write("s/page.css", CSS)
    try:
        asof_txt = datetime.fromisoformat(D["asOf"]).strftime("%b %-d, %Y %-I:%M %p ET")
    except (KeyError, ValueError):
        asof_txt = "the last refresh"
    keep = set()
    for r in rows:
        ev = by_t.get(r["t"], [])
        if ev:
            write(f"s/{r['t']}/feed.xml", rss(f"Keel: {r['t']} rating changes", f"{BASE}/s/{r['t']}/",
                                              f"Rating changes for {r['n']} ({r['t']}).", ev[:30], f"{BASE}/s/{r['t']}/feed.xml"))
        write(f"s/{r['t']}/index.html", page(r, D, total, ev, r["t"] in og, bool(ev), asof_txt, r["t"] in logos))
        keep.add(r["t"])
    # drop pages for stocks no longer scored
    sdir = os.path.join(SITE, "s")
    for t in os.listdir(sdir):
        if t not in keep and os.path.isdir(os.path.join(sdir, t)):
            for f in os.listdir(os.path.join(sdir, t)): os.remove(os.path.join(sdir, t, f))
            os.rmdir(os.path.join(sdir, t))
    day = (D.get("asOf") or "")[:10]
    urls = [f"<url><loc>{e(BASE)}/</loc><lastmod>{day}</lastmod><changefreq>hourly</changefreq><priority>1.0</priority></url>"]
    urls += [f"<url><loc>{e(BASE)}/s/{e(r['t'])}/</loc><lastmod>{day}</lastmod><changefreq>daily</changefreq></url>"
             for r in sorted(rows, key=lambda r: -(r["cap"] or 0))]
    write("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
          + "".join(urls) + "</urlset>")
    write("robots.txt", f"User-agent: *\nAllow: /\nSitemap: {BASE}/sitemap.xml\n")
    # the home page's link-preview tags need absolute addresses, which depend on where the site lives
    ip = os.path.join(SITE, "index.html")
    try:
        src = open(ip).read()
        meta = (f'<!--meta--><link rel="canonical" href="{e(BASE)}/"><meta property="og:type" content="website">'
                f'<meta property="og:site_name" content="Keel"><meta property="og:url" content="{e(BASE)}/">'
                f'<meta property="og:title" content="Keel · every stock, scored in the open">'
                f'<meta property="og:description" content="{total:,} US-listed stocks rated on seven company checks and fourteen chart checks, with every point shown. Free.">'
                f'<meta property="og:image" content="{e(BASE)}/og/keel.png"><meta name="twitter:card" content="summary_large_image"><!--/meta-->')
        new = re.sub(r"<!--meta-->.*?<!--/meta-->", lambda m: meta, src, count=1, flags=re.S)
        if new != src: write("index.html", new)
    except OSError:
        pass
    print(f"pages: {total} stock pages, {len(og)} preview images, {len(items)} rating changes in the feed, "
          f"{time.time()-t0:.1f}s", flush=True)

if __name__ == "__main__":
    main()
