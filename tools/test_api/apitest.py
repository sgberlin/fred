import json, hashlib, hmac, time, re, urllib.request, urllib.error, http.cookiejar, sys
B = "http://127.0.0.1:8791"; LOG = "/tmp/keelpriv/mail.log"
ok = lambda c, m: print(("PASS " if c else "FAIL ") + m) or (c or FAILS.append(m))
FAILS = []
class NoRedir(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k): return None
def client():
    cj = http.cookiejar.CookieJar()
    return cj, urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj), NoRedir())
def call(op, path, body=None, headers=None, method=None, raw=False):
    h = {"X-Keel": "1", "Origin": B}; h.update(headers or {})
    data = None
    if body is not None:
        if isinstance(body, (bytes, str)): data = body if isinstance(body, bytes) else body.encode()
        else: data = json.dumps(body).encode(); h["Content-Type"] = "application/json"
    req = urllib.request.Request(B + path, data=data, headers={k: v for k, v in h.items() if v is not None}, method=method)
    try: r = op.open(req); code, txt, hd = r.status, r.read().decode(), r.headers
    except urllib.error.HTTPError as e: code, txt, hd = e.code, e.read().decode(), e.headers
    if raw: return code, txt, hd
    try: return code, json.loads(txt)
    except Exception: return code, txt
def solve(ch, bits):
    n = 0
    while int(hashlib.sha256(f"{ch}:{n}".encode()).hexdigest()[:8], 16) >= 2 ** (32 - bits): n += 1
    return n
def proof(op):
    c, j = call(op, "/api/challenge"); time.sleep(1.1)
    return {"ts": j["ts"], "ch": j["ch"], "sig": j["sig"], "nonce": solve(j["ch"], j["bits"])}
def mails(): 
    try: return [json.loads(l) for l in open(LOG)]
    except FileNotFoundError: return []
def signin(op, email, **extra):
    n0 = len(mails())
    c, j = call(op, "/api/signup", dict(email=email, website="", **extra, **proof(op)))
    m = mails()[n0:]
    tok = re.search(r"verify\?t=([\w-]+)", m[-1]["text"]).group(1) if m else None
    c2, txt, hd = call(op, "/api/verify", f"t={tok}", headers={"Content-Type": "application/x-www-form-urlencoded", "X-Keel": None}, raw=True)
    return c, j, m, c2, hd
def webhook(op, ev, secret="whsec_test"):
    p = json.dumps(ev); t = int(time.time())
    sig = hmac.new(secret.encode(), f"{t}.{p}".encode(), hashlib.sha256).hexdigest()
    return call(op, "/api/stripe", p, headers={"Stripe-Signature": f"t={t},v1={sig}", "X-Keel": None, "Origin": None, "Content-Type": "application/json"})

A_cj, A = client()
c, j, m, c2, hd = signin(A, "alice@example.com", plan="pro", bill="year")
ok(c == 200 and j.get("ok"), f"signup accepted {c} {j}")
ok(len(m) == 1 and re.search(r"code: \d{6}$", m[0]["subject"]) and "Lordan Labs" in m[0]["text"], "email has the 6-digit code and postal address")
ok(c2 == 303 and "welcome=1" in hd.get("Location", ""), f"verify redirects to welcome {c2} {hd.get('Location')}")
ok(any(ck.name == "keel" for ck in A_cj), "session cookie set")
ok("HttpOnly" in (hd.get("Set-Cookie") or "") and "SameSite=Lax" in (hd.get("Set-Cookie") or ""), "cookie is HttpOnly and SameSite=Lax")
c, me = call(A, "/api/me")
ok(me.get("signedIn") and me["plan"] == "pro" and me["proUntil"], f"signed in with 14-day Pro trial {me.get('plan')}")
code, txt, hd = call(A, "/api/verify?t=abc", raw=True)
ok(code == 200 and "nonce-" in (hd.get("Content-Security-Policy") or "") and "form" in txt, "GET verify shows a confirm page, doesn't sign in")
# replay of a used link
c, j, m, c2, hd = None, None, None, None, None
_, B2 = client()
c, txt, hd = call(B2, "/api/verify", "t=" + "x" * 43, headers={"Content-Type": "application/x-www-form-urlencoded", "X-Keel": None}, raw=True)
ok(c == 303 and "err=link" in hd.get("Location", ""), "bad link goes to the error banner")

# spam protection
_, X = client()
pr = proof(X)
c, j = call(X, "/api/signup", dict(email="bob@example.com", website="", **pr)); ok(c == 200, "first use of a challenge works")
c, j = call(X, "/api/signup", dict(email="bob2@example.com", website="", **pr)); ok(c == 400 and j.get("code") == "replay", f"challenge can't be reused {j}")
n0 = len(mails()); c, j = call(X, "/api/signup", dict(email="carl@example.com", website="http://spam", **proof(X)))
ok(c == 200 and len(mails()) == n0, "honeypot: polite answer, no email")
pr = proof(X); pr["nonce"] = 0 if pr["nonce"] else 1
c, j = call(X, "/api/signup", dict(email="dan@example.com", website="", **pr)); ok(c == 400 and j.get("code") in ("pow", "proof"), f"wrong proof of work rejected {j.get('code')}")
c, ch = call(X, "/api/challenge"); c, j = call(X, "/api/signup", dict(email="eve@example.com", website="", ts=ch["ts"], ch=ch["ch"], sig=ch["sig"], nonce=solve(ch["ch"], ch["bits"])))
ok(c == 429 and j.get("code") == "fast", f"instant submissions rejected {j.get('code')}")
pr = proof(X); pr["sig"] = "0" * 64; c, j = call(X, "/api/signup", dict(email="f@example.com", website="", **pr)); ok(c == 400, "forged signature rejected")
c, j = call(X, "/api/signup", dict(email="g@example.com", website="", **proof(X)), headers={"X-Keel": None}); ok(c == 403, "missing X-Keel header rejected")
c, j = call(X, "/api/signup", dict(email="g@example.com", website="", **proof(X)), headers={"Origin": "https://evil.example"}); ok(c == 403, "other origin rejected")
c, j = call(X, "/api/signup", dict(email="not-an-email", website="", **proof(X))); ok(c == 400 and j.get("code") == "email", "bad email rejected")
res = [call(X, "/api/signup", dict(email="flood@example.com", website="", **proof(X)))[0] for _ in range(4)]
ok(res[:3] == [200, 200, 200] and res[3] == 429, f"per-email limit (3 per 15 min) {res}")

# account features
c, j = call(A, "/api/sync", {"data": {"watch": ["AAPL", "MSFT", "bad ticker!", "NVDA"], "paper": {"cash": 1000}, "screens": [{"n": "Cheap tech", "q": "?sec=Technology#rankings"}]}})
ok(c == 200, "sync saved"); c, me = call(A, "/api/me"); ok(me["data"]["watch"] == ["AAPL", "MSFT", "NVDA"], f"sync cleaned bad tickers {me['data']['watch']}")
c, me = call(A, "/api/prefs", {"news": True, "digest": False}); ok(me["prefs"] == {"digest": False, "alerts": True, "news": True}, "prefs saved")
c, j = call(A, "/api/trial", {}); ok(c == 400 and j.get("code") == "trial", "second trial refused")
c, j = call(A, "/api/checkout", {"bill": "year"}); ok(c == 200 and j["url"].startswith("https://checkout.stripe.com"), "checkout session created")
log = open("/tmp/stripemock/log").read()
ok("trial_end" in log and "price_f" in log and "client_reference_id" in log and "customer_email" in log, "checkout carries trial end, founding yearly price, user id")
ok("consent_collection" in log and "renews+automatically+every+year+at+%2479" in log and "terms_of_service_acceptance" in log, "checkout shows the renewal terms and asks for agreement")
c, j = call(A, "/api/portal", {}); ok(c == 400 and j.get("code") == "nocustomer", "portal needs a customer first")
# Stripe webhooks
c, j = webhook(A, {"id": "evt_1", "type": "checkout.session.completed", "data": {"object": {"customer": "cus_1", "subscription": "sub_1", "client_reference_id": "1"}}})
ok(c == 200, f"webhook accepted {j}")
c, me = call(A, "/api/me"); ok(me["paid"] and me["status"] == "active" and me["interval"] == "year", f"subscription recorded {me['status']} {me['interval']}")
ack = [x for x in mails() if x["subject"] == "Your Keel Pro subscription"]
ok(len(ack) == 1 and "$79 a year" in ack[0]["text"] and "renews automatically" in ack[0]["text"] and "Manage billing" in ack[0]["text"] and me.get("amount") == 79, f"confirmation email with price, renewal and how to cancel {len(ack)} {me.get('amount')}")
c, j = webhook(A, {"id": "evt_1", "type": "checkout.session.completed", "data": {"object": {}}}); ok(j.get("dup"), "duplicate event ignored")
c, j = webhook(A, {"id": "evt_2", "type": "x"}, secret="whsec_wrong"); ok(c == 400, "bad webhook signature rejected")
c, j = call(A, "/api/portal", {}); ok(c == 200 and "billing.stripe.com" in j["url"], "billing portal opens")
c, j = call(A, "/api/checkout", {"bill": "year"}); ok(c == 400 and j.get("code") == "dup", "can't buy Pro twice")
# referral
code = me["refCode"]
B_cj, Bo = client()
c, j, m, c2, hd = signin(Bo, "ben@example.com", ref=code)
c, meb = call(Bo, "/api/me"); ok(meb["plan"] == "pro" and meb["proUntil"] and meb["proUntil"] - time.time() > 29 * 86400, "invited friend gets a month of Pro")
c, mea = call(A, "/api/me"); ok(mea["invited"] == 1 and mea["rewarded"] == 0, "inviter sees one invite")
import json as _json, os as _os
_os.makedirs("/tmp/stripemock", exist_ok=True)
_subb = {"id": "sub_b", "customer": "cus_b", "status": "active", "current_period_end": int(time.time()) + 30 * 86400, "items": {"data": [{"price": {"recurring": {"interval": "month"}}}]}, "metadata": {"user": str(meb and 2)}}
open("/tmp/stripemock/sub_sub_b.json", "w").write(_json.dumps(_subb))
c, j = webhook(Bo, {"id": "evt_3", "type": "customer.subscription.created", "data": {"object": {"id": "sub_b", "customer": "cus_b", "status": "active", "current_period_end": int(time.time()) + 30 * 86400, "items": {"data": [{"price": {"recurring": {"interval": "month"}}}]}, "metadata": {"user": str(meb and 2)}}}})
c, j = webhook(Bo, {"id": "evt_4", "type": "invoice.paid", "data": {"object": {"customer": "cus_b", "amount_paid": 900}}})
c, mea = call(A, "/api/me"); ok(mea["rewarded"] == 1, "inviter rewarded when friend pays")
ok("balance_transactions" in open("/tmp/stripemock/log").read(), "reward credited on the inviter's Stripe balance")
ok(any("earned a month" in x["subject"] for x in mails()), "inviter told by email")
c, j = webhook(Bo, {"id": "evt_5", "type": "invoice.paid", "data": {"object": {"customer": "cus_b", "amount_paid": 900}}})
# Stripe may deliver "created" (status incomplete) after "updated" (active): Keel re-reads the subscription, so it stays Pro
c, j = webhook(Bo, {"id": "evt_6", "type": "customer.subscription.created", "data": {"object": dict(_subb, status="incomplete")}})
c, meo = call(Bo, "/api/me"); ok(meo.get("plan") == "pro" and meo.get("status") == "active", "out-of-order created event doesn't undo Pro")
c, mea = call(A, "/api/me"); ok(mea["rewarded"] == 1, "reward paid only once")
# unsubscribe
import hashlib as hl
sig = hmac.new(("ab12" * 16).encode(), b"unsub|2|alerts", hl.sha256).hexdigest()[:32]
c, txt, hd = call(Bo, f"/api/unsubscribe?u=2&k=alerts&s={sig}", raw=True, headers={"X-Keel": None})
c, meb = call(Bo, "/api/me"); ok(meb["prefs"]["alerts"] is False and "unsubscribed" in txt, "one-click unsubscribe works")
c, txt, hd = call(Bo, f"/api/unsubscribe?u=1&k=alerts&s={sig}", raw=True); ok("didn" in txt, "unsubscribe link can't be forged for another user")
# export and delete
c, j = call(A, "/api/export"); ok(c == 200 and j["account"]["email"] == "alice@example.com" and "id" not in j["account"], "data export")
c, j = call(A, "/api/delete", {"confirm": "wrong@example.com"}); ok(c == 400, "delete needs the email typed")
c, j = call(A, "/api/delete", {"confirm": "alice@example.com"}); ok(c == 200, "account deleted")
ok("DELETE /v1/subscriptions/sub_1" in open("/tmp/stripemock/log").read(), "subscription cancelled at Stripe on delete")
c, me = call(A, "/api/me"); ok(me.get("signedIn") is False, "signed out after delete")
c, j = call(A, "/api/lib.php"); ok(c in (403, 404), "helper files not reachable")   # 404 from the test router, 403 from Apache/LiteSpeed
c, j = call(X, "/api/contact", dict(email="reader@example.com", name="Reader", topic="data", message="AAPL margin looks wrong to me.", website="", **proof(X)))
ok(c == 200 and mails()[-1]["headers"].get("Reply-To") == "reader@example.com", "contact form delivers with reply-to")
if __name__ == "__main__" or True:
    print("\n%d failures" % len(FAILS))
    if __name__ == "__main__": sys.exit(1 if FAILS else 0)
