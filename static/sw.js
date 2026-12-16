/* Service Worker v2：App Shell 採「網路優先、斷網退回快取」，確保更新畫面立即生效且離線仍可開啟 */
const VERSION = "nhg-v6";
const PRIVATE_API_PREFIXES = ["/api/admin", "/api/me", "/api/favorites", "/api/itineraries", "/api/auth", "/api/bootstrap"];
const SHELL = ["/", "/index.html", "/css/app.css", "/js/i18n.js", "/js/api.js", "/js/app.js", "/icon.svg",
  "/manifest.webmanifest", "/vendor/leaflet/leaflet.js", "/vendor/leaflet/leaflet.css"];

self.addEventListener("install", e => {
  e.waitUntil(caches.open(VERSION).then(c => c.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k !== VERSION && k !== "nhg-api" && k !== "nhg-tiles").map(k => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener("fetch", e => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET") return;
  // 地圖圖磚：快取優先（看過的區域離線可用）
  if (url.hostname.endsWith("tile.openstreetmap.org")) {
    e.respondWith(caches.open("nhg-tiles").then(async c => {
      const hit = await c.match(e.request);
      if (hit) return hit;
      try { const r = await fetch(e.request); if (r.ok || r.type === "opaque") c.put(e.request, r.clone()); return r; }
      catch (err) { return new Response("", { status: 504 }); }
    }));
    return;
  }
  if (url.origin !== location.origin) return;
  if (url.pathname.startsWith("/api/")) {
    if (PRIVATE_API_PREFIXES.some(p => url.pathname.startsWith(p))) return;
    e.respondWith(fetch(e.request).then(r => {
      if (r.ok) { const cp = r.clone(); caches.open("nhg-api").then(c => c.put(e.request, cp)); }
      return r;
    }).catch(() => caches.open("nhg-api").then(c => c.match(e.request)).then(r => r || Promise.reject(new TypeError("offline")))));
    return;
  }
  // 靜態資源：網路優先，更新後重整立即套用最新版；斷網才讀快取
  e.respondWith(fetch(e.request).then(r => {
    if (r.ok) { const cp = r.clone(); caches.open(VERSION).then(c => c.put(e.request, cp)); }
    return r;
  }).catch(() => caches.match(e.request)));
});
