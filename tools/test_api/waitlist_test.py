# "Tell me when Pro opens": signing up from the button puts someone on the list (no trial while Pro is closed);
# a signed-in person can join with one click; the day Pro opens, each person on the list gets exactly one email.
# Needs the local API (router.php) and stripe mock running; site copy at /tmp/e2e with og/email-pro.json.
import json, os, subprocess, sys
sys.path.insert(0, os.path.dirname(__file__))
src = open(os.path.join(os.path.dirname(__file__), "apitest.py")).read()
ns = {}; exec(src[:src.index("\n\n", src.index("def webhook"))], ns)
fails = []
def ok(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c: fails.append(m)
LOG = "/tmp/keelpriv/mail.log"; mails = lambda: [json.loads(l) for l in open(LOG)] if os.path.exists(LOG) else []
CFG = "/tmp/keelpriv/config.php"; base = open(CFG).read()
open(CFG, "w").write(base.replace("'pro_open' => true", "'pro_open' => false"))   # Pro closed while people join the list
_, A = ns["client"]()
n0 = len(mails())
c, j, m, c2, hd = ns["signin"](A, "waiter@example.com", plan="wait")
ok(m and "on the list" in m[0]["text"], "the confirmation email says they're on the list")
c, me = ns["call"](A, "/api/me"); ok(me.get("waiting") is True, "me says waiting")
_, B = ns["client"](); ns["signin"](B, "later@example.com")
c, me = ns["call"](B, "/api/me"); ok(me.get("waiting") is False, "an ordinary sign-up isn't on the list")
c, j = ns["call"](B, "/api/prowait", {}); ok(c == 200 and j.get("waiting"), "a signed-in person joins with one click")
open(CFG, "w").write(base)   # the day Pro opens
env = {**os.environ, "KEEL_CONFIG": "/tmp/keelpriv/config.php", "KEEL_SITE_DIR": "/tmp/e2e"}
n1 = len(mails()); r = subprocess.run(["php", "/tmp/e2e/api/cron.php", "opening"], env=env, capture_output=True, text=True)
new = [x for x in mails()[n1:]]
ok(sorted(x["to"] for x in new) == ["later@example.com", "waiter@example.com"], f"opening day: one email each {[x['to'] for x in new]} {r.stdout[-200:]} {r.stderr[:200]}")
ok(new and new[0]["subject"].startswith("Keel Pro is open"), f"subject {new[0]['subject'] if new else ''}")
n2 = len(mails()); subprocess.run(["php", "/tmp/e2e/api/cron.php", "opening"], env=env, capture_output=True, text=True)
ok(len(mails()) == n2, "never sent twice")
if new: open("/tmp/mail_opening.html", "w").write(new[0]["html"])
open(CFG, "w").write(base)
print(f"{len(fails)} failures"); sys.exit(1 if fails else 0)
