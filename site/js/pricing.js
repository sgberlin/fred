// Pricing cards: yearly or monthly, and remembering which plan someone picked so sign-up can continue with it.
(() => {
  const $ = id => document.getElementById(id);
  // ---- pricing: yearly or monthly, and remembering which plan someone chose ----
  // The founding offer (first-time members; no end date unless the owner sets one) is decided by the server: /api/status says
  // whether it's open and until when. Without an answer the page keeps what it was built with.
  let F = { open: true, until: null, price: 79, year: 129, month: 15 }, cur = "year";
  const day = d => new Date(d + "T12:00:00").toLocaleDateString("en-US", { month: "long", day: "numeric", year: "numeric" });
  function bill(which) {
    cur = which;
    document.querySelectorAll("[data-bill]").forEach(b => b.setAttribute("aria-pressed", b.dataset.bill === which));
    const y = which === "year";
    document.querySelectorAll("[data-founding]").forEach(e => { e.hidden = !F.open || !y; });   // the founding price is yearly only
    document.querySelectorAll("[data-price]").forEach(e => { e.textContent = "$" + (y ? (F.open ? F.price : F.year) : F.month); });
    document.querySelectorAll("[data-per]").forEach(e => { e.textContent = y ? "a year" : "a month"; });
    const note = !y ? (F.open ? `Billed monthly; switch to yearly anytime. Founding members pay $${F.price} a year on yearly billing${F.until ? " until " + day(F.until) : ""}.` : "Billed monthly; switch to yearly anytime")
      : !F.open ? "Billed yearly; switch to monthly anytime"
      : F.until ? `Founding price for first-time members until ${day(F.until)}. Kept while you stay subscribed; regular price $${F.year} a year.`
      : `Founding price for first-time members, kept while you stay subscribed. Regular price $${F.year} a year.`;
    document.querySelectorAll("[data-pnote]").forEach(e => { e.textContent = note; });
    try { sessionStorage.setItem("keel-bill", which); } catch (e) {}
  }
  if (document.querySelector("[data-pnote]")) fetch(new URL("api/status", document.baseURI), { cache: "no-store" })
    .then(r => r.ok ? r.json() : null).then(j => { if (j && j.founding) { F = j.founding; bill(cur); } }).catch(() => {});
  document.addEventListener("click", e => {
    const b = e.target.closest("[data-bill]"); if (b) bill(b.dataset.bill);
    const p = e.target.closest("[data-plan]");
    if (p) {
      try { sessionStorage.setItem("keel-plan", p.dataset.plan); } catch (err) {}
      const me = window.KeelStore?.get("me", null);
      if (me && me.email && p.dataset.plan === "wait") {   // signed in: join the list right here
        e.preventDefault();
        window.KeelAPI?.api("prowait", {}).then(() => { p.textContent = "You're on the list"; p.classList.add("soon"); p.setAttribute("aria-disabled", "true"); })
          .catch(() => { location.href = "app#account"; });
        return;
      }
      if (me && me.email) { e.preventDefault(); location.href = p.dataset.plan === "pro" ? "app#account?upgrade=1" : "app#account"; return; }
      e.preventDefault();
      const f = $("start"), m = f.nextElementSibling;
      f.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "center" });
      setTimeout(() => f.querySelector('input[type="email"]')?.focus({ preventScroll: true }), 350);
      if (m) { m.className = "fmsg"; m.textContent = p.dataset.plan === "pro" ? "Enter your email to start your 14-day Pro trial. No card needed."
        : p.dataset.plan === "wait" ? "Enter your email: a free account, and one email the day Pro opens with the founding price."
        : "Enter your email and we'll send a sign-in link."; }
    }
  });
  try { const b = sessionStorage.getItem("keel-bill"); if (b) bill(b); } catch (e) {}

})();
