"""Heritage_Domain：HeritageQueryService、CultureNarrator、HeritageAdminService。

核心規則：歷史文化關鍵事實一律以結構化資料庫為準；AI 僅做語意解說與文字潤飾，
AI 失敗 / 無金鑰 / 斷網時退回「預設標準解說文字」（章程 A8 風險因應）。
"""
import csv
import hashlib
import io
import json
import os
import re
from datetime import datetime, timedelta

from . import config
from .adapters import ExternalAPIError, haversine_m
from .entities import CATEGORIES, COUNTRY_CODES, PLACE_FIELDS, HISTORY_FIELDS, coerce

STALE_DAYS = 180
_SCRIPT_RE = re.compile(r"<(script|style|iframe|object|embed)[^>]*>.*?</\1>", re.I | re.S)
_TAG_RE = re.compile(r"<[^>]+>")


def sanitize_text(val):
    """清除潛在 HTML / Script 標籤，防止 Stored XSS。"""
    if not isinstance(val, str):
        return val
    s = _SCRIPT_RE.sub("", val)
    return _TAG_RE.sub("", s).strip()


def info_status(place):
    v = (place.get("verified_at") or "").strip()
    if not v:
        return "unverified"
    try:
        if datetime.strptime(v[:10], "%Y-%m-%d") < datetime.now() - timedelta(days=STALE_DAYS):
            return "stale"
    except ValueError:
        return "unverified"
    return "verified"


def pick(d, base, lang):
    """依語系取欄位，英文缺漏時退回中文。"""
    if lang == "en":
        return d.get(f"{base}_en") or d.get(f"{base}_zh") or ""
    return d.get(f"{base}_zh") or d.get(f"{base}_en") or ""


# ---------------------------------------------------------------------------
class HeritageQueryService:
    def __init__(self, repo, cache, wiki, weather):
        self.repo, self.cache, self.wiki, self.weather = repo, cache, wiki, weather

    def search(self, q="", country="", category="", unesco=False, lat=None, lng=None):
        rows = self.repo.search_places(q=q, country=country, category=category, unesco=unesco)
        for r in rows:
            r["info_status"] = info_status(r)
            if lat is not None and lng is not None:
                r["distance_m"] = round(haversine_m(lat, lng, r["lat"], r["lng"]))
        if lat is not None and lng is not None:
            rows.sort(key=lambda r: r["distance_m"])
        return rows

    def getHeritageInfo(self, place_id):
        p = self.repo.queryHeritageDB(place_id)
        if p:
            p["info_status"] = info_status(p)
        return p

    def nearby(self, lat, lng, radius_m=2000, limit=10):
        out = []
        for p in self.repo.places_light():
            d = haversine_m(lat, lng, p["lat"], p["lng"])
            if d <= radius_m:
                out.append(dict(p, distance_m=round(d)))
        return sorted(out, key=lambda x: x["distance_m"])[:limit]

    def media(self, place):
        if place.get("image_url"):
            return {"image": place["image_url"], "thumbnail": place["image_url"], "attribution": place.get("source_name", ""), "origin": "db"}
        title = place.get("wiki_title")
        if not title:
            return {"image": "", "thumbnail": "", "origin": "none"}
        try:
            data, origin = self.cache.get_or_fetch("wiki:" + title, lambda: self.wiki.fetch(title), 86400 * 30)
            return dict(data, origin=origin)
        except ExternalAPIError as e:
            return {"image": "", "thumbnail": "", "origin": "offline", "error": str(e)}

    def weather_for(self, place):
        key = f"wx:{place['lat']:.2f},{place['lng']:.2f}"
        try:
            data, origin = self.cache.get_or_fetch(key, lambda: self.weather.fetch(place["lat"], place["lng"]), 3600)
            return dict(data, origin=origin)
        except ExternalAPIError as e:
            return {"origin": "offline", "error": str(e)}

    def wiki_nearby(self, lat, lng, radius_m=1500, limit=8):
        key = f"wgeo:{lat:.3f},{lng:.3f}:{int(radius_m)}"
        try:
            data, origin = self.cache.get_or_fetch(key, lambda: self.wiki.nearby_wiki(lat, lng, radius_m, limit), 86400 * 7)
            return {"items": data, "origin": origin}
        except ExternalAPIError as e:
            return {"items": [], "origin": "offline", "error": str(e)}


# ---------------------------------------------------------------------------
class CultureNarrator:
    """歷史文化內容組織：結構化史料 →（AI 潤飾）→ 導覽解說稿 / 語音稿。"""
    STYLES = {
        "standard": ("標準導覽", "a professional museum audio guide"),
        "story": ("故事版", "a vivid storyteller, narrative and engaging, but strictly factual"),
        "kids": ("親子版", "a friendly guide for children aged 8-12, simple words"),
    }

    def __init__(self, llm, cache):
        self.llm, self.cache = llm, cache

    @staticmethod
    def facts_block(place):
        lines = [f"Name: {place['name_en']} / {place['name_zh']} / {place.get('name_local') or ''}",
                 f"Location: {place.get('city_en')}, {place['country']}", f"Era: {place.get('era') or ''}",
                 f"Summary(zh): {place.get('summary_zh') or ''}", f"Summary(en): {place.get('summary_en') or ''}"]
        for h in place.get("histories", []):
            lines.append(f"- [{h.get('year_range')}] {h.get('title_en') or ''} / {h.get('title_zh')}: "
                         f"{h.get('content_zh')} | {h.get('content_en') or ''}")
        return "\n".join(lines)

    def template_guide(self, place, lang="zh-TW"):
        """預設標準解說文字（無 AI 時使用）。"""
        name = place["name_en"] if lang == "en" else place["name_zh"]
        city = place.get("city_en") if lang == "en" else place.get("city_zh")
        parts = []
        if lang == "en":
            parts.append(f"Welcome to {name} in {city}. {place.get('summary_en') or place.get('summary_zh')}")
            for h in place.get("histories", []):
                parts.append(f"[{h.get('year_range')}] {h.get('title_en') or h.get('title_zh')}: {h.get('content_en') or h.get('content_zh')}")
            parts.append("Take your time to look around and imagine the people who lived through these moments.")
        else:
            parts.append(f"歡迎來到{city}的{name}。{place.get('summary_zh')}")
            for h in place.get("histories", []):
                parts.append(f"【{h.get('year_range')}】{h.get('title_zh')}：{h.get('content_zh')}")
            parts.append("參觀時不妨放慢腳步，想像當年在這裡發生的故事。")
        return "\n\n".join(parts)

    def generateHistoryGuide(self, place, lang="zh-TW", style="standard"):
        style = style if style in self.STYLES else "standard"
        sources = sorted({place.get("source_url")} | {h.get("source_url") for h in place.get("histories", [])} - {None, ""})
        result = {"place_id": place["id"], "lang": lang, "style": style, "sources": sources,
                  "disclaimer": "解說內容依據資料庫已標註來源之史料生成；民間傳說不保證學術正確性。"
                  if lang != "en" else "Generated from the sourced records in our database; legends are not guaranteed to be historically accurate."}
        if self.llm.enabled:
            ver = hashlib.sha1((place.get("updated_at") or "").encode() + json.dumps(place.get("histories", []), ensure_ascii=False).encode()).hexdigest()[:8]
            key = f"guide:{place['id']}:{lang}:{style}:{ver}"
            lang_name = "Traditional Chinese (Taiwan usage)" if lang == "zh-TW" else "English"
            system = ("You write audio-guide scripts for a Nordic history travel app. Use ONLY the facts provided. "
                      "Never add years, people or events that are not in the facts. If something is a legend, say so.")
            prompt = (f"Write a spoken audio-guide script in {lang_name}, in the voice of {self.STYLES[style][1]}. "
                      f"Length: {'250-400 Chinese characters' if lang == 'zh-TW' else '150-250 words'}. "
                      "Use 3-4 short paragraphs, no markdown, no headings. End with one tip on what to look at on site.\n\n"
                      "FACTS:\n" + self.facts_block(place))
            try:
                text, origin = self.cache.get_or_fetch(key, lambda: self.llm.generate_text(prompt, system), 86400 * 180)
                return dict(result, text=text, provider="gemini", cache=origin)
            except ExternalAPIError as e:
                result["fallback_reason"] = str(e)
        return dict(result, text=self.template_guide(place, lang), provider="template")

    def answer(self, place, question, lang="zh-TW"):
        """AI 語意問答（僅依資料庫事實回答）。無 AI 時以關鍵字比對史料段落。"""
        if self.llm.enabled:
            try:
                text = self.llm.generate_text(
                    f"Answer the traveller's question in {'Traditional Chinese' if lang == 'zh-TW' else 'English'} "
                    f"in under 120 words, using ONLY these facts. If the facts do not contain the answer, say you "
                    f"don't have verified information and suggest the official website.\n\nFACTS:\n{self.facts_block(place)}"
                    f"\n\nQUESTION: {question}")
                return {"answer": text, "provider": "gemini"}
            except ExternalAPIError:
                pass
        words = [w for w in re.split(r"[\s，。？?！!、,.]+", question) if len(w) >= 2]
        best, score = None, 0
        for h in place.get("histories", []):
            blob = " ".join(str(h.get(k) or "") for k in ("title_zh", "content_zh", "title_en", "content_en", "year_range"))
            s = sum(1 for w in words if w in blob) + sum(1 for ch in set(question) if ch in blob) * 0.05
            if s > score:
                best, score = h, s
        if best and score >= 1:
            return {"answer": f"【{best['year_range']}】{pick(best, 'title', lang)}：{pick(best, 'content', lang)}", "provider": "keyword"}
        return {"answer": "目前資料庫沒有已查證的相關資訊，建議參考官方網站。" if lang != "en"
                else "We don't have verified information on that. Please check the official website.", "provider": "keyword"}


# ---------------------------------------------------------------------------
class HeritageAdminService:
    """文史資料維護與驗證（Activity Diagram 8）。"""

    def __init__(self, repo, cache):
        self.repo, self.cache = repo, cache

    @staticmethod
    def validateData(p, is_new=False):
        errors = []
        for name, typ, required, desc in PLACE_FIELDS:
            v = p.get(name)
            if required and (v is None or str(v).strip() == "") and not (name == "id" and is_new):
                errors.append(f"缺少必填欄位 {name}（{desc}）")
        if p.get("country") and p["country"] not in COUNTRY_CODES:
            errors.append("country 必須為 " + "/".join(COUNTRY_CODES))
        if p.get("category") and p["category"] not in CATEGORIES:
            errors.append("category 不在允許清單")
        try:
            lat, lng = float(p.get("lat")), float(p.get("lng"))
            if not (54 <= lat <= 72 and -25 <= lng <= 32):
                errors.append("經緯度不在北歐範圍（lat 54~72、lng -25~32），請確認是否填反")
        except (TypeError, ValueError):
            errors.append("lat / lng 必須為數字")
        if p.get("verified_at") and not re.match(r"^\d{4}-\d{2}-\d{2}$", str(p["verified_at"])):
            errors.append("verified_at 格式須為 YYYY-MM-DD")
        for k in ("official_url", "source_url", "image_url"):
            if p.get(k) and not str(p[k]).startswith(("http://", "https://")):
                errors.append(f"{k} 必須為 http(s) 網址")
        return errors

    def normalize(self, raw):
        p = {}
        for name, typ, _, _ in PLACE_FIELDS:
            if name in raw and raw[name] is not None:
                try:
                    val = coerce(raw[name], typ)
                    if isinstance(val, str):
                        val = sanitize_text(val)
                    elif isinstance(val, list):
                        val = [sanitize_text(x) for x in val if sanitize_text(x)]
                    p[name] = val
                except ValueError:
                    p[name] = sanitize_text(raw[name])
        if "histories" in raw and isinstance(raw["histories"], list):
            p["histories"] = [
                {k: (sanitize_text(v) if isinstance(v, str) else v) for k, v in h.items()}
                for h in raw["histories"] if isinstance(h, dict)
            ]
        return p

    def save(self, raw, username):
        p = self.normalize(raw)
        is_new = not p.get("id")
        errors = self.validateData(p, is_new=is_new)
        if errors:
            return {"ok": False, "errors": errors}
        if is_new:
            p["id"] = self.repo.next_place_id(p["country"])
        existed = self.repo.queryHeritageDB(p["id"], include_inactive=True) is not None
        self.repo.save_place(p, histories=p.get("histories"))
        self.repo.audit(username, "update" if existed else "create", "place", p["id"], p.get("name_zh", ""))
        self.cache.repo.cache_clear(f"guide:{p['id']}:")
        return {"ok": True, "id": p["id"]}

    def set_status(self, place_id, status, username):
        ok = self.repo.set_place_status(place_id, status)
        if ok:
            self.repo.audit(username, "deactivate" if status == "inactive" else "activate", "place", place_id)
        return ok

    def hard_delete(self, place_id, username):
        ok = self.repo.deletePlace(place_id, hard=True)
        if ok:
            self.repo.audit(username, "delete", "place", place_id)
        return ok

    def save_history(self, raw, username):
        h = {}
        for name, typ, required, desc in HISTORY_FIELDS:
            if name in raw and raw[name] is not None:
                val = coerce(raw[name], typ)
                h[name] = sanitize_text(val) if isinstance(val, str) else val
        errs = [f"缺少必填欄位 {n}" for n, _, req, _ in HISTORY_FIELDS if req and n != "id" and not str(h.get(n) or "").strip()]
        if h.get("place_id") and not self.repo.queryHeritageDB(h["place_id"], include_inactive=True):
            errs.append("place_id 不存在")
        if errs:
            return {"ok": False, "errors": errs}
        hid = self.repo.save_history(h)
        self.repo.audit(username, "save", "history", hid, h.get("title_zh", ""))
        self.repo.cache_clear(f"guide:{h['place_id']}:")
        return {"ok": True, "id": hid}

    def delete_history(self, hid, username):
        ok = self.repo.delete_history(hid)
        if ok:
            self.repo.audit(username, "delete", "history", hid)
        return ok

    # ---- 匯入 / 匯出 ----
    def import_json(self, items, username):
        ok, failed = 0, []
        for raw in items:
            r = self.save(raw, username)
            if r["ok"]:
                ok += 1
            else:
                failed.append({"id": raw.get("id"), "name": raw.get("name_zh"), "errors": r["errors"]})
        return {"imported": ok, "failed": failed}

    def import_csv(self, text, kind, username):
        reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
        rows = list(reader)
        if kind == "histories":
            ok, failed = 0, []
            for row in rows:
                r = self.save_history(row, username)
                ok += r["ok"]
                if not r["ok"]:
                    failed.append({"id": row.get("id"), "errors": r["errors"]})
            return {"imported": ok, "failed": failed}
        return self.import_json(rows, username)

    def export_csv(self, kind="places"):
        places = self.repo.export_all()
        buf = io.StringIO()
        buf.write("\ufeff")  # Excel 開啟 UTF-8 不亂碼
        if kind == "histories":
            cols = [f[0] for f in HISTORY_FIELDS]
            w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            for p in places:
                for h in p["histories"]:
                    w.writerow(h)
        else:
            cols = [f[0] for f in PLACE_FIELDS]
            w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            for p in places:
                w.writerow(dict(p, tags="|".join(p.get("tags") or []), unesco="true" if p.get("unesco") else "false"))
        return buf.getvalue()

    # ---- JSON 檔案檢視與雙向同步 ----
    def json_files_status(self):
        files = [
            ("config.json", config.CONFIG_PATH, "系統與 API 金鑰設定檔"),
            ("data/countries.json", os.path.join(config.DATA_DIR, "countries.json"), "北歐五國主檔（匯率/觀光/交通網址）"),
            ("data/places.json", os.path.join(config.DATA_DIR, "places.json"), "五國合併景點與史料正式種子檔"),
        ] + [
            (f"data/seed/places_{c}.json", os.path.join(config.DATA_DIR, "seed", f"places_{c}.json"), f"{c} 分國種子資料檔")
            for c in COUNTRY_CODES
        ]
        out = []
        for rel, full, desc in files:
            exists = os.path.isfile(full)
            size, mtime, records, histories = 0, "", 0, 0
            if exists:
                st = os.stat(full)
                size = st.st_size
                mtime = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
                try:
                    with open(full, encoding="utf-8") as f:
                        d = json.load(f)
                    if isinstance(d, list):
                        records = len(d)
                        histories = sum(len(x.get("histories") or []) for x in d if isinstance(x, dict))
                    elif isinstance(d, dict):
                        records = len(d)
                except Exception:
                    pass
            out.append({"file": rel, "desc": desc, "exists": exists, "size": size, "mtime": mtime,
                        "records": records, "histories": histories})
        return out

    def sync_from_seed(self, username):
        """從 data/countries.json 與 data/seed/places_*.json 驗證合併至 data/places.json 並寫入 SQLite。"""
        cpath = os.path.join(config.DATA_DIR, "countries.json")
        countries_loaded = 0
        if os.path.isfile(cpath):
            with open(cpath, encoding="utf-8") as f:
                for c in json.load(f):
                    self.repo.save_country(c)
                    countries_loaded += 1
        merged, failed = [], []
        for code in COUNTRY_CODES:
            sp = os.path.join(config.DATA_DIR, "seed", f"places_{code}.json")
            if not os.path.isfile(sp):
                continue
            with open(sp, encoding="utf-8") as f:
                items = json.load(f)
            for item in items:
                errs = self.validateData(item)
                if errs:
                    failed.append({"id": item.get("id"), "errors": errs})
                else:
                    merged.append(item)
        if not failed and merged:
            with open(os.path.join(config.DATA_DIR, "places.json"), "w", encoding="utf-8") as f:
                json.dump(merged, f, ensure_ascii=False, indent=2)
        imported = 0
        for item in merged:
            self.repo.save_place(item, histories=item.get("histories", []))
            imported += 1
        self.repo.audit(username, "sync_from_seed", "json", "places.json", f"countries={countries_loaded}, places={imported}")
        return {"ok": True, "countries": countries_loaded, "imported": imported, "failed": failed}

    def sync_to_json(self, username):
        """將目前 SQLite 內景點與史料寫回 data/places.json 與各國 data/seed/places_{CODE}.json。"""
        all_places = [p for p in self.repo.export_all() if p.get("status", "active") == "active"]
        clean = []
        by_country = {c: [] for c in COUNTRY_CODES}
        place_keys = [f[0] for f in PLACE_FIELDS if f[0] != "status"]
        hist_keys = ["id", "year_range", "title_zh", "title_en", "content_zh", "content_en", "source_url"]
        for p in all_places:
            obj = {k: p.get(k, "") for k in place_keys}
            obj["histories"] = [{k: h.get(k, "") for k in hist_keys} for h in (p.get("histories") or [])]
            clean.append(obj)
            if p.get("country") in by_country:
                by_country[p["country"]].append(obj)
        with open(os.path.join(config.DATA_DIR, "places.json"), "w", encoding="utf-8") as f:
            json.dump(clean, f, ensure_ascii=False, indent=2)
        seed_dir = os.path.join(config.DATA_DIR, "seed")
        os.makedirs(seed_dir, exist_ok=True)
        for c, items in by_country.items():
            if items:
                with open(os.path.join(seed_dir, f"places_{c}.json"), "w", encoding="utf-8") as f:
                    json.dump(items, f, ensure_ascii=False, indent=2)
        self.repo.audit(username, "sync_to_json", "json", "places.json", f"exported={len(clean)}")
        return {"ok": True, "exported": len(clean), "by_country": {c: len(v) for c, v in by_country.items()}}
