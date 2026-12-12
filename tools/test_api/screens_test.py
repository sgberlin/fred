# Saved-screen alerts end to end: a Pro user saves a screen with alerts on; the first hourly run only notes who matches;
# when another stock starts matching, the next run sends one alert naming it, and a screen without alerts sends nothing.
# Needs the local API (router.php) and stripe mock running, a site copy at /tmp/e2e with screenfacts.json, scores.json, home.json.
import json, os, subprocess, sys
sys.path.insert(0, os.path.dirname(__file__))
src = open(os.path.join(os.path.dirname(__file__), "apitest.py")).read()
ns = {}; exec(src[:src.index("\n\n", src.index("def webhook"))], ns)
T = type("T", (), {})()
fails = []
def ok(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c: fails.append(m)
cj, op = ns["client"]()
c, j, m, c2, hd = ns["signin"](op, "screens@example.com")
ok(c == 200 and c2 in (302, 303), "signed in")
c, j = ns["call"](op, "/api/trial", {}); ok(c == 200 and j.get("plan") == "pro", f"Pro trial started {c}")
SITE = "/tmp/e2e"
F = json.load(open(f"{SITE}/screenfacts.json"))
q_on = "?sec=Technology&r=Flagship#rankings"
q_off = "?sec=Energy#rankings"
c, j = ns["call"](op, "/api/sync", {"data": {"watch": [], "screens": [{"n": "Tech Flagships", "q": q_on, "a": True}, {"n": "Energy", "q": q_off}]}})
ok(c == 200, "screens saved with an alert on one of them")
c, me = ns["call"](op, "/api/me")
ok(me["data"]["screens"][0].get("a") is True and "a" not in me["data"]["screens"][1], "alert flag kept only where it was set")
env = {**os.environ, "KEEL_CONFIG": "/tmp/keelpriv/config.php", "KEEL_SITE_DIR": SITE}
LOG = "/tmp/keelpriv/mail.log"
def mails():
    try: return [json.loads(l) for l in open(LOG)]
    except FileNotFoundError: return []
n0 = len(mails())
subprocess.run(["php", f"{SITE}/api/cron.php", "alerts"], env=env, capture_output=True, text=True)
ok(len([x for x in mails()[n0:] if x["to"] == "screens@example.com"]) == 0, "first run: no alert, just notes who matches")
# make one more Technology stock Flagship
cand = next(t for t, x in F["v"].items() if x[0] == "Technology" and x[2] != "Flagship" and t != "AAPL")
F["v"][cand][2] = "Flagship"
energy = next(t for t, x in F["v"].items() if x[0] != "Energy")
F["v"][energy][0] = "Energy"          # a new Energy match, on a screen without alerts
json.dump(F, open(f"{SITE}/screenfacts.json", "w"))
n1 = len(mails())
r = subprocess.run(["php", f"{SITE}/api/cron.php", "alerts"], env=env, capture_output=True, text=True)
new = [x for x in mails()[n1:] if x["to"] == "screens@example.com"]
ok(len(new) == 1, f"second run: one alert email ({len(new)}) {r.stderr[:200]}")
body = new[0]["text"] if new else ""
ok(cand in body and "Tech Flagships" in (new[0]["html"] if new else ""), f"alert names {cand} and the screen")
ok(energy not in body, "no alert from the screen without alerts")
n2 = len(mails())
subprocess.run(["php", f"{SITE}/api/cron.php", "alerts"], env=env, capture_output=True, text=True)
ok(len([x for x in mails()[n2:] if x["to"] == "screens@example.com"]) == 0, "third run: nothing new, no repeat")
print(f"{len(fails)} failures")
sys.exit(1 if fails else 0)
