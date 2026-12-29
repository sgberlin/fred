# The owner's email when a weekday morning's ratings rebuild hasn't published by 10am New York.
# Needs router.php and the stripe mock running, a site copy at /tmp/e2e.
import json, os, re, subprocess, sys
sys.path.insert(0, os.path.dirname(__file__))
src = open(os.path.join(os.path.dirname(__file__), "apitest.py")).read()
ns = {}; exec(src[:src.index("\n\n", src.index("def webhook"))], ns)
fails = []
def ok(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c: fails.append(m)
SITE = "/tmp/e2e"; LOG = "/tmp/keelpriv/mail.log"; CFG = "/tmp/keelpriv/config.php"
S = json.load(open(f"{SITE}/scores.json"))
def done(day): json.dump({**S, "fundamentalsAsOf": day}, open(f"{SITE}/scores.json", "w"))
mails = lambda: [json.loads(l) for l in open(LOG)] if os.path.exists(LOG) else []
env = {**os.environ, "KEEL_CONFIG": CFG, "KEEL_SITE_DIR": SITE}
def run(at):
    n = len(mails()); r = subprocess.run(["php", f"{SITE}/api/cron.php", "rebuild", at], env=env, capture_output=True, text=True)
    ok(not r.stderr.strip() and "Warning" not in r.stdout, f"{at}: no PHP errors {r.stderr[:200]}")
    m = [x for x in mails()[n:] if "rebuild failed" in x["text"] + x.get("subject", "")]; return m, re.sub(r"^\S+ ", "", r.stdout.split("\n")[0])
cj, op = ns["client"](); ns["signin"](op, "owner@example.com"); cj, o2 = ns["client"](); ns["signin"](o2, "member@example.com")
done("2027-01-05"); m, o = run("2027-01-05T10:00:00-05:00"); ok(not m and "done today" in o, "a normal morning: no email")
done("2027-01-04")
m, o = run("2027-01-05T09:59:00-05:00"); ok(not m, "before 10am the attempts still have time: no email")
m, o = run("2027-01-05T10:00:05-05:00"); ok(len(m) == 1 and m[0]["to"] == "owner@example.com", f"not published by 10am: one email, to the owner only {o}")
t = m[0]["text"] if m else ""
ok("ratings from Monday, January 4" in t and "actions/workflows/nightly.yml" in t and "Warning" not in t, "says which ratings are showing and links to the runs")
m, o = run("2027-01-05T11:00:00-05:00"); ok(not m and "already emailed" in o, "still failing an hour later: not repeated")
m, o = run("2027-01-06T10:00:00-05:00"); ok(len(m) == 1, "still failing the next day: one more")
m, o = run("2027-01-09T12:00:00-05:00"); ok(not m, "Saturday: no rebuild, no email")
m, o = run("2027-07-06T13:30:00Z"); ok(not m, "summer time: 9:30am is too early"); m, o = run("2027-07-06T14:00:00Z"); ok(len(m) == 1, "summer time: 10am sends")
os.rename(f"{SITE}/scores.json", f"{SITE}/scores.bak"); m, o = run("2027-01-07T10:00:00-05:00"); ok(len(m) == 1 and "missing" in m[0]["text"], "no ratings file at all: emailed")
os.rename(f"{SITE}/scores.bak", f"{SITE}/scores.json")
c = open(CFG).read(); bad = c.replace("'transport' => 'log'", "'transport' => 'smtp', 'host' => '127.0.0.1', 'port' => 1, 'user' => 'x', 'pass' => 'x'"); ok(bad != c, "test setup: a mail server that can't be reached")
open(CFG, "w").write(bad); r = subprocess.run(["php", f"{SITE}/api/cron.php", "rebuild", "2027-01-08T10:00:00-05:00"], env=env, capture_output=True, text=True); open(CFG, "w").write(c)
ok("email not sent" in r.stdout, f"the mail server is down: noted as not sent {r.stdout.strip()[-60:]}")
m, o = run("2027-01-08T11:00:00-05:00"); ok(len(m) == 1, "the next hourly run sends it")
open(os.path.join(os.path.dirname(LOG), "rebuild.html"), "w").write(next(x for x in mails() if "rebuild" in x.get("subject", ""))["html"])
print(f"{len(fails)} failures"); sys.exit(1 if fails else 0)
