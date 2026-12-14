"""Data_And_AI_Integration › HeritageRepository：結構化文史資料庫（SQLite）存取。

所有 SQL 集中於此，Business Layer 不直接操作資料庫。
"""
from contextlib import contextmanager
import hashlib
import json
import os
import secrets
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timedelta

from . import config
from .entities import PLACE_FIELDS, HISTORY_FIELDS

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS countries (
    code TEXT PRIMARY KEY, name_zh TEXT, name_en TEXT, name_local TEXT,
    capital_zh TEXT, capital_en TEXT, currency TEXT, languages TEXT,
    lat REAL, lng REAL, zoom INTEGER, emergency TEXT, tourism_url TEXT, transit_url TEXT
);
CREATE TABLE IF NOT EXISTS places (
    id TEXT PRIMARY KEY, country TEXT NOT NULL, city_zh TEXT, city_en TEXT,
    name_zh TEXT NOT NULL, name_en TEXT, name_local TEXT, category TEXT, era TEXT,
    lat REAL NOT NULL, lng REAL NOT NULL, address TEXT, summary_zh TEXT, summary_en TEXT,
    tags TEXT DEFAULT '[]', unesco INTEGER DEFAULT 0, opening_hours_zh TEXT, ticket_zh TEXT,
    official_url TEXT, phone TEXT, wiki_title TEXT, image_url TEXT, visit_minutes INTEGER DEFAULT 60,
    source_name TEXT, source_url TEXT, license TEXT, verified_at TEXT,
    status TEXT DEFAULT 'active', created_at TEXT, updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_places_country ON places(country);
CREATE TABLE IF NOT EXISTS histories (
    id TEXT PRIMARY KEY, place_id TEXT NOT NULL REFERENCES places(id) ON DELETE CASCADE,
    year_range TEXT, title_zh TEXT, title_en TEXT, content_zh TEXT, content_en TEXT,
    source_url TEXT, sort_order INTEGER DEFAULT 0, updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_hist_place ON histories(place_id);
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY, username TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL, salt TEXT NOT NULL,
    name TEXT, role TEXT DEFAULT 'tourist', preferred_lang TEXT DEFAULT 'zh-TW', created_at TEXT
);
CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, user_id TEXT NOT NULL, expires_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS favorites (
    user_id TEXT NOT NULL, place_id TEXT NOT NULL, created_at TEXT, PRIMARY KEY (user_id, place_id)
);
CREATE TABLE IF NOT EXISTS itineraries (
    id TEXT PRIMARY KEY, user_id TEXT NOT NULL, title TEXT, countries TEXT DEFAULT '[]', mode TEXT,
    place_ids TEXT DEFAULT '[]', route_data TEXT, created_at TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS api_cache (key TEXT PRIMARY KEY, value TEXT, created_at REAL);
CREATE TABLE IF NOT EXISTS api_usage (month TEXT, service TEXT, count INTEGER DEFAULT 0, PRIMARY KEY (month, service));
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT, action TEXT, entity TEXT, entity_id TEXT,
    detail TEXT, created_at TEXT
);
"""

PLACE_COLS = [f[0] for f in PLACE_FIELDS]
HISTORY_COLS = [f[0] for f in HISTORY_FIELDS]
_lock = threading.Lock()


def now_iso():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000).hex()
    return h, salt


class HeritageRepository:
    def __init__(self, db_path=None):
        self.db_path = db_path or config.DB_PATH
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self.init_db()

    # ---------- 連線 ----------
    @contextmanager
    def conn(self):
        c = sqlite3.connect(self.db_path, timeout=10)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys = ON")
        try:
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise
        finally:
            c.close()

    def init_db(self):
        with _lock, self.conn() as c:
            c.executescript(SCHEMA_SQL)
        self.seed_if_empty()
        self.ensure_admin()

    def seed_if_empty(self, force=False):
        with self.conn() as c:
            n = c.execute("SELECT COUNT(*) FROM places").fetchone()[0]
        if n and not force:
            return 0
        cpath = os.path.join(config.DATA_DIR, "countries.json")
        ppath = os.path.join(config.DATA_DIR, "places.json")
        if os.path.exists(cpath):
            with open(cpath, encoding="utf-8") as f:
                for ctry in json.load(f):
                    self.save_country(ctry)
        count = 0
        if os.path.exists(ppath):
            with open(ppath, encoding="utf-8") as f:
                for p in json.load(f):
                    self.save_place(p, histories=p.get("histories", []))
                    count += 1
        return count

    def ensure_admin(self):
        user = config.get("security", "default_admin_user", "admin")
        pw = config.get("security", "default_admin_password", "admin123")
        if not self.get_user_by_username(user):
            self.create_user(user, pw, name="系統管理員", role="admin")

    # ---------- 國家 ----------
    def save_country(self, c):
        cols = ["code", "name_zh", "name_en", "name_local", "capital_zh", "capital_en", "currency",
                "languages", "lat", "lng", "zoom", "emergency", "tourism_url", "transit_url"]
        vals = [c.get(k) for k in cols]
        with self.conn() as db:
            db.execute(f"INSERT OR REPLACE INTO countries ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", vals)

    def list_countries(self):
        with self.conn() as c:
            rows = c.execute("""SELECT c.*, (SELECT COUNT(*) FROM places p WHERE p.country=c.code AND p.status='active') AS place_count
                                FROM countries c ORDER BY c.code""").fetchall()
        return [dict(r) for r in rows]

    # ---------- 景點 ----------
    @staticmethod
    def _place_row(r):
        d = dict(r)
        d["tags"] = json.loads(d.get("tags") or "[]")
        d["unesco"] = bool(d.get("unesco"))
        return d

    def search_places(self, q="", country="", category="", unesco=None, include_inactive=False, limit=200):
        sql = "SELECT * FROM places p WHERE 1=1"
        args = []
        if not include_inactive:
            sql += " AND p.status='active'"
        if country:
            sql += " AND p.country=?"
            args.append(country.upper())
        if category:
            sql += " AND p.category=?"
            args.append(category)
        if unesco:
            sql += " AND p.unesco=1"
        if q:
            like = f"%{q.strip()}%"
            sql += """ AND (p.name_zh LIKE ? OR p.name_en LIKE ? OR p.name_local LIKE ? OR p.city_zh LIKE ?
                       OR p.city_en LIKE ? OR p.tags LIKE ? OR p.summary_zh LIKE ? OR p.summary_en LIKE ? OR p.era LIKE ?
                       OR p.id IN (SELECT place_id FROM histories h WHERE h.title_zh LIKE ? OR h.content_zh LIKE ?
                                   OR h.title_en LIKE ? OR h.content_en LIKE ?))"""
            args += [like] * 13
        sql += " ORDER BY p.country, p.id LIMIT ?"
        args.append(int(limit))
        with self.conn() as c:
            return [self._place_row(r) for r in c.execute(sql, args).fetchall()]

    def queryHeritageDB(self, place_id, include_inactive=False):
        """Class Diagram：HeritageRepository.queryHeritageDB(attractionId): Place"""
        with self.conn() as c:
            r = c.execute("SELECT * FROM places WHERE id=?", (place_id,)).fetchone()
            if not r or (r["status"] != "active" and not include_inactive):
                return None
            place = self._place_row(r)
            hs = c.execute("SELECT * FROM histories WHERE place_id=? ORDER BY sort_order, id", (place_id,)).fetchall()
            place["histories"] = [dict(h) for h in hs]
            ctry = c.execute("SELECT * FROM countries WHERE code=?", (place["country"],)).fetchone()
            place["country_info"] = dict(ctry) if ctry else None
        return place

    get_place = queryHeritageDB

    def places_light(self):
        """供 AI 辨識比對、離線快取用的精簡清單。"""
        with self.conn() as c:
            rows = c.execute("""SELECT id, country, name_zh, name_en, name_local, city_en, lat, lng, category
                                FROM places WHERE status='active'""").fetchall()
        return [dict(r) for r in rows]

    def save_place(self, p, histories=None):
        """savePlace / updatePlace（UPSERT）。"""
        data = {k: p.get(k) for k in PLACE_COLS if k in p}
        data["tags"] = json.dumps(p.get("tags") or [], ensure_ascii=False)
        data["unesco"] = 1 if p.get("unesco") else 0
        data.setdefault("status", "active")
        data["updated_at"] = now_iso()
        with _lock, self.conn() as c:
            exists = c.execute("SELECT created_at FROM places WHERE id=?", (data["id"],)).fetchone()
            data["created_at"] = exists["created_at"] if exists else now_iso()
            if exists and "status" not in p:
                data.pop("status")
            cols = list(data.keys())
            c.execute(
                f"INSERT INTO places ({','.join(cols)}) VALUES ({','.join('?' * len(cols))}) "
                f"ON CONFLICT(id) DO UPDATE SET {','.join(f'{k}=excluded.{k}' for k in cols if k != 'id')}",
                [data[k] for k in cols])
            if histories is not None:
                for i, h in enumerate(histories):
                    self._save_history(c, dict(h, place_id=data["id"], sort_order=h.get("sort_order", i)))
        return data["id"]

    updatePlace = save_place

    def set_place_status(self, place_id, status):
        with _lock, self.conn() as c:
            cur = c.execute("UPDATE places SET status=?, updated_at=? WHERE id=?", (status, now_iso(), place_id))
            return cur.rowcount > 0

    def deletePlace(self, place_id, hard=False):
        if not hard:
            return self.set_place_status(place_id, "inactive")
        with _lock, self.conn() as c:
            c.execute("DELETE FROM histories WHERE place_id=?", (place_id,))
            c.execute("DELETE FROM favorites WHERE place_id=?", (place_id,))
            return c.execute("DELETE FROM places WHERE id=?", (place_id,)).rowcount > 0

    def next_place_id(self, country):
        with self.conn() as c:
            rows = c.execute("SELECT id FROM places WHERE country=?", (country,)).fetchall()
        nums = [int(r["id"].split("-")[1]) for r in rows if r["id"].count("-") == 1 and r["id"].split("-")[1].isdigit()]
        return f"{country}-{(max(nums) + 1 if nums else 1):03d}"

    # ---------- 史料 ----------
    def _save_history(self, c, h):
        data = {k: h.get(k) for k in HISTORY_COLS if k in h}
        data["updated_at"] = now_iso()
        cols = list(data.keys())
        c.execute(
            f"INSERT INTO histories ({','.join(cols)}) VALUES ({','.join('?' * len(cols))}) "
            f"ON CONFLICT(id) DO UPDATE SET {','.join(f'{k}=excluded.{k}' for k in cols if k != 'id')}",
            [data[k] for k in cols])

    def save_history(self, h):
        with _lock, self.conn() as c:
            if not h.get("id"):
                n = c.execute("SELECT COUNT(*) FROM histories WHERE place_id=?", (h["place_id"],)).fetchone()[0]
                hid = f"{h['place_id']}-H{n + 1}"
                while c.execute("SELECT 1 FROM histories WHERE id=?", (hid,)).fetchone():
                    n += 1
                    hid = f"{h['place_id']}-H{n + 1}"
                h["id"] = hid
            self._save_history(c, h)
        return h["id"]

    def delete_history(self, hid):
        with _lock, self.conn() as c:
            return c.execute("DELETE FROM histories WHERE id=?", (hid,)).rowcount > 0

    def search_histories(self, q="", place_id=""):
        sql = """SELECT h.*, p.name_zh AS place_name_zh, p.name_en AS place_name_en, p.country
                 FROM histories h JOIN places p ON p.id=h.place_id WHERE p.status='active'"""
        args = []
        if place_id:
            sql += " AND h.place_id=?"
            args.append(place_id)
        if q:
            like = f"%{q}%"
            sql += " AND (h.title_zh LIKE ? OR h.content_zh LIKE ? OR h.title_en LIKE ? OR h.content_en LIKE ? OR h.year_range LIKE ?)"
            args += [like] * 5
        sql += " ORDER BY h.place_id, h.sort_order LIMIT 300"
        with self.conn() as c:
            return [dict(r) for r in c.execute(sql, args).fetchall()]

    # ---------- 使用者 / Session ----------
    def create_user(self, username, password, name="", role="tourist", lang="zh-TW"):
        h, salt = hash_password(password)
        uid = "U" + uuid.uuid4().hex[:10]
        with _lock, self.conn() as c:
            c.execute("INSERT INTO users (id, username, password_hash, salt, name, role, preferred_lang, created_at) VALUES (?,?,?,?,?,?,?,?)",
                      (uid, username, h, salt, name or username, role, lang, now_iso()))
        return uid

    def get_user_by_username(self, username):
        with self.conn() as c:
            r = c.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        return dict(r) if r else None

    def getUserById(self, uid):
        with self.conn() as c:
            r = c.execute("SELECT id, username, name, role, preferred_lang, created_at FROM users WHERE id=?", (uid,)).fetchone()
        return dict(r) if r else None

    def update_user(self, uid, **fields):
        allowed = {k: v for k, v in fields.items() if k in ("name", "preferred_lang", "password_hash", "salt")}
        if not allowed:
            return False
        with _lock, self.conn() as c:
            c.execute(f"UPDATE users SET {','.join(f'{k}=?' for k in allowed)} WHERE id=?", [*allowed.values(), uid])
        return True

    def create_session(self, uid, hours=12):
        token = secrets.token_urlsafe(32)
        with _lock, self.conn() as c:
            c.execute("DELETE FROM sessions WHERE expires_at < ?", (time.time(),))
            c.execute("INSERT INTO sessions VALUES (?,?,?)", (token, uid, time.time() + hours * 3600))
        return token

    def session_user(self, token):
        if not token:
            return None
        with self.conn() as c:
            r = c.execute("SELECT user_id FROM sessions WHERE token=? AND expires_at > ?", (token, time.time())).fetchone()
        return self.getUserById(r["user_id"]) if r else None

    def delete_session(self, token):
        with _lock, self.conn() as c:
            c.execute("DELETE FROM sessions WHERE token=?", (token,))

    # ---------- 收藏 ----------
    def list_favorites(self, uid):
        with self.conn() as c:
            rows = c.execute("""SELECT p.*, f.created_at AS favorited_at FROM favorites f JOIN places p ON p.id=f.place_id
                                WHERE f.user_id=? ORDER BY f.created_at DESC""", (uid,)).fetchall()
        return [self._place_row(r) for r in rows]

    def add_favorite(self, uid, place_id):
        with _lock, self.conn() as c:
            c.execute("INSERT OR IGNORE INTO favorites VALUES (?,?,?)", (uid, place_id, now_iso()))
        return True

    def remove_favorite(self, uid, place_id):
        with _lock, self.conn() as c:
            return c.execute("DELETE FROM favorites WHERE user_id=? AND place_id=?", (uid, place_id)).rowcount > 0

    # ---------- 行程 ----------
    @staticmethod
    def _itin_row(r):
        d = dict(r)
        d["countries"] = json.loads(d.get("countries") or "[]")
        d["place_ids"] = json.loads(d.get("place_ids") or "[]")
        d["route_data"] = json.loads(d["route_data"]) if d.get("route_data") else None
        return d

    def list_itineraries(self, uid=None):
        with self.conn() as c:
            if uid:
                rows = c.execute("SELECT * FROM itineraries WHERE user_id=? ORDER BY updated_at DESC", (uid,)).fetchall()
            else:
                rows = c.execute("SELECT * FROM itineraries ORDER BY updated_at DESC").fetchall()
        return [self._itin_row(r) for r in rows]

    def get_itinerary(self, iid):
        with self.conn() as c:
            r = c.execute("SELECT * FROM itineraries WHERE id=?", (iid,)).fetchone()
        return self._itin_row(r) if r else None

    def saveItinerary(self, uid, it):
        iid = it.get("id") or ("I" + uuid.uuid4().hex[:10])
        vals = (iid, uid, it.get("title") or "我的行程", json.dumps(it.get("countries") or [], ensure_ascii=False),
                it.get("mode") or "walking", json.dumps(it.get("place_ids") or [], ensure_ascii=False),
                json.dumps(it.get("route_data"), ensure_ascii=False) if it.get("route_data") else None)
        with _lock, self.conn() as c:
            old = c.execute("SELECT created_at, user_id FROM itineraries WHERE id=?", (iid,)).fetchone()
            if old and old["user_id"] != uid:
                raise PermissionError("not owner")
            c.execute("""INSERT INTO itineraries (id,user_id,title,countries,mode,place_ids,route_data,created_at,updated_at)
                         VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET title=excluded.title,
                         countries=excluded.countries, mode=excluded.mode, place_ids=excluded.place_ids,
                         route_data=excluded.route_data, updated_at=excluded.updated_at""",
                      (*vals, old["created_at"] if old else now_iso(), now_iso()))
        return iid

    def delete_itinerary(self, iid, uid=None):
        with _lock, self.conn() as c:
            if uid:
                return c.execute("DELETE FROM itineraries WHERE id=? AND user_id=?", (iid, uid)).rowcount > 0
            return c.execute("DELETE FROM itineraries WHERE id=?", (iid,)).rowcount > 0

    # ---------- 快取 / 用量 / 稽核 ----------
    def cache_get(self, key, max_age_sec=None):
        with self.conn() as c:
            r = c.execute("SELECT value, created_at FROM api_cache WHERE key=?", (key,)).fetchone()
        if not r:
            return None
        if max_age_sec and time.time() - r["created_at"] > max_age_sec:
            return None
        return json.loads(r["value"])

    def cache_set(self, key, value):
        with _lock, self.conn() as c:
            c.execute("INSERT OR REPLACE INTO api_cache VALUES (?,?,?)", (key, json.dumps(value, ensure_ascii=False), time.time()))

    def cache_clear(self, prefix=""):
        with _lock, self.conn() as c:
            return c.execute("DELETE FROM api_cache WHERE key LIKE ?", (prefix + "%",)).rowcount

    def usage_incr(self, service):
        month = datetime.now().strftime("%Y-%m")
        with _lock, self.conn() as c:
            c.execute("INSERT INTO api_usage VALUES (?,?,1) ON CONFLICT(month, service) DO UPDATE SET count=count+1", (month, service))

    def usage_get(self, service=None):
        month = datetime.now().strftime("%Y-%m")
        with self.conn() as c:
            if service:
                r = c.execute("SELECT count FROM api_usage WHERE month=? AND service=?", (month, service)).fetchone()
                return r["count"] if r else 0
            return {r["service"]: r["count"] for r in c.execute("SELECT * FROM api_usage WHERE month=?", (month,))}

    def audit(self, username, action, entity, entity_id, detail=""):
        with _lock, self.conn() as c:
            c.execute("INSERT INTO audit_log (username, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
                      (username, action, entity, entity_id, detail[:500], now_iso()))

    def list_audit(self, limit=200):
        with self.conn() as c:
            return [dict(r) for r in c.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,))]

    # ---------- 統計（資料品質報表） ----------
    def stats(self, stale_days=180):
        cutoff = (datetime.now() - timedelta(days=stale_days)).strftime("%Y-%m-%d")
        with self.conn() as c:
            by_country = {r["country"]: r["n"] for r in c.execute(
                "SELECT country, COUNT(*) n FROM places WHERE status='active' GROUP BY country")}
            total = c.execute("SELECT COUNT(*) FROM places WHERE status='active'").fetchone()[0]
            inactive = c.execute("SELECT COUNT(*) FROM places WHERE status!='active'").fetchone()[0]
            hist = c.execute("SELECT COUNT(*) FROM histories h JOIN places p ON p.id=h.place_id WHERE p.status='active'").fetchone()[0]
            unverified = c.execute("SELECT COUNT(*) FROM places WHERE status='active' AND (verified_at IS NULL OR verified_at='' OR verified_at < ?)", (cutoff,)).fetchone()[0]
            no_source = c.execute("SELECT COUNT(*) FROM places WHERE status='active' AND (source_url IS NULL OR source_url='')").fetchone()[0]
            users = c.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            itins = c.execute("SELECT COUNT(*) FROM itineraries").fetchone()[0]
        return {"places_total": total, "places_by_country": by_country, "places_inactive": inactive,
                "histories_total": hist, "places_unverified": unverified, "places_without_source": no_source,
                "users": users, "itineraries": itins, "stale_days": stale_days}

    def export_all(self):
        with self.conn() as c:
            places = [self._place_row(r) for r in c.execute("SELECT * FROM places ORDER BY id")]
            hs = [dict(r) for r in c.execute("SELECT * FROM histories ORDER BY place_id, sort_order")]
        by = {}
        for h in hs:
            by.setdefault(h["place_id"], []).append(h)
        for p in places:
            p["histories"] = by.get(p["id"], [])
        return places
