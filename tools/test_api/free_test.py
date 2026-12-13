# Free edition (KEEL_FREE in lib.php, Dec 13, 2026): every signed-in account gets every feature, and nothing can be bought.
# Run with a config that has 'keel_free' => true (Keel's free edition, off since Dec 13, 2026), e.g.:
#   sed "s/'keel_free' => false/'keel_free' => true/" tools/test_api/config.example.php > /tmp/keelpriv/config.php
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
src = open(os.path.join(os.path.dirname(__file__), "apitest.py")).read()
ns = {}; exec(src[:src.index("\n\n", src.index("def webhook"))], ns)
fails = []
def ok(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c: fails.append(m)
_, A = ns["client"](); ns["signin"](A, "free-edition@example.com")
c, j = ns["call"](A, "/api/me"); ok(c == 200 and j.get("plan") == "pro" and j.get("billing") is False, f"a free account has every feature and no billing ({c}, {j.get('plan')}, {j.get('billing')})")
c, j = ns["call"](A, "/api/pro?t=NVDA"); ok(c == 200 and j.get("checks") is not None, f"the detail API answers a free account ({c})")
c, j = ns["call"](A, "/api/checkout", {"bill": "year"}); ok(c == 503, f"checkout is closed ({c})")
c, j = ns["call"](A, "/api/trial", {}); ok(c == 503, f"no trial to start ({c})")
_, P = ns["client"](); c, j = ns["call"](P, "/api/status"); ok(c == 200 and not j.get("founding"), f"no founding offer ({c})")
print(f"\n{len(fails)} failures"); sys.exit(1 if fails else 0)
