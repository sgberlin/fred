"""Keel's one header and one footer, shared by every page:
  - hand-written pages (tools/build_static.py)
  - the app (site/app.html: build_static writes the footer between <!--chrome-footer--> markers; the app keeps its own
    header with the view tabs and search, on the same grid)
  - stock pages (pages.py) and generated pages (seo_pages.py)
Styles: site/css/chrome.css, loaded by every page before its own stylesheet.
`up` is the path back to the site root: "" at the root, "../" one folder down, "../../" two down."""
from datetime import datetime

BRAND = '''<svg width="34" height="34" viewBox="0 0 34 34" aria-hidden="true"><rect width="34" height="34" rx="9" fill="var(--brand)"/><path d="M6 13h22l-3.5 7.5a3 3 0 0 1-2.7 1.7H12.2a3 3 0 0 1-2.7-1.7Z" fill="var(--on-brand)"/><path d="M17 22.2v6.3" stroke="var(--on-brand)" stroke-width="2.6" stroke-linecap="round"/><path d="M17 6v6.2M17 6l5.5 6.2H17" fill="var(--on-brand)" stroke="var(--on-brand)" stroke-width="1.4" stroke-linejoin="round"/></svg>'''
THEME = ('<button class="themebtn" id="theme" type="button" aria-label="Switch theme" title="Switch theme"><svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">'
         '<path class="moon" d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5Z"/><g class="sun"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></g></svg></button>')
NAV = [("app", "Ratings"), ("methodology", "How it works"), ("pricing", "Pricing"), ("app#today", "Today")]

# four columns of five; Lordan Labs sits in the bottom line
COLS = [("Product", [("app", "Ratings"), ("app#today", "What changed today"), ("app#record", "Track record"), ("etfs/", "ETFs"), ("pricing", "Pricing")]),
        ("Explore", [("stocks/", "Every stock, A to Z"), ("lists/", "Stock lists"), ("sectors/", "Sectors"), ("compare/", "Comparisons"), ("weekly/", "Weekly changes")]),
        ("Learn", [("help", "Help and FAQ"), ("methodology", "How the score works"), ("app#sources", "Data sources"), ("rss/", "Rating changes (RSS)"), ("developers", "For developers and AI")]),
        ("Company", [("about", "About Keel"), ("contact", "Contact"), ("terms", "Terms of Service"), ("privacy", "Privacy Policy"), ("disclaimer", "Disclaimer")])]


def header(up="", current=""):
    home = up or "./"
    nav = "".join(f'<a href="{up}{h}"' + (' aria-current="page"' if current == h else "") + f'>{n}</a>' for h, n in NAV)
    return f'''<header class="hd"><div class="wrap">
  <a class="brand" href="{home}" aria-label="Keel home">{BRAND}<b>Keel</b></a>
  <nav aria-label="Main">{nav}</nav>
  <div class="act">{THEME}<a class="ghost sm" href="{up}app#account" data-signin>Sign in</a><a class="cta sm" href="{home}#start" data-start>Start free</a></div>
</div></header>'''


def footer(up="", top="", note=""):
    """top: an extra line above the columns (the app's live status); note: an extra fine-print paragraph."""
    home = up or "./"
    cols = "".join(f'<div><h2>{h}</h2>' + "".join(f'<a href="{up}{u}">{n}</a>' for u, n in links) + "</div>" for h, links in COLS)
    return f'''<footer><div class="wrap">{top}
  <div class="fgrid">
    <div><a class="brand" href="{home}" aria-label="Keel home">{BRAND}<b>Keel</b></a><p>Every US stock, scored in the open. One public formula, every point shown, updated every weekday.</p><form class="fjoin" data-form="signup" novalidate><label for="fem">Get the Monday email: the week&#39;s rating changes</label><span><input id="fem" type="email" name="email" autocomplete="email" placeholder="you@example.com" required><input class="hp" type="text" name="website" tabindex="-1" autocomplete="off" aria-hidden="true"><button class="cta sm" type="submit">Sign up</button></span></form><p class="fmsg" role="status" aria-live="polite"></p></div>
    {cols}
  </div>
  <div class="fine">{note}
    <p><b>Keel publishes information only.</b> Keel is published by Lordan Labs LLC, which is not registered as an investment adviser or broker-dealer with the SEC, FINRA or any state. Keel does not execute trades, hold funds or securities, or give advice tailored to anyone's situation. Ratings, scores and other content are general and impersonal, produced by the same published formula for every reader, and are not a recommendation to buy, sell or hold any security.</p>
    <p>Investing involves risk, including the possible loss of principal. Past performance, including Keel's published track record, does not guarantee future results. Data comes from public sources such as SEC EDGAR and the Federal Reserve, may be delayed, incomplete or wrong, and is provided "as is." Check important information at the source and consider consulting a licensed professional before investing. See the full <a href="{up}disclaimer">Disclaimer</a>.</p>
    <p>Company names, tickers and logos belong to their owners and appear only to identify each company; Keel is not affiliated with or endorsed by them.</p>
  </div>
  <div class="fbase"><span>© <span id="fyear">{datetime.now().year}</span> Lordan Labs LLC · Ridgefield, New Jersey · <a href="mailto:info@keelratings.com">info@keelratings.com</a></span><span><a href="{up}status">Data status</a> · Published by Lordan Labs LLC</span></div>
</div></footer>'''


# ---- line breaks: never end a paragraph on a stranded word or two ----
import re as _re
_W = r"(?:[^\s<>]|<[^>]*>)+"      # a word, with any whole tags inside or around it (tags are never split)
_BLOCK_END = _re.compile(r"(?<=[\s>])(" + _W + r")( )(" + _W + r")( )(" + _W + r")(\s*)(</(?:p|li|dd|figcaption|blockquote|h[1-6])>)"
                         r"|(?<=[\s>])(" + _W + r")( )(" + _W + r")(\s*)(</(?:p|li|dd|figcaption|blockquote|h[1-6])>)")
_vis = lambda x: _re.sub(r"<[^>]*>", "", x)
def no_widows(html):
    """Keeps the end of each paragraph, list item or heading together with no-break spaces, so a last line always
    holds at least about 12 characters: the last two words, or the last three when those two are short. Only plain
    text before the closing tag is touched (never scripts or the inside of a tag), and never more than 26 characters."""
    def fix(m):
        if m.group(1) is not None:                                # three words available
            a, b, c, ws, end = m.group(1), m.group(3), m.group(5), m.group(6), m.group(7)
            if "&nbsp;" in _vis(a + b + c): return m.group(0)
            if len(_vis(b + c)) < 12 and len(_vis(a + b + c)) <= 26:
                return a + "&nbsp;" + b + "&nbsp;" + c + ws + end
            if len(_vis(b + c)) <= 24:
                return a + " " + b + "&nbsp;" + c + ws + end
            return m.group(0)
        b, c, ws, end = m.group(8), m.group(10), m.group(11), m.group(12)
        if "&nbsp;" in _vis(b + c) or len(_vis(b + c)) > 24: return m.group(0)
        return b + "&nbsp;" + c + ws + end
    parts = _re.split(r"(<script\b.*?</script>|<style\b.*?</style>|<pre\b.*?</pre>)", html, flags=_re.S)
    return "".join(x if i % 2 else _BLOCK_END.sub(fix, x) for i, x in enumerate(parts))
