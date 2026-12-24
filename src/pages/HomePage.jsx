import { useEffect, useState } from 'react'
import { useLanguage } from '../contexts/LanguageContext'
import { Link } from 'react-router-dom'
import { useAuth } from '../contexts/AuthContext'
import { useSettings, DEFAULT_SETTINGS } from '../contexts/SettingsContext'
import UnifiedSearch from '../components/UnifiedSearch'
import SpecialtyIcon from '../components/SpecialtyIcon'
import { 
  Heart, 
  Stethoscope, 
  Shield, 
  Phone, 
  Droplets, 
  Calendar, 
  Users, 
  CheckCircle,
  ArrowLeft,
  Bot,
  Activity,
  ChevronLeft,
  FlaskConical,
  Scan,
  Pill,
  FileText,
  MessageSquare,
  Lightbulb,
  HelpCircle,
  Send,
  AlertCircle,
  Search,
  MapPin,
  ArrowRight
} from 'lucide-react'

export default function HomePage() {
  const { t } = useLanguage()
  const { isAuthenticated } = useAuth()
  const { settings, cms } = useSettings()
  const cmsHome = cms?.home
  const sectionCfg = (id) => (cmsHome?.sections || []).find((sec) => sec.id === id)
  const sectionOrder = (id) => { const i = (cmsHome?.sections || []).findIndex((sec) => sec.id === id); return i === -1 ? 99 : i }
  const sectionVisible = (id) => sectionCfg(id)?.visible !== false
  const [featuredDoctors, setFeaturedDoctors] = useState([])

  useEffect(() => {
    fetch('/api/doctors?page=1&per_page=3')
      .then(response => response.ok ? response.json() : null)
      .then(data => setFeaturedDoctors(data?.doctors || []))
      .catch(() => setFeaturedDoctors([]))
  }, [])

  // أرقام حقيقية من الدليل — تُجلب من الـ API عند كل تحميل. القيم الافتراضية
  // هي آخر أرقام موثّقة (2026-11-28) وتُستخدم فقط إذا تعذّر الوصول للـ API.
  const [directoryStats, setDirectoryStats] = useState(null)

  useEffect(() => {
    const fetchTotal = async (url) => {
      try {
        const response = await fetch(url)
        if (!response.ok) return null
        const data = await response.json()
        return typeof data.total === 'number' ? data.total : null
      } catch { return null }
    }
    Promise.all([
      fetchTotal('/api/facilities?type=Hospital&per_page=1'),
      fetchTotal('/api/facilities?type=Pharmacy&per_page=1'),
      fetchTotal('/api/facilities?type=Laboratory&per_page=1'),
      fetchTotal('/api/facilities?type=Radiology%20Center&per_page=1')
    ]).then(([hospitals, pharmacies, labs, radiology]) => {
      if (hospitals !== null || pharmacies !== null || labs !== null || radiology !== null) {
        setDirectoryStats({ hospitals, pharmacies, labs, radiology })
      }
    })
  }, [])

  const cmsFeatureCards = sectionCfg('features')?.cards
  const features = (cmsFeatureCards?.length ? cmsFeatureCards.map((c, i) => ({ icon: [Calendar, Stethoscope, Droplets, Bot, Shield, Phone][i % 6], title: c.title, description: c.text, color: 'bg-blue-50 text-blue-700', link: c.link || null, image_url: c.image_url })) : [
    {
      icon: Calendar,
      title: 'حجز المواعيد',
      description: 'احجز موعدك مع أفضل الأطباء بسهولة ويسر في ثوانٍ معدودة',
      color: 'bg-blue-50 text-blue-700',
      link: '/doctors'
    },
    {
      icon: Stethoscope,
      title: 'استشارات طبية',
      description: 'احصل على استشارة طبية فورية عن بُعد من أخصائيين معتمدين',
      color: 'bg-indigo-50 text-indigo-700',
      link: '/doctors'
    },
    {
      icon: Droplets,
      title: 'بنك الدم',
      description: 'تبرع بالدم أو ابحث عن متبرعين في حالات الطوارئ',
      color: 'bg-red-50 text-red-600',
      link: '/blood-bank'
    },
    {
      icon: Bot,
      title: 'المساعد الذكي',
      description: 'مساعد طبي ذكي متاح 24/7 للإجابة على استفساراتك الصحية',
      color: 'bg-cyan-50 text-cyan-700',
      link: '/ai-assistant'
    },
    {
      icon: Shield,
      title: 'أمان البيانات',
      description: 'بياناتك الطبية محمية بأعلى معايير التشفير والأمان',
      color: 'bg-green-50 text-green-700',
      link: null
    },
    {
      icon: Phone,
      title: 'خدمة الطوارئ',
      description: 'خدمة طوارئ متاحة على مدار الساعة للحالات العاجلة',
      color: 'bg-orange-50 text-orange-600',
      link: '/emergency'
    }
  ])

  const fallbackStats = { hospitals: 38, pharmacies: 31, labs: 24, radiology: 59 }
  const s = directoryStats || fallbackStats
  const stats = [
    { number: String(s.hospitals ?? '—'), label: 'مستشفى', icon: Stethoscope },
    { number: String(s.pharmacies ?? '—'), label: 'صيدلية', icon: Pill },
    { number: String(s.labs ?? '—'), label: 'معمل تحاليل', icon: FlaskConical },
    { number: String(s.radiology ?? '—'), label: 'مركز أشعة', icon: Scan }
  ]

  const cmsServiceCards = sectionCfg('services')?.cards
  const services = (cmsServiceCards?.length ? cmsServiceCards.map((c, i) => ({ icon: [FlaskConical, Scan, Pill, FileText, Activity, Users][i % 6], title: c.title, desc: c.text, link: c.link || '/services', image_url: c.image_url })) : [
    { icon: FlaskConical, title: 'التحاليل المخبرية', desc: 'طلب التحاليل وعرض النتائج', link: '/lab-requests' },
    { icon: Scan, title: 'الأشعة والتصوير', desc: 'طلبات الأشعة ومتابعة النتائج', link: '/radiology' },
    { icon: Pill, title: 'تذكير ومتابعة الأدوية', desc: 'جدولة الأدوية والتذكير', link: '/dashboard' },
    { icon: FileText, title: 'الوصفات الطبية', desc: 'عرض وإدارة وصفاتك الطبية', link: '/dashboard' },
    { icon: Activity, title: 'الملف الطبي', desc: 'سجلاتك الطبية كاملةً في مكان واحد', link: '/dashboard' },
    { icon: Users, title: 'صحة الأسرة', desc: 'متابعة الصحة لجميع أفراد العائلة', link: '/dashboard' },
  ])

  const [feedbackForm, setFeedbackForm] = useState({ name: '', email: '', phone: '', type: 'inquiry', subject: '', message: '' })
  const [feedbackLoading, setFeedbackLoading] = useState(false)
  const [feedbackResult, setFeedbackResult] = useState(null)

  const handleFeedbackChange = (e) => {
    setFeedbackForm(prev => ({ ...prev, [e.target.name]: e.target.value }))
    setFeedbackResult(null)
  }

  const handleFeedbackSubmit = async (e) => {
    e.preventDefault()
    setFeedbackLoading(true)
    try {
      const token = localStorage.getItem('token')
      const res = await fetch('/api/feedback', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(token ? { Authorization: `Bearer ${token}` } : {})
        },
        body: JSON.stringify(feedbackForm)
      })
      const data = await res.json()
      if (res.ok) {
        setFeedbackResult({ success: true, message: data.message })
        setFeedbackForm({ name: '', email: '', phone: '', type: 'inquiry', subject: '', message: '' })
      } else {
        setFeedbackResult({ success: false, message: data.message })
      }
    } catch {
      setFeedbackResult({ success: false, message: 'حدث خطأ في الاتصال' })
    } finally {
      setFeedbackLoading(false)
    }
  }

  return (
    <div className="home-page flex min-h-screen flex-col pb-20 lg:pb-0" style={{ background: 'var(--bg)' }}>
      {/* Hero */}
      <section className="home-hero relative mx-auto max-w-7xl overflow-hidden rounded-b-[2rem] px-4 py-10 sm:px-8 sm:py-16 lg:mt-6 lg:rounded-[2rem] lg:px-12 lg:py-24"
        style={{ background: 'linear-gradient(135deg, var(--brand-ink) 0%, color-mix(in srgb, var(--brand-ink) 65%, var(--brand)) 40%, color-mix(in srgb, var(--brand-ink) 40%, var(--brand)) 100%)' }}>
        {cms?.identity?.hero_image_url && (
          <img src={cms.identity.hero_image_url} alt="" aria-hidden="true" className="absolute inset-0 h-full w-full object-cover opacity-25" />
        )}
        <div className="absolute inset-0 opacity-10" aria-hidden="true">
          <div className="absolute top-20 left-20 w-64 h-64 rounded-full bg-blue-400 blur-3xl"></div>
          <div className="absolute bottom-10 right-10 w-96 h-96 rounded-full bg-indigo-300 blur-3xl"></div>
        </div>
        <div className="relative max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-16 items-center">
            <div className="space-y-8">
              <div className="inline-flex items-center gap-2 bg-white/10 text-blue-200 rounded-full px-4 py-2 text-sm font-medium backdrop-blur-sm border border-white/20">
                <Activity className="h-4 w-4" />
                <span>{t(cmsHome?.hero_badge || settings.hero_badge || DEFAULT_SETTINGS.hero_badge)}</span>
              </div>
              <h1 className="text-4xl font-extrabold leading-[1.2] text-white sm:text-5xl md:text-6xl lg:text-7xl">
                {t(cmsHome?.hero_title_line1 || settings.hero_title_line1 || DEFAULT_SETTINGS.hero_title_line1)}<br />
                <span style={{ color: '#60a5fa' }}>{t(cmsHome?.hero_title_line2 || settings.hero_title_line2 || DEFAULT_SETTINGS.hero_title_line2)}</span>
              </h1>
              <p className="text-lg md:text-xl text-blue-100 leading-relaxed max-w-lg">
                {t(cmsHome?.hero_subtitle || settings.hero_subtitle || DEFAULT_SETTINGS.hero_subtitle)}
              </p>
              <div className="flex flex-col sm:flex-row gap-4">
                {isAuthenticated ? (
                  <Link to="/dashboard">
                    <button className="group flex items-center gap-3 bg-white text-blue-900 font-bold px-8 py-4 rounded-2xl hover:bg-blue-50 transition-all shadow-xl hover:shadow-2xl hover:-translate-y-0.5 text-base">
                      <span>{t('لوحة التحكم')}</span>
                      <ChevronLeft className="h-5 w-5 group-hover:-translate-x-1 transition-transform" />
                    </button>
                  </Link>
                ) : (
                  <Link to={cmsHome?.hero_primary_link || '/register'}>
                    <button className="group flex items-center gap-3 bg-white text-blue-900 font-bold px-8 py-4 rounded-2xl hover:bg-blue-50 transition-all shadow-xl hover:shadow-2xl hover:-translate-y-0.5 text-base">
                      <span>{t(cmsHome?.hero_primary_label || 'ابدأ مجاناً الآن')}</span>
                      <ChevronLeft className="h-5 w-5 group-hover:-translate-x-1 transition-transform" />
                    </button>
                  </Link>
                )}
                <Link to={cmsHome?.hero_secondary_link || '/doctors'}>
                  <button className="flex items-center gap-3 border-2 border-white/30 text-white font-semibold px-8 py-4 rounded-2xl hover:bg-white/10 transition-all backdrop-blur-sm text-base">
                    <Stethoscope className="h-5 w-5" />
                    <span>{t(cmsHome?.hero_secondary_label || 'تصفح الأطباء')}</span>
                  </button>
                </Link>
              </div>
            </div>

            {/* Stats cards */}
            <div className="hidden grid-cols-2 gap-4 lg:grid">
              {stats.map((stat, i) => {
                const Icon = stat.icon
                return (
                  <div key={i} className="bg-white/10 backdrop-blur-sm rounded-2xl p-6 border border-white/20 hover:bg-white/15 transition-colors">
                    <div className="w-10 h-10 rounded-xl bg-white/20 flex items-center justify-center mb-3">
                      <Icon className="h-5 w-5 text-white" />
                    </div>
                    <div className="text-3xl font-bold text-white mb-1">{stat.number}</div>
                    <div className="text-blue-200 text-sm">{t(stat.label)}</div>
                  </div>
                )
              })}
            </div>
          </div>
        </div>
      </section>

      {sectionVisible('specialties') && (
      <section className="mx-auto w-full max-w-7xl px-4 pt-6 sm:px-6 lg:px-8" style={{ order: sectionOrder('specialties') }}>
        <UnifiedSearch />
        <div className="mt-7 flex items-center justify-between">
          <h2 className="text-lg font-extrabold text-slate-900">{t(sectionCfg('specialties')?.title || 'ابحث حسب التخصص')}</h2>
          <Link to="/doctors" className="inline-flex min-h-11 items-center px-2 text-xs font-bold text-indigo-600">{t('عرض الكل')}</Link>
        </div>
        <div className="mt-4 grid grid-cols-3 gap-3 sm:grid-cols-5 lg:grid-cols-9">
          {[
            { label: 'عام', link: '/doctors' },
            { label: 'قلب', link: '/doctors?specialization=قلب' },
            { label: 'صدرية', link: '/doctors?specialization=صدرية' },
            { label: 'باطنة', link: '/doctors?specialization=باطنة' },
            { label: 'عظام', link: '/doctors?specialization=عظام' },
            { label: 'أطفال', link: '/doctors?specialization=أطفال' },
            { label: 'عيون', link: '/doctors?specialization=عيون' },
            { label: 'جلدية', link: '/doctors?specialization=جلدية' },
            { label: 'أخرى', link: '/doctors' },
          ].map(({ label, link }) => (
            <Link key={label} to={link} className="group flex min-w-0 flex-col items-center gap-2">
              {label === 'أخرى'
                ? <span className="flex h-14 w-14 items-center justify-center rounded-2xl shadow-sm transition group-hover:-translate-y-1" style={{ background: 'var(--surface-2)', color: 'var(--text-muted)' }}><ArrowRight className="h-6 w-6" /></span>
                : <SpecialtyIcon name={label} tile tileClassName="h-14 w-14 shadow-sm transition group-hover:-translate-y-1" className="h-6 w-6" />}
              <span className="truncate text-[11px] font-bold" style={{ color: 'var(--text-muted)' }}>{t(label)}</span>
            </Link>
          ))}
        </div>
      </section>

      )}
      {sectionVisible('features') && (
      <section className="py-24" style={{ background: 'var(--surface)', order: sectionOrder('features') }}>
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="text-center mb-16">
            <div className="inline-flex items-center gap-2 bg-blue-50 text-blue-700 rounded-full px-4 py-2 text-sm font-medium mb-4">
              <CheckCircle className="h-4 w-4" />
              <span>{t('ميزاتنا المتميزة')}</span>
            </div>
            <h2 className="text-4xl font-bold text-gray-900 mb-4">{t(sectionCfg('features')?.title || 'لماذا تختار صحتي؟')}</h2>
            <p className="text-lg text-gray-500 max-w-2xl mx-auto">
              {t(sectionCfg('features')?.subtitle || 'نقدم مجموعة شاملة من الخدمات الطبية المتطورة لضمان حصولك على أفضل رعاية صحية')}
            </p>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
            {features.map((f, i) => {
              const Icon = f.icon
              const card = (
                <div key={i} className={`group bg-white rounded-2xl p-8 border border-gray-100 transition-all duration-300 ${f.link ? 'hover:border-blue-200 hover:shadow-xl hover:-translate-y-1 cursor-pointer' : ''}`}>
                  <div className={`w-14 h-14 rounded-2xl ${f.color} bg-opacity-20 flex items-center justify-center mb-5`}
                    style={{ background: f.color.includes('blue') ? 'var(--tone-blue-surface)' : f.color.includes('indigo') ? 'var(--tone-indigo-surface)' : f.color.includes('red') ? 'var(--tone-red-surface)' : f.color.includes('cyan') ? 'var(--tone-cyan-surface)' : f.color.includes('green') ? 'var(--tone-green-surface)' : 'var(--tone-orange-surface)' }}>
                    <Icon className={`h-7 w-7 ${f.color.split(' ')[1]}`} />
                  </div>
                  <h3 className="text-xl font-bold text-gray-900 mb-3">{t(f.title)}</h3>
                  <p className="text-gray-500 leading-relaxed text-sm">{t(f.description)}</p>
                  {f.link && (
                    <div className="mt-4 flex items-center gap-2 text-blue-600 text-sm font-medium group-hover:gap-3 transition-all">
                      <span>{t('تعرف أكثر')}</span>
                      <ArrowLeft className="h-4 w-4" />
                    </div>
                  )}
                </div>
              )
              return f.link ? <Link to={f.link} key={i}>{card}</Link> : <div key={i}>{card}</div>
            })}
          </div>
        </div>
      </section>

      )}
      {sectionVisible('services') && (
      <section className="py-24" style={{ background: 'var(--bg)', order: sectionOrder('services') }}>
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="text-center mb-16">
            <h2 className="text-4xl font-bold text-gray-900 mb-4">{t(sectionCfg('services')?.title || 'خدماتنا الطبية')}</h2>
            <p className="text-lg text-gray-500">{t(sectionCfg('services')?.subtitle || 'كل ما تحتاجه في مكان واحد')}</p>
          </div>
          <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-4">
            {services.map((s, i) => {
              const Icon = s.icon
              return (
                <Link to={s.link} key={i}>
                  <div className="group flex flex-col items-center text-center p-6 bg-white rounded-2xl border border-gray-100 hover:border-blue-200 hover:shadow-lg transition-all duration-300 hover:-translate-y-1">
                    <div className="w-12 h-12 rounded-2xl bg-blue-50 flex items-center justify-center mb-3 group-hover:bg-blue-100 transition-colors">
                      <Icon className="h-6 w-6 text-blue-700" />
                    </div>
                    <h3 className="text-sm font-semibold text-gray-800 mb-1">{t(s.title)}</h3>
                    <p className="text-xs text-gray-400 leading-relaxed">{t(s.desc)}</p>
                  </div>
                </Link>
              )
            })}
          </div>
        </div>
      </section>

      )}
      {sectionVisible('doctors') && (
      <section className="mx-auto w-full max-w-7xl px-4 py-10 sm:px-6 lg:px-8 lg:py-20" style={{ order: sectionOrder('doctors') }}>
        <div className="mb-5 flex items-center justify-between">
          <div><p className="text-xs font-bold uppercase tracking-wider text-indigo-500">{t(sectionCfg('doctors')?.subtitle || 'رعاية موثوقة')}</p><h2 className="mt-1 text-2xl font-extrabold text-slate-900">{t(sectionCfg('doctors')?.title || 'أفضل الأطباء')}</h2></div>
          <Link to="/doctors" className="flex items-center gap-1 text-xs font-bold text-indigo-600">{t('عرض الكل')} <ChevronLeft className="h-4 w-4" /></Link>
        </div>
        {featuredDoctors.length > 0 ? <div className="grid gap-4 md:grid-cols-3">{featuredDoctors.map(doctor => {
          const doctorName = doctor.full_name || doctor.name || [doctor.first_name, doctor.last_name].filter(Boolean).join(' ') || t('طبيب معتمد')
          const doctorImage = doctor.profile_image || doctor.photo_url || doctor.image_url
          return <Link key={doctor.id} to={`/doctors/${doctor.id}`} className="group flex items-center gap-3 rounded-2xl border border-slate-100 bg-white p-3 shadow-[0_8px_24px_rgba(26,39,74,.06)] transition hover:-translate-y-1 hover:shadow-lg"><div className="h-16 w-16 shrink-0 overflow-hidden rounded-2xl bg-gradient-to-br from-indigo-100 to-sky-100">{doctorImage ? <img src={doctorImage} alt={doctorName} className="h-full w-full object-cover" /> : <div className="flex h-full items-center justify-center text-indigo-600"><Stethoscope className="h-7 w-7" /></div>}</div><div className="min-w-0 flex-1"><h3 className="truncate text-sm font-extrabold text-slate-900">{doctorName}</h3><p className="mt-0.5 truncate text-xs text-slate-500">{doctor.specialization || t('طب عام')}</p><div className="mt-1 flex items-center gap-1 text-[11px] font-bold text-amber-500"><span>★</span><span>{doctor.rating || '—'}</span><span className="font-normal text-slate-400">{doctor.is_verified ? t('متاح للحجز') : t('تواصل مع العيادة')}</span></div></div><ChevronLeft className="h-5 w-5 shrink-0 text-slate-300 transition group-hover:-translate-x-1" /></Link>
        })}</div> : <Link to="/doctors" className="block rounded-2xl border border-dashed border-indigo-200 bg-indigo-50/40 p-6 text-center text-sm font-bold text-indigo-700">{t('استعرض الأطباء المتاحين واحجز موعدك الآن')}</Link>}
      </section>

      )}
      {sectionVisible('contact') && (
      <section className="py-24" style={{ background: 'var(--surface)', order: sectionOrder('contact') }} id="contact">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="text-center mb-14">
            <div className="inline-flex items-center gap-2 bg-blue-50 text-blue-700 rounded-full px-4 py-2 text-sm font-medium mb-4">
              <MessageSquare className="h-4 w-4" />
              <span>{t('تواصل معنا')}</span>
            </div>
            <h2 className="text-4xl font-bold text-gray-900 mb-4">{t(sectionCfg('contact')?.title || 'خدمة العملاء والشكاوى والاقتراحات')}</h2>
            <p className="text-lg text-gray-500 max-w-2xl mx-auto">
              {t(sectionCfg('contact')?.subtitle || 'رأيك يهمنا — نتابع جميع الرسائل ونرد عليها في أقرب وقت')}
            </p>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
            {/* Type cards */}
            <div className="space-y-4">
              {[
                { icon: AlertCircle, type: 'complaint', label: 'شكوى', desc: 'للإبلاغ عن أي مشكلة أو تجربة سيئة', color: 'bg-red-50 text-red-600 border-red-100' },
                { icon: Lightbulb, type: 'suggestion', label: 'اقتراح', desc: 'شارك أفكارك لتحسين خدماتنا', color: 'bg-yellow-50 text-yellow-600 border-yellow-100' },
                { icon: HelpCircle, type: 'inquiry', label: 'استفسار', desc: 'لأي سؤال أو طلب معلومات', color: 'bg-blue-50 text-blue-600 border-blue-100' },
              ].map(item => {
                const Icon = item.icon
                return (
                  <button
                    key={item.type}
                    onClick={() => setFeedbackForm(prev => ({ ...prev, type: item.type }))}
                    className={`w-full flex items-start gap-4 p-4 rounded-2xl border-2 transition-all text-right ${
                      feedbackForm.type === item.type
                        ? `${item.color} border-current shadow-sm`
                        : 'bg-white border-gray-100 hover:border-gray-200'
                    }`}
                  >
                    <div className={`w-10 h-10 rounded-xl flex items-center justify-center flex-shrink-0 ${feedbackForm.type === item.type ? '' : 'bg-gray-50'}`}>
                      <Icon className={`h-5 w-5 ${feedbackForm.type === item.type ? '' : 'text-gray-400'}`} />
                    </div>
                    <div>
                      <p className="font-semibold text-gray-900">{t(item.label)}</p>
                      <p className="text-xs text-gray-500 mt-0.5">{t(item.desc)}</p>
                    </div>
                  </button>
                )
              })}

              <div className="p-4 rounded-2xl border border-gray-100 bg-gray-50 text-sm text-gray-500 leading-relaxed">
                <p className="font-medium text-gray-700 mb-1">🔒 {t('خصوصية تامة')}</p>
                {t('جميع الرسائل تصل مباشرة للمسؤولين فقط ولا تُنشر علناً.')}
              </div>
            </div>

            {/* Form */}
            <div className="lg:col-span-2">
              {feedbackResult?.success ? (
                <div className="flex flex-col items-center justify-center h-full text-center py-16 bg-green-50 rounded-2xl border border-green-200">
                  <div className="w-16 h-16 rounded-full bg-green-100 flex items-center justify-center mb-4">
                    <CheckCircle className="h-8 w-8 text-green-600" />
                  </div>
                  <h3 className="text-xl font-bold text-gray-900 mb-2">{t('تم الإرسال بنجاح!')}</h3>
                  <p className="text-gray-600 max-w-sm">{t(feedbackResult.message)}</p>
                  <button
                    onClick={() => setFeedbackResult(null)}
                    className="mt-6 px-6 py-2.5 rounded-xl text-sm font-medium text-blue-700 bg-blue-50 hover:bg-blue-100 transition-colors"
                  >
                    {t('إرسال رسالة أخرى')}
                  </button>
                </div>
              ) : (
                <form onSubmit={handleFeedbackSubmit} className="bg-white rounded-2xl border border-gray-100 shadow-sm p-6 space-y-4">
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <div>
                      <label className="block text-sm font-medium text-gray-700 mb-1.5">{t('الاسم *')}</label>
                      <input
                        name="name" value={feedbackForm.name} onChange={handleFeedbackChange} required
                        placeholder={t('أدخل اسمك الكامل')}
                        className="w-full border border-gray-200 rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:border-blue-400 focus:ring-1 focus:ring-blue-100"
                        style={{ direction: 'rtl' }}
                      />
                    </div>
                    <div>
                      <label className="block text-sm font-medium text-gray-700 mb-1.5">{t('البريد الإلكتروني')}</label>
                      <input
                        name="email" value={feedbackForm.email} onChange={handleFeedbackChange} type="email"
                        placeholder={t('للرد عليك (اختياري)')}
                        className="w-full border border-gray-200 rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:border-blue-400 focus:ring-1 focus:ring-blue-100"
                        style={{ direction: 'rtl' }}
                      />
                    </div>
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <div>
                      <label className="block text-sm font-medium text-gray-700 mb-1.5">{t('رقم الهاتف')}</label>
                      <input
                        name="phone" value={feedbackForm.phone} onChange={handleFeedbackChange}
                        placeholder={t('للتواصل السريع (اختياري)')}
                        className="w-full border border-gray-200 rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:border-blue-400 focus:ring-1 focus:ring-blue-100"
                        style={{ direction: 'rtl' }}
                      />
                    </div>
                    <div>
                      <label className="block text-sm font-medium text-gray-700 mb-1.5">{t('الموضوع *')}</label>
                      <input
                        name="subject" value={feedbackForm.subject} onChange={handleFeedbackChange} required
                        placeholder={t('عنوان مختصر لرسالتك')}
                        className="w-full border border-gray-200 rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:border-blue-400 focus:ring-1 focus:ring-blue-100"
                        style={{ direction: 'rtl' }}
                      />
                    </div>
                  </div>
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-1.5">{t('الرسالة *')}</label>
                    <textarea
                      name="message" value={feedbackForm.message} onChange={handleFeedbackChange} required
                      placeholder={t('اكتب رسالتك بالتفصيل...')}
                      rows={5}
                      className="w-full border border-gray-200 rounded-xl px-4 py-3 text-sm focus:outline-none focus:border-blue-400 focus:ring-1 focus:ring-blue-100 resize-none"
                      style={{ direction: 'rtl' }}
                    />
                  </div>
                  {feedbackResult?.success === false && (
                    <div className="bg-red-50 border border-red-200 rounded-xl px-4 py-3 text-sm text-red-700">
                      {t(feedbackResult.message)}
                    </div>
                  )}
                  <button
                    type="submit" disabled={feedbackLoading}
                    className="w-full flex items-center justify-center gap-2 py-3 rounded-xl text-white font-semibold text-sm transition-all hover:opacity-90 disabled:opacity-50"
                    style={{ background: 'linear-gradient(135deg, var(--brand-ink) 0%, var(--brand) 100%)' }}
                  >
                    {feedbackLoading ? (
                      <span className="flex items-center gap-2">
                        <span className="w-4 h-4 border-2 border-white/30 border-t-white rounded-full animate-spin"></span>
                        {t('جاري الإرسال...')}
                      </span>
                    ) : (
                      <>
                        <Send className="h-4 w-4" />
                        {t('إرسال الرسالة')}
                      </>
                    )}
                  </button>
                </form>
              )}
            </div>
          </div>
        </div>
      </section>

      )}
      {sectionVisible('cta') && (
      <section className="py-24" style={{ background: 'linear-gradient(135deg, var(--brand-ink) 0%, color-mix(in srgb, var(--brand-ink) 65%, var(--brand)) 100%)', order: sectionOrder('cta') }}>
        <div className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 text-center">
          <div className="w-16 h-16 rounded-2xl bg-white/10 flex items-center justify-center mx-auto mb-6">
            <Heart className="h-8 w-8 text-white" />
          </div>
          <h2 className="text-4xl font-bold text-white mb-4">{t(sectionCfg('cta')?.title || 'ابدأ رحلتك الصحية اليوم')}</h2>
          <p className="text-xl text-blue-200 mb-10 max-w-2xl mx-auto leading-relaxed">
            {t(sectionCfg('cta')?.subtitle || 'أنشئ حسابك وتابع ملفك الطبي ومواعيدك من مكان واحد')}
          </p>
          <div className="flex flex-col sm:flex-row gap-4 justify-center">
            {!isAuthenticated && (
              <Link to="/register">
                <button className="flex items-center gap-3 bg-white text-blue-900 font-bold px-8 py-4 rounded-2xl hover:bg-blue-50 transition-all shadow-xl text-base">
                  <CheckCircle className="h-5 w-5" />
                  <span>{t('إنشاء حساب مجاني')}</span>
                </button>
              </Link>
            )}
            <Link to="/login">
              <button className="flex items-center gap-3 border-2 border-white/30 text-white font-semibold px-8 py-4 rounded-2xl hover:bg-white/10 transition-all text-base">
                <span>{isAuthenticated ? t('الذهاب للوحة التحكم') : t('تسجيل الدخول')}</span>
              </button>
            </Link>
          </div>
        </div>
      </section>
      )}
    </div>
  )
}

