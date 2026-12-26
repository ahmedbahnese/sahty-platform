import assert from 'node:assert/strict'
import {
  formatTime12h, groupByDate, groupVitalSigns,
} from '../src/lib/vitalSigns.js'
import { buildMedicalPrintHtml } from '../src/lib/printDocument.js'

const items = [
  { id: 3, reading_date: '2026-12-21', reading_time: '08:00' },
  { id: 1, reading_date: '2026-12-20', reading_time: '22:00' },
  { id: 2, reading_date: '2026-12-20', reading_time: '8:30' },
  { id: 4, reading_date: '2026-12-20', reading_time: '14:00' },
]
const groups = groupVitalSigns(items)
assert.equal(groups.length, 2)
assert.equal(groups[0].date, '2026-12-20')
// التوقيتات مرتبة رقميًا داخل اليوم (8:30 قبل 14:00 قبل 22:00).
assert.deepEqual(groups[0].readings.map(r => r.id), [2, 4, 1])
assert.equal(groups[1].date, '2026-12-21')
assert.deepEqual(groups[1].readings.map(r => r.id), [3])
assert.deepEqual(groupVitalSigns([]), [])
assert.deepEqual(
  groupByDate(items).map(g => g.readings.map(r => r.id)),
  [[2, 4, 1], [3]])

// عرض 12 ساعة AM/PM دون تغيير القيمة المخزنة.
assert.equal(formatTime12h('00:15'), '12:15 AM')
assert.equal(formatTime12h('08:30'), '8:30 AM')
assert.equal(formatTime12h('12:00'), '12:00 PM')
assert.equal(formatTime12h('14:05'), '2:05 PM')
assert.equal(formatTime12h('23:59:00'), '11:59 PM')
assert.equal(formatTime12h(''), '—')
assert.equal(formatTime12h('غير معروف'), 'غير معروف')

// طباعة: التاريخ مرة واحدة بخلية rowspan، والتقرير English باتجاه LTR.
const html = buildMedicalPrintHtml({
  t: (s) => ({ 'صحتي': 'Saheaty', 'بيانات المريض': 'Patient data' }[s] || s),
  lang: 'en',
  title: 'Comprehensive medical report',
  patientRows: [['Date of birth', '01/05/1990 (36 years)'], ['BMI', '24.2']],
  sections: [{
    title: 'Vital signs',
    table: {
      headers: ['Date', 'Time', 'Pulse'],
      rows: [
        [{ text: '20/12/2026', rowSpan: 2 }, '8:30 AM', '80'],
        ['2:00 PM', '82'],
      ],
    },
  }],
})
assert.match(html, /dir="ltr" lang="en"/)
assert.match(html, /rowspan="2"/)
assert.equal((html.match(/20\/12\/2026/g) || []).length, 1)
assert.match(html, /8:30 AM/)
console.log('vital signs grouping ok')
