/* AdminUI：資料庫管理者維護介面（Activity Diagram 8：登入 → 選擇操作 → 校驗 → 寫入 → 稽核 → 更新前台快取） */
(() => {
  LANG = "zh-TW";
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  const FIELDS = [
    ["id", "編號（新增可留白自動產生）", "text"], ["country", "國家", "select:DK,NO,SE,FI,IS", 1], ["category", "分類", "cat", 1],
    ["name_zh", "名稱（繁中）", "text", 1], ["name_en", "名稱（英）", "text", 1], ["name_local", "當地語言名稱", "text"],
    ["city_zh", "城市（繁中）", "text", 1], ["city_en", "城市（英）", "text", 1], ["era", "年代", "text"],
    ["lat", "緯度 lat", "number", 1], ["lng", "經度 lng", "number", 1], ["address", "地址", "text"],
    ["summary_zh", "簡介（繁中）", "textarea", 1], ["summary_en", "簡介（英）", "textarea"],
    ["tags", "標籤（以 | 分隔）", "text"], ["unesco", "世界遺產", "bool"], ["visit_minutes", "建議參觀分鐘", "number"],
    ["opening_hours_zh", "開放時間", "text"], ["ticket_zh", "票價", "text"], ["phone", "官方電話", "text"],
    ["official_url", "官方網站", "text"], ["wiki_title", "英文維基條目標題（自動抓圖）", "text"], ["image_url", "自訂圖片網址", "text"],
    ["source_name", "資料來源名稱", "text", 1], ["source_url", "資料來源網址", "text", 1], ["license", "授權條款", "text", 1],
    ["verified_at", "人工查核日期（YYYY-MM-DD）", "date"],
  ];
  const HFIELDS = [["year_range", "年代區間"], ["title_zh", "標題（繁中）*"], ["title_en", "標題（英）"], ["source_url", "來源網址*"],
    ["content_zh", "內容（繁中）*", "textarea"], ["content_en", "內容（英）", "textarea"]];
  let places = [], editing = null;

  /* ---------- 登入 / 權限驗證 ---------- */
  async function checkAuth() {
    if (!API.token()) return showLogin();
    const me = await API.get("/api/me").catch(() => null);
    if (!me || me.role !== "admin") { if (me) toast("權限不足，僅限資料庫管理者", true); return showLogin(); }
    $("#loginBox").classList.add("hidden"); $("#adminApp").classList.remove("hidden"); $("#logoutBtn").classList.remove("hidden");
    showTab("dash");
  }
  function showLogin() { $("#loginBox").classList.remove("hidden"); $("#adminApp").classList.add("hidden"); $("#logoutBtn").classList.add("hidden"); }
  $("#loginForm").onsubmit = e => {
    e.preventDefault();
    withBusy($("#loginBtn"), async () => {
      const r = await API.post("/api/admin/auth/login", { username: $("#lu").value, password: $("#lp").value });
      if (r.user.role !== "admin") throw new Error("權限錯誤，拒絕存取");
      localStorage.setItem("token", r.token); checkAuth();
    });
  };
  $("#logoutBtn").onclick = async () => { await API.post("/api/auth/logout").catch(() => {}); localStorage.removeItem("token"); showLogin(); };

  function showTab(name) {
    $$(".admin-tabs .chip").forEach(b => b.classList.toggle("active", b.dataset.tab === name));
    $$(".atab").forEach(s => s.classList.toggle("hidden", s.id !== "tab-" + name));
    ({ dash: loadDash, places: loadPlaces, apis: loadApis, itins: loadItins, audit: loadAudit, io: () => {} })[name]();
  }
  $$(".admin-tabs .chip").forEach(b => (b.onclick = () => showTab(b.dataset.tab)));

  /* ---------- 儀表板（資料品質，對應章程 G2 / D1 / A9） ---------- */
  async function loadDash() {
    const s = await API.get("/api/admin/stats");
    const names = { DK: "丹麥", NO: "挪威", SE: "瑞典", FI: "芬蘭", IS: "冰島" };
    $("#tab-dash").innerHTML = `
      <div class="stat-grid">
        <div class="stat">上架景點<b>${s.places_total}</b><small class="muted">目標 ≥ 30（每國 20~30）</small></div>
        <div class="stat">歷史故事<b>${s.histories_total}</b><small class="muted">目標 ≥ 100</small></div>
        <div class="stat warn">資訊待確認<b>${s.places_unverified}</b><small class="muted">未查核或逾 ${s.stale_days} 天</small></div>
        <div class="stat ${s.places_without_source ? "warn" : ""}">缺少來源<b>${s.places_without_source}</b></div>
        <div class="stat">下架景點<b>${s.places_inactive}</b></div>
        <div class="stat">使用者 / 行程<b>${s.users} / ${s.itineraries}</b></div>
      </div>
      <div class="card" style="margin-top:.8rem"><h3>各國景點數（每國目標 20）</h3>
        ${Object.keys(names).map(c => { const n = s.places_by_country[c] || 0; return `<div style="margin:.4rem 0">${names[c]} ${c}：<b>${n}</b>
          <div class="bar"><i style="width:${Math.min(100, n / 30 * 100)}%"></i></div></div>`; }).join("")}</div>
      <div class="card"><h3>本月外部 API 呼叫次數</h3>
        ${Object.keys(s.usage_this_month).length ? `<table class="tbl">${Object.entries(s.usage_this_month).map(([k, v]) => `<tr><td>${esc(k)}</td><td>${v}</td></tr>`).join("")}</table>` : `<p class="muted small">尚無呼叫紀錄</p>`}
        <p class="small muted">用量上限設定於 config.json：gemini.monthly_call_limit、google_maps.monthly_call_limit（章程 A8：避免超支）。</p></div>
      <div class="card"><h3>🔑 修改管理員密碼</h3>
        <div class="row">
          <input id="admOldPw" type="password" placeholder="舊密碼" style="max-width:200px">
          <input id="admNewPw" type="password" placeholder="新密碼（至少 6 碼）" style="max-width:220px">
          <button id="admPwBtn" class="btn primary sm" type="button">更新密碼</button>
        </div>
        <p class="small muted">若部署於 Render 免費版，請同時於 Render Environment 設定 <code>DEFAULT_ADMIN_PASSWORD</code> 與自訂隱藏路徑 <code>ADMIN_PATH</code>。</p></div>`;
    $("#admPwBtn").onclick = e => withBusy(e.currentTarget, async () => {
      await API.post("/api/me/password", { old_password: $("#admOldPw").value, new_password: $("#admNewPw").value });
      $("#admOldPw").value = ""; $("#admNewPw").value = "";
      toast("✓ 管理員密碼已更新");
    });
  }

  /* ---------- 景點列表 ---------- */
  async function loadPlaces() {
    places = await API.get("/api/admin/places?include_inactive=1&q=" + encodeURIComponent($("#aq").value.trim()) + "&country=" + $("#acountry").value);
    const st = $("#astatus").value;
    const rows = places.filter(p => !st || (st === "unverified" ? p.info_status !== "verified" : p.status === st));
    $("#acount").textContent = `共 ${rows.length} 筆`;
    $("#placeTable").innerHTML = `<tr><th>編號</th><th>名稱</th><th>城市</th><th>分類</th><th>查核日期</th><th>狀態</th><th>更新時間</th><th>操作</th></tr>` +
      rows.map(p => `<tr class="${p.status !== "active" ? "off" : ""}"><td>${esc(p.id)}</td><td><b>${esc(p.name_zh)}</b><br><small class="muted">${esc(p.name_en)}</small></td>
        <td>${esc(p.city_zh)}</td><td>${esc(catName(p.category))}</td>
        <td>${p.verified_at ? esc(p.verified_at) : '<span class="bdg warn">待確認</span>'}</td>
        <td>${p.status === "active" ? '<span class="bdg ok">上架</span>' : '<span class="bdg warn">下架</span>'}</td><td><small>${esc(p.updated_at || "")}</small></td>
        <td class="act"><button class="btn sm" data-edit="${p.id}">編輯</button>
          ${p.status === "active" ? `<button class="btn sm" data-status="${p.id}" data-v="inactive">下架</button>` : `<button class="btn sm" data-status="${p.id}" data-v="active">上架</button>`}
          <button class="btn sm danger" data-hard="${p.id}">刪除</button></td></tr>`).join("");
  }
  let qt;
  $("#aq").oninput = () => { clearTimeout(qt); qt = setTimeout(loadPlaces, 300); };
  $("#acountry").onchange = loadPlaces;
  $("#astatus").onchange = loadPlaces;
  $("#newPlace").onclick = () => openEditor(null);
  $("#placeTable").onclick = async e => {
    const ed = e.target.closest("[data-edit]"), stb = e.target.closest("[data-status]"), hd = e.target.closest("[data-hard]");
    try {
      if (ed) openEditor(ed.dataset.edit);
      if (stb) { await API.post(`/api/admin/places/${stb.dataset.status}/status`, { status: stb.dataset.v }); toast("✓ 已更新狀態"); loadPlaces(); }
      if (hd && confirm(`永久刪除 ${hd.dataset.hard} 及其史料、收藏？（建議改用「下架」軟刪除）`)) { await API.del("/api/admin/places/" + hd.dataset.hard); toast("✓ 已刪除"); loadPlaces(); }
    } catch (err) { toast(err.message, true); }
  };

  /* ---------- 編輯表單 ---------- */
  function fieldHtml([k, label, type, req]) {
    const lab = `${esc(label)} <small>(${k})</small>${req ? " <b>*</b>" : ""}`;
    if (type === "textarea") return `<label class="full">${lab}<textarea name="${k}" rows="3"></textarea></label>`;
    if (type === "bool") return `<label>${lab}<select name="${k}"><option value="false">否</option><option value="true">是</option></select></label>`;
    if (type === "cat") return `<label>${lab}<select name="${k}">${Object.entries(CATEGORY_NAMES["zh-TW"]).map(([v, n]) => `<option value="${v}">${n}（${v}）</option>`).join("")}</select></label>`;
    if (type.startsWith("select:")) return `<label>${lab}<select name="${k}">${type.slice(7).split(",").map(v => `<option>${v}</option>`).join("")}</select></label>`;
    return `<label>${lab}<input name="${k}" type="${type === "number" ? "number" : type === "date" ? "date" : "text"}" step="any"></label>`;
  }
  async function openEditor(id) {
    editing = id ? await API.get("/api/admin/places/" + id) : { country: "DK", category: "castle", source_name: "Wikipedia", license: "CC BY-SA 4.0", histories: [] };
    $("#edTitle").textContent = id ? `編輯 ${id}` : "新增景點";
    $("#formFields").innerHTML = FIELDS.map(fieldHtml).join("");
    const f = $("#placeForm");
    FIELDS.forEach(([k]) => {
      const el = f.elements[k]; if (!el) return;
      let v = editing[k];
      if (k === "tags") v = (v || []).join("|");
      if (k === "unesco") v = v ? "true" : "false";
      el.value = v == null ? "" : v;
    });
    f.elements.id.readOnly = !!id;
    $("#formErr").textContent = "";
    renderHist();
    $("#editor").classList.remove("hidden");
  }
  $("#edClose").onclick = () => { $("#editor").classList.add("hidden"); loadPlaces(); };
  $("#todayBtn").onclick = () => { $("#placeForm").elements.verified_at.value = new Date().toISOString().slice(0, 10); };
  $("#placeForm").onsubmit = e => {
    e.preventDefault();
    const f = e.target, body = {};
    FIELDS.forEach(([k]) => { body[k] = f.elements[k].value; });
    if (!body.id) delete body.id;
    withBusy($("#saveBtn"), async () => {
      $("#formErr").textContent = "";
      try {
        const r = await API.post("/api/admin/places", body);
        toast("✓ 維護更新成功，已重建快取：" + r.id);
        if (!editing.id) openEditor(r.id); else editing = await API.get("/api/admin/places/" + r.id);
      } catch (err) { $("#formErr").textContent = err.message; throw err; }
    });
  };

  /* ---------- 史料（histories）子表單 ---------- */
  function renderHist() {
    const hs = editing.histories || [];
    $("#histList").innerHTML = !editing.id ? `<p class="muted small">請先儲存景點後再新增史料。</p>` : hs.map((h, i) => histForm(h, i)).join("") || `<p class="muted small">尚無史料</p>`;
  }
  function histForm(h, i) {
    return `<form class="hist" data-i="${i}"><div class="row between"><b>${esc(h.id || "（新史料）")}</b>
      <span><button class="btn sm primary" type="submit">儲存</button> ${h.id ? `<button class="btn sm danger" type="button" data-delh="${h.id}">刪除</button>` : ""}</span></div>
      <div class="fgrid">${HFIELDS.map(([k, label, type]) => type === "textarea"
        ? `<label class="full">${label}<textarea name="${k}" rows="3">${esc(h[k] || "")}</textarea></label>`
        : `<label>${label}<input name="${k}" type="text" value="${esc(h[k] || "")}"></label>`).join("")}</div></form>`;
  }
  $("#addHist").onclick = () => {
    if (!editing.id) return toast("請先儲存景點", true);
    editing.histories = (editing.histories || []).concat([{ source_url: editing.source_url || "" }]);
    renderHist();
  };
  $("#histList").addEventListener("submit", e => {
    e.preventDefault();
    const f = e.target, h = editing.histories[+f.dataset.i], body = { place_id: editing.id, id: h.id };
    HFIELDS.forEach(([k]) => (body[k] = f.elements[k].value));
    if (!body.id) delete body.id;
    withBusy(f.querySelector("[type=submit]"), async () => {
      await API.post("/api/admin/histories", body);
      editing = await API.get("/api/admin/places/" + editing.id); renderHist(); toast("✓ 史料已儲存");
    });
  });
  $("#histList").addEventListener("click", async e => {
    const d = e.target.closest("[data-delh]");
    if (!d || !confirm("刪除史料 " + d.dataset.delh + "？")) return;
    try { await API.del("/api/admin/histories/" + d.dataset.delh); editing = await API.get("/api/admin/places/" + editing.id); renderHist(); toast("✓ 已刪除"); }
    catch (err) { toast(err.message, true); }
  });

  /* ---------- 匯入 / 匯出 / 快取 ---------- */
  function download(name, text, type) {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([text], { type }));
    a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }
  $$("[data-export]").forEach(b => (b.onclick = () => withBusy(b, async () => {
    const x = b.dataset.export;
    if (x === "json") download("places.json", JSON.stringify(await API.get("/api/admin/export?format=json"), null, 2), "application/json");
    else { const kind = x.split("-")[1]; download(kind + ".csv", await API.get(`/api/admin/export?format=csv&kind=${kind}`), "text/csv"); }
  })));
  $("#impBtn").onclick = e => withBusy(e.currentTarget, async () => {
    const file = $("#impFile").files[0];
    if (!file) throw new Error("請選擇檔案");
    const content = await file.text(), fmt = $("#impFmt").value;
    const body = fmt === "json" ? { format: "json", content } : { format: "csv", kind: fmt.split("-")[1], content };
    const r = await API.post("/api/admin/import", body);
    $("#impOut").textContent = JSON.stringify(r, null, 2);
    toast(`✓ 匯入 ${r.imported} 筆，失敗 ${r.failed.length} 筆`);
  });
  $$("[data-clear]").forEach(b => (b.onclick = () => withBusy(b, async () => {
    const r = await API.post("/api/admin/cache/clear", { prefix: b.dataset.clear }); toast(`✓ 已清除 ${r.cleared} 筆快取`);
  })));

  /* ---------- API 與 JSON 串接中心 ---------- */
  async function loadApis() {
    const [cfg, files] = await Promise.all([API.get("/api/admin/config"), API.get("/api/admin/json-files")]);
    const f = $("#cfgForm");
    f.elements.gemini_key.value = "";
    f.elements.gemini_key.placeholder = cfg.gemini.api_key_set ? `已設定（末碼 ${cfg.gemini.api_key_tail}），輸入新值覆蓋` : "尚未設定（使用規則與預設文字）";
    f.elements.gemini_model.value = cfg.gemini.model || "";
    f.elements.gemini_limit.value = cfg.gemini.monthly_call_limit ?? 1500;
    f.elements.gmaps_key.value = "";
    f.elements.gmaps_key.placeholder = cfg.google_maps.api_key_set ? `已設定（末碼 ${cfg.google_maps.api_key_tail}），輸入新值覆蓋` : "尚未設定（挪威用 Entur，其餘用估算）";
    f.elements.gmaps_limit.value = cfg.google_maps.monthly_call_limit ?? 1000;
    f.elements.mymemory_email.value = (cfg.translation && cfg.translation.mymemory_email) || "";
    f.elements.user_agent.value = (cfg.http && cfg.http.user_agent) || "";
    $("#cfgState").textContent = `Gemini: ${cfg.gemini.api_key_set ? "已啟用" : "未設定"} · Google Routes: ${cfg.google_maps.api_key_set ? "已啟用" : "未設定"}`;
    $("#jsonFilesTable").innerHTML = `<tr><th>檔案路徑</th><th>用途</th><th>狀態</th><th>筆數</th><th>大小</th><th>最後修改</th></tr>` +
      files.map(x => `<tr><td><code>${esc(x.file)}</code></td><td>${esc(x.desc)}</td>
        <td>${x.exists ? '<span class="bdg ok">已連結</span>' : '<span class="bdg warn">缺失</span>'}</td>
        <td>${x.records}${x.histories ? ` / 史料 ${x.histories}` : ""}</td>
        <td>${(x.size / 1024).toFixed(1)} KB</td><td><small>${esc(x.mtime)}</small></td></tr>`).join("");
  }
  $("#cfgForm").onsubmit = e => {
    e.preventDefault();
    const f = e.target;
    const patch = {
      gemini: { model: f.elements.gemini_model.value.trim(), monthly_call_limit: +f.elements.gemini_limit.value },
      google_maps: { monthly_call_limit: +f.elements.gmaps_limit.value },
      translation: { mymemory_email: f.elements.mymemory_email.value.trim() },
      http: { user_agent: f.elements.user_agent.value.trim() },
    };
    if (f.elements.gemini_key.value.trim()) patch.gemini.api_key = f.elements.gemini_key.value.trim();
    if (f.elements.gmaps_key.value.trim()) patch.google_maps.api_key = f.elements.gmaps_key.value.trim();
    withBusy($("#cfgSaveBtn"), async () => {
      await API.put("/api/admin/config", patch);
      toast("✓ 已儲存 config.json 並即時生效");
      loadApis();
    });
  };
  $("#probeApisBtn").onclick = e => withBusy(e.currentTarget, async () => {
    const r = await API.post("/api/admin/probe-apis", {});
    const badge = st => st === "ok" ? '<span class="bdg ok">正常連線</span>' : st === "unconfigured" ? '<span class="bdg">未填金鑰(備援中)</span>' : '<span class="bdg warn">連線異常</span>';
    $("#apiProbeTable").innerHTML = `<tr><th>外部 API</th><th>用途</th><th>狀態</th><th>延遲</th><th>回傳摘要</th></tr>` +
      r.results.map(x => `<tr><td><b>${esc(x.name)}</b></td><td>${esc(x.category)}</td><td>${badge(x.status)}</td><td>${x.ms} ms</td><td><small>${esc(x.detail)}</small></td></tr>`).join("");
    toast("✓ 完成全部 API 探測（" + r.checked_at + "）");
  });
  $("#syncFromSeed").onclick = e => withBusy(e.currentTarget, async () => {
    const r = await API.post("/api/admin/seed-sync", { direction: "from_seed" });
    toast(`✓ 已從 Seed JSON 同步 ${r.imported} 處景點、${r.countries} 國`);
    loadApis();
  });
  $("#syncToJson").onclick = e => withBusy(e.currentTarget, async () => {
    const r = await API.post("/api/admin/seed-sync", { direction: "to_json" });
    toast(`✓ 已將 ${r.exported} 處景點寫回 places.json 與分國 seed 檔`);
    loadApis();
  });

  /* ---------- 行程 / 稽核 ---------- */
  async function loadItins() {
    const list = await API.get("/api/admin/itineraries");
    $("#itinTable").innerHTML = `<tr><th>編號</th><th>使用者</th><th>名稱</th><th>景點</th><th>交通</th><th>更新</th><th></th></tr>` +
      (list.map(i => `<tr><td>${esc(i.id)}</td><td>${esc(i.user_id)}</td><td>${esc(i.title)}</td><td><small>${esc(i.place_ids.join(", "))}</small></td><td>${esc(i.mode)}</td><td><small>${esc(i.updated_at)}</small></td>
        <td><button class="btn sm danger" data-deli="${i.id}">清理</button></td></tr>`).join("") || `<tr><td colspan="7" class="muted">尚無行程</td></tr>`);
  }
  $("#itinTable").onclick = async e => {
    const d = e.target.closest("[data-deli]");
    if (d && confirm("刪除此行程？")) { await API.del("/api/admin/itineraries/" + d.dataset.deli).catch(err => toast(err.message, true)); loadItins(); }
  };
  async function loadAudit() {
    const list = await API.get("/api/admin/audit");
    $("#auditTable").innerHTML = `<tr><th>時間</th><th>管理者</th><th>動作</th><th>對象</th><th>編號</th><th>說明</th></tr>` +
      (list.map(a => `<tr><td><small>${esc(a.created_at)}</small></td><td>${esc(a.username)}</td><td>${esc(a.action)}</td><td>${esc(a.entity)}</td><td>${esc(a.entity_id)}</td><td>${esc(a.detail)}</td></tr>`).join("") || `<tr><td colspan="6" class="muted">尚無紀錄</td></tr>`);
  }

  checkAuth();
})();
