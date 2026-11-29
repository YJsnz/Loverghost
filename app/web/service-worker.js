const CACHE_NAME = "loverghost-shell-v13";
const SHELL_ASSETS = [
  "/",
  "/manifest.webmanifest",
  "/static/app.css",
  "/static/app.js",
  "/static/loverghost-logo.png",
  "/static/loverghost-icon-192.png",
  "/static/loverghost-icon-512.png",
  "/static/mark.svg",
];
const STATIC_ASSETS = new Set(SHELL_ASSETS);

self.addEventListener("install", (event) => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE_NAME);
    await cache.addAll(SHELL_ASSETS);
    await self.skipWaiting();
  })());
});

self.addEventListener("activate", (event) => {
  event.waitUntil((async () => {
    const names = await caches.keys();
    await Promise.all(names.filter((name) => name.startsWith("loverghost-shell-") && name !== CACHE_NAME)
      .map((name) => caches.delete(name)));
    await self.clients.claim();
  })());
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== self.location.origin) return;

  // Session, API, health and readiness responses always go to the server and are never cached.
  if (url.pathname.startsWith("/v1/") || url.pathname === "/healthz" || url.pathname === "/readyz") return;

  const isHome = request.mode === "navigate" && url.pathname === "/" && !url.search;
  const cacheKey = `${url.pathname}${url.search}`;
  if (!isHome && !STATIC_ASSETS.has(cacheKey)) return;

  if (isHome) {
    event.respondWith((async () => {
      const cache = await caches.open(CACHE_NAME);
      try {
        const response = await fetch(request);
        if (response.ok && response.headers.get("content-type")?.includes("text/html")) {
          await cache.put("/", response.clone());
        }
        return response;
      } catch {
        const cached = await cache.match("/");
        if (cached) return cached;
        return new Response("LoverGhost 管理页面暂不可用，请恢复网络后重试。", {
          status: 503,
          headers: { "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "no-store" },
        });
      }
    })());
    return;
  }

  event.respondWith((async () => {
    const cache = await caches.open(CACHE_NAME);
    const cached = await cache.match(cacheKey);
    if (cached) return cached;
    return fetch(request);
  })());
});
