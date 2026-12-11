import { useCallback, useEffect, useState } from 'react'
import { useLanguage } from '../contexts/LanguageContext'

// قسم إدارة أطباء الدليل للأدمن: سعر الكشف وأيام التوفر لكل طبيب.
// تفعيل الحقول فقط — لا قيم افتراضية، الأدمن/الطبيب يملؤها.
const DAYS_AR = ['الاثنين', 'الثلاثاء', 'الأربعاء', 'الخميس', 'الجمعة', 'السبت', 'الأحد']

function DoctorRow({ doctor, headers, onMessage }) {
  const { t } = useLanguage()
  const [open, setOpen] = useState(false)
  const [fee, setFee] = useState(
    doctor.consultation_fee === null || doctor.consultation_fee === undefined
      ? '' : String(doctor.consultation_fee))
  const [rows, setRows] = useState(() => {
    const byDay = {}
    ;(doctor.availability || []).forEach(a => { byDay[a.day_of_week] = a })
    return DAYS_AR.map((_, d) => ({
      day_of_week: d,
      start_time: (byDay[d]?.start_time || '09:00').slice(0, 5),
      end_time: (byDay[d]?.end_time || '17:00').slice(0, 5),
      is_available: Boolean(byDay[d]),
    }))
  })
  const [saving, setSaving] = useState(false)

  const save = async () => {
    setSaving(true)
    try {
      const feeRes = await fetch(`/api/admin/doctors/${doctor.id}`, {
        method: 'PATCH',
        headers: { ...headers, 'Content-Type': 'application/json' },
        body: JSON.stringify({ consultation_fee: fee === '' ? null : Number(fee) }),
      })
      if (!feeRes.ok) throw new Error('fee')
      const availRes = await fetch(`/api/admin/doctors/${doctor.id}/availability`, {
        method: 'POST',
        headers: { ...headers, 'Content-Type': 'application/json' },
        body: JSON.stringify({
          availability: rows.filter(r => r.is_available).map(r => ({
            day_of_week: r.day_of_week, start_time: r.start_time, end_time: r.end_time,
          })),
        }),
      })
      if (!availRes.ok) throw new Error('availability')
      onMessage(t('تم حفظ بيانات د. {name}', { name: doctor.name }), 'success')
    } catch {
      onMessage(t('تعذر الحفظ، حاول مرة أخرى'), 'error')
    } finally {
      setSaving(false)
    }
  }

  const daysCount = rows.filter(r => r.is_available).length
  return (
    <div className="rounded-2xl border border-gray-100 bg-white p-4 shadow-sm">
      <button type="button" onClick={() => setOpen(v => !v)}
        className="flex w-full flex-wrap items-center justify-between gap-2 text-right">
        <span>
          <span className="block font-bold text-gray-900">{t('د. {name}', { name: doctor.name })}</span>
          <span className="block text-xs text-gray-500">{doctor.specialization || ''}</span>
        </span>
        <span className="flex items-center gap-2 text-xs">
          <span className={`rounded-full px-2 py-1 font-semibold ${fee !== '' ? 'bg-emerald-50 text-emerald-700' : 'bg-gray-100 text-gray-500'}`}>
            {fee !== '' ? t('الكشف {fee} جنيه', { fee }) : t('بدون سعر كشف')}
          </span>
          <span className={`rounded-full px-2 py-1 font-semibold ${daysCount ? 'bg-blue-50 text-blue-700' : 'bg-gray-100 text-gray-500'}`}>
            {daysCount ? t('{count} أيام توفر', { count: daysCount }) : t('بدون أيام توفر')}
          </span>
          <span className="text-blue-600 font-bold">{open ? t('إغلاق') : t('تعديل')}</span>
        </span>
      </button>
      {open && (
        <div className="mt-4 space-y-4 border-t border-gray-100 pt-4">
          <div className="flex flex-wrap items-center gap-3">
            <label className="text-sm font-semibold text-gray-800" htmlFor={`fee-${doctor.id}`}>{t('سعر الكشف (جنيه)')}</label>
            <input id={`fee-${doctor.id}`} type="number" min="0" step="any" value={fee}
              onChange={e => setFee(e.target.value)} placeholder={t('اتركه فارغًا للإخفاء')}
              className="w-44 rounded-xl border border-gray-200 px-3 py-2 text-sm outline-none focus:border-blue-400" />
          </div>
          <div className="grid gap-2 sm:grid-cols-2">
            {rows.map((row, i) => (
              <div key={row.day_of_week} className="flex flex-wrap items-center gap-2 rounded-xl bg-gray-50 px-3 py-2">
                <label className="flex w-24 items-center gap-2 text-sm font-semibold text-gray-900">
                  <input type="checkbox" checked={row.is_available}
                    onChange={e => setRows(rs => rs.map((r, j) => j === i ? { ...r, is_available: e.target.checked } : r))} />
                  {t(DAYS_AR[row.day_of_week])}
                </label>
                <input type="time" value={row.start_time} disabled={!row.is_available}
                  onChange={e => setRows(rs => rs.map((r, j) => j === i ? { ...r, start_time: e.target.value } : r))}
                  className="rounded-lg border px-2 py-1 text-sm disabled:opacity-40" />
                <span className="text-xs text-gray-400">{t('إلى')}</span>
                <input type="time" value={row.end_time} disabled={!row.is_available}
                  onChange={e => setRows(rs => rs.map((r, j) => j === i ? { ...r, end_time: e.target.value } : r))}
                  className="rounded-lg border px-2 py-1 text-sm disabled:opacity-40" />
              </div>
            ))}
          </div>
          <button type="button" onClick={save} disabled={saving}
            className="rounded-xl bg-blue-600 px-5 py-2.5 text-sm font-bold text-white disabled:opacity-60">
            {saving ? t('جارٍ الحفظ...') : t('حفظ')}
          </button>
        </div>
      )}
    </div>
  )
}

export default function AdminDoctorsEditor({ headers, onMessage }) {
  const { t } = useLanguage()
  const [doctors, setDoctors] = useState([])
  const [loading, setLoading] = useState(true)
  const [search, setSearch] = useState('')

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const res = await fetch('/api/admin/doctors', { headers })
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      const data = await res.json()
      setDoctors(data.doctors || [])
    } catch {
      onMessage(t('تعذر تحميل قائمة الأطباء'), 'error')
    } finally {
      setLoading(false)
    }
  }, [headers, onMessage, t])

  useEffect(() => { load() }, [load])

  const filtered = doctors.filter(d =>
    !search || d.name.includes(search) || (d.specialization || '').includes(search))

  return (
    <div className="space-y-4">
      <div className="rounded-2xl border border-gray-100 bg-white p-4 shadow-sm">
        <p className="text-sm text-gray-600">
          {t('سعر الكشف وأيام التوفر لكل طبيب في الدليل. الطبيب الذي له أيام توفر يظهر للمرضى «متاح للحجز»، وغيره «تواصل مع العيادة».')}
        </p>
        <input value={search} onChange={e => setSearch(e.target.value)}
          placeholder={t('ابحث باسم الطبيب أو التخصص')} aria-label={t('بحث في الأطباء')}
          className="mt-3 w-full rounded-xl border border-gray-200 px-3 py-2.5 text-sm outline-none focus:border-blue-400" />
      </div>
      {loading
        ? <p className="py-8 text-center text-sm text-gray-500">{t('جارٍ التحميل...')}</p>
        : filtered.map(doctor => (
            <DoctorRow key={doctor.id} doctor={doctor} headers={headers} onMessage={onMessage} />
          ))}
      {!loading && filtered.length === 0 && (
        <p className="py-8 text-center text-sm text-gray-500">{t('لا توجد نتائج مطابقة')}</p>
      )}
    </div>
  )
}
