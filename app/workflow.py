"""TourGuide_Workflow：跨用例流程協調（對應 Class Diagram 的 TourGuideController 與 Package Diagram 的
GuideWorkflowService、RecognitionController、RoutePlannerService、BookmarkService）。
"""
import re

from . import config
from .adapters import ExternalAPIError, haversine_m, b64_ok
from .repository import hash_password
from .entities import LANGS, COUNTRY_CODES


class AuthService:
    def __init__(self, repo):
        self.repo = repo

    def register(self, username, password, name="", lang="zh-TW"):
        username = (username or "").strip()
        if not re.match(r"^[A-Za-z0-9_.@-]{3,40}$", username):
            return {"ok": False, "error": "帳號需為 3–40 個英數字元"}
        if len(password or "") < 6:
            return {"ok": False, "error": "密碼至少 6 碼"}
        if self.repo.get_user_by_username(username):
            return {"ok": False, "error": "帳號已存在"}
        uid = self.repo.create_user(username, password, name=name, lang=lang if lang in LANGS else "zh-TW")
        return self.login(username, password)

    def login(self, username, password, allowed_role=None):
        u = self.repo.get_user_by_username((username or "").strip())
        if not u or hash_password(password or "", u["salt"])[0] != u["password_hash"]:
            return {"ok": False, "code": 401, "error": "帳號或密碼錯誤"}
        if allowed_role and u["role"] != allowed_role:
            msg = "管理員帳號不可從前台登入，請使用專屬後台入口" if u["role"] == "admin" else "權限不足，僅限資料庫管理者"
            return {"ok": False, "code": 403, "error": msg}
        token = self.repo.create_session(u["id"], config.get("security", "session_hours", 12))
        return {"ok": True, "token": token, "user": self.repo.getUserById(u["id"])}

    def change_password(self, uid, old, new):
        u = self.repo.getUserById(uid)
        full = self.repo.get_user_by_username(u["username"])
        if hash_password(old or "", full["salt"])[0] != full["password_hash"]:
            return {"ok": False, "error": "舊密碼錯誤"}
        if len(new or "") < 6:
            return {"ok": False, "error": "新密碼至少 6 碼"}
        h, salt = hash_password(new)
        self.repo.update_user(uid, password_hash=h, salt=salt)
        return {"ok": True}


# ---------------------------------------------------------------------------
class RecognitionController:
    """用例 2：AI 歷史建築辨識（Sequence Diagram 步驟 1–4、F1–F3）。"""

    def __init__(self, repo, vision, query):
        self.repo, self.vision, self.query = repo, vision, query

    def processRecognition(self, image_b64, mime="image/jpeg", lat=None, lng=None):
        if not image_b64 or not b64_ok(image_b64):
            return {"ok": False, "status": "failed", "message": "照片格式錯誤或超過 6MB，請重新上傳"}
        candidates = self.repo.places_light()
        if lat is not None and lng is not None:
            candidates.sort(key=lambda c: haversine_m(lat, lng, c["lat"], c["lng"]))
        result, method = None, None
        if self.vision.llm.enabled:
            try:
                r = self.vision.recognizeAttraction(image_b64, mime, candidates[:120])
                pid = (r.get("place_id") or "").strip()
                if pid and any(c["id"] == pid for c in candidates) and float(r.get("confidence", 0)) >= 0.35:
                    result, method = {"place_id": pid, "confidence": float(r.get("confidence", 0)),
                                      "reason": r.get("reason", ""), "building_name": r.get("building_name", "")}, "gemini-vision"
                elif r.get("building_name"):
                    return {"ok": False, "status": "not_in_database", "building_name": r.get("building_name"),
                            "message": f"AI 判斷可能是「{r.get('building_name')}」，但不在本系統資料庫中。",
                            "nearby": self._nearby(lat, lng)}
            except ExternalAPIError as e:
                method = "vision-error: " + str(e)[:120]
        if not result and lat is not None and lng is not None:
            near = self._nearby(lat, lng, 800)
            if near:
                n = near[0]
                result = {"place_id": n["id"], "confidence": round(max(0.3, 1 - n["distance_m"] / 1000), 2),
                          "reason": f"依 GPS 位置推測（距離約 {n['distance_m']} 公尺）", "building_name": n["name_en"]}
                method = "gps-nearest"
        if not result:
            return {"ok": False, "status": "failed", "method": method,
                    "message": "辨識失敗，請重新上傳較清晰、正面的建築照片，或開啟定位後再試。"}
        place = self.query.getHeritageInfo(result["place_id"])
        return {"ok": True, "status": "recognized", "method": method, **result, "place": place,
                "alternatives": [n for n in self._nearby(lat, lng) if n["id"] != result["place_id"]][:3]}

    def _nearby(self, lat, lng, radius=3000):
        if lat is None or lng is None:
            return []
        return self.query.nearby(lat, lng, radius, 5)


# ---------------------------------------------------------------------------
class RoutePlannerService:
    """用例 4：旅行路線規劃與交通導航（Activity Diagram 4）。"""

    def __init__(self, repo, nav):
        self.repo, self.nav = repo, nav

    @staticmethod
    def order_nearest(origin, stops):
        rest, out, cur = list(stops), [], origin
        while rest:
            nxt = min(rest, key=lambda s: haversine_m(cur["lat"], cur["lng"], s["lat"], s["lng"]))
            out.append(nxt)
            rest.remove(nxt)
            cur = nxt
        return out

    def plan(self, place_ids, origin=None, mode="walking", optimize=True, lang="zh-TW"):
        stops = []
        for pid in place_ids[:12]:
            p = self.repo.queryHeritageDB(pid)
            if p:
                stops.append({"id": p["id"], "lat": p["lat"], "lng": p["lng"],
                              "label": p["name_en"] if lang == "en" else p["name_zh"], "visit_minutes": p.get("visit_minutes") or 60})
        if not stops:
            return {"ok": False, "error": "找不到有效的景點"}
        if origin and origin.get("lat") is not None:
            start = {"id": "origin", "lat": float(origin["lat"]), "lng": float(origin["lng"]),
                     "label": "目前位置" if lang != "en" else "My location"}
        else:
            start, stops = stops[0], stops[1:]
            if not stops:
                return {"ok": False, "error": "請至少選擇兩個景點，或提供起點位置"}
        if optimize:
            stops = self.order_nearest(start, stops)
        points = [start] + stops
        warning = None
        try:
            route = self.nav.computeRoute(points, mode)
        except (ExternalAPIError, ValueError) as e:
            warning = f"外部導航服務無法使用（{str(e)[:80]}），已切換為離線估算模式"
            route = self.nav.estimate(points, mode)
        visit = sum(s.get("visit_minutes", 60) for s in stops) * 60
        return {"ok": True, "warning": warning, "points": points, "route": route,
                "total_with_visits_s": route["duration_s"] + visit,
                "google_maps_url": self.nav.google_maps_link(points, mode)}


# ---------------------------------------------------------------------------
class BookmarkService:
    """用例 5：收藏喜愛景點與路線。"""

    def __init__(self, repo):
        self.repo = repo

    def favorites(self, uid):
        return self.repo.list_favorites(uid)

    def toggle_favorite(self, uid, place_id, on=True):
        if not self.repo.queryHeritageDB(place_id):
            return {"ok": False, "error": "景點不存在"}
        (self.repo.add_favorite if on else self.repo.remove_favorite)(uid, place_id)
        return {"ok": True, "favorited": on}

    def saveBookmark(self, uid, data):
        place_ids = [p for p in (data.get("place_ids") or []) if self.repo.queryHeritageDB(p)]
        if not place_ids:
            return {"ok": False, "error": "行程至少需要一個有效景點"}
        countries = sorted({pid.split("-")[0] for pid in place_ids})
        try:
            iid = self.repo.saveItinerary(uid, dict(data, place_ids=place_ids, countries=countries))
        except PermissionError:
            return {"ok": False, "error": "無權限修改此行程"}
        return {"ok": True, "id": iid}


# ---------------------------------------------------------------------------
class GuideWorkflowService:
    """用例 3、7 與 AI 推薦：攻略解說流程協調（Sequence Diagram 步驟 4–8）。"""
    COUNTRY_WORDS = {
        "DK": ["丹麥", "哥本哈根", "denmark", "copenhagen", "danish", "安徒生", "樂高"],
        "NO": ["挪威", "奧斯陸", "卑爾根", "norway", "oslo", "bergen", "峽灣", "fjord"],
        "SE": ["瑞典", "斯德哥爾摩", "sweden", "stockholm", "swedish", "哥特堡"],
        "FI": ["芬蘭", "赫爾辛基", "finland", "helsinki", "finnish", "聖誕老人", "圖爾庫"],
        "IS": ["冰島", "雷克雅維克", "iceland", "reykjavik", "icelandic", "極光"],
    }
    TOPIC_WORDS = {
        "castle": ["城堡", "castle"], "palace": ["宮殿", "皇宮", "王宮", "palace", "royal", "皇室"],
        "church": ["教堂", "宗教", "church", "cathedral", "大教堂"], "museum": ["博物館", "美術館", "museum"],
        "fortress": ["要塞", "堡壘", "軍事", "fortress", "fort"], "old_town": ["老城", "古城", "old town", "街區"],
        "historic_site": ["遺址", "考古", "historic"], "architecture": ["建築", "設計", "architecture"],
        "monument": ["紀念", "monument"], "nature_heritage": ["自然", "地景", "nature"],
    }
    TAG_WORDS = ["維京", "中世紀", "文藝復興", "巴洛克", "世界遺產", "王室", "海盜", "戰爭", "童話", "現代", "宗教改革", "航海", "冷戰"]

    def __init__(self, repo, llm, narrator, translator, query, fx=None):
        self.repo, self.llm, self.narrator, self.translator, self.query, self.fx = repo, llm, narrator, translator, query, fx

    def guide(self, place_id, lang="zh-TW", style="standard"):
        place = self.query.getHeritageInfo(place_id)
        if not place:
            return None
        return self.narrator.generateHistoryGuide(place, lang, style)

    def translate(self, text, target, source=None):
        return self.translator.executeTranslation(text, target, source)

    # ---- AI 推薦 ----
    def recommend(self, text, lang="zh-TW", default_country=None):
        text = (text or "").strip()
        if len(text) < 2:
            return {"ok": False, "error": "請描述您的旅遊需求"}
        catalog = self.repo.search_places()
        days = self._days(text)
        if self.llm.enabled:
            try:
                return self._recommend_llm(text, lang, catalog, days, default_country)
            except (ExternalAPIError, ValueError, KeyError, TypeError):
                pass
        return self._recommend_rules(text, lang, catalog, days, default_country)

    @staticmethod
    def _days(text):
        m = re.search(r"(\d+)\s*(天|日|days?)", text, re.I)
        zh = {"一": 1, "兩": 2, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7}
        if m:
            return max(1, min(10, int(m.group(1))))
        m = re.search(r"([一兩二三四五六七])\s*(天|日)", text)
        return zh[m.group(1)] if m else 2

    def _recommend_llm(self, text, lang, catalog, days, default_country=None):
        cat = "\n".join(f"{p['id']}|{p['name_en']}|{p['city_en']}|{p['category']}|{','.join(p['tags'])}" for p in catalog)
        hint = f"If no country is mentioned, prefer {default_country}.\n" if default_country in COUNTRY_CODES else ""
        res = self.llm.generate([{"text": (
            f"A traveller describes their Nordic trip wishes:\n\"{text}\"\n{hint}\nCatalog (id|name|city|category|tags):\n{cat}\n\n"
            f"Plan about {days} day(s). Respect hard constraints (country, city, topic, number of days). Max 4 places per day, "
            "group places in the same city on the same day. Reply JSON only: {\"country\": \"DK|NO|SE|FI|IS\", "
            "\"reason\": \"<why, in " + ("Traditional Chinese" if lang != "en" else "English") + ">\", "
            "\"days\": [{\"day\": 1, \"place_ids\": [\"..\"], \"note\": \"<short>\"}]}")}], json_mode=True)
        valid = {p["id"] for p in catalog}
        plan = [{"day": d.get("day", i + 1), "place_ids": [x for x in d.get("place_ids", []) if x in valid], "note": d.get("note", "")}
                for i, d in enumerate(res.get("days", []))]
        plan = [d for d in plan if d["place_ids"]]
        if not plan:
            raise ValueError("empty plan")
        return self._finish(res.get("country") or plan[0]["place_ids"][0][:2], res.get("reason", ""), plan, "gemini", catalog)

    def _recommend_rules(self, text, lang, catalog, days, default_country=None):
        low = text.lower()
        c_scores = {c: sum(1 for w in ws if w in low) for c, ws in self.COUNTRY_WORDS.items()}
        topics = [t for t, ws in self.TOPIC_WORDS.items() if any(w in low for w in ws)]
        tags = [t for t in self.TAG_WORDS if t in text]
        want_unesco = "世界遺產" in text or "unesco" in low
        cities = {p["city_zh"] for p in catalog if p["city_zh"] and p["city_zh"] in text} | \
                 {p["city_en"] for p in catalog if p["city_en"] and p["city_en"].lower() in low}

        def score(p):
            s = 0
            s += 3 if p["category"] in topics else 0
            s += 2 * sum(1 for t in tags if t in p["tags"] or t in (p["summary_zh"] or ""))
            s += 2 if want_unesco and p["unesco"] else 0
            s += 4 if p["city_zh"] in cities or p["city_en"] in cities else 0
            return s

        country = max(c_scores, key=c_scores.get) if max(c_scores.values()) > 0 else None
        if not country and default_country in COUNTRY_CODES and not cities:
            country = default_country
        if not country:  # 依主題分數最高的國家
            totals = {c: sum(score(p) for p in catalog if p["country"] == c) for c in COUNTRY_CODES}
            country = max(totals, key=totals.get)
        pool = sorted([p for p in catalog if p["country"] == country], key=lambda p: (-score(p), p["id"]))
        chosen = pool[:min(len(pool), days * 4)]
        # 依城市分組 + 最近鄰排序，切成每天最多 4 點
        by_city = {}
        for p in chosen:
            by_city.setdefault(p["city_en"], []).append(p)
        ordered = []
        for ps in sorted(by_city.values(), key=lambda ps: -len(ps)):
            ordered += [ps[0]] + RoutePlannerService.order_nearest(ps[0], ps[1:])
        plan = []
        per = max(1, -(-len(ordered) // days))
        per = min(per, 4)
        for i in range(days):
            seg = ordered[i * per:(i + 1) * per]
            if seg:
                plan.append({"day": i + 1, "place_ids": [p["id"] for p in seg],
                             "note": "、".join(sorted({p["city_zh"] for p in seg})) if lang != "en" else ", ".join(sorted({p["city_en"] for p in seg}))})
        why = []
        if topics:
            why.append("主題：" + "、".join(self._topic_zh(t) for t in topics))
        if tags:
            why.append("關鍵字：" + "、".join(tags))
        if cities:
            why.append("城市：" + "、".join(cities))
        reason = ("依您的需求比對資料庫（規則式推薦）。" + "；".join(why)) if lang != "en" else "Rule-based match against our database."
        return self._finish(country, reason, plan, "rules", catalog)

    @staticmethod
    def _topic_zh(t):
        from .entities import CATEGORIES
        return CATEGORIES.get(t, t)

    def _finish(self, country, reason, plan, provider, catalog):
        idx = {p["id"]: p for p in catalog}
        for d in plan:
            d["places"] = [{k: idx[i][k] for k in ("id", "name_zh", "name_en", "city_zh", "city_en", "lat", "lng", "category", "visit_minutes")}
                           for i in d["place_ids"] if i in idx]
        country_info = next((c for c in self.repo.list_countries() if c["code"] == country), None)
        return {"ok": True, "provider": provider, "country": country, "country_info": country_info,
                "reason": reason, "days": plan}

    # ---- 懸浮拖移式 Gemini AI 對話入口（類似 Google Maps Gemini） ----
    def chat(self, message, lang="zh-TW", context=None):
        msg = (message or "").strip()
        if len(msg) < 2:
            return {"ok": False, "error": "請輸入想詢問的旅遊或歷史問題"}
        ctx = context or {}
        low = msg.lower()

        # 1. 匯率查詢（串接即時匯率 API）
        if self.fx and any(w in low for w in ("匯率", "台幣", "克朗", "歐元", "currency", "exchange", "rate", "twd", "dkk", "nok", "sek", "isk")):
            rates = self.fx.get_rates()
            t = rates["to_twd"]
            if lang == "en":
                reply = (f"Live Nordic exchange rates (vs TWD, source: {rates['provider']}):\n"
                         f"• Denmark (1 DKK) ≈ {t['DKK']} TWD\n• Norway (1 NOK) ≈ {t['NOK']} TWD\n"
                         f"• Sweden (1 SEK) ≈ {t['SEK']} TWD\n• Finland (1 EUR) ≈ {t['EUR']} TWD\n"
                         f"• Iceland (1 ISK) ≈ {t['ISK']} TWD")
            else:
                reply = (f"北歐五國即時參考匯率（來源：{rates['provider']}）：\n"
                         f"• 丹麥 1 DKK ≈ {t['DKK']} 台幣\n• 挪威 1 NOK ≈ {t['NOK']} 台幣\n"
                         f"• 瑞典 1 SEK ≈ {t['SEK']} 台幣\n• 芬蘭 1 EUR ≈ {t['EUR']} 台幣\n"
                         f"• 冰島 1 ISK ≈ {t['ISK']} 台幣")
            return {"ok": True, "type": "exchange", "reply": reply, "provider": rates["provider"], "rates": rates}

        # 2. 附近推薦（搭配地圖中心或 GPS＋Wikipedia GeoSearch）
        if any(w in low for w in ("附近", "週邊", "周邊", "nearby", "around here", "near me")) and ctx.get("lat") is not None and ctx.get("lng") is not None:
            lat, lng = float(ctx["lat"]), float(ctx["lng"])
            near = self.query.nearby(lat, lng, 15000, 6)
            wiki = self.query.wiki_nearby(lat, lng, 2000, 5)
            if near:
                reply = (f"在您目前視角附近找到 {len(near)} 處收錄景點：" if lang != "en"
                         else f"Found {len(near)} heritage attractions near your current view:")
                return {"ok": True, "type": "nearby", "reply": reply, "provider": "geo+wiki",
                        "places": near, "wiki_nearby": wiki.get("items", [])}
            reply = ("目前座標附近 15 公里內無系統收錄景點，但為您找到附近維基百科地標：" if lang != "en"
                     else "No database sites within 15 km, here are nearby Wikipedia landmarks:")
            return {"ok": True, "type": "nearby", "reply": reply, "provider": "wiki-geo",
                    "places": [], "wiki_nearby": wiki.get("items", [])}

        # 3. 行程推薦意圖（天數／推薦／規劃／行程／或明確問多處景點）
        is_plan = bool(re.search(r"(\d+|[一兩二三四五六七])\s*(天|日|days?)", msg, re.I)) or \
                  any(w in low for w in ("推薦", "行程", "規劃", "路線", "怎麼玩", "去哪", "itinerary", "plan", "recommend", "trip"))
        if is_plan:
            rec = self.recommend(msg, lang, default_country=ctx.get("country"))
            if rec.get("ok"):
                return {"ok": True, "type": "plan", "reply": rec["reason"], "provider": rec["provider"], "plan": rec}

        # 4. 針對目前瀏覽景點的歷史問答
        place = self.query.getHeritageInfo(ctx["place_id"]) if ctx.get("place_id") else None
        if not place:
            for p in self.repo.places_light():
                if (p["name_zh"] and p["name_zh"] in msg) or (p["name_en"] and p["name_en"].lower() in low):
                    place = self.query.getHeritageInfo(p["id"])
                    break
        if place:
            ans = self.narrator.answer(place, msg, lang)
            return {"ok": True, "type": "qa", "reply": ans["answer"], "provider": ans["provider"],
                    "place": {"id": place["id"], "name_zh": place["name_zh"], "name_en": place["name_en"]}}

        # 5. 一般查詢：若沒有明確景點但含國家或主題，自動給出精選推薦方案
        rec = self.recommend(msg, lang, default_country=ctx.get("country"))
        if rec.get("ok"):
            return {"ok": True, "type": "plan", "reply": rec["reason"], "provider": rec["provider"], "plan": rec}
        return {"ok": True, "type": "text", "provider": "rules",
                "reply": "請試著說「挪威 3 天維京歷史」、「丹麥城堡推薦」或「北歐匯率」。" if lang != "en"
                else "Try asking for 'Norway 3 days Viking history', 'Denmark castles', or 'Nordic exchange rates'."}
