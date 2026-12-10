"""
Keel economy: leading signals for the whole economy, from FRED (the St. Louis Fed's free data
service). Needs a free FRED API key in FRED_API_KEY (fred.stlouisfed.org > My Account > API Keys);
without one, this step is skipped and the site keeps the last data it had.

Two groups:
  - Leading signals: jobless claims, the yield curve, financial conditions, the Sahm recession
    rule, building permits, retail sales, unemployment, inflation and the Fed's policy rate.
    These come from US government agencies and the Federal Reserve.
  - AI adoption: the Ramp AI Index, the share of US businesses paying for AI tools, built by Ramp
    from card and bill-pay spending of 70,000+ businesses. Copyright Ramp Business Corporation;
    citation required, which the site shows wherever the numbers appear.

About 3 requests per series, ~70 in all; FRED allows 120 a minute.
"""
import datetime as dt, json, os, time, urllib.parse, urllib.request

API = "https://api.stlouisfed.org/fred"
RAMP_CREDIT = "Ramp AI Index, © Ramp Business Corporation, via FRED"

# id, name, group, transform, which way is good, unit, plain-English note
SIGNALS = [
    ("ICSA", "Jobless claims", "lead", "ma4", "down", "k", "New unemployment claims each week (4-week average). Rising claims are often the first sign of layoffs."),
    ("T10Y2Y", "Yield curve (10y − 2y)", "lead", "level", "up", "pts", "Below zero (inverted) has come before most US recessions."),
    ("NFCI", "Financial conditions", "lead", "level", "down", "idx", "Chicago Fed index: above zero means credit is tighter than normal."),
    ("SAHMREALTIME", "Sahm recession rule", "lead", "level", "down", "pts", "0.5 or higher has marked the start of every recession since 1970."),
    ("PERMIT", "Building permits", "lead", "level", "up", "k", "New housing permits, yearly rate. Construction turns before the rest of the economy."),
    ("RSAFS", "Retail sales", "lead", "yoy", "up", "%", "Change from a year earlier."),
    ("UNRATE", "Unemployment rate", "lag", "level", "down", "%", "Share of the labor force without a job."),
    ("CPIAUCSL", "Inflation (CPI)", "lag", "yoy", "down", "%", "Consumer prices vs a year earlier."),
    ("DFF", "Fed funds rate", "lag", "level", None, "%", "The Federal Reserve's policy rate."),
]
RAMP = {
    "overall": [("RAMPAIALL", "All businesses")],
    "providers": [("RAMPAIOPENAI", "OpenAI"), ("RAMPAIANTHROPIC", "Anthropic"), ("RAMPAIXAI", "xAI")],
    "size": [("RAMPAISMB", "Small"), ("RAMPAIMIDMARKET", "Mid-sized"), ("RAMPAIENTERPRISE", "Large")],
    "industry": [("RAMPAITECH", "Information"), ("RAMPAIFINANCE", "Finance & insurance"), ("RAMPAIMANUFACTURING", "Manufacturing"),
                 ("RAMPAIHEALTHCARE", "Health care"), ("RAMPAIRETAIL", "Retail"), ("RAMPAICONSTRUCTION", "Construction"),
                 ("RAMPAIHOSPITALITY", "Hotels & restaurants")],
}

def _get(path, key, **params):
    params.update(api_key=key, file_type="json")
    url = f"{API}/{path}?{urllib.parse.urlencode(params)}"
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Keel stock scanner"}), timeout=40) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code in (400, 404):
                return None
            time.sleep(3 * (i + 1))
        except Exception:
            time.sleep(3 * (i + 1))
    return None

def observations(sid, key, years=3):
    start = (dt.date.today() - dt.timedelta(days=365 * years + 40)).isoformat()
    d = _get("series/observations", key, series_id=sid, observation_start=start)
    out = []
    for o in (d or {}).get("observations", []):
        try:
            out.append((o["date"], float(o["value"])))
        except ValueError:
            pass  # "." marks a missing value
    return out

def next_release(sid, key):
    rel = _get("series/release", key, series_id=sid)
    rid = ((rel or {}).get("releases") or [{}])[0].get("id")
    if not rid:
        return None
    d = _get("release/dates", key, release_id=rid, realtime_start=dt.date.today().isoformat(),
             include_release_dates_with_no_data="true", sort_order="asc", limit=1)
    dates = [x["date"] for x in (d or {}).get("release_dates", []) if x["date"] >= dt.date.today().isoformat()]
    return dates[0] if dates else None

def transform(obs, how):
    if how == "ma4":
        return [(obs[i][0], sum(v for _, v in obs[i - 3:i + 1]) / 4) for i in range(3, len(obs))]
    if how == "yoy":
        idx = {d: v for d, v in obs}
        out = []
        for d, v in obs:
            y = f"{int(d[:4]) - 1}{d[4:]}"
            if y in idx and idx[y]:
                out.append((d, (v / idx[y] - 1) * 100))
        return out
    return obs

def summarize(obs, good, points=36):
    if len(obs) < 3:
        return None
    last, prev = obs[-1], obs[-2]
    # "a year ago": the observation closest to 365 days earlier
    t = dt.date.fromisoformat(last[0]) - dt.timedelta(days=365)
    ya = min(obs, key=lambda o: abs((dt.date.fromisoformat(o[0]) - t).days))
    # trend over ~3 months
    t3 = dt.date.fromisoformat(last[0]) - dt.timedelta(days=91)
    m3 = min(obs, key=lambda o: abs((dt.date.fromisoformat(o[0]) - t3).days))
    move = last[1] - m3[1]
    scale = (max(v for _, v in obs) - min(v for _, v in obs)) or 1
    if abs(move) < 0.05 * scale or good is None:
        trend = "steady"
    else:
        trend = "improving" if (move > 0) == (good == "up") else "worsening"
    tail = obs[-(points * 6):]
    step = max(1, len(tail) // points)
    pts = [v for _, v in tail[::step]][-points:]
    lo, hi = min(pts), max(pts)
    return {"date": last[0], "v": round(last[1], 3), "prev": round(prev[1], 3), "prevDate": prev[0],
            "yearAgo": round(ya[1], 3), "m3": round(m3[1], 3), "trend": trend,
            "spark": [round(lo, 3), round(hi, 3), [round((p - lo) / ((hi - lo) or 1) * 99) for p in pts]]}

def status(sid, s):
    """A one-line reading, for the signals with well-known thresholds."""
    v = s["v"]
    if sid == "T10Y2Y":
        return ("warn", "Inverted") if v < 0 else ("ok", "Normal (positive)")
    if sid == "SAHMREALTIME":
        return ("bad", "Recession signal") if v >= 0.5 else ("warn", "Getting close") if v >= 0.3 else ("ok", "No signal")
    if sid == "NFCI":
        return ("warn", "Tighter than normal") if v > 0 else ("ok", "Looser than normal")
    return None

def build(key, log=print):
    if not key:
        log("  economy: no FRED_API_KEY set; skipped")
        return None
    t0 = time.time()
    out = {"asOf": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat(), "signals": [], "ramp": {},
           "credits": {"fred": "Federal Reserve Bank of St. Louis (FRED)", "ramp": RAMP_CREDIT}}
    for sid, name, group, how, good, unit, note in SIGNALS:
        s = summarize(transform(observations(sid, key), how), good)
        if not s:
            continue
        st = status(sid, s)
        out["signals"].append({"id": sid, "name": name, "group": group, "unit": unit, "good": good, "note": note,
                               "next": next_release(sid, key), "status": st, **s})
        time.sleep(0.3)
    nxt = next_release("RAMPAIALL", key)
    for part, series in RAMP.items():
        out["ramp"][part] = []
        for sid, label in series:
            obs = observations(sid, key, years=4)
            s = summarize(obs, "up", points=48)
            if s:
                s["series"] = [[d[:7], round(v, 2)] for d, v in obs]   # monthly, small enough to keep whole
                out["ramp"][part].append({"id": sid, "label": label, **s})
            time.sleep(0.3)
    out["ramp"]["next"] = nxt
    log(f"  economy: {len(out['signals'])} signals, {sum(len(v) for k, v in out['ramp'].items() if isinstance(v, list))} Ramp series ({time.time() - t0:.0f}s)")
    return out

if __name__ == "__main__":
    import sys
    d = build(os.environ.get("FRED_API_KEY"))
    if d:
        with open(sys.argv[1] if len(sys.argv) > 1 else "site/economy.json", "w") as fh:
            json.dump(d, fh, separators=(",", ":"))
