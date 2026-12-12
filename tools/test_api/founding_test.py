# Founding price: first-time members get price_founding on yearly checkout; anyone who has had a subscription,
# even one since cancelled, gets the regular yearly price. Needs the test servers and a config with
# 'price_founding' => 'price_f' under stripe (see config.example.php).
import json, os, time
exec(open(os.path.join(os.path.dirname(__file__), "apitest.py")).read().split("A_cj, A = client()")[0])
LOG2 = "/tmp/stripemock/log"
def last_price():
    l = [x for x in open(LOG2, errors="replace") if x.startswith("POST /v1/checkout/sessions")][-1]
    return "price_f" if "price_f" in l else "price_y" if "price_y" in l else "price_m" if "price_m" in l else "?"
def sub(uid, sid, status):
    o = {"id": sid, "customer": f"cus_{uid}", "status": status, "current_period_end": int(time.time()) + 365 * 86400,
         "cancel_at_period_end": False, "items": {"data": [{"price": {"recurring": {"interval": "year"}}}]}, "metadata": {"user": str(uid)}}
    json.dump(o, open(f"/tmp/stripemock/sub_{sid}.json", "w")); return o

_, F = client(); signin(F, "founder@example.com")
c, me = call(F, "/api/me"); uid = None
ok(me["prices"]["founding"] == 79, f"first-time member is offered the founding price {me['prices']}")
call(F, "/api/checkout", {"bill": "year"}); ok(last_price() == "price_f", "first yearly checkout uses the founding price")
call(F, "/api/checkout", {"bill": "month"}); ok(last_price() == "price_m", "monthly checkout uses the monthly price")
# find this user's id from the checkout log
l = [x for x in open(LOG2, errors="replace") if x.startswith("POST /v1/checkout/sessions")][-1]
import re, urllib.parse; uid = int(re.search(r"client_reference_id=(\d+)", l).group(1))
c, j = webhook(F, {"id": f"evt_f{uid}a", "type": "customer.subscription.created", "data": {"object": sub(uid, f"sub_f{uid}", "active")}})
c, me = call(F, "/api/me"); ok(me["paid"] and me["prices"]["founding"] is None, "a subscriber is not offered the founding price again")
c, j = webhook(F, {"id": f"evt_f{uid}b", "type": "customer.subscription.deleted", "data": {"object": sub(uid, f"sub_f{uid}", "canceled")}})
c, me = call(F, "/api/me"); ok(not me["paid"], f"cancelled {me.get('status')}")
ok(me["prices"]["founding"] is None, "after cancelling, the founding price is not offered")
c, j = call(F, "/api/checkout", {"bill": "year"}); ok(c == 200 and last_price() == "price_y", "resubscribing yearly uses the regular price")
_, N = client(); signin(N, "newcomer@example.com")
c, me = call(N, "/api/me"); ok(me["prices"]["founding"] == 79, "another new member still gets the founding offer")
# the offer's end date follows from the day Pro opened (recorded automatically), 90 days on
import datetime
c, st = call(N, "/api/status"); f = st.get("founding") or {}
t = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=-5))).date()
ok(f.get("open") and f.get("until") == str(t + datetime.timedelta(days=90)), f"status shows the offer open until opening day + 90 {f}")
# after the last day: config override to yesterday stands in for day 91
cfgp = "/tmp/keelpriv/config.php"; src = open(cfgp).read()
open(cfgp, "w").write(src.replace("'pro_open' => true,", "'pro_open' => true, 'founding_until' => '" + str(t - datetime.timedelta(days=1)) + "',"))
time.sleep(3)   # PHP may cache the config file for a couple of seconds
try:
    c, st = call(N, "/api/status"); ok(st["founding"]["open"] is False, "after the last day the offer is closed")
    c, me = call(N, "/api/me"); ok(me["prices"]["founding"] is None, "and new members see the regular yearly price")
    call(N, "/api/checkout", {"bill": "year"}); ok(last_price() == "price_y", "and yearly checkout charges the regular price")
finally:
    open(cfgp, "w").write(src); time.sleep(3)
print("FAILS:", len(FAILS)); sys.exit(1 if FAILS else 0)
