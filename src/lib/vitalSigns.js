// تجميع قراءات العلامات الحيوية حسب اليوم لجدول موحد في كل الأسطح.
// تجميع القراءات حسب اليوم: التاريخ مرة واحدة عنوانًا عريضًا فاصلًا،
// وداخل كل يوم القراءات تحت بعضها مرتبة بالوقت ثم قيمها — مثل جدول
// غازات الدم. نفس التجميع في ملف المريض وفرد الأسرة والتقرير وQR.
export function groupVitalSigns(items) {
  const sorted = [...(items || [])].sort((a, b) =>
    `${a.reading_date || ''} ${a.reading_time || ''}`
      .localeCompare(`${b.reading_date || ''} ${b.reading_time || ''}`))
  const groups = []
  for (const r of sorted) {
    const date = r.reading_date || '—'
    const last = groups[groups.length - 1]
    if (last && last.date === date) last.readings.push(r)
    else groups.push({ date, readings: [r] })
  }
  return groups
}

