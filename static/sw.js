const CACHE = 'gpt-shell-v36';
const SHELL = [
  '/',
  '/manifest.json',
  '/icon-180.png',
  '/icon-192.png',
  '/icon-512.png',
  '/media.html',
  '/media.js',
  '/media.css',
  '/device.js',
  '/shuttle.js',
  '/player.js',
  '/recorder.js',
  '/device-worker.js',
  '/pdf.js',
  '/qr.js',
];
self.addEventListener('install', (e) =>
  e.waitUntil(
    caches
      .open(CACHE)
      .then((c) => c.addAll(SHELL))
      .then(() => self.skipWaiting()),
  ),
);
self.addEventListener('activate', (e) =>
  e.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys.filter((k) => k.startsWith('gpt-shell-') && k !== CACHE).map((k) => caches.delete(k)),
        ),
      )
      .then(() => self.clients.claim()),
  ),
);
self.addEventListener('fetch', (e) => {
  const u = new URL(e.request.url);
  if (e.request.method === 'GET' && u.origin === location.origin && SHELL.includes(u.pathname))
    e.respondWith(
      caches
        .open(CACHE)
        .then((c) => c.match(u.pathname))
        .then((r) => r || fetch(e.request)),
    );
});
