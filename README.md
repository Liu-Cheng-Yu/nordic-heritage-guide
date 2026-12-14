# 旅遊和歷史攻略助手系統（北歐五國）

> 系統分析與設計第三組專題實作系統（可直接使用版本）  
> 涵蓋北歐五國：**丹麥 (DK)、挪威 (NO)、瑞典 (SE)、芬蘭 (FI)、冰島 (IS)**，內建 **100 處歷史文化景點、200 筆結構化史料**（各國 20 處／40 筆），零外部套件相依，執行 `python server.py` 即可啟動。

---

## 快速啟動

```powershell
python server.py
```

- 遊客手機版（響應式 PWA）：<http://localhost:8000>
- 資料庫管理者後台：<http://localhost:8000/admin>（預設帳號 `admin` / `admin123`，登入後請於遊客版「我的」修改密碼）
- 執行自動化測試：`python -m unittest discover -s tests -v`

---

## 功能與 UML 設計對照

| UML 用例 / 模組 | 實作位置 | 功能說明 |
|---|---|---|
| **1. 查詢景點** | `app/domain.py` (`HeritageQueryService`)、`static/js/app.js` | 關鍵字（含史料全文）、國家、分類、世界遺產、附近距離排序 |
| **2. AI 歷史建築辨識** | `app/workflow.py` (`RecognitionController`)、`app/adapters.py` (`AIVisionAdapter`) | 手機拍照／上傳照片（自動縮圖並移除 EXIF），以 Gemini 多模態辨識；無金鑰或失敗時依 GPS 附近景點推估並提供重試指引 |
| **3. 歷史文化解說與語音** | `app/domain.py` (`CultureNarrator`)、`static/js/app.js` | 依據結構化資料庫史料生成「標準／故事／親子」解說與 AI 問答；無金鑰退回預設標準解說；內建 Web Speech 語音導覽播放 |
| **4. 旅行路線規劃與交通導航** | `app/workflow.py` (`RoutePlannerService`)、`app/adapters.py` (`MapNavigationAdapter`) | 支援步行／開車（OSRM）與大眾運輸（Google Routes API）、多點最近鄰最佳化、Leaflet 互動地圖繪製、無網路自動切換離線估算＋Google Maps 連結 |
| **5. 收藏喜愛景點與路線** | `app/workflow.py` (`BookmarkService`) | 帳號登入驗證、景點收藏、多日行程命名儲存／載入／更新／刪除 |
| **6. 檢索結構化文史資料庫** | `app/repository.py` (`HeritageRepository`) | SQLite 關聯結構（`countries`、`places`、`histories`、`users`、`favorites`、`itineraries`、`api_cache`、`api_usage`、`audit_log`） |
| **7. 多語資料自動翻譯** | `app/adapters.py` (`TranslationAdapter`)、`static/js/i18n.js` | 全介面繁中／英文即時切換；解說與史料支援 12 語系翻譯（Gemini 優先、MyMemory 免費備援）＋本機快取 |
| **8. 維護景點與文史資料** | `app/domain.py` (`HeritageAdminService`)、`static/admin.html` | 管理者權限驗證、儀表板品質監控、景點與史料 CRUD、格式校驗、軟刪除下架、JSON/CSV 批次匯入匯出、稽核日誌與快取清除 |
| **AI 行程推薦（懸浮可拖移 Gemini 助手）** | `app/workflow.py` (`GuideWorkflowService.chat` / `recommend`)、`static/js/app.js` | 仿 Google Maps 上 Gemini 的懸浮球與對話面板（滑鼠／觸控自由拖移、靠邊自動吸附、上下文感知）；支援行程規劃、地圖路線疊加、景點問答、附近地標與即時台幣匯率查詢（無金鑰採規則式引擎，通過 20 組情境測試） |
| **API 與 JSON 串接中心** | `app/adapters.py`、`static/admin.html` | 內建 9 項外部 API 串接（Gemini、Google Routes、Entur 挪威大眾運輸、OSRM、Nominatim、Wikipedia REST＋GeoSearch、Open-Meteo、Open Exchange Rates、MyMemory），可於後台一鍵連線測試、線上編輯 `config.json` 與雙向同步 8 個 JSON 檔 |

---

## 專案目錄結構

```text
nordic-heritage-guide/
├── server.py                  # HTTP 伺服器與依賴組裝進入點（含防重複送出與資安標頭）
├── config.example.json        # API 金鑰與系統設定範本（啟動時自動複製為 config.json）
├── app/                       # 分層後端（對應 Package Diagram）
│   ├── config.py              # 設定檔與環境變數載入
│   ├── entities.py            # Domain_Entities：User, Place, History, Itinerary 與欄位規格
│   ├── repository.py          # Data_And_AI_Integration：SQLite 資料庫存取
│   ├── adapters.py            # Data_And_AI_Integration：外部 API Adapters 與 OfflineCacheManager
│   ├── domain.py              # Heritage_Domain：查詢、解說組織、後台校驗與匯入匯出
│   └── workflow.py            # TourGuide_Workflow：認證、辨識、路線規劃、收藏、推薦流程協調
├── data/
│   ├── countries.json         # 北歐五國基本資料（5 國）
│   ├── places.json            # 合併後之 100 處景點、200 筆史料正式種子檔
│   └── seed/places_{CODE}.json# 分國景點與史料原始檔（DK / NO / SE / FI / IS）
├── static/                    # Presentation Layer（TouristUI / AudioMapView / AdminUI）
│   ├── index.html             # 遊客響應式手機版網頁
│   ├── admin.html             # 資料庫管理者後台
│   ├── sw.js                  # Service Worker 離線快取
│   ├── manifest.webmanifest   # PWA 設定
│   ├── css/                   # app.css、admin.css
│   ├── js/                    # i18n.js、api.js、app.js、admin.js
│   └── vendor/leaflet/        # 本地化 Leaflet 地圖套件（不依賴外部 CDN）
├── scripts/
│   └── merge_seed.py          # 驗證並合併 data/seed/places_*.json 為 data/places.json
├── tests/
│   └── test_system.py         # 10 組端對端自動化測試（含 20 組推薦情境與 RBAC 驗證）
└── docs/
    ├── API與資料規格.md        # 外部 API 申請網站、JSON/CSV 完整行列規格與資料來源網站
    └── 部署與維護指南.md       # 啟動、手機實測、HTTPS 雲端部署與資安檢核表
```

---

## 詳細文件

- **[API 串接規格、JSON/CSV 行列定義與資料來源網站清單](docs/API與資料規格.md)**
- **[部署、手機實測與維護指南](docs/部署與維護指南.md)**
