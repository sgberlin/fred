// Keel real-time price relay: a free Cloudflare Worker.
//
// Browsers can't call Nasdaq's quote service directly (it only answers nasdaq.com pages),
// so this tiny relay fetches quotes for the page and caches each answer for 10 seconds.
// Cloudflare's free plan allows 100,000 requests a day.
//
// Deploy: dash.cloudflare.com > Workers & Pages > Create > "Hello World" worker >
// Edit code > paste this file > Deploy. Add your own domain to ALLOWED_ORIGINS below if you
// use one, then put the worker's URL in site/config.json as "relay".
//
// GET /quotes?s=AAPL,NVDA,BRK-B  ->  [{"t":"AAPL","px":346.49,"chg":0.18,"time":"..."}, ...]

// Sites allowed to call this relay (no trailing slash). Add a custom domain here when you set one up.
const ALLOWED_ORIGINS = ["https://sgberlin.github.io"];
const MAX_SYMBOLS = 25;
const CACHE_SECONDS = 10;

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    const origin = request.headers.get("Origin") || "";
    const cors = {
      "Access-Control-Allow-Origin": ALLOWED_ORIGINS.includes(origin) ? origin : ALLOWED_ORIGINS[0],
      "Access-Control-Allow-Methods": "GET",
      "Vary": "Origin",
    };
    if (request.method === "OPTIONS") return new Response(null, { headers: cors });
    if (url.pathname !== "/quotes") return new Response("Not found", { status: 404, headers: cors });

    const syms = [...new Set((url.searchParams.get("s") || "").toUpperCase().split(","))]
      .filter((s) => /^[A-Z]{1,5}(-[A-Z])?$/.test(s))
      .slice(0, MAX_SYMBOLS)
      .sort();
    if (!syms.length) return json([], cors);

    // one cache entry per set of symbols
    const cacheKey = new Request(`https://keel-relay.cache/quotes?s=${syms.join(",")}`);
    const cache = caches.default;
    const hit = await cache.match(cacheKey);
    if (hit) return withHeaders(hit, cors);

    const qs = syms.map((s) => "symbol=" + encodeURIComponent(s.replace("-", "/").toLowerCase() + "|stocks")).join("&");
    let quotes = [];
    try {
      const r = await fetch(`https://api.nasdaq.com/api/quote/watchlist?${qs}`, {
        headers: {
          "User-Agent": "Mozilla/5.0",
          "Accept": "application/json",
          "Origin": "https://www.nasdaq.com",
          "Referer": "https://www.nasdaq.com/",
        },
      });
      const d = await r.json();
      quotes = (d.data || []).map((q) => ({
        t: q.symbol.replace(".", "-").replace("/", "-"),
        px: num(q.lastSalePrice),
        chg: num(q.percentageChange),
        time: q.lastTradeTimestamp,
      })).filter((q) => q.px);
    } catch (e) {
      return json({ error: "quotes unavailable" }, cors, 502);
    }

    const res = json(quotes, { "Cache-Control": `public, max-age=${CACHE_SECONDS}` });
    ctx.waitUntil(cache.put(cacheKey, res.clone()));
    return withHeaders(res, cors);
  },
};

const num = (s) => {
  const v = parseFloat(String(s ?? "").replace(/[$,%+]/g, ""));
  return Number.isFinite(v) ? v : null;
};
const json = (body, headers = {}, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json", ...headers } });
const withHeaders = (res, headers) => {
  const out = new Response(res.body, res);
  for (const [k, v] of Object.entries(headers)) out.headers.set(k, v);
  return out;
};
