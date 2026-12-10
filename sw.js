// Работа без интернета: всё, что приложение загрузило один раз, берётся из кэша.
// При открытии с интернетом кэш тихо обновляется (новая версия появится со следующего запуска).
const CACHE = 'polski-abc-v16';
const CORE = ['./', './index.html', './manifest.json', './icon-192.png', './icon-512.png', './apple-touch-icon.png'];

self.addEventListener('install', e => {
  e.waitUntil((async () => {
    const c = await caches.open(CACHE);
    await c.addAll(CORE);
    // Все записи голоса сразу, чтобы приложение говорило и без интернета
    try {
      const res = await fetch('./audio/index.json', { cache: 'no-cache' });
      await c.put('./audio/index.json', res.clone());
      const files = [...new Set(Object.values(await res.json()))];
      const old = await caches.keys();
      for (const f of files) {
        const url = './audio/' + f;
        let hit = null;
        for (const k of old) { hit = await (await caches.open(k)).match(url); if (hit) break; }
        if (hit) await c.put(url, hit); else await c.add(url);
      }
    } catch (err) {}
    await self.skipWaiting();
  })());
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
  const url = new URL(e.request.url);
  const own = url.origin === self.location.origin;
  if (own && url.pathname.endsWith('.mp3')) {
    // Записи голоса не меняются (имя файла = отпечаток текста): сразу из кэша
    e.respondWith(caches.open(CACHE).then(async cache =>
      (await cache.match(e.request)) || fetch(e.request).then(res => {
        if (res && res.ok) cache.put(e.request, res.clone());
        return res;
      })
    ));
    return;
  }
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
