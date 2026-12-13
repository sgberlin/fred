// Landing page: live ticker, try-a-ticker card, what-drives-the-score chart, billing toggle.
(() => {
  const $ = id => document.getElementById(id);
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fmt = n => n == null ? "–" : n.toLocaleString("en-US");
  const px = n => n == null ? "–" : "$" + n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: n < 1 ? 4 : 2 });
  const pct = n => n == null ? "" : (n > 0 ? "+" : n < 0 ? "−" : "") + Math.abs(n).toFixed(2) + "%";
  const cls = n => n > 0 ? "up" : n < 0 ? "dn" : "mut";
  const RCLS = { Flagship: "r-flag", Steady: "r-steady", Sound: "r-sound", Fair: "r-fair", Choppy: "r-choppy", Rough: "r-rough" };
  const RHELP = { Flagship: "top 2%", Steady: "next 8%", Sound: "top 35%", Fair: "middle 30%", Choppy: "next 20%", Rough: "bottom 15%" };
  const ord = n => { const s = ["th", "st", "nd", "rd"], v = n % 100; return fmt(n) + (s[(v - 20) % 10] || s[v] || s[0]); };
  const hue = t => { let h = 0; for (const c of t) h = (h * 31 + c.charCodeAt(0)) % 360; return h; };
  const score = v => v == null ? "–" : (Math.round(v * 10) / 10).toString().replace("-", "−");
  let H = null, IDX = {}, FULL = null;

  // ---- market open or closed, by the exchange's clock ----
  function marketOpen(m) {
    if (!m) return false;
    const p = Object.fromEntries(new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false }).formatToParts(new Date()).map(x => [x.type, x.value]));
    const day = `${p.year}-${p.month}-${p.day}`, min = (+p.hour % 24) * 60 + +p.minute;
    return m.business && m.date === day && m.reg && min >= m.reg[0] && min < m.reg[1];
  }

  // ---- ticker ----
  function ticker() {
    const items = [];
    const open = marketOpen(H.market);
    items.push(`<li><span class="lbl"><span class="dot${open ? "" : " off"}"></span>${open ? "Market open" : "Market closed"}</span></li>`);
    if (H.spy) items.push(`<li><a href="app#rankings"><b>S&amp;P 500</b><span class="num">${px(H.spy.px)}</span><span class="num ${cls(H.spy.chg)}">${pct(H.spy.chg)}</span><span class="mut">SPY</span></a></li>`);
    if (H.comp) items.push(`<li><a href="app#rankings"><b>Nasdaq</b><span class="num">${fmt(Math.round(H.comp.px))}</span><span class="num ${cls(H.comp.chg)}">${pct(H.comp.chg)}</span></a></li>`);
    if (H.btc) items.push(`<li><a href="app#crypto"><b>Bitcoin</b><span class="num">$${fmt(Math.round(H.btc.px))}</span><span class="num ${cls(H.btc.chg)}">${pct(H.btc.chg)}</span></a></li>`);
    if (H.adv != null && H.prices !== false) items.push(`<li><a href="app#map"><b>Breadth</b><span class="up num">${fmt(H.adv)} up</span><span class="dn num">${fmt(H.dec)} down</span></a></li>`);
    for (const [t, a, b] of H.up || []) items.push(`<li><a href="stocks/${encodeURIComponent(t)}/"><b>${esc(t)}</b><span class="mut">upgraded</span><span class="rt ${RCLS[b]}">${esc(b)}</span><span class="mut">from ${esc(a)}</span></a></li>`);
    for (const t of H.flag || []) { const s = IDX[t]; if (s) items.push(`<li><a href="stocks/${encodeURIComponent(t)}/"><b>${esc(t)}</b>${s.px != null ? `<span class="num">${px(s.px)}</span><span class="num ${cls(s.chg)}">${pct(s.chg)}</span>` : `<span class="mut">${esc(s.n || "")}</span>`}<span class="rt r-flag">Flagship</span></a></li>`); }
    const ul = items.join("");
    $("tkrail").innerHTML = `<ul>${ul}</ul><ul aria-hidden="true">${ul.replace(/<a /g, '<a tabindex="-1" ')}</ul>`;
    $("tkrail").style.setProperty("--tkdur", Math.max(40, items.length * 5) + "s");
    $("livedot").classList.toggle("off", !open);
    $("livetxt").innerHTML = `${fmt(H.total)} US stocks rated · ${open && H.prices !== false ? "live" : "updated " + new Date(H.asOf).toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}`;
  }
  $("tkpause")?.addEventListener("click", e => {
    const p = $("tk").classList.toggle("paused"); e.currentTarget.setAttribute("aria-pressed", p);
    e.currentTarget.setAttribute("aria-label", p ? "Play the ticker" : "Pause the ticker");
  });

  // ---- try a ticker ----
  function logo(t, s, size) {
    const im = s.logo ? `<img src="logos/${encodeURIComponent(t)}.png" alt="" loading="lazy" decoding="async">` : "";
    return `<div class="lg" style="background:hsl(${hue(t)} 38% 38%);width:${size}px;height:${size}px" aria-hidden="true">${im || esc(t[0])}</div>`;
  }
  function ring(s) {
    const frac = Math.max(0.02, 1 - (s.rank - 1) / H.total), r = 42, c = 2 * Math.PI * r;
    const col = s.rating === "Flagship" ? "var(--brand)" : s.rating === "Rough" ? "var(--coral)" : s.rating === "Choppy" || s.rating === "Fair" ? "var(--slate)" : "var(--teal)";
    return `<div class="ring" role="img" aria-label="Keel Score ${score(s.score)}, better than ${Math.round(frac * 100)}% of stocks"><svg viewBox="0 0 96 96"><circle cx="48" cy="48" r="${r}" fill="none" stroke="var(--card2)" stroke-width="8"/><circle cx="48" cy="48" r="${r}" fill="none" stroke="${col}" stroke-width="8" stroke-linecap="round" stroke-dasharray="${(c * frac).toFixed(1)} ${c.toFixed(1)}"/></svg><span>${score(s.score)}</span></div>`;
  }
  const GN = ["Value", "Growth", "Profit", "Health", "Momentum"];
  function show(t) {
    t = String(t || "").toUpperCase().trim();
    const s = IDX[t] || (FULL && FULL[t]);
    document.querySelectorAll("#dchips button").forEach(b => b.setAttribute("aria-pressed", b.dataset.t === t));
    if (!s) {
      if (!FULL && t) { $("dcard").innerHTML = `<p class="mut">Looking up ${esc(t)}…</p>`; loadFull().then(() => show(t)); return; }
      $("dcard").innerHTML = `<p class="mut">${t ? `No US-listed stock with the ticker ${esc(t)}. Try another, like MSFT.` : ""}</p>`; return;
    }
    const why = [];
    if (s.passed != null) why.push(`${s.passed} of 14 chart checks pass`);
    if (s.pts) { const best = GN.map((g, i) => [g, s.pts[i]]).filter(x => x[1] != null).sort((a, b) => b[1] - a[1]);
      if (best.length) { const [g, v] = best[0]; if (v > 0) why.push(`Strongest: ${g.toLowerCase()} (+${v} points)`); const w = best.at(-1); if (w[1] < 0) why.push(`Weakest: ${w[0].toLowerCase()} (${score(w[1])} points)`); } }
    $("dcard").innerHTML = `<div class="sc">${logo(t, s, 44)}<div><h2 class="h3">${esc(s.n)}</h2><p class="num" style="font-size:14px">${s.px != null ? `<b>${px(s.px)}</b> <span class="${cls(s.chg)}">${pct(s.chg)}</span> ` : ""}<span class="mut">${s.px != null ? "· " : ""}${esc(t)}${s.s ? " · " + esc(s.s) : ""}</span></p></div>${ring(s)}</div>
      <p style="margin:12px 0 0;display:flex;gap:8px;align-items:center;flex-wrap:wrap"><span class="rt ${RCLS[s.rating]}">${esc(s.rating)}</span><span class="mut" style="font-size:14px">Ranks <b style="color:var(--ink)">${ord(s.rank)}</b> of ${fmt(H.total)} · ${esc(s.rating)} means the ${RHELP[s.rating]}</span></p>
      <div class="grades" style="margin-top:12px${H.prices === false ? ";grid-template-columns:repeat(3,minmax(0,1fr))" : ""}">${GN.map((g, i) => { if (H.prices === false && (i === 0 || i === 4)) return ""; const x = (s.g || "-----")[i]; return `<div><b class="g${x}">${x === "-" ? "–" : x}</b><span>${g}</span></div>`; }).join("")}</div>
      <ul class="why" style="margin-top:12px">${why.map(w => `<li><span class="mut">›</span>${esc(w)}</li>`).join("")}</ul>
      <div class="foot" style="margin-top:12px"><span>${H.prices === false ? "Rated from SEC filings" : "Prices can be delayed up to 15 minutes"}</span><a href="stocks/${encodeURIComponent(t)}/" style="font-weight:600">See every point ›</a></div>`;
    waterfall(t, s);
  }
  function loadFull() {
    return fetch("scores.json").then(r => r.json()).then(D => {
      const ix = Object.fromEntries(D.fields.map((k, i) => [k, i])); FULL = {};
      const sorted = D.rows.map(r => r[ix.score]).sort((a, b) => b - a), rank = {}; sorted.forEach((v, i) => { if (!(v in rank)) rank[v] = i + 1; });
      const lab = v => { for (const [r, cut] of D.labels) if (v >= cut) return r; return "Rough"; };
      for (const r of D.rows) FULL[r[ix.t]] = { n: r[ix.n], px: r[ix.px], chg: r[ix.chg], score: r[ix.score], rating: lab(r[ix.score]), rank: rank[r[ix.score]], g: r[ix.g], passed: r[ix.passed], s: r[ix.s], logo: 0 };
    }).catch(() => { FULL = {}; });
  }

  // ---- what drives the score (same stock as the card) ----
  function waterfall(t, s) {
    if (!s.pts || !$("wfrows")) return;
    const names = ["Value", "Growth", "Profitability", "Health", "Momentum", "Insider buying"], span = 8;
    $("wft").innerHTML = `${esc(s.n)} <span class="mut" style="font-size:15px">(${esc(t)}) · Keel Score ${score(s.score)}</span>`;
    $("wfrows").innerHTML = names.map((n, i) => {
      if (H.prices === false && (i === 0 || i === 4)) return "";
      const v = s.pts[i];
      if (v == null) return `<div class="row"><span>${n}</span><span class="mut" style="font-size:13px">not enough data</span><span></span></div>`;
      const w = Math.min(50, Math.abs(v) / span * 50);
      return `<div class="row"><span>${n}</span><span class="tr"><i style="${v >= 0 ? `left:50%;width:${w}%;background:var(--teal)` : `right:50%;width:${w}%;background:var(--coral)`}"></i></span><b class="num ${cls(v)}" style="text-align:right">${v > 0 ? "+" : ""}${score(v)}</b></div>`;
    }).join("") + `<p class="mut" style="font-size:13px;margin-top:10px">Points from each group add up to the score. <a href="stocks/${encodeURIComponent(t)}/">Every check for ${esc(t)} ›</a></p>`;
  }

  function wireDemo() {
    const pick = ["AAPL", "NVDA", "MSFT", "KO", "TSLA"].filter(t => IDX[t]);
    const top = (H.flag || []).find(t => IDX[t] && !pick.includes(t)); if (top) pick.push(top);
    $("dchips").innerHTML = pick.map(t => `<button type="button" data-t="${esc(t)}" aria-pressed="false">${esc(t)}</button>`).join("");
    $("dchips").addEventListener("click", e => { const b = e.target.closest("button"); if (b) { $("dq").value = b.dataset.t; show(b.dataset.t); } });
    $("dql").innerHTML = Object.keys(IDX).slice(0, 600).map(t => `<option value="${esc(t)}">${esc(IDX[t].n)}</option>`).join("");
    let tm; $("dq").addEventListener("input", e => { clearTimeout(tm); const v = e.target.value; tm = setTimeout(() => { if (v.trim().length >= 1 && (IDX[v.toUpperCase().trim()] || v.length >= 2)) show(v); }, 250); });
    $("dq").addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); show(e.target.value); } });
    show(top && Math.random() < .5 ? top : pick[0] || Object.keys(IDX)[0]);
  }


  // phones: a sign-up bar slides up once the hero form has scrolled away (and hides near the closing form)
  (() => {
    const bar = $("mbar"), forms = [...document.querySelectorAll('form[data-form="signup"]')];
    if (!bar || !("IntersectionObserver" in window) || !forms.length) return;
    const seen = new Set(); let past = false;
    const io = new IntersectionObserver(es => {
      es.forEach(en => { en.isIntersecting ? seen.add(en.target) : seen.delete(en.target); if (en.target === forms[0] && !en.isIntersecting) past = en.boundingClientRect.top < 0; });
      const show = past && !seen.size; bar.classList.toggle("show", show); bar.setAttribute("aria-hidden", String(!show));
      bar.querySelectorAll("a").forEach(a => a.tabIndex = show ? 0 : -1);
    });
    forms.forEach(f => io.observe(f));
  })();

  fetch("home.json").then(r => { if (!r.ok) throw 0; return r.json(); }).then(h => {
    H = h; for (const [t, row] of Object.entries(h.v)) { const o = {}; h.f.forEach((k, i) => { o[k] = row[i]; }); IDX[t] = o; }
    ticker(); wireDemo();
    setInterval(() => fetch("home.json", { cache: "no-store" }).then(r => r.json()).then(h2 => { H = h2; IDX = {}; for (const [t, row] of Object.entries(h2.v)) { const o = {}; h2.f.forEach((k, i) => { o[k] = row[i]; }); IDX[t] = o; } ticker(); }).catch(() => {}), 5 * 60 * 1000);
  }).catch(() => {
    if ($("tkrail")) $("tkrail").innerHTML = `<ul><li><a href="app"><span class="dot off"></span>Today's ratings are in the rankings ›</a></li></ul>`;
    $("dcard").innerHTML = `<p class="mut">Today's scores are in the <a href="app">rankings</a>.</p>`;
  });
})();
