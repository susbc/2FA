// build.mjs replaces the digest map and version for each release.
const digests = __ASSET_DIGESTS__
const scope = self.registration.scope
const prefix = 'twofa:' + encodeURIComponent(scope) + ':'
const cacheName = prefix + '__CACHE_VERSION__'
const files = new Map(Object.entries(digests).map(([path, digest]) => [new URL(path, scope).href, digest]))
const index = new URL('index.html', scope).href

async function matches(response, digest) {
  if (!response || response.status !== 200 || response.redirected) return false
  const data = await response.clone().arrayBuffer()
  const bytes = new Uint8Array(await crypto.subtle.digest('SHA-256', data))
  return Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('') === digest
}

async function download(url, digest) {
  const response = await fetch(url, {
    cache: 'no-store', credentials: 'omit', mode: 'same-origin', redirect: 'error',
  })
  if (!await matches(response, digest)) throw new Error('Offline file did not match this release')
  return response
}

async function install() {
  // Verify the complete release before writing. A rolling deployment or captive
  // portal must not replace a working offline version with a mixed snapshot.
  const responses = await Promise.all(Array.from(files, async ([url, digest]) =>
    [url, await download(url, digest)]))
  const cache = await caches.open(cacheName)
  try {
    await Promise.all(responses.map(([url, response]) => cache.put(url, response)))
  } catch (error) {
    await caches.delete(cacheName)
    throw error
  }
}

self.addEventListener('install', event => event.waitUntil(install()))

// Existing tabs decide when to lock their vaults and switch to the new version.
self.addEventListener('message', event => {
  if (event.data?.type === 'SKIP_WAITING' && event.source?.url?.startsWith(scope)) {
    event.waitUntil(self.skipWaiting())
  }
})

self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    const old = (await caches.keys()).filter(name => name.startsWith(prefix) && name !== cacheName)
    await Promise.all(old.map(name => caches.delete(name)))
    await self.clients.claim()
  })())
})

async function serve(url) {
  const cache = await caches.open(cacheName)
  const digest = files.get(url)
  const cached = await cache.match(url)
  if (await matches(cached, digest)) return cached
  // Recover an evicted entry only if it still belongs to this release.
  const response = await download(url, digest)
  await cache.put(url, response.clone())
  return response
}

self.addEventListener('fetch', event => {
  if (event.request.method !== 'GET') return
  const url = new URL(event.request.url)
  if (event.request.mode === 'navigate') url.search = ''
  const key = url.href === scope ? index : url.href
  if (files.has(key)) event.respondWith(serve(key))
})
