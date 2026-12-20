// تنسيق التواريخ في صحتي: ميلادي دائمًا (gregory) بأرقام لاتينية واضحة،
// مهما كانت لغة الواجهة أو إعدادات جهاز المستخدم. لا تاريخ هجري في أي مكان.
export const GREGORIAN_LOCALES = {
  ar: 'ar-EG-u-ca-gregory-nu-latn',
  en: 'en-GB-u-ca-gregory-nu-latn',
}

export function gregorianLocale(lang) {
  return lang === 'en' ? GREGORIAN_LOCALES.en : GREGORIAN_LOCALES.ar
}

function toDate(value) {
  if (!value) return null
  // تاريخ فقط YYYY-MM-DD يُفسَّر محليًا حتى لا ينزاح يومًا بسبب المنطقة الزمنية
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(value).trim())
  const d = m ? new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3])) : new Date(value)
  return Number.isNaN(d.getTime()) ? null : d
}

export function formatDate(value, lang = 'ar', options) {
  const d = toDate(value)
  if (!d) return ''
  return d.toLocaleDateString(gregorianLocale(lang), { calendar: 'gregory', ...options })
}

export function formatDateTime(value, lang = 'ar', options) {
  const d = toDate(value)
  if (!d) return ''
  return d.toLocaleString(gregorianLocale(lang), { calendar: 'gregory', ...options })
}

export function formatTime(value, lang = 'ar', options = { hour: '2-digit', minute: '2-digit' }) {
  const d = toDate(value)
  if (!d) return ''
  return d.toLocaleTimeString(gregorianLocale(lang), { calendar: 'gregory', ...options })
}

// dd/mm/yyyy ميلادي بأرقام لاتينية — عرض ثابت بجانب خانات التقويم
export function formatDobDisplay(value) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(value || '').trim())
  return m ? `${m[3]}/${m[2]}/${m[1]}` : ''
}

export const MIN_DOB = '1900-01-01'
export const MAX_AGE = 120

export function todayIso(today = new Date()) {
  const p = (n) => String(n).padStart(2, '0')
  return `${today.getFullYear()}-${p(today.getMonth() + 1)}-${p(today.getDate())}`
}

// السن الصحيح بتاريخ اليوم: قبل عيد الميلاد هذه السنة ينقص سنة
export function calcAge(dob, today = new Date()) {
  const birth = toDate(dob)
  if (!birth) return null
  let age = today.getFullYear() - birth.getFullYear()
  const beforeBirthday =
    today.getMonth() < birth.getMonth() ||
    (today.getMonth() === birth.getMonth() && today.getDate() < birth.getDate())
  if (beforeBirthday) age -= 1
  return age
}

// يرجّع مفتاح خطأ عربي أو null لو التاريخ صالح/فارغ
export function validateDob(dob, today = new Date()) {
  if (!dob) return null
  const birth = toDate(dob)
  if (!birth || !/^\d{4}-\d{2}-\d{2}$/.test(String(dob).trim())) return 'اكتب تاريخ ميلاد صحيحًا'
  if (String(dob).slice(0, 10) < MIN_DOB) return 'تاريخ الميلاد قبل سنة 1900 غير مقبول'
  if (String(dob).slice(0, 10) > todayIso(today)) return 'تاريخ الميلاد لا يمكن أن يكون في المستقبل'
  const age = calcAge(dob, today)
  if (age === null || age < 0 || age > MAX_AGE) return 'السن غير معقول، راجع تاريخ الميلاد'
  return null
}

export function validateAge(age) {
  if (age === '' || age === null || age === undefined) return null
  const n = Number(age)
  if (!Number.isInteger(n) || n < 0 || n > MAX_AGE) return 'اكتب سنًا صحيحًا بين 0 و120'
  return null
}

// عند كتابة السن وحده: سنة ميلاد تقريبية صريحة، من غير ادعاء يوم وشهر معروفين
export function approxBirthYear(age, today = new Date()) {
  const n = Number(age)
  if (!Number.isInteger(n) || n < 0 || n > MAX_AGE) return null
  return today.getFullYear() - n
}

export function approxDobFromAge(age, today = new Date()) {
  const year = approxBirthYear(age, today)
  return year === null ? '' : `${year}-01-01`
}

// وقت الإشعار الحقيقي: «منذ قد إيه بالظبط» من لحظة الحدث، لا تقريب
// لساعة/يوم. الخادم يرسل UTC بلاحقة Z؛ ولو وصل وقت بلا منطقة زمنية
// (بيانات قديمة) يُفسَّر UTC أيضًا حتى لا ينزاح بتوقيت الهاتف.
export function parseServerTime(value) {
  if (!value) return null
  const raw = String(value).trim()
  const naive = /^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2})?(\.\d+)?$/.test(raw)
  const d = new Date(naive ? `${raw.replace(' ', 'T')}Z` : raw)
  return Number.isNaN(d.getTime()) ? null : d
}

export function exactTimeAgo(value, t, now = Date.now()) {
  const d = parseServerTime(value)
  if (!d) return ''
  const seconds = Math.max(0, Math.floor((now - d.getTime()) / 1000))
  if (seconds < 5) return t('الآن')
  if (seconds < 60) return t('منذ {n} ثانية', { n: seconds })
  const minutes = Math.floor(seconds / 60)
  const restSeconds = seconds % 60
  if (minutes < 60) {
    return restSeconds
      ? t('منذ {m} دقيقة و{s} ثانية', { m: minutes, s: restSeconds })
      : t('منذ {m} دقيقة', { m: minutes })
  }
  const hours = Math.floor(minutes / 60)
  const restMinutes = minutes % 60
  if (hours < 24) {
    return restMinutes
      ? t('منذ {h} ساعة و{m} دقيقة', { h: hours, m: restMinutes })
      : t('منذ {h} ساعة', { h: hours })
  }
  const days = Math.floor(hours / 24)
  const restHours = hours % 24
  return restHours
    ? t('منذ {d} يوم و{h} ساعة', { d: days, h: restHours })
    : t('منذ {d} يوم', { d: days })
}

// التاريخ الكامل بتوقيت القاهرة وميلاديًا، بجانب الوقت النسبي.
export function formatCairoDateTime(value, lang = 'ar') {
  const d = parseServerTime(value)
  if (!d) return ''
  return d.toLocaleString(gregorianLocale(lang), {
    calendar: 'gregory',
    timeZone: 'Africa/Cairo',
    day: '2-digit', month: '2-digit', year: 'numeric',
    hour: '2-digit', minute: '2-digit',
  })
}
