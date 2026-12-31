// Caches only the app itself (so it opens fast and offline). Never caches Drive data,
// recordings or anything from Google or OpenAI.
const V = "rangnge-v2.1.0";
const SHELL = ["./", "index.html", "config.js", "css/app.css", "js/app.js", "js/ui.js", "js/i18n.js", "js/transcript.js",
  "js/drive.js", "js/demo.js", "js/byok.js", "js/docx.js", "js/session.js", "privacy.html", "manifest.webmanifest", "icons/icon-192.png",
  "fonts/AveriaLibre-Regular.ttf", "fonts/AveriaLibre-Bold.ttf", "fonts/NunitoSans-Variable.ttf"];
self.addEventListener("install", (e) => e.waitUntil(caches.open(V).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting())));
self.addEventListener("activate", (e) => e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== V).map((k) => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener("fetch", (e) => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin) return;     // Google, OpenAI: straight to the network
  e.respondWith(fetch(e.request).then((r) => {
    if (r.ok && !r.redirected) { const copy = r.clone(); e.waitUntil(caches.open(V).then((c) => c.put(u.origin + u.pathname, copy))); }   // never keep an error page
    return r;
  }).catch(async () => (await caches.match(e.request, { ignoreSearch: true })) || (e.request.mode === "navigate" ? caches.match("index.html") : Response.error())));
});
