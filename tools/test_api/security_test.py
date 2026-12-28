# Payments and sign-in under bad conditions: a webhook that fails halfway, two checkouts at once, faked addresses, parallel
# code guesses, owner-only pages, odd email addresses and what is left after an account is deleted.
# Needs the local API (router.php) and stripe mock running; for the parallel tests start the API with PHP_CLI_SERVER_WORKERS=8.
import glob, json, os, re, sqlite3, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__)); PRIV = "/tmp/keelpriv"; MOCK = "/tmp/stripemock"
exec(open(os.path.join(HERE, "apitest.py")).read().split("A_cj, A = client()")[0])
for f in glob.glob(PRIV + "/keel.sqlite*") + glob.glob(PRIV + "/.schema*") + glob.glob(PRIV + "/admins.json") + glob.glob(MOCK + "/*.json") + [PRIV + "/mail.log", MOCK + "/log", MOCK + "/down"]:
    if os.path.exists(f): os.remove(f)
def sql(s, *a):
    c = sqlite3.connect(PRIV + "/keel.sqlite", timeout=10); r = c.execute(s, a).fetchall(); c.commit(); c.close(); return r
def fresh(): sql("DELETE FROM rl")
def member(email, **k):
    if os.path.exists(PRIV + "/keel.sqlite"): fresh()
    _, op = client(); signin(op, email, **k); return op, sql("SELECT id FROM users WHERE email=?", email)[0][0]
def sub(uid, sid, cust, status="active"):
    o = {"id": sid, "customer": cust, "status": status, "current_period_end": int(time.time()) + 30 * 86400, "cancel_at_period_end": False,
         "items": {"data": [{"price": {"unit_amount": 1500, "recurring": {"interval": "month"}}}]}, "metadata": {"user": str(uid)}}
    json.dump(o, open(f"{MOCK}/sub_{sid}.json", "w")); return o
N = [0]
def event(kind, obj, id=None): N[0] += 1; return {"id": id or f"evt_s{N[0]}", "type": kind, "data": {"object": obj}}
def stripe_log(): return open(MOCK + "/log").read()
def status_of(sid): return json.load(open(f"{MOCK}/sub_{sid}.json"))["status"]
def subjects(): return [m["subject"] for m in mails()]
_, anon = client()

# 1. a payment message that fails halfway is handled when Stripe sends it again
for kind in ("customer.subscription.created", "checkout.session.completed"):
    who = kind.split(".")[0]; A, uid = member(f"{who}@example.com"); o = sub(uid, f"pay{uid}", f"cus_{uid}")
    if who == "checkout": o = {"customer": f"cus_{uid}", "subscription": f"pay{uid}", "client_reference_id": str(uid)}
    ev = event(kind, o)
    sql("CREATE TRIGGER boom BEFORE UPDATE OF sub_status ON users BEGIN SELECT RAISE(ABORT, 'test failure'); END")
    c, _ = webhook(anon, ev); ok(c == 500, f"{kind}: a failure is reported to Stripe ({c})")
    sql("DROP TRIGGER boom"); c, j = webhook(anon, ev)
    ok(c == 200 and not j.get("dup") and call(A, "/api/me")[1]["plan"] == "pro", f"{kind}: the retry gives Pro ({c}, {j})")
    ok(webhook(anon, ev)[1].get("dup") is True, f"{kind}: a real duplicate is still ignored")
A, uid = member("outage@example.com"); sub(uid, "payout", f"cus_{uid}"); ev = event("checkout.session.completed", {"customer": f"cus_{uid}", "subscription": "payout", "client_reference_id": str(uid)})
open(MOCK + "/down", "w").close(); c, _ = webhook(anon, ev); os.remove(MOCK + "/down"); c2, _ = webhook(anon, ev)
ok(c == 500 and c2 == 200 and call(A, "/api/me")[1]["plan"] == "pro", f"Stripe unreachable during a webhook: retried, then Pro ({c}, {c2})")

# 2. one subscription per account
D, uid = member("double@example.com"); cus = f"cus_{uid}"
opened = lambda: [s for s in (json.load(open(f)) for f in glob.glob(MOCK + "/cs_*.json")) if s["customer"] == cus and s["status"] == "open"]
c1, _ = call(D, "/api/checkout", {"bill": "month"}); c2, _ = call(D, "/api/checkout", {"bill": "year"})
ok(c1 == c2 == 200 and len(opened()) == 1, f"a second checkout closes the first page ({len(opened())} open)")
with ThreadPoolExecutor(6) as ex: r = list(ex.map(lambda _: call(D, "/api/checkout", {"bill": "month"})[0], range(6)))
ok(set(r) <= {200, 429} and 200 in r and len(opened()) == 1, f"six at once leave one open page ({r}, {len(opened())} open)")
sub(uid, "dblA", cus); c, j = call(D, "/api/checkout", {"bill": "month"})
ok(c == 400 and j.get("code") == "dup" and call(D, "/api/me")[1]["plan"] == "pro", f"paid but not recorded yet: no second sale, Pro restored ({c})")
webhook(anon, event("customer.subscription.created", sub(uid, "dblB", "cus_other")))
webhook(anon, event("customer.subscription.updated", sub(uid, "dblA", cus)))
ok(sum("charged twice" in s for s in subjects()) == 1, "two live subscriptions: the owner is told, once")
webhook(anon, event("customer.subscription.deleted", sub(uid, "dblA", cus, "canceled")))
ok(call(D, "/api/me")[1]["plan"] == "pro", "one of the two ends: the member keeps Pro from the other")
webhook(anon, event("customer.subscription.updated", sub(uid, "dblA", cus))); sub(uid, "dblC", cus)   # C: Stripe has it, Keel never heard
call(D, "/api/prowait", {}); sql("INSERT INTO kv (k, v) VALUES (?, '1')", f"scr|{uid}|abc"); sql("INSERT INTO kv (k, v) VALUES (?, '1')", f"subamt|{uid}9")
call(anon, "/api/signup", dict(email="double@example.com", website="", **proof(anon)))
open(MOCK + "/down", "w").close(); c, _ = call(D, "/api/delete", {"confirm": "double@example.com"}); os.remove(MOCK + "/down")
ok(c == 502 and sql("SELECT id FROM users WHERE id=?", uid), f"Stripe unreachable: the account is not deleted ({c})")
call(D, "/api/checkout", {"bill": "month"}); c, _ = call(D, "/api/delete", {"confirm": "double@example.com"})
ok(c == 200 and [status_of(s) for s in ("dblA", "dblB", "dblC")] == ["canceled"] * 3 and not opened(), f"deleting cancels every subscription and open checkout ({c})")
# 8. nothing about a deleted account stays behind
left = [k for (k,) in sql("SELECT k FROM kv") if re.search(rf"\|{uid}(\||$)", k) or "dbl" in k]
ok(not left and not sql("SELECT hash FROM tokens WHERE email='double@example.com'"), f"no notes or sign-in tokens left after deletion {left}")
ok(sql("SELECT k FROM kv WHERE k=?", f"subamt|{uid}9") != [], "another account's notes are untouched")
subprocess.run(["php", os.path.join(HERE, "..", "..", "site", "api", "cron.php"), "clean"], env={**os.environ, "KEEL_CONFIG": PRIV + "/config.php"}, capture_output=True)
ok(not sql("SELECT k FROM kv WHERE k=?", f"subamt|{uid}9") and sql("SELECT k FROM kv WHERE k LIKE 'subamt|%'"), "the hourly clean-up removes only notes of deleted accounts")
webhook(anon, event("customer.subscription.updated", sub(uid, "ghost", cus)))
ok(any("without an account" in s for s in subjects()), "a live subscription without an account: the owner is told")

# 3. a made-up visitor address doesn't get around a limit; parallel guesses don't either
fresh(); r = [call(anon, "/api/challenge", headers={"CF-Connecting-IP": f"10.0.{i // 200}.{i % 200 + 1}"})[0] for i in range(125)]
ok(r.count(200) == 120 and r.count(429) == 5, f"limit holds with a new made-up address each time ({r.count(200)} of 125)")
guess = lambda i: call(client()[1], "/api/code", {"email": "checkout@example.com", "code": "000000"})[0]
worst = 0
for _ in range(3):
    fresh()
    with ThreadPoolExecutor(12) as ex: worst = max(worst, sum(c != 429 for c in ex.map(guess, range(60))))
ok(worst == 6, f"60 guesses at once: exactly 6 are checked ({worst})")
# 4 and 5. owner-only pages
ok(call(anon, "/api/billingcheck")[0] == 401 and call(A, "/api/billingcheck?fresh=1")[0] == 403, "billing check: refused signed out and to members")
O, _ = member("owner@example.com"); ok(call(O, "/api/billingcheck")[0] == 200, "billing check: open to the owner")
F, _ = member("fileowner@example.com"); before = call(F, "/api/admin")[0]; json.dump(["FileOwner@example.com"], open(PRIV + "/admins.json", "w"))
ok(before == 403 and call(F, "/api/admin")[0] == 200 and call(A, "/api/admin")[0] == 403, "owners can be listed in keel-private/admins.json"); os.remove(PRIV + "/admins.json")
ok("FINGERPRINT" not in open(os.path.join(HERE, "..", "..", "site", "api", "lib.php")).read(), "no owner fingerprint in the public code")
# 6. only the newest code works; the emailed links all do
fresh(); got = []
for _ in range(2):
    call(anon, "/api/signup", dict(email="codes@example.com", website="", **proof(anon))); m = mails()[-1]
    got.append((re.search(r"code: (\d{6})", m["subject"]).group(1), re.search(r"verify\?t=([\w-]+)", m["text"]).group(1)))
ok(call(client()[1], "/api/code", {"email": "codes@example.com", "code": got[0][0]})[0] == 400 or got[0][0] == got[1][0], "the older code is refused")
c, _, hd = call(client()[1], "/api/verify", f"t={got[0][1]}", headers={"Content-Type": "application/x-www-form-urlencoded", "X-Keel": None}, raw=True)
ok(c == 303 and "welcome=1" in hd.get("Location", ""), "the older link still signs in")
fresh(); call(anon, "/api/signup", dict(email="codes@example.com", website="", **proof(anon)))
ok(call(client()[1], "/api/code", {"email": "codes@example.com", "code": re.search(r"code: (\d{6})", mails()[-1]["subject"]).group(1)})[0] == 200, "the newest code signs in")
# 7. addresses that could break an email's headers
n = len(mails()); bad = ['"a\\\nb"@example.com', '"a\\\r\\\nb"@example.com', '"<img/src=x>"@example.com']
r = [call(anon, "/api/signup", dict(email=e, website="", **proof(anon)))[1].get("code") for e in bad] + [call(anon, "/api/contact", dict(email=bad[0], message="A long enough message.", website="", **proof(anon)))[1].get("code")]
ok(r == ["email"] * 4 and len(mails()) == n, f"addresses with line breaks or quotes are refused ({r})")
fresh(); c, _ = call(anon, "/api/signup", dict(email="first.last+tag@sub.example.com", website="", **proof(anon))); ok(c == 200, "ordinary addresses with dots and + still work")
print("\n%d failures" % len(FAILS)); sys.exit(1 if FAILS else 0)
