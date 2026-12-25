import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fetchWithTimeout } from '../src/lib/fetchWithTimeout.js'

const read = path => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8')

test('boot watchdog shows Arabic retry instead of a stuck white screen', () => {
  const html = read('index.html')
  assert.match(html, /__sahtyBootWatchdog/)
  assert.match(html, /data-sahty-boot/)
  assert.match(html, /إعادة المحاولة/)
  assert.match(html, /جارٍ تحميل صحتي/)
  // recovery clears only sahty caches, never localStorage/session
  assert.match(html, /indexOf\('sahty-'\)/)
  assert.doesNotMatch(html, /localStorage\.clear/)
})

test('entry marks booted, recovers chunk failures once, wraps error boundary', () => {
  const main = read('src/main.jsx')
  assert.match(main, /__sahtyBooted = true/)
  assert.match(main, /vite:preloadError/)
  assert.match(main, /AppErrorBoundary/)
  assert.match(main, /registration\.update\(\)/)
})

test('startup API calls have timeouts so loading cannot hang forever', () => {
  assert.match(read('src/contexts/AuthContext.jsx'), /fetchWithTimeout\(`\$\{API_BASE\}\/auth\/profile`/)
  assert.match(read('src/contexts/SettingsContext.jsx'), /fetchWithTimeout\('\/api\/public\/bootstrap'\)/)
})

test('fetchWithTimeout aborts a hanging request', async () => {
  const original = globalThis.fetch
  globalThis.fetch = (url, options) => new Promise((resolve, reject) => {
    options.signal.addEventListener('abort', () => reject(new Error('aborted')))
  })
  try {
    await assert.rejects(fetchWithTimeout('/api/x', {}, 20), /aborted/)
  } finally {
    globalThis.fetch = original
  }
})

test('service worker v10 stores shell assets before replacing shell', () => {
  const sw = read('public/sw.js')
  assert.match(sw, /sahty-shell-v12/)
  assert.match(sw, /storeShellWithAssets/)
  assert.match(sw, /fetchWithTimeout\(request, 12000\)/)
  assert.match(sw, /status: 504/)
})

test('sidebar drawer opens synchronously with a content fallback', () => {
  const sidebar = read('src/components/RoleSidebar.jsx')
  assert.match(sidebar, /if \(!drawerOpen\) return null/)
  assert.match(sidebar, /SidebarContentBoundary/)
  assert.match(sidebar, /إعادة ضبط تخصيص القائمة/)
  assert.doesNotMatch(sidebar, /setMounted/)
  const navbar = read('src/components/Navbar.jsx')
  assert.match(navbar, /data-sidebar-toggle/)
  assert.match(navbar, /closeSidebar = useCallback/)
})
