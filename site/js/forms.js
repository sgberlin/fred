// Keel forms: spam protection without a CAPTCHA.
const KEEL_FORMS_URL = (document.currentScript && document.currentScript.src) || new URL("js/forms.js", document.baseURI).href;
// 1. A hidden "website" field that people never see but form-filling bots do (honeypot).
// 2. A signed challenge from the server that expires, so a form can't be replayed or posted blind.
// 3. A small proof of work: the browser quietly does about a quarter-second of arithmetic while you type,
//    which costs a person nothing and makes sending thousands of fake sign-ups expensive.
// 4. On the server: rate limits per address and per email, and a confirmation link before anything is kept.
(() => {
  // ---- SHA-256 (synchronous, for short strings) ----
  const K = new Uint32Array([0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2]);
  const W = new Uint32Array(64);
  function sha256first(str) { // returns the first 32 bits of SHA-256(str), enough to count leading zero bits
    const bytes = new TextEncoder().encode(str), l = bytes.length, n = ((l + 9 + 63) >> 6) << 6, m = new Uint8Array(n);
    m.set(bytes); m[l] = 0x80; const bits = l * 8; m[n - 4] = bits >>> 24; m[n - 3] = bits >>> 16; m[n - 2] = bits >>> 8; m[n - 1] = bits;
    let h0 = 0x6a09e667, h1 = 0xbb67ae85, h2 = 0x3c6ef372, h3 = 0xa54ff53a, h4 = 0x510e527f, h5 = 0x9b05688c, h6 = 0x1f83d9ab, h7 = 0x5be0cd19;
    for (let o = 0; o < n; o += 64) {
      for (let i = 0; i < 16; i++) W[i] = (m[o + i * 4] << 24) | (m[o + i * 4 + 1] << 16) | (m[o + i * 4 + 2] << 8) | m[o + i * 4 + 3];
      for (let i = 16; i < 64; i++) {
        const a = W[i - 15], b = W[i - 2];
        const s0 = ((a >>> 7) | (a << 25)) ^ ((a >>> 18) | (a << 14)) ^ (a >>> 3);
        const s1 = ((b >>> 17) | (b << 15)) ^ ((b >>> 19) | (b << 13)) ^ (b >>> 10);
        W[i] = (W[i - 16] + s0 + W[i - 7] + s1) | 0;
      }
      let a = h0, b = h1, c = h2, d = h3, e = h4, f = h5, g = h6, h = h7;
      for (let i = 0; i < 64; i++) {
        const S1 = ((e >>> 6) | (e << 26)) ^ ((e >>> 11) | (e << 21)) ^ ((e >>> 25) | (e << 7));
        const t1 = (h + S1 + ((e & f) ^ (~e & g)) + K[i] + W[i]) | 0;
        const S0 = ((a >>> 2) | (a << 30)) ^ ((a >>> 13) | (a << 19)) ^ ((a >>> 22) | (a << 10));
        const t2 = (S0 + ((a & b) ^ (a & c) ^ (b & c))) | 0;
        h = g; g = f; f = e; e = (d + t1) | 0; d = c; c = b; b = a; a = (t1 + t2) | 0;
      }
      h0 = (h0 + a) | 0; h1 = (h1 + b) | 0; h2 = (h2 + c) | 0; h3 = (h3 + d) | 0; h4 = (h4 + e) | 0; h5 = (h5 + f) | 0; h6 = (h6 + g) | 0; h7 = (h7 + h) | 0;
    }
    return h0 >>> 0;
  }
  // find a nonce so SHA-256(challenge:nonce) starts with `bits` zero bits; works in slices so the page never stutters
  function solve(ch, bits) {
    const lim = 2 ** (32 - bits);
    return new Promise(res => {
      let nonce = 0;
      const step = () => {
        const end = nonce + 4000;
        for (; nonce < end; nonce++) if (sha256first(ch + ":" + nonce) < lim) return res(nonce);
        setTimeout(step, 0);
      };
      step();
    });
  }

  // ---- talking to the account server ----
  let CFG = null;
  // config.json sits at the site root; this script is in /js/, so resolve from here (works on pages in folders too)
  const cfg = () => CFG || (CFG = fetch(new URL("../config.json", KEEL_FORMS_URL), { cache: "no-store" }).then(r => r.ok ? r.json() : {}).catch(() => ({})));
  async function api(path, body, method) {
    const c = await cfg();
    if (!c.api) throw Object.assign(new Error("offline"), { code: "noapi" });
    const r = await fetch(c.api.replace(/\/$/, "") + "/" + path, {
      method: method || (body ? "POST" : "GET"), credentials: "include",
      headers: body ? { "Content-Type": "application/json", "X-Keel": "1" } : { "X-Keel": "1" },
      body: body ? JSON.stringify(body) : undefined
    });
    let j = {}; try { j = await r.json(); } catch (e) {}
    if (!r.ok) throw Object.assign(new Error(j.error || "Something went wrong. Please try again."), { code: j.code || r.status });
    return j;
  }
  // a fresh, solved challenge; started as soon as someone shows interest in a form
  let pending = null, pendingAt = 0;
  function prepare() {
    if (pending && Date.now() - pendingAt < 20 * 60 * 1000) return pending;
    pendingAt = Date.now();
    pending = api("challenge").then(async c => ({ ts: c.ts, ch: c.ch, sig: c.sig, nonce: await solve(c.ch, c.bits) }))
      .catch(e => { pending = null; throw e; });
    return pending;
  }
  async function submit(path, data) {
    const proof = await prepare();
    pending = null;                     // a challenge is good for one submission
    try { return await api(path, Object.assign({}, data, proof)); }
    catch (e) {
      // The server refuses a form sent within a second of its challenge (bots are that fast; so is autofill).
      // It hasn't used the challenge yet, so wait a moment and send the same form again.
      if (e.code !== "fast") throw e;
      await new Promise(r => setTimeout(r, 1300));
      return api(path, Object.assign({}, data, proof));
    }
  }
  const validEmail = v => /^[^\s@]{1,64}@[^\s@]{1,190}\.[a-z]{2,24}$/i.test(v) && v.length <= 254;
  const ref = () => { const r = window.KeelStore?.get("ref", null); return r && Date.now() - r.t < 30 * 864e5 ? r.c : ""; };


  // after sign-up: type the 6-digit code from the email right here (the email's button works too)
  function askCode(form, email) {
    const m = msgEl(form); if (!m) return;
    m.className = "fmsg ok";
    m.innerHTML = "";
    const p = document.createElement("p"); p.style.margin = "0 0 8px";
    p.textContent = `We emailed a 6-digit code to ${email}. Type it here, or tap the button in the email.`;
    const f = document.createElement("form"); f.className = "codef"; f.noValidate = true;
    f.innerHTML = '<label class="sr" for="kcode">6-digit code</label><input id="kcode" name="code" autocomplete="one-time-code" inputmode="numeric" pattern="[0-9 ]*" maxlength="7" placeholder="123 456" required><button class="cta" type="submit">Sign in</button><button type="button" class="linkish" data-again>Use a different email</button>';
    const e2 = document.createElement("p"); e2.className = "fmsg"; e2.setAttribute("role", "status");
    m.append(p, f, e2);
    const inp = f.querySelector("input"); inp.focus({ preventScroll: true });
    let busy = false;
    const go = async () => {
      const code = inp.value.replace(/\D/g, "");
      if (code.length !== 6 || busy) { if (code.length !== 6) { e2.className = "fmsg err"; e2.textContent = "Enter all 6 digits."; } return; }
      busy = true; e2.className = "fmsg"; e2.textContent = "Checking…";
      try {
        const j = await api("code", { email, code });
        e2.className = "fmsg ok"; e2.textContent = "You're in. Opening Keel…";
        const next = new URL(j.next || "/app#account", location.href);
        if (next.pathname === location.pathname) { location.hash = next.hash; location.reload(); } else location.href = next.href;
      } catch (err) { e2.className = "fmsg err"; e2.textContent = err.message; inp.select(); }
      finally { busy = false; }
    };
    f.addEventListener("submit", ev => { ev.preventDefault(); ev.stopPropagation(); go(); });
    inp.addEventListener("input", () => { if (inp.value.replace(/\D/g, "").length === 6) go(); });
    f.querySelector("[data-again]").addEventListener("click", () => { m.innerHTML = ""; form.querySelector('input[type="email"]')?.focus(); });
  }

  window.KeelAPI = { api, submit, prepare, validEmail, ref, cfg, _solve: solve, _sha: sha256first };

  // ---- sign-up forms (data-form="signup") and the contact form (data-form="contact") ----
  function msgEl(form) { let m = form.nextElementSibling; while (m && !m.classList.contains("fmsg")) m = m.nextElementSibling; return m || form.querySelector(".fmsg"); }
  function say(form, text, kind) { const m = msgEl(form); if (!m) return; m.className = "fmsg" + (kind ? " " + kind : ""); m.textContent = text; }
  document.addEventListener("focusin", e => { const f = e.target.closest("form[data-form]"); if (f) prepare().catch(() => {}); });
  document.addEventListener("submit", async e => {
    const form = e.target.closest("form[data-form]"); if (!form || e.target.classList.contains("codef")) return;
    e.preventDefault();
    const kind = form.dataset.form, btn = form.querySelector('button[type="submit"]'), fd = new FormData(form);
    const email = String(fd.get("email") || "").trim();
    if (!validEmail(email)) { say(form, "Please enter a valid email address.", "err"); form.querySelector('[name="email"]')?.focus(); return; }
    if (kind === "contact" && String(fd.get("message") || "").trim().length < 10) { say(form, "Please write a little more so we can help.", "err"); return; }
    const label = btn ? btn.textContent : ""; if (btn) { btn.disabled = true; btn.textContent = "Sending…"; }
    say(form, "", "");
    try {
      if (kind === "signup") {
        const plan = sessionStorage.getItem("keel-plan") || "", bill = sessionStorage.getItem("keel-bill") || "year";
        await submit("signup", { email, website: fd.get("website") || "", ref: ref(), plan, bill, next: form.dataset.next || "" });
        try { sessionStorage.removeItem("keel-plan"); } catch (e) {}
        form.reset();
        askCode(form, email);
      } else {
        await submit("contact", { email, name: String(fd.get("name") || "").slice(0, 120), topic: String(fd.get("topic") || ""), message: String(fd.get("message") || "").slice(0, 5000), website: fd.get("website") || "" });
        say(form, "Thanks, your message is on its way. We'll reply by email.", "ok");
        form.reset();
      }
    } catch (err) {
      if (err.code === "noapi") say(form, kind === "signup"
        ? "Accounts open when Keel moves to keelratings.com, very soon. Everything on the site is free in the meantime, no sign-up needed."
        : "The contact form opens when Keel moves to keelratings.com. Until then, email info@keelratings.com.", "err");
      else say(form, err.message || "Something went wrong. Please try again.", "err");
    } finally { if (btn) { btn.disabled = false; btn.textContent = label; } }
  });
})();
