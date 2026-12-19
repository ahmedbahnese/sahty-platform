import { useEffect, useState } from 'react'
import { useLanguage } from '../contexts/LanguageContext'
import { Loader2, MapPin, Navigation } from 'lucide-react'
import { accuracyQuality, getAccuratePosition, isInEgypt, reverseGeocodePlace } from '../lib/location'

/**
 * موقع المنشأة الدقيق (صيدلية/معمل/أشعة/مستشفى صغيرة):
 * - زر «تحديد موقعي الحالي» وأنت داخل المنشأة (قراءات متكررة، الأدق).
 * - دبوس على خريطة OpenStreetMap المجانية يُضبط بأزرار تحريك دقيقة
 *   (الخريطة المضمّنة المجانية لا تدعم سحب الدبوس مباشرة).
 * - أو إدخال خط العرض/الطول يدويًا، مع تحقق أن النقطة داخل مصر.
 * Props: value {latitude, longitude, accuracy_m}, onChange(next)
 */
export default function FacilityLocationField({ value, onChange }) {
  const { t, lang } = useLanguage()
  const [locating, setLocating] = useState(false)
  const [note, setNote] = useState('')
  const [placeName, setPlaceName] = useState('')
  const lat = value?.latitude != null && value.latitude !== '' ? Number(value.latitude) : null
  const lng = value?.longitude != null && value.longitude !== '' ? Number(value.longitude) : null
  const valid = lat != null && lng != null && isInEgypt(lat, lng)
  const invalid = lat != null && lng != null && !valid

  // اسم مكان المنشأة يتحدث مع التحديد أو تحريك الدبوس أو الإدخال اليدوي.
  useEffect(() => {
    if (!valid) { setPlaceName(''); return undefined }
    let cancelled = false
    const timer = setTimeout(() => {
      reverseGeocodePlace(lat, lng, lang).then(name => { if (!cancelled) setPlaceName(name || '') })
    }, 700)
    return () => { cancelled = true; clearTimeout(timer) }
  }, [valid, lat, lng, lang])

  const emit = (nextLat, nextLng, accuracy) => {
    if (onChange) onChange({
      latitude: nextLat, longitude: nextLng,
      accuracy_m: accuracy ?? value?.accuracy_m ?? null,
    })
  }

  const locateHere = async () => {
    setLocating(true); setNote('')
    try {
      const best = await getAccuratePosition()
      if (!isInEgypt(best.lat, best.lng)) {
        setNote(t('القراءة خارج مصر — تأكد أنك داخل المنشأة ثم أعد المحاولة.'))
        return
      }
      emit(Number(best.lat.toFixed(6)), Number(best.lng.toFixed(6)), Math.round(best.accuracy))
      setNote(accuracyQuality(best.accuracy) === 'weak'
        ? t('تم التحديد لكن الدقة ضعيفة (±{accuracy} متر). قرّب من باب المنشأة وأعد المحاولة أو حرّك الدبوس.', { accuracy: Math.round(best.accuracy) })
        : t('تم تحديد موقع المنشأة بدقة ±{accuracy} متر.', { accuracy: Math.round(best.accuracy) }))
    } catch (err) {
      setNote(err?.code === 'denied'
        ? t('رفضت إذن الموقع — فعّله من إعدادات المتصفح وأنت داخل المنشأة.')
        : t('تعذر تحديد الموقع. فعّل GPS وأعد المحاولة، أو أدخل الإحداثيات يدويًا.'))
    } finally {
      setLocating(false)
    }
  }

  // تحريك الدبوس: 0.0001 درجة ≈ 11 مترًا شمالًا/جنوبًا.
  const nudge = (dLat, dLng) => {
    if (!valid) return
    emit(Number((lat + dLat).toFixed(6)), Number((lng + dLng).toFixed(6)), null)
  }

  const delta = 0.004
  const mapSrc = valid
    ? `https://www.openstreetmap.org/export/embed.html?bbox=${lng - delta}%2C${lat - delta}%2C${lng + delta}%2C${lat + delta}&layer=mapnik&marker=${lat}%2C${lng}`
    : null

  return (
    <div className="rounded-2xl border border-emerald-100 bg-emerald-50/50 p-4 space-y-3">
      <div>
        <p className="flex items-center gap-1.5 text-sm font-semibold text-gray-800">
          <MapPin className="h-4 w-4 text-emerald-600" />
          {t('الموقع الدقيق للمنشأة على الخريطة')}
        </p>
        <p className="mt-1 text-xs text-gray-600">
          {t('به يظهر ترتيبك للمرضى بالمسافة الفعلية من الشارع، لا بالمدينة فقط. حدّده وأنت داخل المنشأة.')}
        </p>
      </div>
      <button type="button" onClick={locateHere} disabled={locating}
        className="flex items-center gap-1.5 rounded-xl bg-emerald-600 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-700 disabled:opacity-60">
        {locating ? <Loader2 className="h-4 w-4 animate-spin" /> : <Navigation className="h-4 w-4" />}
        {locating ? t('جاري تحديد الموقع بدقة…') : t('تحديد موقعي الحالي')}
      </button>
      {note && <p className="text-xs text-gray-700">{note}</p>}
      <div className="grid grid-cols-2 gap-2">
        <label className="text-xs text-gray-600">
          {t('خط العرض (Latitude)')}
          <input type="number" step="0.000001" dir="ltr" value={value?.latitude ?? ''}
            onChange={e => emit(e.target.value === '' ? null : Number(e.target.value), lng, null)}
            placeholder="30.044420"
            className="mt-1 w-full rounded-lg border border-gray-200 bg-white px-2 py-1.5 text-sm" />
        </label>
        <label className="text-xs text-gray-600">
          {t('خط الطول (Longitude)')}
          <input type="number" step="0.000001" dir="ltr" value={value?.longitude ?? ''}
            onChange={e => emit(lat, e.target.value === '' ? null : Number(e.target.value), null)}
            placeholder="31.235712"
            className="mt-1 w-full rounded-lg border border-gray-200 bg-white px-2 py-1.5 text-sm" />
        </label>
      </div>
      {invalid && (
        <p className="text-xs font-medium text-red-600">
          {t('هذه الإحداثيات خارج مصر — راجع الأرقام أو حدّد موقعك الحالي.')}
        </p>
      )}
      {valid && (
        <>
          <p className="flex items-center gap-1 text-xs font-semibold text-ink">
            <MapPin className="h-3.5 w-3.5 shrink-0 text-brand" />
            {placeName ? t('مكان المنشأة: {place}', { place: placeName }) : t('تم تحديد موقعك')}
          </p>
          <p className="text-xs font-medium text-emerald-700">
            {t('الموقع الدقيق محدد ✓')}
            {value?.accuracy_m != null && <> · {t('دقة القراءة ±{accuracy} متر', { accuracy: value.accuracy_m })}</>}
          </p>
          <iframe title={t('خريطة موقع المنشأة')} src={mapSrc} loading="lazy"
            className="h-56 w-full rounded-xl border border-gray-200" />
          <div className="flex flex-wrap items-center gap-1.5 text-xs">
            <span className="text-gray-600">{t('حرّك الدبوس بدقة:')}</span>
            <button type="button" onClick={() => nudge(0.0001, 0)} className="rounded-lg border border-gray-200 bg-white px-2 py-1 hover:bg-gray-50">{t('شمالًا')}</button>
            <button type="button" onClick={() => nudge(-0.0001, 0)} className="rounded-lg border border-gray-200 bg-white px-2 py-1 hover:bg-gray-50">{t('جنوبًا')}</button>
            <button type="button" onClick={() => nudge(0, 0.0001)} className="rounded-lg border border-gray-200 bg-white px-2 py-1 hover:bg-gray-50">{t('شرقًا')}</button>
            <button type="button" onClick={() => nudge(0, -0.0001)} className="rounded-lg border border-gray-200 bg-white px-2 py-1 hover:bg-gray-50">{t('غربًا')}</button>
            <a href={`https://www.google.com/maps?q=${lat},${lng}`} target="_blank" rel="noopener noreferrer"
              className="text-emerald-700 hover:underline">{t('فتح في خرائط جوجل للتحقق')}</a>
          </div>
        </>
      )}
      {!valid && !invalid && (
        <p className="text-xs text-amber-700">
          {t('الموقع الدقيق غير محدد بعد — ستظهر المنشأة بعد المنشآت المحددة موقعها عند الترتيب بالأقرب.')}
        </p>
      )}
    </div>
  )
}
