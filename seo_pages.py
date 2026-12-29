"""Pages made for search engines and AI assistants, built from data Keel already has (called by pages.py):

  lists/<slug>/            curated lists: Flagship stocks, Flagship dividend payers, insider buying, funds buying ...
  sectors/<slug>/          the best-rated stocks in each sector, with its industries
  compare/<a>-vs-<b>/      side-by-side pages for large companies and their closest industry peers
  weekly/<yyyy-Www>/       public archive of each week's rating changes (the Monday email, for everyone)
  etfs/<TICKER>/           ETFs scored from their holdings (see etfs.py)
  badges/<TICKER>.svg      embeddable score badges, plus stocks/<TICKER>/score.json for the score history chart

Every page here is plain HTML with the same look as the stock pages, and appears in the sitemap.
"""
import json, os, re, collections
import chrome   # the one header and footer every page shares
from datetime import datetime, date, timedelta

P = None          # the pages module (helpers, BASE, SITE, CSS ...), set by build()
CTX = {}          # data shared with the stock pages: peers, compare pairs, score history

def slug(s): return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")

# ---------- shared page frame (two folders deep, like the stock pages) ----------
def fundname(n):
    """SEC filings sometimes give a fund's name in capitals ("VANGUARD 500 INDEX FUND"): write it the usual way."""
    if n != n.upper(): return n
    keep = {"S&P", "ETF", "MSCI", "ESG", "USA", "US", "REIT", "QQQ", "SPDR", "NASDAQ", "II", "III"}
    return " ".join(w if w in keep else w.capitalize() for w in n.split())

def frame(title, desc, path, body, ld=None, depth=2):
    e = P.e; up = "../" * depth; url = f"{P.BASE}/{path}"
    desc = P.fit(desc, "Updated every trading day, with every point behind each score shown.", "Free to use.") if len(desc) < 110 else desc
    lds = "".join('<script type="application/ld+json">' + json.dumps(x, separators=(",", ":")).replace("</", "<\\/") + "</script>" for x in (ld or []))
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)}</title><meta name="description" content="{e(desc)}"><link rel="canonical" href="{e(url)}">
<meta property="og:type" content="website"><meta property="og:site_name" content="Keel Ratings"><meta property="og:url" content="{e(url)}">
<meta property="og:title" content="{e(title)}"><meta property="og:description" content="{e(desc)}"><meta property="og:image" content="{e(P.og_url("keel.png"))}"><meta name="twitter:card" content="summary_large_image">
<meta name="theme-color" content="#0b1020"><script>try{{if(localStorage.getItem("keel-theme")==='"light"')document.documentElement.dataset.theme="light"}}catch(e){{}}</script>
<link rel="icon" href="{up}icons/icon-192.png"><link rel="preload" href="{up}fonts/instrument-sans.woff2" as="font" type="font/woff2" crossorigin><link rel="stylesheet" href="{up}fonts/fonts.css">
<link rel="stylesheet" href="{up}css/chrome.css"><link rel="stylesheet" href="{up}stocks/page.css"><script src="{up}js/share.js" defer></script><script src="{up}js/site.js" defer></script><script src="{up}js/forms.js" defer></script>{lds}</head>
<body>{chrome.header(up)}
<main class="wrap">{body}</main>
{chrome.footer(up)}
</body></html>"""

EXTRA_CSS = """
.lede{color:var(--soft);max-width:75ch;margin:6px 0 0}
.tw{overflow-x:auto;border:1px solid var(--line);border-radius:14px;background:var(--card);margin-top:16px}
table.t{border-collapse:collapse;width:100%;font-size:14px}table.t th,table.t td{padding:9px 12px;border-top:1px solid var(--line);text-align:left;white-space:nowrap}
table.t thead th{border-top:0;color:var(--mut);font-weight:600;font-size:12.5px}table.t td.n,table.t th.n{text-align:right;font-variant-numeric:tabular-nums}
table.t a{color:var(--ink);font-weight:600;text-decoration:none}table.t a:hover{color:var(--brand-ink)}table.t .co{color:var(--mut);font-weight:400;max-width:260px;overflow:hidden;text-overflow:ellipsis}
table.t .best{font-weight:700;color:var(--ink)}
.rt.sm{height:24px;padding:0 9px;font-size:12.5px}
.cards3{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:12px;margin-top:16px}
.cards3 a{display:block;padding:16px;border:1px solid var(--line);border-radius:14px;background:var(--card);color:inherit;text-decoration:none}.cards3 a:hover{border-color:var(--line2)}
.cards3 b{display:block;font-size:16px}.cards3 span{color:var(--mut);font-size:13.5px}
.spark{width:100%;height:110px;display:block}
ul.steps,ol.steps{max-width:75ch;color:var(--soft);padding-left:20px}ul.steps li,ol.steps li{margin:8px 0}ul.steps b,ol.steps b{color:var(--ink)}
code{font:13px/1.4 ui-monospace,SFMono-Regular,Menlo,monospace;background:var(--card2);padding:2px 6px;border-radius:6px;color:var(--ink)}
.jump{display:flex;flex-wrap:wrap;gap:6px;margin:18px 0 6px}.jump a{display:inline-flex;align-items:center;justify-content:center;min-width:34px;height:34px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--soft);font-weight:600;text-decoration:none}.jump a:hover{color:var(--ink);border-color:var(--line2)}
.az{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:6px;margin-top:10px}
.az a{display:flex;align-items:center;gap:10px;min-height:44px;padding:6px 12px;border:1px solid var(--line);border-radius:10px;background:var(--card);color:var(--ink);text-decoration:none}.az a:hover{border-color:var(--line2)}
.az b{width:58px;flex:none}.az span{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:var(--mut);font-size:14px}.az i{font-style:normal;flex:none}
.feedurl code{display:inline-block;margin-top:12px;padding:10px 14px;border:1px solid var(--line2);border-radius:10px;background:var(--card);color:var(--ink);font-size:15px;user-select:all}
.embed textarea{width:100%;min-height:74px;font:13px/1.4 ui-monospace,Menlo,monospace;background:var(--card);color:var(--soft);border:1px solid var(--line2);border-radius:10px;padding:10px;resize:vertical}
.crumbs{font-size:13px;color:var(--mut);margin:0 0 8px}.crumbs a{color:var(--mut)}
button.btn2{background:transparent;font:inherit;cursor:pointer}.shr{display:flex;flex-wrap:wrap;gap:10px}.shr [hidden]{display:none}
"""

def rating_chip(r):
    return f'<span class="rt sm {P.RCLS[r]}">{r}</span>'

def table(rows, total, cols=("price", "chg", "cap"), extra=None, up="../../"):
    e = P.e
    if rows and all(r.get("px") is None for r in rows): cols = tuple(c for c in cols if c not in ("price", "chg", "cap")) + ("sales",)
    head = '<tr><th>#</th><th>Stock</th><th>Rating</th><th class="n">Score</th>' + "".join(
        f'<th class="n">{h}</th>' for h in ([{"price": "Price", "chg": "Today", "cap": "Market value", "sales": "Annual sales"}[c] for c in cols] + ([extra[0]] if extra else []))) + "</tr>"
    body = []
    for i, r in enumerate(rows, 1):
        cells = {"price": P.price(r["px"]), "chg": P.pct(r["chg"]), "cap": P.capf(r["cap"]), "sales": P.capf(r.get("rev"))}
        cc = "up" if (r["chg"] or 0) > 0 else "dn" if (r["chg"] or 0) < 0 else "mut"
        body.append(f'<tr><td class="mut">{i}</td><td><a href="{up}stocks/{e(r["t"])}/">{e(r["t"])}</a> <span class="co">{e(P.short(r["n"]))}</span></td><td>{rating_chip(r["rating"])}</td>'
                    f'<td class="n">{e(P.score_txt(r["score"]))}</td>' + "".join(f'<td class="n{" " + cc if c == "chg" else ""}">{e(cells[c])}</td>' for c in cols)
                    + (f'<td class="n">{e(extra[1](r))}</td>' if extra else "") + "</tr>")
    return f'<div class="tw"><table class="t"><thead>{head}</thead><tbody>{"".join(body)}</tbody></table></div>'

def itemlist(name, url, rows):
    return {"@context": "https://schema.org", "@type": "ItemList", "name": name, "url": url, "numberOfItems": len(rows),
            "itemListElement": [{"@type": "ListItem", "position": i, "url": f"{P.BASE}/stocks/{r['t']}/", "name": f"{r['n']} ({r['t']})"} for i, r in enumerate(rows, 1)]}

# ---------- the data rules the app uses ----------
def make_rules(DIV, FUNDS, SHORTS):
    def dy(r):
        d = (DIV or {}).get("v", {}).get(r["t"])
        if not d or not r["px"] or (r.get("ccy") and r["ccy"] != "USD"): return None
        y = d[0] / r["px"] * 100
        return y if 0 < y <= 20 else None
    def fbuy(r):
        v = (FUNDS or {}).get("v", {}).get(r["t"])
        if not v or v[1] < 20 or not v[3]: return None
        c = (v[2] / v[3] - 1) * 100
        return None if c > 300 else c
    def funds_buying(r):
        v = (FUNDS or {}).get("v", {}).get(r["t"]); c = fbuy(r)
        return c is not None and c >= 10 and v[0] > v[1]
    def short_rising(r):
        v = (SHORTS or {}).get("v", {}).get(r["t"])
        return bool(v) and v[2] is not None and v[1] is not None and v[2] >= 55 and v[2] - v[1] >= 8
    return dy, fbuy, funds_buying, short_rising

GOOD = ("Flagship", "Steady", "Sound")

def lists(rows, D, total, rules):
    dy, fbuy, funds_buying, short_rising = rules
    by_cap = lambda xs: sorted(xs, key=lambda r: -(r["cap"] or r.get("rev") or 0))
    by_score = lambda xs: sorted(xs, key=lambda r: (-r["score"], -(r["cap"] or r.get("rev") or 0)))
    g = lambda r, i: (r.get("g") or "-----")[i]
    L = [
        ("flagship-stocks", "Flagship stocks: the top 2% by Keel Score", "Every US-listed stock rated Flagship today, the top 2% of all stocks by the Keel Score, largest first.",
         by_cap([r for r in rows if r["rating"] == "Flagship"]), None),
        ("best-large-cap-stocks", "Best-rated large-cap stocks", "US companies worth $10 billion or more, ranked by Keel Score.",
         by_score([r for r in rows if (r["cap"] or 0) >= 1e10])[:60], None),
        ("best-mid-cap-stocks", "Best-rated mid-cap stocks", "US companies worth $2 billion to $10 billion, ranked by Keel Score.",
         by_score([r for r in rows if 2e9 <= (r["cap"] or 0) < 1e10])[:60], None),
        ("best-small-cap-stocks", "Best-rated small-cap stocks", "US companies worth $300 million to $2 billion, ranked by Keel Score.",
         by_score([r for r in rows if 3e8 <= (r["cap"] or 0) < 2e9])[:60], None),
        ("top-rated-dividend-stocks", "Top-rated dividend stocks", "Dividend payers worth $300 million or more rated Flagship or Steady, highest yield first. Yields use today's price and last year's dividends from SEC filings.",
         sorted([r for r in rows if r["rating"] in ("Flagship", "Steady") and dy(r) and (r["cap"] or 0) >= 3e8], key=lambda r: -dy(r))[:60], ("Yield", lambda r: f"{dy(r):.2f}%")),
        ("high-dividend-stocks", "High-yield dividend stocks rated Sound or better", "Stocks yielding 3% or more whose Keel rating is Sound or better, highest yield first.",
         sorted([r for r in rows if r["rating"] in GOOD and (dy(r) or 0) >= 3 and (r["cap"] or 0) >= 3e8], key=lambda r: -dy(r))[:60], ("Yield", lambda r: f"{dy(r):.2f}%")),
        ("insider-buying-stocks", "Stocks insiders are buying", "Companies where officers or directors bought shares on the open market in the last 30 days (SEC Form 4), best rated first.",
         by_score([r for r in rows if r.get("ins")])[:60], ("Bought", lambda r: P.capf(r["ins"][1]) if r.get("ins") and len(r["ins"]) > 1 else "")),
        ("stocks-funds-are-buying", "Stocks funds are buying", "Companies over $2 billion where more funds held more shares at the end of the last quarter (SEC Form 13F), best rated first.",
         by_score([r for r in rows if (r["cap"] or 0) >= 2e9 and funds_buying(r)])[:60], ("Fund shares", lambda r: P.pct(fbuy(r), 0))),
        ("cheap-profitable-stocks", "Cheap, profitable stocks", "Stocks with an A or B for value and an A or B for profitability, ranked by Keel Score.",
         by_score([r for r in rows if g(r, 0) in "AB" and g(r, 2) in "AB"])[:60], None),
        ("fastest-growing-stocks", "Fast-growing stocks with strong ratings", "Stocks with an A for growth and a rating of Sound or better, ranked by Keel Score.",
         by_score([r for r in rows if g(r, 1) == "A" and r["rating"] in GOOD])[:60], None),
        ("strongest-uptrends", "Stocks in the strongest uptrends", "Stocks passing 13 or 14 of Keel's 14 chart checks, ranked by Keel Score.",
         by_score([r for r in rows if (r.get("passed") or 0) >= 13])[:60], None),
        ("short-selling-rising", "Stocks with short selling rising", "Stocks whose share of short sales this week is well above their own 20-day normal (FINRA daily data), largest first.",
         by_cap([r for r in rows if short_rising(r) and (r["cap"] or 0) >= 1e9])[:60], None),
        ("lowest-rated-large-caps", "Lowest-rated large companies", "US companies worth $10 billion or more with the lowest Keel Scores: the ones to research most carefully.",
         sorted([r for r in rows if (r["cap"] or 0) >= 1e10], key=lambda r: (r["score"], -(r["cap"] or r.get("rev") or 0)))[:40], None),
    ]
    ST = CTX.get("stats") or {}
    for k, name, desc, _ in ST.get("styles", []):
        picked = by_score([r for r in rows if k in ((ST["v"].get(r["t"]) or {}).get("st") or [])])
        if k != "high_risk": picked = picked[:80]
        else: picked = sorted(picked, key=lambda r: -(r["cap"] or r.get("rev") or 0))[:80]
        L.append((f"style-{k.replace('_', '-')}", name, desc + ". Ranked by Keel Score.", picked, None))
    if not any(r.get("px") is not None for r in rows):   # no free price source: size by annual sales from SEC filings
        rv = lambda r: r.get("rev") or 0
        L[1:1] = [
            ("best-rated-large-companies", "Best-rated large companies", "US companies with annual sales of $10 billion or more, ranked by Keel Score.",
             by_score([r for r in rows if rv(r) >= 1e10])[:60], None),
            ("best-rated-mid-size-companies", "Best-rated mid-size companies", "US companies with annual sales of $1 billion to $10 billion, ranked by Keel Score.",
             by_score([r for r in rows if 1e9 <= rv(r) < 1e10])[:60], None),
            ("best-rated-small-companies", "Best-rated small companies", "US companies with annual sales of $100 million to $1 billion, ranked by Keel Score.",
             by_score([r for r in rows if 1e8 <= rv(r) < 1e9])[:60], None),
            ("lowest-rated-large-companies", "Lowest-rated large companies", "US companies with annual sales of $10 billion or more and the lowest Keel Scores: the ones to research most carefully.",
             sorted([r for r in rows if rv(r) >= 1e10], key=lambda r: (r["score"], -rv(r)))[:40], None)]
    return [x for x in L if x[3]]

def build_lists(rows, D, total, rules, asof):
    e = P.e; out = []
    L = lists(rows, D, total, rules)
    for sl, title, desc, picked, extra in L:
        url = f"{P.BASE}/lists/{sl}/"
        body = (f'<p class="crumbs"><a href="../">Lists</a></p><h1>{e(title)}</h1><p class="lede">{e(desc)} {len(picked)} stocks, as of {e(asof)}.</p>'
                + table(picked, total, extra=extra)
                + '<p class="mut" style="font-size:13px;margin-top:14px">Updated with every price refresh. A list is a starting point for research, not a recommendation. <a href="../../methodology">How the Keel Score works</a>.</p>'
                + f'<div class="row">{P.share_row(url, title + " (Keel)")}</div>')
        P.write(f"lists/{sl}/index.html", frame(f"{title} · Keel Ratings", desc, f"lists/{sl}/", body, [itemlist(title, url, picked)]))
        out.append((sl, title, desc, len(picked)))
    cards = "".join(f'<a href="{sl}/"><b>{e(t)}</b><span>{n} stocks · {e(d)}</span></a>' for sl, t, d, n in out)
    P.write("lists/index.html", frame("Stock lists · Keel Ratings", "Lists of US stocks built from the Keel Score: Flagship stocks, top-rated dividend payers, insider buying, funds buying and more.", "lists/",
                                      f'<h1>Stock lists</h1><p class="lede">Built from the Keel Score and public filings, refreshed all day.</p><div class="cards3">{cards}</div>', depth=1))
    return [f"/lists/{sl}/" for sl, *_ in out] + ["/lists/"]

def build_sectors(rows, total, asof):
    e = P.e; sec = collections.defaultdict(list)
    for r in rows:
        if r.get("s"): sec[r["s"]].append(r)
    urls, cards = [], []
    for s, rs in sorted(sec.items()):
        if len(rs) < 5: continue
        sl = slug(s); rs = sorted(rs, key=lambda r: (-r["score"], -(r["cap"] or r.get("rev") or 0)))
        mix = collections.Counter(r["rating"] for r in rs)
        inds = collections.defaultdict(list)
        for r in rs:
            if r.get("i"): inds[r["i"]].append(r)
        indrows = "".join(f'<tr><td>{e(i)}</td><td class="n">{len(v)}</td><td><a href="../../stocks/{e(v[0]["t"])}/">{e(v[0]["t"])}</a> <span class="co">{e(P.short(v[0]["n"]))}</span></td><td>{rating_chip(v[0]["rating"])}</td></tr>'
                          for i, v in sorted(inds.items(), key=lambda kv: -len(kv[1])))
        title = f"Best-rated {s} stocks"
        desc = f"All {len(rs)} US-listed {s} stocks ranked by Keel Score, with the top-rated stock in each industry."
        body = (f'<p class="crumbs"><a href="../">Sectors</a></p><h1>{e(title)}</h1><p class="lede">{e(desc)} {mix.get("Flagship", 0)} rated Flagship and {mix.get("Steady", 0)} Steady today. As of {e(asof)}.</p>'
                + "<h2>Top 50</h2>" + table(rs[:50], total)
                + f'<h2>Industries</h2><div class="tw"><table class="t"><thead><tr><th>Industry</th><th class="n">Stocks</th><th>Best rated</th><th>Rating</th></tr></thead><tbody>{indrows}</tbody></table></div>')
        url = f"{P.BASE}/sectors/{sl}/"
        P.write(f"sectors/{sl}/index.html", frame(f"{title} · Keel Ratings", desc, f"sectors/{sl}/", body, [itemlist(title, url, rs[:50])]))
        urls.append(f"/sectors/{sl}/"); cards.append(f'<a href="{sl}/"><b>{e(s)}</b><span>{len(rs)} stocks · {mix.get("Flagship", 0)} Flagship</span></a>')
    P.write("sectors/index.html", frame("Stocks by sector · Keel Ratings", "Every sector of the US stock market, ranked by Keel Score.", "sectors/",
                                        f'<h1>Stocks by sector</h1><p class="lede">The best-rated stocks in every sector, and the top stock in each industry.</p><div class="cards3">{"".join(cards)}</div>', depth=1))
    return urls + ["/sectors/"]

def pairs(rows, top=400, per=2, cap=700):
    big = sorted([r for r in rows if r.get("i")], key=lambda r: -(r["cap"] or r.get("rev") or 0))[:top]
    by_ind = collections.defaultdict(list)
    for r in sorted(rows, key=lambda r: -(r["cap"] or r.get("rev") or 0)):
        if r.get("i") and (r["cap"] or (r.get("rev") or 0) / 2) >= 1e9 / (1 if r["cap"] else 2): by_ind[r["i"]].append(r)
    seen, out = set(), []
    for r in big:
        peers = sorted([o for o in by_ind[r["i"]] if o["t"] != r["t"]], key=lambda o: abs((o["cap"] or o.get("rev") or 1) / (r["cap"] or r.get("rev") or 1) - 1))[:per]
        for o in peers:
            a, b = sorted([r["t"], o["t"]], key=lambda t: t)
            if (a, b) in seen: continue
            seen.add((a, b)); out.append((a, b))
            if len(out) >= cap: return out
    return out

def build_compare(rows, total, rules, asof):
    e = P.e; dy = rules[0]; BY = {r["t"]: r for r in rows}; urls = []
    links = collections.defaultdict(list)
    for a, b in pairs(rows):
        A, B = BY[a], BY[b]; sl = f"{a.lower()}-vs-{b.lower()}"
        def row(label, f, better=None, num=None):
            va, vb = f(A), f(B)
            ba = bb = ""
            if better and num:
                x, y = num(A), num(B)
                if x is not None and y is not None and x != y:
                    win = (x > y) if better == "high" else (x < y); ba, bb = (' class="best"', "") if win else ("", ' class="best"')
            return f'<tr><th>{label}</th><td{ba}>{va}</td><td{bb}>{vb}</td></tr>'
        g = lambda r, i: (r.get("g") or "-----")[i].replace("-", "–")
        priced = A.get("px") is not None and B.get("px") is not None
        rule_rows = "".join(row(P.RULES[i], lambda r, i=i: (P.signed(r["f"][i][0]) + " pts") if r["f"][i] else "–", "high", lambda r, i=i: r["f"][i][0] if r["f"][i] else None) for i in range(7))
        tbl = (f'<div class="tw"><table class="t"><thead><tr><th></th><th><a href="../../stocks/{e(a)}/">{e(a)}</a> <span class="co">{e(P.short(A["n"]))}</span></th><th><a href="../../stocks/{e(b)}/">{e(b)}</a> <span class="co">{e(P.short(B["n"]))}</span></th></tr></thead><tbody>'
               + row("Keel rating", lambda r: rating_chip(r["rating"]))
               + row("Keel Score", lambda r: e(P.score_txt(r["score"])), "high", lambda r: r["score"])
               + row("Rank of " + f"{total:,}", lambda r: P.ordinal(r["rank"]), "low", lambda r: r["rank"])
               + ((row("Price", lambda r: e(P.price(r["px"])))
                   + row("Market value", lambda r: e(P.capf(r["cap"])))) if priced else row("Annual sales", lambda r: e(P.capf(r.get("rev")))))
               + "".join(row(GN, lambda r, i=i: g(r, i), "low", lambda r, i=i: "ABCDF".find(g(r, i)) if g(r, i) in "ABCDF" else None) for i, GN in enumerate(P.GRADES) if priced or i not in (0, 4))
               + rule_rows
               + ((row("Chart checks passed", lambda r: f'{r["passed"]} of 14' if r.get("passed") is not None else "–", "high", lambda r: r.get("passed"))
                   + row("Dividend yield", lambda r: f"{dy(r):.2f}%" if dy(r) else "–")) if priced else "")
               + "</tbody></table></div>")
        hi, lo = (A, B) if A["score"] >= B["score"] else (B, A)
        wins = lambda X, Y: [GN for i, GN in enumerate(P.GRADES) if g(X, i) in "ABCDF" and g(Y, i) in "ABCDF" and "ABCDF".find(g(X, i)) < "ABCDF".find(g(Y, i))]
        summary = (f"{e(P.short(hi['n']))} ({e(hi['t'])}) has the higher Keel Score today, {e(P.score_txt(hi['score']))} against {e(P.score_txt(lo['score']))}, "
                   f"rated {e(hi['rating'])} against {e(lo['rating'])}." if hi["score"] != lo["score"] else f"Both have a Keel Score of {e(P.score_txt(A['score']))} today.")
        wa, wb = wins(A, B), wins(B, A)
        if wa or wb:
            summary += " " + " ".join(x for x in [f"{e(a)} grades better on {', '.join(wa).lower()}." if wa else "", f"{e(b)} grades better on {', '.join(wb).lower()}." if wb else ""] if x)
        title = f"{a} vs {b}: Keel Score comparison"
        desc = P.fit(f"{P.short(A['n'])} ({a}) or {P.short(B['n'])} ({b})? Keel Score {P.score_txt(A['score'])} ({A['rating']}) against {P.score_txt(B['score'])} ({B['rating']}).", "Growth, profit and balance sheet side by side, from SEC filings.", "Side by side, from SEC filings.", "Free.", limit=160)
        body = (f'<p class="crumbs"><a href="../">Comparisons</a> · {e(A.get("i") or "")}</p><h1>{e(a)} vs {e(b)}</h1><p class="lede">{summary} As of {e(asof)}.</p>' + tbl
                + f'<div class="row"><a class="cta" href="../../app?c={e(a)},{e(b)}#compare">Compare live, add more</a>{P.share_row(f"{P.BASE}/compare/{sl}/", title)}</div>'
                + '<p class="mut" style="font-size:13px;margin-top:14px">Bold marks the better figure in each row. A comparison of public data, not a recommendation to buy or sell either stock.</p>')
        P.write(f"compare/{sl}/index.html", frame(title, desc, f"compare/{sl}/", body))
        urls.append(f"/compare/{sl}/"); links[a].append((b, sl)); links[b].append((a, sl))
    ind = collections.defaultdict(list)
    for u in urls:
        a, b = u.split("/")[2].upper().split("-VS-")
        ind[BY[a].get("i") or "Other"].append((a, b, u.split("/")[2]))
    blocks = "".join(f'<h2>{e(i)}</h2><p>' + " · ".join(f'<a href="{sl}/">{e(a)} vs {e(b)}</a>' for a, b, sl in v) + "</p>" for i, v in sorted(ind.items()))
    P.write("compare/index.html", frame("Stock comparisons · Keel Ratings", "Side-by-side Keel Score comparisons of large US companies and their closest industry peers.", "compare/",
                                        f'<h1>Stock comparisons</h1><p class="lede">Large companies side by side with their closest peers. Compare any stocks you like in the <a href="../app#compare">live app</a>.</p>{blocks}', depth=1))
    CTX["cmp"] = links
    return urls + ["/compare/"]

def iso_week(d): y, w, _ = d.isocalendar(); return f"{y}-W{w:02d}"

def build_weekly(items, BY):
    e = P.e; wk = collections.defaultdict(list)
    for it in items:
        try: d = datetime.fromisoformat(it["at"]).date()
        except Exception: continue
        wk[iso_week(d)].append(it)
    urls, cards = [], []
    cap = lambda t: (BY.get(t) or {}).get("cap") or 0
    for w, xs in sorted(wk.items(), reverse=True):
        ups = sorted([x for x in xs if x["kind"] == "up"], key=lambda x: -cap(x["t"])); downs = sorted([x for x in xs if x["kind"] == "down"], key=lambda x: -cap(x["t"]))
        y, n = w.split("-W"); mon = date.fromisocalendar(int(y), int(n), 1)
        title = f"Stock rating changes, week of {mon.strftime('%B %-d, %Y')}"
        li = lambda L: "".join(f'<tr><td><a href="../../stocks/{e(x["t"])}/">{e(x["t"])}</a> <span class="co">{e(P.short(x["n"]))}</span></td><td>{rating_chip(x["from"])}</td><td>→</td><td>{rating_chip(x["to"])}</td></tr>' for x in L)
        tb = lambda L, h: f'<h2>{h} <span class="mut" style="font-weight:400;font-size:14px">{len(L)}</span></h2><div class="tw"><table class="t"><tbody>{li(L[:150])}</tbody></table></div>' if L else ""
        body = (f'<p class="crumbs"><a href="../">Weekly changes</a></p><h1>{e(title)}</h1><p class="lede">Every Keel rating upgrade and downgrade that week, largest companies first. '
                f'Free accounts get this by email every Monday; <a href="../../#start">sign up</a>.</p>' + tb(ups, "Upgrades") + tb(downs, "Downgrades"))
        P.write(f"weekly/{w.lower()}/index.html", frame(f"{title} · Keel Ratings", f"{len(ups)} upgrades and {len(downs)} downgrades in the Keel stock ratings, week of {mon.strftime('%B %-d, %Y')}.", f"weekly/{w.lower()}/", body))
        urls.append(f"/weekly/{w.lower()}/"); cards.append(f'<a href="{w.lower()}/"><b>Week of {mon.strftime("%B %-d, %Y")}</b><span>{len(ups)} upgrades · {len(downs)} downgrades</span></a>')
    P.write("weekly/index.html", frame("Weekly stock rating changes · Keel Ratings", "The archive of Keel's weekly rating changes: every upgrade and downgrade, week by week.", "weekly/",
                                       f'<h1>Weekly rating changes</h1><p class="lede">The Monday email, for everyone. <a href="../feed.xml">RSS</a></p><div class="cards3">{"".join(cards) or "<p>The first week is still in progress.</p>"}</div>', depth=1))
    return urls + ["/weekly/"]

# ---------- badges and score history ----------
def badge_svg(r):
    col = {"Flagship": "#dcae4f", "Rough": "#ff7b72"}.get(r["rating"], "#9fb0d0")
    sc = P.score_txt(r["score"]).replace("−", "-")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="220" height="40" viewBox="0 0 220 40" role="img" aria-label="{r["t"]} Keel Score {sc}, {r["rating"]}">'
            f'<title>{r["t"]} Keel Score {sc}, rated {r["rating"]}</title><rect width="220" height="40" rx="8" fill="#0b1020"/><rect x="0.5" y="0.5" width="219" height="39" rx="7.5" fill="none" stroke="#2f3d5a"/>'
            f'<rect x="10" y="10" width="20" height="20" rx="5" fill="#dcae4f"/><path d="M13.5 17h13l-2 4.4a1.8 1.8 0 0 1-1.6 1H17.1a1.8 1.8 0 0 1-1.6-1Z" fill="#151004"/><path d="M20 22.4v3.6" stroke="#151004" stroke-width="1.6" stroke-linecap="round"/>'
            f'<text x="38" y="17" font-family="system-ui,-apple-system,Segoe UI,Helvetica,Arial,sans-serif" font-size="10" fill="#8f9bb3">KEEL SCORE · {r["t"]}</text>'
            f'<text x="38" y="31" font-family="system-ui,-apple-system,Segoe UI,Helvetica,Arial,sans-serif" font-size="14" font-weight="700" fill="#e8ecf4">{sc}</text>'
            f'<text x="{38 + 9 * len(sc) + 8}" y="31" font-family="system-ui,-apple-system,Segoe UI,Helvetica,Arial,sans-serif" font-size="13" font-weight="600" fill="{col}">{r["rating"]}</text></svg>')

def spark(scores, cut, marks=()):
    """marks: [(index, "up"/"down")] rating changes, drawn as dots on the line"""
    xs = [s for s in scores if s is not None]
    if len(xs) < 2: return ""
    lo, hi = min(xs + [cut]) - 2, max(xs + [cut]) + 2; W, H = 600, 110
    pt = lambda i, v: (i / (len(scores) - 1) * (W - 8) + 4, H - 6 - (v - lo) / (hi - lo) * (H - 12))
    path = " ".join(("M" if j == 0 else "L") + f"{x:.1f},{y:.1f}" for j, (x, y) in enumerate(pt(i, v) for i, v in enumerate(scores) if v is not None))
    cy = pt(0, cut)[1]
    return (f'<svg class="spark" viewBox="0 0 {W} {H}" preserveAspectRatio="none" role="img" aria-label="Keel Score over time">'
            f'<line x1="0" x2="{W}" y1="{cy:.1f}" y2="{cy:.1f}" stroke="var(--brand)" stroke-dasharray="5 5" stroke-width="1" vector-effect="non-scaling-stroke"/>'
            f'<path d="{path}" fill="none" stroke="var(--ink)" stroke-width="2" vector-effect="non-scaling-stroke"/>'
            + "".join(f'<ellipse cx="{pt(i, scores[i])[0]:.1f}" cy="{pt(i, scores[i])[1]:.1f}" rx="5" ry="5" fill="var(--{"teal" if k == "up" else "coral"})" stroke="var(--card)" stroke-width="2" vector-effect="non-scaling-stroke"><title>Rating {"upgrade" if k == "up" else "downgrade"}</title></ellipse>'
                      for i, k in marks if 0 <= i < len(scores) and scores[i] is not None)
            + '</svg>')

def stock_extras(r, url):
    """Extra sections for one stock page: score history, similar stocks, comparisons, embed badge."""
    e = P.e; t = r["t"]; out = []
    SH = CTX.get("sh") or {}
    hs = (SH.get("s") or {}).get(t) or []
    dates = SH.get("dates") or []
    if hs:
        dates = dates[-len(hs):]
        k = next((i for i, x in enumerate(hs) if x is not None), None)   # a stock new to Keel starts with gaps
        hs, dates = (hs[k:], dates[k:]) if k is not None else ([], [])
    if hs:
        P.write(f"stocks/{t}/score.json", json.dumps({"d": dates, "s": hs}, separators=(",", ":")))
        ff = []
        for x in hs: ff.append(x if x is not None else ff[-1])
        hs = ff   # a missing day shows the day before's score
        cut = CTX.get("flagcut", 18)
        first = datetime.fromisoformat(dates[0]).strftime("%b %-d, %Y") if dates else ""
        marks = []
        for ev in r.get("_ev") or []:
            day = (ev.get("at") or "")[:10]
            i = next((k for k, d in enumerate(dates) if d >= day), None)
            if i is not None: marks.append((i, ev.get("kind")))
        sv = spark(hs, cut, marks)
        out.append(f'<section><h2>Score history <span class="mut" style="font-weight:400;font-size:13px">since {e(first)} · dashed line: today\'s Flagship cutoff</span></h2>'
                   + (f'<div class="box" style="background:var(--card);border:1px solid var(--line);border-radius:14px;padding:12px">{sv}<p class="mut" style="font-size:13px;margin:6px 0 0">{e(P.score_txt(hs[0]))} on {e(first)} → {e(P.score_txt(hs[-1]))} now</p></div>'
                      if sv else '<p class="mut">History starts this week and grows by a point every trading day.</p>') + "</section>")
    peers = [p for p in CTX.get("peers", {}).get(r.get("i"), []) if p["t"] != t][:6]
    cmp = CTX.get("cmp", {}).get(t, [])
    if peers or cmp:
        li = "".join(f'<li><a href="../{e(p["t"])}/" style="font-weight:600;color:var(--ink);text-decoration:none">{e(p["t"])}</a><span class="mut">{e(P.short(p["n"]))}</span>'
                     f'<span class="pt"><span class="rt sm {P.RCLS[p["rating"]]}">{e(p["rating"])}</span></span></li>' for p in peers)
        cl = " · ".join(f'<a href="../../compare/{sl}/">{e(t)} vs {e(o)}</a>' for o, sl in cmp)
        out.append(f'<section><h2>Best rated in {e(r.get("i") or "its industry")}</h2>' + (f'<ul class="list">{li}</ul>' if li else "")
                   + (f'<p style="margin-top:10px;font-size:14px">Compare: {cl}</p>' if cl else "") + "</section>")
    ST = CTX.get("stats") or {}; x = (ST.get("v") or {}).get(t)
    if x:
        names = {k: n for k, n, *_ in ST.get("styles", [])}
        chips = " ".join(f'<a class="rt sm r-sound" style="text-decoration:none" href="../../lists/style-{k.replace("_", "-")}/">{e(names.get(k, k))}</a>' for k in x.get("st", []))
        li = []
        rk = x.get("r")
        if rk:
            li.append(f'<li><span><b>{"Up" if rk[0] >= 0 else "Down"} {abs(rk[0]):.1f}%</b> over the last year, better than {rk[5]}% of stocks.</span></li>')
            calm = f"calmer than {100 - rk[6]}%" if rk[6] <= 50 else f"bumpier than {rk[6]}%"
            li.append(f'<li><span><b>{rk[1]:.0f}% a year</b> volatility, {calm} of stocks.' + (f' Beta {rk[2]:.2f}.' if rk[2] is not None else "") + f' Deepest drop from a high: {rk[4]:.1f}%.</span></li>')
        sp = x.get("sp")
        if sp and r.get("s"):
            li.append(f'<li><span>Among {sp[3]:,} {e(r["s"])} stocks, its score beats <b>{sp[0]}%</b>' + (f', profit margin beats {sp[1]}%' if sp[1] is not None else "") + (f', sales growth beats {sp[2]}%' if sp[2] is not None else "") + ".</span></li>")
        etf = x.get("etf") or []
        el = " · ".join(f'<a href="../../etfs/{e(a)}/">{e(a)}</a> {w:.1f}%' for a, w in etf[:8])
        out.append(f'<section><h2>Style and risk <span class="mut" style="font-weight:400;font-size:13px">last year of daily prices</span></h2>'
                   + (f'<p style="display:flex;gap:6px;flex-wrap:wrap;margin:0 0 10px">{chips}</p>' if chips else "")
                   + (f'<ul class="list">{"".join(li)}</ul>' if li else "")
                   + (f'<p style="font-size:14px;margin-top:10px">Held by these ETFs: {el}</p>' if el else "") + "</section>")
    snippet = f'<a href="{url}"><img src="{P.BASE}/badges/{t}.svg" alt="{t} Keel Score" width="220" height="40"></a>'
    out.append(f'<section class="embed"><h2>Put {e(t)}\'s Keel Score on your site</h2><p style="margin:0 0 8px"><img src="../../badges/{e(t)}.svg" alt="" width="220" height="40"></p>'
               f'<textarea readonly aria-label="Embed code" id="emb">{e(snippet)}</textarea><p style="margin:6px 0 0"><button class="btn2" type="button" data-copytext="emb">Copy embed code</button> '
               f'<span class="mut" style="font-size:13px">Updates by itself every weekday. Free to use with the link.</span></p></section>')
    return '<div class="cols">' + "".join(out) + "</div>"

def build_etfs(rows, total):
    e = P.e; E = P.load("etfs.json") or {}; V = E.get("v") or {}
    if not V: return []
    BY = {r["t"]: r for r in rows}; urls = []
    order = ["Flagship", "Steady", "Sound", "Fair", "Choppy", "Rough"]
    colors = {"Flagship": "var(--brand)", "Steady": "color-mix(in srgb,var(--brand) 55%,var(--slate))", "Sound": "var(--slate)", "Fair": "color-mix(in srgb,var(--slate) 60%,var(--card2))", "Choppy": "color-mix(in srgb,var(--coral) 40%,var(--card2))", "Rough": "var(--coral)"}
    def mixbar(m):
        return ('<div style="display:flex;height:14px;border-radius:7px;overflow:hidden;background:var(--card2)" role="img" aria-label="'
                + e(", ".join(f"{k} {m.get(k, 0):.0f}%" for k in order if m.get(k))) + '">'
                + "".join(f'<span style="width:{m.get(k, 0)}%;background:{colors[k]}" title="{k} {m.get(k, 0):.1f}%"></span>' for k in order if m.get(k)) + "</div>")
    def good(x): return sum(x["mix"].get(k, 0) for k in ("Flagship", "Steady", "Sound"))
    for t, x in V.items():
        top = "".join(f'<tr><td><a href="../../stocks/{e(s)}/">{e(s)}</a> <span class="co">{e(P.short(BY[s]["n"])) if s in BY else ""}</span></td><td class="n">{p:.2f}%</td><td>{rating_chip(BY[s]["rating"]) if s in BY else ""}</td><td class="n">{e(P.score_txt(BY[s]["score"])) if s in BY else ""}</td></tr>' for s, p in x["top"])
        secs = "".join(f'<tr><td>{e(k)}</td><td class="n">{v:.1f}%</td></tr>' for k, v in x["sectors"])
        proxy = f' {e(t)} is a unit trust that doesn\'t file N-PORT; its holdings are read from {e(x["src"])}, which tracks the same index.' if x["src"] != t else ""
        title = f"{t} ETF Keel Score: {P.score_txt(x['score'])} from its holdings"
        desc = P.fit(f"{fundname(x['name'])} ({t}): Keel Score {P.score_txt(x['score'])} from its holdings; {good(x):.0f}% of the fund in stocks rated Sound or better.", "Top holdings rated, from SEC filings.")
        body = (f'<p class="crumbs"><a href="../">ETFs</a> · {e(x["what"])}</p><h1>{e(x["name"])} ({e(t)})</h1>'
                + (f'<p class="num" style="margin:0;font-size:17px"><b>{e(P.price(x["px"]))}</b> <span class="{"up" if (x["chg"] or 0) > 0 else "dn" if (x["chg"] or 0) < 0 else "mut"}">{e(P.pct(x["chg"]))}</span></p>' if x.get("px") else "")
                + f'<div class="hero"><div class="ring" role="img" aria-label="Holdings Keel Score {e(P.score_txt(x["score"]))}"><svg viewBox="0 0 96 96"><circle cx="48" cy="48" r="43" fill="none" stroke="var(--card2)" stroke-width="6"/></svg><span>{e(P.score_txt(x["score"]))}</span></div>'
                f'<div><p style="margin:0">Holdings-weighted Keel Score <b>{e(P.score_txt(x["score"]))}</b>, the level of a {rating_chip(x["rating"])} stock.</p>'
                f'<p class="mut" style="margin:4px 0 0;font-size:14px"><b style="color:var(--ink)">{good(x):.0f}%</b> of the fund is in stocks rated Sound or better. Keel rates {x["n"]:,} of its {x["holdings"]:,} holdings, {x["cov"]:.0f}% of its stock assets.</p></div></div>'
                + f'<h2>Ratings inside the fund</h2>{mixbar(x["mix"])}<p class="mut" style="font-size:13px;margin:6px 0 0">' + " · ".join(f'{k} {x["mix"].get(k, 0):.0f}%' for k in order if x["mix"].get(k)) + "</p>"
                + f'<div class="cols"><section><h2>Largest holdings</h2><div class="tw" style="margin-top:0"><table class="t"><thead><tr><th>Stock</th><th class="n">Weight</th><th>Rating</th><th class="n">Score</th></tr></thead><tbody>{top}</tbody></table></div></section>'
                + f'<section><h2>Sectors</h2><div class="tw" style="margin-top:0"><table class="t"><tbody>{secs}</tbody></table></div></section></div>'
                + f'<p class="mut" style="font-size:13px;margin-top:16px">Holdings as of {e(x["period"])} from the fund\'s SEC Form N-PORT filing (made public {e(x["filed"])}); weights change as prices move and the fund trades.{proxy} '
                  'The score is a weighted average of today\'s Keel Scores, not a rating of the fund\'s fees, tracking or management. Not a recommendation to buy or sell.</p>'
                + f'<div class="row">{P.share_row(f"{P.BASE}/etfs/{t}/", f"{t}: holdings-weighted Keel Score {P.score_txt(x["score"])}")}</div>')
        ov = (CTX.get("stats") or {}).get("overlap", {}).get(t, [])
        if ov:
            body = body.replace('<div class="row">', '<h2>Overlaps most with</h2><p class="lede">Share of this fund\'s rated holdings that the other fund also holds, by weight.</p><p>' + " · ".join(f'<a href="../{e(o)}/">{e(o)}</a> {p}%' for o, p in ov) + '</p><div class="row">', 1)
        P.write(f"etfs/{t}/index.html", frame(title, desc, f"etfs/{t}/", body))
        urls.append(f"/etfs/{t}/")
    epx = any(x.get("px") for x in V.values())
    rowsh = "".join(f'<tr><td><a href="{e(t)}/">{e(t)}</a> <span class="co">{e(x["what"])}</span></td>'
                    + (f'<td class="n">{e(P.price(x["px"])) if x.get("px") else "–"}</td><td class="n {"up" if (x["chg"] or 0) > 0 else "dn" if (x["chg"] or 0) < 0 else "mut"}">{e(P.pct(x["chg"])) if x.get("chg") is not None else ""}</td>' if epx else "")
                    + f'<td class="n"><b>{e(P.score_txt(x["score"]))}</b></td><td>{rating_chip(x["rating"])}</td>'
                    f'<td class="n">{good(x):.0f}%</td><td style="min-width:140px">{mixbar(x["mix"])}</td></tr>'
                    for t, x in sorted(V.items(), key=lambda kv: -kv[1]["score"]))
    P.write("etfs/index.html", frame("ETFs scored by their holdings · Keel Ratings", "Popular US ETFs ranked by the holdings-weighted Keel Score of the stocks they own, from SEC N-PORT filings.", "etfs/",
        f'<h1>ETFs, scored by what they hold</h1><p class="lede">Each ETF\'s score is the weighted average Keel Score of the stocks it owns, from its latest SEC N-PORT filing. Higher means the fund holds better-rated stocks today.</p>'
        f'<div class="tw"><table class="t"><thead><tr><th>ETF</th>{'<th class="n">Price</th><th class="n">Today</th>' if epx else ''}<th class="n">Score</th><th>Level</th><th class="n">Sound+</th><th>Ratings inside</th></tr></thead><tbody>{rowsh}</tbody></table></div>', depth=1))
    return urls + ["/etfs/"]

def build_analysis(rows, asof):
    e = P.e; ST = CTX.get("stats") or {}; M = ST.get("market")
    if not M: return []
    order = ["Flagship", "Steady", "Sound", "Fair", "Choppy", "Rough"]
    colors = {"Flagship": "var(--brand)", "Steady": "color-mix(in srgb,var(--brand) 55%,var(--slate))", "Sound": "var(--slate)", "Fair": "color-mix(in srgb,var(--slate) 60%,var(--card2))", "Choppy": "color-mix(in srgb,var(--coral) 40%,var(--card2))", "Rough": "var(--coral)"}
    def mixbar(m):
        n = sum(m.values()) or 1
        return ('<div style="display:flex;height:12px;border-radius:6px;overflow:hidden;background:var(--card2);min-width:140px">'
                + "".join(f'<span style="width:{m.get(k, 0) / n * 100:.1f}%;background:{colors[k]}" title="{k} {m.get(k, 0)}"></span>' for k in order if m.get(k)) + "</div>")
    bins = M["bins"]; mx = max(c for _, c in bins) or 1; W = 640; bw = W / len(bins)
    cut = {r: c for r, c in (P.load("scores.json") or {}).get("labels", [])}
    hist = (f'<svg viewBox="0 0 {W} 180" style="width:100%;height:auto;display:block" role="img" aria-label="How many stocks have each Keel Score">'
            + "".join(f'<rect x="{i * bw + 1:.1f}" y="{160 - c / mx * 150:.1f}" width="{bw - 2:.1f}" height="{c / mx * 150:.1f}" rx="2" fill="{"var(--brand)" if b >= cut.get("Flagship", 99) else "var(--slate)" if b >= cut.get("Sound", 99) else "var(--line2)"}"><title>Score {b} to {b + 1}: {c} stocks</title></rect>' for i, (b, c) in enumerate(bins))
            + "".join(f'<text x="{i * bw + bw / 2:.1f}" y="176" font-size="10" text-anchor="middle" fill="var(--mut)">{b}</text>' for i, (b, c) in enumerate(bins) if i % 2 == 0) + "</svg>")
    byr = "".join(f'<tr><td>{rating_chip(k)}</td><td class="n">{n:,}</td><td class="n {"up" if r1 > 0 else "dn"}">{r1:+.1f}%</td><td class="n">{vol:.0f}%</td><td class="n dn">{dd:.0f}%</td><td class="n">{b:.2f}</td></tr>' for k, n, r1, vol, dd, b in M["by_rating"])
    rel = M["rel"]
    word = lambda c: "–" if c is None else ("strong" if abs(c) >= .5 else "moderate" if abs(c) >= .3 else "weak" if abs(c) >= .1 else "none") + (f" ({c:+.2f})")
    checks = "".join(f'<tr><td>{e(n)}</td><td class="n">{word(a)}</td><td class="n">{word(b)}</td></tr>' for n, a, b in rel["checks"])
    pr = any(r.get("px") is not None for r in rows)
    secs = "".join(f'<tr><td><a href="../sectors/{slug(s)}/">{e(s)}</a></td><td class="n">{n:,}</td><td class="n">{e(P.score_txt(med))}</td>'
                   + (f'<td class="n {"up" if r1 > 0 else "dn"}">{r1:+.1f}%</td><td class="n">{v:.0f}%</td>' if pr else "") + f'<td>{mixbar(m)}</td></tr>' for s, n, med, m, r1, v in M["sectors"])
    priced = any(r.get("px") is not None for r in rows)
    SZ = M["sizes"]
    if not priced:   # no prices: size by annual sales from SEC filings
        SZ = []
        for nm, lo, hi in (("Large (sales $10B or more)", 1e10, 1e99), ("Mid-size (sales $1B to $10B)", 1e9, 1e10), ("Small (sales $100M to $1B)", 1e8, 1e9), ("Very small (under $100M)", -1e99, 1e8)):
            g = sorted(r["score"] for r in rows if lo <= (r.get("rev") or 0) < hi)
            if g: SZ.append((nm, len(g), g[len(g) // 2], collections.Counter(r["rating"] for r in rows if lo <= (r.get("rev") or 0) < hi)))
    sizes = "".join(f'<tr><td>{e(nm)}</td><td class="n">{n:,}</td><td class="n">{e(P.score_txt(med))}</td><td>{mixbar(m)}</td></tr>' for nm, n, med, m in SZ)
    presets = "".join(f'<a href="../lists/style-{k.replace("_", "-")}/"><b>{e(n)}</b><span>{c:,} stocks · {e(d)}</span></a>' for k, n, d, c in ST.get("styles", []) if c)
    pairs = []
    for a, L in (ST.get("overlap") or {}).items():
        for b, p in L:
            if a < b: pairs.append((p, a, b))
    pairs = sorted(pairs, reverse=True)
    ovl = " · ".join(f'<a href="../etfs/{e(a)}/">{e(a)}</a> and <a href="../etfs/{e(b)}/">{e(b)}</a> {p}%' for p, a, b in [x for x in pairs if x[0] < 98][:10])
    head_ = (f'<h1>Keel by the numbers</h1><p class="lede">What the Keel Score looks like across all {M["n"]:,} stocks Keel rates today'
             + (", and how it lines up with the last year of prices" if pr else "") + f'. As of {e(asof)}.</p>'
             f'<h2>How scores are spread</h2><div class="tw" style="padding:14px">{hist}<p class="mut" style="font-size:13px;margin:6px 0 0">Number of stocks at each Keel Score. Gold bars reach Flagship today; slate bars are Sound or better.</p></div>')
    pricepart = (f'<h2>How each rating behaved over the last year</h2><div class="tw"><table class="t"><thead><tr><th>Rating today</th><th class="n">Stocks</th><th class="n">Median 1-year return</th><th class="n">Median volatility</th><th class="n">Median deepest drop</th><th class="n">Median beta</th></tr></thead><tbody>{byr}</tbody></table></div>'
            '<p class="mut" style="font-size:13px;margin-top:8px">A snapshot, not a test: chart checks look at the same past year, so today\'s top ratings having risen is partly built in. The forward test is the <a href="../app#record">public track record</a>, which follows each rating from the day it is given.</p>'
            f'<h2>Which checks line up with return and risk</h2><p class="lede">Rank correlation across all stocks between each company check\'s points and the stock\'s last year. Overall, Keel Score vs 1-year return: {word(rel["score_vs_r1y"])}; vs volatility: {word(rel["score_vs_vol"])}.</p>'
            f'<div class="tw"><table class="t"><thead><tr><th>Company check</th><th class="n">With 1-year return</th><th class="n">With volatility</th></tr></thead><tbody>{checks}</tbody></table></div>'
            '<p class="mut" style="font-size:13px;margin-top:8px">Negative with volatility means stocks scoring well on that check have tended to be calmer. Correlation is not cause, and one year is a short window.</p>') if pr else ""
    body = (head_ + pricepart
            + f'<h2>Sectors</h2><div class="tw"><table class="t"><thead><tr><th>Sector</th><th class="n">Stocks</th><th class="n">Median score</th>' + ('<th class="n">Median 1-year return</th><th class="n">Median volatility</th>' if pr else "") + f'<th>Ratings</th></tr></thead><tbody>{secs}</tbody></table></div>'
            + f'<h2>Company size</h2><div class="tw"><table class="t"><thead><tr><th>Size</th><th class="n">Stocks</th><th class="n">Median score</th><th>Ratings</th></tr></thead><tbody>{sizes}</tbody></table></div>'
            + f'<h2>Presets</h2><div class="cards3">{presets}</div>'
            + (f'<h2>ETFs that overlap most</h2><p>{ovl}</p>' if ovl else "")
            + '<p class="mut" style="font-size:13px;margin-top:20px">Statistics from Keel\'s data: ' + ("SEC filings and a year of daily closing prices" if pr else "SEC filings") + '. General research, not investment advice.</p>')
    P.write("analysis/index.html", frame("Keel by the numbers: statistics on every US stock · Keel Ratings", (f"How Keel Scores are spread across {M['n']:,} US stocks, how each rating behaved over the last year, and which checks line up with return and risk." if pr else f"How Keel Scores are spread across {M['n']:,} US stocks, by sector and company size."), "analysis/", body, depth=1))
    return ["/analysis/"]

def prepare(rows, D):
    """Shared context, computed before the stock pages are written."""
    by_ind = collections.defaultdict(list)
    for r in sorted(rows, key=lambda r: (-r["score"], -(r["cap"] or r.get("rev") or 0))):
        if r.get("i"): by_ind[r["i"]].append(r)
    CTX["peers"] = {k: v[:7] for k, v in by_ind.items()}
    CTX["sh"] = P.load("scorehist.json") or {}
    CTX["stats"] = P.load("stats.json") or {}
    labels = D.get("labels") or []
    CTX["flagcut"] = labels[0][1] if labels else 18

def build_az(rows, total, asof):
    """/stocks/: every scored stock, A to Z, with today's rating: the human index the footer points to."""
    e = P.e; groups = collections.defaultdict(list)
    for r in sorted(rows, key=lambda r: r["t"]):
        k = r["t"][0].upper(); groups[k if k.isalpha() else "#"].append(r)
    keys = sorted(groups, key=lambda k: (k == "#", k))
    jump = "".join(f'<a href="#l-{"0" if k == "#" else k}">{k}</a>' for k in keys)
    secs = "".join(
        f'<h2 id="l-{"0" if k == "#" else k}">{k}</h2><div class="az">'
        + "".join(f'<a href="{e(r["t"])}/"><b>{e(r["t"])}</b><span>{e(P.short(r["n"]))}</span><i class="rt sm {P.RCLS[r["rating"]]}">{r["rating"]}</i></a>' for r in groups[k])
        + "</div>" for k in keys)
    body = (f'<h1>Every stock, A to Z</h1><p class="lede">All {total:,} US-listed stocks Keel scores, with today\'s rating. {e(asof)}.</p>'
            f'<nav class="jump" aria-label="Jump to letter">{jump}</nav>{secs}')
    P.write("stocks/index.html", frame("Every stock Keel rates, A to Z · Keel Ratings", f"All {total:,} US-listed stocks with their Keel rating today, A to Z.", "stocks/", body, depth=1))
    return ["/stocks/"]

def build_rss_page(items, by_t):
    """/rss/: what the rating-changes feed is, how to follow it, and the latest changes as a readable list."""
    e = P.e; feed = f"{P.BASE}/feed.xml"
    rows = "".join(
        f'<tr><td>{e((it["at"] or "")[:10])}</td><td><a href="../stocks/{e(it["t"])}/">{e(it["t"])}</a> <span class="co">{e(P.short(it["n"]))}</span></td>'
        f'<td><span class="rt sm {P.RCLS.get(it["from"], "r-fair")}">{e(it["from"])}</span> → <span class="rt sm {P.RCLS.get(it["to"], "r-fair")}">{e(it["to"])}</span></td>'
        f'<td class="n">{e(P.score_txt(it["s0"]))} → {e(P.score_txt(it["s1"]))}</td></tr>'
        for it in items[:50] if it["t"] in by_t)
    body = (f'<h1>Rating changes by RSS</h1><p class="lede">Every upgrade and downgrade, newest first, in a feed your reader app checks for you. '
            f'Add this address to a feed reader such as Feedly, Inoreader, NetNewsWire or Reeder:</p>'
            f'<p class="feedurl"><code>{e(feed)}</code></p>'
            f'<p class="lede">Each stock that has changed rating also has its own feed, linked from its page. For email or phone alerts on your own stocks, use a free <a href="../app#account">Keel account</a>.</p>'
            f'<h2>Latest changes</h2><div class="tw"><table class="t"><thead><tr><th>Date</th><th>Stock</th><th>Rating</th><th class="n">Score</th></tr></thead><tbody>{rows}</tbody></table></div>')
    P.write("rss/index.html", frame("Rating changes by RSS · Keel Ratings", "Follow every Keel rating upgrade and downgrade in your feed reader.", "rss/", body, depth=1))
    return ["/rss/"]

def build_record():
    """/record/: the public record. Each morning's ratings frozen in a file, fingerprinted (SHA-256) and chained to the
    day before (tools/record.py); each file is stamped with OpenTimestamps and saved to the Internet Archive the same morning."""
    import csv
    e = P.e; rd = os.path.join(P.SITE, "record"); led = os.path.join(rd, "ledger.csv")
    rows = []
    if os.path.exists(led):
        with open(led) as fh: rows = list(csv.DictReader(fh))
    tr = "".join(
        f'<tr><td>{e(r["date"])}</td><td class="n">{int(r["count"]):,}</td><td><code title="{e(r["sha256"])}">{e(r["sha256"][:16])}…</code></td>'
        f'<td><a href="{e(r["date"])}.json">File</a>'
        + (f' · <a href="{e(r["date"])}.json.ots">Timestamp proof</a>' if os.path.exists(os.path.join(rd, r["date"] + ".json.ots")) else "")
        + "</td></tr>" for r in reversed(rows[-120:]))
    first = rows[0]["date"] if rows else None
    body = ('<h1>The public record</h1><p class="lede">Every trading morning Keel freezes that day\'s rating for every stock in a file that is never edited, '
            'publishes its fingerprint and keeps a dated public copy. So anyone can check that a past rating is exactly what Keel showed that day: '
            'nothing is revised after the fact and nothing is back-filled.</p>'
            '<h2>How it works</h2><ul class="steps">'
            '<li><b>One file a day.</b> Each stock\'s score, rating and grades, as of the morning update.</li>'
            '<li><b>A fingerprint.</b> The file\'s SHA-256 hash. Change a single character and the fingerprint changes completely.</li>'
            '<li><b>A chain.</b> Each day\'s entry also fingerprints the day before, so no day can be removed or swapped without breaking every day after it.</li>'
            '<li><b>Dated public copies.</b> Each file is stamped with <a href="https://opentimestamps.org/" target="_blank" rel="noopener">OpenTimestamps</a>, which anchors its fingerprint in the Bitcoin blockchain, '
            'and saved the same morning to the <a href="https://web.archive.org/web/*/keelratings.com/record/*" target="_blank" rel="noopener">Internet Archive</a>, an independent public copy Keel can\'t edit.</li></ul>'
            '<h2>Check a day yourself</h2><ol class="steps"><li>Download the day\'s file below.</li>'
            '<li>Compute its SHA-256: <code>shasum -a 256 2026-12-14.json</code> on a Mac or Linux, <code>certutil -hashfile 2026-12-14.json SHA256</code> on Windows.</li>'
            '<li>Compare it with the fingerprint here, in the <a href="ledger.csv">ledger</a> and in the Internet Archive copy. The timestamp proof can be checked at opentimestamps.org.</li></ol>'
            + (f'<h2>Days recorded</h2><p class="lede">Since {e(first)}. Newest first.</p><div class="tw"><table class="t"><thead><tr><th>Date</th><th class="n">Stocks</th><th>SHA-256</th><th>Download</th></tr></thead><tbody>{tr}</tbody></table></div>'
               if rows else '<p class="lede">The first day is recorded at the next morning update.</p>'))
    P.write("record/index.html", frame("Keel's public record · every rating, frozen daily", "Every morning Keel freezes each stock's rating in a file that is never edited, fingerprints it and keeps a dated public copy, so any past rating can be checked.", "record/", body, depth=1))
    return ["/record/"]

def build(pages_module, D, rows, total, asof_txt, items):
    global P
    P = pages_module
    rules = make_rules(P.EXTRA.get("div"), P.EXTRA.get("funds"), P.EXTRA.get("shorts"))
    urls = []
    urls += build_lists(rows, D, total, rules, asof_txt)
    urls += build_sectors(rows, total, asof_txt)
    urls += build_weekly(items, {r["t"]: r for r in rows})
    urls += build_etfs(rows, total)
    urls += build_analysis(rows, asof_txt)
    urls += build_az(rows, total, asof_txt)
    urls += build_rss_page(items, {r["t"]: r for r in rows})
    urls += build_record()
    os.makedirs(os.path.join(P.SITE, "badges"), exist_ok=True)
    for r in rows:
        P.write(f"badges/{r['t']}.svg", badge_svg(r))
    return urls
