import test from 'node:test'
import assert from 'node:assert/strict'
import {
  calcAge, validateDob, validateAge, approxBirthYear, approxDobFromAge,
  formatDate, formatDateTime, formatDobDisplay, gregorianLocale,
} from '../src/lib/dateFormat.js'

const today = new Date(2026, 11, 19) // 19/12/2026

test('age: birthday today counts, birthday tomorrow does not', () => {
  assert.equal(calcAge('1996-12-19', today), 30)
  assert.equal(calcAge('1996-12-20', today), 29)
  assert.equal(calcAge('2026-12-19', today), 0)
  assert.equal(calcAge('', today), null)
})

test('dob validation: future, before 1900, over 120, garbage', () => {
  assert.equal(validateDob('1996-12-19', today), null)
  assert.equal(validateDob('', today), null)
  assert.ok(validateDob('2026-12-20', today))
  assert.ok(validateDob('1899-12-31', today))
  assert.ok(validateDob('1905-01-01', today)) // 121 سنة
  assert.ok(validateDob('مش تاريخ', today))
})

test('age validation and approximate birth year', () => {
  assert.equal(validateAge('30'), null)
  assert.equal(validateAge('0'), null)
  assert.equal(validateAge('120'), null)
  assert.ok(validateAge('-1'))
  assert.ok(validateAge('121'))
  assert.ok(validateAge('30.5'))
  assert.equal(approxBirthYear(30, today), 1996)
  assert.equal(approxDobFromAge(30, today), '1996-01-01')
  assert.equal(calcAge(approxDobFromAge(30, today), today), 30)
})

test('all formatting is Gregorian with Latin digits, never Hijri', () => {
  assert.match(gregorianLocale('ar'), /ca-gregory/)
  const ar = formatDate('2026-12-19', 'ar', { year: 'numeric', month: 'long', day: 'numeric' })
  assert.match(ar, /2026/)
  assert.match(ar, /ديسمبر/)
  assert.doesNotMatch(ar, /1448|هـ/)
  const dt = formatDateTime('2026-12-19T13:30:00', 'ar')
  assert.match(dt, /2026/)
  assert.doesNotMatch(dt, /1448|هـ/)
  assert.equal(formatDobDisplay('1996-12-19'), '19/12/1996')
})
