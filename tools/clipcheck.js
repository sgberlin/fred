// Finds text that is cut off: HTML text that overflows a box which hides overflow (unless it
// ends in an ellipsis on purpose), and SVG text that runs past the edge of its chart.
() => {
  const out = [];
  const name = el => (el.id ? "#" + el.id : el.tagName.toLowerCase() + (el.className && typeof el.className === "string" ? "." + el.className.trim().split(/\s+/).join(".") : ""));
  const path = el => { const p = []; for (let e = el; e && e !== document.body && p.length < 4; e = e.parentElement) p.unshift(name(e)); return p.join(" > "); };
  for (const el of document.querySelectorAll("body *")) {
    if (el.closest("svg") || !el.offsetParent && getComputedStyle(el).position !== "fixed") continue;
    const cs = getComputedStyle(el);
    if (!/(hidden|clip)/.test(cs.overflowX + cs.overflow)) continue;
    if (cs.textOverflow === "ellipsis") continue;
    if (el.scrollWidth > el.clientWidth + 1 && el.textContent.trim()) {
      // a scrolling container is fine; a clipped one is not
      if (/(auto|scroll)/.test(cs.overflowX)) continue;
      out.push({ kind: "html", where: path(el), text: el.textContent.trim().slice(0, 40), over: el.scrollWidth - el.clientWidth });
    }
  }
  for (const t of document.querySelectorAll("svg text")) {
    const svg = t.ownerSVGElement; if (!svg) continue;
    const sb = svg.getBoundingClientRect(), tb = t.getBoundingClientRect();
    if (!tb.width) continue;
    const over = Math.max(sb.left - tb.left, tb.right - sb.right, sb.top - tb.top, tb.bottom - sb.bottom);
    if (over > 1 && getComputedStyle(svg).overflow !== "visible") out.push({ kind: "svg", where: path(svg), text: t.textContent.slice(0, 40), over: Math.round(over) });
    // also: text past the visible card even when the svg allows overflow
    const box = svg.closest(".box,.card,.panel,.sec,.drawer .panel2");
    if (box) { const bb = box.getBoundingClientRect(); const o2 = Math.max(bb.left - tb.left, tb.right - bb.right); if (o2 > 1) out.push({ kind: "svg-out-of-card", where: path(svg), text: t.textContent.slice(0, 40), over: Math.round(o2) }); }
  }
  return out;
}
