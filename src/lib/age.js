// مصدر واحد لحساب السن من تاريخ الميلاد (ميلادي) في كل التقارير والبطاقات.
export function calcAge(dob, today = new Date()) {
  if (!dob) return null
  const birth = new Date(`${String(dob).slice(0, 10)}T00:00:00`)
  if (Number.isNaN(birth.getTime())) return null
  let age = today.getFullYear() - birth.getFullYear()
  if (today.getMonth() < birth.getMonth() ||
    (today.getMonth() === birth.getMonth() && today.getDate() < birth.getDate())) age--
  return age >= 0 ? age : null
}
export function formatDob(dob) {
  if (!dob) return '—'
  const [y, m, d] = String(dob).slice(0, 10).split('-')
  return y && m && d ? `${d}/${m}/${y}` : String(dob)
}
