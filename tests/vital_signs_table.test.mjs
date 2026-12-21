import assert from 'node:assert/strict'
import { groupVitalSigns } from '../src/lib/vitalSigns.js'

const items = [
  { id: 3, reading_date: '2026-12-21', reading_time: '08:00' },
  { id: 1, reading_date: '2026-12-20', reading_time: '22:00' },
  { id: 2, reading_date: '2026-12-20', reading_time: '08:30' },
  { id: 4, reading_date: '2026-12-20', reading_time: '14:00' },
]
const groups = groupVitalSigns(items)
assert.equal(groups.length, 2)
assert.equal(groups[0].date, '2026-12-20')
assert.deepEqual(groups[0].readings.map(r => r.id), [2, 4, 1])
assert.equal(groups[1].date, '2026-12-21')
assert.deepEqual(groups[1].readings.map(r => r.id), [3])
assert.deepEqual(groupVitalSigns([]), [])
console.log('vital signs grouping ok')
