"""Builds the hand-written pages (landing, pricing, methodology, legal, contact) from pages_src/ into site/.
Each source file starts with 'key: value' lines (title, desc, nav, scripts), a blank line, then the page body.
Run after editing anything in pages_src/:  python3 tools/build_static.py
pages.py later fills in the absolute link-preview tags, structured data and live counts on the published site."""
import html, os, re, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC, OUT = os.path.join(ROOT, "pages_src"), os.path.join(ROOT, "site")
BRAND = '''<svg width="34" height="34" viewBox="0 0 34 34" aria-hidden="true"><rect width="34" height="34" rx="9" fill="var(--brand)"/><path d="M6 13h22l-3.5 7.5a3 3 0 0 1-2.7 1.7H12.2a3 3 0 0 1-2.7-1.7Z" fill="var(--on-brand)"/><path d="M17 22.2v6.3" stroke="var(--on-brand)" stroke-width="2.6" stroke-linecap="round"/><path d="M17 6v6.2M17 6l5.5 6.2H17" fill="var(--on-brand)" stroke="var(--on-brand)" stroke-width="1.4" stroke-linejoin="round"/></svg>'''
CHECK = '<svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 8.5l3 3 7-7"/></svg>'
THEME = ('<button class="themebtn" id="theme" type="button" aria-label="Switch theme" title="Switch theme"><svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">'
         '<path class="moon" d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5Z"/><g class="sun"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></g></svg></button>')
NAV = [("app", "Rankings"), ("methodology", "How it works"), ("pricing", "Pricing"), ("app#today", "Today")]

def layout(meta, body):
    nav = "".join(f'<a href="{h}"{" aria-current=\"page\"" if meta.get("nav") == h else ""}>{n}</a>' for h, n in NAV)
    scripts = "".join(f'<script src="js/{s}.js" defer></script>' for s in dict.fromkeys(["site", "forms"] + meta.get("scripts", "").split()))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(meta["title"])}</title>
<meta name="description" content="{html.escape(meta["desc"])}">{'<base href="/" data-keelbase>' if meta.get("base") else ""}{'<meta name="robots" content="noindex">' if meta.get("base") else ""}
<!--meta--><!--/meta-->
<meta name="theme-color" content="#0b1020">
<script>try{{if(localStorage.getItem("keel-theme")==="\\"light\\"")document.documentElement.dataset.theme="light"}}catch(e){{}}</script>
<link rel="icon" href="icons/icon-192.png"><link rel="apple-touch-icon" href="icons/apple-touch-icon.png"><link rel="manifest" href="manifest.webmanifest">
<link rel="alternate" type="application/rss+xml" title="Keel rating changes" href="feed.xml">
<link rel="preload" href="fonts/instrument-sans.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="fonts/fonts.css"><link rel="stylesheet" href="css/site.css">
{scripts}
</head>
<body data-page="{meta.get("page", "")}" data-base="">
<a class="skip" href="#main">Skip to content</a>
<header class="hd"><div class="wrap">
  <a class="brand" href="./" aria-label="Keel home">{BRAND}<b>Keel</b></a>
  <nav aria-label="Main">{nav}</nav>
  <div class="act">{THEME}<a class="ghost sm" href="app#account" data-signin>Sign in</a><a class="cta sm" href="./#start">Start free</a></div>
</div></header>
{body.replace("{{CHECK}}", CHECK)}
<footer><div class="wrap">
  <div class="fgrid">
    <div><a class="brand" href="./" aria-label="Keel home">{BRAND}<b>Keel</b></a><p>Every US stock, scored in the open. One public formula, every point shown, updated every 15 minutes in market hours.</p><form class="fjoin" data-form="signup" novalidate><label for="fem">Get the Monday email: the week&#39;s rating changes</label><span><input id="fem" type="email" name="email" autocomplete="email" placeholder="you@example.com" required><input class="hp" type="text" name="website" tabindex="-1" autocomplete="off" aria-hidden="true"><button class="cta sm" type="submit">Sign up</button></span></form><p class="fmsg" role="status" aria-live="polite"></p></div>
    <div><h2>Product</h2><a href="app">Rankings</a><a href="app#today">What changed today</a><a href="etfs/">ETFs</a><a href="lists/">Stock lists</a><a href="sectors/">Sectors</a><a href="compare/">Comparisons</a><a href="app#record">Track record</a><a href="pricing">Pricing</a></div>
    <div><h2>Learn</h2><a href="help">Help and FAQ</a><a href="methodology">How the score works</a><a href="app#sources">Data sources</a><a href="sitemap.xml">Every stock page</a><a href="weekly/">Weekly changes</a><a href="feed.xml">Rating alerts (RSS)</a><a href="developers">For developers and AI</a></div>
    <div><h2>Company</h2><a href="contact">Contact</a><a href="app#account">Refer a friend</a><a href="https://www.gizlenglobal.com/" target="_blank" rel="noopener">Gizlen Global</a><a href="https://github.com/sgberlin/fred" target="_blank" rel="noopener">Source code</a></div>
    <div><h2>Legal</h2><a href="terms">Terms of Service</a><a href="privacy">Privacy Policy</a><a href="disclaimer">Disclaimer</a><a href="terms#cancel">Cancellation and refunds</a><a href="privacy#choices">Your privacy choices</a></div>
  </div>
  <div class="fine">
    <p><b>Keel publishes information only.</b> Keel is published by Gizlen Global LLC, which is not registered as an investment adviser or broker-dealer with the SEC, FINRA or any state. Keel does not execute trades, hold funds or securities, or give advice tailored to anyone's situation. Ratings, scores and other content are general and impersonal, produced by the same published formula for every reader, and are not a recommendation to buy, sell or hold any security.</p>
    <p>Investing involves risk, including the possible loss of principal. Past performance, including Keel's published track record, does not guarantee future results. Data comes from public sources such as SEC EDGAR, FINRA and Nasdaq, may be delayed, incomplete or wrong, and is provided "as is." Check important information at the source and consider consulting a licensed professional before investing. See the full <a href="disclaimer">Disclaimer</a>.</p>
    <p>Company names, tickers and logos belong to their owners and appear only to identify each company; Keel is not affiliated with or endorsed by them.</p>
  </div>
  <div class="fbase"><span>© <span id="fyear">2026</span> Gizlen Global LLC · Ridgefield, New Jersey · <a href="mailto:info@keelratings.com">info@keelratings.com</a></span><span>Powered by <a href="https://www.gizlenglobal.com/" target="_blank" rel="noopener">Gizlen Global</a></span></div>
</div></footer>
</body>
</html>
"""

def main():
    for f in sorted(os.listdir(SRC)):
        if not f.endswith(".html"): continue
        raw = open(os.path.join(SRC, f)).read()
        head, body = raw.split("\n\n", 1)
        meta = dict(l.split(": ", 1) for l in head.splitlines())
        meta["page"] = f[:-5]
        open(os.path.join(OUT, f), "w").write(layout(meta, body))
        print("built", f)

if __name__ == "__main__":
    main()
