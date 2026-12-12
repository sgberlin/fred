// Google Tag Manager (it runs Keel's Google Analytics), on keelratings.com only. Loaded in every page's <head> by
// pages.py; the script policy in .htaccess allows Google's tag and analytics hosts.
// - Advertising features are always off (no ad cookies, no ad personalization).
// - In browsers set to a European time zone analytics runs without cookies (Google's consent mode), so no banner is needed.
// - A browser sending Global Privacy Control, or anyone who turns analytics off on the Privacy page, gets no Tag
//   Manager at all. The choice is kept in this browser (localStorage "keel-analytics").
(() => {
  const ID = "GTM-KJF5RSJM", KEY = "keel-analytics";
  const GPC = navigator.globalPrivacyControl === true;
  const chosenOff = () => { try { return localStorage.getItem(KEY) === "off"; } catch (e) { return false; } };
  const live = location.hostname === "keelratings.com";
  // Europe is judged by the browser's time zone (no location lookup); Google's own region setting turned cookies off everywhere.
  let EUROPE = false;
  try { EUROPE = /^(Europe\/|Atlantic\/(Canary|Madeira|Azores|Reykjavik|Faroe))/.test(Intl.DateTimeFormat().resolvedOptions().timeZone || ""); } catch (e) {}
  let loaded = false;
  function gtag() { (window.dataLayer = window.dataLayer || []).push(arguments); }

  if (live && !GPC && !chosenOff()) {
    loaded = true;
    gtag("consent", "default", { ad_storage: "denied", ad_user_data: "denied", ad_personalization: "denied", analytics_storage: EUROPE ? "denied" : "granted" });
    gtag("set", "ads_data_redaction", true);
    gtag("js", new Date());
    const s = document.createElement("script"); s.async = true; s.src = "https://www.googletagmanager.com/gtm.js?id=" + ID;
    document.head.appendChild(s);
  }

  // Privacy page: "Analytics in this browser: on/off" with a switch
  function clearCookies() {
    document.cookie.split(";").map(c => c.trim().split("=")[0]).filter(n => /^_ga|^_gid$|^_gat/.test(n)).forEach(n => {
      for (const d of ["", "; domain=" + location.hostname, "; domain=." + location.hostname])
        document.cookie = n + "=; Max-Age=0; path=/" + d;
    });
  }
  function show() {
    const off = GPC || chosenOff();
    document.querySelectorAll("[data-analytics-state]").forEach(e => {
      e.textContent = GPC ? "Off in this browser, because it sends a Global Privacy Control signal." : off ? "Off in this browser." : "On in this browser.";
    });
    document.querySelectorAll("[data-analytics]").forEach(b => { b.hidden = GPC; b.textContent = off ? "Turn analytics back on" : "Turn analytics off"; });
  }
  document.addEventListener("click", e => {
    const b = e.target.closest("[data-analytics]"); if (!b) return;
    e.preventDefault();
    try { if (chosenOff()) localStorage.removeItem(KEY); else { localStorage.setItem(KEY, "off"); if (loaded) gtag("consent", "update", { analytics_storage: "denied" }); clearCookies(); } } catch (err) {}
    show();
  });
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", show); else show();
})();
