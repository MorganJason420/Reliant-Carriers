// Lets the app open without a signal. It only keeps the app's own files, never anything from Django.
const CACHE = 'reliant-app';
const SLOW = 5000; // milliseconds before the kept page is used

const filesIn = (page) => [...new Set(page.match(/\/static\/(js|css)\/[^"']+/g) || [])];

// Keeps the newest page with its scripts and styles, and drops the ones from older versions
async function keep(response) {
    const page = await response.clone().text();
    if (!page.includes('id="root"')) return; // not the app, for example an error page
    const cache = await caches.open(CACHE);
    const files = filesIn(page);
    const kept = (await cache.keys()).map((request) => new URL(request.url).pathname);
    await cache.addAll(files.filter((file) => !kept.includes(file)));
    await cache.put('/', response.clone());
    await Promise.all(kept.filter((file) => /^\/static\/(js|css)\//.test(file) && !files.includes(file)).map((file) => cache.delete(file)));
}

self.addEventListener('install', (event) => {
    event.waitUntil(fetch('/').then(keep).then(() => self.skipWaiting()));
});
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()));

async function openPage(event) {
    const fresh = fetch(event.request);
    event.waitUntil(fresh.then((response) => (response.ok ? keep(response.clone()) : null)).catch(() => {}));
    const late = new Promise((resolve) => { setTimeout(resolve, SLOW); });
    const response = await Promise.race([fresh, late]).catch(() => null);
    return response || (await caches.match('/')) || fresh;
}

async function openFont(request) {
    const cache = await caches.open(CACHE);
    const kept = await cache.match(request);
    if (kept) return kept;
    const response = await fetch(request);
    if (response.ok) await cache.put(request, response.clone());
    return response;
}

self.addEventListener('fetch', (event) => {
    const { request } = event;
    const url = new URL(request.url);
    if (request.method !== 'GET' || url.origin !== self.location.origin) return;
    if (request.mode === 'navigate') event.respondWith(openPage(event));
    // The browser asks for a font only when a page needs its letters, so each one is kept the first time
    else if (/^\/static\/media\/barlow-[^/]+\.woff2$/.test(url.pathname)) event.respondWith(openFont(request));
    else if (/^\/static\/(js|css)\//.test(url.pathname)) event.respondWith(caches.match(request).then((kept) => kept || fetch(request)));
});
