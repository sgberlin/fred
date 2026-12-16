"""Builds the hand-written pages (landing, pricing, methodology, legal, contact) from pages_src/ into site/.
Each source file starts with 'key: value' lines (title, desc, nav, scripts), a blank line, then the page body.
Run after editing anything in pages_src/:  python3 tools/build_static.py
pages.py later fills in the absolute link-preview tags, structured data and live counts on the published site."""
import html, os, re, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import chrome   # the one header and footer every page shares
SRC, OUT = os.path.join(ROOT, "pages_src"), os.path.join(ROOT, "site")
CHECK = '<svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 8.5l3 3 7-7"/></svg>'

def layout(meta, body):
    scripts = "".join(f'<script src="js/{s}.js" defer></script>' for s in dict.fromkeys(["site", "forms"] + meta.get("scripts", "").split()))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(meta["title"])}</title>
<meta name="description" content="{html.escape(meta["desc"])}">{'<base href="/" data-keelbase>' if meta.get("base") else ""}{'<meta name="robots" content="noindex">' if meta.get("base") else ""}{('\n<meta name="google-site-verification" content="' + html.escape(meta["google"]) + '">') if meta.get("google") else ""}
<!--meta--><!--/meta-->
<meta name="theme-color" content="#0b1020">
<script>try{{if(localStorage.getItem("keel-theme")==="\\"light\\"")document.documentElement.dataset.theme="light"}}catch(e){{}}</script>
<link rel="icon" href="icons/icon-192.png"><link rel="apple-touch-icon" href="icons/apple-touch-icon.png"><link rel="manifest" href="manifest.webmanifest">
<link rel="alternate" type="application/rss+xml" title="Keel rating changes" href="feed.xml">
<link rel="preload" href="fonts/instrument-sans.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="fonts/fonts.css"><link rel="stylesheet" href="css/chrome.css"><link rel="stylesheet" href="css/site.css">
{scripts}
</head>
<body data-page="{meta.get("page", "")}" data-base="">
<a class="skip" href="#main">Skip to content</a>
{chrome.header("", meta.get("nav", ""))}
{body.replace("{{CHECK}}", CHECK)}
{chrome.footer("")}
</body>
</html>
"""

APP_TOP = '<p class="fstat" id="fstat"><span class="dot" aria-hidden="true"></span><b id="fses">Loading</b><span id="fupd"></span><a href="app#sources">Data sources</a></p>'

def app_footer():
    """The app gets the same footer, with its live status line on top and its own data note in the fine print."""
    p = os.path.join(OUT, "app.html"); src = open(p).read()
    new = chrome.footer("", top=APP_TOP, note='<p id="foot"></p>')
    out = re.sub(r"<!--chrome-footer-->.*?<!--/chrome-footer-->", lambda m: "<!--chrome-footer-->" + new + "<!--/chrome-footer-->", src, count=1, flags=re.S)
    if out != src: open(p, "w").write(out); print("built app footer")

def main():
    for f in sorted(os.listdir(SRC)):
        if not f.endswith(".html"): continue
        raw = open(os.path.join(SRC, f)).read()
        head, body = raw.split("\n\n", 1)
        meta = dict(l.split(": ", 1) for l in head.splitlines())
        meta["page"] = f[:-5]
        open(os.path.join(OUT, f), "w").write(chrome.no_widows(layout(meta, body)))
        print("built", f)
    app_footer()

if __name__ == "__main__":
    main()
