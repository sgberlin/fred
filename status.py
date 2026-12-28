"""
Keel data status: for each data source, when it was last updated, how often it should update, and whether it is
on time. Written to site/status.json on every build; /status shows it and the app warns when a core source is late.

Rules are by source and by the trading calendar (New York time, NYSE holidays): a source is "late" only when it is
past the time its next update was due, plus a margin. Nothing here changes data; it only reports.
"""
import datetime as dt, json, os, sys
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
# NYSE full-day closures
HOLIDAYS = {"2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03", "2026-05-25", "2026-06-19", "2026-07-03", "2026-09-07",
            "2026-11-26", "2026-12-25", "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31", "2027-06-18",
            "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24"}

def trading(d): return d.weekday() < 5 and d.isoformat() not in HOLIDAYS
def prev_trading(d, n=1):
    while n:
        d -= dt.timedelta(days=1)
        if trading(d): n -= 1
    return d
def last_session(now):
    """The most recent trading day whose close (4pm) has passed."""
    d = now.date()
    if trading(d) and now.hour >= 16: return d
    return prev_trading(d)
def market_open(now): return trading(now.date()) and (9, 30) <= (now.hour, now.minute) < (16, 0)

def _load(site, f):
    try:
        with open(os.path.join(site, f)) as fh: return json.load(fh)
    except Exception: return None
def _ts(s):
    if not s: return None
    try:
        t = dt.datetime.fromisoformat(s)
        return t if t.tzinfo else t.replace(tzinfo=NY)
    except ValueError:
        try: return dt.datetime.combine(dt.date.fromisoformat(s[:10]), dt.time(23, 59), NY)
        except ValueError: return None

def build(site, now=None):
    now = (now or dt.datetime.now(NY)).astimezone(NY)
    sess = last_session(now)
    S = _load(site, "scores.json") or {}
    rows = []
    def add(key, name, what, source, last, every, due):
        """due: the latest acceptable 'last' (datetime); None = no expectation."""
        t = _ts(last) if isinstance(last, str) else last
        rows.append({"k": key, "name": name, "what": what, "source": source, "last": t.isoformat() if t else None,
                     "every": every, "ok": bool(t and (due is None or t >= due))})

    # prices: only with a source free to republish (pricesrc.py); none since Dec 13, 2026, so no row
    if S.get("prices"):
        due = now - dt.timedelta(minutes=45) if market_open(now) else dt.datetime.combine(sess, dt.time(16, 0), NY)
        add("prices", "Stock prices", "Prices and daily changes behind every chart check", S.get("priceSource") or "", S.get("asOf"),
            "every 15 minutes in market hours", due)
    # company results from SEC filings: each trading morning (due by 10am)
    want = now.date() if trading(now.date()) and now.hour >= 10 else prev_trading(now.date())
    add("filings", "Company results", "Revenue, profits, cash flow and balance sheets from 10-K and 10-Q filings", "SEC EDGAR",
        S.get("fundamentalsAsOf"), "each trading morning", dt.datetime.combine(want, dt.time(0, 0), NY))
    # insider purchases: the previous session's Form 4 index, read the next morning (two sessions' margin)
    I = _load(site, "insiders.json") or {}
    last_day = (I.get("days") or [None])[-1]
    add("insiders", "Insider buying", "Open-market purchases by officers and directors (Form 4)", "SEC EDGAR", last_day,
        "each trading morning, for the previous day", dt.datetime.combine(prev_trading(sess, 2), dt.time(0, 0), NY))
    DV = _load(site, "dividends.json") or {}
    add("dividends", "Dividends", "Dividends paid per share", "SEC EDGAR", DV.get("asOf"), "each trading day",
        dt.datetime.combine(prev_trading(sess, 3), dt.time(0, 0), NY))
    FU = _load(site, "funds.json") or {}
    add("funds", "Fund ownership", "Shares held by investment funds (Form 13F, quarterly)", "SEC", FU.get("asOf"),
        "quarterly, about 2-3 months after each quarter", now - dt.timedelta(days=200))
    M = _load(site, "secmeta.json") or {}
    add("secmeta", "Industries and report dates", "Each company's SEC industry code and its earnings-release dates (8-K)", "SEC EDGAR",
        (S.get("fundamentalsAsOf") if M.get("c") else None), "each trading morning", dt.datetime.combine(want, dt.time(0, 0), NY))
    RP = _load(site, "recent.json") or {}
    if RP.get("asOf"):   # the exchange publishes a day's file the next morning, so one trading day of slack
        add("recent", "Recent prices", "Each stock's last trade in the previous session", "IEX", RP["asOf"], "each trading morning",
            dt.datetime.combine(prev_trading(sess, 2), dt.time(0, 0), NY))
    DL = _load(site, "delayed.json") or {}
    add("delayed", "Delayed prices", "Closing prices from the SEC's fails-to-deliver data, published twice a month", "SEC",
        DL.get("asOf"), "twice a month, two to six weeks behind", now - dt.timedelta(days=50))
    E = _load(site, "etfs.json") or {}
    add("etfs", "ETF holdings", "What each ETF holds (Form N-PORT) and its score", "SEC", E.get("asOf"), "scores each trading morning; holdings quarterly",
        dt.datetime.combine(sess, dt.time(0, 0), NY))
    EC = _load(site, "economy.json") or {}
    add("economy", "Economy", "Leading signals from US agencies", "FRED, BLS, Census, Treasury", EC.get("asOf"), "daily",
        now - dt.timedelta(days=3))
    core = [r for r in rows if r["k"] in ("prices", "filings", "insiders")]
    return {"asOf": now.isoformat(timespec="seconds"), "session": sess.isoformat(), "open": market_open(now),
            "ok": all(r["ok"] for r in core), "sources": rows}

def write(site):
    st = build(site)
    with open(os.path.join(site, "status.json"), "w") as fh:
        json.dump(st, fh, separators=(",", ":"))
    late = [r["name"] for r in st["sources"] if not r["ok"]]
    print("status:", "all on time" if not late else "late: " + ", ".join(late), flush=True)
    return st

if __name__ == "__main__":
    write(sys.argv[1] if len(sys.argv) > 1 else "site")
