/* 介面雙語字典（繁體中文 / English）— 章程 A7：介面提供繁中與英文 */
const I18N = {
  "zh-TW": {
    app_title: "北歐歷史攻略助手", tab_explore: "探索", tab_map: "地圖", tab_scan: "AI辨識", tab_trip: "行程", tab_me: "我的",
    online: "連線中", offline: "離線模式",
    rec_title: "Gemini AI 旅遊助手", rec_ph: "問景點歷史、行程規劃（例：挪威 3 天維京歷史）、附近景點或北歐匯率…", rec_btn: "送出",
    rec_country: "推薦國家", rec_use: "匯入行程規劃", rec_map: "在地圖顯示", rec_day: "第 {n} 天",
    ai_hint: "可拖移 · 點擊問 AI", ai_welcome: "嗨！我是可自由拖移的北歐 AI 攻略助手。您可以隨時拖移我的圖示或視窗，直接問我行程規劃、景點歷史、附近地標或北歐即時匯率！",
    ai_q1: "丹麥 3 天城堡與童話", ai_q2: "挪威 2 天維京歷史", ai_q3: "附近推薦景點", ai_q4: "北歐五國即時匯率",
    map_search_ph: "搜尋北歐城市、車站或地址（Nominatim）…", map_wiki: "附近維基", map_clear_ai: "清除 AI 路線",
    origin_custom: "自訂地址／車站", origin_ph: "輸入飯店、機場或車站（例：Oslo Central Station）", geocode_btn: "定位",
    fx_label: "參考匯率", wiki_summary: "Wikipedia 官方摘要", official_tourism: "官方觀光局", official_transit: "官方交通",
    search_ph: "搜尋景點、城市、歷史關鍵字…", all: "全部", all_cat: "全部分類", unesco: "世界遺產", nearby: "附近",
    results: "共 {n} 筆", no_result: "查無景點，請重新輸入關鍵字", loading: "載入中…",
    unverified: "資訊待確認", stale: "資訊待更新", verified_at: "查核日期",
    fav: "收藏", faved: "已收藏", add_trip: "加入行程", added_trip: "已加入", navigate: "導航", audio: "語音導覽",
    hours: "開放時間", ticket: "票價", address: "地址", website: "官方網站", phone: "聯絡電話", era: "年代",
    weather: "當地天氣", history: "歷史故事", ai_guide: "AI 歷史文化解說", gen_guide: "生成解說", style_standard: "標準導覽",
    style_story: "故事版", style_kids: "親子版", play: "播放", stop: "停止", translate_to: "翻譯成", translate: "翻譯",
    ask_title: "問問 AI 導覽員", ask_ph: "例如：這座城堡是誰蓋的？", ask_btn: "提問", sources: "資料來源與授權",
    guide_template: "（目前使用預設標準解說；設定 Gemini 金鑰後可生成 AI 解說）",
    scan_title: "AI 歷史建築辨識", scan_desc: "拍下或上傳建築照片，系統將辨識景點並提供歷史攻略。",
    scan_pick: "拍照 / 選擇照片", scan_use_gps: "同時使用目前位置提升準確度", scan_btn: "開始辨識",
    scan_ok: "辨識成功", scan_fail: "辨識失敗", scan_conf: "信心度", scan_alt: "附近其他可能景點", view: "查看",
    trip_title: "我的行程", trip_empty: "尚未加入景點。到「探索」或「地圖」點選「加入行程」。",
    mode: "交通方式", walking: "步行", transit: "大眾運輸", driving: "開車", origin: "起點", origin_gps: "目前位置",
    origin_first: "第一個景點", optimize: "自動最佳化順序", plan: "規劃路線", total: "總距離", duration: "交通時間",
    with_visit: "含參觀約", open_gmaps: "在 Google Maps 開啟導航", save_trip: "儲存行程", trip_name: "行程名稱",
    saved_trips: "已儲存的行程", load: "載入", del: "刪除", clear: "清空", estimated: "估算值",
    login: "登入", register: "註冊", logout: "登出", username: "帳號", password: "密碼", name: "暱稱",
    no_account: "還沒有帳號？註冊", has_account: "已有帳號？登入", pref_lang: "偏好語系", save: "儲存",
    my_favs: "我的收藏", admin_link: "進入後台管理", about: "關於與聲明",
    about_text: "景點與史料標註來源出處（多數來自 Wikipedia，CC BY-SA 4.0）。開放時間與票價可能變動，標示「資訊待確認」者請以官方公告為準。本系統不提供訂票與金流；照片與定位僅供當次辨識運算，不留存。",
    need_login: "請先登入才能收藏或儲存行程", dup: "處理中，請勿重複送出", net_err: "網路連線異常，已切換離線資料",
    done: "完成", min: "分鐘", hr: "小時", km: "公里", m: "公尺", locate: "定位", locating: "定位中…", gps_fail: "無法取得定位（需 HTTPS 或 localhost，並允許定位權限）",
    change_pw: "修改密碼", old_pw: "舊密碼", new_pw: "新密碼", lang_name: "中文",
  },
  en: {
    app_title: "Nordic Heritage Guide", tab_explore: "Explore", tab_map: "Map", tab_scan: "AI Scan", tab_trip: "Trip", tab_me: "Me",
    online: "Online", offline: "Offline",
    rec_title: "Gemini AI Travel Assistant", rec_ph: "Ask for a trip plan, history Q&A, nearby sights, or Nordic exchange rates…", rec_btn: "Send",
    rec_country: "Recommended country", rec_use: "Load into Trip", rec_map: "Show on Map", rec_day: "Day {n}",
    ai_hint: "Drag me · Ask AI", ai_welcome: "Hi! I'm your draggable Nordic AI guide. Drag my orb or panel anywhere on screen and ask for trip plans, history, nearby sights, or live TWD exchange rates!",
    ai_q1: "Denmark 3 days castles", ai_q2: "Norway 2 days Viking history", ai_q3: "Nearby attractions", ai_q4: "Nordic exchange rates",
    map_search_ph: "Search Nordic city, station or address (Nominatim)…", map_wiki: "Wiki Nearby", map_clear_ai: "Clear AI Route",
    origin_custom: "Custom address / station", origin_ph: "Hotel, airport or station (e.g. Oslo Central Station)", geocode_btn: "Find",
    fx_label: "Exchange rate", wiki_summary: "Wikipedia Summary", official_tourism: "Official Tourism", official_transit: "Public Transit",
    search_ph: "Search attractions, cities, history…", all: "All", all_cat: "All categories", unesco: "UNESCO", nearby: "Nearby",
    results: "{n} results", no_result: "No attractions found, try another keyword", loading: "Loading…",
    unverified: "Info to be verified", stale: "Info outdated", verified_at: "Verified",
    fav: "Save", faved: "Saved", add_trip: "Add to trip", added_trip: "Added", navigate: "Navigate", audio: "Audio guide",
    hours: "Opening hours", ticket: "Tickets", address: "Address", website: "Website", phone: "Phone", era: "Era",
    weather: "Local weather", history: "History", ai_guide: "AI cultural guide", gen_guide: "Generate guide", style_standard: "Standard",
    style_story: "Story", style_kids: "Kids", play: "Play", stop: "Stop", translate_to: "Translate to", translate: "Translate",
    ask_title: "Ask the AI guide", ask_ph: "e.g. Who built this castle?", ask_btn: "Ask", sources: "Sources & licences",
    guide_template: "(Standard script shown. Configure a Gemini key for AI-generated guides.)",
    scan_title: "AI Building Recognition", scan_desc: "Take or upload a photo of a building to identify it and get its history.",
    scan_pick: "Take / choose photo", scan_use_gps: "Also use my location for better accuracy", scan_btn: "Recognise",
    scan_ok: "Recognised", scan_fail: "Recognition failed", scan_conf: "Confidence", scan_alt: "Other places nearby", view: "View",
    trip_title: "My trip", trip_empty: "No stops yet. Use “Add to trip” in Explore or Map.",
    mode: "Mode", walking: "Walking", transit: "Transit", driving: "Driving", origin: "Start", origin_gps: "My location",
    origin_first: "First stop", optimize: "Optimise order", plan: "Plan route", total: "Distance", duration: "Travel time",
    with_visit: "With visits ≈", open_gmaps: "Open in Google Maps", save_trip: "Save trip", trip_name: "Trip name",
    saved_trips: "Saved trips", load: "Load", del: "Delete", clear: "Clear", estimated: "estimate",
    login: "Log in", register: "Sign up", logout: "Log out", username: "Username", password: "Password", name: "Display name",
    no_account: "No account? Sign up", has_account: "Have an account? Log in", pref_lang: "Preferred language", save: "Save",
    my_favs: "My favourites", admin_link: "Open admin console", about: "About & disclaimer",
    about_text: "Attractions and histories cite their sources (mostly Wikipedia, CC BY-SA 4.0). Opening hours and prices may change; items marked “to be verified” should be checked with the official site. No booking or payments. Photos and location are used only for the current recognition and are not stored.",
    need_login: "Please log in to save favourites or trips", dup: "Processing, please don't submit twice", net_err: "Network error, using offline data",
    done: "Done", min: "min", hr: "h", km: "km", m: "m", locate: "Locate", locating: "Locating…", gps_fail: "Location unavailable (needs HTTPS or localhost and permission)",
    change_pw: "Change password", old_pw: "Old password", new_pw: "New password", lang_name: "English",
  },
};
const CATEGORY_NAMES = {
  "zh-TW": { castle: "城堡", palace: "宮殿", church: "教堂", museum: "博物館", fortress: "要塞", old_town: "老城區", monument: "紀念建築", historic_site: "歷史遺址", architecture: "特色建築", nature_heritage: "自然與文化遺產" },
  en: { castle: "Castle", palace: "Palace", church: "Church", museum: "Museum", fortress: "Fortress", old_town: "Old town", monument: "Monument", historic_site: "Historic site", architecture: "Architecture", nature_heritage: "Natural heritage" },
};
const WEATHER_CODES = { 0: "☀️", 1: "🌤️", 2: "⛅", 3: "☁️", 45: "🌫️", 48: "🌫️", 51: "🌦️", 53: "🌦️", 55: "🌧️", 61: "🌧️", 63: "🌧️", 65: "🌧️", 71: "🌨️", 73: "🌨️", 75: "❄️", 77: "❄️", 80: "🌦️", 81: "🌧️", 82: "⛈️", 85: "🌨️", 86: "❄️", 95: "⛈️", 96: "⛈️", 99: "⛈️" };

let LANG = localStorage.getItem("lang") || (navigator.language && navigator.language.startsWith("zh") ? "zh-TW" : "en");
function t(key, vars) {
  let s = (I18N[LANG] && I18N[LANG][key]) || I18N["zh-TW"][key] || key;
  if (vars) for (const k in vars) s = s.replace("{" + k + "}", vars[k]);
  return s;
}
function catName(c) { return (CATEGORY_NAMES[LANG] || {})[c] || c; }
function pickLang(obj, base) { return LANG === "en" ? (obj[base + "_en"] || obj[base + "_zh"] || "") : (obj[base + "_zh"] || obj[base + "_en"] || ""); }
