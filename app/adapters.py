"""Data_And_AI_Integration › 外部服務 Adapter 與 OfflineCacheManager。

每個外部 API 都封裝在一個 Adapter 內（Adapter 模式），失敗時丟出 ExternalAPIError，
由上層（Workflow / Domain）決定是否改用 OfflineCacheManager 的靜態預設資料。

| Adapter                 | 外部服務                                   | 是否需金鑰 |
|-------------------------|--------------------------------------------|-----------|
| GeminiLLMAdapter        | Google Gemini API（文字生成）              | 需要（config.json → gemini.api_key）|
| AIVisionAdapter         | Google Gemini API（影像辨識，多模態）      | 需要（同上）|
| TranslationAdapter      | Gemini → MyMemory Translation API（備援） | MyMemory 免金鑰 |
| MapNavigationAdapter    | OSRM（步行/開車）、Google Routes API（大眾運輸）| OSRM 免金鑰；Routes 需 google_maps.api_key |
| WikipediaMediaAdapter   | Wikipedia REST API（圖片、摘要）           | 免金鑰 |
| WeatherAdapter          | Open-Meteo Forecast API（天氣）            | 免金鑰 |
語音合成（TTS）在前端使用瀏覽器內建 Web Speech API，不經過後端、免金鑰。
"""
import base64
import hashlib
import json
import math
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from . import config


class ExternalAPIError(Exception):
    pass


class QuotaExceeded(ExternalAPIError):
    pass


def http_json(url, method="GET", body=None, headers=None, timeout=None):
    timeout = timeout or config.get("http", "timeout_seconds", 12)
    hdrs = {"User-Agent": config.get("http", "user_agent", "NordicHeritageGuide/1.0"), "Accept": "application/json"}
    hdrs.update(headers or {})
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "ignore")[:300]
        raise ExternalAPIError(f"HTTP {e.code}: {detail}")
    except Exception as e:  # URLError, timeout, JSON error
        raise ExternalAPIError(str(e))


def haversine_m(a_lat, a_lng, b_lat, b_lng):
    r = 6371000.0
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dp, dl = p2 - p1, math.radians(b_lng - a_lng)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


# ---------------------------------------------------------------------------
class OfflineCacheManager:
    """離線快取：外部 API 成功結果寫入 api_cache；失敗時回傳舊快取（stale）或丟出錯誤。"""

    def __init__(self, repo):
        self.repo = repo

    def get_or_fetch(self, key, fetch_fn, max_age_sec=86400 * 30):
        fresh = self.repo.cache_get(key, max_age_sec)
        if fresh is not None:
            return fresh, "cache"
        try:
            value = fetch_fn()
            self.repo.cache_set(key, value)
            return value, "live"
        except ExternalAPIError:
            stale = self.repo.cache_get(key)
            if stale is not None:
                return stale, "stale-cache"
            raise

    def fetchLocalStaticData(self, place_id):
        """Sequence Diagram 步驟 7：讀取本機靜態預設資料。"""
        return self.repo.queryHeritageDB(place_id)


# ---------------------------------------------------------------------------
class GeminiLLMAdapter:
    """Google Gemini API — https://ai.google.dev/gemini-api/docs  金鑰申請：https://aistudio.google.com/apikey"""
    ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

    def __init__(self, repo):
        self.repo = repo

    @property
    def api_key(self):
        return config.get("gemini", "api_key", "")

    @property
    def enabled(self):
        return bool(self.api_key)

    def _check_quota(self):
        limit = int(config.get("gemini", "monthly_call_limit", 1500) or 0)
        if limit and self.repo.usage_get("gemini") >= limit:
            raise QuotaExceeded("Gemini 本月呼叫次數已達上限（config.json → gemini.monthly_call_limit）")

    def generate(self, parts, system=None, json_mode=False):
        if not self.enabled:
            raise ExternalAPIError("未設定 Gemini API Key")
        self._check_quota()
        body = {"contents": [{"role": "user", "parts": parts}]}
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        if json_mode:
            body["generationConfig"] = {"responseMimeType": "application/json"}
        url = self.ENDPOINT.format(model=config.get("gemini", "model", "gemini-flash-latest"))
        res = http_json(url, "POST", body, headers={"x-goog-api-key": self.api_key}, timeout=40)
        self.repo.usage_incr("gemini")
        try:
            text = "".join(p.get("text", "") for p in res["candidates"][0]["content"]["parts"])
        except (KeyError, IndexError):
            raise ExternalAPIError("Gemini 回應格式異常：" + json.dumps(res)[:200])
        if json_mode:
            m = re.search(r"\{.*\}", text, re.S)
            try:
                return json.loads(m.group(0) if m else text)
            except ValueError:
                raise ExternalAPIError("Gemini 未回傳合法 JSON")
        return text.strip()

    def generate_text(self, prompt, system=None):
        return self.generate([{"text": prompt}], system=system)


# ---------------------------------------------------------------------------
class AIVisionAdapter:
    """AI 影像辨識：使用 Gemini 多模態，將照片與資料庫候選景點清單比對。"""

    def __init__(self, llm: GeminiLLMAdapter):
        self.llm = llm

    def recognizeAttraction(self, image_b64, mime, candidates):
        cand_txt = "\n".join(f"{c['id']}: {c['name_en']} / {c['name_local'] or ''} ({c['city_en']})" for c in candidates)
        prompt = (
            "You are an expert on Nordic architecture and landmarks. Identify the landmark/building in the photo.\n"
            "Choose the best match from this candidate list (id: name (city)):\n" + cand_txt +
            "\n\nReturn JSON only: {\"place_id\": \"<id from list or empty string if none match>\", "
            "\"building_name\": \"<what you think the building is, English>\", \"confidence\": <0..1>, "
            "\"reason\": \"<short visual evidence, Traditional Chinese>\"}"
        )
        parts = [{"text": prompt}, {"inline_data": {"mime_type": mime, "data": image_b64}}]
        return self.llm.generate(parts, json_mode=True)


# ---------------------------------------------------------------------------
class TranslationAdapter:
    """多語翻譯：優先 Gemini；無金鑰或失敗時改用 MyMemory（https://mymemory.translated.net/doc/spec.php，免金鑰）。"""
    MYMEMORY = "https://api.mymemory.translated.net/get"
    LANG_NAMES = {"zh-TW": "Traditional Chinese (Taiwan)", "en": "English", "ja": "Japanese", "ko": "Korean",
                  "de": "German", "fr": "French", "es": "Spanish", "sv": "Swedish", "no": "Norwegian",
                  "da": "Danish", "fi": "Finnish", "is": "Icelandic"}

    def __init__(self, llm: GeminiLLMAdapter, cache: OfflineCacheManager):
        self.llm = llm
        self.cache = cache

    @staticmethod
    def detect(text):
        return "zh-TW" if re.search(r"[\u4e00-\u9fff]", text) else "en"

    def executeTranslation(self, text, target_lang, source_lang=None):
        if target_lang not in self.LANG_NAMES:
            raise ValueError("不支援的語言：" + target_lang)
        source_lang = source_lang or self.detect(text)
        if source_lang == target_lang:
            return {"text": text, "provider": "none", "source": source_lang, "target": target_lang}
        key = "tr:" + hashlib.sha1(f"{source_lang}|{target_lang}|{text}".encode()).hexdigest()

        def fetch():
            if self.llm.enabled:
                try:
                    out = self.llm.generate_text(
                        f"Translate the following text into {self.LANG_NAMES[target_lang]}. Keep proper nouns, "
                        f"years and line breaks. Output only the translation.\n\n{text}")
                    return {"text": out, "provider": "gemini"}
                except ExternalAPIError:
                    pass
            return {"text": self._mymemory(text, source_lang, target_lang), "provider": "mymemory"}

        value, origin = self.cache.get_or_fetch(key, fetch, max_age_sec=86400 * 90)
        return dict(value, source=source_lang, target=target_lang, cache=origin)

    def _mymemory(self, text, src, tgt):
        # MyMemory 單次上限 500 bytes：依句號切段
        chunks, buf = [], ""
        for sent in re.split(r"(?<=[。！？.!?\n])", text):
            if len((buf + sent).encode("utf-8")) > 450 and buf:
                chunks.append(buf)
                buf = ""
            buf += sent
        if buf:
            chunks.append(buf)
        out = []
        email = config.get("translation", "mymemory_email", "")
        for ch in chunks:
            q = {"q": ch, "langpair": f"{src}|{tgt}"}
            if email:
                q["de"] = email
            res = http_json(self.MYMEMORY + "?" + urllib.parse.urlencode(q))
            if str(res.get("responseStatus")) != "200":
                raise ExternalAPIError("MyMemory: " + str(res.get("responseDetails")))
            out.append(res["responseData"]["translatedText"])
        return "".join(out)


# ---------------------------------------------------------------------------
def decode_polyline(s):
    """Google Encoded Polyline → [[lat, lng], ...]"""
    coords, idx, lat, lng = [], 0, 0, 0
    while idx < len(s):
        for which in (0, 1):
            shift = result = 0
            while True:
                b = ord(s[idx]) - 63
                idx += 1
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            d = ~(result >> 1) if result & 1 else result >> 1
            if which == 0:
                lat += d
            else:
                lng += d
        coords.append([lat / 1e5, lng / 1e5])
    return coords


class MapNavigationAdapter:
    """地圖與交通導航。
    - 步行 / 開車：OSRM（https://project-osrm.org/docs/v5.24.0/api/），免金鑰
    - 大眾運輸：Google Routes API computeRoutes（https://developers.google.com/maps/documentation/routes），需金鑰
    - 任一失敗：直線距離估算（離線模式）
    """
    ROUTES_API = "https://routes.googleapis.com/directions/v2:computeRoutes"
    SPEED_KMH = {"walking": 4.5, "driving": 35.0, "transit": 18.0}

    def __init__(self, repo):
        self.repo = repo

    def computeRoute(self, points, mode="walking"):
        """points: [{'lat','lng','label'}...]（第一個為起點）。回傳 RouteData dict。"""
        if len(points) < 2:
            raise ValueError("至少需要起點與一個目的地")
        if mode in ("walking", "driving"):
            return self._osrm(points, mode)
        if mode == "transit":
            if config.get("google_maps", "api_key"):
                return self._google_transit(points)
            if self._in_norway(points):
                return self._entur_transit(points)
            raise ExternalAPIError("未設定 Google Maps API Key（挪威境內支援 Entur 免金鑰大眾運輸，其餘國家改用估算）")
        raise ValueError("mode 必須是 walking / driving / transit")

    @staticmethod
    def _in_norway(points):
        return all(57.5 <= p["lat"] <= 71.5 and 4.0 <= p["lng"] <= 31.5 for p in points)

    def _entur_transit(self, points):
        """挪威全國大眾運輸開放 API（Entur Journey Planner v3，免金鑰）。"""
        url = config.get("transit_open", "entur_graphql_url", "https://api.entur.io/journey-planner/v3/graphql")
        client = config.get("transit_open", "entur_client_name", "nordic-heritage-guide")
        legs, geometry, total_d, total_t = [], [], 0, 0
        for a, b in zip(points, points[1:]):
            q = (f"{{ trip(from:{{coordinates:{{latitude:{a['lat']:.5f},longitude:{a['lng']:.5f}}}}}, "
                 f"to:{{coordinates:{{latitude:{b['lat']:.5f},longitude:{b['lng']:.5f}}}}}, numTripPatterns:1) "
                 "{ tripPatterns { duration distance legs { mode distance duration "
                 "line { publicCode name transportMode } fromPlace { name } toPlace { name } "
                 "pointsOnLink { points } } } } }")
            res = http_json(url, "POST", {"query": q}, headers={"ET-Client-Name": client})
            self.repo.usage_incr("entur_transit")
            pats = ((res.get("data") or {}).get("trip") or {}).get("tripPatterns") or []
            if not pats:
                raise ExternalAPIError("Entur 查無大眾運輸路線")
            pat = pats[0]
            d = round(pat.get("distance") or 0)
            t = round(pat.get("duration") or 0)
            steps = []
            for lg in pat.get("legs") or []:
                pts = ((lg.get("pointsOnLink") or {}).get("points")) or ""
                if pts:
                    geometry += decode_polyline(pts)
                if lg.get("mode") == "foot":
                    steps.append({"type": "walk", "distance_m": round(lg.get("distance") or 0)})
                else:
                    line = lg.get("line") or {}
                    steps.append({
                        "type": "transit",
                        "line": line.get("publicCode") or line.get("name") or "",
                        "vehicle": (line.get("transportMode") or lg.get("mode") or "").upper(),
                        "from_stop": (lg.get("fromPlace") or {}).get("name", ""),
                        "to_stop": (lg.get("toPlace") or {}).get("name", ""),
                        "stops": 0,
                    })
            legs.append({"from": a["label"], "to": b["label"], "distance_m": d, "duration_s": t, "steps": steps})
            total_d += d
            total_t += t
        if not geometry:
            geometry = [[p["lat"], p["lng"]] for p in points]
        return {"mode": "transit", "provider": "entur-norway", "estimated": False,
                "distance_m": total_d, "duration_s": total_t, "geometry": geometry, "legs": legs}

    def _osrm(self, points, mode):
        base = config.get("osrm", "walking_url" if mode == "walking" else "driving_url")
        coords = ";".join(f"{p['lng']:.6f},{p['lat']:.6f}" for p in points)
        res = http_json(f"{base}/{coords}?overview=full&geometries=geojson&steps=false")
        self.repo.usage_incr("osrm")
        if res.get("code") != "Ok" or not res.get("routes"):
            raise ExternalAPIError("OSRM: " + str(res.get("message") or res.get("code")))
        r = res["routes"][0]
        legs = [{"from": points[i]["label"], "to": points[i + 1]["label"],
                 "distance_m": round(l["distance"]), "duration_s": round(l["duration"])}
                for i, l in enumerate(r["legs"])]
        return {"mode": mode, "provider": "osrm", "estimated": False,
                "distance_m": round(r["distance"]), "duration_s": round(r["duration"]),
                "geometry": [[c[1], c[0]] for c in r["geometry"]["coordinates"]], "legs": legs}

    def _google_transit(self, points):
        key = config.get("google_maps", "api_key", "")
        if not key:
            raise ExternalAPIError("未設定 Google Maps API Key，大眾運輸改用估算")
        limit = int(config.get("google_maps", "monthly_call_limit", 1000) or 0)
        if limit and self.repo.usage_get("google_routes") + len(points) - 1 > limit:
            raise QuotaExceeded("Google Routes 本月呼叫已達上限")
        mask = ("routes.duration,routes.distanceMeters,routes.polyline.encodedPolyline,"
                "routes.legs.steps.travelMode,routes.legs.steps.staticDuration,routes.legs.steps.distanceMeters,"
                "routes.legs.steps.navigationInstruction.instructions,routes.legs.steps.transitDetails")
        legs, geometry, total_d, total_t = [], [], 0, 0
        for a, b in zip(points, points[1:]):
            body = {"origin": {"location": {"latLng": {"latitude": a["lat"], "longitude": a["lng"]}}},
                    "destination": {"location": {"latLng": {"latitude": b["lat"], "longitude": b["lng"]}}},
                    "travelMode": "TRANSIT", "languageCode": "zh-TW", "computeAlternativeRoutes": False}
            res = http_json(self.ROUTES_API, "POST", body, headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": mask})
            self.repo.usage_incr("google_routes")
            if not res.get("routes"):
                raise ExternalAPIError("Google Routes 查無大眾運輸路線")
            r = res["routes"][0]
            d = int(r.get("distanceMeters", 0))
            t = int(str(r.get("duration", "0s")).rstrip("s") or 0)
            steps = []
            for leg in r.get("legs", []):
                for st in leg.get("steps", []):
                    td = st.get("transitDetails")
                    if td:
                        line = td.get("transitLine", {})
                        steps.append({"type": "transit",
                                      "line": line.get("nameShort") or line.get("name", ""),
                                      "vehicle": line.get("vehicle", {}).get("type", ""),
                                      "headsign": td.get("headsign", ""),
                                      "from_stop": td.get("stopDetails", {}).get("departureStop", {}).get("name", ""),
                                      "to_stop": td.get("stopDetails", {}).get("arrivalStop", {}).get("name", ""),
                                      "stops": td.get("stopCount", 0)})
                    elif st.get("travelMode") == "WALK" and st.get("distanceMeters"):
                        steps.append({"type": "walk", "distance_m": st.get("distanceMeters")})
            legs.append({"from": a["label"], "to": b["label"], "distance_m": d, "duration_s": t, "steps": steps})
            geometry += decode_polyline(r.get("polyline", {}).get("encodedPolyline", ""))
            total_d += d
            total_t += t
        return {"mode": "transit", "provider": "google_routes", "estimated": False,
                "distance_m": total_d, "duration_s": total_t, "geometry": geometry, "legs": legs}

    def estimate(self, points, mode):
        """離線 / API 失敗時：直線距離 × 1.3 繞行係數估算。"""
        speed = self.SPEED_KMH.get(mode, 4.5) / 3.6
        legs, total_d = [], 0
        for a, b in zip(points, points[1:]):
            d = haversine_m(a["lat"], a["lng"], b["lat"], b["lng"]) * 1.3
            legs.append({"from": a["label"], "to": b["label"], "distance_m": round(d), "duration_s": round(d / speed)})
            total_d += d
        return {"mode": mode, "provider": "offline-estimate", "estimated": True,
                "distance_m": round(total_d), "duration_s": round(total_d / speed),
                "geometry": [[p["lat"], p["lng"]] for p in points], "legs": legs}

    @staticmethod
    def google_maps_link(points, mode):
        """Google Maps 網址導航（免金鑰）：https://developers.google.com/maps/documentation/urls/get-started"""
        tm = {"walking": "walking", "driving": "driving", "transit": "transit"}.get(mode, "walking")
        q = {"api": "1", "origin": f"{points[0]['lat']},{points[0]['lng']}",
             "destination": f"{points[-1]['lat']},{points[-1]['lng']}", "travelmode": tm}
        if len(points) > 2:
            q["waypoints"] = "|".join(f"{p['lat']},{p['lng']}" for p in points[1:-1])
        return "https://www.google.com/maps/dir/?" + urllib.parse.urlencode(q)


# ---------------------------------------------------------------------------
class WikipediaMediaAdapter:
    """Wikipedia REST API page/summary 與 GeoSearch（免金鑰），取得景點代表圖、摘要與附近維基條目。"""
    URL = "https://{lang}.wikipedia.org/api/rest_v1/page/summary/{title}"
    GEO_URL = "https://{lang}.wikipedia.org/w/api.php"

    def __init__(self, repo):
        self.repo = repo

    def fetch(self, title, lang="en"):
        res = http_json(self.URL.format(lang=lang, title=urllib.parse.quote(title.replace(" ", "_"))))
        self.repo.usage_incr("wikipedia")
        return {"title": res.get("title"),
                "thumbnail": (res.get("thumbnail") or {}).get("source", ""),
                "image": (res.get("originalimage") or {}).get("source", ""),
                "extract": res.get("extract", ""),
                "page_url": ((res.get("content_urls") or {}).get("desktop") or {}).get("page", ""),
                "attribution": "Wikipedia / Wikimedia Commons（CC BY-SA，圖片授權請見條目頁）"}

    def nearby_wiki(self, lat, lng, radius_m=1500, limit=8, lang="en"):
        q = {"action": "query", "list": "geosearch", "gscoord": f"{lat:.5f}|{lng:.5f}",
             "gsradius": str(min(10000, max(100, int(radius_m)))), "gslimit": str(min(20, int(limit))), "format": "json"}
        res = http_json(self.GEO_URL.format(lang=lang) + "?" + urllib.parse.urlencode(q))
        self.repo.usage_incr("wikipedia_geo")
        items = (res.get("query") or {}).get("geosearch") or []
        return [{"title": x["title"], "lat": x["lat"], "lng": x["lon"], "distance_m": round(x.get("dist", 0)),
                 "url": f"https://{lang}.wikipedia.org/wiki/" + urllib.parse.quote(x["title"].replace(" ", "_"))} for x in items]


class WeatherAdapter:
    """Open-Meteo Forecast API（https://open-meteo.com/en/docs），免金鑰。"""
    URL = "https://api.open-meteo.com/v1/forecast"

    def __init__(self, repo):
        self.repo = repo

    def fetch(self, lat, lng):
        q = {"latitude": f"{lat:.4f}", "longitude": f"{lng:.4f}", "timezone": "auto", "forecast_days": 3,
             "current": "temperature_2m,weather_code,wind_speed_10m",
             "daily": "weather_code,temperature_2m_max,temperature_2m_min,sunrise,sunset"}
        res = http_json(self.URL + "?" + urllib.parse.urlencode(q))
        self.repo.usage_incr("open_meteo")
        return {"current": res.get("current", {}), "daily": res.get("daily", {}), "timezone": res.get("timezone")}


class GeocodingAdapter:
    """OpenStreetMap 地址／車站／地標定位 API（免金鑰，優先 Photon OSM，自動備援 Nominatim）。"""

    def __init__(self, repo, cache):
        self.repo, self.cache = repo, cache

    def search(self, query, limit=5):
        query = (query or "").strip()
        if len(query) < 2:
            return []
        key = "geo:" + hashlib.sha1(query.lower().encode()).hexdigest()

        def fetch():
            # 1. 優先使用 Photon (OpenStreetMap 免費定位，限定北歐範圍 bbox=-25,54,32,72)
            try:
                purl = config.get("geocoding", "photon_url", "https://photon.komoot.io/api/")
                pq = {"q": query, "limit": str(limit), "bbox": "-25,54,32,72"}
                res = http_json(purl + "?" + urllib.parse.urlencode(pq))
                self.repo.usage_incr("geocoding")
                out = []
                for ft in res.get("features") or []:
                    pr = ft.get("properties") or {}
                    lng, lat = ft["geometry"]["coordinates"]
                    parts = [pr.get(k) for k in ("name", "street", "city", "country") if pr.get(k)]
                    out.append({
                        "label": ", ".join(parts) or query,
                        "short_name": pr.get("name") or (parts[0] if parts else query),
                        "lat": float(lat),
                        "lng": float(lng),
                        "country": (pr.get("countrycode") or "").upper(),
                    })
                if out:
                    return out
            except ExternalAPIError:
                pass
            # 2. 備援 Nominatim
            url = config.get("geocoding", "nominatim_url", "https://nominatim.openstreetmap.org/search")
            q = {"q": query, "format": "json", "limit": str(limit), "countrycodes": "dk,no,se,fi,is", "addressdetails": "1"}
            res = http_json(url + "?" + urllib.parse.urlencode(q))
            self.repo.usage_incr("nominatim")
            return [{
                "label": r.get("display_name", ""),
                "short_name": r.get("name") or r.get("display_name", "").split(",")[0],
                "lat": float(r["lat"]),
                "lng": float(r["lon"]),
                "country": (r.get("address") or {}).get("country_code", "").upper(),
            } for r in res]

        data, _ = self.cache.get_or_fetch(key, fetch, max_age_sec=86400 * 7)
        return data


class ExchangeRateAdapter:
    """北歐五國即時匯率 API（Open Exchange Rates，免金鑰，基準幣 TWD）。"""
    # 離線參考匯率（1 單位外幣 ≈ 台幣）
    FALLBACK_TO_TWD = {"DKK": 4.65, "NOK": 2.95, "SEK": 3.05, "EUR": 34.7, "ISK": 0.23}
    COUNTRY_CCY = {"DK": "DKK", "NO": "NOK", "SE": "SEK", "FI": "EUR", "IS": "ISK"}

    def __init__(self, repo, cache):
        self.repo, self.cache = repo, cache

    def get_rates(self):
        def fetch():
            url = config.get("exchange_rate", "api_url", "https://open.er-api.com/v6/latest/TWD")
            res = http_json(url)
            self.repo.usage_incr("exchange_rate")
            rates = res.get("rates") or {}
            to_twd = {}
            for ccy, fb in self.FALLBACK_TO_TWD.items():
                r = rates.get(ccy)
                to_twd[ccy] = round(1.0 / float(r), 4) if r else fb
            return {"base": "TWD", "to_twd": to_twd, "updated_utc": res.get("time_last_update_utc", ""),
                    "provider": "open.er-api.com"}

        try:
            data, origin = self.cache.get_or_fetch("fx:nordic_twd", fetch, max_age_sec=3600 * 6)
            return dict(data, origin=origin, country_ccy=self.COUNTRY_CCY)
        except ExternalAPIError:
            return {"base": "TWD", "to_twd": self.FALLBACK_TO_TWD, "updated_utc": "", "provider": "offline-fallback",
                    "origin": "offline", "country_ccy": self.COUNTRY_CCY}


def probe_all_apis(app):
    """即時探測所有外部 API 連線狀態與延遲（供後台 API 串接中心檢視）。"""
    def run(name, category, need_key, configured, fn):
        if need_key and not configured:
            return {"name": name, "category": category, "need_key": True, "status": "unconfigured",
                    "detail": "尚未設定 API Key（使用內建備援）", "ms": 0}
        t0 = time.time()
        try:
            msg = fn()
            return {"name": name, "category": category, "need_key": need_key, "status": "ok",
                    "detail": str(msg)[:120], "ms": round((time.time() - t0) * 1000)}
        except Exception as e:
            return {"name": name, "category": category, "need_key": need_key, "status": "error",
                    "detail": str(e)[:120], "ms": round((time.time() - t0) * 1000)}

    return [
        run("Google Gemini API", "AI 解說 / 推薦 / 辨識 / 翻譯", True, app.llm.enabled,
            lambda: "回應正常：" + app.llm.generate_text("Reply OK only.")[:20]),
        run("Google Routes API v2", "五國大眾運輸路線", True, bool(config.get("google_maps", "api_key")),
            lambda: f"路線正常（{app.nav._google_transit([{'lat':55.6858,'lng':12.5772,'label':'A'},{'lat':55.6840,'lng':12.5933,'label':'B'}])['distance_m']}m）"),
        run("Entur Norway Transit API", "挪威大眾運輸（免金鑰）", False, True,
            lambda: f"奧斯陸路線正常（{app.nav._entur_transit([{'lat':59.9111,'lng':10.7503,'label':'A'},{'lat':59.9070,'lng':10.7360,'label':'B'}])['distance_m']}m）"),
        run("OSRM Routing API", "步行／開車路線（免金鑰）", False, True,
            lambda: f"步行路線正常（{app.nav._osrm([{'lat':55.6858,'lng':12.5772,'label':'A'},{'lat':55.6840,'lng':12.5933,'label':'B'}], 'walking')['distance_m']}m）"),
        run("Wikipedia REST & GeoSearch", "景點圖片 / 摘要 / 附近維基", False, True,
            lambda: "取得條目：" + (app.query.wiki.fetch("Rosenborg Castle").get("title") or "OK")),
        run("Open-Meteo Weather API", "景點即時與 3 日天氣", False, True,
            lambda: f"哥本哈根 {app.query.weather.fetch(55.68, 12.57)['current'].get('temperature_2m')}°C"),
        run("OSM Geocoding (Photon/Nominatim)", "北歐地址／車站搜尋", False, True,
            lambda: f"定位正常（{app.geocoder.search('Oslo Central Station', 1)[0]['short_name']}）"),
        run("Open Exchange Rates API", "北歐五國即時台幣匯率", False, True,
            lambda: f"1 EUR ≈ {app.fx.get_rates()['to_twd']['EUR']} TWD"),
        run("MyMemory Translation API", "12 語系免費翻譯備援", False, True,
            lambda: "翻譯正常：" + app.translator._mymemory("Hello", "en", "zh-TW")),
    ]


def b64_ok(s, max_bytes=6 * 1024 * 1024):
    try:
        raw = base64.b64decode(s, validate=True)
    except Exception:
        return False
    return 0 < len(raw) <= max_bytes
