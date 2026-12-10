// Lets the app open with no signal (a hospital basement, a dead zone): the page and its files
// come from this cache when the network fails. Entries logged offline wait in the app's own
// queue and are sent later. API responses are never cached here.
const CACHE = 'nursery-v1'

self.addEventListener('install', () => self.skipWaiting())

self.addEventListener('activate', (event) => {
	event.waitUntil(
		caches
			.keys()
			.then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
			.then(() => self.clients.claim()),
	)
})

self.addEventListener('fetch', (event) => {
	const request = event.request
	const url = new URL(request.url)
	if (request.method !== 'GET' || url.origin !== self.location.origin || url.pathname.startsWith('/api/')) {
		return
	}

	if (request.mode === 'navigate') {
		// The page: network first so an update shows at once; the cached copy only when offline
		event.respondWith(
			fetch(request)
				.then((response) => {
					if (response.ok) {
						const copy = response.clone()
						caches.open(CACHE).then((cache) => cache.put('/', copy))
					}
					return response
				})
				.catch(() => caches.match('/')),
		)
		return
	}

	if (url.pathname.startsWith('/assets/')) {
		// Built files have a hash in the name and never change: cache first
		event.respondWith(
			caches.match(request).then(
				(hit) =>
					hit ||
					fetch(request).then((response) => {
						if (response.ok) {
							const copy = response.clone()
							caches.open(CACHE).then((cache) => cache.put(request, copy))
						}
						return response
					}),
			),
		)
		return
	}

	// Icons and the manifest: the network, falling back to whatever copy is cached
	event.respondWith(
		fetch(request)
			.then((response) => {
				if (response.ok) {
					const copy = response.clone()
					caches.open(CACHE).then((cache) => cache.put(request, copy))
				}
				return response
			})
			.catch(() => caches.match(request)),
	)
})
