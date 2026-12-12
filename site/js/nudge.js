// A friendly sign-up nudge for visitors without an account, at moments of interest; never a wall.
// 1. After looking at a third different stock: "Keeping an eye on NVDA? A free account emails you when its rating changes."
// 2. After adding a third stock to the watchlist: "Save this list to every device and get alerts."
// Shown at most once a day, never to signed-in people, dismissed with one click, and never covering the page's content.
(() => {
  const get = (k, d) => { try { const v = localStorage.getItem("keel-" + k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } };
  const set = (k, v) => { try { localStorage.setItem("keel-" + k, JSON.stringify(v)); } catch (e) {} };
  const DAY = 864e5;
  const signedIn = () => { const me = get("me", null); return !!(me && me.email); };
  const allowed = () => !signedIn() && Date.now() - (get("nudge-at", 0) || 0) > DAY;
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const base = () => { try { return new URL("app", document.baseURI).pathname.replace(/[^/]*$/, ""); } catch (e) { return "/"; } };

  function show(text, cta) {
    if (!allowed() || document.getElementById("knudge")) return;
    set("nudge-at", Date.now());
    const st = document.createElement("style");
    st.textContent = "#knudge{position:fixed;left:50%;bottom:16px;transform:translateX(-50%);z-index:60;width:min(640px,calc(100% - 24px));display:flex;align-items:center;gap:12px;padding:12px 12px 12px 16px;border-radius:14px;background:var(--card,#121a2e);color:var(--ink,#e8ecf4);border:1px solid var(--line2,#2f3d5a);box-shadow:0 10px 30px rgba(0,0,0,.35);font:500 14.5px/1.4 inherit}"
      + "#knudge p{margin:0;flex:1;text-wrap:pretty}#knudge a{flex:none;white-space:nowrap;padding:9px 14px;border-radius:10px;background:var(--brand-fill,#dcae4f);color:var(--on-brand,#151004);font-weight:650;text-decoration:none}"
      + "#knudge a:hover{background:var(--brand-fill-hi,#e8bf66)}#knudge button{flex:none;width:32px;height:32px;border:0;border-radius:8px;background:transparent;color:inherit;font-size:20px;line-height:1;cursor:pointer;opacity:.7}#knudge button:hover{opacity:1}"
      + "@media(max-width:560px){#knudge{display:grid;grid-template-columns:1fr auto;gap:10px 8px;bottom:10px}#knudge p{grid-column:1;grid-row:1}#knudge button{grid-column:2;grid-row:1;align-self:start}#knudge a{grid-column:1/-1;grid-row:2;text-align:center}}"
      + "@media(prefers-reduced-motion:no-preference){#knudge{animation:knin .25s ease-out}@keyframes knin{from{opacity:0;transform:translate(-50%,8px)}}}";
    document.head.appendChild(st);
    const el = document.createElement("aside");
    el.id = "knudge"; el.setAttribute("aria-label", "Create a free account");
    el.innerHTML = `<p>${text}</p><a href="${base()}app#account">${esc(cta)}</a><button type="button" aria-label="Not now">×</button>`;
    el.querySelector("button").addEventListener("click", () => el.remove());
    el.querySelector("a").addEventListener("click", () => { try { sessionStorage.setItem("keel-plan", "free"); } catch (e) {} el.remove(); });
    document.body.appendChild(el);
  }

  window.KeelNudge = {
    // a stock page or stock drawer was opened
    view(t) {
      if (!t || signedIn()) return;
      t = String(t).toUpperCase();
      const seen = (get("nudge-seen", []) || []).filter(x => x !== t).concat(t).slice(-20);
      set("nudge-seen", seen);
      if (seen.length >= 3) show(`Keeping an eye on <b>${esc(t)}</b>? A free account emails you when its rating changes. Just an email, no card.`, "Create free account");
    },
    // the watchlist now has n stocks
    watch(n) {
      if (n >= 3) show("Save this watchlist to every device and get an email when any of these stocks changes rating. Free, just an email.", "Save my list");
    }
  };

  // static stock pages: /stocks/NVDA/
  const m = location.pathname.match(/\/stocks\/([A-Za-z0-9.\-]+)\/?$/);
  if (m) {
    const go = () => setTimeout(() => window.KeelNudge.view(m[1]), 2500);   // after they've had a moment to read
    document.readyState === "loading" ? document.addEventListener("DOMContentLoaded", go) : go();
  }
})();
