() => {
  const sels = ['.rt','.rt b','.tags span','.btn2','.btnp','.pill','.tog button','.on-tag','nav a','.pager button','.more','.star','.dh .x','.ring span i','.logo'];
  const out = {};
  for (const sel of sels) {
    let worstX = 0, worstY = 0, n = 0, heights = new Set(), ex = null;
    for (const el of document.querySelectorAll(sel)) {
      const r = el.getBoundingClientRect(); if (!r.width) continue;
      const range = document.createRange(); range.selectNodeContents(el);
      const rects = [...range.getClientRects()].filter(q=>q.width>0);
      if (!rects.length) continue;
      const L=Math.min(...rects.map(q=>q.left)),R=Math.max(...rects.map(q=>q.right)),T=Math.min(...rects.map(q=>q.top)),B=Math.max(...rects.map(q=>q.bottom));
      const cs=getComputedStyle(el), bl=parseFloat(cs.borderLeftWidth), br=parseFloat(cs.borderRightWidth);
      const dx = Math.abs((L-r.left-bl)-(r.right-br-R)), dy = Math.abs((T-r.top)-(r.bottom-B));
      // only count horizontal asymmetry for centered content
      const jc = cs.justifyContent, centered = /center/.test(jc) || cs.display.includes('grid');
      const hasB = sel==='.rt' && el.querySelector(':scope>b');
      if (centered && !hasB && dx>worstX){worstX=dx; ex=el.textContent.trim().slice(0,20);}
      if (dy>worstY) worstY=dy;
      heights.add(Math.round(r.height)); n++;
    }
    out[sel] = {n, worstX:+worstX.toFixed(1), worstY:+worstY.toFixed(1), heights:[...heights].sort((a,b)=>a-b), ex};
  }
  out.fonts = ['Instrument Sans','Instrument Serif'].map(f=>document.fonts.check(`16px "${f}"`));
  return out;
}
