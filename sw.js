// Работа без интернета: всё, что приложение загрузило один раз, берётся из кэша.
// При открытии с интернетом кэш тихо обновляется (новая версия появится со следующего запуска).
const CACHE = 'polski-abc-v2';
const CORE = ['./', './index.html', './manifest.json', './icon-192.png', './icon-512.png', './apple-touch-icon.png'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(CORE)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', e => {
  e.waitUntil(
    caches.keys()
      .then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', e => {
  if (e.request.method !== 'GET') return;
  const own = new URL(e.request.url).origin === self.location.origin;
  if (own) {
    // Файлы приложения: сначала свежая версия из сети, без интернета — из кэша
    e.respondWith(caches.open(CACHE).then(cache =>
      fetch(e.request, { cache: 'no-cache' }).then(res => {
        if (res && res.ok) cache.put(e.request, res.clone());
        return res;
      }).catch(() => cache.match(e.request, { ignoreSearch: true }))
    ));
    return;
  }
  // Шрифты: из кэша, а в фоне обновляем
  e.respondWith(caches.open(CACHE).then(async cache => {
    const hit = await cache.match(e.request, { ignoreSearch: true });
    const net = fetch(e.request).then(res => {
      if (res && (res.ok || res.type === 'opaque')) cache.put(e.request, res.clone());
      return res;
    }).catch(() => hit);
    return hit || net;
  }));
});
