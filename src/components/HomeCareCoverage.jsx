import { useCallback, useEffect, useState } from 'react'
import { useLanguage } from '../contexts/LanguageContext'

const card = {
  background: 'var(--surface)', border: '1px solid var(--border)',
  color: 'var(--text)',
}
const inputStyle = {
  background: 'var(--surface)', border: '1px solid var(--border)',
  color: 'var(--text)',
}
const muted = { color: 'var(--text-muted)' }
const primaryBtn = {
  background: 'var(--brand)', color: 'var(--brand-contrast)',
}
const ghostBtn = {
  background: 'var(--surface-2)', color: 'var(--text)',
  border: '1px solid var(--border)',
}

/** تغطية هندسية لمقدم الرعاية المنزلية: محافظة/مدينة من قائمة
 * مغلقة موحدة + نطاق اختياري 1–30كم بمركز داخل نفس المحافظة.
 * لا استقبال طلبات جديدة قبل اكتمالها، وتعديلها لا يؤثر على
 * طلبات قائمة. الإحداثيات الخام لصاحبها فقط ولا تظهر للمرضى. */
export default function HomeCareCoverage({ api, notify, fail }) {
  const { t } = useLanguage()
  const [status, setStatus] = useState(null)
  const [options, setOptions] = useState(null)
  const [rows, setRows] = useState([])
  const [saving, setSaving] = useState(false)
  const [locating, setLocating] = useState(null)

  const load = useCallback(() => {
    api('/api/provider/home-care-coverage')
      .then((data) => {
        setStatus(data)
        setOptions(data.options)
        setRows((data.coverage || []).map((row) => ({
          governorate: row.governorate, city: row.city,
          radius_km: row.radius_km ?? '',
          center_lat: row.center_lat ?? '',
          center_lng: row.center_lng ?? '',
          is_active: row.is_active,
        })))
      })
      .catch(fail)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api])
  useEffect(load, [load])

  const setRow = (index, patch) => setRows((old) => old.map(
    (row, i) => (i === index ? { ...row, ...patch } : row)))

  const addRow = () => setRows((old) => [...old, {
    governorate: '', city: '', radius_km: '',
    center_lat: '', center_lng: '', is_active: true,
  }])

  const locateMe = (index) => {
    if (!navigator.geolocation) {
      fail(new Error(t('المتصفح لا يدعم تحديد الموقع — اكتب إحداثيات المركز يدويًا.')))
      return
    }
    setLocating(index)
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setLocating(null)
        setRow(index, {
          center_lat: pos.coords.latitude.toFixed(6),
          center_lng: pos.coords.longitude.toFixed(6),
        })
      },
      () => {
        setLocating(null)
        fail(new Error(t('تعذر تحديد موقعك — اكتب إحداثيات المركز يدويًا أو فعّل إذن الموقع.')))
      },
      { enableHighAccuracy: true, timeout: 15000 })
  }

  const save = async () => {
    setSaving(true)
    try {
      const data = await api('/api/provider/home-care-coverage', {
        method: 'PUT',
        body: JSON.stringify({
          coverage: rows.map((row) => ({
            governorate: row.governorate, city: row.city,
            radius_km: row.radius_km === '' ? null
              : Number(row.radius_km),
            center_lat: row.center_lat === '' ? null
              : Number(row.center_lat),
            center_lng: row.center_lng === '' ? null
              : Number(row.center_lng),
            is_active: row.is_active !== false,
          })),
        }),
      })
      setStatus(data)
      notify(data.message || 'تم حفظ التغطية الهندسية')
      load()
    } catch (err) { fail(err) } finally { setSaving(false) }
  }

  if (!status || !options) {
    return <p className="text-sm" style={muted}>{t('جارٍ التحميل…')}</p>
  }
  return (
    <section className="mt-4 rounded-2xl p-4 shadow-sm sm:p-6"
      style={card} aria-label={t('التغطية الهندسية للرعاية المنزلية')}>
      <h2 className="text-lg font-black">
        {t('التغطية الهندسية للرعاية المنزلية')}
      </h2>
      <p role="status" className="mt-2 break-words text-sm font-bold">
        {t(status.message_ar)}
      </p>
      <p className="mt-1 break-words text-sm" style={muted}>
        {t(options.note_ar)}
      </p>
      <div className="mt-4 space-y-4">
        {rows.map((row, index) => (
          <div key={index}
            className="rounded-xl p-3" style={ghostBtn}>
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="block min-w-0 text-sm font-semibold">
                {t('المحافظة')}
                <select value={row.governorate}
                  onChange={(e) => setRow(index, {
                    governorate: e.target.value, city: '',
                  })}
                  className="mt-1 min-h-11 w-full rounded-xl px-3 py-2.5 text-sm"
                  style={inputStyle}>
                  <option value="">{t('اختر المحافظة')}</option>
                  {options.governorates.map((gov) => (
                    <option key={gov} value={gov}>{t(gov)}</option>
                  ))}
                </select>
              </label>
              <label className="block min-w-0 text-sm font-semibold">
                {t('المدينة')}
                <select value={row.city}
                  onChange={(e) => setRow(index,
                    { city: e.target.value })}
                  className="mt-1 min-h-11 w-full rounded-xl px-3 py-2.5 text-sm"
                  style={inputStyle}>
                  <option value="">{t('اختر المدينة')}</option>
                  {(options.cities_by_governorate[row.governorate]
                    || []).map((city) => (
                      <option key={city} value={city}>{t(city)}</option>
                    ))}
                </select>
              </label>
              <label className="block min-w-0 text-sm font-semibold">
                {t('نطاق التغطية بالكيلومتر (اختياري 1–30)')}
                <input type="number" min="1" max="30" step="0.5"
                  value={row.radius_km}
                  onChange={(e) => setRow(index,
                    { radius_km: e.target.value })}
                  className="mt-1 min-h-11 w-full rounded-xl px-3 py-2.5 text-sm"
                  style={inputStyle} />
              </label>
              <div className="flex flex-wrap items-end gap-2">
                <button type="button"
                  onClick={() => locateMe(index)}
                  className="min-h-11 rounded-xl px-3 text-sm font-bold"
                  style={ghostBtn}>
                  {locating === index
                    ? t('جارٍ تحديد الموقع…')
                    : t('استخدم موقعي الحالي كمركز')}
                </button>
                <button type="button"
                  onClick={() => setRows((old) => old.filter(
                    (_, i) => i !== index))}
                  className="min-h-11 rounded-xl px-3 text-sm font-bold"
                  style={ghostBtn}>
                  {t('حذف منطقة التغطية')}
                </button>
              </div>
              <label className="block min-w-0 text-sm font-semibold">
                {t('خط عرض مركز التغطية')}
                <input type="number" step="any" dir="ltr"
                  value={row.center_lat}
                  onChange={(e) => setRow(index,
                    { center_lat: e.target.value })}
                  className="mt-1 min-h-11 w-full rounded-xl px-3 py-2.5 text-sm"
                  style={inputStyle} />
              </label>
              <label className="block min-w-0 text-sm font-semibold">
                {t('خط طول مركز التغطية')}
                <input type="number" step="any" dir="ltr"
                  value={row.center_lng}
                  onChange={(e) => setRow(index,
                    { center_lng: e.target.value })}
                  className="mt-1 min-h-11 w-full rounded-xl px-3 py-2.5 text-sm"
                  style={inputStyle} />
              </label>
            </div>
            <p className="mt-2 break-words text-xs" style={muted}>
              {t('المركز لازم يكون داخل نفس المحافظة، والنطاق يوسّع داخل المحافظة فقط. إحداثياتك الخام لا تظهر للمرضى — المسافة تُحسب خادميًا.')}
            </p>
          </div>
        ))}
      </div>
      <div className="mt-4 flex flex-wrap gap-2">
        <button type="button" onClick={addRow}
          className="min-h-11 rounded-xl px-4 text-sm font-bold"
          style={ghostBtn}>
          {t('إضافة منطقة تغطية')}
        </button>
        <button type="button" onClick={save} disabled={saving}
          className="min-h-11 rounded-xl px-5 text-sm font-bold disabled:opacity-60"
          style={primaryBtn}>
          {saving ? t('جارٍ الحفظ…') : t('حفظ التغطية الهندسية')}
        </button>
      </div>
    </section>
  )
}
