"""
Keel crypto: the 30 largest coins (stablecoins and wrapped tokens left out), with a Trend
grade from the same 14 chart checks used for stocks. Coins have no earnings or balance
sheets, so they get no Keel Score, only the trend.

Sources, all free with no key: CoinGecko (rankings, live prices, market caps; one request)
and Coinbase or Kraken (a year of daily prices per coin). About 32 requests a run.
"""
import datetime as dt, json, time, urllib.request
import technicals as T

SKIP = {"usdt", "usdc", "dai", "fdusd", "usde", "usds", "pyusd", "tusd", "usdd", "busd", "wbtc", "weth", "steth",
        "wsteth", "weeth", "cbbtc", "reth", "wbeth", "susde", "bsc-usd", "usd1", "usdtb", "buidl", "lbtc", "jitosol",
        "solvbtc", "meth", "rseth", "ezeth", "xaut", "paxg", "usdf", "rlusd", "susds", "syrupusdc", "bfusd", "usdc.e"}

def _get(url):
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "KeelRatings/1.0 (+https://keelratings.com; info@keelratings.com)", "Accept": "application/json"}), timeout=30) as r:
                return json.loads(r.read())
        except Exception:
            time.sleep(2 * (i + 1))
    return None

def history(sym):
    """[(date, close, volume)] oldest first, from Coinbase, else Kraken."""
    d = _get(f"https://api.exchange.coinbase.com/products/{sym.upper()}-USD/candles?granularity=86400")
    if isinstance(d, list) and d:
        return sorted((dt.datetime.fromtimestamp(r[0], dt.timezone.utc).date().isoformat(), r[4], r[5]) for r in d)
    k = _get(f"https://api.kraken.com/0/public/OHLC?pair={'XBT' if sym.lower() == 'btc' else sym.upper()}USD&interval=1440")
    if k and not k.get("error"):
        rows = next(iter(k["result"].values()))
        if isinstance(rows, list):
            return [(dt.datetime.fromtimestamp(r[0], dt.timezone.utc).date().isoformat(), float(r[4]), float(r[6])) for r in rows][-300:]
    return None

def build():
    mk = _get("https://api.coingecko.com/api/v3/coins/markets?vs_currency=usd&order=market_cap_desc&per_page=100&page=1"
              "&price_change_percentage=24h,7d,30d")
    glob = _get("https://api.coingecko.com/api/v3/global")
    if not mk:
        return None
    def pegged(c):   # stablecoins and tokenized cash/funds sit near a fixed price
        px, d30 = c.get("current_price") or 0, c.get("price_change_percentage_30d_in_currency") or 0
        return any(0.97 * p < px < 1.03 * p for p in (1.0, 1.08, 1.16)) and abs(d30) < 2.5
    coins = [c for c in mk if c["symbol"].lower() not in SKIP and not pegged(c)
             and not any(w in c["name"].lower() for w in ("wrapped", "staked", "bridged", "usd", "treasury", "heloc"))]
    out, btc_hist = [], None
    for c in coins:
        if len(out) >= 30:
            break
        h = history(c["symbol"])
        time.sleep(0.25)
        if not h or len(h) < 60:
            continue   # no free price history: leave it out rather than show half a card
        if c["symbol"].lower() == "btc":
            btc_hist = h
        out.append((c, h))
    btc_ratio = None
    if btc_hist and len(btc_hist) > 127:
        btc_px = next((c["current_price"] for c, _ in out if c["symbol"].lower() == "btc"), None)
        btc_ratio = btc_px / btc_hist[-127][1] if btc_px else None
    coins_out = []
    for c, h in out:
        px = c["current_price"]
        b = T.base([r[1] for r in h], [r[2] for r in h]) if h else None
        # for Bitcoin itself, "beating the benchmark" compares with Bitcoin: skip that one check
        ratio = btc_ratio if c["symbol"].lower() != "btc" else None
        bits, passed, r6 = T.checks(b, px, ratio) if b else (0, None, None)
        coins_out.append({
            "id": c["id"], "sym": c["symbol"].upper(), "name": c["name"], "img": c.get("image"), "px": px,
            "cap": c.get("market_cap"), "vol": c.get("total_volume"), "rank": c.get("market_cap_rank"),
            "d1": c.get("price_change_percentage_24h_in_currency") or c.get("price_change_percentage_24h"),
            "d7": c.get("price_change_percentage_7d_in_currency"), "d30": c.get("price_change_percentage_30d_in_currency"),
            "ath": c.get("ath_change_percentage"), "bits": bits, "passed": passed, "r6": r6,
            "rsi": b and b.get("rsi"), "spark": T.spark([r[1] for r in h]) if h else None,
        })
    g = (glob or {}).get("data") or {}
    return {"asOf": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat(), "coins": coins_out,
            "total": (g.get("total_market_cap") or {}).get("usd"), "totalChg": g.get("market_cap_change_percentage_24h_usd"),
            "btcDom": (g.get("market_cap_percentage") or {}).get("btc")}

if __name__ == "__main__":
    import sys
    d = build()
    with open(sys.argv[1] if len(sys.argv) > 1 else "site/crypto.json", "w") as fh:
        json.dump(d, fh, separators=(",", ":"))
    print(f"crypto: {len(d['coins']) if d else 0} coins")
