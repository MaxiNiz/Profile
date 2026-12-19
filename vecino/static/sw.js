// Service worker de Che, Vecino. El servidor reemplaza __ROOT__ por el prefijo de la app ("/vecino" o "").
const ROOT = "__ROOT__";
const V = "__V__";
const APP_NAME = "Che, Vecino";
const VERSION = `cv-${V}`;
const SHELL = [
  `${ROOT}/`,
  `${ROOT}/reportar`,
  `${ROOT}/offline`,
  `${ROOT}/static/css/app.css?v=${V}`,
  `${ROOT}/static/js/app.js?v=${V}`,
  `${ROOT}/static/js/queue.js?v=${V}`,
  `${ROOT}/static/js/map.js?v=${V}`,
  `${ROOT}/static/js/report.js?v=${V}`,
  `${ROOT}/static/js/mini-map.js?v=${V}`,
  `${ROOT}/static/js/zone.js?v=${V}`,
  `${ROOT}/static/js/geosearch.js?v=${V}`,
  `${ROOT}/static/js/install.js?v=${V}`,
  `${ROOT}/mapa`,
  `${ROOT}/static/vendor/htmx.min.js?v=${V}`,
  `${ROOT}/static/vendor/leaflet/leaflet.js?v=${V}`,
  `${ROOT}/static/vendor/leaflet/leaflet.css?v=${V}`,
  `${ROOT}/static/fonts/overpass-400Regular.woff2`,
  `${ROOT}/static/fonts/overpass-800ExtraBold.woff2`,
  `${ROOT}/static/fonts/overpass-900Black.woff2`,
  `${ROOT}/static/icons/icon-192.png`,
];

importScripts(`${ROOT}/static/js/queue.js?v=${V}`);

self.addEventListener("install", (event) => {
  event.waitUntil((async () => {
    const cache = await caches.open(VERSION);
    // Uno por uno: si falla un archivo no se cae toda la instalación.
    await Promise.all(SHELL.map((url) => cache.add(url).catch(() => {})));
    await self.skipWaiting();
  })());
});

self.addEventListener("activate", (event) => {
  event.waitUntil((async () => {
    const keys = await caches.keys();
    await Promise.all(keys.filter((k) => k.startsWith("cv-") && k !== VERSION).map((k) => caches.delete(k)));
    await self.clients.claim();
  })());
});

async function networkFirst(request, fallbackUrl) {
  const cache = await caches.open(VERSION);
  try {
    const res = await fetch(request);
    if (res.ok) cache.put(request, res.clone());
    return res;
  } catch {
    return (await cache.match(request, { ignoreSearch: true })) ||
      (fallbackUrl ? await cache.match(fallbackUrl) : undefined) ||
      new Response("Sin conexión", { status: 503 });
  }
}

async function cacheFirst(request) {
  const cache = await caches.open(VERSION);
  const hit = await cache.match(request);
  if (hit) return hit;
  const res = await fetch(request);
  if (res.ok) cache.put(request, res.clone());
  return res;
}

self.addEventListener("fetch", (event) => {
  const req = event.request;
  const url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== location.origin || !url.pathname.startsWith(`${ROOT}/`)) return;
  if (url.pathname.startsWith(`${ROOT}/admin`)) return; // el panel nunca se guarda en caché

  if (req.mode === "navigate") {
    event.respondWith(networkFirst(req, `${ROOT}/offline`));
  } else if (url.pathname.startsWith(`${ROOT}/static/`) || url.pathname.startsWith(`${ROOT}/foto/`)) {
    event.respondWith(cacheFirst(req));
  } else if (url.pathname.startsWith(`${ROOT}/api/reportes`)) {
    event.respondWith(networkFirst(req)); // sin señal: el mapa muestra lo último que se vio
  }
});

// Background Sync (Android/Chrome): envía la cola apenas vuelve la conexión, aunque la app esté cerrada.
self.addEventListener("sync", (event) => {
  if (event.tag !== "cv-cola") return;
  event.waitUntil((async () => {
    const { sent } = await self.cvQueue.flush();
    if (sent) {
      const clients = await self.clients.matchAll({ type: "window" });
      clients.forEach((c) => c.postMessage({ type: "queue-flushed", sent }));
    }
  })());
});

// ---------------------------------------------------------------- Avisos push
self.addEventListener("push", (event) => {
  let d = {};
  try { d = event.data ? event.data.json() : {}; } catch (e) { d = { body: event.data ? event.data.text() : "" }; }
  event.waitUntil(self.registration.showNotification(d.title || APP_NAME, {
    body: d.body || "",
    icon: `${ROOT}/static/icons/icon-192.png`,
    badge: `${ROOT}/static/icons/badge-96.png`,
    tag: d.tag || undefined,
    renotify: Boolean(d.tag),
    data: { url: d.url || `${ROOT}/` },
  }));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = new URL(event.notification.data && event.notification.data.url || `${ROOT}/`, self.location.origin).href;
  event.waitUntil((async () => {
    const wins = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    for (const w of wins) {
      if (w.url.startsWith(self.location.origin + ROOT + "/") && "focus" in w) {
        if ("navigate" in w) { try { await w.navigate(url); } catch (e) {} }
        return w.focus();
      }
    }
    return self.clients.openWindow(url);
  })());
});
