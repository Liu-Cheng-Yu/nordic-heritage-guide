/* API 用戶端：統一處理 Token、防重複送出（X-Request-Id）、斷網時改用離線資料包。 */
const API = (() => {
  const PACK_KEY = "offline_pack_v1";
  let pack = null;
  try { pack = JSON.parse(localStorage.getItem(PACK_KEY) || "null"); } catch (e) { pack = null; }

  function token() { return localStorage.getItem("token") || ""; }
  function rid() { return Date.now().toString(36) + Math.random().toString(36).slice(2, 8); }

  async function req(method, path, body, opts = {}) {
    const headers = { "Content-Type": "application/json" };
    if (token()) headers.Authorization = "Bearer " + token();
    if (method === "POST") headers["X-Request-Id"] = opts.requestId || rid();
    let res;
    try {
      res = await fetch(path, { method, headers, body: body ? JSON.stringify(body) : undefined });
    } catch (e) {
      if (method === "GET") {
        const off = offline(path);
        if (off !== undefined) { setOnline(false); return off; }
      }
      setOnline(false);
      throw new Error(t("net_err"));
    }
    setOnline(true);
    let data = null;
    const ct = res.headers.get("Content-Type") || "";
    data = ct.includes("json") ? await res.json() : await res.text();
    if (!res.ok) {
      if (res.status === 401 && token() && !path.startsWith("/api/auth")) localStorage.removeItem("token");
      const err = new Error((data && data.error) || res.statusText);
      err.status = res.status;
      throw err;
    }
    return data;
  }

  function setOnline(on) {
    document.dispatchEvent(new CustomEvent("netstatus", { detail: on && navigator.onLine }));
  }

  async function refreshPack() {
    try {
      const p = await req("GET", "/api/offline-pack");
      if (p && p.places) {
        pack = p;
        localStorage.setItem(PACK_KEY, JSON.stringify(p));
      }
    } catch (e) { /* 離線時保留舊資料包 */ }
  }

  /* ---------- 離線查詢（Sequence Diagram 步驟 7：讀取本機靜態預設資料） ---------- */
  function offline(path) {
    if (!pack) return undefined;
    const u = new URL(path, location.origin);
    const q = Object.fromEntries(u.searchParams.entries());
    const p = u.pathname;
    if (p === "/api/countries") return pack.countries;
    if (p === "/api/exchange-rates") return pack.exchange_rates || { base: "TWD", to_twd: { DKK: 4.65, NOK: 2.95, SEK: 3.05, EUR: 34.7, ISK: 0.23 }, provider: "offline", origin: "offline", country_ccy: { DK: "DKK", NO: "NOK", SE: "SEK", FI: "EUR", IS: "ISK" } };
    if (p === "/api/places") {
      const kw = (q.q || "").toLowerCase();
      return pack.places.filter(x =>
        (!q.country || x.country === q.country) && (!q.category || x.category === q.category) &&
        (!q.unesco || x.unesco) &&
        (!kw || [x.name_zh, x.name_en, x.name_local, x.city_zh, x.city_en, x.summary_zh, x.summary_en, (x.tags || []).join(" "),
          ...(x.histories || []).map(h => h.title_zh + h.content_zh + h.title_en + h.content_en)].join(" ").toLowerCase().includes(kw))
      ).map(x => Object.assign({}, x, { info_status: x.verified_at ? "verified" : "unverified" }));
    }
    let m = p.match(/^\/api\/places\/([\w-]+)$/);
    if (m) { const x = pack.places.find(y => y.id === m[1]); return x ? Object.assign({ info_status: x.verified_at ? "verified" : "unverified", country_info: pack.countries.find(c => c.code === x.country) }, x) : undefined; }
    m = p.match(/^\/api\/places\/([\w-]+)\/media$/);
    if (m) return { image: "", thumbnail: "", origin: "offline" };
    m = p.match(/^\/api\/places\/([\w-]+)\/weather$/);
    if (m) return { origin: "offline" };
    m = p.match(/^\/api\/places\/([\w-]+)\/guide$/);
    if (m) {
      const x = pack.places.find(y => y.id === m[1]);
      if (!x) return undefined;
      const lang = q.lang || LANG;
      const parts = [lang === "en" ? `Welcome to ${x.name_en}. ${x.summary_en || x.summary_zh}` : `歡迎來到${x.city_zh}的${x.name_zh}。${x.summary_zh}`];
      (x.histories || []).forEach(h => parts.push(lang === "en" ? `[${h.year_range}] ${h.title_en}: ${h.content_en}` : `【${h.year_range}】${h.title_zh}：${h.content_zh}`));
      return { text: parts.join("\n\n"), provider: "offline-template", sources: [x.source_url], lang };
    }
    return undefined;
  }

  return {
    get: (p) => req("GET", p),
    post: (p, b, o) => req("POST", p, b, o),
    put: (p, b) => req("PUT", p, b),
    del: (p) => req("DELETE", p),
    refreshPack,
    token,
    hasPack: () => !!pack,
  };
})();

/* 防止重複送出：按鈕執行期間停用並顯示「處理中」 */
async function withBusy(btn, fn) {
  if (btn.dataset.busy === "1") { toast(t("dup")); return; }
  btn.dataset.busy = "1";
  const old = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span>' + old;
  try { return await fn(); }
  catch (e) { toast(e.message || String(e), true); }
  finally { btn.dataset.busy = "0"; btn.disabled = false; btn.innerHTML = old; }
}

function esc(s) {
  return String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function toast(msg, isErr) {
  const el = document.getElementById("toast");
  if (!el) return alert(msg);
  el.textContent = msg;
  el.className = "toast show" + (isErr ? " err" : "");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => (el.className = "toast"), 3200);
}
function fmtDist(m) { return m >= 1000 ? (m / 1000).toFixed(1) + " " + t("km") : Math.round(m) + " " + t("m"); }
function fmtDur(s) {
  const mins = Math.round(s / 60);
  return mins >= 60 ? Math.floor(mins / 60) + " " + t("hr") + " " + (mins % 60) + " " + t("min") : mins + " " + t("min");
}
