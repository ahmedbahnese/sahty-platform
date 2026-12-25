import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

// مرحلة تذكير الأدوية — واجهة: صلاحية بعد أول دواء لا عند الفتح،
// iOS شاشة رئيسية 16.4+، رفض الصلاحية وطريقة التفعيل، زر تقويم
// لكل دواء، أيام محددة، وحالة جرعة ثلاثية، وأفعال التنبيه في SW.
const controls = readFileSync(
  new URL('../src/components/MedicationReminderControls.jsx', import.meta.url), 'utf8')
const tracking = readFileSync(
  new URL('../src/pages/MedicationTrackingPage.jsx', import.meta.url), 'utf8')
const record = readFileSync(
  new URL('../src/pages/MedicalRecordPage.jsx', import.meta.url), 'utf8')
const sw = readFileSync(new URL('../public/sw.js', import.meta.url), 'utf8')

test('permission panel only after first medication, never on open', () => {
  assert.match(tracking, /ReminderPermissionPanel hasMedication=\{medications\.length > 0\}/)
  assert.match(controls, /if \(!hasMedication\) return null/)
  // الطلب بضغطة زر فقط
  assert.match(controls, /onClick=\{enable\}/)
  assert.doesNotMatch(controls, /useEffect\(\(\) => \{\s*enableNotifications/)
})

test('iOS home-screen and denied-permission guidance shown', () => {
  assert.match(controls, /iOS 16\.4/)
  assert.match(controls, /الشاشة الرئيسية/)
  assert.match(controls, /permission === 'denied'/)
  assert.match(controls, /اسمح بالإشعارات لصحتي/)
  assert.match(controls, /Supabase/)
})

test('calendar button, specific days and three dose states', () => {
  assert.match(tracking, /AddToCalendarButton/)
  assert.match(record, /AddToCalendarButton/)
  assert.match(controls, /calendar\.ics/)
  assert.match(controls, /ليس ضبط منبه|لا ضبط منبه/)
  assert.match(tracking, /ReminderDaysPicker/)
  assert.match(record, /ReminderDaysPicker/)
  for (const label of ['تناولتها', 'لم أتناولها', 'تخطيتها']) {
    assert.ok(tracking.includes(label), label)
  }
  assert.match(tracking, /dose_action/)
})

test('service worker medication push: sound, vibrate, actions', () => {
  assert.match(sw, /sahty-shell-v12/)
  assert.match(sw, /silent: false/)
  assert.match(sw, /vibrate: isMedication/)
  assert.match(sw, /requireInteraction/)
  assert.match(sw, /action: 'taken'/)
  assert.match(sw, /action: 'skipped'/)
  assert.match(sw, /dose_action=/)
})
