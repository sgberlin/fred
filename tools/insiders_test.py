"""Tests for insiders.update: purchases and prices read from the same filings.  python3 tools/insiders_test.py"""
import datetime as dt, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import insiders as N
FAILS = []
def ok(c, m): print(("ok   " if c else "FAIL ") + m); c or FAILS.append(m)
N.time.sleep = lambda s: None
N.day_index = lambda day, ua: {("1", "a"), ("2", "b"), ("3", "c")}
N._get = lambda url, ua, **k: url[-1]
N.issuer = lambda txt: ({"a": "1", "b": "2", "c": "3"}[txt], "")
up = dt.date(2027, 1, 8); D = up.isoformat()   # a Friday
N.parse = lambda txt: [("Jane Doe", "CEO", 100, 12.5, D, "9")] if txt == "a" else []
N.trades = lambda txt, t, day: [(D, "P", 100, 12.5)] if txt != "c" else []
class Day(dt.date):
    @classmethod
    def today(cls): return cls(2027, 1, 9)
N.dt.date = Day
I, px = {"days": [], "buys": []}, {}
try: I = N.update(I, {"1": "AAA", "2": "BBB", "3": "CCC"}, "x", upto=up, max_days=2, log=lambda m: None, px=px); ok(True, "a day with a purchase, then more stocks and more days")
except Exception as e: ok(False, f"a day with a purchase, then more stocks and more days ({e!r})")
ok(any(b[:6] == ["AAA", D, "Jane Doe", "CEO", 100, 12.5] or tuple(b)[:6] == ("AAA", D, "Jane Doe", "CEO", 100, 12.5) for b in I["buys"]), "the purchase is kept with its price per share")
ok(set(px.get("c", {})) == {"AAA", "BBB"} and len(px.get("days", [])) == 2, "prices are kept for every stock and day")
print("FAILS:", len(FAILS)); sys.exit(1 if FAILS else 0)
