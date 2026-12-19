import { useEffect, useState } from 'react'
import { useLanguage } from '../contexts/LanguageContext'
import { Loader2, MapPin, Navigation, RotateCcw } from 'lucide-react'
import {
  accuracyQuality, getAccuratePosition, loadManualLocation, reverseGeocodePlace, saveManualLocation,
} from '../lib/location'

/**
 * زر «تحديد موقعي بدقة» + عرض دقة القراءة بالمتر + تصحيح يدوي اختياري.
 * - قراءات متكررة بدقة عالية واختيار الأدق (lib/location).
 * - لو الدقة ضعيفة: رسالة صادقة وطلب تفعيل GPS وإعادة المحاولة،
 *   بلا مدينة واثقة غلط (لا نستنتج مدينة المستخدم من أقرب منشأة).
 * - التصحيح اليدوي (محافظة/مدينة) يُحفظ على الجهاز فقط.
 * Props: onCoords({lat,lng,accuracy}), onManual({governorate,city}),
 *        showManual, compact, buttonClassName
 */
export default function LocationBar({
  onCoords, onManual, showManual = false, buttonClassName = '',
}) {
  const { t, lang } = useLanguage()
  const [state, setState] = useState('idle') // idle|locating|done|error
  const [reading, setReading] = useState(null)
  const [error, setError] = useState('')
  const [metadata, setMetadata] = useState({ governorates: [], cities: [], cities_by_governorate: {} })
  const [manual, setManual] = useState(() => loadManualLocation() || { governorate: '', city: '' })
  const [placeName, setPlaceName] = useState(() => {
    const saved = loadManualLocation()
    return saved ? [saved.city, saved.governorate].filter(Boolean).join('، ') : ''
  })

  useEffect(() => {
    if (!showManual) return
    fetch('/api/facilities/metadata')
      .then(r => (r.ok ? r.json() : null))
      .then(data => data && setMetadata(data))
      .catch(() => {})
  }, [showManual])

  const locate = async () => {
    setState('locating'); setError(''); setReading(null); setPlaceName('')
    try {
      const best = await getAccuratePosition({ onProgress: r => setReading(r) })
      setReading(best); setState('done')
      if (onCoords) onCoords(best)
      // اسم المكان يصل بعد الترتيب بالمسافة، فلا يعطّل تحديد الموقع.
      reverseGeocodePlace(best.lat, best.lng, lang).then(name => { if (name) setPlaceName(name) })
    } catch (err) {
      setState('error')
      setError(err?.code === 'denied'
        ? t('رفضت إذن الموقع — فعّله من إعدادات المتصفح، أو اختر محافظتك ومدينتك يدويًا.')
        : err?.code === 'unsupported'
          ? t('المتصفح لا يدعم تحديد الموقع — اختر محافظتك ومدينتك يدويًا.')
          : t('تعذر تحديد موقعك بدقة. فعّل GPS واخرج لمكان مفتوح ثم أعد المحاولة، أو اختر يدويًا.'))
    }
  }

  const applyManual = next => {
    setManual(next)
    saveManualLocation(next)
    setPlaceName([next.city, next.governorate].filter(Boolean).join('، '))
    if (onManual) onManual(next)
  }

  const quality = reading ? accuracyQuality(reading.accuracy) : null
  const cities = manual.governorate && metadata.cities_by_governorate?.[manual.governorate]
    ? metadata.cities_by_governorate[manual.governorate]
    : metadata.cities || []

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" onClick={locate} disabled={state === 'locating'}
          className={buttonClassName || 'flex items-center gap-1.5 rounded-xl bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60'}>
          {state === 'locating'
            ? <Loader2 className="h-4 w-4 animate-spin" />
            : <Navigation className="h-4 w-4" />}
          {state === 'locating' ? t('جاري تحديد موقعك بدقة…') : t('تحديد موقعي بدقة')}
        </button>
        {(state === 'done' || state === 'error') && (
          <button type="button" onClick={locate}
            className="flex items-center gap-1 rounded-xl border border-gray-200 bg-white px-3 py-2 text-xs font-medium text-gray-700 hover:bg-gray-50">
            <RotateCcw className="h-3.5 w-3.5" />{t('إعادة المحاولة')}
          </button>
        )}
        {(placeName || (reading && state === 'done')) && (
          <span className="flex items-center gap-1 text-xs font-semibold text-ink">
            <MapPin className="h-3.5 w-3.5 shrink-0 text-brand" />
            {placeName ? t('موقعك: {place}', { place: placeName }) : t('تم تحديد موقعك')}
          </span>
        )}
        {reading && (
          <span className={`text-xs font-medium ${quality === 'weak' ? 'text-amber-700' : 'text-emerald-700'}`}>
            {t('دقة موقعك ±{accuracy} متر', { accuracy: Math.round(reading.accuracy) })}
            {quality === 'good' && <> · {t('دقة ممتازة')}</>}
            {quality === 'medium' && <> · {t('دقة متوسطة')}</>}
          </span>
        )}
      </div>
      {state === 'locating' && (
        <p className="text-xs text-gray-500">{t('نأخذ أكثر من قراءة ونختار الأدق — فعّل GPS وانتظر ثواني.')}</p>
      )}
      {reading && quality === 'weak' && state === 'done' && (
        <p className="rounded-xl bg-amber-50 px-3 py-2 text-xs text-amber-800">
          {t('دقة الموقع ضعيفة، فالترتيب بالمسافة تقريبي وقد تظهر أماكن من مدينة مجاورة. فعّل GPS واخرج لمكان مفتوح ثم أعد المحاولة، أو صحّح محافظتك ومدينتك يدويًا.')}
        </p>
      )}
      {error && <p className="rounded-xl bg-amber-50 px-3 py-2 text-xs text-amber-800">{error}</p>}
      {showManual && (
        <div className="flex flex-wrap items-center gap-2">
          <span className="flex items-center gap-1 text-xs font-medium text-gray-600">
            <MapPin className="h-3.5 w-3.5" />{t('أو صحّح موقعك يدويًا:')}
          </span>
          <select value={manual.governorate}
            onChange={e => applyManual({ governorate: e.target.value, city: '' })}
            className="rounded-lg border border-gray-200 px-2 py-1.5 text-xs">
            <option value="">{t('كل المحافظات')}</option>
            {(metadata.governorates || []).map(g => <option key={g} value={g}>{g}</option>)}
          </select>
          <select value={manual.city}
            onChange={e => applyManual({ ...manual, city: e.target.value })}
            className="rounded-lg border border-gray-200 px-2 py-1.5 text-xs">
            <option value="">{t('كل المدن')}</option>
            {cities.map(c => <option key={c} value={c}>{c}</option>)}
          </select>
          {(manual.governorate || manual.city) && (
            <span className="text-xs text-gray-500">{t('اختيارك اليدوي محفوظ على جهازك.')}</span>
          )}
        </div>
      )}
    </div>
  )
}
