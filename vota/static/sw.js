// Service worker de Votá Informado: la app se instala y abre rápido. El servidor reemplaza __ROOT__ y __V__.
const ROOT = "__ROOT__";
const V = "__V__";
const APP_NAME = "Votá Informado";
const VERSION = `vi-${V}`;
const SHELL = [
  `${ROOT}/`,
  `${ROOT}/static/style.css?v=${V}`,
  `${ROOT}/static/app.js?v=${V}`,
  `${ROOT}/static/install.js?v=${V}`,
  `${ROOT}/static/htmx.min.js?v=${V}`,
  `${ROOT}/static/icons/icon-192.png`,
];

self.addEventListener("install", (event) => {
  event.waitUntil((async () => {
    const cache = await caches.open(VERSION);
    await Promise.all(SHELL.map((u) => cache.add(u).catch(() => {})));
    await self.skipWaiting();
  })());
});

self.addEventListener("activate", (event) => {
  event.waitUntil((async () => {
    const keys = await caches.keys();
    await Promise.all(keys.filter((k) => k.startsWith("vi-") && k !== VERSION).map((k) => caches.delete(k)));
    await self.clients.claim();
  })());
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  const url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== location.origin || !url.pathname.startsWith(`${ROOT}/`)) return;
  if (req.mode === "navigate") {
    // Siempre lo último del servidor (rankings y liga en vivo); sin señal, la portada guardada.
    event.respondWith(fetch(req).catch(async () => (await caches.match(req)) || (await caches.match(`${ROOT}/`)) ||
      new Response("Sin conexión", { status: 503 })));
  } else if (url.pathname.startsWith(`${ROOT}/static/`)) {
    event.respondWith((async () => {
      const cache = await caches.open(VERSION);
      const hit = await cache.match(req);
      if (hit) return hit;
      const res = await fetch(req);
      if (res.ok) cache.put(req, res.clone());
      return res;
    })());
  }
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
