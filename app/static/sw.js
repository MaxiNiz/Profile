// Service worker del perfil (Maximiliano Niz · WW): la web se instala como app y abre rápido.
// Ojo: su alcance es "/", así que deja pasar sin tocar todo lo que es de Votá Informado y Che Vecino
// (que tienen su propio service worker), las APIs, el panel y cualquier pedido que no sea GET.
const VERSION = "perfil-__V__";
const SHELL = [
  "/",
  "/offline",
  "/static/css/site.css?v=__V__",
  "/static/vendor/bootstrap/bootstrap.min.css",
  "/static/vendor/bootstrap-icons/bootstrap-icons.min.css",
  "/static/vendor/bootstrap/bootstrap.bundle.min.js",
  "/static/vendor/htmx/htmx.min.js",
  "/static/js/install.js?v=__V__",
  "/static/icons/icon-192.png",
];
const SKIP = ["/vota", "/vecino", "/api/", "/panel", "/grupo/", "/peliculas/sesion/", "/health", "/sw.js"];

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
    await Promise.all(keys.filter((k) => k.startsWith("perfil-") && k !== VERSION).map((k) => caches.delete(k)));
    await self.clients.claim();
  })());
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  if (SKIP.some((p) => url.pathname === p || url.pathname.startsWith(p))) return;

  // Archivos estáticos: del caché si están (tienen versión en la URL), y si no de la red.
  if (url.pathname.startsWith("/static/")) {
    event.respondWith((async () => {
      const hit = await caches.match(req);
      if (hit) return hit;
      const res = await fetch(req);
      if (res.ok) (await caches.open(VERSION)).put(req, res.clone());
      return res;
    })());
    return;
  }

  // Páginas: siempre de la red (datos al día); sin conexión, la última copia o la página "sin conexión".
  if (req.mode === "navigate") {
    event.respondWith((async () => {
      try {
        const res = await fetch(req);
        if (res.ok && !url.search) (await caches.open(VERSION)).put(req, res.clone());
        return res;
      } catch (e) {
        return (await caches.match(req)) || (await caches.match("/offline")) || Response.error();
      }
    })());
  }
});
