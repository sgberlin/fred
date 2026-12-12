// Keel site pages: theme switch, invite codes, signed-in header, gentle reveal on scroll.
(() => {
  const root = document.documentElement;
  const store = {
    get(k, d) { try { const v = localStorage.getItem("keel-" + k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } },
    set(k, v) { try { localStorage.setItem("keel-" + k, JSON.stringify(v)); } catch (e) {} }
  };
  window.KeelStore = store;

  // old links to the app (it used to be the home page): /#today, /?s=AAPL, /?sec=...#rankings
  try {
    const APPV = /^#(rankings|scanner|today|economy|record|portfolio|map|crypto|earnings|how|sources|terms|privacy|support|compare|paper|account|keys)\b/;
    const q = new URLSearchParams(location.search);
    if (document.body.dataset.page === "index" && (APPV.test(location.hash) || ["s", "q", "sec", "only", "sort", "c", "view"].some(k => q.has(k)))) {
      q.delete("ref"); const qs = q.toString();
      location.replace("app" + (qs ? "?" + qs : "") + (location.hash || ""));
    }
  } catch (e) {}

  // remember an invite code (?ref=abc123) for 30 days so it survives browsing around before signing up
  try {
    const ref = new URLSearchParams(location.search).get("ref");
    if (ref && /^[a-z0-9]{4,16}$/i.test(ref)) store.set("ref", { c: ref.toLowerCase(), t: Date.now() });
  } catch (e) {}

  document.addEventListener("DOMContentLoaded", () => {
    const y = document.getElementById("fyear"); if (y) y.textContent = new Date().getFullYear();
    const tb = document.getElementById("theme");
    if (tb) tb.addEventListener("click", () => {
      const light = root.dataset.theme !== "light";
      if (light) root.dataset.theme = "light"; else delete root.dataset.theme;
      store.set("theme", light ? "light" : "dark");
      document.querySelector('meta[name="theme-color"]')?.setAttribute("content", light ? "#f5f6f9" : "#0b1020");
    });
    // signed in? (the app caches who you are) then the header says so
    const me = store.get("me", null);
    if (me && me.email) {
      document.querySelectorAll("[data-signin]").forEach(a => { a.textContent = "Your account"; });
      document.querySelectorAll(".hd [data-start]").forEach(a => { a.textContent = "Open Keel"; a.setAttribute("href", a.getAttribute("href").replace(/#start$/, "") + "app"); });
    }
    // reveal cards as they scroll in
    const els = document.querySelectorAll(".reveal");
    if ("IntersectionObserver" in window && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
      // only cards still below the fold fade in; everything is visible without JavaScript
      const io = new IntersectionObserver(es => es.forEach(en => { if (en.isIntersecting) { en.target.classList.remove("pre"); io.unobserve(en.target); } }), { rootMargin: "0px 0px -8% 0px" });
      els.forEach((el, i) => { if (el.getBoundingClientRect().top > innerHeight) { el.classList.add("pre"); el.style.transitionDelay = (i % 4) * 60 + "ms"; io.observe(el); } });
    }
  });
})();
// tables and rows wider than the screen: fade the side with more to see (.sh-l / .sh-r in chrome.css)
(() => {
  const els = document.querySelectorAll(".tk,.tw,.tbl");
  if (!els.length || !window.ResizeObserver) return;
  const upd = el => { el.classList.toggle("sh-l", el.scrollLeft > 2); el.classList.toggle("sh-r", el.scrollLeft + el.clientWidth < el.scrollWidth - 2); };
  const ro = new ResizeObserver(es => es.forEach(x => upd(x.target)));
  els.forEach(el => { el.addEventListener("scroll", () => upd(el), { passive: true }); ro.observe(el); upd(el); });
})();
