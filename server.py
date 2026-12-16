"""旅遊和歷史攻略助手系統（北歐五國）— 伺服器進入點。

啟動：python server.py        （僅需 Python 3.9+，無需安裝任何套件）
瀏覽：http://localhost:8000          遊客手機版（TouristUI / AudioMapView）
      http://localhost:8000/admin    後台維護（AdminUI）
"""
import gzip
import json
import mimetypes
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from app import config
from app.adapters import (AIVisionAdapter, ExchangeRateAdapter, GeminiLLMAdapter, GeocodingAdapter,
                          MapNavigationAdapter, OfflineCacheManager, TranslationAdapter, WeatherAdapter,
                          WikipediaMediaAdapter, probe_all_apis)
from app.domain import CultureNarrator, HeritageAdminService, HeritageQueryService
from app.entities import CATEGORIES
from app.repository import HeritageRepository
from app.workflow import (AuthService, BookmarkService, GuideWorkflowService, RecognitionController,
                          RoutePlannerService)

VERSION = "1.1.0"
MAX_BODY = 9 * 1024 * 1024  # 照片 base64 上限


class App:
    """組裝各層物件（依賴注入）。"""

    def __init__(self, db_path=None):
        self.repo = HeritageRepository(db_path)
        self.cache = OfflineCacheManager(self.repo)
        self.llm = GeminiLLMAdapter(self.repo)
        self.vision = AIVisionAdapter(self.llm)
        self.translator = TranslationAdapter(self.llm, self.cache)
        self.nav = MapNavigationAdapter(self.repo)
        self.geocoder = GeocodingAdapter(self.repo, self.cache)
        self.fx = ExchangeRateAdapter(self.repo, self.cache)
        self.query = HeritageQueryService(self.repo, self.cache, WikipediaMediaAdapter(self.repo), WeatherAdapter(self.repo))
        self.narrator = CultureNarrator(self.llm, self.cache)
        self.admin = HeritageAdminService(self.repo, self.cache)
        self.auth = AuthService(self.repo)
        self.recognition = RecognitionController(self.repo, self.vision, self.query)
        self.routes = RoutePlannerService(self.repo, self.nav)
        self.bookmarks = BookmarkService(self.repo)
        self.guide = GuideWorkflowService(self.repo, self.llm, self.narrator, self.translator, self.query, self.fx)
        self._recent = {}
        self._recent_lock = threading.Lock()
        self._login_fails = {}     # key (ip or user:name) -> [timestamps]
        self._reg_attempts = {}    # ip -> [timestamps]

    def check_login_rate(self, ip, username="", limit=5, window=300):
        """防暴力破解：同一 IP 或同一帳號於 5 分鐘內失敗達 5 次則鎖定 5 分鐘。"""
        now = time.time()
        keys = [f"ip:{ip}"] + ([f"u:{username.strip().lower()}"] if username else [])
        with self._recent_lock:
            for k in keys:
                ts = [t for t in self._login_fails.get(k, []) if now - t < window]
                self._login_fails[k] = ts
                if len(ts) >= limit:
                    return False
        return True

    def record_login_fail(self, ip, username="", endpoint="login"):
        now = time.time()
        keys = [f"ip:{ip}"] + ([f"u:{username.strip().lower()}"] if username else [])
        max_cnt = 0
        with self._recent_lock:
            for k in keys:
                ts = [t for t in self._login_fails.get(k, []) if now - t < 300]
                ts.append(now)
                self._login_fails[k] = ts
                max_cnt = max(max_cnt, len(ts))
        if max_cnt >= 5:
            self.repo.audit(username or "unknown", "login_lockout", "auth", ip, f"{endpoint} 連續失敗 {max_cnt} 次")

    def clear_login_fail(self, ip, username=""):
        with self._recent_lock:
            self._login_fails.pop(f"ip:{ip}", None)
            if username:
                self._login_fails.pop(f"u:{username.strip().lower()}", None)

    def check_register_rate(self, ip, limit=3, window=900):
        """防大量灌帳號：同一 IP 於 15 分鐘內最多註冊 3 次。"""
        now = time.time()
        with self._recent_lock:
            ts = [t for t in self._reg_attempts.get(ip, []) if now - t < window]
            if len(ts) >= limit:
                self._reg_attempts[ip] = ts
                return False
            ts.append(now)
            self._reg_attempts[ip] = ts
        return True

    def is_duplicate(self, req_id, window=8):
        """防止使用者連按兩次送出：同一個 X-Request-Id 在 window 秒內只處理一次。"""
        if not req_id:
            return False
        now = time.time()
        with self._recent_lock:
            for k in [k for k, t in self._recent.items() if now - t > window]:
                del self._recent[k]
            if req_id in self._recent:
                return True
            self._recent[req_id] = now
        return False


class HttpError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status, self.message = status, message


ROUTES = []


def route(method, pattern, auth=None):
    """auth: None=公開、'user'=需登入、'admin'=需管理員"""
    def deco(fn):
        ROUTES.append((method, re.compile("^" + pattern + "$"), auth, fn))
        return fn
    return deco


def fnum(v):
    try:
        return float(v) if v not in (None, "") else None
    except ValueError:
        return None


# ===================== 公開 API =====================
@route("GET", "/api/health")
def health(app, req):
    return {"ok": True, "version": VERSION, "services": {
        "gemini_ai": app.llm.enabled, "google_transit": bool(config.get("google_maps", "api_key")),
        "entur_norway_transit": True, "osrm_routing": True, "wikipedia_media": True, "wikipedia_geosearch": True,
        "open_meteo_weather": True, "nominatim_geocoding": True, "exchange_rates": True,
        "mymemory_translation": True, "tts": "browser-web-speech"}, "usage_this_month": app.repo.usage_get(),
        "categories": CATEGORIES}


@route("GET", "/api/countries")
def countries(app, req):
    return app.repo.list_countries()


@route("GET", "/api/places")
def places(app, req):
    q = req.query
    return app.query.search(q.get("q", ""), q.get("country", ""), q.get("category", ""),
                            q.get("unesco") in ("1", "true"), fnum(q.get("lat")), fnum(q.get("lng")))


@route("GET", r"/api/places/(?P<pid>[\w-]+)")
def place_detail(app, req, pid):
    p = app.query.getHeritageInfo(pid)
    if not p:
        raise HttpError(404, "查無此景點")
    if req.user:
        p["favorited"] = any(f["id"] == pid for f in app.repo.list_favorites(req.user["id"]))
    return p


@route("GET", r"/api/places/(?P<pid>[\w-]+)/media")
def place_media(app, req, pid):
    p = app.repo.queryHeritageDB(pid)
    if not p:
        raise HttpError(404, "查無此景點")
    return app.query.media(p)


@route("GET", r"/api/places/(?P<pid>[\w-]+)/weather")
def place_weather(app, req, pid):
    p = app.repo.queryHeritageDB(pid)
    if not p:
        raise HttpError(404, "查無此景點")
    return app.query.weather_for(p)


@route("GET", r"/api/places/(?P<pid>[\w-]+)/guide")
def place_guide(app, req, pid):
    lang = req.query.get("lang") or (req.user or {}).get("preferred_lang") or "zh-TW"
    g = app.guide.guide(pid, lang, req.query.get("style", "standard"))
    if not g:
        raise HttpError(404, "查無此景點")
    return g


@route("POST", r"/api/places/(?P<pid>[\w-]+)/ask")
def place_ask(app, req, pid):
    p = app.query.getHeritageInfo(pid)
    if not p:
        raise HttpError(404, "查無此景點")
    question = (req.body.get("question") or "").strip()[:300]
    if not question:
        raise HttpError(400, "請輸入問題")
    return app.narrator.answer(p, question, req.body.get("lang", "zh-TW"))


@route("GET", "/api/nearby")
def nearby(app, req):
    lat, lng = fnum(req.query.get("lat")), fnum(req.query.get("lng"))
    if lat is None or lng is None:
        raise HttpError(400, "需要 lat、lng")
    return app.query.nearby(lat, lng, float(req.query.get("radius", 3000)), 20)


@route("GET", "/api/histories")
def histories(app, req):
    return app.repo.search_histories(req.query.get("q", ""), req.query.get("place_id", ""))


@route("POST", "/api/recognize")
def recognize(app, req):
    b = req.body
    img = b.get("image", "")
    if "," in img[:100]:  # data URL
        img = img.split(",", 1)[1]
    return app.recognition.processRecognition(img, b.get("mime", "image/jpeg"), fnum(b.get("lat")), fnum(b.get("lng")))


@route("POST", "/api/translate")
def translate(app, req):
    text = (req.body.get("text") or "").strip()
    if not text:
        raise HttpError(400, "缺少 text")
    if len(text) > 4000:
        raise HttpError(400, "文字過長（上限 4000 字）")
    try:
        return app.guide.translate(text, req.body.get("target", "en"), req.body.get("source"))
    except ValueError as e:
        raise HttpError(400, str(e))
    except Exception as e:
        raise HttpError(503, "翻譯服務暫時無法使用：" + str(e)[:100])


@route("POST", "/api/route")
def plan_route(app, req):
    b = req.body
    r = app.routes.plan(b.get("place_ids") or [], b.get("origin"), b.get("mode", "walking"),
                        b.get("optimize", True), b.get("lang", "zh-TW"))
    if not r.get("ok"):
        raise HttpError(400, r.get("error"))
    return r


@route("POST", "/api/recommend")
def recommend(app, req):
    r = app.guide.recommend(req.body.get("text", ""), req.body.get("lang", "zh-TW"), req.body.get("country"))
    if not r.get("ok"):
        raise HttpError(400, r.get("error"))
    return r


@route("POST", "/api/ai/chat")
def ai_chat(app, req):
    b = req.body
    r = app.guide.chat(b.get("message", ""), b.get("lang", "zh-TW"), b.get("context"))
    if not r.get("ok"):
        raise HttpError(400, r.get("error"))
    return r


@route("GET", "/api/exchange-rates")
def exchange_rates(app, req):
    return app.fx.get_rates()


@route("GET", "/api/geocode")
def geocode(app, req):
    q = (req.query.get("q") or "").strip()
    if len(q) < 2:
        raise HttpError(400, "請輸入至少 2 個字元的地址或地標名稱")
    try:
        return app.geocoder.search(q, int(req.query.get("limit", 5)))
    except Exception as e:
        raise HttpError(503, "地址定位服務暫時無法使用：" + str(e)[:100])


@route("GET", "/api/wiki-nearby")
def wiki_nearby(app, req):
    lat, lng = fnum(req.query.get("lat")), fnum(req.query.get("lng"))
    if lat is None or lng is None:
        raise HttpError(400, "需要 lat、lng")
    return app.query.wiki_nearby(lat, lng, float(req.query.get("radius", 1500)), int(req.query.get("limit", 8)))


@route("GET", "/api/offline-pack")
def offline_pack(app, req):
    """離線資料包：前端 Service Worker 快取後，斷網仍可查詢景點與史料。"""
    return {"generated_at": time.strftime("%Y-%m-%d %H:%M:%S"), "countries": app.repo.list_countries(),
            "places": [p for p in app.repo.export_all() if p["status"] == "active"],
            "exchange_rates": app.fx.get_rates()}


@route("GET", "/api/bootstrap")
def bootstrap(app, req):
    """首頁一次性載入包：1 次請求取代 5 次串行請求，大幅降低高延遲網路的開頁時間。"""
    return {
        "health": health(app, req),
        "countries": app.repo.list_countries(),
        "places": app.query.search(),
        "exchange_rates": app.fx.get_rates(),
        "user": req.user,
    }


# ===================== 帳號 =====================
@route("POST", "/api/auth/register")
def register(app, req):
    if not app.check_register_rate(req.client_ip):
        app.repo.audit("unknown", "register_throttled", "auth", req.client_ip, "超過註冊速率上限")
        raise HttpError(429, "註冊次數過多，請 15 分鐘後再試")
    b = req.body
    r = app.auth.register(b.get("username"), b.get("password"), b.get("name", ""), b.get("preferred_lang", "zh-TW"))
    if not r["ok"]:
        raise HttpError(400, r["error"])
    return r


@route("POST", "/api/auth/login")
def login(app, req):
    """前台旅客專屬登入：禁止管理員帳號從前台登入，並具防暴力破解鎖定。"""
    uname = req.body.get("username", "")
    if not app.check_login_rate(req.client_ip, uname):
        raise HttpError(429, "登入嘗試過多，請 5 分鐘後再試")
    r = app.auth.login(uname, req.body.get("password"), allowed_role="tourist")
    if not r["ok"]:
        app.record_login_fail(req.client_ip, uname, "tourist_login")
        raise HttpError(r.get("code", 401), r["error"])
    app.clear_login_fail(req.client_ip, uname)
    return r


@route("POST", "/api/admin/auth/login")
def admin_login(app, req):
    """後台管理員專屬登入：僅允許 admin 角色，獨立於前台並具防暴力破解鎖定。"""
    uname = req.body.get("username", "")
    if not app.check_login_rate(req.client_ip, uname):
        raise HttpError(429, "後台登入嘗試過多，請 5 分鐘後再試")
    r = app.auth.login(uname, req.body.get("password"), allowed_role="admin")
    if not r["ok"]:
        app.record_login_fail(req.client_ip, uname, "admin_login")
        raise HttpError(r.get("code", 401), r["error"])
    app.clear_login_fail(req.client_ip, uname)
    app.repo.audit(r["user"]["username"], "admin_login", "auth", req.client_ip, "後台登入成功")
    return r


@route("POST", "/api/auth/logout", auth="user")
def logout(app, req):
    app.repo.delete_session(req.token)
    return {"ok": True}


@route("GET", "/api/me", auth="user")
def me(app, req):
    return req.user


@route("PUT", "/api/me", auth="user")
def update_me(app, req):
    lang = req.body.get("preferred_lang")
    if lang and lang not in ("zh-TW", "en"):
        raise HttpError(400, "preferred_lang 僅支援 zh-TW / en")
    app.repo.update_user(req.user["id"], **{k: v for k, v in req.body.items() if k in ("name", "preferred_lang")})
    return app.repo.getUserById(req.user["id"])


@route("POST", "/api/me/password", auth="user")
def change_pw(app, req):
    r = app.auth.change_password(req.user["id"], req.body.get("old_password"), req.body.get("new_password"))
    if not r["ok"]:
        raise HttpError(400, r["error"])
    return r


@route("GET", "/api/favorites", auth="user")
def fav_list(app, req):
    return app.bookmarks.favorites(req.user["id"])


@route("POST", "/api/favorites", auth="user")
def fav_add(app, req):
    r = app.bookmarks.toggle_favorite(req.user["id"], req.body.get("place_id", ""), True)
    if not r["ok"]:
        raise HttpError(404, r["error"])
    return r


@route("DELETE", r"/api/favorites/(?P<pid>[\w-]+)", auth="user")
def fav_del(app, req, pid):
    app.repo.remove_favorite(req.user["id"], pid)
    return {"ok": True, "favorited": False}


@route("GET", "/api/itineraries", auth="user")
def itin_list(app, req):
    return app.repo.list_itineraries(req.user["id"])


@route("POST", "/api/itineraries", auth="user")
def itin_create(app, req):
    r = app.bookmarks.saveBookmark(req.user["id"], {k: v for k, v in req.body.items() if k != "id"})
    if not r["ok"]:
        raise HttpError(400, r["error"])
    return r


@route("GET", r"/api/itineraries/(?P<iid>[\w-]+)", auth="user")
def itin_get(app, req, iid):
    it = app.repo.get_itinerary(iid)
    if not it or (it["user_id"] != req.user["id"] and req.user["role"] != "admin"):
        raise HttpError(404, "查無此行程")
    return it


@route("PUT", r"/api/itineraries/(?P<iid>[\w-]+)", auth="user")
def itin_update(app, req, iid):
    it = app.repo.get_itinerary(iid)
    if not it or it["user_id"] != req.user["id"]:
        raise HttpError(404, "查無此行程")
    r = app.bookmarks.saveBookmark(req.user["id"], dict(it, **req.body, id=iid))
    if not r["ok"]:
        raise HttpError(400, r["error"])
    return r


@route("DELETE", r"/api/itineraries/(?P<iid>[\w-]+)", auth="user")
def itin_delete(app, req, iid):
    if not app.repo.delete_itinerary(iid, req.user["id"]):
        raise HttpError(404, "查無此行程")
    return {"ok": True}


# ===================== 後台（管理員） =====================
@route("GET", "/api/admin/stats", auth="admin")
def admin_stats(app, req):
    return dict(app.repo.stats(), usage_this_month=app.repo.usage_get())


@route("GET", "/api/admin/places", auth="admin")
def admin_places(app, req):
    rows = app.repo.search_places(req.query.get("q", ""), req.query.get("country", ""),
                                  include_inactive=req.query.get("include_inactive", "1") == "1", limit=1000)
    from app.domain import info_status
    for r in rows:
        r["info_status"] = info_status(r)
    return rows


@route("GET", r"/api/admin/places/(?P<pid>[\w-]+)", auth="admin")
def admin_place(app, req, pid):
    p = app.repo.queryHeritageDB(pid, include_inactive=True)
    if not p:
        raise HttpError(404, "查無此景點")
    return p


@route("POST", "/api/admin/places", auth="admin")
def admin_place_save(app, req):
    r = app.admin.save(req.body, req.user["username"])
    if not r["ok"]:
        raise HttpError(422, "；".join(r["errors"]))
    return r


@route("PUT", r"/api/admin/places/(?P<pid>[\w-]+)", auth="admin")
def admin_place_update(app, req, pid):
    return admin_place_save(app, req._replace_body(dict(req.body, id=pid)))


@route("POST", r"/api/admin/places/(?P<pid>[\w-]+)/status", auth="admin")
def admin_place_status(app, req, pid):
    status = req.body.get("status")
    if status not in ("active", "inactive"):
        raise HttpError(400, "status 必須為 active / inactive")
    if not app.admin.set_status(pid, status, req.user["username"]):
        raise HttpError(404, "查無此景點")
    return {"ok": True}


@route("DELETE", r"/api/admin/places/(?P<pid>[\w-]+)", auth="admin")
def admin_place_delete(app, req, pid):
    if not app.admin.hard_delete(pid, req.user["username"]):
        raise HttpError(404, "查無此景點")
    return {"ok": True}


@route("POST", "/api/admin/histories", auth="admin")
def admin_history_save(app, req):
    r = app.admin.save_history(req.body, req.user["username"])
    if not r["ok"]:
        raise HttpError(422, "；".join(r["errors"]))
    return r


@route("DELETE", r"/api/admin/histories/(?P<hid>[\w-]+)", auth="admin")
def admin_history_delete(app, req, hid):
    if not app.admin.delete_history(hid, req.user["username"]):
        raise HttpError(404, "查無此史料")
    return {"ok": True}


@route("POST", "/api/admin/import", auth="admin")
def admin_import(app, req):
    fmt, kind, content = req.body.get("format", "json"), req.body.get("kind", "places"), req.body.get("content", "")
    if fmt == "csv":
        if not isinstance(content, str):
            raise HttpError(400, "CSV 內容格式錯誤")
        return app.admin.import_csv(content, kind, req.user["username"])
    try:
        data = json.loads(content) if isinstance(content, str) else content
    except (ValueError, TypeError):
        raise HttpError(400, "JSON 格式錯誤，請檢查語法後重試")
    if not isinstance(data, list):
        raise HttpError(400, "JSON 內容必須是陣列")
    return app.admin.import_json(data, req.user["username"])


@route("GET", "/api/admin/export", auth="admin")
def admin_export(app, req):
    kind = req.query.get("kind", "places")
    if req.query.get("format") == "csv":
        return RawResponse(app.admin.export_csv(kind).encode("utf-8"), "text/csv; charset=utf-8", f"{kind}.csv")
    return RawResponse(json.dumps(app.repo.export_all(), ensure_ascii=False, indent=2).encode("utf-8"),
                       "application/json; charset=utf-8", "places.json")


@route("GET", "/api/admin/audit", auth="admin")
def admin_audit(app, req):
    return app.repo.list_audit()


@route("GET", "/api/admin/itineraries", auth="admin")
def admin_itins(app, req):
    return app.repo.list_itineraries()


@route("DELETE", r"/api/admin/itineraries/(?P<iid>[\w-]+)", auth="admin")
def admin_itin_delete(app, req, iid):
    ok = app.repo.delete_itinerary(iid)
    if ok:
        app.repo.audit(req.user["username"], "delete", "itinerary", iid)
    return {"ok": ok}


@route("POST", "/api/admin/cache/clear", auth="admin")
def admin_cache_clear(app, req):
    n = app.repo.cache_clear(req.body.get("prefix", ""))
    app.repo.audit(req.user["username"], "clear", "cache", req.body.get("prefix", "*"), str(n))
    return {"ok": True, "cleared": n}


@route("GET", "/api/admin/config", auth="admin")
def admin_config_get(app, req):
    return config.public_config()


@route("PUT", "/api/admin/config", auth="admin")
def admin_config_put(app, req):
    updated = config.update_config(req.body)
    app.repo.audit(req.user["username"], "update", "config", "config.json", "API/系統設定更新")
    return updated


@route("POST", "/api/admin/probe-apis", auth="admin")
def admin_probe_apis(app, req):
    return {"checked_at": time.strftime("%Y-%m-%d %H:%M:%S"), "results": probe_all_apis(app)}


@route("GET", "/api/admin/json-files", auth="admin")
def admin_json_files(app, req):
    return app.admin.json_files_status()


@route("POST", "/api/admin/seed-sync", auth="admin")
def admin_seed_sync(app, req):
    direction = req.body.get("direction", "from_seed")
    if direction == "to_json":
        return app.admin.sync_to_json(req.user["username"])
    return app.admin.sync_from_seed(req.user["username"])


# ===================== HTTP 處理 =====================
class RawResponse:
    def __init__(self, data, ctype, filename=None):
        self.data, self.ctype, self.filename = data, ctype, filename


class Request:
    def __init__(self, query, body, token, user, client_ip="127.0.0.1"):
        self.query, self.body, self.token, self.user, self.client_ip = query, body, token, user, client_ip

    def _replace_body(self, body):
        return Request(self.query, body, self.token, self.user, self.client_ip)


SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "geolocation=(self), camera=(self), microphone=(self), payment=(), usb=()",
    "Content-Security-Policy": ("default-src 'self'; img-src 'self' data: blob: https:; style-src 'self' 'unsafe-inline'; "
                                "script-src 'self'; connect-src 'self' https://tile.openstreetmap.org https://*.tile.openstreetmap.org; media-src 'self' blob:; frame-ancestors 'none'"),
}


def make_handler(app):
    class Handler(BaseHTTPRequestHandler):
        server_version = "Server"
        sys_version = ""

        def version_string(self):
            return "Server"

        def log_message(self, fmt, *args):
            sys.stderr.write("[%s] %s\n" % (time.strftime("%H:%M:%S"), fmt % args))

        def _send(self, status, payload, ctype="application/json; charset=utf-8", extra=None):
            data = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode("utf-8")
            hdrs = {**SECURITY_HEADERS, **(extra or {})}
            if hasattr(self, "headers") and self.headers and (self.headers.get("X-Forwarded-Proto") or "").lower() == "https":
                hdrs["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
            ae = (self.headers.get("Accept-Encoding") or "") if hasattr(self, "headers") and self.headers else ""
            if "gzip" in ae and len(data) >= 1024 and any(x in ctype for x in ("json", "text/", "javascript", "svg")):
                data = gzip.compress(data, compresslevel=5)
                hdrs["Content-Encoding"] = "gzip"
                hdrs["Vary"] = "Accept-Encoding"
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            for k, v in hdrs.items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        def do_GET(self):
            self._dispatch("GET")

        def do_HEAD(self):
            self._dispatch("GET")

        def do_POST(self):
            self._dispatch("POST")

        def do_PUT(self):
            self._dispatch("PUT")

        def do_DELETE(self):
            self._dispatch("DELETE")

        def _dispatch(self, method):
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            if not path.startswith("/api/"):
                return self._static(path)
            try:
                query = {k: v[-1] for k, v in urllib.parse.parse_qs(parsed.query).items()}
                body = {}
                length = int(self.headers.get("Content-Length") or 0)
                if length > MAX_BODY:
                    raise HttpError(413, "上傳資料過大")
                if length:
                    try:
                        body = json.loads(self.rfile.read(length).decode("utf-8"))
                    except ValueError:
                        raise HttpError(400, "請求內容必須是 JSON")
                auth = self.headers.get("Authorization", "")
                token = auth[7:] if auth.startswith("Bearer ") else ""
                user = app.repo.session_user(token)
                xff = (self.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
                client_ip = xff or (self.client_address[0] if self.client_address else "127.0.0.1")
                for m, rx, need, fn in ROUTES:
                    mt = rx.match(path)
                    if m == method and mt:
                        if need and not user:
                            raise HttpError(401, "請先登入")
                        if need == "admin" and user["role"] != "admin":
                            raise HttpError(403, "權限不足，僅限資料庫管理者")
                        if method == "POST" and app.is_duplicate(self.headers.get("X-Request-Id")):
                            raise HttpError(409, "請勿重複送出，系統正在處理中")
                        result = fn(app, Request(query, body, token, user, client_ip), **mt.groupdict())
                        if isinstance(result, RawResponse):
                            extra = {"Content-Disposition": f'attachment; filename="{result.filename}"'} if result.filename else None
                            return self._send(200, result.data, result.ctype, extra)
                        return self._send(200, result)
                if any(rx.match(path) for _, rx, _, _ in ROUTES):
                    raise HttpError(405, "不支援的 HTTP 方法")
                raise HttpError(404, "找不到 API：" + path)
            except HttpError as e:
                self._send(e.status, {"ok": False, "error": e.message})
            except Exception:
                traceback.print_exc()
                self._send(500, {"ok": False, "error": "伺服器內部錯誤，請稍後再試"})

        def _static(self, path):
            admin_route = "/" + (config.get("security", "admin_path", "/admin") or "/admin").strip("/")
            clean = path.rstrip("/") or "/"
            if clean == "/":
                path = "/index.html"
            elif clean == "/admin.html":
                # 禁止直接存取 /admin.html 繞過隱藏式後台路徑
                return self._send(404, "Not Found".encode(), "text/plain; charset=utf-8")
            elif clean == admin_route:
                path = "/admin.html"
            full = os.path.normpath(os.path.join(config.STATIC_DIR, path.lstrip("/")))
            if not full.startswith(os.path.normpath(config.STATIC_DIR)) or not os.path.isfile(full):
                return self._send(404, "Not Found".encode(), "text/plain; charset=utf-8")
            ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
                ctype += "; charset=utf-8"
            with open(full, "rb") as f:
                data = f.read()
            extra = {"Cache-Control": "public, max-age=86400"} if "/vendor/" in path else {"Cache-Control": "no-cache"}
            if path.endswith("sw.js"):
                extra["Service-Worker-Allowed"] = "/"
            self._send(200, data, ctype, extra)

    return Handler


def local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


def start_public_tunnel(port):
    """建立免費公開 HTTPS 網址（不限 Wi-Fi / 4G / 5G 皆可手機連線測試）。
    優先使用系統內建 ssh + localhost.run（已實測免安裝、即時 DNS、不斷線），
    並自動驗證 /api/health 回傳 HTTP 200 後才顯示網址；若通道中斷會自動重連。
    """
    stop_evt = threading.Event()
    holder = {"proc": None}

    if shutil.which("ssh"):
        cmd = ["ssh", "-T", "-o", "StrictHostKeyChecking=no", "-o", "ServerAliveInterval=25",
               "-o", "ServerAliveCountMax=3", "-o", "ExitOnForwardFailure=yes", "-o", "ConnectTimeout=10",
               "-R", f"80:127.0.0.1:{port}", "nokey@localhost.run"]
        rx = re.compile(r"https://[a-zA-Z0-9.-]+\.lhr\.life")
        kind = "localhost.run (系統內建 SSH HTTPS)"
    elif shutil.which("cloudflared"):
        cmd = ["cloudflared", "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{port}"]
        rx = re.compile(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com")
        kind = "Cloudflare Quick Tunnel"
    else:
        print(" [公開連線] 找不到 ssh 或 cloudflared，請參考 docs/部署與維護指南.md 部署至 Render。")
        return None

    def supervisor():
        import urllib.request
        while not stop_evt.is_set():
            print(f" 正在建立跨網路公開 HTTPS 測試網址（{kind}）…", flush=True)
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, encoding="utf-8", errors="ignore")
            holder["proc"] = proc
            announced = False
            for line in proc.stdout:
                if stop_evt.is_set():
                    break
                m = rx.search(line)
                if m and not announced:
                    announced = True
                    u = m.group(0)
                    # 自動驗證公開網址可連通 /api/health 才顯示給使用者
                    ok = False
                    for _ in range(5):
                        time.sleep(1.5)
                        try:
                            with urllib.request.urlopen(u + "/api/health", timeout=6) as r:
                                if r.status == 200:
                                    ok = True
                                    break
                        except Exception:
                            pass
                    os.environ["PUBLIC_URL"] = u
                    print("\n" + "*" * 62)
                    print(f" 🌐 公開 HTTPS 測試網址（{'已驗證連線正常' if ok else '請稍候 3 秒再開啟'}，不限 Wi-Fi / 4G / 5G）:")
                    print(f"    遊客版 : {u}")
                    print(f"    後台   : {u}/admin")
                    print(" ⚠️ 請保持此黑色視窗開啟，關閉視窗網址才會失效")
                    print("*" * 62 + "\n", flush=True)
            proc.wait()
            if not stop_evt.is_set():
                print(" [公開通道中斷] 3 秒後自動重新建立新網址…", flush=True)
                stop_evt.wait(3)

    threading.Thread(target=supervisor, daemon=True).start()

    class TunnelHandle:
        def terminate(self):
            stop_evt.set()
            p = holder.get("proc")
            if p and p.poll() is None:
                p.terminate()

    return TunnelHandle()


def main():
    mimetypes.add_type("application/javascript", ".js")
    mimetypes.add_type("application/manifest+json", ".webmanifest")
    app = App()
    host = config.get("server", "host", "0.0.0.0")
    port = int(config.get("server", "port", 8000))
    httpd = ThreadingHTTPServer((host, port), make_handler(app))
    st = app.repo.stats()
    want_public = "--public" in sys.argv or os.environ.get("AUTO_PUBLIC") in ("1", "true", "yes")
    print("=" * 62)
    print(" 旅遊和歷史攻略助手系統（北歐五國） v" + VERSION)
    print(f" 景點 {st['places_total']} 處、史料 {st['histories_total']} 筆  {st['places_by_country']}")
    pub = os.environ.get("RENDER_EXTERNAL_URL") or os.environ.get("PUBLIC_URL") or ""
    if pub:
        print(f" 公開網址（手機／外部測試用）: {pub}")
        print(f" 後台管理                    : {pub.rstrip('/')}/admin")
    else:
        print(f" 本機開發測試 : http://localhost:{port}  （後台：http://localhost:{port}/admin）")
        if not want_public:
            print(" 跨網手機測試 : 執行 python server.py --public（或點兩下 一鍵公開啟動.bat）")
    print(f" 預設管理帳號 : {config.get('security', 'default_admin_user')} / {config.get('security', 'default_admin_password')}（請登入後修改）")
    print(f" Gemini AI    : {'已啟用' if app.llm.enabled else '未設定金鑰 → 使用規則式推薦與預設解說'}")
    print(f" 大眾運輸     : {'Google Routes API 已啟用' if config.get('google_maps', 'api_key') else '挪威用 Entur 免金鑰 API，其餘用估算 + Google Maps 連結'}")
    print(" 按 Ctrl+C 停止")
    print("=" * 62)
    tunnel = start_public_tunnel(port) if want_public and not pub else None
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
    finally:
        if tunnel:
            tunnel.terminate()


if __name__ == "__main__":
    main()
