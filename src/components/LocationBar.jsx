import { useEffect, useId, useState } from 'react'
import { useLanguage } from '../contexts/LanguageContext'
import { Loader2, MapPin, Navigation, RotateCcw, X } from 'lucide-react'
import {
  accuracyQuality, getAccuratePosition, loadManualLocation,
  matchPlaceOption, resolveManualLocation, reverseGeocodePlace,
  saveManualLocation,
} from '../lib/location'

/**
 * زر «تحديد موقعي بدقة» + عرض دقة القراءة بالمتر + إدخال يدوي
 * بالكتابة (محافظة/مدينة مع اقتراحات autocomplete).
 * - قراءات متكررة بدقة عالية واختيار الأدق (lib/location).
 * - لو الدقة ضعيفة: رسالة صادقة وطلب تفعيل GPS وإعادة المحاولة،
 *   بلا مدينة واثقة غلط (لا نستنتج مدينة المستخدم من أقرب منشأة).
 * - الإدخال اليدوي كتابة لا قائمة إجبارية: اكتب واختر من
 *   الاقتراحات أو اكتب بحرية؛ يُحفظ على الجهاز عند اختيار
 *   اقتراح أو مغادرة الحقل أو Enter — لا أثناء كل حرف حتى لا
 *   تتصفّى النتائج بنص ناقص.
 * Props: onCoords({lat,lng,accuracy}), onManual({governorate,city}),
 *        showManual, buttonClassName
 */
export default function LocationBar({
  onCoords, onManual, showManual = false, buttonClassName = '',
}) {
  const { t, lang } = useLanguage()
  const uid = useId().replace(/[^a-zA-Z0-9_-]/g, '')
  const [state, setState] = useState('idle') // idle|locating|done|error
  const [reading, setReading] = useState(null)
  const [error, setError] = useState('')
  const [metadata, setMetadata] = useState({ governorates: [], cities: [], cities_by_governorate: {} })
  const [manual, setManual] = useState(() => loadManualLocation() || { governorate: '', city: '' })
  const [savedManual, setSavedManual] = useState(() => loadManualLocation() || { governorate: '', city: '' })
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

  // حفظ الإدخال اليدوي وإبلاغ الصفحة — بعد توحيد الاسم الرسمي
  // عند مطابقة اقتراح، وبقاء الكتابة الحرة كما هي.
  const commitManual = (draft) => {
    const next = resolveManualLocation(draft, metadata)
    setManual(next)
    setSavedManual(next)
    saveManualLocation(next)
    setPlaceName([next.city, next.governorate].filter(Boolean).join('، '))
    if (onManual) onManual(next)
    return next
  }

  const cityBelongsTo = (governorate, city) => {
    const cities = metadata.cities_by_governorate?.[governorate]
    return !cities || !city || Boolean(matchPlaceOption(city, cities))
  }

  const changeGovernorate = (value) => {
    const next = { governorate: value, city: manual.city }
    setManual(next)
    // اختيار اقتراح كامل يحفظ فورًا؛ مدينة لا تتبع المحافظة
    // الجديدة تُفرَّغ بدل بقاء زوج متناقض محفوظ.
    const canonical = matchPlaceOption(value, metadata.governorates || [])
    if (canonical) {
      commitManual({
        governorate: canonical,
        city: cityBelongsTo(canonical, manual.city) ? manual.city : '',
      })
    } else if (!value.trim()) {
      commitManual({ governorate: '', city: manual.city })
    }
  }

  const changeCity = (value) => {
    const next = { governorate: manual.governorate, city: value }
    setManual(next)
    const cities = manual.governorate
      && metadata.cities_by_governorate?.[manual.governorate]
      ? metadata.cities_by_governorate[manual.governorate]
      : metadata.cities || []
    if (matchPlaceOption(value, cities) || !value.trim()) commitManual(next)
  }

  const blurGovernorate = () => {
    if (manual.governorate === savedManual.governorate) return
    const resolved = resolveManualLocation(manual, metadata)
    commitManual({
      governorate: resolved.governorate,
      city: cityBelongsTo(resolved.governorate, manual.city)
        ? manual.city : '',
    })
  }

  const blurCity = () => {
    if (manual.city !== savedManual.city
      || manual.governorate !== savedManual.governorate) {
      commitManual(manual)
    }
  }

  const commitOnEnter = (event, commit) => {
    if (event.key !== 'Enter') return
    // داخل نماذج الطلبات Enter لا يرسل النموذج — يحفظ الموقع فقط
    event.preventDefault()
    commit()
    event.currentTarget.blur()
  }

  const quality = reading ? accuracyQuality(reading.accuracy) : null
  const canonicalGovernorate = matchPlaceOption(
    manual.governorate, metadata.governorates || [])
  const cities = canonicalGovernorate
    && metadata.cities_by_governorate?.[canonicalGovernorate]
    ? metadata.cities_by_governorate[canonicalGovernorate]
    : metadata.cities || []
  const hasManual = Boolean(manual.governorate || manual.city
    || savedManual.governorate || savedManual.city)
  const inputClass = 'min-h-11 w-40 max-w-full rounded-lg border px-3 py-2 text-sm outline-none'
  const inputStyle = {
    borderColor: 'var(--border)',
    background: 'var(--surface)',
    color: 'var(--text)',
  }

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" onClick={locate} disabled={state === 'locating'}
          className={buttonClassName || 'flex min-h-11 items-center gap-1.5 rounded-xl px-4 py-2 text-sm font-semibold disabled:opacity-60'}
          style={buttonClassName ? undefined : { background: 'var(--brand)', color: 'var(--brand-contrast)' }}>
          {state === 'locating'
            ? <Loader2 className="h-4 w-4 animate-spin" />
            : <Navigation className="h-4 w-4" />}
          {state === 'locating' ? t('جاري تحديد موقعك بدقة…') : t('تحديد موقعي بدقة')}
        </button>
        {(state === 'done' || state === 'error') && (
          <button type="button" onClick={locate}
            className="flex min-h-11 items-center gap-1 rounded-xl border px-3 py-2 text-xs font-medium"
            style={{ borderColor: 'var(--border)', background: 'var(--surface)', color: 'var(--text)' }}>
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
          <span className="text-xs font-medium"
            style={{ color: quality === 'weak' ? 'var(--warning)' : 'var(--success)' }}>
            {t('دقة موقعك ±{accuracy} متر', { accuracy: Math.round(reading.accuracy) })}
            {quality === 'good' && <> · {t('دقة ممتازة')}</>}
            {quality === 'medium' && <> · {t('دقة متوسطة')}</>}
          </span>
        )}
      </div>
      {state === 'locating' && (
        <p className="text-xs" style={{ color: 'var(--text-muted)' }}>{t('نأخذ أكثر من قراءة ونختار الأدق — فعّل GPS وانتظر ثواني.')}</p>
      )}
      {reading && quality === 'weak' && state === 'done' && (
        <p className="rounded-xl px-3 py-2 text-xs"
          style={{ background: 'var(--warning-surface)', color: 'var(--warning)' }}>
          {t('دقة الموقع ضعيفة، فالترتيب بالمسافة تقريبي وقد تظهر أماكن من مدينة مجاورة. فعّل GPS واخرج لمكان مفتوح ثم أعد المحاولة، أو صحّح محافظتك ومدينتك يدويًا.')}
        </p>
      )}
      {error && (
        <p className="rounded-xl px-3 py-2 text-xs"
          style={{ background: 'var(--warning-surface)', color: 'var(--warning)' }}>{error}</p>
      )}
      {showManual && (
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <span className="flex items-center gap-1 text-xs font-medium" style={{ color: 'var(--text-muted)' }}>
              <MapPin className="h-3.5 w-3.5" />{t('أو صحّح موقعك يدويًا:')}
            </span>
            <label className="sr-only" htmlFor={`${uid}-governorate`}>{t('المحافظة')}</label>
            <input
              id={`${uid}-governorate`}
              type="text"
              list={`${uid}-governorates`}
              value={manual.governorate}
              onChange={e => changeGovernorate(e.target.value)}
              onBlur={blurGovernorate}
              onKeyDown={e => commitOnEnter(e, blurGovernorate)}
              placeholder={t('اكتب المحافظة…')}
              aria-label={t('المحافظة')}
              autoComplete="address-level1"
              className={inputClass}
              style={inputStyle}
            />
            <datalist id={`${uid}-governorates`}>
              {(metadata.governorates || []).map(g => <option key={g} value={g} />)}
            </datalist>
            <label className="sr-only" htmlFor={`${uid}-city`}>{t('المدينة')}</label>
            <input
              id={`${uid}-city`}
              type="text"
              list={`${uid}-cities`}
              value={manual.city}
              onChange={e => changeCity(e.target.value)}
              onBlur={blurCity}
              onKeyDown={e => commitOnEnter(e, () => commitManual(manual))}
              placeholder={t('اكتب المدينة…')}
              aria-label={t('المدينة')}
              autoComplete="address-level2"
              className={inputClass}
              style={inputStyle}
            />
            <datalist id={`${uid}-cities`}>
              {cities.map(c => <option key={c} value={c} />)}
            </datalist>
            {hasManual && (
              <button type="button"
                onClick={() => commitManual({ governorate: '', city: '' })}
                className="flex min-h-11 items-center gap-1 rounded-lg border px-3 text-xs font-bold"
                style={{ borderColor: 'var(--border)', color: 'var(--danger)', background: 'var(--surface)' }}>
                <X className="h-3.5 w-3.5" />{t('حذف الموقع اليدوي')}
              </button>
            )}
          </div>
          <p className="text-xs" style={{ color: 'var(--text-muted)' }}>
            {t('اكتب المحافظة والمدينة واختر من الاقتراحات أو اكتب بحرية — يُحفظ اختيارك على جهازك عند الاختيار أو مغادرة الحقل.')}
            {(savedManual.governorate || savedManual.city)
              ? ` ${t('اختيارك اليدوي محفوظ على جهازك.')}` : ''}
          </p>
        </div>
      )}
    </div>
  )
}
