const CACHE_NAME = "factory-memory-pwa-v4";
const PRECACHE = [
  "/operator",
  "/static/css/corporate.css",
  "/static/js/api.js",
  "/static/js/tour.js",
  "/static/js/voice.js",
  "/static/js/operator.js",
  "/static/assets/pwa-icon.svg",
  "/static/assets/icons3d/boiler_3d.svg",
  "/static/assets/icons3d/chiller_3d.svg",
  "/static/assets/icons3d/dty_3d.svg",
  "/static/assets/icons3d/plc_guard_3d.svg",
  "/static/assets/icons3d/voice_3d.svg"
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(PRECACHE)).catch(() => {})
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    )
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (url.pathname.startsWith("/api/")) return;
  event.respondWith(
    fetch(event.request).catch(() => caches.match(event.request))
  );
});
