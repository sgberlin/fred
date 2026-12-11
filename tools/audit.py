"""Runs tools/clipcheck.js on every view, the stock drawer and a stock page, at three widths.
Usage: python tools/audit.py <folder with a built site>   (serves it on port 8799)"""
import json, os, subprocess, sys, time
from playwright.sync_api import sync_playwright
root = sys.argv[1]; port = 8799
srv = subprocess.Popen([sys.executable, "-m", "http.server", str(port)], cwd=root, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(1)
JS = open(os.path.join(os.path.dirname(__file__), "clipcheck.js")).read()
VIEWS = ["rankings", "today", "economy", "record", "portfolio", "map", "crypto", "earnings", "how", "compare", "paper", "account", "sources"]
found = {}
try:
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        for w in (1710, 1280, 820, 390):
            pg = b.new_page(viewport={"width": w, "height": 900})
            errs = []; pg.on("pageerror", lambda e: errs.append(str(e)[:200]))
            pg.goto(f"http://127.0.0.1:{port}/app.html"); pg.wait_for_selector(".card", timeout=30000); pg.wait_for_timeout(1500)
            for v in VIEWS:
                pg.evaluate(f"location.hash='#{v}'"); pg.wait_for_timeout(900)
                if v == "portfolio":
                    pg.evaluate("()=>{const b=document.getElementById('pfex'); b&&b.click()}"); pg.wait_for_timeout(900)
                for r in pg.evaluate(JS): found.setdefault((v, r["kind"], r["where"], r["text"]), []).append((w, r["over"]))
            pg.evaluate("location.hash='#scanner'"); pg.wait_for_timeout(600)
            pg.evaluate("()=>document.querySelector('.card').click()"); pg.wait_for_timeout(1200)
            for r in pg.evaluate(JS): found.setdefault(("drawer", r["kind"], r["where"], r["text"]), []).append((w, r["over"]))
            pg.evaluate("()=>{location.hash='#crypto'}"); pg.wait_for_timeout(800)
            pg.evaluate("()=>{const c=document.querySelector('[data-coin]'); c&&c.click()}"); pg.wait_for_timeout(1000)
            for r in pg.evaluate(JS): found.setdefault(("coin", r["kind"], r["where"], r["text"]), []).append((w, r["over"]))
            if os.path.exists(os.path.join(root, "stocks", "AAPL", "index.html")):
                pg.goto(f"http://127.0.0.1:{port}/stocks/AAPL/"); pg.wait_for_timeout(800)
                for r in pg.evaluate(JS): found.setdefault(("stockpage", r["kind"], r["where"], r["text"]), []).append((w, r["over"]))
            for sp in ["index", "pricing", "methodology", "terms", "privacy", "disclaimer", "contact"]:
                pg.goto(f"http://127.0.0.1:{port}/{sp}.html"); pg.wait_for_timeout(900)
                pg.evaluate("document.querySelectorAll('.reveal').forEach(e=>e.classList.remove('pre'))")
                for r in pg.evaluate(JS): found.setdefault((sp, r["kind"], r["where"], r["text"]), []).append((w, r["over"]))
            if errs: print("page errors at", w, errs[:3])
        b.close()
finally:
    srv.terminate()
for k, v in sorted(found.items()):
    print(k[0], "|", k[1], "|", k[2], "|", repr(k[3]), "|", v)
print(len(found), "clipped items")
