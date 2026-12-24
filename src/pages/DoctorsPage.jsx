import { useState, useEffect, useCallback } from 'react'
import { Link } from 'react-router-dom'
import { useLanguage } from '../contexts/LanguageContext'
import LocationBar from '../components/LocationBar'
import SpecialtyIcon from '../components/SpecialtyIcon'
import { accuracyQuality, formatDistance } from '../lib/location'
import {
  Search, Star, MapPin, Clock, Calendar, Filter, Phone,
  Stethoscope, Heart, Brain, Eye, Bone, Baby,
  Sparkles, X, ChevronDown, CheckCircle, Video, Loader2, MessageCircle, Navigation
} from 'lucide-react'

// خريطة الأعراض → التخصصات
const SYMPTOM_MAP = [
  { keywords: ['ألم صدر', 'ضغط', 'قلب', 'نبض', 'ذبحة', 'خفقان', 'ضيق تنفس'], specialty: 'طب القلب' },
  { keywords: ['صداع', 'دوار', 'دوخة', 'صرع', 'تنميل', 'شلل', 'أعصاب', 'رعشة'], specialty: 'طب الأعصاب' },
  { keywords: ['كحة', 'سعال', 'رئة', 'ربو', 'تنفس', 'بلغم', 'التهاب حلق'], specialty: 'طب الصدر والجهاز التنفسي' },
  { keywords: ['بطن', 'معدة', 'إسهال', 'إمساك', 'قولون', 'كبد', 'غثيان', 'قيء', 'حرقة'], specialty: 'طب الجهاز الهضمي' },
  { keywords: ['مفصل', 'عظم', 'كسر', 'ظهر', 'خصر', 'ركبة', 'كتف', 'فقرات', 'روماتيزم'], specialty: 'طب العظام' },
  { keywords: ['عين', 'نظر', 'بصر', 'نظارة', 'التهاب عين', 'إبصار'], specialty: 'طب العيون' },
  { keywords: ['طفل', 'رضيع', 'مولود', 'نمو', 'تطعيم', 'أطفال'], specialty: 'طب الأطفال' },
  { keywords: ['جلد', 'حبوب', 'بشرة', 'طفح', 'أكزيما', 'صدفية', 'شعر'], specialty: 'الأمراض الجلدية' },
  { keywords: ['ولادة', 'حمل', 'دورة', 'رحم', 'مبيض', 'نساء', 'أمومة'], specialty: 'طب النساء والتوليد' },
  { keywords: ['كلى', 'بول', 'مثانة', 'تبول', 'حصوة'], specialty: 'طب المسالك البولية' },
  { keywords: ['سكر', 'سكري', 'غدة', 'هرمون', 'درقية', 'إنسولين', 'وزن'], specialty: 'الغدد الصماء والسكري' },
  { keywords: ['نفس', 'اكتئاب', 'قلق', 'توتر', 'وسواس', 'نفسي'], specialty: 'طب نفسي' },
  { keywords: ['أسنان', 'ضرس', 'لثة', 'تسوس', 'فم'], specialty: 'طب الأسنان' },
  { keywords: ['أنف', 'أذن', 'حلق', 'سمع', 'صوت', 'لوزتين', 'جيوب أنفية'], specialty: 'أنف وأذن وحنجرة' },
]

function detectSpecialty(text) {
  if (!text.trim()) return null
  const lower = text.toLowerCase()
  const scores = {}
  for (const entry of SYMPTOM_MAP) {
    for (const kw of entry.keywords) {
      if (lower.includes(kw)) scores[entry.specialty] = (scores[entry.specialty] || 0) + 1
    }
  }
  if (!Object.keys(scores).length) return null
  return Object.entries(scores).sort((a, b) => b[1] - a[1])[0][0]
}


export default function DoctorsPage() {
  const { t } = useLanguage()
  const [doctors, setDoctors]                 = useState([])
  const [loading, setLoading]                 = useState(true)
  const [total, setTotal]                     = useState(0)
  const [page, setPage]                       = useState(1)
  const [searchTerm, setSearchTerm]           = useState('')
  const [selectedSpec, setSelectedSpec]       = useState(() => new URLSearchParams(window.location.search).get('specialization') || '')
  const [selectedCity, setSelectedCity]       = useState('')
  const [telemedicine, setTelemedicine]       = useState(false)
  const [symptoms, setSymptoms]               = useState('')
  const [detectedSpec, setDetectedSpec]       = useState(null)
  const [symptomNoMatch, setSymptomNoMatch]   = useState(false)
  const [showSymptomBox, setShowSymptomBox]   = useState(false)
  const [apiError, setApiError]               = useState(false)
  const [nearestMsg, setNearestMsg]           = useState('')
  // فلاتر فعلية من الخادم: تخصصات ومناطق الأطباء المسجلين فقط
  const [actualSpecs, setActualSpecs]         = useState([])
  const [actualAreas, setActualAreas]         = useState([])
  useEffect(() => {
    fetch('/api/doctors/filters').then(r => (r.ok ? r.json() : null)).then(d => {
      if (!d) return
      setActualSpecs(Array.isArray(d.specialties) ? d.specialties : [])
      setActualAreas(Array.isArray(d.areas) ? d.areas : [])
    }).catch(() => {})
  }, [])

  // «الأقرب لي»: الأطباء بلا إحداثيات دقيقة، فلا ندّعي مدينة المستخدم.
  // بدقة جيدة فقط نصفّي بمدينة أقرب منشأة محددة موقعها مع تسميتها كذلك،
  // وبدقة ضعيفة لا نصفّي أصلًا ونطلب الاختيار اليدوي.
  const onPreciseCoords = async reading => {
    if (accuracyQuality(reading.accuracy) === 'weak') {
      setNearestMsg(t('دقة موقعك ضعيفة (±{accuracy} متر) فلم نصفِّ بمدينة قد تكون غلط — فعّل GPS وأعد المحاولة أو اختر مدينتك يدويًا.', { accuracy: Math.round(reading.accuracy) }))
      return
    }
    try {
      const res = await fetch(`/api/facilities?nearest=1&lat=${reading.lat}&lng=${reading.lng}&per_page=1`)
      const data = res.ok ? await res.json() : null
      const closest = data?.facilities?.[0]
      if (closest?.city && closest.distance_km != null) {
        setSelectedCity(closest.city)
        setNearestMsg(t('يعرض أطباء {city} — مدينة أقرب منشأة محددة موقعها إليك ({distance})، ويمكنك تغيير المدينة يدويًا.', { city: closest.city, distance: formatDistance(closest.distance_km, t) }))
      } else {
        setNearestMsg(t('لا توجد منشأة محددة موقعها قربك لاستنتاج مدينة — اختر مدينتك يدويًا.'))
      }
    } catch { setNearestMsg(t('تعذر تحديد أقرب مدينة — اختر المدينة يدويًا')) }
  }

  const PER_PAGE = 18

  const fetchDoctors = useCallback(async () => {
    setLoading(true)
    setApiError(false)
    try {
      const params = new URLSearchParams({
        page,
        per_page: PER_PAGE,
        ...(searchTerm   && { search: searchTerm }),
        ...(selectedSpec && { specialization: selectedSpec }),
        ...(selectedCity && { city: selectedCity }),
        ...(telemedicine && { telemedicine: '1' }),
      })
      const res = await fetch(`/api/doctors?${params}`)
      if (!res.ok) throw new Error()
      const data = await res.json()
      setDoctors(data.doctors || [])
      setTotal(data.total || 0)
    } catch {
      setApiError(true)
      setDoctors([])
    } finally {
      setLoading(false)
    }
  }, [page, searchTerm, selectedSpec, selectedCity, telemedicine])

  useEffect(() => { fetchDoctors() }, [fetchDoctors])

  // Reset page on filter change
  useEffect(() => { setPage(1) }, [searchTerm, selectedSpec, selectedCity, telemedicine])

  const handleSymptomAnalyze = (text = symptoms) => {
    const canonical = detectSpecialty(text)
    const token = (canonical || '').replace('طب ', '').split(' ')[0]
    const result = canonical
      ? (actualSpecs.find(spec => spec.includes(token)) || null)
      : null
    setDetectedSpec(result)
    setSymptomNoMatch(!result && !!text.trim())
    if (result) setSelectedSpec(result)
  }

  const clearAll = () => {
    setSearchTerm(''); setSelectedSpec(''); setSelectedCity('')
    setTelemedicine(false); setDetectedSpec(null); setSymptoms(''); setSymptomNoMatch(false)
  }

  const hasFilters = searchTerm || selectedSpec || selectedCity || telemedicine

  return (
    <div className="min-h-screen bg-gray-50 py-10">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">

        {/* Header */}
        <div className="text-center mb-10">
          <h1 className="text-4xl font-bold text-gray-900 mb-3">{t('أطباؤنا المعتمدون')}</h1>
          <p className="text-lg text-gray-500 max-w-2xl mx-auto">
            {t('اختر من بين أفضل الأطباء المعتمدين في مختلف التخصصات')}
          </p>
        </div>

        {/* Symptom box: العنوان يفتح تحليل الأعراض داخل الصفحة نفسها
            (لا يفتح فاحص الأعراض الذكي مباشرة)، وبعد معرفة التخصص
            يظهر اقتراح التأكد بالفاحص الذكي. */}
        <div className="bg-surface rounded-2xl border border-line shadow-sm mb-6 overflow-hidden">
          <div className="flex items-center gap-4 p-4">
            <button type="button" onClick={() => setShowSymptomBox(v => !v)}
              aria-expanded={showSymptomBox}
              className="flex min-w-0 flex-1 items-center gap-4 text-start">
              <span className="w-10 h-10 rounded-xl flex items-center justify-center flex-shrink-0 bg-brand text-brand-contrast">
                <Sparkles className="h-5 w-5" />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block font-semibold text-ink text-sm">{t('لا تعرف التخصص المطلوب؟')}</span>
                <span className="block text-xs text-ink-muted">{t('اكتب أعراضك وسأساعدك في تحديد التخصص المناسب')}</span>
              </span>
              <span className="hidden shrink-0 rounded-lg bg-brand px-3 py-1.5 text-xs font-semibold text-brand-contrast sm:inline-block">
                {t('حلّل أعراضك هنا')}
              </span>
            </button>
            <button type="button" onClick={() => setShowSymptomBox(v => !v)}
              aria-expanded={showSymptomBox} aria-label={t('اكتب أعراضك وسأساعدك في تحديد التخصص المناسب')}
              className="shrink-0 rounded-lg p-1.5 text-ink-muted hover:bg-surface-2">
              <ChevronDown className={`h-5 w-5 transition-transform ${showSymptomBox ? 'rotate-180' : ''}`} />
            </button>
          </div>
          {showSymptomBox && (
            <div className="border-t border-line p-4 bg-surface-2">
              <div className="flex gap-2">
                <textarea
                  value={symptoms}
                  onChange={e => { setSymptoms(e.target.value); setSymptomNoMatch(false) }}
                  placeholder={t('مثال: أشعر بألم في الصدر وضيق في التنفس...')}
                  rows={2}
                  className="min-w-0 flex-1 border border-line rounded-xl px-4 py-3 text-sm focus:outline-none focus:border-brand bg-surface text-ink resize-none"
                />
                <button type="button" onClick={() => handleSymptomAnalyze()} disabled={!symptoms.trim()}
                  className="shrink-0 px-5 py-2 rounded-xl bg-brand text-brand-contrast text-sm font-medium disabled:opacity-40">
                  {t('تحليل')}
                </button>
              </div>
              <div className="mt-3 flex flex-wrap gap-2">
                {['ألم في الصدر', 'صداع ودوار', 'ألم في المفاصل', 'مشاكل في العيون', 'حمى وكحة', 'آلام بطن'].map(s => (
                  <button type="button" key={s}
                    onClick={() => { setSymptoms(s); handleSymptomAnalyze(s) }}
                    className="text-xs bg-surface border border-line text-ink px-3 py-1.5 rounded-full hover:bg-surface-2 transition-colors">
                    {t(s)}
                  </button>
                ))}
              </div>
              {detectedSpec && (
                <div className="mt-3 flex items-center gap-3 bg-surface border border-line rounded-xl px-4 py-3">
                  <span className="w-2 h-2 bg-emerald-500 rounded-full flex-shrink-0" />
                  <p className="text-sm text-ink flex-1">
                    {t('يُنصح بمراجعة:')} <strong>{t(detectedSpec)}</strong>
                  </p>
                  <button type="button" onClick={() => { setDetectedSpec(null); setSymptoms(''); setSelectedSpec('') }}
                    className="text-ink-muted hover:text-ink"><X className="h-4 w-4" /></button>
                </div>
              )}
              {(detectedSpec || selectedSpec) && (
                <p className="mt-3 rounded-xl bg-surface border border-line px-4 py-3 text-sm text-ink">
                  {t('لو عاوز تتأكد من التخصص، استخدم فاحص الأعراض الذكي.')}{' '}
                  <Link to="/symptom-checker" className="font-semibold text-brand hover:underline">
                    {t('فاحص الأعراض الذكي')}
                  </Link>
                </p>
              )}
              {symptomNoMatch && (
                <p className="mt-3 rounded-xl bg-surface border border-line px-4 py-3 text-sm text-ink">
                  {t('لم نتعرف على تخصص من هذه الأعراض — جرّب فاحص الأعراض الكامل أو اختر التخصص يدويًا.')}{' '}
                  <Link to="/symptom-checker" className="font-semibold text-brand hover:underline">
                    {t('افتح فاحص الأعراض')}
                  </Link>
                </p>
              )}
            </div>
          )}
        </div>

        {/* Filters */}
        <div className="bg-white p-5 rounded-2xl shadow-sm border border-gray-100 mb-6">
          <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
            <div className="relative">
              <Search className="h-4 w-4 text-gray-400 absolute right-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                placeholder={t('ابحث عن طبيب أو تخصص...')}
                value={searchTerm}
                onChange={e => setSearchTerm(e.target.value)}
                className="w-full border border-gray-200 rounded-xl px-4 py-2.5 pr-10 text-sm focus:outline-none focus:border-blue-400"
                style={{ direction: 'rtl' }}
              />
            </div>
            <select value={selectedSpec}
              onChange={e => { setSelectedSpec(e.target.value); setDetectedSpec(null) }}
              className="border border-gray-200 rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:border-blue-400 bg-white"
              style={{ direction: 'rtl' }}>
              <option value="">{t('جميع التخصصات')}</option>
              {actualSpecs.map(name => <option key={name} value={name}>{t(name)}</option>)}
            </select>
            <select value={selectedCity} onChange={e => setSelectedCity(e.target.value)}
              className="border border-gray-200 rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:border-blue-400 bg-white"
              style={{ direction: 'rtl' }}>
              <option value="">{t('جميع المناطق')}</option>
              {actualAreas.map(area => <option key={area} value={area}>{t(area)}</option>)}
            </select>
            <button
              onClick={() => setTelemedicine(t => !t)}
              className={`flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl border text-sm font-medium transition-all ${
                telemedicine
                  ? 'text-white border-blue-600'
                  : 'text-gray-600 border-gray-200 hover:border-blue-300 hover:bg-blue-50/50'
              }`}
              style={telemedicine ? { background: 'linear-gradient(135deg, #0f2444 0%, #2563eb 100%)' } : {}}>
              <Video className="h-4 w-4" />
              {t('استشارة عن بُعد')}
            </button>
          </div>
          {hasFilters && (
            <div className="mt-3 flex items-center gap-2 flex-wrap">
              <span className="text-xs text-gray-500">{t('الفلاتر:')}</span>
              {selectedSpec && (
                <span className="inline-flex items-center gap-1 text-xs bg-blue-50 text-blue-700 border border-blue-200 px-3 py-1 rounded-full">
                  {t(selectedSpec)}<button type="button" aria-label={t('إزالة فلتر التخصص')} title={t('إزالة فلتر التخصص')} onClick={() => { setSelectedSpec(''); setDetectedSpec(null) }}><X className="h-3.5 w-3.5" /></button>
                </span>
              )}
              {selectedCity && (
                <span className="inline-flex items-center gap-1 text-xs bg-blue-50 text-blue-700 border border-blue-200 px-3 py-1 rounded-full">
                  {t(selectedCity)}<button type="button" aria-label={t('إزالة فلتر المنطقة')} title={t('إزالة فلتر المنطقة')} onClick={() => setSelectedCity('')}><X className="h-3.5 w-3.5" /></button>
                </span>
              )}
              {searchTerm && (
                <span className="inline-flex items-center gap-1 text-xs bg-blue-50 text-blue-700 border border-blue-200 px-3 py-1 rounded-full">
                  "{searchTerm}"<button onClick={() => setSearchTerm('')}><X className="h-3 w-3" /></button>
                </span>
              )}
              <button onClick={clearAll} className="text-xs text-gray-400 hover:text-red-500 transition-colors">{t('مسح الكل')}</button>
            </div>
          )}
        </div>

        {/* التخصصات المتاحة بالشكل القديم: بطاقة بأيقونة مختلفة
            لكل تخصص (قلب/صدرية/باطنة/عظام...) واسمها تحتها —
            والتخصصات الفعلية المسجلة فقط */}
        {actualSpecs.length > 0 && (
        <div className="mb-6">
          <h3 className="text-sm font-semibold text-gray-700 mb-3">{t('التخصصات المتاحة')}</h3>
          <div className="grid grid-cols-3 gap-3 sm:grid-cols-4 lg:grid-cols-6">
            {actualSpecs.map(name => (
              <button key={name} type="button"
                onClick={() => { setSelectedSpec(selectedSpec === name ? '' : name); setDetectedSpec(null) }}
                aria-pressed={selectedSpec === name}
                title={t(name)}
                className="group flex min-h-24 min-w-0 flex-col items-center justify-center gap-2 rounded-2xl border bg-surface px-2 py-3 text-center transition-all"
                style={{
                  borderColor: selectedSpec === name ? 'var(--brand)' : 'var(--border)',
                  background: selectedSpec === name ? 'var(--tone-blue-surface)' : 'var(--surface)',
                  color: selectedSpec === name ? 'var(--brand)' : 'var(--text)',
                }}>
                <SpecialtyIcon name={name} tile tileClassName="h-12 w-12 shadow-sm transition group-hover:-translate-y-0.5" className="h-6 w-6" />
                <span className="w-full break-words text-xs font-bold leading-5">{t(name)}</span>
              </button>
            ))}
          </div>
        </div>
        )}

        <div className="mb-4 flex flex-wrap items-center gap-3">
          <LocationBar onCoords={onPreciseCoords} showManual
            onManual={({ governorate, city }) => { setSelectedCity(city || governorate); setNearestMsg('') }} />
          {nearestMsg && <span className="text-xs text-gray-500">{nearestMsg}</span>}
        </div>

        {/* Results count */}
        <div className="flex items-center justify-between mb-4">
          <p className="text-sm text-gray-500">
            {loading ? t('جارٍ البحث...') : apiError ? '' : t('{total} طبيب متاح', { total })}
          </p>
          {total > PER_PAGE && !loading && (
            <div className="flex items-center gap-2 text-sm">
              <button disabled={page === 1}
                onClick={() => setPage(p => p - 1)}
                className="px-3 py-1 rounded-lg border border-gray-200 disabled:opacity-40 hover:bg-gray-50">
                {t('السابق')}
              </button>
              <span className="text-gray-500">{page} / {Math.ceil(total / PER_PAGE)}</span>
              <button disabled={page >= Math.ceil(total / PER_PAGE)}
                onClick={() => setPage(p => p + 1)}
                className="px-3 py-1 rounded-lg border border-gray-200 disabled:opacity-40 hover:bg-gray-50">
                {t('التالي')}
              </button>
            </div>
          )}
        </div>

        {/* Doctors Grid */}
        {loading ? (
          <div className="flex justify-center py-20">
            <Loader2 className="h-10 w-10 animate-spin text-blue-400" />
          </div>
        ) : apiError ? (
          <div className="text-center py-20 bg-white rounded-2xl border border-gray-100">
            <Stethoscope className="h-12 w-12 text-gray-300 mx-auto mb-4" />
            <p className="text-gray-500 font-medium">{t('لا يوجد أطباء مسجلون بعد')}</p>
            <p className="text-gray-400 text-sm mt-1">{t('سيظهر الأطباء هنا بعد تسجيلهم وتوثيقهم')}</p>
            <button onClick={() => fetchDoctors()}
              className="mt-4 rounded-xl px-4 py-2 text-sm font-bold text-white" style={{ background: 'var(--brand)' }}>
              {t('إعادة المحاولة')}
            </button>
          </div>
        ) : doctors.length === 0 ? (
          <div className="text-center py-20 bg-white rounded-2xl border border-gray-100">
            <Stethoscope className="h-12 w-12 text-gray-300 mx-auto mb-4" />
            <p className="text-gray-500 font-medium">{t('لا توجد أطباء بهذه المعايير')}</p>
            <p className="mt-2 text-sm text-gray-400">{t('جرّب تخصصًا موجودًا فعلًا في الدليل:')}</p>
            <div className="mt-3 flex flex-wrap justify-center gap-2">
              {['قلب', 'صدرية', 'باطنة', 'عظام', 'أطفال', 'عيون', 'جلدية'].map(spec => (
                <button key={spec} onClick={() => { clearAll(); setSelectedSpec(spec) }}
                  className="inline-flex min-h-11 items-center gap-2 rounded-full px-4 py-2 text-sm font-bold"
                  style={{ background: 'var(--tone-blue-surface)', color: 'var(--brand)' }}>
                  <SpecialtyIcon name={spec} className="h-4 w-4" />
                  {t(spec)}
                </button>
              ))}
            </div>
            <button onClick={clearAll} className="mt-4 block mx-auto text-sm text-blue-600 hover:underline">
              {t('عرض جميع الأطباء')}
            </button>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-5">
            {doctors.map(doctor => (
              <DoctorCard key={doctor.id} doctor={doctor} />
            ))}
          </div>
        )}
      </div>
    </div>
  )
}

function DoctorCard({ doctor }) {
  const { t } = useLanguage()
  const stars = Array.from({ length: 5 }, (_, i) => i < Math.round(doctor.rating || 0))
  return (
    <div className="bg-white rounded-2xl border border-gray-100 hover:border-blue-200 hover:shadow-lg transition-all duration-300 overflow-hidden">
      <div className="p-5">
        <div className="flex items-start gap-4 mb-4">
          {doctor.profile_image_url ? (
            <img src={doctor.profile_image_url} alt="" width="56" height="56" className="w-14 h-14 rounded-2xl object-cover flex-shrink-0" loading="lazy" decoding="async" />
          ) : (
            <div className="w-14 h-14 rounded-2xl flex items-center justify-center text-white text-xl font-bold flex-shrink-0"
              style={{ background: 'linear-gradient(135deg, #0f2444 0%, #2563eb 100%)' }}>
              {doctor.first_name?.charAt(0) || t('د')}
            </div>
          )}
          <div className="flex-1 min-w-0">
            <div className="flex items-center gap-1.5 flex-wrap">
              <h3 className="font-bold text-gray-900 text-base truncate">
                <a href={`/doctors/${doctor.id}`} target="_blank" rel="noopener noreferrer" className="hover:text-blue-700 hover:underline">
                  {t('د.')} {doctor.first_name} {doctor.last_name}
                </a>
              </h3>
              {doctor.is_verified && (
                <CheckCircle className="h-4 w-4 text-green-500 flex-shrink-0" />
              )}
            </div>
            <p className="text-blue-600 text-sm font-medium">{doctor.specialization}</p>
            {(doctor.total_reviews || 0) > 0 ? (
              <div className="flex items-center gap-1 mt-1">
                <div className="flex gap-0.5">
                  {stars.map((filled, i) => (
                    <Star key={i} className={`h-3.5 w-3.5 ${filled ? 'fill-yellow-400 text-yellow-400' : 'text-gray-200'}`} />
                  ))}
                </div>
                <span className="text-sm font-semibold text-gray-700">{(doctor.rating || 0).toFixed(1)}</span>
                <span className="text-xs text-gray-400">({doctor.total_reviews})</span>
              </div>
            ) : (
              <p className="text-xs text-gray-400 mt-1">{t('لا تقييمات بعد')}</p>
            )}
          </div>
        </div>

        <div className="space-y-2 mb-4">
          {doctor.years_of_experience && (
            <div className="flex items-center gap-2 text-xs text-gray-500">
              <Clock className="h-3.5 w-3.5 text-gray-400" />
              <span>{t('خبرة {years} سنة', { years: doctor.years_of_experience })}</span>
            </div>
          )}
          {(doctor.clinic_name || doctor.clinic_address) && (
            <div className="flex items-center gap-2 text-xs text-gray-500">
              <MapPin className="h-3.5 w-3.5 text-gray-400" />
              <span className="truncate">{doctor.clinic_name || doctor.clinic_address}</span>
            </div>
          )}
          {doctor.phone && (
            <div className="flex items-center gap-2 text-xs text-gray-500">
              <Phone className="h-3.5 w-3.5 text-gray-400" />
              <a href={`tel:${doctor.phone}`} onClick={e => e.stopPropagation()} className="truncate text-blue-600 hover:underline" dir="ltr">{doctor.phone}</a>
            </div>
          )}
          {doctor.availability_days?.length > 0 && (
            <div className="flex items-center gap-2 text-xs text-green-600">
              <Calendar className="h-3.5 w-3.5" />
              <span>{doctor.availability_days.map(d => d.day).slice(0, 3).join('، ')}</span>
            </div>
          )}
          {doctor.available_for_telemedicine && (
            <div className="flex items-center gap-1.5 text-xs text-blue-600">
              <Video className="h-3.5 w-3.5" />
              <span>{t('استشارة عن بُعد متاحة')}</span>
            </div>
          )}
        </div>

        <div className="flex items-center justify-between pt-3 border-t border-gray-100">
          <div>
            {doctor.consultation_fee ? (
              <>
                <span className="text-lg font-bold text-gray-900">{doctor.consultation_fee}</span>
                <span className="text-xs text-gray-400 mr-1">{t('ج.م')}</span>
              </>
            ) : (
              <span className="text-sm text-gray-400">{t('السعر يحدد عند الطلب')}</span>
            )}
          </div>
          <div className="flex items-center gap-1.5" onClick={e => e.stopPropagation()}>
            {doctor.phone && (
              <>
                <a href={`tel:${doctor.phone}`} aria-label={t('اتصال بالعيادة')} title={t('اتصال')}
                  className="rounded-xl border border-gray-200 p-2 text-blue-700 hover:bg-blue-50">
                  <Phone className="h-4 w-4" />
                </a>
                <a href={`https://wa.me/${String(doctor.phone).replace(/\D/g, '').replace(/^0/, '20')}`}
                  target="_blank" rel="noopener noreferrer" aria-label={t('واتساب العيادة')} title={t('واتساب')}
                  className="rounded-xl border border-gray-200 p-2 text-emerald-700 hover:bg-emerald-50">
                  <MessageCircle className="h-4 w-4" />
                </a>
              </>
            )}
            {(doctor.clinic_address || doctor.clinic_name) && (
              <a href={`https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(doctor.clinic_address || doctor.clinic_name)}`}
                target="_blank" rel="noopener noreferrer" aria-label={t('الاتجاهات للعيادة')} title={t('الاتجاهات')}
                className="rounded-xl border border-gray-200 p-2 text-gray-600 hover:bg-gray-50">
                <Navigation className="h-4 w-4" />
              </a>
            )}
            <a href={`/doctors/${doctor.id}`} target="_blank" rel="noopener noreferrer"
              className="px-4 py-2 text-sm font-semibold text-white rounded-xl transition-all hover:opacity-90"
              style={{ background: 'linear-gradient(135deg, #0f2444 0%, #2563eb 100%)' }}>
              <Calendar className="h-4 w-4 inline ml-1.5" />
              {doctor.bookable ? t('احجز موعداً') : t('تواصل مع العيادة')}
            </a>
          </div>
        </div>
      </div>
    </div>
  )
}
