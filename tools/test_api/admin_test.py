# The owner's members page: /api/admin answers only for an admin account (config 'admins' or the built-in owner fingerprint).
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
src = open(os.path.join(os.path.dirname(__file__), "apitest.py")).read(); ns = {}; exec(src[:src.index("\n\n", src.index("def webhook"))], ns)
fails = []
def ok(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c: fails.append(m)
call = ns["call"]
_, anon = ns["client"](); c, j = call(anon, "/api/admin"); ok(c == 401, f"signed out: 401 ({c})")
_, joe = ns["client"](); ns["signin"](joe, "joe@example.com"); c, j = call(joe, "/api/admin"); ok(c == 403, f"an ordinary member: 403 ({c})")
_, boss = ns["client"](); ns["signin"](boss, "owner@example.com"); c, j = call(boss, "/api/admin")
ok(c == 200 and j["summary"]["total"] >= 2 and any(u["email"] == "joe@example.com" for u in j["users"]), f"owner: 200 with every account ({c}, {j.get('summary', {}).get('total')})")
u = next(u for u in j["users"] if u["email"] == "joe@example.com")
ok(u["kind"] == "free" and u["joined"] > 0 and "stripe" in u and "data" not in u, "each row: plan, dates and counts only (no stored watchlist contents)")
print(f"{len(fails)} failures"); sys.exit(1 if fails else 0)
