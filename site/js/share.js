// Share buttons: the phone's own share sheet where there is one, copy link, and the main networks.
(() => {
  const enc = encodeURIComponent;
  const NETS = [
    ["X", (u, t) => `https://x.com/intent/post?text=${enc(t)}&url=${enc(u)}`],
    ["Reddit", (u, t) => `https://www.reddit.com/submit?url=${enc(u)}&title=${enc(t)}`],
    ["LinkedIn", u => `https://www.linkedin.com/sharing/share-offsite/?url=${enc(u)}`],
    ["Facebook", u => `https://www.facebook.com/sharer/sharer.php?u=${enc(u)}`],
    ["WhatsApp", (u, t) => `https://wa.me/?text=${enc(t + " " + u)}`],
    ["Email", (u, t) => `mailto:?subject=${enc(t)}&body=${enc(u)}`]
  ];
  const esc = s => String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const siteRoot = () => {
    const b = document.body.dataset.base;
    if (b) return b.replace(/\/$/, "") + "/";
    return new URL("./", location.href).href;
  };
  // markup for a share row; used by the landing page, the app and stock pages
  window.keelShareRow = (url, text) =>
    `<span class="shr" data-url="${esc(url)}" data-text="${esc(text)}"><button class="btn2" type="button" data-share hidden>Share…</button><button class="btn2" type="button" data-copy>Copy link</button>` +
    NETS.map(([n, f]) => `<a class="btn2" href="${esc(f(url, text))}" target="_blank" rel="noopener nofollow">${n}</a>`).join("") + `</span>`;

  function wire(scope) {
    scope.querySelectorAll("[data-sharebox]:not([data-wired])").forEach(box => {
      box.dataset.wired = "1";
      box.innerHTML = window.keelShareRow(box.dataset.url || siteRoot(), box.dataset.text || "Keel: every US stock, scored in the open");
    });
    if (navigator.share) scope.querySelectorAll(".shr [data-share]").forEach(b => { b.hidden = false; });
  }
  document.addEventListener("click", async e => {
    const ct = e.target.closest("[data-copytext]");
    if (ct) { const el = document.getElementById(ct.dataset.copytext); try { await navigator.clipboard.writeText(el.value || el.textContent); const t = ct.textContent; ct.textContent = "Copied"; setTimeout(() => { ct.textContent = t; }, 1500); } catch (err) { el.select && el.select(); } return; }
    const b = e.target.closest(".shr [data-share], .shr [data-copy]"); if (!b) return;
    const row = b.closest(".shr"), url = row.dataset.url, text = row.dataset.text;
    if (b.hasAttribute("data-share")) { try { await navigator.share({ title: "Keel", text, url }); } catch (err) {} return; }
    try { await navigator.clipboard.writeText(url); const t = b.textContent; b.textContent = "Copied"; setTimeout(() => { b.textContent = t; }, 1600); }
    catch (err) { prompt("Copy this link:", url); }
  });
  window.keelShareWire = wire;
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", () => wire(document)); else wire(document);
})();
