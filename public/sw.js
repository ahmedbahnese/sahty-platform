/* Saheaty service worker: instant installed-app opening + emergency push.
 *
 * v12 (2026-12-26): push also messages open pages to play the user's in-site notification sound. v11 (2026-12-25): medication reminder push (sound/vibrate as the OS allows, taken/skipped actions). v10 (2026-12-24): shell refresh precaches the new shell's assets BEFORE replacing index.html, so a cached shell never points at missing chunks (white screen / dead menu after deploys); asset and navigation fetches time out instead of hanging forever. v9 (2026-12-22): precache is the CORE SHELL only (entry, react
 * vendor, CSS, icons, Arabic font) — admin, rare pages and the
 * English dictionary no longer download on a first visit; each page
 * chunk loads on demand and is runtime-cached when actually opened,
 * so visited pages still open instantly/offline in the installed
 * app. v8 precached the whole site; v7: doctors cache purged;
 * v6 (2026-12-20): the app shell and every public page chunk are precached
 * at install/first open, so reopening the installed app renders instantly
 * from cache and public pages work with no connection. Navigation is
 * cache-first with a background refresh of the shell.
 *
 * Privacy: NO private API response is ever cached. The previous worker
 * cached successful /api/* responses (except admin/public settings), which
 * could include patient data; bumping the cache names makes activate delete
 * those old caches. Only the public directory (facilities/doctors lists,
 * without any location parameters) is cached, stamped with the time it was
 * fetched, and served offline as explicitly stale data. Every other API
 * call is network-only; offline it fails fast with a clear Arabic message
 * instead of serving anything stored.
 */
const SHELL_CACHE = 'sahty-shell-v16'
const DATA_CACHE = 'sahty-public-data-v16'
const KEEP_CACHES = [SHELL_CACHE, DATA_CACHE]
const APP_SHELL = [
  '/',
  '/index.html',
  '/offline.html',
  '/manifest.webmanifest',
  '/icons/icon.svg?v=2',
  '/icons/emergency.svg?v=2',
  '/icons/v2/icon-192.png',
  '/icons/v2/icon-512.png',
  '/fonts/cairo-arabic.woff2',
]

// Public directory lists that may be cached for offline use. Anything else
// under /api/ is private by default and never touches the cache.
const PUBLIC_DATA_PATHS = new Set(['/api/facilities', '/api/facilities/metadata', '/api/doctors'])

function isCacheablePublicData(url) {
  if (!PUBLIC_DATA_PATHS.has(url.pathname)) return false
  // A nearest-search URL carries the user's coordinates; never store it.
  if (url.searchParams.has('lat') || url.searchParams.has('lng')) return false
  return true
}

async function precache() {
  const cache = await caches.open(SHELL_CACHE)
  let files = [...APP_SHELL]
  try {
    // Generated at build time: core shell chunks only (see vite.config).
    const response = await fetch('/precache-manifest.json', { cache: 'no-store' })
    if (response.ok) {
      const manifest = await response.json()
      if (Array.isArray(manifest.files)) files = [...new Set([...files, ...manifest.files])]
    }
  } catch {
    // Shell-only precache still gives instant opening.
  }
  // Add one by one so a single missing file cannot fail the whole install.
  await Promise.all(files.map(file => cache.add(file).catch(() => {})))
}

self.addEventListener('install', event => {
  event.waitUntil(precache().then(() => self.skipWaiting()))
})

self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys()
      // Deleting every non-v12 cache also purges API responses the old
      // worker may have stored, including any patient data.
      .then(keys => Promise.all(keys.filter(key => !KEEP_CACHES.includes(key)).map(key => caches.delete(key))))
      .then(() => self.clients.claim())
  )
})

function offlineApiResponse() {
  return new Response(
    JSON.stringify({ error: 'لا يوجد اتصال بالإنترنت. بياناتك الخاصة تحتاج اتصالًا لعرضها، ولم يتم حفظها على الجهاز.' }),
    { status: 503, headers: { 'Content-Type': 'application/json; charset=utf-8' } }
  )
}

async function stampedCopy(response) {
  const headers = new Headers(response.headers)
  headers.set('x-sahty-cached-at', new Date().toISOString())
  const body = await response.clone().arrayBuffer()
  return new Response(body, { status: response.status, statusText: response.statusText, headers })
}

async function publicData(request) {
  const cache = await caches.open(DATA_CACHE)
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), 8000)
  try {
    const response = await fetch(request, { signal: controller.signal })
    if (response.ok) cache.put(request, await stampedCopy(response))
    return response
  } catch {
    const hit = await cache.match(request)
    if (hit) return hit // stamped copy: the UI discloses it may be stale
    return offlineApiResponse()
  } finally {
    clearTimeout(timer)
  }
}

function fetchWithTimeout(request, timeoutMs, options = {}) {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), timeoutMs)
  return fetch(request, { ...options, signal: controller.signal })
    .finally(() => clearTimeout(timer))
}

// Cache every asset the new shell references BEFORE storing the shell
// itself: replacing index.html first left the next open pointing at
// hashed chunks that were never cached and may no longer exist on the
// server — the white screen / dead buttons after a deploy.
async function storeShellWithAssets(cache, response) {
  const html = await response.clone().text()
  const assets = [...html.matchAll(/(?:src|href)="(\/assets\/[^"]+)"/g)].map(m => m[1])
  await Promise.all([...new Set(assets)].map(asset =>
    cache.add(asset).catch(() => {})))
  await cache.put('/index.html', response.clone())
}

async function navigation(request) {
  const cache = await caches.open(SHELL_CACHE)
  const shell = await cache.match('/index.html')
  // Refresh the shell in the background so the next open is current,
  // without making this open wait for the network.
  const refresh = fetchWithTimeout(request, 8000)
    .then(async response => {
      if (response.ok) await storeShellWithAssets(cache, response)
      return response
    })
    .catch(() => null)
  if (shell) return shell
  const fresh = await refresh
  if (fresh) return fresh
  return (await cache.match('/offline.html')) || offlineApiResponse()
}

async function cacheFirst(request) {
  const cache = await caches.open(SHELL_CACHE)
  const hit = await cache.match(request)
  if (hit) return hit
  try {
    // A hanging chunk request must fail visibly (boot watchdog /
    // preload recovery) instead of leaving a white screen forever.
    const response = await fetchWithTimeout(request, 12000)
    if (response.ok) cache.put(request, response.clone())
    return response
  } catch {
    return new Response('تعذر تحميل جزء من التطبيق', {
      status: 504, headers: { 'Content-Type': 'text/plain; charset=utf-8' },
    })
  }
}

self.addEventListener('fetch', event => {
  const url = new URL(event.request.url)
  if (event.request.method !== 'GET' || url.origin !== self.location.origin) return

  if (url.pathname.startsWith('/api/')) {
    // Public directory: network first, stamped cache only when offline.
    // Everything else (patient data, auth, admin, settings, AI): network
    // only, never cached, never served from cache.
    event.respondWith(
      isCacheablePublicData(url)
        ? publicData(event.request)
        : fetch(event.request).catch(() => offlineApiResponse())
    )
    return
  }

  if (event.request.mode === 'navigate') {
    event.respondWith(navigation(event.request))
    return
  }

  // Hashed assets, icons, manifest: cache first (precached at install).
  event.respondWith(cacheFirst(event.request))
})

self.addEventListener('message', event => {
  if (event.data?.type === 'SKIP_WAITING') self.skipWaiting()
})

// Emergency push notification from the server.
self.addEventListener('push', event => {
  let data = {}
  try {
    data = event.data ? event.data.json() : {}
  } catch {
    data = { body: event.data ? event.data.text() : '' }
  }
  const title = data.title || 'تنبيه طوارئ — صحتي'
  // الضغط يفتح صفحة داخل صحتي فقط، لا رابطًا خارجيًا مضللًا.
  const rawUrl = typeof data.url === 'string' ? data.url : ''
  const url = rawUrl.startsWith('/') && !rawUrl.startsWith('//')
    ? rawUrl : '/emergency'
  const sentAt = data.sent_at ? new Date(data.sent_at) : null
  const sentLabel = sentAt && !Number.isNaN(sentAt.getTime())
    ? `\n${sentAt.toLocaleString('ar-EG-u-ca-gregory-nu-latn', {
        timeZone: 'Africa/Cairo', day: '2-digit', month: '2-digit',
        year: 'numeric', hour: '2-digit', minute: '2-digit',
      })} بتوقيت القاهرة`
    : ''
  const isMedication = data.kind === 'medication'
  const options = {
    body: (data.body || 'يوجد تنبيه طوارئ جديد. اضغط لفتح صفحة الطوارئ.') + sentLabel,
    icon: isMedication ? '/icons/v2/icon-192.png' : '/icons/emergency.svg',
    badge: isMedication ? '/icons/v2/icon-192.png' : '/icons/emergency.svg',
    tag: data.tag || 'sahty-emergency',
    renotify: true,
    // أوضح صوت/اهتزاز يسمح به النظام: لا كتم، اهتزاز واضح، وبقاء
    // تنبيه الجرعة ظاهرًا حتى يتفاعل المستخدم. الصوت الفعلي ومستواه
    // يقررهما نظام الهاتف وإعدادات إشعارات التطبيق.
    silent: false,
    vibrate: isMedication ? [300, 120, 300, 120, 500] : [200, 100, 200],
    requireInteraction: Boolean(data.require_interaction),
    timestamp: sentAt && !Number.isNaN(sentAt.getTime()) ? sentAt.getTime() : Date.now(),
    data: { url },
  }
  if (isMedication) {
    options.actions = [
      { action: 'taken', title: 'تناولتها' },
      { action: 'skipped', title: 'تخطيتها' },
    ]
  }
  event.waitUntil(Promise.all([
    self.registration.showNotification(title, options),
    // الموقع مفتوح: نغمة الإشعار حسب إعدادات صوت المستخدم داخل صحتي.
    self.clients.matchAll({ type: 'window', includeUncontrolled: true })
      .then(list => list.forEach(client => client.postMessage({
        type: 'SAHTY_PUSH_SOUND', kind: data.kind || '', reference_type: data.reference_type || '',
      }))).catch(() => {}),
  ]))
})

self.addEventListener('notificationclick', event => {
  event.notification.close()
  const rawUrl = event.notification.data && event.notification.data.url
  let url = typeof rawUrl === 'string' && rawUrl.startsWith('/')
    && !rawUrl.startsWith('//') ? rawUrl : '/emergency'
  // زر «تناولتها/تخطيتها» من التنبيه نفسه: يفتح صفحة الأدوية وهي
  // تسجّل حالة نفس الجرعة بجلسة المستخدم (عامل الخدمة لا يملكها).
  if (event.action === 'taken' || event.action === 'skipped') {
    url += (url.includes('?') ? '&' : '?') + 'dose_action=' + event.action
  }
  event.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(list => {
      for (const client of list) {
        if ('focus' in client) {
          client.navigate(url)
          return client.focus()
        }
      }
      if (self.clients.openWindow) return self.clients.openWindow(url)
    })
  )
})
