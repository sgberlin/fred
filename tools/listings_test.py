"""Tests for what search results show: company names, descriptions and sitemap dates.  python3.12+ tools/listings_test.py"""
import json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tidynames as N
FAILS = []
def ok(c, m): print(("ok   " if c else "FAIL ") + m); c or FAILS.append(m)
for a, b in {"Bank Of America Corp. /de/": "Bank of America Corp.", "Wells Fargo & Company/mn": "Wells Fargo & Company", "Costco Wholesale Corp. /new": "Costco Wholesale Corp.", "US Bancorp \\de\\": "US Bancorp",
             "Vertex Pharmaceuticals Inc. / Ma": "Vertex Pharmaceuticals Inc.", "Southern Copper Corp./": "Southern Copper Corp.", "Imperial Petroleum Inc./Marshall Islands": "Imperial Petroleum Inc.", "Acuity Inc. (de)": "Acuity Inc.",
             "NEWMONT Corp /DE/": "Newmont Corp", "PROCTER & GAMBLE Co": "Procter & Gamble Co", "Ppg Industries Inc.": "PPG Industries Inc.", "Mckesson Corp.": "McKesson Corp.", "Coca Cola Co.": "Coca-Cola Co.",
             "Horton D R Inc. /de/": "D.R. Horton Inc.", "W.w. Grainger, Inc.": "W.W. Grainger, Inc.", "Grupo Televisa, S.a.b.": "Grupo Televisa, S.A.B.", "PHAOS TECHNOLOGY HOLDINGS (CAYMAN) Ltd": "Phaos Technology Holdings (Cayman) Ltd"}.items():
    ok(N.tidy(a) == b, f"{a} -> {N.tidy(a)}")
for n in ("Anheuser-Busch InBev SA/NV", "Genmab A/S", "Quad/Graphics, Inc.", "20/20 Biolabs, Inc.", "M/I Homes, Inc.", "GRAIL, Inc.", "STERIS plc", "e.l.f. Beauty, Inc.", "AT&T Inc.", "Box Inc.", "Dave Inc.", "HUTCHMED (China) Ltd"):
    ok(N.tidy(n) == n, f"{n} is left alone")
import pages as P
r = {"rating": "Rough", "score": -9, "rank": 3801, "f": [[-2, -.5, -.2], [2, 12.0], [3, 801.4], None, [-2, 7.0], [1, 9], [-2, 30.0]]}
d = P.stock_desc("ABC", "Abc", r, 4076)
ok(d.startswith("Abc (ABC) is rated Rough: Keel Score −9, 3,801st of 4,076 US stocks.") and len(d) <= 160 and "801%" not in d and "801.4" not in d and "n/a" not in d, d)
with tempfile.TemporaryDirectory() as t:
    P.SITE = t; row = lambda k, s, ra: {"t": k, "n": k, "s": "x", "score": s, "rating": ra, "f": [[1, 2]], "rank": 5}
    def pg(p, s): os.makedirs(os.path.join(t, p), exist_ok=True); open(os.path.join(t, p, "index.html"), "w").write(f"<main>{s}</main>")
    paths = ["/", "/lists/a/", "/lists/b/", "/record/", "/stocks/KO/", "/stocks/PEP/", "/compare/ko-vs-pep/", "/compare/pep-vs-kdp/"]
    pg("lists/a", "KO 1st, Dec 29, 2026 9:01 AM ET"); pg("lists/b", "KO, PEP"); pg("record", "2026-12-29")
    A = [row("KO", 11, "Steady"), row("PEP", 9, "Sound"), row("KDP", 5, "Sound")]
    one = P.lastmods("2026-12-29", A, paths); ok(set(one.values()) == {"2026-12-29"}, "first run: every page dated today")
    A[0].update(score=14, rating="Flagship"); A[1]["rank"] = 9
    pg("lists/a", "KO 2nd, Dec 30, 2026 8:12 AM ET"); pg("lists/b", "PEP, KO"); pg("record", "2026-12-30")
    two = P.lastmods("2026-12-30", A, paths); ok({p for p, v in two.items() if v == "2026-12-30"} == {"/", "/lists/b/", "/record/", "/stocks/KO/", "/compare/ko-vs-pep/"}, "next day: only pages that really changed move; ranks and times don't count")
    ok(P.lastmods("2026-12-31", A, paths)["/stocks/KO/"] == "2026-12-30", "an unchanged page keeps its date")
print("FAILS:", len(FAILS)); sys.exit(1 if FAILS else 0)
