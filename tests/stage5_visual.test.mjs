import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

// Stage 5 (هـ1–هـ6) visual-only guards: tokens, no overlap/clipping
// regressions. No server behaviour changes in this stage.
const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8')

test('هـ2 CTA colours come from --cta-* tokens in both themes', () => {
  const css = read('src/App.css')
  assert.match(css, /--cta-from: var\(--brand-ink\)/)
  assert.match(css, /\.dark \{[\s\S]*?--cta-from: var\(--surface\)/)
  assert.match(css, /\.dark \{[\s\S]*?--cta-fg: var\(--text\)/)
  const home = read('src/pages/HomePage.jsx')
  assert.match(home, /var\(--cta-from\)/)
  assert.doesNotMatch(home, /linear-gradient\(135deg, var\(--brand-ink\)/)
  assert.doesNotMatch(home, /text-blue-200/)
})

test('هـ1 doctor cards separate rating from booking, no amber/gray-400 text', () => {
  const home = read('src/pages/HomePage.jsx')
  assert.doesNotMatch(home, /text-amber-500/)
  assert.match(home, /var\(--rating\)/)
  assert.match(home, /min-h-5[\s\S]*?لا تقييمات بعد/)
  assert.match(home, /تواصل مع العيادة/)
  const doctors = read('src/pages/DoctorsPage.jsx')
  assert.doesNotMatch(doctors, /fill-yellow-400/)
  assert.doesNotMatch(doctors, /text-gray-400/)
  assert.match(doctors, /var\(--rating\)/)
  // long names/clinics wrap instead of truncating
  assert.doesNotMatch(doctors, /text-base truncate/)
})

test('هـ3 announcement and role strips use status surface tokens', () => {
  const app = read('src/App.jsx')
  assert.match(app, /var\(--warning-surface\)/)
  assert.match(app, /var\(--danger-surface\)/)
  assert.match(app, /var\(--info-surface\)/)
  const nav = read('src/components/Navbar.jsx')
  assert.match(nav, /أنت الآن بحساب دور/)
  assert.match(nav, /background: 'var\(--warning-surface\)', color: 'var\(--warning\)'/)
})

test('هـ4 mobile chrome compressed, bottom tab labels never truncate', () => {
  const nav = read('src/components/Navbar.jsx')
  assert.match(nav, /flex h-14 items-center[\s\S]*?lg:h-16/)
  assert.match(nav, /sticky top-14 z-40 lg:top-16/)
  assert.doesNotMatch(nav, /max-w-full truncate/)
  assert.match(nav, /break-words text-center/)
  // every destination still present in bottom nav + top bar
  for (const label of ['الملف الطبي', 'صندوق الطلبات', 'لوحة التحكم', 'الدليل الطبي', 'الطوارئ']) {
    assert.match(nav, new RegExp(label))
  }
})

test('هـ5 install button is quiet (no solid brand plate)', () => {
  const nav = read('src/components/Navbar.jsx')
  const install = nav.slice(nav.indexOf('Install as app'), nav.indexOf('Notification Bell'))
  assert.doesNotMatch(install, /background: 'var\(--brand\)'/)
  assert.match(install, /var\(--text-muted\)/)
})

test('هـ6 admin texts wrap instead of silent truncation', () => {
  const admin = read('src/pages/AdminDashboardPage.jsx')
  assert.doesNotMatch(admin, /truncate/)
  assert.doesNotMatch(admin, /text-gray-400/)
  assert.match(admin, /\[&_td\]:break-words/)
})
