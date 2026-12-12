// Pricing cards: yearly or monthly, and remembering which plan someone picked so sign-up can continue with it.
(() => {
  const $ = id => document.getElementById(id);
  // ---- pricing: yearly or monthly, and remembering which plan someone chose ----
  function bill(which) {
    document.querySelectorAll("[data-bill]").forEach(b => b.setAttribute("aria-pressed", b.dataset.bill === which));
    const y = which === "year";
    document.querySelectorAll("[data-price]").forEach(e => { e.textContent = y ? "$79" : "$15"; });
    document.querySelectorAll("[data-per]").forEach(e => { e.textContent = y ? "a year" : "a month"; });
    document.querySelectorAll("[data-pnote]").forEach(e => { e.textContent = y ? "Founding price for first-time members, kept while you stay subscribed. Regular price $129 a year." : "Billed monthly; switch to yearly anytime"; });
    try { sessionStorage.setItem("keel-bill", which); } catch (e) {}
  }
  document.addEventListener("click", e => {
    const b = e.target.closest("[data-bill]"); if (b) bill(b.dataset.bill);
    const p = e.target.closest("[data-plan]");
    if (p) {
      try { sessionStorage.setItem("keel-plan", p.dataset.plan); } catch (err) {}
      const me = window.KeelStore?.get("me", null);
      if (me && me.email) { e.preventDefault(); location.href = p.dataset.plan === "pro" ? "app#account?upgrade=1" : "app#account"; return; }
      e.preventDefault();
      const f = $("start"), m = f.nextElementSibling;
      f.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "center" });
      setTimeout(() => f.querySelector('input[type="email"]')?.focus({ preventScroll: true }), 350);
      if (m) { m.className = "fmsg"; m.textContent = p.dataset.plan === "pro" ? "Enter your email to start your 14-day Pro trial. No card needed." : "Enter your email and we'll send a sign-in link."; }
    }
  });
  try { const b = sessionStorage.getItem("keel-bill"); if (b) bill(b); } catch (e) {}

})();
