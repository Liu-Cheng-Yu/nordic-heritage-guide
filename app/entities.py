"""Domain_Entities：User、Place、History、Itinerary（對應 Class Diagram 的 «entity»）。

欄位規格同時用於：資料驗證（HeritageAdminService.validateData）、CSV/JSON 匯入、
以及 docs/API與資料規格.md 中的「欄位（行列）」說明。
"""
from dataclasses import dataclass, field, asdict
from typing import List, Optional

CATEGORIES = {
    "castle": "城堡", "palace": "宮殿", "church": "教堂", "museum": "博物館",
    "fortress": "要塞", "old_town": "老城區", "monument": "紀念建築",
    "historic_site": "歷史遺址", "architecture": "特色建築", "nature_heritage": "自然與文化遺產",
}
COUNTRY_CODES = ["DK", "NO", "SE", "FI", "IS"]
LANGS = ["zh-TW", "en"]
ROLES = ["tourist", "admin"]

# (欄位, 型別, 必填, 說明)
PLACE_FIELDS = [
    ("id", "str", True, "景點編號，格式 國碼-三碼流水號，例 DK-001"),
    ("country", "str", True, "國家代碼 DK/NO/SE/FI/IS"),
    ("city_zh", "str", True, "城市（繁中）"),
    ("city_en", "str", True, "城市（英）"),
    ("name_zh", "str", True, "景點名稱（繁中）"),
    ("name_en", "str", True, "景點名稱（英）"),
    ("name_local", "str", False, "當地語言名稱"),
    ("category", "str", True, "分類代碼：" + "/".join(CATEGORIES)),
    ("era", "str", False, "年代"),
    ("lat", "float", True, "緯度（WGS84）"),
    ("lng", "float", True, "經度（WGS84）"),
    ("address", "str", False, "地址"),
    ("summary_zh", "str", True, "簡介（繁中）"),
    ("summary_en", "str", False, "簡介（英）"),
    ("tags", "list", False, "標籤陣列；CSV 以 | 分隔"),
    ("unesco", "bool", False, "是否為世界遺產"),
    ("opening_hours_zh", "str", False, "開放時間（需標查核日期）"),
    ("ticket_zh", "str", False, "票價（需標查核日期）"),
    ("official_url", "str", False, "官方網站"),
    ("phone", "str", False, "官方聯絡電話"),
    ("wiki_title", "str", False, "英文維基百科條目標題（用於抓取圖片與摘要）"),
    ("image_url", "str", False, "自訂圖片網址（空白則自動抓 Wikipedia 圖）"),
    ("visit_minutes", "int", False, "建議參觀分鐘數"),
    ("source_name", "str", True, "資料來源名稱"),
    ("source_url", "str", True, "資料來源網址"),
    ("license", "str", True, "授權條款，例 CC BY-SA 4.0"),
    ("verified_at", "str", False, "人工查核日期 YYYY-MM-DD；空白或逾 180 天 → 前台顯示「資訊待確認」"),
    ("status", "str", False, "active（上架）/ inactive（軟刪除下架）"),
]

HISTORY_FIELDS = [
    ("id", "str", True, "史料編號，例 DK-001-H1"),
    ("place_id", "str", True, "所屬景點編號（外鍵 → places.id）"),
    ("year_range", "str", False, "年代區間"),
    ("title_zh", "str", True, "標題（繁中）"),
    ("title_en", "str", False, "標題（英）"),
    ("content_zh", "str", True, "內容（繁中）"),
    ("content_en", "str", False, "內容（英）"),
    ("source_url", "str", True, "史料來源網址"),
    ("sort_order", "int", False, "排序"),
]


@dataclass
class User:
    userId: str
    name: str
    role: str = "tourist"
    preferredLang: str = "zh-TW"

    def getProfile(self):
        return asdict(self)

    def setPreferredLang(self, lang: str):
        if lang not in LANGS:
            raise ValueError("unsupported language")
        self.preferredLang = lang

    def isAdmin(self) -> bool:
        return self.role == "admin"


@dataclass
class History:
    historyId: str
    placeId: str
    yearRange: str
    title: str
    content: str

    def getFormattedStory(self) -> str:
        return f"【{self.yearRange}】{self.title}\n{self.content}"


@dataclass
class Place:
    placeId: str
    countryCode: str
    name: str
    lat: float
    lng: float
    seasonTag: str = ""
    histories: List[History] = field(default_factory=list)

    def getPlaceSummary(self) -> str:
        return f"{self.name}（{self.countryCode}）"


@dataclass
class Itinerary:
    itineraryId: str
    userId: str
    title: str
    countries: List[str] = field(default_factory=list)
    placeIds: List[str] = field(default_factory=list)
    routeData: Optional[dict] = None

    def addPlace(self, place_id: str):
        if place_id not in self.placeIds:
            self.placeIds.append(place_id)

    def removePlace(self, place_id: str):
        self.placeIds = [p for p in self.placeIds if p != place_id]

    def getRouteSummary(self):
        return self.routeData or {}


def coerce(value, typ):
    """把 CSV / 表單字串轉為欄位型別。"""
    if value is None:
        return None
    if typ == "float":
        return float(value)
    if typ == "int":
        return int(float(value)) if str(value).strip() != "" else 0
    if typ == "bool":
        return value if isinstance(value, bool) else str(value).strip().lower() in ("1", "true", "yes", "y", "是")
    if typ == "list":
        if isinstance(value, list):
            return value
        return [t.strip() for t in str(value).split("|") if t.strip()]
    return str(value).strip()
