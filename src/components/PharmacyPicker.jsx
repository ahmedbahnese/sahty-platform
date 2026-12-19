import { useState, useEffect, useCallback } from 'react'
import { useLanguage } from '../contexts/LanguageContext'
import { Building2, MapPin, Search, Star } from 'lucide-react'
import { accuracyQuality, formatDistance, getAccuratePosition, reverseGeocodePlace } from '../lib/location'

const API = '/api'

/**
 * اختيار صيدلية مشتركة/منصة معتمدة: بحث بالاسم أو المدينة، أو الأقرب
 * للموقع (ترتيب بالمسافة لمن سجّلت إحداثياتها فقط — رسالة صادقة لو لا).
 */
export default function PharmacyPicker({ token, value, onChange }) {
  const { t, lang } = useLanguage()
  const [pharmacies, setPharmacies] = useState(null) // null = جاري التحميل
  const [search, setSearch] = useState('')
  const [nearest, setNearest] = useState(false)
  const [locating, setLocating] = useState(false)
  const [locationNote, setLocationNote] = useState('')

  const authHeaders = useCallback(
    () => ({ Authorization: `Bearer ${token || localStorage.getItem('token')}` }),
    [token],
  )

  const load = useCallback((coords) => {
    const params = coords ? `?lat=${coords.lat}&lng=${coords.lng}` : ''
    fetch(`${API}/pharmacies/providers${params}`, { headers: authHeaders() })
      .then(r => (r.ok ? r.json() : []))
      .then(d => setPharmacies(Array.isArray(d) ? d : []))
      .catch(() => setPharmacies([]))
  }, [authHeaders])

  useEffect(() => { load() }, [load])

  const findNearest = async () => {
    setLocating(true); setLocationNote('')
    try {
      const best = await getAccuratePosition()
      setNearest(true)
      load({ lat: best.lat, lng: best.lng })
      const place = await reverseGeocodePlace(best.lat, best.lng, lang)
      const placeText = place ? `${t('موقعك: {place}', { place })} · ` : `${t('تم تحديد موقعك')} · `
      setLocationNote(placeText + (accuracyQuality(best.accuracy) === 'weak'
        ? t('دقة موقعك ضعيفة (±{accuracy} متر) فالترتيب بالمسافة تقريبي — فعّل GPS وأعد المحاولة.', { accuracy: Math.round(best.accuracy) })
        : t('مرتبة بالمسافة الفعلية من موقعك (دقة ±{accuracy} متر) — المحددة موقعها أولًا.', { accuracy: Math.round(best.accuracy) })))
    } catch (err) {
      setLocationNote(err?.code === 'denied'
        ? t('رفضت إذن الموقع — فعّله من إعدادات المتصفح، أو ابحث بالاسم أو المدينة.')
        : t('تعذر تحديد الموقع بدقة. فعّل GPS وأعد المحاولة، أو ابحث بالاسم أو المدينة.'))
    } finally {
      setLocating(false)
    }
  }

  const query = search.trim().toLowerCase()
  const visible = (pharmacies || []).filter(p =>
    !query || `${p.name} ${p.city || ''} ${p.address || ''}`.toLowerCase().includes(query))
  const anyDistance = visible.some(p => p.distance_km != null)

  return (
    <div>
      <div className="mb-1 flex items-center justify-between gap-2">
        <label className="flex items-center gap-1 text-sm font-medium text-gray-700">
          <Building2 size={13} /> {t('الصيدلية المشتركة *')}
        </label>
        <button type="button" onClick={findNearest} disabled={locating}
          className="flex items-center gap-1 rounded-lg border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-xs font-medium text-emerald-700 hover:bg-emerald-100 disabled:opacity-60">
          <MapPin size={12} />
          {locating ? t('جاري تحديد موقعك بدقة…') : t('تحديد موقعي بدقة')}
        </button>
      </div>

      {pharmacies === null ? (
        <p className="text-sm text-gray-500">{t('جاري تحميل الصيدليات…')}</p>
      ) : pharmacies.length === 0 ? (
        <div className="bg-amber-50 text-amber-800 rounded-xl p-3 text-sm space-y-2">
          <p>{t('لا توجد صيدليات مسجلة على المنصة حالياً.')}</p>
          <a className="inline-block font-semibold text-emerald-700 hover:underline" href="/pharmacies">
            {t('تصفح دليل الصيدليات للاتصال أو واتساب')}
          </a>
        </div>
      ) : (
        <>
          <div className="relative mb-2">
            <Search size={14} className="absolute top-1/2 -translate-y-1/2 start-3 text-gray-400" />
            <input value={search} onChange={e => setSearch(e.target.value)}
              placeholder={t('ابحث باسم الصيدلية أو المدينة…')}
              className="w-full border border-gray-200 rounded-lg ps-9 pe-3 py-2 text-sm focus:ring-2 focus:ring-emerald-500 outline-none" />
          </div>
          <div className="space-y-2 max-h-56 overflow-y-auto">
            {visible.length === 0 && (
              <p className="text-sm text-gray-500 py-2">{t('لا توجد صيدلية مطابقة لبحثك.')}</p>
            )}
            {visible.map(p => (
              <label key={p.id}
                className={`flex items-start gap-3 p-3 rounded-xl border-2 cursor-pointer transition-colors ${String(value) === String(p.id) ? 'border-emerald-500 bg-emerald-50' : 'border-gray-200 hover:border-gray-300'}`}>
                <input type="radio" name="platform_pharmacy" value={p.id}
                  checked={String(value) === String(p.id)}
                  onChange={() => onChange(String(p.id), p)}
                  className="mt-1 accent-emerald-600" />
                <span className="min-w-0">
                  <span className="block text-sm font-medium text-gray-800 break-words">{p.name}</span>
                  <span className="mt-0.5 flex flex-wrap items-center gap-2 text-xs">
                    {p.rating_summary?.count > 0 ? (
                      <span className="inline-flex items-center gap-1 font-bold" style={{ color: 'var(--text)' }}>
                        <Star className="h-3.5 w-3.5" style={{ color: 'var(--warning, #d97706)', fill: 'var(--warning, #d97706)' }} />
                        {p.rating_summary.average} ({p.rating_summary.count})
                      </span>
                    ) : (
                      <span style={{ color: 'var(--text-muted)' }}>{t('لا تقييمات بعد')}</span>
                    )}
                    {p.user_id && (
                      <a href={`/providers/pharmacy/${p.user_id}`} target="_blank" rel="noreferrer"
                        onClick={(e) => e.stopPropagation()}
                        className="font-bold hover:underline" style={{ color: 'var(--brand)' }}>
                        {t('صفحة الصيدلية وتقييماتها')}
                      </a>
                    )}
                  </span>
                  <span className="block text-xs text-gray-500 break-words">
                    {[p.city, p.address].filter(Boolean).join(' — ')}
                    {p.distance_km != null
                      ? <> · {t('على بعد {distance}', { distance: formatDistance(p.distance_km, t) })}</>
                      : nearest && <> · {t('المسافة غير محددة — العنوان فقط')}</>}
                  </span>
                </span>
              </label>
            ))}
          </div>
          {nearest && !anyDistance && (
            <p className="text-xs text-amber-700 mt-1">
              {t('الصيدليات المشتركة لم تسجّل إحداثيات موقعها بعد، فلا يمكن ترتيبها بالمسافة — اختر بالاسم أو المدينة.')}
            </p>
          )}
        </>
      )}
      {locationNote && <p className="text-xs text-amber-700 mt-1">{locationNote}</p>}
    </div>
  )
}
