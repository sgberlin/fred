"""Posts the day's Keel rating changes once each trading day after the close, to whichever channels have keys
saved as GitHub secrets (none are needed; channels without keys are skipped):

  Discord   DISCORD_WEBHOOK_URL                       a channel webhook (Server settings > Integrations)
  Telegram  TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID      a bot that is an admin of your channel
  Bluesky   BSKY_HANDLE, BSKY_APP_PASSWORD            an app password (Settings > App passwords)
  X         X_API_KEY, X_API_SECRET, X_ACCESS_TOKEN, X_ACCESS_SECRET   (user-context keys with write access)
  Reddit    REDDIT_CLIENT_ID, REDDIT_SECRET, REDDIT_USER, REDDIT_PASSWORD, REDDIT_SUBREDDIT   (a "script" app;
            post to Keel's own subreddit: most investing subreddits don't allow self-promotion)

  python social.py site            posts if it's time and nothing was posted today
  KEEL_SOCIAL_DRY=1 python social.py site    prints the posts instead of sending them
"""
import base64, hashlib, hmac, json, os, re, sys, time, urllib.parse, urllib.request, uuid
from datetime import datetime, timezone, timedelta

SITE = sys.argv[1] if len(sys.argv) > 1 else "site"
BASE = (os.environ.get("SITE_URL") or "https://keelratings.com").rstrip("/")
env = os.environ.get
DRY = bool(env("KEEL_SOCIAL_DRY"))

def load(n, d=None):
    try:
        with open(os.path.join(SITE, n)) as f: return json.load(f)
    except Exception: return d

def http(url, data=None, headers=None, method=None):
    h = {"User-Agent": "KeelRatings/1.0 (+https://keelratings.com)"}; h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    with urllib.request.urlopen(req, timeout=30) as r:
        body = r.read()
        return json.loads(body) if body and body[:1] in (b"{", b"[") else body

def et_now():
    # New York time without extra packages: US daylight saving runs from the 2nd Sunday of March to the 1st Sunday of November
    u = datetime.now(timezone.utc); y = u.year
    d = lambda m, n: (lambda f: f + timedelta(days=(6 - f.weekday()) % 7 + 7 * (n - 1)))(datetime(y, m, 1, tzinfo=timezone.utc))
    start = d(3, 2).replace(hour=7); end = d(11, 1).replace(hour=6)
    return u + timedelta(hours=-4 if start <= u < end else -5)

def compose():
    T = load("today.json") or {}; D = load("scores.json") or {}
    ix = {k: i for i, k in enumerate(D.get("fields") or [])}
    cap = {r[ix["t"]]: r[ix["cap"]] or 0 for r in D.get("rows") or []} if ix else {}
    up = sorted([x for x in T.get("up", []) if x[2] in ("Flagship", "Steady")], key=lambda x: -cap.get(x[0], 0))
    down = sorted([x for x in T.get("down", []) if x[1] in ("Flagship", "Steady")], key=lambda x: -cap.get(x[0], 0))
    if not up and not down: return None
    day = et_now().strftime("%b %-d")
    link = f"{BASE}/app#today"
    line = lambda x: f"${x[0]} {x[1]} → {x[2]}"
    def build(limit, n_up, n_down, tags=True):
        parts = [f"Keel rating changes, {day}"]
        if up: parts.append("⬆ " + ", ".join(line(x) for x in up[:n_up]))
        if down: parts.append("⬇ " + ", ".join(line(x) for x in down[:n_down]))
        parts.append(f"Every point shown: {link}")
        if tags: parts.append("Not investment advice.")
        t = "\n".join(parts)
        return t if len(t) <= limit else None
    def fit(limit, url_len=None):
        for nu, nd in [(6, 4), (4, 3), (3, 2), (2, 1), (1, 1), (1, 0)]:
            t = build(10**6, nu, nd)
            size = len(t) if url_len is None else len(t) - len(link) + url_len
            if size <= limit: return t
        return build(10**6, 1, 0, tags=False)
    longer = [f"**Keel rating changes, {day}**", ""]
    if up: longer += ["**Upgraded to Flagship or Steady**"] + [f"- {x[0]}: {x[1]} → **{x[2]}**" for x in up[:15]] + [""]
    if down: longer += ["**Downgraded from Flagship or Steady**"] + [f"- {x[0]}: {x[1]} → {x[2]}" for x in down[:15]] + [""]
    longer += [f"Every upgrade and downgrade, with every point of each score: {link}", "", "_Keel publishes general research from public data, not investment advice._"]
    return {"short": fit(280, url_len=23), "bsky": fit(300), "long": "\n".join(longer), "title": f"Keel rating changes, {day}: {len(up)} upgrades to the top ratings, {len(down)} downgrades", "link": link}

# ---------- channels ----------
def discord(p):
    u = env("DISCORD_WEBHOOK_URL")
    if not u: return None
    http(u, json.dumps({"content": p["long"][:1990], "allowed_mentions": {"parse": []}}).encode(), {"Content-Type": "application/json"})
    return "discord"

def telegram(p):
    tok, chat = env("TELEGRAM_BOT_TOKEN"), env("TELEGRAM_CHAT_ID")
    if not (tok and chat): return None
    text = p["long"].replace("**", "").replace("_", "")
    http(f"https://api.telegram.org/bot{tok}/sendMessage", urllib.parse.urlencode({"chat_id": chat, "text": text[:4000], "disable_web_page_preview": "false"}).encode())
    return "telegram"

def bluesky(p):
    h, pw = env("BSKY_HANDLE"), env("BSKY_APP_PASSWORD")
    if not (h and pw): return None
    s = http("https://bsky.social/xrpc/com.atproto.server.createSession", json.dumps({"identifier": h, "password": pw}).encode(), {"Content-Type": "application/json"})
    text = p["bsky"]; b = text.encode()
    facets = []
    for m in re.finditer(re.escape(p["link"]).encode(), b):          # make the link clickable (byte offsets)
        facets.append({"index": {"byteStart": m.start(), "byteEnd": m.end()}, "features": [{"$type": "app.bsky.richtext.facet#link", "uri": p["link"]}]})
    for m in re.finditer(rb"\$[A-Z][A-Z0-9.\-]{0,9}", b):            # cashtags
        facets.append({"index": {"byteStart": m.start(), "byteEnd": m.end()}, "features": [{"$type": "app.bsky.richtext.facet#tag", "tag": m.group().decode()[1:]}]})
    rec = {"$type": "app.bsky.feed.post", "text": text, "createdAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"), "facets": facets, "langs": ["en"]}
    http("https://bsky.social/xrpc/com.atproto.repo.createRecord", json.dumps({"repo": s["did"], "collection": "app.bsky.feed.post", "record": rec}).encode(),
         {"Content-Type": "application/json", "Authorization": "Bearer " + s["accessJwt"]})
    return "bluesky"

def oauth1_header(method, url, ck, cs, tk, ts, extra=None):
    q = lambda s: urllib.parse.quote(str(s), safe="~")
    o = {"oauth_consumer_key": ck, "oauth_nonce": uuid.uuid4().hex, "oauth_signature_method": "HMAC-SHA1",
         "oauth_timestamp": str(int(time.time())), "oauth_token": tk, "oauth_version": "1.0"}
    allp = dict(o, **(extra or {}))
    base = "&".join([method.upper(), q(url), q("&".join(f"{q(k)}={q(v)}" for k, v in sorted(allp.items())))])
    o["oauth_signature"] = base64.b64encode(hmac.new(f"{q(cs)}&{q(ts)}".encode(), base.encode(), hashlib.sha1).digest()).decode()
    return "OAuth " + ", ".join(f'{q(k)}="{q(v)}"' for k, v in sorted(o.items()))

def x_post(p):
    k = [env("X_API_KEY"), env("X_API_SECRET"), env("X_ACCESS_TOKEN"), env("X_ACCESS_SECRET")]
    if not all(k): return None
    url = "https://api.x.com/2/tweets"
    http(url, json.dumps({"text": p["short"]}).encode(), {"Content-Type": "application/json", "Authorization": oauth1_header("POST", url, k[0], k[1], k[2], k[3])})
    return "x"

def reddit(p):
    cid, sec, user, pw, sub = env("REDDIT_CLIENT_ID"), env("REDDIT_SECRET"), env("REDDIT_USER"), env("REDDIT_PASSWORD"), env("REDDIT_SUBREDDIT")
    if not all([cid, sec, user, pw, sub]): return None
    auth = base64.b64encode(f"{cid}:{sec}".encode()).decode()
    tok = http("https://www.reddit.com/api/v1/access_token", urllib.parse.urlencode({"grant_type": "password", "username": user, "password": pw}).encode(),
               {"Authorization": "Basic " + auth, "User-Agent": f"keel-ratings/1.0 by u/{user}"})["access_token"]
    http("https://oauth.reddit.com/api/submit", urllib.parse.urlencode({"sr": sub, "kind": "self", "title": p["title"][:290], "text": p["long"], "api_type": "json"}).encode(),
         {"Authorization": "bearer " + tok, "User-Agent": f"keel-ratings/1.0 by u/{user}"})
    return "reddit"

def main():
    now = et_now(); today = now.strftime("%Y-%m-%d")
    state = load("social_state.json", {}) or {}
    D = load("scores.json") or {}
    mk = D.get("market") or {}
    trading_day = mk.get("business") and mk.get("date") == today
    due = trading_day and (now.hour, now.minute) >= (16, 20) and state.get("last") != today
    if not (due or DRY):
        print("social: nothing to post now"); return
    p = compose()
    if not p:
        print("social: no top-rating changes today"); state["last"] = today
    elif DRY:
        for k in ("short", "bsky", "long"): print(f"--- {k} ({len(p[k])} chars)\n{p[k]}")
        return
    else:
        sent, failed = [], []
        for ch in (discord, telegram, bluesky, x_post, reddit):
            try:
                r = ch(p)
                if r: sent.append(r)
            except Exception as ex:
                failed.append(f"{ch.__name__}: {str(ex)[:120]}")
        print("social: posted to " + (", ".join(sent) or "no channels (no keys set)") + ("; failed " + "; ".join(failed) if failed else ""))
        state["last"] = today; state["sent"] = sent
    with open(os.path.join(SITE, "social_state.json"), "w") as f: json.dump(state, f)

if __name__ == "__main__":
    main()
