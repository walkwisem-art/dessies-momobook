// Lightweight Service Worker for Dessie's MoMoBook
const CACHE_NAME = "dessies-momobook-static-v1";

// Core local static assets to pre-cache on install
const STATIC_ASSETS = [
  "/static/style.css",
  "/static/manifest.json",
  "/static/icons/icon-192x192.png",
  "/static/icons/icon-512x512.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(STATIC_ASSETS))
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  // Remove old versions of the static cache
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(
        keys
          .filter((key) => key !== CACHE_NAME)
          .map((oldKey) => caches.delete(oldKey))
      )
    )
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") {
    return;
  }

  const url = new URL(request.url);
  const isLocalStatic =
    url.origin === self.location.origin && url.pathname.startsWith("/static/");
  const isBootstrapCdn = url.hostname === "cdn.jsdelivr.net";

  // Cache-first for static assets (CSS, JS, icons, manifest)
  if (isLocalStatic || isBootstrapCdn) {
    event.respondWith(
      caches.match(request).then((cachedResponse) => {
        if (cachedResponse) {
          return cachedResponse;
        }
        return fetch(request).then((networkResponse) => {
          if (networkResponse && networkResponse.ok) {
            const responseCopy = networkResponse.clone();
            caches.open(CACHE_NAME).then((cache) => {
              cache.put(request, responseCopy);
            });
          }
          return networkResponse;
        });
      })
    );
  }
});
