// Minimal network-only Service Worker to enable native PWA Install prompt (beforeinstallprompt)
// without ever caching nba_live_data.js or serving stale stats.
self.addEventListener('install', () => {
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(self.clients.claim());
});
