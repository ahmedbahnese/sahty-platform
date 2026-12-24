// تجميع قراءات العلامات الحيوية حسب اليوم لجدول موحد في كل الأسطح.
// التاريخ يظهر مرة واحدة بخلية rowspan، وداخل كل يوم القراءات مرتبة
// بالوقت تصاعديًا — مثل جدول غازات الدم. نفس التجميع في ملف المريض
// وفرد الأسرة والتقرير وQR.

// وقت مخزن HH:MM (24 ساعة) ← عرض 12 ساعة AM/PM. القيمة المخزنة لا
// تتغير أبدًا؛ التنسيق للعرض والطباعة فقط. قيمة غير مفهومة ترجع كما هي.
export function formatTime12h(value) {
  const match = String(value || '').trim().match(/^(\d{1,2}):(\d{2})(?::\d{2})?$/)
  if (!match) return value || '—'
  const hour24 = Number(match[1])
  if (hour24 > 23) return value
  const suffix = hour24 < 12 ? 'AM' : 'PM'
  const hour12 = hour24 % 12 === 0 ? 12 : hour24 % 12
  return `${hour12}:${match[2]} ${suffix}`
}

// دقائق اليوم للترتيب الرقمي (8:00 قبل 14:00، لا ترتيب نصي).
export function timeMinutes(value) {
  const match = String(value || '').trim().match(/^(\d{1,2}):(\d{2})/)
  if (!match) return Number.MAX_SAFE_INTEGER
  return Number(match[1]) * 60 + Number(match[2])
}

export function sortByDateTime(items, dateKey = 'reading_date', timeKey = 'reading_time') {
  return [...(items || [])].sort((a, b) => {
    const byDate = String(a[dateKey] || '').localeCompare(String(b[dateKey] || ''))
    if (byDate) return byDate
    return timeMinutes(a[timeKey]) - timeMinutes(b[timeKey])
  })
}

export function groupVitalSigns(items) {
  const groups = []
  for (const r of sortByDateTime(items)) {
    const date = r.reading_date || '—'
    const last = groups[groups.length - 1]
    if (last && last.date === date) last.readings.push(r)
    else groups.push({ date, readings: [r] })
  }
  return groups
}

// تجميع أي قراءات بتاريخ/وقت (غازات الدم) بنفس قاعدة الجدول.
export function groupByDate(items, dateKey = 'reading_date', timeKey = 'reading_time') {
  const groups = []
  for (const r of sortByDateTime(items, dateKey, timeKey)) {
    const date = r[dateKey] || '—'
    const last = groups[groups.length - 1]
    if (last && last.date === date) last.readings.push(r)
    else groups.push({ date, readings: [r] })
  }
  return groups
}

// قيمة قراءة للعرض: الضغط بصيغة 140/80 بلا مسافات، والفارغ شرطة.
export function formatReadingValue(field, value) {
  if (value === null || value === undefined || value === '') return '—'
  if (field?.key === 'blood_pressure') {
    return String(value).replace(/\s*\/\s*/g, '/')
  }
  return value
}
