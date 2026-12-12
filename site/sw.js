// Keel service worker: opens instantly and works offline with the last data you saw.
// Pages and data always try the network first, so nothing is ever older than it has to be.
const CACHE = "keel-v6";
const SHELL = ["app", "app.html", "manifest.webmanifest", "icons/icon-192.png", "config.json", "fonts/fonts.css", "fonts/instrument-sans.woff2", "js/forms.js", "js/share.js"];

self.addEventListener("install", e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).catch(() => {}).then(() => self.skipWaiting()));
});
self.addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener("fetch", e => {
  const req = e.request, url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== location.origin || url.pathname.includes("/api/")) return;   // accounts, relay, analytics: untouched
  const v = url.searchParams.get("v");                                  // ?v=<hash> on stylesheets and scripts: a new version is a new file
  const key = new Request(url.origin + url.pathname + (v ? "?v=" + v : ""));   // other cache-busting queries are ignored
  const fresh = /\.(json|xml)$/.test(url.pathname) || req.mode === "navigate" || url.pathname.endsWith("/");
  if (fresh) {
    // network first; if it hasn't answered in 3 seconds and we have a saved copy, show that instead
    const net = fetch(req).then(r => {
      if (r.ok) { const copy = r.clone(); caches.open(CACHE).then(c => c.put(key, copy)); }
      return r;
    });
    const slow = new Promise(res => setTimeout(res, 3000)).then(() => caches.match(key)).then(m => m || net);
    e.respondWith(Promise.race([net, slow]).catch(() => caches.match(key).then(m => m || caches.match("app.html"))));
  } else {
    e.respondWith(caches.match(key).then(m => {
      const net = fetch(req).then(r => { if (r.ok) { const copy = r.clone(); caches.open(CACHE).then(c => c.put(key, copy)); } return r; });
      return m || net;
    }));
  }
});

// notifications from Keel (rating changes, price targets, insider buys, earnings)
self.addEventListener("push", e => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (x) { d = { title: "Keel", body: e.data ? e.data.text() : "" }; }
  e.waitUntil(self.registration.showNotification(d.title || "Keel", {
    body: d.body || "", icon: "icons/icon-192.png", badge: "icons/icon-192.png", tag: d.tag || "keel", renotify: true,
    data: { url: d.url || "app" }
  }));
});
self.addEventListener("notificationclick", e => {
  e.notification.close();
  const url = new URL((e.notification.data && e.notification.data.url) || "app", self.registration.scope).href;
  e.waitUntil(clients.matchAll({ type: "window", includeUncontrolled: true }).then(cs => {
    for (const c of cs) if (new URL(c.url).origin === new URL(url).origin && "focus" in c) { c.navigate(url); return c.focus(); }
    return clients.openWindow(url);
  }));
});
