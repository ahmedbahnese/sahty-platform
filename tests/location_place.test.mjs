import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { formatPlaceName, reverseGeocodePlace } from '../src/lib/location.js'

test('place name: neighbourhood, city, governorate without duplicates', () => {
  assert.equal(
    formatPlaceName({ neighbourhood: 'سموحة', city: 'الإسكندرية', state: 'الإسكندرية' }),
    'سموحة، الإسكندرية',
  )
  assert.equal(
    formatPlaceName({ suburb: 'مدينة نصر', city: 'القاهرة', state: 'محافظة القاهرة' }),
    'مدينة نصر، القاهرة، محافظة القاهرة',
  )
  assert.equal(formatPlaceName({ town: 'دمنهور', state: 'البحيرة' }), 'دمنهور، البحيرة')
  assert.equal(formatPlaceName({}), null)
  assert.equal(formatPlaceName(null), null)
})

test('reverse geocode: returns the place name, null on failure (never invented)', async () => {
  const okFetch = async (url) => {
    assert.match(url, /nominatim\.openstreetmap\.org\/reverse/)
    assert.match(url, /accept-language=ar/)
    return {
      ok: true,
      json: async () => ({ address: { neighbourhood: 'سموحة', city: 'الإسكندرية', state: 'الإسكندرية' } }),
    }
  }
  assert.equal(await reverseGeocodePlace(31.2156, 29.9553, 'ar', okFetch), 'سموحة، الإسكندرية')
  const failFetch = async () => { throw new Error('offline') }
  assert.equal(await reverseGeocodePlace(30.0444, 31.2357, 'ar', failFetch), null)
  assert.equal(await reverseGeocodePlace(NaN, 31.2, 'ar', okFetch), null)
})

test('doctors symptom banner opens the symptom checker and quick chips analyse their own text', () => {
  const src = readFileSync(new URL('../src/pages/DoctorsPage.jsx', import.meta.url), 'utf8')
  assert.match(src, /<Link to="\/symptom-checker"/)
  assert.match(src, /handleSymptomAnalyze\(s\)/)
  // التخصص المكتشف بالاسم الموحد القصير يطابق قائمة التخصصات فلا يصفّي لفراغ
  assert.match(src, /specialty: 'قلب'/)
  assert.doesNotMatch(src, /specialty: 'طب القلب'/)
})

test('medication add form opens in the floating DetailDrawer', () => {
  const src = readFileSync(new URL('../src/pages/MedicationTrackingPage.jsx', import.meta.url), 'utf8')
  assert.match(src, /<DetailDrawer open=\{showAddForm\}/)
  assert.match(src, /onClick=\{\(\) => setShowAddForm\(true\)\}/)
  // كل حقول الإضافة وجدولة الجرعات باقية داخل اللوحة
  assert.match(src, /schedule_times/)
  assert.match(src, /handleAddMedication/)
})

test('place name is shown wherever location is picked', () => {
  for (const rel of [
    '../src/components/LocationBar.jsx',
    '../src/components/PharmacyPicker.jsx',
    '../src/components/FacilityLocationField.jsx',
    '../src/pages/EmergencyPage.jsx',
    '../src/components/EmergencyCard.jsx',
  ]) {
    const src = readFileSync(new URL(rel, import.meta.url), 'utf8')
    assert.match(src, /reverseGeocodePlace/, rel)
    assert.match(src, /placeName|موقعك: \{place\}/, rel)
  }
})
