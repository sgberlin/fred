// The owner's members page (/admin): reads /api/admin, which answers only for the owner's account.
(() => {
  const $ = id => document.getElementById(id);
  const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const fmtD = t => t ? new Date(t * 1000).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric", timeZone: "America/New_York" }) : "";
  const ago = t => { if (!t) return "never"; const m = (Date.now() / 1000 - t) / 60; return m < 60 ? "just now" : m < 1440 ? Math.round(m / 60) + "h ago" : Math.round(m / 1440) + "d ago"; };
  const money = n => "$" + (Math.round(n * 100) / 100).toLocaleString("en-US", { minimumFractionDigits: n % 1 ? 2 : 0, maximumFractionDigits: 2 });
  let D = null, filter = "all", q = "", sortK = "joined", sortDir = -1;

  function plan(u) {
    if (u.kind === "paying") {
      const per = u.interval === "month" ? "month" : "year";
      const amt = u.amount != null ? money(u.amount) : "";
      let s = `<span class="chip paying">Pro ${amt}/${per}</span>`;
      if (u.amount != null && Math.round(u.amount) === 79 && per === "year") s += ` <span class="chip">founding</span>`;
      if (u.status === "past_due") s += ` <span class="chip warn">payment failed</span>`;
      if (u.cancelling) s += ` <span class="chip warn">cancels ${fmtD(u.periodEnd)}</span>`;
      return s;
    }
    if (u.kind === "trial") return `<span class="chip trial">Trial to ${fmtD(u.proUntil)}</span>`;
    return `<span class="chip">Free</span>`;
  }
  const rank = u => u.kind === "paying" ? 3 : u.kind === "trial" ? 2 : 1;
  const COLS = [
    ["email", "Email", u => esc(u.email), u => u.email],
    ["plan", "Plan", plan, rank],
    ["joined", "Joined", u => fmtD(u.joined), u => u.joined],
    ["lastActive", "Last active", u => ago(u.lastActive), u => u.lastActive],
    ["watch", "Watchlist", u => u.watch || "", u => u.watch, "num"],
    ["devices", "Devices", u => u.devices || "", u => u.devices, "num"],
    ["invited", "Invited", u => u.invited || "", u => u.invited, "num"],
    ["emails", "Emails", u => [u.monday ? "Monday" : "", u.alerts ? "alerts" : ""].filter(Boolean).join(", ") || '<span class="mut">none</span>', u => (u.monday ? 2 : 0) + (u.alerts ? 1 : 0)],
    ["list", "Pro list", u => u.waitlist ? "yes" : "", u => u.waitlist ? 1 : 0],
    ["stripe", "Stripe", u => u.stripe ? `<a href="https://dashboard.stripe.com/customers/${encodeURIComponent(u.stripe)}" target="_blank" rel="noopener">open</a>` : "", u => u.stripe ? 1 : 0],
  ];
  const FILTERS = [["all", "All"], ["paying", "Paying"], ["trial", "Trial"], ["free", "Free"], ["waitlist", "Pro list"], ["cancelling", "Cancelling"]];

  function rows() {
    let r = D.users.filter(u => filter === "all" || (filter === "waitlist" ? u.waitlist : filter === "cancelling" ? u.cancelling : u.kind === filter));
    if (q) r = r.filter(u => u.email.toLowerCase().includes(q));
    const c = COLS.find(c => c[0] === sortK);
    return r.sort((a, b) => { const x = c[3](a), y = c[3](b); return (x > y ? 1 : x < y ? -1 : 0) * sortDir; });
  }
  function draw() {
    const s = D.summary;
    const tiles = [
      [s.total, "accounts"], [s.paying, `paying: ${s.monthly} monthly, ${s.yearly} yearly${s.founding ? ` (${s.founding} founding)` : ""}${s.cancelling ? ` · ${s.cancelling} cancelling` : ""}${s.pastDue ? ` · ${s.pastDue} payment failed` : ""}`], [money(s.mrr), "monthly revenue (MRR)"],
      [s.trial, "on a free trial"], [s.free, "free"], [s.waitlist, "on the Pro list"], [s.new7, `new this week · ${s.new30} in 30 days`], [s.active7, "active in the last 7 days"],
    ];
    const r = rows();
    $("out").innerHTML = `<div class="tiles">${tiles.map(t => `<div class="tile"><b>${t[0]}</b><span>${t[1]}</span></div>`).join("")}</div>
      <div class="bar">${FILTERS.map(f => `<button data-f="${f[0]}" aria-pressed="${filter === f[0]}">${f[1]}</button>`).join("")}
        <input id="q" type="search" placeholder="Search email" value="${esc(q)}" aria-label="Search email"><span class="mut" style="font-size:13px">${r.length} shown</span></div>
      <div class="tbl"><table><thead><tr>${COLS.map(c => `<th data-k="${c[0]}"${c[0] === sortK ? ` aria-sort="${sortDir > 0 ? "ascending" : "descending"}"` : ""}${c[4] ? ' style="text-align:right"' : ""}>${c[1]}</th>`).join("")}</tr></thead>
      <tbody>${r.map(u => `<tr>${COLS.map(c => `<td${c[4] ? ' class="num"' : ""}>${c[2](u)}</td>`).join("")}</tr>`).join("") || `<tr><td colspan="${COLS.length}" class="mut">No accounts match.</td></tr>`}</tbody></table></div>
      <p class="note">Pro ${D.proOpen ? "is open" : "is not open yet"}${D.announced ? "" : " (not announced yet)"}${D.foundingUntil ? ` · founding price until ${new Date(D.foundingUntil + "T12:00:00").toLocaleDateString("en-US", { month: "long", day: "numeric", year: "numeric" })}` : ""}. MRR counts yearly plans as a twelfth a month. Updated ${new Date(D.asOf * 1000).toLocaleString("en-US", { timeZone: "America/New_York", dateStyle: "medium", timeStyle: "short" })} New York time. This list is private: please don't share it.</p>`;
    document.querySelectorAll("[data-f]").forEach(b => b.onclick = () => { filter = b.dataset.f; draw(); });
    document.querySelectorAll("th[data-k]").forEach(th => th.onclick = () => { const k = th.dataset.k; sortDir = k === sortK ? -sortDir : (k === "email" ? 1 : -1); sortK = k; draw(); });
    const qi = $("q"); qi.oninput = () => { q = qi.value.trim().toLowerCase(); const pos = qi.selectionStart; draw(); const n = $("q"); n.focus(); n.setSelectionRange(pos, pos); };
  }
  function csv() {
    const head = ["email", "plan", "price", "billing", "status", "cancelling", "period_end", "trial_until", "joined", "last_active", "watchlist", "devices", "invited", "monday_email", "alerts", "pro_list"];
    const iso = t => t ? new Date(t * 1000).toISOString().slice(0, 10) : "";
    const lines = [head.join(",")].concat(D.users.map(u => [u.email, u.kind, u.amount ?? "", u.interval, u.status, u.cancelling, iso(u.periodEnd), iso(u.proUntil), iso(u.joined), iso(u.lastActive), u.watch, u.devices, u.invited, u.monday, u.alerts, u.waitlist]
      .map(v => { v = String(v ?? ""); if (/^[=+\-@]/.test(v)) v = "'" + v; return /[",\n]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v; }).join(",")));
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([lines.join("\n")], { type: "text/csv" }));
    a.download = `keel-members-${new Date().toISOString().slice(0, 10)}.csv`; a.click();
  }
  async function load() {
    try {
      const r = await fetch("api/admin", { credentials: "same-origin", headers: { Accept: "application/json" } });
      if (r.status === 401) { $("out").innerHTML = `<div class="msg"><p style="margin-top:0">Sign in first, with your owner account.</p><a class="btn" href="app#account">Sign in</a><p class="note">Then come back to this page.</p></div>`; return; }
      if (r.status === 403) { $("out").innerHTML = `<div class="msg"><p style="margin:0">This page is only for the site owner.</p></div>`; return; }
      D = await r.json(); if (!D.ok) throw 0;
      $("csv").hidden = $("reload").hidden = false; draw();
    } catch (e) { $("out").innerHTML = `<div class="msg"><p style="margin:0">Couldn't load the members list. Please try again.</p></div>`; }
  }
  $("csv").onclick = csv; $("reload").onclick = load; load();
})();
