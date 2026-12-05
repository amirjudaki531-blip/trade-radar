/* Trade Radar service worker: app shell cache-first, data network-first. */
const VERSION = "tr-__BUILD__";
const SHELL = [
  "./", "index.html", "styles.css", "app.js", "util.js", "chart.js", "manifest.webmanifest",
  "vendor/lightweight-charts.standalone.production.js",
  "fonts/vazirmatn-arabic-400-normal.woff2", "fonts/vazirmatn-arabic-500-normal.woff2",
  "fonts/vazirmatn-arabic-700-normal.woff2", "fonts/vazirmatn-arabic-800-normal.woff2",
  "fonts/vazirmatn-latin-400-normal.woff2", "fonts/vazirmatn-latin-500-normal.woff2",
  "fonts/vazirmatn-latin-700-normal.woff2", "fonts/vazirmatn-latin-800-normal.woff2",
  "icons/icon-192.png", "icons/apple-touch-icon.png", "icons/favicon.png",
];
const DATA_CACHE = "tr-data";

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(VERSION).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(
    keys.filter((k) => k !== VERSION && k !== DATA_CACHE).map((k) => caches.delete(k))
  )).then(() => self.clients.claim()));
});

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin) return;
  if (url.pathname.includes("/data/")) {
    // network first, fall back to last cached copy (ignore cache-busting query)
    e.respondWith((async () => {
      const key = url.origin + url.pathname;
      try {
        const res = await fetch(e.request, { cache: "no-store" });
        if (res.ok) (await caches.open(DATA_CACHE)).put(key, res.clone());
        return res;
      } catch (err) {
        const hit = await (await caches.open(DATA_CACHE)).match(key);
        if (hit) { const h = new Headers(hit.headers); h.set("x-from-cache", "1");
          return new Response(await hit.blob(), { status: 200, headers: h }); }
        throw err;
      }
    })());
    return;
  }
  e.respondWith((async () => {
    const cached = await caches.match(e.request, { ignoreSearch: true });
    const net = fetch(e.request).then(async (res) => {
      if (res.ok) (await caches.open(VERSION)).put(e.request, res.clone());
      return res;
    }).catch(() => cached);
    return cached || net;
  })());
});
