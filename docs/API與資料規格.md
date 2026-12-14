# API 串接規格、JSON/CSV 行列定義與資料來源網站清單

> 對應專案章程 **D4（API 串接規格書與資料庫架構說明書）**、**A7（來源授權查證）** 與 **A8（API 額度警示與離線防呆）**。

---

## 一、需串接之外部 API 清單（含申請網站與設定位置）

本系統採 **Adapter 模式** 集中封裝於 [`app/adapters.py`](../app/adapters.py)。**不填任何金鑰也可直接啟動並完整操作**（自動降級為規則式推薦、預設標準解說、MyMemory 免費翻譯、OSRM 免費步行／開車導航、Google Maps 外部連結與瀏覽器語音合成）。填入以下金鑰即可解鎖進階 AI 與大眾運輸細部轉乘功能。

| # | 服務名稱 | 系統功能對應 | 是否需金鑰 | 申請金鑰／官方文件網站 | 填寫位置（`config.json` 行號 / 鍵名） | 額度控管與失敗備援 |
|---|---|---|---|---|---|---|
| 1 | **Google Gemini API** | AI 歷史文化解說（用例 3）、懸浮 Gemini 助手對話與推薦、**AI 歷史建築照片辨識**（用例 2）、多語高品質翻譯（用例 7） | **選填（建議申請）** | 申請金鑰：<https://aistudio.google.com/apikey><br>文件：<https://ai.google.dev/gemini-api/docs> | `config.json` **第 6–10 行**<br>`gemini.api_key`（或環境變數 `GEMINI_API_KEY`）<br>`gemini.model`（預設 `gemini-flash-latest`） | 內建月呼叫上限 `gemini.monthly_call_limit`（預設 1500）；失敗或無金鑰時自動退回規則式推薦＋預設標準解說＋GPS 推估＋MyMemory 翻譯 |
| 2 | **Google Routes API (v2)** | 五國大眾運輸轉乘路線計算（用例 4：`mode="transit"`） | **選填** | 申請金鑰：<https://console.cloud.google.com/apis/library/routes.googleapis.com><br>文件：<https://developers.google.com/maps/documentation/routes> | `config.json` **第 11–14 行**<br>`google_maps.api_key`（或環境變數 `GOOGLE_MAPS_API_KEY`） | 月上限 `google_maps.monthly_call_limit`（預設 1000）；挪威自動改用 Entur 免費 API，其餘國家改用估算＋Google Maps 導航連結 |
| 3 | **Entur Norway Transit API** | 挪威全國即時大眾運輸轉乘與路線（免金鑰） | **免金鑰** | 官方文件：<https://developer.entur.org/pages-journeyplanner-journeyplanner> | `config.json` **第 19–22 行**<br>`transit_open.entur_graphql_url`、`entur_client_name` | 斷網或查詢失敗時退回離線估算 |
| 4 | **OSRM Routing API** | 步行與開車多點最佳化路線（用例 4：`walking` / `driving`） | **免金鑰** | 官方文件：<https://project-osrm.org/docs/v5.24.0/api/><br>OSM 步行路由：<https://routing.openstreetmap.de/> | `config.json` **第 15–18 行**<br>`osrm.walking_url`、`osrm.driving_url` | 斷網或逾時自動退回 `MapNavigationAdapter.estimate()` 離線估算 |
| 5 | **OpenStreetMap 圖磚 (Leaflet)** | 互動式景點地圖與 AI 路線繪製（`AudioMapView`） | **免金鑰** | 使用規範：<https://operations.osmfoundation.org/policies/tiles/> | `static/js/app.js`（已透過 `static/sw.js` 快取瀏覽過的地圖圖磚） | 離線時由 Service Worker 回傳已快取圖磚 |
| 6 | **OpenStreetMap Nominatim** | 北歐五國地址／飯店／車站定位（地圖搜尋與自訂路線起點） | **免金鑰** | 官方文件：<https://nominatim.org/release-docs/latest/api/Search/> | `config.json` **第 23–25 行**<br>`geocoding.nominatim_url` | 結果快取於 `api_cache`（7 天） |
| 7 | **Open Exchange Rates API** | 北歐五國（DKK/NOK/SEK/EUR/ISK）對台幣即時匯率 | **免金鑰** | 官方文件：<https://www.exchangerate-api.com/docs/free> | `config.json` **第 26–28 行**<br>`exchange_rate.api_url` | 結果快取 6 小時；斷網時自動使用內建離線參考匯率 |
| 8 | **Wikipedia REST & GeoSearch** | 自動抓取景點圖片、官方摘要與地圖附近維基百科地標 | **免金鑰** | REST：<https://en.wikipedia.org/api/rest_v1/><br>GeoSearch：<https://www.mediawiki.org/wiki/API:Geosearch> | 依 `places.json` 的 `wiki_title` 與地圖中心呼叫；User-Agent 於 `config.json` **第 39 行** | 結果快取於 SQLite `api_cache`（7–30 天）；斷網時回傳舊快取或分類圖示 |
| 9 | **Open-Meteo Forecast API** | 景點當地即時天氣與 3 日預報 | **免金鑰** | 文件：<https://open-meteo.com/en/docs> | 免設定，依景點 `lat`、`lng` 自動查詢 | 結果快取 1 小時；離線顯示 `—` |
| 10 | **MyMemory Translation API** | 多語資料自動翻譯備援（用例 7，支援 12 語系） | **免金鑰** | 文件：<https://mymemory.translated.net/doc/spec.php> | `config.json` **第 29–31 行**<br>`translation.mymemory_email`（選填） | 翻譯結果快取於 `api_cache`（90 天）避免重複呼叫 |
| 11 | **Web Speech API (TTS / STT)** | 歷史語音導覽播放＋懸浮 AI 語音提問 | **免金鑰**（瀏覽器內建） | MDN：<https://developer.mozilla.org/en-US/docs/Web/API/Web_Speech_API> | `static/js/app.js` | 純本機／瀏覽器執行 |

> 可直接於後台 **`/admin` →「🔌 API 與 JSON 串接」** 線上填入金鑰並點擊 **「⚡ 一鍵測試全部 API 連線」**，免手動編輯設定檔。

> **資安注意（章程 A9 / B1）**：`config.json` 已列入 `.gitignore`，**切勿將含真實 API Key 的 `config.json` 推上 GitHub**。雲端部署時請改用環境變數（`GEMINI_API_KEY`、`GOOGLE_MAPS_API_KEY`）。

---

## 二、JSON 與 CSV 檔案格式（完整行列與欄位定義）

### 2.1 `config.json`（系統與 API 設定檔）

首次啟動時會自動由 [`config.example.json`](../config.example.json) 複製產生。以下標示每個設定項在 `config.example.json` 中的精確行號：

| 行號 | JSON 路徑（鍵名） | 型別 | 預設值 | 說明 |
|---|---|---|---|---|
| 第 3 行 | `server.host` | string | `"0.0.0.0"` | 監聽位址（`0.0.0.0` 讓同 Wi-Fi 手機可連線） |
| 第 4 行 | `server.port` | int | `8000` | 服務埠號（可由環境變數 `PORT` 覆寫） |
| 第 7 行 | `gemini.api_key` | string | `""` | Google Gemini API 金鑰（可由 `GEMINI_API_KEY` 覆寫） |
| 第 8 行 | `gemini.model` | string | `"gemini-flash-latest"` | Gemini 模型名稱（可改 `gemini-2.5-flash`、`gemini-3.8-flash` 等；可由 `GEMINI_MODEL` 覆寫） |
| 第 9 行 | `gemini.monthly_call_limit` | int | `1500` | 每月 Gemini API 呼叫次數上限（0 表示不限） |
| 第 12 行 | `google_maps.api_key` | string | `""` | Google Routes API 金鑰（可由 `GOOGLE_MAPS_API_KEY` 覆寫） |
| 第 13 行 | `google_maps.monthly_call_limit` | int | `1000` | 每月 Google Routes 呼叫上限 |
| 第 16 行 | `osrm.walking_url` | string | `"https://routing.openstreetmap.de/routed-foot/route/v1/foot"` | OSRM 步行路線端點 |
| 第 17 行 | `osrm.driving_url` | string | `"https://router.project-osrm.org/route/v1/driving"` | OSRM 開車路線端點 |
| 第 20 行 | `transit_open.entur_graphql_url` | string | `"https://api.entur.io/journey-planner/v3/graphql"` | 挪威 Entur 免金鑰大眾運輸 GraphQL 端點 |
| 第 21 行 | `transit_open.entur_client_name` | string | `"nordic-heritage-guide"` | Entur 規範要求之 `ET-Client-Name` 標頭 |
| 第 24 行 | `geocoding.nominatim_url` | string | `"https://nominatim.openstreetmap.org/search"` | Nominatim 地址／車站搜尋 API |
| 第 27 行 | `exchange_rate.api_url` | string | `"https://open.er-api.com/v6/latest/TWD"` | 即時台幣對北歐五國貨幣匯率 API |
| 第 30 行 | `translation.mymemory_email` | string | `""` | 選填；提供有效 email 可提升 MyMemory 免費翻譯額度 |
| 第 33 行 | `security.default_admin_user` | string | `"admin"` | 首次建庫自動建立之管理者帳號 |
| 第 34 行 | `security.default_admin_password` | string | `"admin123"` | 預設管理者密碼（登入後請務必修改） |
| 第 35 行 | `security.session_hours` | int | `12` | 登入 Token 有效小時數 |
| 第 38 行 | `http.timeout_seconds` | int | `12` | 外部 API HTTP 連線逾時秒數 |
| 第 39 行 | `http.user_agent` | string | `"NordicHeritageGuide/1.0 (...)"` | 呼叫 Wikipedia / OSM 等公開 API 時附帶的 User-Agent |

---

### 2.2 `data/countries.json`（北歐五國主檔）

檔案格式為 JSON 陣列，共 **5 列（Row）**（第 2–6 行，每行 1 國），每列包含 **14 個欄位（Column）**：

| 欄位順序 | 欄位名稱 | 型別 | 必填 | 範例（以第 2 行丹麥為例） | 說明 |
|---|---|---|---|---|---|
| 1 | `code` | string | 是 | `"DK"` | ISO 3166-1 國碼（`DK` / `NO` / `SE` / `FI` / `IS`） |
| 2 | `name_zh` | string | 是 | `"丹麥"` | 繁體中文國名 |
| 3 | `name_en` | string | 是 | `"Denmark"` | 英文國名 |
| 4 | `name_local` | string | 否 | `"Danmark"` | 當地語言國名 |
| 5 | `capital_zh` | string | 是 | `"哥本哈根"` | 首都繁體中文名 |
| 6 | `capital_en` | string | 是 | `"Copenhagen"` | 首都英文名 |
| 7 | `currency` | string | 否 | `"DKK 丹麥克朗"` | 當地貨幣 |
| 8 | `languages` | string | 否 | `"丹麥語"` | 官方語言 |
| 9 | `lat` | float | 是 | `55.6761` | 首都／國家地圖中心緯度 |
| 10 | `lng` | float | 是 | `12.5683` | 首都／國家地圖中心經度 |
| 11 | `zoom` | int | 否 | `7` | 地圖預設縮放層級 |
| 12 | `emergency` | string | 否 | `"112"` | 當地緊急救援電話 |
| 13 | `tourism_url` | string | 否 | `"https://www.visitdenmark.com/"` | 國家官方觀光局網站 |
| 14 | `transit_url` | string | 否 | `"https://www.rejseplanen.dk/"` | 國家官方大眾運輸查詢網站 |

---

### 2.3 `data/places.json` 與 `data/seed/places_{CODE}.json`（景點與文史結構化資料庫）

- 檔案位置：
  - 分國原始檔：`data/seed/places_DK.json`、`places_NO.json`、`places_SE.json`、`places_FI.json`、`places_IS.json`（各 20 筆景點、40 筆史料）
  - 合併正式檔：`data/places.json`（共 **100 筆景點、200 筆史料**，可執行 `python scripts/merge_seed.py` 重新驗證並合併）
- 結構為 JSON 陣列（每筆物件為一個 `Place` 實體，內嵌 `histories` 陣列對應 `History` 實體，1 對多關聯，對應 Class Diagram）。

#### (A) `Place`（景點）欄位規格（28 欄）

| 欄位序 | 欄位名稱 | 型別 | 必填 | 驗證規則／允許值 | 說明 |
|---|---|---|---|---|---|
| 1 | `id` | string | 是（新增時可留白自動產生） | `{國碼}-{三碼流水號}`，例 `DK-001` | 景點唯一主鍵 |
| 2 | `country` | string | 是 | `DK` / `NO` / `SE` / `FI` / `IS` | 所屬國家代碼 |
| 3 | `city_zh` | string | 是 | 非空字串 | 城市（繁體中文） |
| 4 | `city_en` | string | 是 | 非空字串 | 城市（英文） |
| 5 | `name_zh` | string | 是 | 非空字串 | 景點名稱（台灣慣用繁中譯名） |
| 6 | `name_en` | string | 是 | 非空字串 | 景點英文名稱 |
| 7 | `name_local` | string | 否 | 字串 | 當地語言原名 |
| 8 | `category` | string | 是 | `castle`, `palace`, `church`, `museum`, `fortress`, `old_town`, `monument`, `historic_site`, `architecture`, `nature_heritage` | 景點分類代碼 |
| 9 | `era` | string | 否 | 例 `"1606–1624"` | 建造／歷史年代 |
| 10 | `lat` | float | 是 | 北歐範圍 `54.0 ~ 72.0` | WGS84 緯度 |
| 11 | `lng` | float | 是 | 北歐範圍 `-25.0 ~ 32.0` | WGS84 經度 |
| 12 | `address` | string | 否 | 當地街道地址 | 景點地址 |
| 13 | `summary_zh` | string | 是 | 建議 60–120 字繁中 | 繁中簡介 |
| 14 | `summary_en` | string | 否 | 建議 1–2 句英文 | 英文簡介 |
| 15 | `tags` | array[string] | 否 | JSON 陣列；CSV 以 `\|` 分隔，例 `維京\|世界遺產` | 主題標籤（供搜尋與 AI 推薦比對） |
| 16 | `unesco` | boolean | 否 | `true` / `false` | 是否為聯合國教科文組織世界遺產 |
| 17 | `opening_hours_zh` | string | 否 | 建議附註「（請以官網公告為準）」 | 開放時間說明 |
| 18 | `ticket_zh` | string | 否 | 例 `"免費參觀"` 或 `"成人約 NOK 200（請以官網為準）"` | 票價說明 |
| 19 | `official_url` | string | 否 | 須為 `http://` 或 `https://` 開頭 | 景點官方網站 |
| 20 | `phone` | string | 否 | 電話字串（空白由管理者補填） | 官方聯絡電話（章程 A8 風險因應） |
| 21 | `wiki_title` | string | 否 | 英文 Wikipedia 精確條目標題，例 `"Rosenborg Castle"` | 用於透過 Wikipedia REST API 自動抓圖 |
| 22 | `image_url` | string | 否 | 須為 `http(s)://` | 自訂圖片網址（空白時自動用 `wiki_title` 抓圖） |
| 23 | `visit_minutes` | int | 否 | 正整數，預設 `60` | 建議停留參觀分鐘數（用於路線總時間估算） |
| 24 | `source_name` | string | 是 | 例 `"Wikipedia"` 或官方單位名稱 | 資料來源名稱（章程 A9 驗收必備） |
| 25 | `source_url` | string | 是 | 須為 `http(s)://` | 資料來源出處網址 |
| 26 | `license` | string | 是 | 例 `"CC BY-SA 4.0"` | 圖文授權條款 |
| 27 | `verified_at` | string | 否 | `YYYY-MM-DD` 或空白 | 人工查核日期；**空白或逾 180 天時前台自動標示「資訊待確認」** |
| 28 | `status` | string | 否 | `active`（上架，預設）/ `inactive`（軟刪除下架） | 僅後台控制，種子檔可省略 |

#### (B) `histories`（歷史故事）欄位規格（9 欄，於 JSON 內嵌在每個景點的 `histories` 陣列中）

| 欄位序 | 欄位名稱 | 型別 | 必填 | 說明 |
|---|---|---|---|---|
| 1 | `id` | string | 是（新增可留白自動產生） | 史料編號，例 `DK-001-H1` |
| 2 | `place_id` | string | CSV/API 必填（JSON 內嵌自動帶入） | 所屬景點編號（外鍵 → `places.id`） |
| 3 | `year_range` | string | 否 | 年代區間，例 `"1299–1400s"` |
| 4 | `title_zh` | string | 是 | 歷史事件／故事標題（繁中） |
| 5 | `title_en` | string | 否 | 標題（英文） |
| 6 | `content_zh` | string | 是 | 歷史敘述（繁中，建議 80–150 字，須具明確年代或史實） |
| 7 | `content_en` | string | 否 | 歷史敘述（英文） |
| 8 | `source_url` | string | 是 | 該則史料的參考來源網址 |
| 9 | `sort_order` | int | 否 | 顯示順序（由小到大，預設依陣列順序 `0, 1, ...`） |

---

### 2.4 後台匯入／匯出用 CSV 格式（`places.csv`、`histories.csv`）

- 可由後台 `/admin` → **「⇅ 匯入 / 匯出」** 直接下載標準範本（UTF-8 with BOM，Excel 開啟不亂碼）。
- **第 1 列（Row 1）為欄位表頭（Header）**，第 2 列起每列一筆資料：
  - `places.csv` 表頭欄位（28 欄，順序與 `app/entities.py` 的 `PLACE_FIELDS` 一致）：
    `id,country,city_zh,city_en,name_zh,name_en,name_local,category,era,lat,lng,address,summary_zh,summary_en,tags,unesco,opening_hours_zh,ticket_zh,official_url,phone,wiki_title,image_url,visit_minutes,source_name,source_url,license,verified_at,status`
  - `histories.csv` 表頭欄位（9 欄，順序與 `HISTORY_FIELDS` 一致）：
    `id,place_id,year_range,title_zh,title_en,content_zh,content_en,source_url,sort_order`
- 匯入規則：同 `id` 覆蓋更新（UPSERT）；`id` 留白自動產生新流水號；驗證失敗的列會於畫面回傳錯誤清單而不影響其他合法列。

---

## 三、所需資料來源網站總整理（文史校對、開放資料、官方觀光與交通）

> 依章程 **A7（資料合法授權查證）** 與 **A8（開放時間／票價抽檢）**，團隊可透過以下官方與公有授權網站擴充或人工查核景點資訊：

### 3.1 跨國文史、世界遺產與地理開放資料

| 類型 | 網站名稱 | 網址 | 授權／用途 |
|---|---|---|---|
| 文史與圖片 | English Wikipedia / Wikimedia Commons | <https://en.wikipedia.org/> / <https://commons.wikimedia.org/> | CC BY-SA 4.0（API 免金鑰，需標註出處） |
| 結構化知識圖譜 | Wikidata（SPARQL 查詢） | <https://query.wikidata.org/> | CC0 公有領域（可批次查座標、建造年份、官網） |
| 世界遺產官方清單 | UNESCO World Heritage Centre | <https://whc.unesco.org/en/list/> | 查核北歐五國世界遺產官方介紹與登錄年份 |
| 歐洲文化遺產庫 | Europeana | <https://www.europeana.eu/> | 歐洲博物館／檔案館數位化歷史文獻與老照片 |
| 開放地圖資料 | OpenStreetMap (Overpass API) | <https://www.openstreetmap.org/> / <https://overpass-turbo.eu/> | ODbL（查詢景點地址、開放時間標籤、座標） |
| 開放氣象 | Open-Meteo | <https://open-meteo.com/> | CC BY 4.0（免金鑰即時天氣預報） |

### 3.2 北歐五國官方觀光、大眾運輸與古蹟管理網站

| 國家 | 國家官方觀光局（票價／開放時間查核） | 官方大眾運輸查詢網站 | 國家文化遺產／古蹟管理機構 |
|---|---|---|---|
| **丹麥 (DK)** | VisitDenmark<br><https://www.visitdenmark.com/> | Rejseplanen<br><https://www.rejseplanen.dk/> | 丹麥宮殿與文化局 (Slots- og Kulturstyrelsen)<br><https://slks.dk/english/> |
| **挪威 (NO)** | Visit Norway<br><https://www.visitnorway.com/> | Entur（全國大眾運輸開放資料）<br><https://entur.no/> | 挪威文化遺產局 (Riksantikvaren)<br><https://www.riksantikvaren.no/en/> |
| **瑞典 (SE)** | Visit Sweden<br><https://visitsweden.com/> | SL（斯德哥爾摩）／ Trafiklab（開放資料）<br><https://sl.se/en> / <https://www.trafiklab.se/> | 瑞典國家遺產委員會 (Riksantikvarieämbetet)<br><https://www.raa.se/in-english/> |
| **芬蘭 (FI)** | Visit Finland<br><https://www.visitfinland.com/> | HSL（赫爾辛基）／ Digitransit（開放 API）<br><https://www.hsl.fi/en> / <https://digitransit.fi/en/> | 芬蘭遺產局 (Museovirasto)<br><https://www.museovirasto.fi/en/> |
| **冰島 (IS)** | Visit Iceland<br><https://www.visiticeland.com/> | Strætó<br><https://straeto.is/en> | 冰島文化遺產局 (Minjastofnun Íslands)<br><https://www.minjastofnun.is/> |

---

## 四、系統內部 REST API 一覽表（對應 CRUD Matrix）

所有 API 回傳 UTF-8 JSON；需登入端點於 Header 帶入 `Authorization: Bearer <token>`；`POST` 請求可附帶 `X-Request-Id` 防止重複送出（重複時回傳 `409 Conflict`）。

### 4.1 公開端點（免登入）

| Method | 路徑 | 對應 UML 用例 | 說明 |
|---|---|---|---|
| `GET` | `/api/health` | 系統狀態 | 回傳版本、外部服務啟用狀態、本月 API 用量與分類表 |
| `GET` | `/api/countries` | 用例 1 | 取得北歐五國清單與各國上架景點數 |
| `GET` | `/api/places` | 用例 1 | 查詢景點，支援 `?q=&country=&category=&unesco=1&lat=&lng=` |
| `GET` | `/api/places/{id}` | 用例 1、6 | 取得景點完整資訊、史料陣列（`histories`）與查核狀態 |
| `GET` | `/api/places/{id}/media` | 用例 1 | 取得景點圖片（Wikipedia API＋本地快取） |
| `GET` | `/api/places/{id}/weather` | 用例 1 | 取得景點即時與 3 日天氣（Open-Meteo＋快取） |
| `GET` | `/api/places/{id}/guide` | 用例 3 | 取得歷史文化導覽解說（`?lang=zh-TW\|en&style=standard\|story\|kids`） |
| `POST` | `/api/places/{id}/ask` | 用例 3 | 針對該景點提問（Body：`{"question","lang"}`） |
| `GET` | `/api/nearby` | 用例 1、4 | 依 `?lat=&lng=&radius=3000` 查詢附近景點 |
| `GET` | `/api/histories` | 用例 6 | 檢索結構化史料（`?q=&place_id=`） |
| `POST` | `/api/recognize` | 用例 2 | AI 歷史建築照片辨識（Body：`{"image": "<base64>", "mime", "lat", "lng"}`） |
| `POST` | `/api/translate` | 用例 7 | 多語自動翻譯（Body：`{"text","target","source"}`） |
| `POST` | `/api/route` | 用例 4 | 多點路線規劃（Body：`{"place_ids":[], "origin", "mode", "optimize", "lang"}`） |
| `POST` | `/api/recommend` | AI 推薦 | 自然語言旅遊行程推薦（Body：`{"text","lang","country"}`） |
| `POST` | `/api/ai/chat` | 懸浮 Gemini 助手 | 上下文感知對話（行程規劃、景點歷史問答、附近景點與維基、即時匯率） |
| `GET` | `/api/exchange-rates` | 旅遊資訊 | 北歐五國（DKK/NOK/SEK/EUR/ISK）對台幣即時參考匯率 |
| `GET` | `/api/geocode` | 用例 4 / 地圖 | 北歐地址／飯店／車站定位（`?q=&limit=5`，串接 Nominatim） |
| `GET` | `/api/wiki-nearby` | 用例 1 / 地圖 | 查詢座標附近 Wikipedia 歷史地標（`?lat=&lng=&radius=1500`） |
| `GET` | `/api/offline-pack` | 離線防呆 | 一次打包所有上架景點、史料、國家與匯率供前端離線使用 |

### 4.2 使用者帳號、收藏與行程端點（`Authorization: Bearer <token>`）

| Method | 路徑 | 權限 | 說明 |
|---|---|---|---|
| `POST` | `/api/auth/register` | 公開 | 註冊遊客帳號（`username`, `password`, `name`, `preferred_lang`） |
| `POST` | `/api/auth/login` | 公開 | 登入取得 Session Token |
| `POST` | `/api/auth/logout` | 已登入 | 登出並撤銷 Token |
| `GET` / `PUT` | `/api/me` | 已登入 | 讀取／修改個人暱稱與語系偏好（`User` R/U） |
| `POST` | `/api/me/password` | 已登入 | 修改密碼（`old_password`, `new_password`） |
| `GET` / `POST` | `/api/favorites` | 已登入 | 查詢／新增收藏景點（用例 5） |
| `DELETE` | `/api/favorites/{id}` | 已登入 | 移除收藏景點 |
| `GET` / `POST` | `/api/itineraries` | 已登入 | 查詢／建立收藏行程（`Itinerary` C/R） |
| `GET` / `PUT` / `DELETE` | `/api/itineraries/{id}` | 已登入（本人） | 檢視／更新／刪除行程（`Itinerary` R/U/D） |

### 4.3 資料庫管理者後台端點（僅限 `role == "admin"`，否則回傳 `403`）

| Method | 路徑 | 對應活動圖 8 | 說明 |
|---|---|---|---|
| `GET` | `/api/admin/stats` | 儀表板 | 各國景點數、待確認數、缺來源數、API 月用量 |
| `GET` | `/api/admin/places` | 查詢（含下架） | 列出所有景點（`?include_inactive=1&q=&country=`） |
| `GET` | `/api/admin/places/{id}` | 檢視單筆 | 含下架景點之完整資料與史料 |
| `POST` / `PUT` | `/api/admin/places` / `/{id}` | 新增／更新 | 經格式校驗後寫入 DB、清解說快取、寫入稽核日誌 |
| `POST` | `/api/admin/places/{id}/status` | 軟刪除／上架 | Body：`{"status":"active"\|"inactive"}` |
| `DELETE` | `/api/admin/places/{id}` | 永久刪除 | 刪除景點與關聯史料／收藏，寫入稽核日誌 |
| `POST` / `DELETE` | `/api/admin/histories` / `/{hid}` | 維護史料 | 新增、更新或刪除史料 |
| `POST` | `/api/admin/import` | 批次匯入 | 支援 `format="json"` 或 `"csv"`（`kind="places"\|"histories"`） |
| `GET` | `/api/admin/export` | 批次匯出 | `?format=json\|csv&kind=places\|histories` |
| `GET` / `DELETE` | `/api/admin/itineraries` / `/{iid}` | 清理失效行程 | 對應 CRUD Matrix 用例 8 對 `Itinerary` 的 R/D 權限 |
| `GET` | `/api/admin/audit` | 稽核日誌 | 查詢最近 200 筆管理者操作紀錄 |
| `POST` | `/api/admin/cache/clear` | 更新前台快取 | 依前綴（`guide:`、`wiki:`、`tr:` 或全部）清除 `api_cache` |
| `GET` / `PUT` | `/api/admin/config` | API 設定 | 檢視（金鑰遮罩）與即時更新 `config.json`，免重啟伺服器 |
| `POST` | `/api/admin/probe-apis` | 連線測試 | 一鍵探測全系統 9 項外部 API 連線狀態與延遲（ms） |
| `GET` | `/api/admin/json-files` | JSON 狀態 | 檢視 `config.json`、`countries.json`、`places.json` 及 5 國 seed 檔狀態 |
| `POST` | `/api/admin/seed-sync` | JSON 同步 | `direction="from_seed"`（由 seed 同步進 DB）或 `"to_json"`（由 DB 寫回全部 JSON） |
