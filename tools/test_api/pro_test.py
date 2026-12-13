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
c, j = ns["call"](A, "/api/pro?t=NVDA"); ok(c == 200 and j.get("checks") and j.get("flags") and "flags" in j["flags"], f"Pro gets checks and flags ({c})")
c, j = ns["call"](A, "/api/pro?t=LUMN"); ok(c == 200 and not ({"hy", "hyDate", "hyPd"} & set(j.get("creditMarket") or {})) and "vs" not in (j.get("credit") or {}), f"no junk-bond spread figures (ICE data) ({c})")
c, j = ns["call"](A, "/api/pro?t=XOM"); ok(c == 200 and j.get("checks") is not None, f"Pro detail works without price-based lenses ({c})")
c, j = ns["call"](A, "/api/pro?t=AAPL"); ok(c == 200 and "surprises" not in j and not ({"cons", "est0", "hi", "lo", "dis", "react", "drift"} & set(j.get("surprise") or {})), f"no analyst estimates (Nasdaq data) ({c})")
c, j = ns["call"](A, "/api/risk"); ok(c == 200 and (j.get("rec") or {}).get("curve") and (j.get("series") or {}).get("curve"), f"Pro gets the Market Risk records and history ({c})")
c, j = ns["call"](A, "/api/dealscreens"); ok(c == 200 and j.get("lbo") and j.get("cheap") and (j.get("assume") or {}).get("rate"), f"Pro gets the buyout and cheap-vs-peers screens ({c})")
c, j = ns["call"](A, "/api/pro?t=KO"); ok(c == 200 and ((j.get("deal") or {}).get("comps") or {}).get("peers") and (j.get("dealModel") or {}).get("premium"), f"Pro gets the Deal Lens ({c})")
c, j = ns["call"](A, "/api/pro?t=AAPL"); ok(c == 200 and (j.get("surprise") or {}).get("sue") is not None and (j.get("credit") or {}).get("dd") is not None and (j.get("lens") or {}).get("g") is not None and (j.get("forecast") or {}).get("f1") is not None and (j.get("forecastModel") or {}).get("check"), f"Pro gets Earnings Surprise, Earnings Outlook, Credit Mirror and Price Promise from free data ({c})")
c, j = ns["call"](A, "/api/fingerprints?t=XOM,KBH,NOPE"); ok(c == 200, f"portfolio fingerprints answer, empty without prices ({c})")
_, B = ns["client"](); c, j = ns["call"](B, "/api/pro?t=NVDA"); ok(c == 401, f"signed out is refused ({c})")
c, j = ns["call"](B, "/api/fingerprints?t=XOM"); ok(c == 401, f"signed out is refused ({c})")
print(f"{len(fails)} failures"); sys.exit(1 if fails else 0)
