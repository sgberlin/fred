# Pro detail API: GET /api/pro?t=TICKER answers Pro accounts only, with each check's next step and the red-flag tests.
# Needs the local API with DOCROOT pointing at a built site that has prox.json and redflags.json.
import json, os, sys
sys.path.insert(0, os.path.dirname(__file__))
src = open(os.path.join(os.path.dirname(__file__), "apitest.py")).read()
ns = {}; exec(src[:src.index("\n\n", src.index("def webhook"))], ns)
fails = []
def ok(c, m):
    print(("ok   " if c else "FAIL ") + m)
    if not c: fails.append(m)
_, A = ns["client"](); ns["signin"](A, "free-pro-test@example.com")
c, j = ns["call"](A, "/api/pro?t=NVDA"); ok(c == 403, f"a free account is refused ({c})")
c, j = ns["call"](A, "/api/trial", {}); ok(c == 200, "Pro trial started")
c, j = ns["call"](A, "/api/pro?t=NVDA"); ok(c == 200 and j.get("checks") and j.get("flags") and "flags" in j["flags"] and j.get("lens") and "g" in j["lens"], f"Pro gets checks, flags and lenses ({c})")
c, j = ns["call"](A, "/api/pro?t=LUMN"); ok(c == 200 and j.get("credit") and j["credit"].get("dd") is not None and "vs" not in j["credit"] and "creditMarket" not in j, f"Pro gets the Credit Mirror, without junk-bond spread figures ({c})")
c, j = ns["call"](A, "/api/pro?t=XOM"); ok(c == 200 and len(j.get("fingerprint") or []) == 6 and (j.get("fpMarket") or {}).get("avg") and j.get("cycle"), f"Pro gets the Macro Fingerprint and Cycle Compass ({c})")
c, j = ns["call"](A, "/api/pro?t=AAPL"); ok(c == 200 and not ({"surprise", "surprises"} & set(j)), f"no analyst estimates or surprises (Nasdaq data) ({c})")
c, j = ns["call"](A, "/api/fingerprints?t=XOM,KBH,NOPE"); ok(c == 200 and set(j.get("v") or {}) == {"XOM", "KBH"}, f"Pro gets a portfolio's fingerprints in one lookup ({c})")
_, B = ns["client"](); c, j = ns["call"](B, "/api/pro?t=NVDA"); ok(c == 401, f"signed out is refused ({c})")
c, j = ns["call"](B, "/api/fingerprints?t=XOM"); ok(c == 401, f"signed out is refused ({c})")
print(f"{len(fails)} failures"); sys.exit(1 if fails else 0)
