"""Tests for recentpx.py: which prices count, split handling, and the results against the S&P 500.  python3 tools/prices_test.py"""
import json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import recentpx as P
FAILS = []
def ok(c, m): print(("ok   " if c else "FAIL ") + m); c or FAILS.append(m)
near = lambda a, b: a is not None and abs(a - b) < 1e-6

close = P.hours("2026-12-23")[1]
row = lambda last, ago, bid=0, ask=0: {"last": last, "last_ts": close - ago, "bid": bid, "ask": ask}
ok(P.usable(row("10.004", 30), close) == 10.0, "a sale in the last minute counts")
ok(P.usable(row("0.12345", 30), close) == .1235 or P.usable(row("0.12345", 30), close) == .1234, "prices under $1 keep four decimals")
ok(P.usable(row("10", 7200), close) is None, "an old sale with no quote doesn't count")
ok(P.usable(row("10", 7200, 9.95, 10.05), close) == 10, "an old sale the closing quote confirms counts")
ok(P.usable(row("10", 7200, 11, 11.1), close) is None, "an old sale away from the closing quote doesn't count")
ok(P.usable(row("0", 0, 9, 10), close) is None, "no sale, no price")
ok(P.hours("2026-12-24")[1] - P.hours("2026-12-24")[0] == 3.5 * 3600 and P.hours("2026-12-23")[1] - P.hours("2026-12-23")[0] == 6.5 * 3600, "Christmas Eve closes at 1pm")
ok(P.hours("2026-07-01")[0] % 86400 == 13.5 * 3600 and P.hours("2026-12-23")[0] % 86400 == 14.5 * 3600, "summer and winter time")
ok("BRK.B" in P.spellings("BRK-B") and "AHL-D" in P.spellings("AHL-PD"), "class shares and preferreds are found")
try: P.parse("sym,last,last_ts,any,any_ts,bid,ask,quote_ts,volume,trades\nSPY,1,%d,1,1,1,1,1,1,1\n" % close, "2026-12-23", ["SPY", "A", "B", "C"]); ok(False, "a thin file is refused")
except ValueError: ok(True, "a thin file is refused")

ok(near(P.ratio(100, 50.5), 1.01), "a 2-for-1 split is taken out"); ok(near(P.ratio(1, 10.1), 1.01), "a 1-for-10 reverse split is taken out")
ok(near(P.ratio(100, 45), .45), "a real 55% fall is kept"); ok(near(P.ratio(10, 17.8), 1.78), "a real 78% rise is kept"); ok(near(P.ratio(100, 65), .65), "a 35% fall is never called a split")
ok(near(P.chain([10, None, 12], 0, 2), 1.2) and near(P.chain([10, None, 12], 0, 1), 1.0), "a day without a trade keeps the last price, then catches up")
ok(P.chain([None, 5, 6], 0, 1) is None, "no return without a starting price")

H = {"dates": [], "c": {}}
P.add(H, "2026-12-22", {"A": 2, "SPY": 1}); P.add(H, "2026-12-18", {"A": 1, "B": 9, "SPY": 1}); P.add(H, "2026-12-22", {"A": 99})
ok(H == {"dates": ["2026-12-18", "2026-12-22"], "c": {"A": [1, 2], "SPY": [1, 1], "B": [9, None]}}, "days are stored in order, once")

with tempfile.TemporaryDirectory() as d:
    def rec(day, rows): json.dump({"date": day, "rows": [[t, {"Flagship": 19, "Rough": -15}[r], "Choppy", "", None] for t, r in rows] + [[f"X{i}", i % 9, "Fair", "", None] for i in range(60)]}, open(os.path.join(d, day + ".json"), "w"))
    H = {"dates": ["2027-01-04", "2027-01-05", "2027-01-06"], "c": {"UP": [10, 11, 12.1], "DN": [10, 9, 9], "GONE": [10, None, None], "SPY": [100, 101, 102.01]}}
    rec("2027-01-05", [("UP", "Flagship"), ("DN", "Rough"), ("GONE", "Rough")])
    X = P.results(H, d); g = {k: i + 1 for i, k in enumerate(X["groups"])}; L = X["series"][-1]
    ok(X["start"] == "2027-01-05" and len(X["series"]) == 2, "measuring starts at the close of the day a list was published, never before")
    ok(near(L[g["Flagship"]], 10) and near(L[g["top"]], 10) and near(L[g["spy"]], 1), "returns against the S&P 500")
    ok(near(L[g["Rough"]], 0) and X["n"]["Rough"] == 2 and near(L[g["Choppy"]], 0), "a stock that stops trading stays in its list at its last price")
    rec("2027-01-04", [("DN", "Flagship"), ("UP", "Rough")])
    X = P.results(H, d); L = X["series"]
    ok(near(L[1][g["Flagship"]], -10) and near(L[2][g["Flagship"]], round((.9 * 1.1 - 1) * 100, 3)), "each list is replaced by the next day's, and losses count")
    rec("2027-01-06", [("UP", "Rough")]); ok(P.results(H, d)["series"] == L, "a list published today changes nothing in the past")
    ok(P.results({"dates": [], "c": {}}, d)["series"] == [], "no prices, no results")
G = P.rate([[f"T{i:03}", i, "", "", None] for i in range(1000)])
ok([len(G[k]) for k in P.GROUPS] == [20, 80, 250, 300, 200, 150], "ratings from frozen scores follow the published shares")
R = P.recent({"dates": ["2027-01-04", "2027-01-05"], "c": {"A": [10, 11], "S": [100, 50]}}, {"v": {"A": [10, "2026-12-01", None, None, None, 1000], "S": [100, "2026-12-01", None, None, None, 1000], "Z": [100, "2026-12-01", None, None, None, 9]}},
             {"c": {"A": {"2026-12-05": 8.8}}})
ok(R["v"]["A"] == [11, "2027-01-05", 10.0, None, 25.0, None, None, 1100], "price, moves and market value"); ok(R["v"]["S"][2] == 0, "a split isn't shown as a 50% fall")
Q = P.recent({"dates": ["2027-01-04", "2027-01-06"], "c": {"A": [10, 11]}}, {"v": {}})
ok(Q["v"]["A"][2] is None, "a 1-day move is never measured across a missing day")
ok("agree to the IEX Historical Data Terms of Use" in R["credit"] and R["terms"].startswith("https://www.iex.io/"), "the credit the source requires travels with the prices")
print("FAILS:", len(FAILS)); sys.exit(1 if FAILS else 0)
