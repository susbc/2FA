import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { runInNewContext } from 'node:vm'

const template = readFileSync(new URL('../src/sw.js', import.meta.url), 'utf8')
const scope = 'https://pages.example.test/2FA/'
const other = 'https://pages.example.test/another-site/'
const prefix = path => 'twofa:' + encodeURIComponent(path) + ':'
const cacheName = prefix(scope) + 'new'
const oldCache = prefix(scope) + 'old'
const otherCache = prefix(other) + 'old'
const files = { 'index.html': 'home', 'app-123.js': 'script', 'style-abc.css': 'style' }
const hashes = Object.fromEntries(Object.entries(files).map(([path, data]) =>
  [path, createHash('sha256').update(data).digest('hex')]))

// Evaluate the real worker with an isolated cache, a synthetic published release
// and a network stub. Browser navigation and UI behaviour are covered in e2e.
function worker() {
  const stores = new Map([[oldCache, new Map()], [otherCache, new Map()]])
  const network = { ...files }
  const calls = []
  const handlers = {}
  const state = { claimed: false, skipWaiting: false, full: false }
  const self = {
    registration: { scope },
    clients: { async claim() { state.claimed = true } },
    async skipWaiting() { state.skipWaiting = true },
    addEventListener(type, fn) { handlers[type] = fn },
  }
  const caches = {
    async keys() { return [...stores.keys()] },
    async delete(name) { return stores.delete(name) },
    async open(name) {
      if (!stores.has(name)) stores.set(name, new Map())
      const records = stores.get(name)
      return {
        async match(url) { return records.get(url)?.clone() },
        async put(url, response) {
          if (state.full && records.size === 1) throw new Error('quota')
          records.set(url, response.clone())
        },
      }
    },
  }
  async function fetch(url, options) {
    assert.equal(options.credentials, 'omit')
    assert.equal(options.cache, 'no-store')
    assert.ok(url.startsWith(scope))
    calls.push(url)
    const value = network[url.slice(scope.length)]
    if (value === undefined) throw new Error('offline')
    return new Response(value)
  }
  const code = template.replace('__ASSET_DIGESTS__', JSON.stringify(hashes))
    .replace('__CACHE_VERSION__', 'new')
  runInNewContext(code, { self, caches, fetch, crypto, URL })

  function dispatch(type, fields = {}) {
    let result
    const capture = promise => { result = promise }
    handlers[type]({ waitUntil: capture, respondWith: capture, ...fields })
    return result
  }
  function request(url, method = 'GET') {
    return dispatch('fetch', { request: { method, url } })
  }
  return { state, stores, network, calls, dispatch, request }
}

test('partial deployments and quota failures never replace a working cache', async () => {
  const { state, stores, network, dispatch } = worker()
  network['app-123.js'] = 'different release'
  await assert.rejects(dispatch('install'), /did not match/)
  assert.ok(stores.has(oldCache) && !stores.has(cacheName))
  network['app-123.js'] = files['app-123.js']
  state.full = true
  await assert.rejects(dispatch('install'), /quota/)
  assert.ok(stores.has(oldCache) && !stores.has(cacheName))
  assert.ok(stores.has(otherCache))
  assert.equal(state.skipWaiting, false)
})

test('installation waits for in-scope approval and activation only purges this site', async () => {
  const { state, stores, dispatch } = worker()
  await dispatch('install')
  assert.equal(state.skipWaiting, false)
  assert.ok(stores.has(oldCache))
  const data = { type: 'SKIP_WAITING' }
  await dispatch('message', { data, source: { url: other } })
  assert.equal(state.skipWaiting, false)
  await dispatch('message', { data, source: { url: scope + 'index.html' } })
  assert.equal(state.skipWaiting, true)
  await dispatch('activate')
  assert.equal(state.claimed, true)
  assert.ok(!stores.has(oldCache) && stores.has(cacheName) && stores.has(otherCache))
})

test('never intercept or cache non-static requests, credentials, writes or other sites', async () => {
  const { calls, stores, dispatch, request } = worker()
  await dispatch('install')
  assert.deepEqual(calls, Object.keys(files).map(path => scope + path))
  for (const url of [other + 'index.html', scope + 'account', scope + 'app-123.js?query',
    'https://external.example.test/2FA/index.html']) {
    assert.equal(request(url), undefined)
  }
  assert.equal(request(scope + 'app-123.js', 'POST'), undefined)
  assert.equal(calls.length, Object.keys(files).length)
  assert.equal(stores.get(cacheName).size, Object.keys(files).length)
})

test('a damaged cached entry is never served, even offline or during a newer rollout', async () => {
  const { stores, network, dispatch, request, calls } = worker()
  await dispatch('install')
  const cache = stores.get(cacheName)
  const url = scope + 'app-123.js'
  cache.set(url, new Response('corrupt'))
  delete network['app-123.js']
  await assert.rejects(request(url), /offline/)
  network['app-123.js'] = 'incompatible release'
  await assert.rejects(request(url), /did not match/)
  network['app-123.js'] = files['app-123.js']
  assert.equal(await (await request(url)).text(), 'script')
  const saved = calls.length
  assert.equal(await (await request(url)).text(), 'script')
  assert.equal(calls.length, saved)
})
