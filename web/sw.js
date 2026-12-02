/* UFC Fight Predictor service worker.
   App shell: cache-first (bump VERSION when index.html changes).
   data/*.json: network-first, falling back to the last saved copy when offline. */
const VERSION = "ufc-v1.1.0";
const SHELL = ["./", "index.html", "manifest.webmanifest", "icons/icon.svg", "icons/icon-192.png", "icons/icon-512.png"];

self.addEventListener("install", e => {
  e.waitUntil(caches.open(VERSION).then(c => c.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k !== VERSION && k !== "ufc-data").map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener("fetch", e => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin) return;
  if (url.pathname.includes("/data/")) {
    const key = url.origin + url.pathname;            // ignore ?t= cache-busters
    e.respondWith(
      fetch(e.request).then(r => {
        if (r.ok) { const copy = r.clone(); caches.open("ufc-data").then(c => c.put(key, copy)); }
        return r;
      }).catch(() => caches.open("ufc-data").then(c => c.match(key)).then(r => r || Response.error()))
    );
    return;
  }
  e.respondWith(
    caches.match(e.request, {ignoreSearch: true}).then(hit => hit || fetch(e.request).then(r => {
      if (r.ok && url.pathname.match(/\.(html|js|css|png|svg|webmanifest)$|\/$/)) {
        const copy = r.clone(); caches.open(VERSION).then(c => c.put(e.request, copy));
      }
      return r;
    }).catch(() => caches.match("index.html")))
  );
});
