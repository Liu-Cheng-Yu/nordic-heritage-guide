/* TouristUI + AudioMapView + 懸浮可拖移 Gemini AI 助手（無框架、無建置步驟） */
(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  const S = {
    countries: [], all: [], list: [], country: "", category: "", unesco: false, q: "", near: null,
    user: null, health: null, fx: null, pos: null, customOrigin: null, scanImg: null, media: {}, current: null,
    view: "explore", aiOpen: false, aiInited: false,
    trip: JSON.parse(localStorage.getItem("trip") || "[]"), lastRoute: null, editingTripId: null,
  };
  let bigMap = null, tripMap = null, detailMap = null, routeLayer = null, wikiLayer = null, aiMapLayer = null;

  /* ---------------- 共用 ---------------- */
  function applyI18n() {
    document.documentElement.lang = LANG === "en" ? "en" : "zh-Hant";
    $$("[data-i18n]").forEach(el => (el.textContent = t(el.dataset.i18n)));
    $$("[data-i18n-ph]").forEach(el => (el.placeholder = t(el.dataset.i18nPh)));
    $("#langBtn").textContent = LANG === "en" ? "中文" : "EN";
    document.title = t("app_title");
    renderAiQuick();
    updateAiCtx();
  }
  function switchView(name) {
    S.view = name;
    $$(".view").forEach(v => v.classList.toggle("active", v.id === "view-" + name));
    $$(".tab").forEach(b => b.classList.toggle("active", b.dataset.view === name));
    if (name === "map") initBigMap();
    if (name === "trip") renderTrip();
    if (name === "me") renderMe();
    updateAiCtx();
    window.scrollTo(0, 0);
  }
  function locate() {
    return new Promise((resolve, reject) => {
      if (!navigator.geolocation) return reject(new Error(t("gps_fail")));
      navigator.geolocation.getCurrentPosition(
        p => { S.pos = { lat: p.coords.latitude, lng: p.coords.longitude }; resolve(S.pos); },
        () => reject(new Error(t("gps_fail"))), { enableHighAccuracy: true, timeout: 10000, maximumAge: 60000 });
    });
  }
  function tiles(map) {
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    }).addTo(map);
  }
  function marker(p, cls) {
    return L.marker([p.lat, p.lng], { icon: L.divIcon({ className: "", html: `<div class="mk ${cls || p.country}"></div>`, iconSize: [26, 26], iconAnchor: [13, 26], popupAnchor: [0, -24] }) });
  }
  function statusBadge(p) {
    if (p.info_status === "verified") return `<span class="bdg ok">${t("verified_at")} ${esc(p.verified_at)}</span>`;
    return `<span class="bdg warn">${t(p.info_status === "stale" ? "stale" : "unverified")}</span>`;
  }
  function fxLine(code) {
    if (!S.fx || !S.fx.country_ccy) return "";
    const ccy = S.fx.country_ccy[code];
    const rate = ccy && S.fx.to_twd && S.fx.to_twd[ccy];
    return rate ? `1 ${ccy} ≈ NT$${rate}` : "";
  }
  const CAT_ICON = { castle: "🏰", palace: "👑", church: "⛪", museum: "🏛️", fortress: "🛡️", old_town: "🏘️", monument: "🗿", historic_site: "⚱️", architecture: "🏙️", nature_heritage: "🏔️" };

  // 縮圖載入並發節流（一次最多 3 個請求，避免塞爆免費隧道）
  const mediaQueue = [];
  let mediaActive = 0;
  function loadMedia(id) {
    if (S.media[id]) return Promise.resolve(S.media[id]);
    return new Promise(resolve => {
      mediaQueue.push({ id, resolve });
      drainMedia();
    });
  }
  function drainMedia() {
    while (mediaActive < 3 && mediaQueue.length) {
      const { id, resolve } = mediaQueue.shift();
      if (S.media[id]) { resolve(S.media[id]); continue; }
      mediaActive++;
      API.get(`/api/places/${id}/media`)
        .then(m => { S.media[id] = m; resolve(m); })
        .catch(() => { S.media[id] = { image: "" }; resolve(S.media[id]); })
        .finally(() => { mediaActive--; drainMedia(); });
    }
  }

  /* ---------------- 探索：查詢景點 + 國家即時資訊/匯率卡 ---------------- */
  function renderCountryBanner() {
    const el = $("#countryBanner");
    if (!S.country) { el.classList.add("hidden"); return; }
    const c = S.countries.find(x => x.code === S.country);
    if (!c) { el.classList.add("hidden"); return; }
    const fx = fxLine(c.code);
    el.classList.remove("hidden");
    el.innerHTML = `
      <div><b>${esc(LANG === "en" ? c.name_en : c.name_zh)}</b> · ${esc(LANG === "en" ? c.capital_en : c.capital_zh)} · ${esc(c.currency || "")}
        ${fx ? `<span class="fx-pill">💱 ${esc(fx)}</span>` : ""}</div>
      <div class="row">
        <span>🚨 ${esc(c.emergency || "112")}</span>
        ${c.tourism_url ? `<a href="${esc(c.tourism_url)}" target="_blank" rel="noopener">🌐 ${t("official_tourism")}</a>` : ""}
        ${c.transit_url ? `<a href="${esc(c.transit_url)}" target="_blank" rel="noopener">🚆 ${t("official_transit")}</a>` : ""}
      </div>`;
  }
  function renderFilters() {
    const chips = [`<button class="chip ${S.country ? "" : "active"}" data-c="">${t("all")}</button>`]
      .concat(S.countries.map(c => `<button class="chip ${S.country === c.code ? "active" : ""}" data-c="${c.code}">${esc(LANG === "en" ? c.name_en : c.name_zh)} <small>${c.place_count || ""}</small></button>`));
    $("#countryChips").innerHTML = chips.join("");
    renderCountryBanner();
    const cats = CATEGORY_NAMES[LANG];
    $("#catSel").innerHTML = `<option value="">${t("all_cat")}</option>` +
      Object.keys(cats).map(k => `<option value="${k}" ${S.category === k ? "selected" : ""}>${CAT_ICON[k] || ""} ${cats[k]}</option>`).join("");
  }
  async function search() {
    const qs = new URLSearchParams();
    if (S.q) qs.set("q", S.q);
    if (S.country) qs.set("country", S.country);
    if (S.category) qs.set("category", S.category);
    if (S.unesco) qs.set("unesco", "1");
    if (S.near) { qs.set("lat", S.near.lat); qs.set("lng", S.near.lng); }
    $("#placeList").innerHTML = `<p class="muted">${t("loading")}</p>`;
    try { S.list = await API.get("/api/places?" + qs.toString()); } catch (e) { S.list = []; toast(e.message, true); }
    renderList();
  }
  const io = "IntersectionObserver" in window ? new IntersectionObserver(entries => {
    entries.forEach(en => {
      if (!en.isIntersecting) return;
      io.unobserve(en.target);
      loadMedia(en.target.dataset.id).then(m => { if (m.thumbnail) en.target.style.backgroundImage = `url("${m.thumbnail}")`, en.target.textContent = ""; });
    });
  }, { rootMargin: "200px" }) : null;
  function renderList() {
    $("#resultCount").textContent = t("results", { n: S.list.length });
    if (!S.list.length) { $("#placeList").innerHTML = `<div class="card muted">${t("no_result")}</div>`; return; }
    $("#placeList").innerHTML = S.list.map(p => `
      <div class="pcard" data-open="${p.id}">
        <div class="thumb" data-id="${p.id}">${CAT_ICON[p.category] || "📍"}</div>
        <div class="info">
          <div class="title">${esc(pickLang(p, "name"))}</div>
          <div class="sub">${esc(pickLang(p, "city"))} · ${esc(catName(p.category))}${p.era ? " · " + esc(p.era) : ""}${p.distance_m != null ? " · " + fmtDist(p.distance_m) : ""}</div>
          <div class="sum">${esc(pickLang(p, "summary"))}</div>
          <div class="badges">${p.unesco ? `<span class="bdg unesco">UNESCO</span>` : ""}${statusBadge(p)}</div>
        </div>
      </div>`).join("");
    $$(".thumb", $("#placeList")).forEach(el => {
      const m = S.media[el.dataset.id];
      if (m && m.thumbnail) { el.style.backgroundImage = `url("${m.thumbnail}")`; el.textContent = ""; }
      else if (io) io.observe(el);
    });
  }

  /* ---------------- 懸浮可拖移 Gemini 風格 AI 助手（像 Google Maps 上的 Gemini） ---------------- */
  function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }
  function updateAiCtx() {
    const el = $("#aiCtx");
    if (!el) return;
    if (S.current && !$("#detail").classList.contains("hidden")) {
      el.textContent = "🏛️ " + pickLang(S.current, "name");
    } else if (S.view === "map") {
      el.textContent = LANG === "en" ? "🗺️ Map view" : "🗺️ 地圖視角";
    } else if (S.country) {
      const c = S.countries.find(x => x.code === S.country);
      el.textContent = "📍 " + (c ? (LANG === "en" ? c.name_en : c.name_zh) : S.country);
    } else {
      el.textContent = LANG === "en" ? "Nordic 5" : "北歐五國";
    }
  }
  function renderAiQuick() {
    const box = $("#aiQuick");
    if (!box) return;
    const qs = [t("ai_q1"), t("ai_q2"), t("ai_q3"), t("ai_q4")];
    box.innerHTML = qs.map(q => `<button class="chip" type="button" data-aiq="${esc(q)}">✦ ${esc(q)}</button>`).join("");
  }
  function getAiContext() {
    const ctx = { view: S.view, country: S.country || null, place_id: (S.current && !$("#detail").classList.contains("hidden")) ? S.current.id : null };
    if (S.view === "map" && bigMap) {
      const c = bigMap.getCenter();
      ctx.lat = c.lat; ctx.lng = c.lng;
    } else if (S.pos) {
      ctx.lat = S.pos.lat; ctx.lng = S.pos.lng;
    } else if (S.current) {
      ctx.lat = S.current.lat; ctx.lng = S.current.lng;
    }
    return ctx;
  }
  function appendAiMsg(role, html) {
    const box = $("#aiMsgs");
    const div = document.createElement("div");
    div.className = "ai-msg " + role;
    div.innerHTML = html;
    box.appendChild(div);
    box.scrollTop = box.scrollHeight;
    return div;
  }
  function toggleAiPanel(force) {
    S.aiOpen = force !== undefined ? force : !S.aiOpen;
    $("#aiPanel").classList.toggle("hidden", !S.aiOpen);
    $("#aiTip").classList.add("fade");
    if (S.aiOpen) {
      updateAiCtx();
      if (!S.aiInited) {
        S.aiInited = true;
        appendAiMsg("bot", esc(t("ai_welcome")));
      }
      setTimeout(() => $("#aiInput").focus(), 120);
    }
  }
  async function sendAiMessage(text) {
    const msg = (text != null ? text : $("#aiInput").value).trim();
    if (!msg) return;
    $("#aiInput").value = "";
    appendAiMsg("user", esc(msg));
    const thinking = appendAiMsg("bot", `<span class="spinner" style="border-color:rgba(42,111,151,.3);border-top-color:var(--blue)"></span>${t("loading")}`);
    $("#aiSend").disabled = true;
    try {
      const ctx = getAiContext();
      if (/附近|週邊|周邊|nearby|near me/i.test(msg) && ctx.lat == null) {
        const p = await locate().catch(() => null);
        if (p) { ctx.lat = p.lat; ctx.lng = p.lng; }
      }
      const r = await API.post("/api/ai/chat", { message: msg, lang: LANG, context: ctx });
      let html = `<div>${esc(r.reply || "")}</div>`;
      if (r.type === "plan" && r.plan) {
        const p = r.plan;
        const c = p.country_info;
        const allStops = p.days.flatMap(d => d.places);
        html = `<div><b>${t("rec_country")}：${esc(c ? (LANG === "en" ? c.name_en : c.name_zh) : p.country)}</b></div>
          <div class="small muted">${esc(p.reason)}</div>
          ${p.days.map(d => `<div class="recday"><b>${t("rec_day", { n: d.day })}</b> <small class="muted">${esc(d.note || "")}</small>
            <div class="pills">${d.places.map(x => `<button class="chip" type="button" data-open="${x.id}">${esc(pickLang(x, "name"))}</button>`).join("")}</div></div>`).join("")}
          <div class="ai-acts">
            <button class="btn primary sm" type="button" data-aimap='${esc(JSON.stringify(allStops))}'>🗺️ ${t("rec_map")}</button>
            <button class="btn sm" type="button" data-aitrip='${esc(JSON.stringify(allStops))}'>🧭 ${t("rec_use")}</button>
          </div>`;
      } else if (r.type === "nearby") {
        if ((r.places || []).length) {
          html += `<div class="pills" style="margin-top:.4rem">${r.places.map(x => `<button class="chip" type="button" data-open="${x.id}">${esc(pickLang(x, "name"))} · ${fmtDist(x.distance_m)}</button>`).join("")}</div>`;
        }
        if ((r.wiki_nearby || []).length) {
          html += `<div class="small muted" style="margin-top:.5rem">Wikipedia：</div><div class="pills">${r.wiki_nearby.map(w => `<a class="chip" href="${esc(w.url)}" target="_blank" rel="noopener">📖 ${esc(w.title)} (${fmtDist(w.distance_m)})</a>`).join("")}</div>`;
        }
      } else if (r.type === "qa" && r.place) {
        html += `<div class="ai-acts"><button class="btn sm" type="button" data-open="${r.place.id}">🏛️ ${esc(pickLang(r.place, "name"))}</button></div>`;
      }
      html += `<div class="ai-meta">✦ ${esc(r.provider || "AI")}</div>`;
      thinking.innerHTML = html;
    } catch (e) {
      thinking.innerHTML = `<span style="color:var(--red)">${esc(e.message || String(e))}</span>`;
    } finally {
      $("#aiSend").disabled = false;
      $("#aiMsgs").scrollTop = $("#aiMsgs").scrollHeight;
    }
  }

  function initDraggableAI() {
    const fab = $("#aiFab");
    const panel = $("#aiPanel");
    const head = $("#aiHead");

    // 1. 還原懸浮球位置（靠左或靠右 + 高度比例）
    function placeFab(side, topPx, animate = false) {
      const w = window.innerWidth, h = window.innerHeight;
      const top = clamp(topPx, 64, h - 140);
      const left = side === "left" ? 14 : w - 72;
      if (!animate) fab.classList.add("dragging");
      fab.style.left = left + "px";
      fab.style.top = top + "px";
      fab.style.right = "auto";
      fab.style.bottom = "auto";
      fab.classList.toggle("left-side", side === "left");
      if (!animate) requestAnimationFrame(() => fab.classList.remove("dragging"));
      localStorage.setItem("ai_fab_pos", JSON.stringify({ side, ratio: top / h }));
    }
    try {
      const saved = JSON.parse(localStorage.getItem("ai_fab_pos") || "null");
      if (saved) placeFab(saved.side || "right", (saved.ratio || 0.72) * window.innerHeight, false);
      else placeFab("right", window.innerHeight - 170, false);
    } catch (e) { placeFab("right", window.innerHeight - 170, false); }
    setTimeout(() => $("#aiTip").classList.add("fade"), 5500);

    // 2. 懸浮球拖移（同時支援滑鼠與手機觸控 Pointer Events）
    let drag = null;
    fab.addEventListener("pointerdown", e => {
      if (e.button && e.button !== 0) return;
      const rect = fab.getBoundingClientRect();
      drag = { id: e.pointerId, sx: e.clientX, sy: e.clientY, ox: rect.left, oy: rect.top, moved: false };
      fab.setPointerCapture(e.pointerId);
      fab.classList.add("dragging");
      $("#aiTip").classList.add("fade");
    });
    fab.addEventListener("pointermove", e => {
      if (!drag || e.pointerId !== drag.id) return;
      const dx = e.clientX - drag.sx, dy = e.clientY - drag.sy;
      if (Math.hypot(dx, dy) > 6) drag.moved = true;
      if (!drag.moved) return;
      const nx = clamp(drag.ox + dx, 6, window.innerWidth - 64);
      const ny = clamp(drag.oy + dy, 58, window.innerHeight - 130);
      fab.style.left = nx + "px";
      fab.style.top = ny + "px";
    });
    const endFabDrag = e => {
      if (!drag || e.pointerId !== drag.id) return;
      const wasMoved = drag.moved;
      drag = null;
      fab.classList.remove("dragging");
      if (wasMoved) {
        const rect = fab.getBoundingClientRect();
        const side = rect.left + rect.width / 2 < window.innerWidth / 2 ? "left" : "right";
        placeFab(side, rect.top, true);
      } else {
        toggleAiPanel();
      }
    };
    fab.addEventListener("pointerup", endFabDrag);
    fab.addEventListener("pointercancel", endFabDrag);
    fab.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggleAiPanel(); } });

    // 3. 懸浮面板標題列也可自由拖移（桌面隨意擺放，手機下拉關閉）
    let pDrag = null;
    head.addEventListener("pointerdown", e => {
      if (e.target.closest("button")) return;
      const rect = panel.getBoundingClientRect();
      pDrag = { id: e.pointerId, sx: e.clientX, sy: e.clientY, ox: rect.left, oy: rect.top, w: rect.width, h: rect.height };
      head.setPointerCapture(e.pointerId);
      panel.classList.add("dragging");
      panel.style.left = rect.left + "px";
      panel.style.top = rect.top + "px";
      panel.style.right = "auto";
      panel.style.bottom = "auto";
    });
    head.addEventListener("pointermove", e => {
      if (!pDrag || e.pointerId !== pDrag.id) return;
      const nx = clamp(pDrag.ox + (e.clientX - pDrag.sx), 6, window.innerWidth - pDrag.w - 6);
      const ny = clamp(pDrag.oy + (e.clientY - pDrag.sy), 52, window.innerHeight - 80);
      panel.style.left = nx + "px";
      panel.style.top = ny + "px";
    });
    const endPanelDrag = e => {
      if (!pDrag || e.pointerId !== pDrag.id) return;
      const dy = e.clientY - pDrag.sy;
      pDrag = null;
      panel.classList.remove("dragging");
      if (window.innerWidth <= 560 && dy > 110) { resetPanelPos(); toggleAiPanel(false); }
    };
    head.addEventListener("pointerup", endPanelDrag);
    head.addEventListener("pointercancel", endPanelDrag);

    function resetPanelPos() {
      panel.style.left = ""; panel.style.top = ""; panel.style.right = ""; panel.style.bottom = "";
    }
    $("#aiReset").onclick = () => { resetPanelPos(); placeFab("right", window.innerHeight - 170, true); };
    $("#aiClose").onclick = () => toggleAiPanel(false);
    $("#aiSend").onclick = () => sendAiMessage();
    $("#aiInput").onkeydown = e => { if (e.key === "Enter") sendAiMessage(); };
    $("#aiQuick").onclick = e => { const b = e.target.closest("[data-aiq]"); if (b) sendAiMessage(b.dataset.aiq); };
    // 探索頁 Gemini 快捷輸入列 → 直接展開可拖移懸浮面板並送出推薦
    const quickGo = () => {
      const txt = ($("#recQuickInput").value || "").trim();
      $("#recQuickInput").value = "";
      toggleAiPanel(true);
      if (txt) sendAiMessage(txt);
    };
    if ($("#recQuickBtn")) $("#recQuickBtn").onclick = quickGo;
    if ($("#recQuickInput")) $("#recQuickInput").onkeydown = e => { if (e.key === "Enter") quickGo(); };
    if ($("#openAiFromExplore")) $("#openAiFromExplore").onclick = () => toggleAiPanel(true);

    // 語音輸入（Web Speech Recognition，支援時自動顯示麥克風按鈕）
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (SR) {
      const vbtn = $("#aiVoice");
      vbtn.classList.remove("hidden");
      let rec = null;
      vbtn.onclick = () => {
        if (rec) { rec.stop(); return; }
        rec = new SR();
        rec.lang = LANG === "en" ? "en-US" : "zh-TW";
        vbtn.classList.add("listening");
        rec.onresult = ev => { const txt = ev.results[0][0].transcript; $("#aiInput").value = txt; sendAiMessage(txt); };
        rec.onerror = () => toast("語音辨識無法使用", true);
        rec.onend = () => { vbtn.classList.remove("listening"); rec = null; };
        rec.start();
      };
    }

    window.addEventListener("resize", () => {
      try {
        const saved = JSON.parse(localStorage.getItem("ai_fab_pos") || "null");
        if (saved) placeFab(saved.side || "right", (saved.ratio || 0.72) * window.innerHeight, false);
      } catch (e) {}
    });
  }

  /* ---------------- 景點詳細頁（用例 3、6、7） ---------------- */
  async function openDetail(id) {
    $("#detail").classList.remove("hidden");
    $("#detailBody").innerHTML = `<p class="muted" style="padding:1rem">${t("loading")}</p>`;
    let p;
    try { p = await API.get("/api/places/" + id); } catch (e) { toast(e.message, true); return closeDetail(); }
    S.current = p;
    updateAiCtx();
    history.replaceState(null, "", "#place=" + id);
    $("#detailTitle").textContent = pickLang(p, "name");
    const inTrip = S.trip.some(x => x.id === p.id);
    const c = p.country_info || {};
    const fx = fxLine(p.country);
    $("#detailBody").innerHTML = `
      <div class="hero" id="hero"><span class="attr" id="heroAttr"></span></div>
      <div class="card titlebox">
        <h1>${esc(pickLang(p, "name"))}</h1>
        <div class="muted small">${esc(LANG === "en" ? p.name_zh : p.name_en)}${p.name_local ? " · " + esc(p.name_local) : ""}</div>
        <div class="muted small">${esc(pickLang(p, "city"))}, ${esc(LANG === "en" ? c.name_en || p.country : c.name_zh || p.country)} · ${esc(catName(p.category))}</div>
        <div class="badges">${p.unesco ? `<span class="bdg unesco">UNESCO</span>` : ""}${statusBadge(p)}${(p.tags || []).map(x => `<span class="bdg">${esc(x)}</span>`).join("")}</div>
        <div class="actions">
          <button class="btn" id="dFav"><span>${p.favorited ? "★" : "☆"}</span>${t(p.favorited ? "faved" : "fav")}</button>
          <button class="btn" id="dTrip"><span>＋</span>${t(inTrip ? "added_trip" : "add_trip")}</button>
          <a class="btn" target="_blank" rel="noopener" href="https://www.google.com/maps/dir/?api=1&destination=${p.lat},${p.lng}&travelmode=transit"><span>🧭</span>${t("navigate")}</a>
          <button class="btn" id="dAudio"><span>🔊</span>${t("audio")}</button>
        </div>
      </div>
      <div class="card"><p style="margin:0;line-height:1.75">${esc(pickLang(p, "summary"))}</p>
        <details id="wikiExtBox" class="hidden" style="margin-top:.6rem"><summary class="small muted">📖 ${t("wiki_summary")}</summary><p id="wikiExt" class="small" style="margin:.4rem 0 0;line-height:1.6"></p></details></div>
      <div class="card">
        <dl class="kv">
          ${p.era ? `<dt>${t("era")}</dt><dd>${esc(p.era)}</dd>` : ""}
          <dt>${t("hours")}</dt><dd>${esc(p.opening_hours_zh || "—")}</dd>
          <dt>${t("ticket")}</dt><dd>${esc(p.ticket_zh || "—")}${fx ? `<div class="small muted">💱 ${t("fx_label")}：${esc(fx)}</div>` : ""}</dd>
          <dt>${t("verified_at")}</dt><dd>${p.verified_at ? esc(p.verified_at) : `<span class="bdg warn">${t("unverified")}</span>`}</dd>
          ${p.address ? `<dt>${t("address")}</dt><dd>${esc(p.address)}</dd>` : ""}
          ${p.official_url ? `<dt>${t("website")}</dt><dd><a href="${esc(p.official_url)}" target="_blank" rel="noopener">${esc(p.official_url.replace(/^https?:\/\//, "").slice(0, 40))}</a></dd>` : ""}
          ${p.phone ? `<dt>${t("phone")}</dt><dd><a href="tel:${esc(p.phone)}">${esc(p.phone)}</a></dd>` : ""}
          <dt>🚨</dt><dd>${esc(c.emergency || "112")} · ${c.tourism_url ? `<a href="${esc(c.tourism_url)}" target="_blank" rel="noopener">${t("official_tourism")}</a>` : ""} ${c.transit_url ? `· <a href="${esc(c.transit_url)}" target="_blank" rel="noopener">${t("official_transit")}</a>` : ""}</dd>
        </dl>
      </div>
      <div class="card"><h3>${t("weather")}</h3><div id="dWx" class="wx muted small">${t("loading")}</div></div>
      <div class="card"><h3>📜 ${t("history")}</h3><div class="timeline">
        ${(p.histories || []).map(h => `<div class="ev"><div class="yr">${esc(h.year_range || "")}</div><div class="tt">${esc(pickLang(h, "title"))}</div><p>${esc(pickLang(h, "content"))}</p></div>`).join("")}
      </div></div>
      <div class="card">
        <h3>🤖 ${t("ai_guide")}</h3>
        <div class="row">
          <select id="gStyle"><option value="standard">${t("style_standard")}</option><option value="story">${t("style_story")}</option><option value="kids">${t("style_kids")}</option></select>
          <button class="btn primary" id="gBtn">${t("gen_guide")}</button>
          <button class="btn" id="gPlay">🔊 ${t("play")}</button>
        </div>
        <div id="gOut"></div>
        <div class="row" style="margin-top:.6rem">
          <span class="small muted">${t("translate_to")}</span>
          <select id="trLang">${["en", "zh-TW", "ja", "ko", "de", "fr", "es", "sv", "no", "da", "fi", "is"].map(l => `<option value="${l}">${l}</option>`).join("")}</select>
          <button class="btn" id="trBtn">${t("translate")}</button>
        </div>
        <div id="trOut"></div>
      </div>
      <div class="card">
        <h3>💬 ${t("ask_title")}</h3>
        <div class="row" style="flex-wrap:nowrap"><input id="askQ" type="text" placeholder="${esc(t("ask_ph"))}" maxlength="300"><button class="btn primary" id="askBtn">${t("ask_btn")}</button></div>
        <div id="askOut"></div>
      </div>
      <div class="card"><div id="dMap" class="minimap"></div></div>
      <div class="card small muted"><h3>${t("sources")}</h3>
        ${[...new Set([p.source_url, ...(p.histories || []).map(h => h.source_url)].filter(Boolean))].map(u => `<div><a href="${esc(u)}" target="_blank" rel="noopener">${esc(u)}</a></div>`).join("")}
        <div>${esc(p.source_name || "")} · ${esc(p.license || "")}</div>
      </div>`;
    $("#trLang").value = LANG === "en" ? "zh-TW" : "en";
    loadMedia(p.id).then(m => {
      if (m.image || m.thumbnail) {
        $("#hero").style.backgroundImage = `url("${m.image || m.thumbnail}")`;
        $("#heroAttr").innerHTML = m.page_url ? `📷 <a href="${esc(m.page_url)}" target="_blank" rel="noopener">${esc(m.attribution || "Wikipedia")}</a>` : esc(m.attribution || "");
      }
      if (m.extract) { $("#wikiExt").textContent = m.extract; $("#wikiExtBox").classList.remove("hidden"); }
    });
    API.get(`/api/places/${p.id}/weather`).then(w => {
      if (!w.daily || !w.daily.time) { $("#dWx").textContent = "—"; return; }
      const cur = w.current || {};
      $("#dWx").innerHTML = `<div class="d"><b>${WEATHER_CODES[cur.weather_code] || "🌡️"}</b>${Math.round(cur.temperature_2m)}°C<br><small>now</small></div>` +
        w.daily.time.map((d, i) => `<div class="d"><b>${WEATHER_CODES[w.daily.weather_code[i]] || "🌡️"}</b>${Math.round(w.daily.temperature_2m_min[i])}~${Math.round(w.daily.temperature_2m_max[i])}°C<br><small>${d.slice(5)}</small></div>`).join("");
    }).catch(() => ($("#dWx").textContent = "—"));
    setTimeout(() => {
      if (detailMap) detailMap.remove();
      detailMap = L.map("dMap", { scrollWheelZoom: false }).setView([p.lat, p.lng], 15);
      tiles(detailMap);
      marker(p).addTo(detailMap);
    }, 50);
    $("#dFav").onclick = e => toggleFav(e.currentTarget);
    $("#dTrip").onclick = e => { addTrip(p); e.currentTarget.innerHTML = `<span>＋</span>${t("added_trip")}`; };
    $("#dAudio").onclick = () => speakGuide();
    $("#gBtn").onclick = e => genGuide(e.currentTarget);
    $("#gPlay").onclick = () => speakGuide();
    $("#trBtn").onclick = e => translateGuide(e.currentTarget);
    $("#askBtn").onclick = e => ask(e.currentTarget);
    $("#askQ").onkeydown = e => { if (e.key === "Enter") ask($("#askBtn")); };
  }
  function closeDetail() {
    stopSpeak();
    $("#detail").classList.add("hidden");
    updateAiCtx();
    history.replaceState(null, "", location.pathname);
  }
  async function genGuide(btn) {
    const p = S.current;
    await withBusy(btn, async () => {
      const g = await API.get(`/api/places/${p.id}/guide?lang=${LANG}&style=${$("#gStyle").value}`);
      S.current.guide = g;
      $("#gOut").innerHTML = `<div class="guide-text">${esc(g.text)}</div>
        <p class="small muted">${g.provider === "gemini" ? "✨ Gemini AI" : t("guide_template")} ${g.disclaimer ? "· " + esc(g.disclaimer) : ""}</p>`;
    });
  }

  /* 語音導覽（TTS）：瀏覽器內建 Web Speech API，免金鑰 */
  function stopSpeak() { if ("speechSynthesis" in window) speechSynthesis.cancel(); }
  async function speakGuide() {
    if (!("speechSynthesis" in window)) return toast("此瀏覽器不支援語音合成", true);
    if (speechSynthesis.speaking) { stopSpeak(); return; }
    if (!S.current.guide) await genGuide($("#gBtn"));
    const g = S.current.guide;
    if (!g) return;
    const lang = g.lang === "en" ? "en-US" : "zh-TW";
    const voices = speechSynthesis.getVoices();
    const voice = voices.find(v => v.lang === lang) || voices.find(v => v.lang.startsWith(lang.slice(0, 2)));
    g.text.split(/\n+/).filter(Boolean).forEach(seg => {
      const u = new SpeechSynthesisUtterance(seg);
      u.lang = lang; if (voice) u.voice = voice; u.rate = 0.95;
      speechSynthesis.speak(u);
    });
  }
  async function translateGuide(btn) {
    const p = S.current;
    const text = (p.guide && p.guide.text) || [pickLang(p, "summary"), ...(p.histories || []).map(h => pickLang(h, "content"))].join("\n\n");
    await withBusy(btn, async () => {
      const r = await API.post("/api/translate", { text, target: $("#trLang").value });
      $("#trOut").innerHTML = `<div class="guide-text">${esc(r.text)}</div><p class="small muted">${esc(r.provider)}${r.cache ? " · " + esc(r.cache) : ""}</p>`;
    });
  }
  async function ask(btn) {
    const q = $("#askQ").value.trim();
    if (!q) return;
    await withBusy(btn, async () => {
      const r = await API.post(`/api/places/${S.current.id}/ask`, { question: q, lang: LANG });
      $("#askOut").innerHTML = `<div class="guide-text">${esc(r.answer)}</div><p class="small muted">${esc(r.provider)}</p>`;
    });
  }
  async function toggleFav(btn) {
    if (!S.user) { toast(t("need_login"), true); return; }
    const p = S.current;
    await withBusy(btn, async () => {
      if (p.favorited) await API.del("/api/favorites/" + p.id); else await API.post("/api/favorites", { place_id: p.id });
      p.favorited = !p.favorited;
    });
    btn.innerHTML = `<span>${p.favorited ? "★" : "☆"}</span>${t(p.favorited ? "faved" : "fav")}`;
  }

  /* ---------------- 地圖（AudioMapView + Nominatim + Wiki GeoSearch + AI 路線） ---------------- */
  async function initBigMap() {
    if (bigMap) { setTimeout(() => bigMap.invalidateSize(), 50); return; }
    bigMap = L.map("bigMap").setView([62, 12], 4);
    tiles(bigMap);
    if (!S.all.length) S.all = await API.get("/api/places").catch(() => []);
    const group = L.featureGroup();
    S.all.forEach(p => {
      const m = marker(p).bindPopup(`<b>${esc(pickLang(p, "name"))}</b><br><small>${esc(pickLang(p, "city"))} · ${esc(catName(p.category))}</small><br>
        <button class="btn sm primary" data-open="${p.id}">${t("view")}</button> <button class="btn sm" data-addtrip="${p.id}">${t("add_trip")}</button>`);
      group.addLayer(m);
    });
    group.addTo(bigMap);
    if (S.all.length) bigMap.fitBounds(group.getBounds(), { padding: [20, 20] });
    setTimeout(() => bigMap.invalidateSize(), 120);
  }
  async function mapLocate() {
    try {
      const pos = await locate();
      await initBigMap();
      marker(pos, "me").addTo(bigMap).bindPopup(t("origin_gps")).openPopup();
      bigMap.setView([pos.lat, pos.lng], 13);
    } catch (e) { toast(e.message, true); }
  }
  async function mapGeocode(btn) {
    const q = $("#mapGeoQ").value.trim();
    if (q.length < 2) return;
    await withBusy(btn, async () => {
      const items = await API.get("/api/geocode?q=" + encodeURIComponent(q));
      const drop = $("#mapGeoResults");
      if (!items.length) { drop.classList.add("hidden"); return toast(t("no_result"), true); }
      drop.innerHTML = items.map(it => `<button class="geo-item" type="button" data-lat="${it.lat}" data-lng="${it.lng}" data-lbl="${esc(it.short_name)}">📍 <b>${esc(it.short_name)}</b> <small class="muted">${esc(it.label)}</small></button>`).join("");
      drop.classList.remove("hidden");
    });
  }
  async function mapWikiNearby(btn) {
    await initBigMap();
    const c = bigMap.getCenter();
    await withBusy(btn, async () => {
      const r = await API.get(`/api/wiki-nearby?lat=${c.lat.toFixed(5)}&lng=${c.lng.toFixed(5)}&radius=2500&limit=10`);
      if (wikiLayer) bigMap.removeLayer(wikiLayer);
      wikiLayer = L.featureGroup();
      (r.items || []).forEach(w => {
        marker(w, "wiki").bindPopup(`<b>📖 ${esc(w.title)}</b><br><small>${fmtDist(w.distance_m)}</small><br><a href="${esc(w.url)}" target="_blank" rel="noopener">Wikipedia →</a>`).addTo(wikiLayer);
      });
      wikiLayer.addTo(bigMap);
      toast(`📖 Wikipedia：${(r.items || []).length} 處附近地標`);
    });
  }
  async function showPlanOnMap(stops) {
    if (!stops || !stops.length) return;
    switchView("map");
    await initBigMap();
    if (aiMapLayer) bigMap.removeLayer(aiMapLayer);
    aiMapLayer = L.featureGroup();
    const latlngs = stops.map(p => [p.lat, p.lng]);
    L.polyline(latlngs, { color: "#5b6cf9", weight: 5, opacity: .88, dashArray: "6 6" }).addTo(aiMapLayer);
    stops.forEach((p, i) => {
      marker(p, "ai").bindTooltip(`${i + 1}. ${pickLang(p, "name")}`, { permanent: stops.length <= 6 })
        .bindPopup(`<b>${i + 1}. ${esc(pickLang(p, "name"))}</b><br><button class="btn sm primary" data-open="${p.id}">${t("view")}</button>`).addTo(aiMapLayer);
    });
    aiMapLayer.addTo(bigMap);
    $("#mapClearAi").classList.remove("hidden");
    setTimeout(() => { bigMap.invalidateSize(); bigMap.fitBounds(aiMapLayer.getBounds(), { padding: [36, 36] }); }, 80);
    if (window.innerWidth <= 560) toggleAiPanel(false);
  }

  /* ---------------- AI 辨識（用例 2，Sequence Diagram） ---------------- */
  function resizeImage(file, max = 1280) {
    return new Promise((resolve, reject) => {
      const img = new Image();
      img.onload = () => {
        const s = Math.min(1, max / Math.max(img.width, img.height));
        const c = document.createElement("canvas");
        c.width = Math.round(img.width * s); c.height = Math.round(img.height * s);
        c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
        resolve(c.toDataURL("image/jpeg", 0.85));
        URL.revokeObjectURL(img.src);
      };
      img.onerror = () => reject(new Error("無法讀取圖片"));
      img.src = URL.createObjectURL(file);
    });
  }
  async function onScanFile(e) {
    const f = e.target.files[0];
    if (!f) return;
    try {
      S.scanImg = await resizeImage(f);
      $("#scanPreview").src = S.scanImg;
      $("#scanPreview").classList.remove("hidden");
      $("#scanBtn").disabled = false;
      $("#scanResult").innerHTML = "";
    } catch (err) { toast(err.message, true); }
  }
  async function scan(btn) {
    if (!S.scanImg) return;
    await withBusy(btn, async () => {
      let pos = null;
      if ($("#scanGps").checked) pos = await locate().catch(() => null);
      const r = await API.post("/api/recognize", { image: S.scanImg, mime: "image/jpeg", lat: pos && pos.lat, lng: pos && pos.lng });
      if (!r.ok) {
        $("#scanResult").innerHTML = `<div class="card"><div class="notice err">❌ ${t("scan_fail")}：${esc(r.message)}</div>
          ${(r.nearby || []).length ? `<h3>${t("scan_alt")}</h3>` + r.nearby.map(n => `<button class="chip" data-open="${n.id}">${esc(pickLang(n, "name"))} · ${fmtDist(n.distance_m)}</button>`).join(" ") : ""}</div>`;
        return;
      }
      const p = r.place;
      $("#scanResult").innerHTML = `<div class="card">
        <div class="notice">✅ ${t("scan_ok")} · ${t("scan_conf")} ${Math.round(r.confidence * 100)}% <small>(${esc(r.method)})</small><br>${esc(r.reason || "")}</div>
        <h2>${esc(pickLang(p, "name"))}</h2><p class="small">${esc(pickLang(p, "summary"))}</p>
        <button class="btn primary block" data-open="${p.id}">${t("view")} · ${t("ai_guide")}</button>
        ${(r.alternatives || []).length ? `<h3 style="margin-top:1rem">${t("scan_alt")}</h3>` + r.alternatives.map(n => `<button class="chip" data-open="${n.id}">${esc(pickLang(n, "name"))}</button>`).join(" ") : ""}
      </div>`;
    });
  }

  /* ---------------- 行程（用例 4、5 + Nominatim 自訂起點 + Entur 挪威大眾運輸） ---------------- */
  function saveTrip() {
    localStorage.setItem("trip", JSON.stringify(S.trip));
    const b = $("#tripBadge");
    b.textContent = S.trip.length;
    b.classList.toggle("hidden", !S.trip.length);
  }
  function addTrip(p, silent) {
    if (!S.trip.some(x => x.id === p.id)) {
      S.trip.push({ id: p.id, name_zh: p.name_zh, name_en: p.name_en, lat: p.lat, lng: p.lng, country: p.country || p.id.slice(0, 2) });
      saveTrip();
    }
    if (!silent) toast("✓ " + t("added_trip") + "：" + pickLang(p, "name"));
  }
  function renderTrip() {
    const ol = $("#tripStops");
    ol.innerHTML = S.trip.length ? S.trip.map((p, i) => `<li><div class="row"><a href="#" data-open="${p.id}">${esc(pickLang(p, "name"))}</a>
      <span class="ctrl"><button class="btn sm ghost" data-up="${i}">↑</button><button class="btn sm ghost" data-down="${i}">↓</button><button class="btn sm danger" data-rm="${i}">✕</button></span></div></li>`).join("")
      : `<p class="muted small">${t("trip_empty")}</p>`;
    renderSavedTrips();
  }
  async function geocodeCustomOrigin(btn) {
    const q = $("#customOriginQ").value.trim();
    if (q.length < 2) return;
    await withBusy(btn, async () => {
      const res = await API.get("/api/geocode?q=" + encodeURIComponent(q) + "&limit=1");
      if (!res.length) throw new Error(t("no_result"));
      S.customOrigin = { lat: res[0].lat, lng: res[0].lng, label: res[0].short_name };
      $("#customOriginPicked").textContent = `✓ ${res[0].label} (${res[0].lat.toFixed(4)}, ${res[0].lng.toFixed(4)})`;
    });
  }
  async function planRoute(btn) {
    if (!S.trip.length) return toast(t("trip_empty"), true);
    await withBusy(btn, async () => {
      let origin = null;
      const modeOrigin = $("#tripOrigin").value;
      if (modeOrigin === "gps") origin = await locate().catch(e => { toast(e.message, true); return null; });
      if (modeOrigin === "custom") {
        if (!S.customOrigin && $("#customOriginQ").value.trim().length >= 2) await geocodeCustomOrigin($("#customOriginBtn"));
        origin = S.customOrigin;
      }
      if (!origin && S.trip.length < 2) throw new Error(t("trip_empty"));
      const r = await API.post("/api/route", { place_ids: S.trip.map(p => p.id), origin, mode: $("#tripMode").value, optimize: $("#tripOpt").checked, lang: LANG });
      S.lastRoute = r;
      const ro = r.route;
      const order = r.points.filter(x => x.id !== "origin").map(x => x.id);
      S.trip.sort((a, b) => order.indexOf(a.id) - order.indexOf(b.id));
      saveTrip(); renderTrip();
      $("#tripResult").innerHTML = `<div class="card">
        ${r.warning ? `<div class="notice">⚠️ ${esc(r.warning)}</div>` : ""}
        <div class="summary"><div>${t("total")}<b>${fmtDist(ro.distance_m)}</b></div><div>${t("duration")}<b>${fmtDur(ro.duration_s)}</b></div><div>${t("with_visit")}<b>${fmtDur(r.total_with_visits_s)}</b></div></div>
        <p class="small muted">${esc(ro.provider)}${ro.estimated ? " · " + t("estimated") : ""}</p>
        <ol class="legs">${ro.legs.map(l => `<li>${esc(l.from)} → <b>${esc(l.to)}</b> · ${fmtDist(l.distance_m)} · ${fmtDur(l.duration_s)}
          ${(l.steps || []).filter(s => s.type === "transit").map(s => `<div class="small muted">🚆 ${esc(s.vehicle)} ${esc(s.line)} ${esc(s.from_stop)} → ${esc(s.to_stop)}${s.stops ? `（${s.stops} 站）` : ""}</div>`).join("")}</li>`).join("")}</ol>
        <a class="btn block" href="${esc(r.google_maps_url)}" target="_blank" rel="noopener">🗺️ ${t("open_gmaps")}</a>
        <div class="row" style="margin-top:.6rem;flex-wrap:nowrap"><input id="tripName" type="text" placeholder="${esc(t("trip_name"))}" maxlength="60"><button class="btn primary" id="tripSave">${t("save_trip")}</button></div>
      </div>`;
      $("#tripSave").onclick = e => saveItinerary(e.currentTarget);
      drawRoute(r);
    });
  }
  function drawRoute(r) {
    $("#tripMap").classList.remove("hidden");
    if (!tripMap) { tripMap = L.map("tripMap"); tiles(tripMap); }
    if (routeLayer) tripMap.removeLayer(routeLayer);
    routeLayer = L.featureGroup();
    L.polyline(r.route.geometry, { color: "#2a6f97", weight: 5, opacity: .8, dashArray: r.route.estimated ? "8 8" : null }).addTo(routeLayer);
    r.points.forEach((p, i) => marker(p, p.id === "origin" ? "me" : p.id.slice(0, 2)).bindTooltip(`${i}. ${p.label}`).addTo(routeLayer));
    routeLayer.addTo(tripMap);
    setTimeout(() => { tripMap.invalidateSize(); tripMap.fitBounds(routeLayer.getBounds(), { padding: [20, 20] }); }, 60);
  }
  async function saveItinerary(btn) {
    if (!S.user) return toast(t("need_login"), true);
    await withBusy(btn, async () => {
      const body = { title: $("#tripName").value.trim() || (LANG === "en" ? "My trip" : "我的行程"), mode: $("#tripMode").value,
        place_ids: S.trip.map(p => p.id), route_data: S.lastRoute ? { distance_m: S.lastRoute.route.distance_m, duration_s: S.lastRoute.route.duration_s, provider: S.lastRoute.route.provider } : null };
      if (S.editingTripId) await API.put("/api/itineraries/" + S.editingTripId, body);
      else { const r = await API.post("/api/itineraries", body); S.editingTripId = r.id; }
      toast("✓ " + t("done"));
      renderSavedTrips();
    });
  }
  async function renderSavedTrips() {
    const box = $("#savedTrips");
    if (!S.user) { box.innerHTML = `<p class="muted small">${t("need_login")}</p>`; return; }
    const list = await API.get("/api/itineraries").catch(() => []);
    box.innerHTML = list.length ? list.map(it => `<div class="row between" style="padding:.4rem 0;border-bottom:1px dashed var(--line)">
      <div><b>${esc(it.title)}</b><div class="small muted">${it.place_ids.length} · ${esc(t(it.mode))} · ${esc(it.updated_at)}</div></div>
      <span><button class="btn sm" data-loadtrip="${it.id}">${t("load")}</button> <button class="btn sm danger" data-deltrip="${it.id}">${t("del")}</button></span></div>`).join("")
      : `<p class="muted small">—</p>`;
  }
  async function loadItinerary(id) {
    const it = await API.get("/api/itineraries/" + id);
    const all = S.all.length ? S.all : (S.all = await API.get("/api/places"));
    S.trip = it.place_ids.map(pid => all.find(p => p.id === pid)).filter(Boolean).map(p => ({ id: p.id, name_zh: p.name_zh, name_en: p.name_en, lat: p.lat, lng: p.lng, country: p.country }));
    S.editingTripId = it.id;
    $("#tripMode").value = it.mode || "walking";
    saveTrip(); renderTrip();
    toast("✓ " + it.title);
  }

  /* ---------------- 我的：帳號 / 收藏 / 語系 ---------------- */
  async function loadUser() {
    if (!API.token()) { S.user = null; return; }
    S.user = await API.get("/api/me").catch(() => null);
    if (S.user && S.user.preferred_lang && S.user.preferred_lang !== LANG && !localStorage.getItem("lang")) setLang(S.user.preferred_lang);
  }
  async function renderMe() {
    const box = $("#meBox");
    if (S.health) {
      const sv = S.health.services;
      $("#svcStatus").textContent = `AI: ${sv.gemini_ai ? "Gemini ✓" : "rules/template"} · Transit: ${sv.google_transit ? "Google Routes ✓" : "Entur(NO) + estimate"} · OSRM ✓ · Nominatim ✓ · Wiki ✓ · Weather ✓ · FX ✓ · TTS ✓`;
    }
    if (!S.user) {
      box.innerHTML = `<div class="card"><h2 id="authTitle">${t("login")}</h2>
        <form id="authForm"><input id="aUser" type="text" placeholder="${t("username")}" autocomplete="username" required>
        <input id="aName" type="text" placeholder="${t("name")}" class="hidden" style="margin-top:.5rem">
        <input id="aPw" type="password" placeholder="${t("password")}" autocomplete="current-password" required style="margin-top:.5rem">
        <button class="btn primary block" id="aBtn" type="submit">${t("login")}</button></form>
        <p class="small"><a href="#" id="aSwitch">${t("no_account")}</a></p></div>`;
      let mode = "login";
      $("#aSwitch").onclick = e => {
        e.preventDefault(); mode = mode === "login" ? "register" : "login";
        $("#authTitle").textContent = $("#aBtn").textContent = t(mode);
        $("#aSwitch").textContent = t(mode === "login" ? "no_account" : "has_account");
        $("#aName").classList.toggle("hidden", mode === "login");
      };
      $("#authForm").onsubmit = async e => {
        e.preventDefault();
        await withBusy($("#aBtn"), async () => {
          const r = await API.post("/api/auth/" + mode, { username: $("#aUser").value, password: $("#aPw").value, name: $("#aName").value, preferred_lang: LANG });
          localStorage.setItem("token", r.token); S.user = r.user; renderMe(); toast("✓ " + t("done"));
        });
      };
      return;
    }
    const favs = await API.get("/api/favorites").catch(() => []);
    box.innerHTML = `<div class="card"><h2>👤 ${esc(S.user.name)} <small class="muted">@${esc(S.user.username)}</small></h2>
        <div class="form-grid"><label>${t("name")}<input id="pName" type="text" value="${esc(S.user.name)}"></label>
        <label>${t("pref_lang")}<select id="pLang"><option value="zh-TW">繁體中文</option><option value="en">English</option></select></label></div>
        <div class="row" style="margin-top:.6rem"><button class="btn primary" id="pSave">${t("save")}</button>
        <button class="btn" id="pLogout">${t("logout")}</button>
        ${S.user.role === "admin" ? `<a class="btn" href="/admin">🛠 ${t("admin_link")}</a>` : ""}</div>
        <details style="margin-top:.8rem"><summary class="small">${t("change_pw")}</summary>
          <input id="pOld" type="password" placeholder="${t("old_pw")}" style="margin-top:.5rem"><input id="pNew" type="password" placeholder="${t("new_pw")}" style="margin-top:.5rem">
          <button class="btn block" id="pPw">${t("save")}</button></details></div>
      <div class="card"><h3>★ ${t("my_favs")}（${favs.length}）</h3>
        ${favs.length ? favs.map(p => `<div class="row between" style="padding:.35rem 0;border-bottom:1px dashed var(--line)"><a href="#" data-open="${p.id}">${esc(pickLang(p, "name"))}</a><small class="muted">${esc(pickLang(p, "city"))}</small></div>`).join("") : `<p class="muted small">—</p>`}</div>`;
    $("#pLang").value = S.user.preferred_lang || LANG;
    $("#pSave").onclick = e => withBusy(e.currentTarget, async () => {
      S.user = await API.put("/api/me", { name: $("#pName").value, preferred_lang: $("#pLang").value });
      setLang(S.user.preferred_lang); toast("✓ " + t("done"));
    });
    $("#pLogout").onclick = async () => { await API.post("/api/auth/logout").catch(() => {}); localStorage.removeItem("token"); S.user = null; renderMe(); };
    $("#pPw").onclick = e => withBusy(e.currentTarget, async () => {
      await API.post("/api/me/password", { old_password: $("#pOld").value, new_password: $("#pNew").value }); toast("✓ " + t("done"));
    });
  }
  function setLang(l) {
    LANG = l; localStorage.setItem("lang", l);
    applyI18n(); renderFilters(); renderList();
    const active = $(".tab.active").dataset.view;
    if (active === "trip") renderTrip();
    if (active === "me") renderMe();
    if (S.current && !$("#detail").classList.contains("hidden")) openDetail(S.current.id);
  }

  /* ---------------- 事件綁定 ---------------- */
  function bind() {
    $$(".tab").forEach(b => (b.onclick = () => switchView(b.dataset.view)));
    $("#langBtn").onclick = () => setLang(LANG === "en" ? "zh-TW" : "en");
    let timer;
    $("#q").oninput = e => { clearTimeout(timer); timer = setTimeout(() => { S.q = e.target.value.trim(); search(); }, 300); };
    $("#countryChips").onclick = e => { const b = e.target.closest("[data-c]"); if (!b) return; S.country = b.dataset.c; renderFilters(); updateAiCtx(); search(); };
    $("#catSel").onchange = e => { S.category = e.target.value; search(); };
    $("#unescoChk").onchange = e => { S.unesco = e.target.checked; search(); };
    $("#nearBtn").onclick = e => {
      const btn = e.currentTarget;
      withBusy(btn, async () => {
        if (S.near) { S.near = null; btn.classList.remove("primary"); return search(); }
        S.near = await locate(); btn.classList.add("primary"); await search();
      });
    };
    $("#detailClose").onclick = closeDetail;
    $("#mapLocate").onclick = mapLocate;
    $("#mapGeoBtn").onclick = e => mapGeocode(e.currentTarget);
    $("#mapGeoQ").onkeydown = e => { if (e.key === "Enter") mapGeocode($("#mapGeoBtn")); };
    $("#mapGeoResults").onclick = async e => {
      const it = e.target.closest(".geo-item"); if (!it) return;
      $("#mapGeoResults").classList.add("hidden");
      await initBigMap();
      const lat = +it.dataset.lat, lng = +it.dataset.lng;
      marker({ lat, lng }, "me").addTo(bigMap).bindPopup("📍 " + esc(it.dataset.lbl)).openPopup();
      bigMap.setView([lat, lng], 14);
    };
    $("#mapWikiBtn").onclick = e => mapWikiNearby(e.currentTarget);
    $("#mapClearAi").onclick = () => { if (aiMapLayer && bigMap) bigMap.removeLayer(aiMapLayer); $("#mapClearAi").classList.add("hidden"); };
    $("#scanFile").onchange = onScanFile;
    $("#scanBtn").onclick = e => scan(e.currentTarget);
    $("#tripOrigin").onchange = e => $("#customOriginBox").classList.toggle("hidden", e.target.value !== "custom");
    $("#customOriginBtn").onclick = e => geocodeCustomOrigin(e.currentTarget);
    $("#customOriginQ").onkeydown = e => { if (e.key === "Enter") geocodeCustomOrigin($("#customOriginBtn")); };
    $("#tripPlan").onclick = e => planRoute(e.currentTarget);
    $("#tripClear").onclick = () => { S.trip = []; S.editingTripId = null; saveTrip(); renderTrip(); $("#tripResult").innerHTML = ""; $("#tripMap").classList.add("hidden"); };

    // 事件委派：景點詳情 / AI 路線匯入與地圖顯示 / 行程操作
    document.addEventListener("click", e => {
      const o = e.target.closest("[data-open]");
      if (o) { e.preventDefault(); return openDetail(o.dataset.open); }
      const am = e.target.closest("[data-aimap]");
      if (am) { try { showPlanOnMap(JSON.parse(am.dataset.aimap)); } catch (err) {} return; }
      const at = e.target.closest("[data-aitrip]");
      if (at) {
        try {
          const stops = JSON.parse(at.dataset.aitrip);
          S.trip = []; stops.forEach(p => addTrip(p, true));
          saveTrip(); switchView("trip"); toggleAiPanel(false);
          toast("✓ " + t("done"));
        } catch (err) {}
        return;
      }
      const a = e.target.closest("[data-addtrip]");
      if (a) { const p = S.all.find(x => x.id === a.dataset.addtrip); if (p) addTrip(p); return; }
      const up = e.target.closest("[data-up]"), dn = e.target.closest("[data-down]"), rm = e.target.closest("[data-rm]");
      if (up || dn) {
        const i = +(up || dn).dataset[up ? "up" : "down"], j = up ? i - 1 : i + 1;
        if (j >= 0 && j < S.trip.length) { [S.trip[i], S.trip[j]] = [S.trip[j], S.trip[i]]; saveTrip(); renderTrip(); }
      }
      if (rm) { S.trip.splice(+rm.dataset.rm, 1); saveTrip(); renderTrip(); }
      const lt = e.target.closest("[data-loadtrip]");
      if (lt) loadItinerary(lt.dataset.loadtrip).catch(err => toast(err.message, true));
      const dt = e.target.closest("[data-deltrip]");
      if (dt && confirm(t("del") + "?")) API.del("/api/itineraries/" + dt.dataset.deltrip).then(renderSavedTrips).catch(err => toast(err.message, true));
    });
    document.addEventListener("netstatus", e => {
      const n = $("#net"); n.className = "net " + (e.detail ? "on" : "off"); n.textContent = t(e.detail ? "online" : "offline");
    });
    window.addEventListener("online", () => document.dispatchEvent(new CustomEvent("netstatus", { detail: true })));
    window.addEventListener("offline", () => { document.dispatchEvent(new CustomEvent("netstatus", { detail: false })); toast(t("net_err"), true); });
  }

  async function init() {
    applyI18n();
    bind();
    initDraggableAI();
    saveTrip();
    $("#placeList").innerHTML = `<p class="muted">${t("loading")}</p>`;
    try {
      // 1 次請求同時取得國家、景點、匯率、狀態與登入者（省去 5 次串行等待）
      const b = await API.get("/api/bootstrap");
      S.health = b.health;
      S.fx = b.exchange_rates;
      S.countries = b.countries || [];
      S.all = b.places || [];
      S.list = S.all;
      S.user = b.user || null;
      if (S.user && S.user.preferred_lang && S.user.preferred_lang !== LANG && !localStorage.getItem("lang")) setLang(S.user.preferred_lang);
      renderFilters();
      renderList();
      updateAiCtx();
    } catch (e) {
      // 離線模式備援
      S.countries = await API.get("/api/countries").catch(() => []);
      S.fx = await API.get("/api/exchange-rates").catch(() => null);
      renderFilters();
      await search();
    }
    const m = location.hash.match(/place=([\w-]+)/);
    if (m) openDetail(m[1]);
    // 延後於背景更新離線包，不拖慢首頁顯示
    setTimeout(() => API.refreshPack(), 4000);
    if ("serviceWorker" in navigator && (location.protocol === "https:" || location.hostname === "localhost" || location.hostname === "127.0.0.1")) {
      navigator.serviceWorker.register("/sw.js").catch(() => {});
    }
  }
  init();
})();
