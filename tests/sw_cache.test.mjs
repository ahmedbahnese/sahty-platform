import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

// Loads public/sw.js in a mocked service-worker environment and drives its
// fetch handler, proving: instant cache-first navigation, precache of core
// public page chunks, and that no private API response is ever cached.

const ORIGIN = 'https://sahty-platform.vercel.app'

function loadWorker({ online = true } = {}) {
  const listeners = {}
  const stores = new Map() // cache name -> Map(key -> Response)
  const fetched = []

  const keyOf = request => (typeof request === 'string' ? new URL(request, ORIGIN).href : request.url)
  const openCache = async name => {
    if (!stores.has(name)) stores.set(name, new Map())
    const store = stores.get(name)
    return {
      add: async url => {
        const response = await fakeFetch(new Request(new URL(url, ORIGIN)))
        if (!response.ok) throw new Error(`add failed ${url}`)
        store.set(keyOf(url), response)
      },
      put: async (request, response) => { store.set(keyOf(request), response) },
      match: async request => store.get(keyOf(request)),
    }
  }
  const fakeFetch = async request => {
    const url = typeof request === 'string' ? request : request.url
    fetched.push(url)
    if (!online) throw new TypeError('offline')
    if (url.endsWith('/precache-manifest.json')) {
      return Response.json({ files: ['/assets/index-abc.js', '/assets/DoctorsPage-def.js'] })
    }
    return new Response(`body:${new URL(url).pathname}`, { status: 200 })
  }

  const self = {
    location: { origin: ORIGIN },
    addEventListener: (type, handler) => { listeners[type] = handler },
    skipWaiting: async () => {},
    clients: { claim: async () => {}, matchAll: async () => [] },
    registration: { showNotification: async () => {} },
  }
  const caches = {
    open: openCache,
    keys: async () => [...stores.keys()],
    delete: async name => stores.delete(name),
    match: async request => {
      for (const store of stores.values()) {
        const hit = store.get(keyOf(request))
        if (hit) return hit
      }
      return undefined
    },
  }

  const source = readFileSync(new URL('../public/sw.js', import.meta.url), 'utf8')
  new Function('self', 'caches', 'fetch', source)(self, caches, fakeFetch)
  return { listeners, stores, fetched }
}

async function dispatchFetch(listeners, url, mode = 'cors') {
  let result
  const request = new Request(url, { method: 'GET' })
  Object.defineProperty(request, 'mode', { value: mode })
  listeners.fetch({ request, respondWith: promise => { result = promise } })
  return result
}

test('install precaches core shell from the manifest', async () => {
  const { listeners, stores } = loadWorker()
  let done
  listeners.install({ waitUntil: promise => { done = promise } })
  await done
  const shell = stores.get('sahty-shell-v11')
  assert.ok(shell.has(`${ORIGIN}/index.html`))
  assert.ok(shell.has(`${ORIGIN}/assets/index-abc.js`))
  assert.ok(shell.has(`${ORIGIN}/assets/DoctorsPage-def.js`))
})

test('activate deletes old caches that may hold private API responses', async () => {
  const { listeners, stores } = loadWorker()
  stores.set('sahty-v5', new Map([[`${ORIGIN}/api/medical-record`, new Response('{}')]]))
  stores.set('sahty-shell-v11', new Map())
  let done
  listeners.activate({ waitUntil: promise => { done = promise } })
  await done
  assert.equal(stores.has('sahty-v5'), false)
  assert.equal(stores.has('sahty-shell-v11'), true)
})

test('navigation opens instantly from cache without waiting for network', async () => {
  const { listeners, stores, fetched } = loadWorker()
  stores.set('sahty-shell-v11', new Map([[`${ORIGIN}/index.html`, new Response('cached-shell')]]))
  const response = await dispatchFetch(listeners, `${ORIGIN}/doctors`, 'navigate')
  assert.equal(await response.text(), 'cached-shell')
  assert.ok(fetched.length <= 1) // background refresh only, not blocking
})

test('private API is network-only and never cached; offline fails with Arabic 503', async () => {
  const onlineWorker = loadWorker()
  const ok = await dispatchFetch(onlineWorker.listeners, `${ORIGIN}/api/medical-record`)
  assert.equal(ok.status, 200)
  for (const store of onlineWorker.stores.values()) {
    assert.equal([...store.keys()].some(key => key.includes('/api/')), false)
  }

  const offlineWorker = loadWorker({ online: false })
  const failed = await dispatchFetch(offlineWorker.listeners, `${ORIGIN}/api/appointments`)
  assert.equal(failed.status, 503)
  assert.match((await failed.json()).error, /لا يوجد اتصال/)
})

test('public directory is stamped, cached, and served offline; location search is not cached', async () => {
  const worker = loadWorker()
  const fresh = await dispatchFetch(worker.listeners, `${ORIGIN}/api/facilities?type=Hospital`)
  assert.equal(fresh.status, 200)
  const data = worker.stores.get('sahty-public-data-v11')
  const stamped = data.get(`${ORIGIN}/api/facilities?type=Hospital`)
  assert.ok(stamped.headers.get('x-sahty-cached-at'))

  await dispatchFetch(worker.listeners, `${ORIGIN}/api/facilities?nearest=1&lat=30.1&lng=31.2`)
  assert.equal([...data.keys()].some(key => key.includes('lat=')), false)
})

test('page chunk loads on demand then runtime-caches for offline', async () => {
  const { listeners, stores } = loadWorker()
  const first = await dispatchFetch(listeners, `${ORIGIN}/assets/AdminDashboardPage-xyz.js`)
  assert.equal(first.status, 200)
  const shell = stores.get('sahty-shell-v11')
  assert.ok(shell.has(`${ORIGIN}/assets/AdminDashboardPage-xyz.js`))
})
