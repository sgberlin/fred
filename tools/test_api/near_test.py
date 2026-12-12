# "About to change rating" alerts end to end: a Pro user follows stocks; the first hourly run only records which are
# close to a new rating; when another followed stock gets close, the next run alerts about that one only, once.
# Needs the local API (router.php) and stripe mock running, a site copy at /tmp/e2e with prox.json, scores.json, home.json.
import json, os, subprocess, sys
sys.path.insert(0, os.path.dirname(__file__))
src = open(os.path.join(os.path.dirname(__file__), "apitest.py")).read()
ns = {}; exec(src[:src.index("\n\n", src.index("def webhook"))], ns)
fails = []
def ok(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c: fails.append(m)
SITE = "/tmp/e2e"; P = json.load(open(f"{SITE}/prox.json"))
near = lambda p: (p[1] and (p[0] == 1 or (p[4] is not None and p[4] <= 2))) or (p[3] and (p[2] == 0 or (p[5] is not None and p[5] <= 2)))
far = [t for t, p in P["v"].items() if not near(p) and p[1] and p[3]]
close = next(t for t, p in P["v"].items() if near(p))
a, b = far[0], far[1]
cj, op = ns["client"]()
c, j, m, c2, hd = ns["signin"](op, "near@example.com")
c, j = ns["call"](op, "/api/trial", {}); ok(c == 200 and j.get("plan") == "pro", "Pro trial started")
c, j = ns["call"](op, "/api/sync", {"data": {"watch": [a, b, close]}}); ok(c == 200, f"following {a}, {b}, {close}")
env = {**os.environ, "KEEL_CONFIG": "/tmp/keelpriv/config.php", "KEEL_SITE_DIR": SITE}
LOG = "/tmp/keelpriv/mail.log"
mails = lambda: [json.loads(l) for l in open(LOG)] if os.path.exists(LOG) else []
run = lambda: subprocess.run(["php", f"{SITE}/api/cron.php", "alerts"], env=env, capture_output=True, text=True)
n0 = len(mails()); run()
ok(not [x for x in mails()[n0:] if x["to"] == "near@example.com"], f"first run: no alert, just records that {close} is close")
P["v"][a][0] = 1   # now 1 point from its next rating
json.dump(P, open(f"{SITE}/prox.json", "w"))
n1 = len(mails()); r = run()
new = [x for x in mails()[n1:] if x["to"] == "near@example.com"]
ok(len(new) == 1 and a in new[0]["text"] and close not in new[0]["text"], f"second run: one alert, about {a} only {r.stderr[:200]}")
ok(new and "is close to" in new[0]["text"], "says what it is close to")
n2 = len(mails()); run()
ok(not [x for x in mails()[n2:] if x["to"] == "near@example.com"], "third run: no repeat")
print(f"{len(fails)} failures"); sys.exit(1 if fails else 0)
