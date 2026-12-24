import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { visibleSpecialties } from '../src/lib/specialtyCapsules.js'

const items = ['قلب', 'صدرية', 'باطنة', 'عظام', 'أطفال', 'عيون', 'جلدية',
  'نساء وتوليد', 'أسنان', 'قلب']

test('capsules show first seven, more shows rest, no duplicates', () => {
  assert.deepEqual(visibleSpecialties(items, false),
    ['قلب', 'صدرية', 'باطنة', 'عظام', 'أطفال', 'عيون', 'جلدية'])
  assert.equal(visibleSpecialties(items, true).length, 9)
})

test('selected specialty beyond seven stays visible collapsed', () => {
  const visible = visibleSpecialties(items, false, 'أسنان')
  assert.equal(visible.length, 7)
  assert.ok(visible.includes('أسنان'))
})

test('vitals and blood gas share one reading table writing style', () => {
  const vitals = readFileSync('src/components/VitalSignsSection.jsx', 'utf8')
  const abg = readFileSync('src/components/BloodGasTable.jsx', 'utf8')
  const table = readFileSync('src/components/ReadingTable.jsx', 'utf8')
  assert.match(vitals, /<ReadingTable items=\{items\} columns=\{VITAL_FIELDS\}/)
  assert.match(abg, /<ReadingTable items=\{items\} columns=\{ABG_COLUMNS\}/)
  assert.match(table, /rowSpan=\{g\.readings\.length\}/)
  assert.match(table, /formatTime12h\(r\.reading_time\)/)
  assert.match(table, /text-base font-extrabold/)
})
