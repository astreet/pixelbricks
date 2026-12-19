// Caches the app shell so the page opens instantly and shows "server unreachable" offline. Live data (scenes, frames, API)
// is never cached: a stale panel preview would be misleading. Plugin files and the list of plugin tabs are cached the
// same way as the shell, so plugin tabs still open offline.
const SHELL = "pixelbricks-shell-v39";
const FILES = ["/", "/index.html", "/styles.css", "/app.js", "/wasmview.js", "/manifest.webmanifest",
  "/icons/icon-192.png", "/icons/icon-512.png", "/icons/icon-maskable-512.png"];
const cacheable = (path) => FILES.includes(path) || path === "/api/tabs" || path.startsWith("/plugins/");

self.addEventListener("install", (e) => { e.waitUntil(caches.open(SHELL).then((c) => c.addAll(FILES))); self.skipWaiting(); });
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== SHELL).map((k) => caches.delete(k)))));
  self.clients.claim();
});
self.addEventListener("fetch", (e) => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || !cacheable(u.pathname)) return;
  // Network first (so edits show up), cache as the offline fallback.
  e.respondWith(fetch(e.request).then((r) => {
    if (r.ok) { const copy = r.clone(); caches.open(SHELL).then((c) => c.put(e.request, copy)); }
    return r;
  }).catch(() => caches.match(e.request)));
});
