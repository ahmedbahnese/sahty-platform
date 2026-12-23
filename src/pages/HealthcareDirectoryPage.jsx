import { useEffect, useMemo, useState } from 'react'
import { useLanguage } from '../contexts/LanguageContext'
import LocationBar from '../components/LocationBar'
import { formatDistance, loadManualLocation, saveManualLocation } from '../lib/location'
import {
  Building2, Clock3, FlaskConical, Home, Loader2, MapPin, Navigation,
  MessageCircle, Phone, Pill, Radio, Search, ShieldCheck, X,
} from 'lucide-react'

// أسماء أنواع المنشآت بالعربي للمريض — الـ API يرجع القيمة الخام
// (hospital / pharmacy / laboratory / radiology_center / blood_bank / ambulance)
const TYPE_LABELS_AR = {
  hospital: 'مستشفى',
  pharmacy: 'صيدلية',
  laboratory: 'معمل تحاليل',
  radiology_center: 'مركز أشعة',
  blood_bank: 'بنك دم',
  ambulance: 'إسعاف',
}

export function facilityTypeLabelAr(value) {
  if (!value) return 'غير متاح'
  const key = String(value).trim().toLowerCase().replace(/[\s-]+/g, '_')
  return TYPE_LABELS_AR[key] || value
}

const TYPES = [
  { value: 'Hospital', label: 'المستشفيات', icon: Building2, color: 'blue' },
  { value: 'Pharmacy', label: 'الصيدليات', icon: Pill, color: 'emerald' },
  { value: 'Laboratory', label: 'معامل التحاليل', icon: FlaskConical, color: 'amber' },
  { value: 'Radiology Center', label: 'مراكز الأشعة', icon: Radio, color: 'purple' },
  { value: 'Blood Bank', label: 'بنوك الدم', icon: ShieldCheck, color: 'rose' },
]

function DirectoryCard({ item, onDetails, nearest }) {
  const { t } = useLanguage()
  const TypeIcon = TYPES.find(type => type.value.toLowerCase().replace(/[\s-]+/g, '_') === String(item.facility_type || '').toLowerCase())?.icon || Building2
  const maps = item.google_maps_url || `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${item.name_en} ${item.full_address || ''}`)}`
  return (
    <article className="rounded-2xl border border-gray-100 bg-white p-5 shadow-sm transition hover:-translate-y-0.5 hover:shadow-md">
      <div className="flex items-start gap-3">
        <div className="rounded-xl bg-blue-50 p-3 text-blue-600"><TypeIcon className="h-5 w-5" /></div>
        <div className="min-w-0 flex-1">
          <h2 className="break-words font-bold text-gray-900">{item.name_ar}</h2>
          <p className="truncate text-xs text-gray-500">{item.name_en}</p>
        </div>
        {item.is_open !== null && item.is_open !== undefined && (
          <span className={`shrink-0 rounded-full px-2 py-1 text-xs font-semibold ${item.is_open ? 'bg-emerald-50 text-emerald-700' : 'bg-red-50 text-red-700'}`}>
            {item.is_open ? t('مفتوح الآن') : t('مغلق الآن')}
          </span>
        )}
      </div>
      <div className="mt-4 space-y-2 text-sm text-gray-600">
        <p className="flex items-start gap-2 break-words"><MapPin className="mt-0.5 h-4 w-4 shrink-0 text-gray-400" />{item.full_address || `${item.city}، ${item.governorate}`}</p>
        <p className="flex items-center gap-2 break-words"><Phone className="h-4 w-4 shrink-0 text-gray-400" /><span className="min-w-0 break-words">{item.phone_numbers || t('غير متاح')}</span></p>
        {item.working_hours && <p className="flex items-center gap-2 break-words"><Clock3 className="h-4 w-4 shrink-0 text-gray-400" /><span className="min-w-0 break-words">{item.working_hours}</span></p>}
        {item.distance_km !== null && item.distance_km !== undefined
          ? <p className="flex items-center gap-2 text-blue-600"><Navigation className="h-4 w-4" />{formatDistance(item.distance_km, t)} · {t('مسافة خط مستقيم')}</p>
          : nearest && <p className="flex items-center gap-2 text-amber-600"><Navigation className="h-4 w-4" />{t('المسافة غير محددة — العنوان فقط')}</p>}
      </div>
      {item.specialty && <p className="mt-3 line-clamp-2 break-words text-xs text-gray-500">{t('الخدمات/التخصصات:')} {item.specialty}</p>}
      <div className="mt-4 flex flex-wrap gap-2">
        {item.phone_numbers && <a href={`tel:${String(item.phone_numbers).split(/[,/]/)[0].trim()}`} className="flex-1 rounded-xl bg-blue-600 px-3 py-2 text-center text-xs font-semibold text-white hover:bg-blue-700"><Phone className="mr-1 inline h-3.5 w-3.5" />{t('اتصال')}</a>}
        {item.phone_numbers && <a href={`https://wa.me/${String(item.phone_numbers).split(/[,/]/)[0].replace(/\D/g, '').replace(/^0/, '20')}`} target="_blank" rel="noopener noreferrer" aria-label={t('واتساب')} title={t('واتساب')} className="rounded-xl border border-emerald-200 px-3 py-2 text-xs font-semibold text-emerald-700 hover:bg-emerald-50"><MessageCircle className="h-3.5 w-3.5" /></a>}
        <a href={maps} target="_blank" rel="noreferrer" className="rounded-xl border border-gray-200 px-3 py-2 text-xs text-gray-700 hover:bg-gray-50"><Navigation className="mr-1 inline h-3.5 w-3.5" />{t('الاتجاهات')}</a>
        <button onClick={() => onDetails(item)} className="rounded-xl border border-gray-200 px-3 py-2 text-xs text-gray-700 hover:bg-gray-50">{t('التفاصيل')}</button>
      </div>
    </article>
  )
}

export default function HealthcareDirectoryPage() {
  const { t } = useLanguage()
  const [type, setType] = useState('Hospital')
  const [items, setItems] = useState([])
  const [metadata, setMetadata] = useState({ governorates: [], cities: [] })
  const [search, setSearch] = useState('')
  const [governorate, setGovernorate] = useState(() => loadManualLocation()?.governorate || '')
  const [city, setCity] = useState(() => loadManualLocation()?.city || '')
  const [specialty, setSpecialty] = useState('')
  const [openNow, setOpenNow] = useState(false)
  const [nearest, setNearest] = useState(false)
  const [coords, setCoords] = useState(null)
  const [locationMessage, setLocationMessage] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [selected, setSelected] = useState(null)
  const [retryNonce, setRetryNonce] = useState(0)

  useEffect(() => {
    fetch('/api/facilities/metadata').then(response => response.ok ? response.json() : null).then(data => {
      // رد بشكل غير متوقع لا يجب أن يبيّض الصفحة: نطبّع الحقول لمصفوفات.
      if (!data || typeof data !== 'object') return
      const citiesByGovernorate = {}
      if (data.cities_by_governorate && typeof data.cities_by_governorate === 'object') {
        for (const [gov, list] of Object.entries(data.cities_by_governorate)) {
          if (Array.isArray(list)) citiesByGovernorate[gov] = list.filter(v => typeof v === 'string')
        }
      }
      setMetadata({
        governorates: Array.isArray(data.governorates) ? data.governorates.filter(v => typeof v === 'string') : [],
        cities: Array.isArray(data.cities) ? data.cities.filter(v => typeof v === 'string') : [],
        cities_by_governorate: citiesByGovernorate,
      })
    }).catch(() => {})
  }, [])

  useEffect(() => {
    // Ignore stale responses: when filters change quickly, an older
    // request can resolve after the newest one and overwrite the list
    // with another governorate's results. Only the latest request may
    // update the displayed list.
    let cancelled = false
    const params = new URLSearchParams({ type, per_page: '60' })
    if (search.trim()) params.set('search', search.trim())
    if (governorate) params.set('governorate', governorate)
    if (city) params.set('city', city)
    if (specialty.trim()) params.set('specialty', specialty.trim())
    if (openNow) params.set('open_now', '1')
    if (nearest) params.set('nearest', '1')
    if (coords) { params.set('lat', coords.lat); params.set('lng', coords.lng) }
    setLoading(true); setError(''); setItems([])
    fetch(`/api/facilities?${params}`)
      .then(response => response.ok ? response.json() : Promise.reject())
      .then(data => {
        if (cancelled) return
        // شكل غير متوقع = خطأ واضح مع إعادة محاولة، لا انهيار عرض.
        if (!data || !Array.isArray(data.facilities)) {
          setError('تعذر تحميل بيانات الدليل الطبي')
          return
        }
        setItems(data.facilities.filter(item => item && typeof item === 'object'))
        // لا نستنتج مدينة المستخدم من أقرب منشأة (قد تكون بمدينة مجاورة):
        // الترتيب بالمسافة الفعلية فقط، والدقة معلنة في شريط الموقع.
      })
      .catch(() => { if (!cancelled) setError('تعذر تحميل بيانات الدليل الطبي') })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [type, search, governorate, city, specialty, openNow, nearest, coords, t, retryNonce])

  const onPreciseCoords = reading => {
    setCoords({ lat: reading.lat, lng: reading.lng, accuracy: reading.accuracy })
    setNearest(true)
    // الموقع الدقيق يلغي فلتر المحافظة/المدينة اليدوي حتى لا يحجب الأقرب فعليًا.
    setGovernorate(''); setCity('')
    setLocationMessage(t('مرتبة بالمسافة الفعلية من موقعك — المحددة موقعها أولًا، وغير المحددة بعدها بالعنوان فقط.'))
  }
  const applyManual = (gov, cty) => {
    setGovernorate(gov); setCity(cty)
    saveManualLocation({ governorate: gov, city: cty })
    if (gov || cty) { setNearest(false); setCoords(null); setLocationMessage('') }
  }

  // When a governorate is chosen, offer only that governorate's own
  // cities/districts (metadata.cities_by_governorate); otherwise all cities.
  const cities = useMemo(() => {
    if (governorate && metadata.cities_by_governorate && metadata.cities_by_governorate[governorate]) {
      return metadata.cities_by_governorate[governorate]
    }
    return metadata.cities || []
  }, [metadata, governorate])
  const selectedType = TYPES.find(item => item.value === type)

  return (
    <div className="min-h-screen bg-gray-50 py-8">
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <header className="mb-6 rounded-3xl bg-gradient-to-l from-(--brand-ink) to-(--brand) p-6 text-white shadow-lg">
          <div className="flex flex-col justify-between gap-5 md:flex-row md:items-end">
            <div><p className="mb-2 text-sm text-blue-100">{t('صحتك في أمان')}</p><h1 className="text-3xl font-bold">{t('الدليل الطبي')}</h1><p className="mt-2 text-sm text-blue-100">{t('ابحث في قاعدة بيانات المنشآت الصحية المصرية المرفقة')}</p></div>
            <div className="rounded-2xl bg-white p-3 text-gray-800"><LocationBar onCoords={onPreciseCoords} /></div>
          </div>
        </header>
        <div className="mb-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {TYPES.map(category => { const Icon = category.icon; return <button key={category.value} onClick={() => setType(category.value)} className={`flex items-center gap-3 rounded-2xl border p-4 text-right transition ${type === category.value ? 'border-blue-500 bg-blue-50 text-blue-700 shadow-sm' : 'border-gray-100 bg-white text-gray-700 hover:border-blue-200'}`}><Icon className="h-5 w-5" /><span className="font-semibold">{t(category.label)}</span></button> })}
        </div>
        <section className="mb-6 rounded-2xl border border-gray-100 bg-white p-4 shadow-sm">
          <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-5">
            <label className="relative lg:col-span-2"><Search className="absolute right-3 top-3 h-4 w-4 text-gray-400" /><input value={search} onChange={event => setSearch(event.target.value)} placeholder={t('ابحث في {type}...', { type: t(selectedType?.label || 'الدليل') })} className="w-full rounded-xl border border-gray-200 py-2.5 pr-10 pl-3 text-sm outline-none focus:border-blue-400" /></label>
            <select value={governorate} onChange={event => applyManual(event.target.value, '')} className="rounded-xl border border-gray-200 px-3 py-2 text-sm"><option value="">{t('كل المحافظات')}</option>{metadata.governorates.map(value => <option key={value}>{value}</option>)}</select>
            <select value={city} onChange={event => applyManual(governorate, event.target.value)} className="rounded-xl border border-gray-200 px-3 py-2 text-sm"><option value="">{t('كل المدن')}</option>{cities.map(value => <option key={value}>{value}</option>)}</select>
            <input value={specialty} onChange={event => setSpecialty(event.target.value)} placeholder={t('التخصص / الخدمة')} className="rounded-xl border border-gray-200 px-3 py-2 text-sm outline-none" />
          </div>
          <div className="mt-4 flex flex-wrap items-center gap-4 text-sm text-gray-600">
            {type === 'Hospital' && <label><input type="checkbox" className="ml-2 accent-blue-600" checked={openNow} onChange={event => setOpenNow(event.target.checked)} />{t('طوارئ / مفتوح الآن')}</label>}
            {type !== 'Hospital' && <label><input type="checkbox" className="ml-2 accent-blue-600" checked={openNow} onChange={event => setOpenNow(event.target.checked)} />{t('مفتوح الآن')}</label>}
            <label><input type="checkbox" className="ml-2 accent-blue-600" checked={nearest} disabled={!coords} onChange={event => setNearest(event.target.checked)} />{t('الأقرب لموقعي')}</label>
            {locationMessage && <span className="text-xs text-blue-600">{t(locationMessage)}</span>}
            <span className="mr-auto text-gray-400">{t('{count} نتيجة', { count: items.length })}</span>
          </div>
        </section>
        {loading && <div className="flex justify-center py-20"><Loader2 className="h-10 w-10 animate-spin text-blue-600" /></div>}
        {!loading && error && (
          <div role="alert" className="rounded-2xl border border-red-200 bg-red-50 p-5 text-red-700">
            <p className="mb-3 font-semibold">{t(error)}</p>
            <button type="button" onClick={() => setRetryNonce(n => n + 1)}
              className="min-h-11 rounded-xl px-4 py-2 font-semibold"
              style={{ background: 'var(--brand)', color: 'var(--brand-contrast)' }}>
              {t('إعادة المحاولة')}
            </button>
          </div>
        )}
        {!loading && !error && items.length === 0 && (
          <div className="rounded-2xl border border-dashed border-gray-200 bg-white py-16 text-center text-gray-500">
            <ShieldCheck className="mx-auto mb-3 h-10 w-10 text-gray-300" />
            <p className="font-semibold">{t('لا توجد نتائج مطابقة للفلاتر الحالية')}</p>
            <p className="mt-1 text-sm text-gray-400">{t('جرّب فئة أخرى موجودة في الدليل، أو امسح الفلاتر:')}</p>
            <div className="mt-4 flex flex-wrap justify-center gap-2">
              {TYPES.filter(c => c.value !== type).map(c => (
                <button key={c.value} onClick={() => setType(c.value)}
                  className="rounded-full bg-blue-50 px-4 py-2 text-sm font-bold text-blue-700 hover:bg-blue-100">
                  {t(c.label)}
                </button>
              ))}
              <button onClick={() => { setSearch(''); applyManual('', ''); setSpecialty(''); setOpenNow(false); setNearest(false); setCoords(null) }}
                className="rounded-full border border-gray-200 px-4 py-2 text-sm font-bold text-gray-600 hover:bg-gray-50">
                {t('مسح الفلاتر')}
              </button>
            </div>
          </div>
        )}
        {!loading && !error && items.length > 0 && <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{items.map(item => <DirectoryCard key={item.id} item={item} onDetails={setSelected} nearest={nearest && !!coords} />)}</div>}
      </div>
      {selected && <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" onClick={event => event.target === event.currentTarget && setSelected(null)}><div className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-2xl bg-white p-6"><div className="mb-5 flex items-start justify-between"><div><h2 className="text-xl font-bold">{selected.name_ar}</h2><p className="text-sm text-gray-500">{selected.name_en}</p></div><button onClick={() => setSelected(null)}><X className="h-5 w-5 text-gray-500" /></button></div><div className="space-y-3 text-sm text-gray-700"><p><b>{t('النوع:')}</b> {t(facilityTypeLabelAr(selected.facility_type))}</p><p><b>{t('العنوان:')}</b> {selected.full_address || `${selected.city}، ${selected.governorate}`}</p><p><b>{t('الهاتف:')}</b> {selected.phone_numbers || t('غير متاح')}</p><p><b>{t('الخدمات:')}</b> {selected.services || t('غير متاحة')}</p></div></div></div>}
    </div>
  )
}