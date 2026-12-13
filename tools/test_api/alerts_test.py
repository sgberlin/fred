# Alerts end to end: a Pro user with a watchlist, price targets, alert kinds and two "devices"; cron sends email + push
import json, os, re, subprocess, sys, time, base64, urllib.request
sys.path.insert(0, os.path.dirname(__file__))
import glob
for f in glob.glob("/tmp/keelpriv/keel.sqlite*") + glob.glob("/tmp/keelpriv/.schema*") + ["/tmp/keelpriv/mail.log", "/tmp/stripemock/log", "/tmp/stripemock/push.log"]:
    if os.path.exists(f): os.remove(f)
import apitest as T   # runs the main test suite on a fresh database, then reuses its helpers
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import serialization
_, U = T.client()
T.signin(U, "pro@example.com", plan="pro")
D = json.load(open("/tmp/e2e/scores.json")); ix = {k: i for i, k in enumerate(D["fields"])}
px = {r[ix["t"]]: r[ix["px"]] for r in D["rows"]}
F = json.load(open("/tmp/e2e/feeds.json"))["items"]; last = sorted(F, key=lambda i: i["at"])[-1]
watch = [last["t"], "AAPL"]
T.call(U, "/api/sync", {"data": {"watch": watch, "targets": {"AAPL": {"a": round(px["AAPL"] * 0.5, 2), "b": None}, "MSFT": {"a": None, "b": round(px["MSFT"] * 0.9, 2)}},
                                  "kinds": {"insider": True, "earnings": True, "flagship": True}, "holdings": [{"t": "AAPL", "q": 10}, {"t": "MSFT", "q": 5}]}})
k = ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()
for ep in ["http://127.0.0.1:8792/push/dev1", "http://127.0.0.1:8792/push/gone"]:
    c, j = T.call(U, "/api/push-sub", {"sub": {"endpoint": ep, "keys": {"p256dh": b64(k), "auth": b64(os.urandom(16))}}}); T.ok(c == 200, f"device subscribed {j}")
c, me = T.call(U, "/api/me"); T.ok(me["pushDevices"] == 2, "two devices")
c, j = T.call(U, "/api/push-test", {}); T.ok(j.get("sent") == 1, f"test push reached the live device {j}")
c, me = T.call(U, "/api/me"); T.ok(me["pushDevices"] == 1, "device the push service says is gone was dropped")
# make the newest rating change and an insider buy look new to cron
php = 'require "/tmp/e2e/api/lib.php"; kv_set("alerts_at", "2026-01-01"); kv_set("ins_seen", []);'
subprocess.run(["php", "-r", php], env={**os.environ, "KEEL_CONFIG": "/tmp/keelpriv/config.php"}, check=True)
n0 = len(T.mails()); open("/tmp/stripemock/push.log", "a").close(); p0 = len(open("/tmp/stripemock/push.log").read().splitlines())
out = subprocess.run(["php", "/tmp/e2e/api/cron.php", "alerts"], env={**os.environ, "KEEL_CONFIG": "/tmp/keelpriv/config.php", "KEEL_SITE_DIR": "/tmp/e2e"}, capture_output=True, text=True)
print(out.stdout.strip(), out.stderr.strip()[:300])
m = [x for x in T.mails()[n0:] if x["to"] == "pro@example.com"]
T.ok(len(m) == 1, f"one combined alert email ({len(m)})")
txt = m[0]["text"] if m else ""
T.ok(last["t"] in txt and ("upgraded" in txt or "downgraded" in txt), "rating change in the email")
T.ok("AAPL" in txt and "above your" in txt, "price target hit (AAPL above)")
T.ok("MSFT" not in txt, "price target not hit stays quiet (MSFT)")
pushes = open("/tmp/stripemock/push.log").read().splitlines()[p0:]
T.ok(len(pushes) == 1 and json.loads(pushes[0])["enc"] == "aes128gcm" and json.loads(pushes[0])["auth"].startswith("vapid t="), f"one encrypted, signed push ({len(pushes)})")
c, me = T.call(U, "/api/me"); T.ok("AAPL" not in (me["data"].get("targets") or {}), "fired price target switched off")
out2 = subprocess.run(["php", "/tmp/e2e/api/cron.php", "alerts"], env={**os.environ, "KEEL_CONFIG": "/tmp/keelpriv/config.php", "KEEL_SITE_DIR": "/tmp/e2e"}, capture_output=True, text=True)
T.ok(len([x for x in T.mails()[n0:] if x["to"] == "pro@example.com"]) == 1, "nothing sent twice")
c, j = T.call(U, "/api/alerts"); al = j.get("alerts") or []
T.ok(c == 200 and any(x["t"] == "AAPL" and "above your" in x["line"] for x in al) and len(al) == len({(x["t"], x["line"]) for x in al}), f"alert history lists what was sent, once ({len(al)})")
n1 = len(T.mails())
subprocess.run(["php", "/tmp/e2e/api/cron.php", "digest"], env={**os.environ, "KEEL_CONFIG": "/tmp/keelpriv/config.php", "KEEL_SITE_DIR": "/tmp/e2e"}, capture_output=True, text=True)
d = [x for x in T.mails()[n1:] if x["to"] == "pro@example.com"]
T.ok(d and "YOUR PORTFOLIO" in d[0]["text"] and "Weighted Keel Score" in d[0]["text"], "Monday email reports on the saved portfolio")
print(f"\n{len(T.FAILS)} failures"); sys.exit(1 if T.FAILS else 0)
