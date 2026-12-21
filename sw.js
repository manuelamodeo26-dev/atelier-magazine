const CACHE = 'atelier-v34';
const CORE = ['./', './index.html', './account.html', './article.html', './community.html', './atelier-hub.html', './ghost.html', './settings.html', './style.css', './ui.css', './ui.js', './community.css', './atelier-hub.css', './ghost.css', './settings.css', './editorial-policy.js', './app.js', './account.js', './article-page.js', './community.js', './atelier-hub.js', './ghost.js', './settings.js', './supabase-config.js', './data/articles.json', './manifest.webmanifest', './favicon.svg'];

self.addEventListener('install', event => {
  event.waitUntil(
    caches.open(CACHE)
      .then(cache => cache.addAll(CORE))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys()
      .then(keys => Promise.all(keys.filter(key => key.startsWith('atelier-') && key !== CACHE).map(key => caches.delete(key))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', event => {
  const request = event.request;
  if (request.method !== 'GET') return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  const cacheKey = new URL(url);
  cacheKey.search = '';
  const isArchive = url.pathname.endsWith('/data/articles.json');
  const isPageAsset = ['document', 'script', 'style'].includes(request.destination);

  if (isArchive || isPageAsset) {
    event.respondWith(
      fetch(request)
        .then(response => {
          if (response && response.ok) {
            const copy = response.clone();
            event.waitUntil(caches.open(CACHE).then(cache => cache.put(cacheKey.href, copy)).catch(() => {}));
          }
          return response;
        })
        .catch(async () => {
          const cache = await caches.open(CACHE);
          const cached = await cache.match(cacheKey.href);
          if (cached) return cached;
          if (request.mode === 'navigate') {
            const home = await cache.match('./index.html');
            if (home) return home;
          }
          return new Response('Contenuto non disponibile offline.', {
            status: 503,
            headers: { 'Content-Type': 'text/plain; charset=utf-8' }
          });
        })
    );
    return;
  }

  event.respondWith(caches.open(CACHE).then(cache => cache.match(cacheKey.href)).then(cached => cached || fetch(request)));
});
