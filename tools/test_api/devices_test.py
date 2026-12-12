# Signed-in devices: up to 5 per account (a sixth sign-in signs out the one unused longest), a "New sign-in" email when
# another device is already signed in, the devices list with sign-out, the "sign out everywhere" link, and the hourly
# limit on Pro detail lookups. Needs the local API (router.php) and stripe mock running, with tools/test_api/config.example.php.
import json, os, re, sqlite3, sys, urllib.request
sys.path.insert(0, os.path.dirname(__file__))
src = open(os.path.join(os.path.dirname(__file__), "apitest.py")).read()
ns = {}; exec(src[:src.index("\n\n", src.index("def webhook"))], ns)
fails = []
def ok(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c: fails.append(m)
DB = "/tmp/keelpriv/keel.sqlite"
def clear_limits():
    if not os.path.exists(DB): return
    with sqlite3.connect(DB) as c:
        try: c.execute("DELETE FROM rl")
        except sqlite3.OperationalError: pass
mails = ns["mails"]; call = ns["call"]
EMAIL = "devices-test@example.com"
clients = []
for i in range(6):
    clear_limits()
    _, op = ns["client"]()
    n0 = len(mails())
    ns["signin"](op, EMAIL)
    clients.append(op)
    new = [m for m in mails()[n0:] if m["subject"] == "New sign-in to your Keel account"]
    if i == 0: ok(not new, "first device: no new-sign-in email")
    if i == 1: ok(len(new) == 1 and "sign out everywhere" in new[0]["text"].lower(), "second device: a new-sign-in email with a sign-out link")
c, me = call(clients[0], "/api/me"); ok(not me.get("signedIn"), "a sixth sign-in signed out the oldest device")
c, me = call(clients[1], "/api/me"); ok(me.get("signedIn"), "the second device is still signed in")
c, j = call(clients[5], "/api/devices"); ok(c == 200 and len(j["devices"]) == 5 and j["max"] == 5 and sum(d["current"] for d in j["devices"]) == 1, f"devices list shows 5, one marked current ({len(j.get('devices', []))})")
one = [d for d in j["devices"] if not d["current"]][0]
c, r = call(clients[5], "/api/devices", {"id": one["id"]}); ok(c == 200 and r["signedOut"] == 1, "sign out one device")
c, j = call(clients[5], "/api/devices"); ok(len(j["devices"]) == 4, "4 devices left")
# Pro detail limit (25 an hour in the test config)
clear_limits()
c, j = call(clients[5], "/api/trial", {}); ok(c == 200, "trial started for the Pro limit check")
codes = [call(clients[5], "/api/pro?t=NVDA")[0] for _ in range(26)]
ok(codes[:25].count(429) == 0 and codes[25] == 429, f"Pro detail: 25 an hour, then 429 ({codes[-3:]})")
# sign out all the others
c, r = call(clients[5], "/api/devices", {"id": "others"}); ok(c == 200 and r["signedOut"] == 3, f"sign out all other devices ({r})")
c, me = call(clients[2], "/api/me"); ok(not me.get("signedIn"), "another device is signed out")
c, me = call(clients[5], "/api/me"); ok(me.get("signedIn"), "this device stays signed in")
# the link from the email: GET shows a button only; a POST signs every device out; a forged link does nothing
link = [m for m in mails() if m["subject"] == "New sign-in to your Keel account"][-1]["text"]
url = re.search(r"(http://127\.0\.0\.1:8791/api/signout-all\?\S+)", link).group(1)
g = urllib.request.urlopen(url).read().decode()
ok("<form method=\"post\"" in g, "the email link opens a page with a button (mail scanners can't sign anyone out)")
c, me = call(clients[5], "/api/me"); ok(me.get("signedIn"), "opening the link alone signs nobody out")
bad = re.sub(r"s=[0-9a-f]+", "s=" + "0" * 32, url)
b = urllib.request.urlopen(urllib.request.Request(bad, data=b"", method="POST")).read().decode()
ok("expired or isn't valid" in b, "a forged link is refused")
p = urllib.request.urlopen(urllib.request.Request(url, data=b"", method="POST")).read().decode()
ok("every device is signed out" in p, "the button signs every device out")
c, me = call(clients[5], "/api/me"); ok(not me.get("signedIn"), "and this device is signed out too")
print(f"{len(fails)} failures"); sys.exit(1 if fails else 0)
