const CACHE = 'lumen-0.3.1';
const APP_SHELL = ['/', '/static/styles.css', '/static/app.js', '/static/lumen-mark.svg', '/static/lumen-192.png', '/static/lumen-512.png', '/manifest.webmanifest'];
self.addEventListener('install', event => event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(APP_SHELL))));
self.addEventListener('activate', event => event.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(key => key !== CACHE).map(key => caches.delete(key))))));
self.addEventListener('fetch', event => {
  const url = new URL(event.request.url);
  if (event.request.method !== 'GET' || url.pathname.startsWith('/api/') || url.pathname.startsWith('/v1/')) return;
  event.respondWith(caches.match(event.request).then(cached => cached || fetch(event.request)));
});
