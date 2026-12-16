"""系統自動化測試（對應章程 G1–G3、D3、A9、B6 及 UML 8 大用例與 CRUD Matrix）。

執行方式：
    python -m unittest discover -s tests -v
"""
import base64
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer

import server
from app.entities import COUNTRY_CODES


class NordicHeritageSystemTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db_path = os.path.join(cls.tmp.name, "test_heritage.db")
        cls.app = server.App(db_path=cls.db_path)
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(cls.app))
        cls.port = cls.httpd.server_address[1]
        cls.base = f"http://127.0.0.1:{cls.port}"
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.tmp.cleanup()

    def req(self, method, path, body=None, token=None, headers=None):
        hdrs = {}
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            hdrs["Content-Type"] = "application/json"
        if token:
            hdrs["Authorization"] = f"Bearer {token}"
        if headers:
            hdrs.update(headers)
        r = urllib.request.Request(self.base + path, data=data, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(r, timeout=10) as resp:
                raw = resp.read().decode("utf-8")
                ct = resp.headers.get("Content-Type", "")
                return resp.status, (json.loads(raw) if "json" in ct else raw), dict(resp.headers)
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", "ignore")
            try:
                parsed = json.loads(raw)
            except ValueError:
                parsed = raw
            return e.code, parsed, dict(e.headers)

    def login_admin(self):
        code, res, _ = self.req("POST", "/api/admin/auth/login", {"username": "admin", "password": "admin123"})
        self.assertEqual(code, 200)
        return res["token"]

    # ---------- 1. 靜態頁面與健康檢查 ----------
    def test_01_static_and_health(self):
        for p in ("/", "/admin", "/css/app.css", "/js/app.js", "/js/admin.js", "/sw.js", "/manifest.webmanifest", "/vendor/leaflet/leaflet.js"):
            code, _, hdrs = self.req("GET", p)
            self.assertEqual(code, 200, f"{p} should return 200")
            self.assertIn("X-Content-Type-Options", hdrs)
        code, h, _ = self.req("GET", "/api/health")
        self.assertEqual(code, 200)
        self.assertTrue(h["ok"])

    # ---------- 2. 資料集品質（章程 G2、D1、A9） ----------
    def test_02_seed_data_requirements(self):
        code, countries, _ = self.req("GET", "/api/countries")
        self.assertEqual(code, 200)
        self.assertEqual(len(countries), 5)
        for c in countries:
            self.assertGreaterEqual(c["place_count"], 20, f"{c['code']} should have >=20 places")
        st = self.app.repo.stats()
        self.assertGreaterEqual(st["places_total"], 100)
        self.assertGreaterEqual(st["histories_total"], 200)
        self.assertEqual(st["places_without_source"], 0)

    # ---------- 3. 用例 1 & 6：查詢景點與結構化文史 ----------
    def test_03_search_and_detail(self):
        code, rows, _ = self.req("GET", "/api/places?country=DK&category=castle")
        self.assertEqual(code, 200)
        self.assertGreater(len(rows), 0)
        self.assertTrue(all(r["country"] == "DK" and r["category"] == "castle" for r in rows))

        code, empty, _ = self.req("GET", "/api/places?q=" + urllib.parse.quote("不存在的景點XYZ999"))
        self.assertEqual(code, 200)
        self.assertEqual(empty, [])

        code, viking, _ = self.req("GET", "/api/places?q=" + urllib.parse.quote("維京"))
        self.assertEqual(code, 200)
        self.assertGreater(len(viking), 0)

        pid = rows[0]["id"]
        code, detail, _ = self.req("GET", f"/api/places/{pid}")
        self.assertEqual(code, 200)
        self.assertEqual(detail["id"], pid)
        self.assertGreaterEqual(len(detail["histories"]), 2)
        self.assertIn("info_status", detail)

        code, hs, _ = self.req("GET", f"/api/histories?place_id={pid}")
        self.assertEqual(code, 200)
        self.assertGreaterEqual(len(hs), 2)

        code, pack, _ = self.req("GET", "/api/offline-pack")
        self.assertEqual(code, 200)
        self.assertEqual(len(pack["places"]), 100)

    # ---------- 4. 用例 3：歷史文化解說與問答（含無金鑰退回預設文字） ----------
    def test_04_guide_and_qa_fallback(self):
        code, g_zh, _ = self.req("GET", "/api/places/NO-001/guide?lang=zh-TW&style=story")
        self.assertEqual(code, 200)
        self.assertTrue(len(g_zh["text"]) > 50)
        self.assertGreater(len(g_zh["sources"]), 0)

        code, g_en, _ = self.req("GET", "/api/places/NO-001/guide?lang=en")
        self.assertEqual(code, 200)
        self.assertIn("Akershus", g_en["text"])

        code, ans, _ = self.req("POST", "/api/places/NO-001/ask", {"question": "哈康五世", "lang": "zh-TW"})
        self.assertEqual(code, 200)
        self.assertIn("哈康五世", ans["answer"])

    # ---------- 5. 用例 2：AI 建築辨識（錯誤圖片 & GPS 備援） ----------
    def test_05_recognition_and_gps_fallback(self):
        code, bad, _ = self.req("POST", "/api/recognize", {"image": "not-valid-base64!!!"})
        self.assertEqual(code, 200)
        self.assertFalse(bad["ok"])

        tiny_jpg = base64.b64encode(b"\xff\xd8\xff\xe0\x00\x10JFIF").decode()
        # 無金鑰但提供 NO-001 附近 GPS → 應以 gps-nearest 辨識
        code, ok, _ = self.req("POST", "/api/recognize", {"image": tiny_jpg, "lat": 59.9070, "lng": 10.7360})
        self.assertEqual(code, 200)
        self.assertTrue(ok["ok"])
        self.assertEqual(ok["place_id"], "NO-001")

    # ---------- 6. 用例 4：路線規劃（含挪威 Entur 免金鑰大眾運輸 & 無金鑰離線估算防呆） ----------
    def test_06_route_planning_and_fallback(self):
        # 丹麥無 Google Key 下 transit 退回 offline-estimate
        code, res, _ = self.req("POST", "/api/route", {
            "place_ids": ["DK-001", "DK-002", "DK-003"],
            "mode": "transit",
            "optimize": True,
        })
        self.assertEqual(code, 200)
        self.assertTrue(res["ok"])
        self.assertEqual(res["route"]["provider"], "offline-estimate")
        self.assertTrue(res["route"]["estimated"])
        self.assertIn("google.com/maps/dir", res["google_maps_url"])
        self.assertEqual(len(res["route"]["legs"]), 2)

        # 挪威境內 transit：有網路時使用 Entur 免金鑰 API，斷網時退回 offline-estimate
        code, no_res, _ = self.req("POST", "/api/route", {
            "place_ids": ["NO-001", "NO-002"],
            "mode": "transit",
            "optimize": False,
        })
        self.assertEqual(code, 200)
        self.assertTrue(no_res["ok"])
        self.assertIn(no_res["route"]["provider"], ("entur-norway", "offline-estimate"))

    # ---------- 7. 用例 5 & CRUD Matrix：註冊、登入、收藏、行程與權限控管 ----------
    def test_07_auth_bookmarks_and_rbac(self):
        # 未登入不可收藏
        code, _, _ = self.req("POST", "/api/favorites", {"place_id": "DK-001"})
        self.assertEqual(code, 401)

        # 註冊一般遊客
        code, reg, _ = self.req("POST", "/api/auth/register", {
            "username": "tourist1", "password": "password123", "name": "測試旅客", "preferred_lang": "zh-TW"
        })
        self.assertEqual(code, 200)
        tok = reg["token"]

        # 遊客存取後台 → 403 權限不足
        code, _, _ = self.req("GET", "/api/admin/stats", token=tok)
        self.assertEqual(code, 403)

        # 收藏景點 + 查詢 + 移除
        self.assertEqual(self.req("POST", "/api/favorites", {"place_id": "DK-001"}, token=tok)[0], 200)
        code, favs, _ = self.req("GET", "/api/favorites", token=tok)
        self.assertEqual([f["id"] for f in favs], ["DK-001"])
        self.assertEqual(self.req("DELETE", "/api/favorites/DK-001", token=tok)[0], 200)

        # 行程 CRUD
        code, created, _ = self.req("POST", "/api/itineraries", {
            "title": "哥本哈根一日", "mode": "walking", "place_ids": ["DK-001", "DK-002"]
        }, token=tok)
        self.assertEqual(code, 200)
        iid = created["id"]
        self.assertEqual(self.req("PUT", f"/api/itineraries/{iid}", {"title": "哥本哈根文化行"}, token=tok)[0], 200)
        code, it, _ = self.req("GET", f"/api/itineraries/{iid}", token=tok)
        self.assertEqual(it["title"], "哥本哈根文化行")
        self.assertEqual(self.req("DELETE", f"/api/itineraries/{iid}", token=tok)[0], 200)

    # ---------- 8. 防重複送出（章程 B6 異常情境） ----------
    def test_08_duplicate_submit_protection(self):
        rid = "dup-test-001"
        c1, _, _ = self.req("POST", "/api/recommend", {"text": "丹麥 2 天城堡"}, headers={"X-Request-Id": rid})
        c2, err, _ = self.req("POST", "/api/recommend", {"text": "丹麥 2 天城堡"}, headers={"X-Request-Id": rid})
        self.assertEqual(c1, 200)
        self.assertEqual(c2, 409)
        self.assertIn("重複", err["error"])

    # ---------- 9. 推薦系統 20 個可行情境測試（章程 G3：至少 18/20 通過） ----------
    def test_09_twenty_recommendation_scenarios(self):
        scenarios = [
            ("丹麥 3 天城堡行程", "DK", 3),
            ("我想去哥本哈根看皇宮與博物館 2 天", "DK", 2),
            ("Denmark fairy tale and old town 2 days", "DK", 2),
            ("丹麥世界遺產 1 天", "DK", 1),
            ("挪威 3 天維京與要塞歷史", "NO", 3),
            ("奧斯陸博物館與城堡 2 天", "NO", 2),
            ("Norway wooden church and Bergen 2 days", "NO", 2),
            ("挪威世界遺產 1 天", "NO", 1),
            ("瑞典斯德哥爾摩 3 天王宮與老城", "SE", 3),
            ("瑞典 2 天中世紀與維京歷史", "SE", 2),
            ("Sweden castles and museums 2 days", "SE", 2),
            ("瑞典世界遺產 1 天", "SE", 1),
            ("芬蘭赫爾辛基 2 天教堂與建築", "FI", 2),
            ("芬蘭 3 天要塞與城堡之旅", "FI", 3),
            ("Finland Helsinki 1 day", "FI", 1),
            ("芬蘭世界遺產老城 2 天", "FI", 2),
            ("冰島雷克雅維克 2 天歷史與文化", "IS", 2),
            ("冰島 3 天遺址與博物館", "IS", 3),
            ("Iceland heritage 2 days", "IS", 2),
            ("冰島議會歷史 1 天", "IS", 1),
        ]
        passed = 0
        for prompt, expected_country, expected_days in scenarios:
            code, r, _ = self.req("POST", "/api/recommend", {"text": prompt, "lang": "zh-TW"})
            if code == 200 and r.get("country") == expected_country and len(r.get("days", [])) == expected_days:
                if all(len(d["places"]) <= 4 for d in r["days"]):
                    passed += 1
        self.assertGreaterEqual(passed, 18, f"G3 requires >=18/20 scenarios passing, got {passed}/20")

    # ---------- 10. 用例 8：後台管理 CRUD、驗證、匯入匯出、稽核日誌 ----------
    def test_10_admin_crud_import_export_audit(self):
        tok = self.login_admin()

        # 格式驗證失敗（經緯度不在北歐）
        code, _, _ = self.req("POST", "/api/admin/places", {
            "country": "DK", "city_zh": "測試", "city_en": "Test", "name_zh": "測試點", "name_en": "Test",
            "category": "castle", "lat": 25.0, "lng": 121.5, "summary_zh": "台北座標應被擋",
            "source_name": "Test", "source_url": "https://example.com", "license": "CC0"
        }, token=tok)
        self.assertEqual(code, 422)

        # 新增合法景點
        code, res, _ = self.req("POST", "/api/admin/places", {
            "country": "DK", "city_zh": "哥本哈根", "city_en": "Copenhagen", "name_zh": "測試新古蹟", "name_en": "Test Heritage",
            "category": "historic_site", "lat": 55.68, "lng": 12.57, "summary_zh": "測試用景點摘要",
            "source_name": "Official", "source_url": "https://example.com", "license": "CC BY-SA 4.0", "verified_at": "2026-12-10"
        }, token=tok)
        self.assertEqual(code, 200)
        new_id = res["id"]

        # 新增史料
        code, hres, _ = self.req("POST", "/api/admin/histories", {
            "place_id": new_id, "year_range": "1600", "title_zh": "測試史料", "content_zh": "內容",
            "source_url": "https://example.com"
        }, token=tok)
        self.assertEqual(code, 200)
        hid = hres["id"]

        # 軟刪除後前台查不到，後台查得到
        self.assertEqual(self.req("POST", f"/api/admin/places/{new_id}/status", {"status": "inactive"}, token=tok)[0], 200)
        self.assertEqual(self.req("GET", f"/api/places/{new_id}")[0], 404)
        self.assertEqual(self.req("GET", f"/api/admin/places/{new_id}", token=tok)[0], 200)

        # 匯出 CSV / JSON
        code, csv_text, _ = self.req("GET", "/api/admin/export?format=csv&kind=places", token=tok)
        self.assertEqual(code, 200)
        self.assertIn("DK-001", csv_text)

        # 刪除測試資料並驗證稽核日誌
        self.assertEqual(self.req("DELETE", f"/api/admin/histories/{hid}", token=tok)[0], 200)
        self.assertEqual(self.req("DELETE", f"/api/admin/places/{new_id}", token=tok)[0], 200)
        code, audit, _ = self.req("GET", "/api/admin/audit", token=tok)
        self.assertEqual(code, 200)
        self.assertTrue(any(a["entity_id"] == new_id and a["action"] == "create" for a in audit))

    # ---------- 11. 新串接 API 與可拖移 Gemini AI 助手對話 ----------
    def test_11_connected_apis_and_ai_chat(self):
        # AI 對話：行程推薦 + 匯率 + 景點問答
        code, r1, _ = self.req("POST", "/api/ai/chat", {"message": "丹麥 2 天城堡推薦", "lang": "zh-TW", "context": {"view": "map"}})
        self.assertEqual(code, 200)
        self.assertEqual(r1["type"], "plan")
        self.assertEqual(r1["plan"]["country"], "DK")

        code, r2, _ = self.req("POST", "/api/ai/chat", {"message": "北歐匯率是多少？", "lang": "zh-TW"})
        self.assertEqual(code, 200)
        self.assertEqual(r2["type"], "exchange")
        self.assertIn("DKK", r2["reply"])

        code, r3, _ = self.req("POST", "/api/ai/chat", {"message": "哈康五世是誰？", "lang": "zh-TW", "context": {"place_id": "NO-001"}})
        self.assertEqual(code, 200)
        self.assertEqual(r3["type"], "qa")

        # 匯率 API
        code, fx, _ = self.req("GET", "/api/exchange-rates")
        self.assertEqual(code, 200)
        for ccy in ("DKK", "NOK", "SEK", "EUR", "ISK"):
            self.assertIn(ccy, fx["to_twd"])

        # 後台 config 不回傳密碼與完整金鑰 & JSON 檔案狀態
        tok = self.login_admin()
        code, cfg, _ = self.req("GET", "/api/admin/config", token=tok)
        self.assertEqual(code, 200)
        self.assertNotIn("default_admin_password", cfg["security"])
        self.assertNotIn("api_key", cfg["gemini"])
        self.assertIn("api_key_tail", cfg["gemini"])

        code, files, _ = self.req("GET", "/api/admin/json-files", token=tok)
        self.assertEqual(code, 200)
        self.assertEqual(len(files), 8)
        self.assertTrue(all(f["exists"] for f in files))

    # ---------- 12. 資安加固驗證（前後台隔離、禁提權、隱藏入口、暴力破解鎖定） ----------
    def test_12_security_hardening(self):
        # 1. 前端嘗試偽造 role="admin" 註冊 → 強制仍為 tourist
        code, reg, _ = self.req("POST", "/api/auth/register", {
            "username": "hacker01", "password": "password123", "name": "FakeAdmin", "role": "admin"
        })
        self.assertEqual(code, 200)
        self.assertEqual(reg["user"]["role"], "tourist")

        # 2. 一般旅客帳號不可從後台專屬端點登入 → 403
        code, _, _ = self.req("POST", "/api/admin/auth/login", {"username": "hacker01", "password": "password123"},
                              headers={"X-Forwarded-For": "10.0.0.1"})
        self.assertEqual(code, 403)

        # 3. 管理員帳號不可從前台公開端點登入 → 403
        code, _, _ = self.req("POST", "/api/auth/login", {"username": "admin", "password": "admin123"},
                              headers={"X-Forwarded-For": "10.0.0.2"})
        self.assertEqual(code, 403)

        # 4. 禁止直接存取 /admin.html → 404
        code, _, _ = self.req("GET", "/admin.html")
        self.assertEqual(code, 404)

        # 5. 設定自訂隱藏後台路徑 ADMIN_PATH → 舊 /admin 回 404，新路徑回 200
        old_path = server.config.CONFIG["security"]["admin_path"]
        try:
            server.config.CONFIG["security"]["admin_path"] = "/secret-ops-9x7k"
            self.assertEqual(self.req("GET", "/admin")[0], 404)
            self.assertEqual(self.req("GET", "/secret-ops-9x7k")[0], 200)
        finally:
            server.config.CONFIG["security"]["admin_path"] = old_path

        # 6. 同 IP / 同帳號連續 5 次登入失敗 → 第 6 次觸發 429 鎖定
        self.app.clear_login_fail("10.0.0.99", "admin")
        for _ in range(5):
            c, _, _ = self.req("POST", "/api/admin/auth/login", {"username": "admin", "password": "wrong"},
                               headers={"X-Forwarded-For": "10.0.0.99"})
            self.assertEqual(c, 401)
        c6, err6, _ = self.req("POST", "/api/admin/auth/login", {"username": "admin", "password": "admin123"},
                               headers={"X-Forwarded-For": "10.0.0.99"})
        self.assertEqual(c6, 429)
        self.assertIn("過多", err6["error"])

        # 7. 註冊防灌帳號限流（同 IP 超過 3 次 → 429）
        for i in range(3):
            rc, _, _ = self.req("POST", "/api/auth/register", {"username": f"flood_{i}", "password": "password123"},
                                headers={"X-Forwarded-For": "10.0.0.88"})
            self.assertEqual(rc, 200)
        rc4, _, _ = self.req("POST", "/api/auth/register", {"username": "flood_3", "password": "password123"},
                             headers={"X-Forwarded-For": "10.0.0.88"})
        self.assertEqual(rc4, 429)

        # 8. 匯入防 Stored XSS + 錯誤 JSON 回 400（不回 500 洩漏 Python 例外）
        self.app.clear_login_fail("10.0.0.50", "admin")
        code, adm, _ = self.req("POST", "/api/admin/auth/login", {"username": "admin", "password": "admin123"},
                                headers={"X-Forwarded-For": "10.0.0.50"})
        self.assertEqual(code, 200)
        atok = adm["token"]
        bad_code, bad_err, _ = self.req("POST", "/api/admin/import", {"format": "json", "content": "{bad json"}, token=atok)
        self.assertEqual(bad_code, 400)
        self.assertNotIn("Expecting property name", str(bad_err))

        xss_item = {
            "country": "DK", "city_zh": "哥本哈根", "city_en": "Copenhagen",
            "name_zh": "乾淨古蹟<script>alert(1)</script><img src=x onerror=alert(2)>", "name_en": "Clean Site",
            "category": "castle", "lat": 55.68, "lng": 12.57, "summary_zh": "<b>簡介</b>",
            "source_name": "Test", "source_url": "https://example.com", "license": "CC0"
        }
        ic, ires, _ = self.req("POST", "/api/admin/import", {"format": "json", "content": [xss_item]}, token=atok)
        self.assertEqual(ic, 200)
        self.assertEqual(ires["imported"], 1)
        _, found, _ = self.req("GET", "/api/places?q=Clean+Site")
        self.assertTrue(found)
        self.assertNotIn("<script>", found[0]["name_zh"])
        self.assertNotIn("<img", found[0]["name_zh"])
        self.assertEqual(found[0]["summary_zh"], "簡介")
        self.req("DELETE", f"/api/admin/places/{found[0]['id']}", token=atok)

        # 9. 安全標頭（Permissions-Policy、HSTS、隱藏 Server 版本）
        _, _, hdrs = self.req("GET", "/api/health", headers={"X-Forwarded-Proto": "https"})
        self.assertIn("Permissions-Policy", hdrs)
        self.assertIn("Strict-Transport-Security", hdrs)
        self.assertEqual(hdrs.get("Server"), "Server")


if __name__ == "__main__":
    unittest.main()
