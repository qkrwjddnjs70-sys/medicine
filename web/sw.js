// 성분노트 서비스워커 — 홈 화면 앱용.
// 화면·데이터는 네트워크 우선(항상 최신 허가정보), 실패 시 마지막으로 본 사본. 이미지·아이콘은 캐시 우선.
// /api/ (리뷰 요약)·/go/ (가격 이동)는 건드리지 않는다.
const V = "sn-v12";
const SHELL = ["/", "/engine.js"];   // 데이터(json)는 처음 열 때 받은 사본이 자동 저장된다

self.addEventListener("install", e => {
  e.waitUntil(caches.open(V).then(c => c.addAll(SHELL)).catch(() => {}).then(() => self.skipWaiting()));
});
self.addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== V).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener("fetch", e => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin) return;
  if (u.pathname.startsWith("/api/") || u.pathname.startsWith("/go/")) return;
  const put = r => { if (r.ok) { const cp = r.clone(); caches.open(V).then(c => c.put(e.request, cp)); } return r; };
  if (/^\/(img|icons)\//.test(u.pathname)) {
    e.respondWith(caches.match(e.request).then(h => h || fetch(e.request).then(put)));
    return;
  }
  const nav = e.request.mode === "navigate";
  e.respondWith(fetch(e.request).then(put).catch(() =>
    caches.match(e.request, { ignoreSearch: nav }).then(h => h || (nav ? caches.match("/") : Response.error()))));
});
