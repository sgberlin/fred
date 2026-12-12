// /status: renders status.json (written on every data update) and the hourly job's last run from /api/status.
(() => {
  const $ = id => document.getElementById(id);
  const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const when = iso => {
    if (!iso) return "never";
    const t = new Date(iso), mins = Math.round((Date.now() - t) / 60000);
    const abs = t.toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZone: "America/New_York" }) + " ET";
    const ago = mins < 60 ? `${Math.max(mins, 0)} min ago` : mins < 2880 ? `${Math.round(mins / 60)} h ago` : `${Math.round(mins / 1440)} days ago`;
    return `${abs} <span class="mut">(${ago})</span>`;
  };
  const day = iso => iso && iso.length <= 10 ? new Date(iso + "T12:00:00").toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" }) : null;
  fetch("status.json", { cache: "no-store" }).then(r => r.json()).then(S => {
    const rows = S.sources.map(r => {
      const last = r.last && /T00:00:00/.test(r.last) ? esc(day(r.last.slice(0, 10))) : when(r.last);
      return `<tr><td><b>${esc(r.name)}</b><br><span class="mut">${esc(r.what)}.<br>${esc(r.source)}, ${esc(r.every)}.</span></td><td>${last}</td>`
        + `<td style="white-space:nowrap"><b class="${r.ok ? "ok" : "late"}">${r.ok ? "On time" : "Late"}</b></td></tr>`;
    });
    $("sttab").tBodies[0].innerHTML = rows.join("");
    const late = S.sources.filter(r => !r.ok).map(r => r.name);
    // the status file itself comes from the last update: if updates stopped, say so
    const age = (Date.now() - new Date(S.asOf)) / 60000, stale = S.open ? age > 60 : age > 24 * 60;
    $("stsum").innerHTML = (stale ? `<b class="late">Updates are behind.</b> The last data update ran ${when(S.asOf)}. ` : `<b class="ok">Updating normally.</b> Last checked ${when(S.asOf)}. `)
      + (late.length ? `Late: ${esc(late.join(", "))}.` : "Every source is on time.");
  }).catch(() => { $("stsum").textContent = "The status file didn't load. Try again in a minute."; });
  fetch("api/status", { cache: "no-store" }).then(r => r.json()).then(j => {
    const m = j.cronMinutesAgo;
    $("stcron").innerHTML = m == null ? "The hourly job hasn't reported yet."
      : `The hourly job (alerts, the Monday email, reminders) last ran ${when(j.cronLastRun)}. ` + (m <= 75 ? '<b class="ok">On time.</b>' : '<b class="late">Late.</b>');
  }).catch(() => { $("stcron").textContent = "The accounts service didn't answer. Try again in a minute."; });
})();
