# The Monday email end to end: weekly figures from results.json, the price credit, portfolios saved by share count, and
# what happens when results are old or missing. Needs router.php and the stripe mock running, a site copy at /tmp/e2e.
import datetime as dt, json, os, subprocess, sys
sys.path.insert(0, os.path.dirname(__file__))
src = open(os.path.join(os.path.dirname(__file__), "apitest.py")).read()
ns = {}; exec(src[:src.index("\n\n", src.index("def webhook"))], ns)
fails = []
def ok(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c: fails.append(m)
SITE = "/tmp/e2e"; LOG = "/tmp/keelpriv/mail.log"
def put(f, o):
    p = f"{SITE}/{f}"
    if o is None:
        if os.path.exists(p): os.remove(p)
    else: json.dump(o, open(p, "w"))
S = json.load(open(f"{SITE}/scores.json")); ix = {k: i for i, k in enumerate(S["fields"])}
for r in S["rows"]: r[ix["px"]] = None   # as published since Keel dropped daily prices from the score
put("scores.json", S); put("history.json", None); put("track.json", {"series": []})
put("recent.json", {"v": {"AAPL": [200, "x"]}}); put("delayed.json", {"v": {"MSFT": [400, "x"]}})
cj, op = ns["client"](); ns["signin"](op, "monday@example.com")
c, j = ns["call"](op, "/api/sync", {"data": {"watch": ["AAPL"], "holdings": [{"t": "AAPL", "q": 10}, {"t": "MSFT", "q": 5}]}}); ok(c == 200, "portfolio saved by number of shares")
ns["call"](op, "/api/prefs", {"digest": True})
env = {**os.environ, "KEEL_CONFIG": "/tmp/keelpriv/config.php", "KEEL_SITE_DIR": SITE}
def mail():
    n = len(open(LOG).read().splitlines()) if os.path.exists(LOG) else 0
    r = subprocess.run(["php", f"{SITE}/api/cron.php", "digest"], env=env, capture_output=True, text=True)
    m = [json.loads(l) for l in open(LOG).read().splitlines()[n:]]; m = [x for x in m if x["to"] == "monday@example.com"]
    ok(len(m) == 1 and not r.stderr.strip() and "Warning" not in r.stdout, f"one email, no PHP warnings {r.stderr[:200]}"); return m[0]
fri = dt.date.today() - dt.timedelta(days=(dt.date.today().weekday() - 4) % 7 or 7); d = lambda n: (fri - dt.timedelta(days=n)).isoformat()
G = ["Flagship", "Steady", "Sound", "Fair", "Choppy", "Rough", "top", "all", "spy"]
row = lambda day, top, spy: [day] + [0] * 6 + [top, 0, spy]
CREDIT = "Data provided for free by IEX. By accessing or using IEX Historical Data, you agree to the IEX Historical Data Terms of Use."
R = {"groups": G, "series": [row(d(8), 0, 0), row(d(7), 10, 20), row(d(4), 11, 20), row(d(0), 21, 26)], "credit": CREDIT, "terms": "https://www.iex.io/legal/hist-data-terms"}
put("results.json", R); m = mail(); t, h = m["text"], m.get("html", "")
ok("S&P 500 over the week: +5.0%" in t, "S&P 500: last week's close to this week's, not since the start")
ok("Keel top 10% vs the S&P 500: +5.0 pts" in t, "Keel's top 10% over the same week")
ok(CREDIT in t and "https://www.iex.io/legal/hist-data-terms" in h, "the price source is credited with its link")
ok("Nasdaq" not in t + h, "no mention of Nasdaq prices")
ok("YOUR PORTFOLIO" in t and "Weighted Keel Score" in t, "a portfolio saved by share count is reported")
ok("price target" not in t.lower() and "X-ray" not in t, "the text version offers only what Pro has today")
open(os.path.join(os.path.dirname(LOG), "digest.html"), "w").write(h)
R["series"] = [[d(28)] + [0] * 9, row(d(21), 5, 5)]; put("results.json", R); m = mail(); t = m["text"]
ok("over the week" not in t and "vs the S&P 500" not in t and "IEX" not in t, "results older than a week are left out, with no blank figures")
ok("Rating upgrades / downgrades:" in t and "–%" not in t, "the rest of the email still goes out")
put("results.json", None); t = mail()["text"]; ok("over the week" not in t and "Rating upgrades / downgrades:" in t, "no results file: still a clean email")
print(f"{len(fails)} failures"); sys.exit(1 if fails else 0)
