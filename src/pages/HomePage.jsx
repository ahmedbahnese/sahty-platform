import { useEffect, useState } from 'react'
import { useLanguage } from '../contexts/LanguageContext'
import { Link } from 'react-router-dom'
import { useAuth } from '../contexts/AuthContext'
import { useSettings, DEFAULT_SETTINGS } from '../contexts/SettingsContext'
import UnifiedSearch from '../components/UnifiedSearch'
import SpecialtyCapsules from '../components/SpecialtyCapsules'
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
  ArrowRight,
  HeartPulse,
  Brain,
  BellRing,
  Building2,
  LayoutGrid
} from 'lucide-react'

export default function HomePage() {
  const { t } = useLanguage()
  const { isAuthenticated } = useAuth()
  const { settings, cms } = useSettings()
  const cmsHome = cms?.home
  const sectionCfg = (id) => (cmsHome?.sections || []).find((sec) => sec.id === id)
  const sectionOrder = (id) => { const i = (cmsHome?.sections || []).findIndex((sec) => sec.id === id); return i === -1 ? 99 : i }
  const sectionVisible = (id) => sectionCfg(id)?.visible !== false
  // النصوص الافتراضية القديمة المحفوظة في CMS/الإعدادات تُستبدل بنص المرحلة 2
  // الواضح؛ أي تخصيص إداري مختلف عن الافتراضي القديم يبقى كما هو تماماً.
  const LEGACY_HERO = {
    hero_badge: ['منصة الرعاية الصحية الشاملة', 'منصة الرعاية الصحية الشاملة رقم #1'],
    hero_subtitle: ['منصة طبية شاملة تجمع بين أفضل الأطباء والخدمات الصحية المتطورة — احجز مواعيدك واحصل على استشاراتك فورياً'],
  }
  const heroText = (key) => {
    const value = cmsHome?.[key] || settings[key] || DEFAULT_SETTINGS[key]
    return LEGACY_HERO[key]?.includes(value) ? DEFAULT_SETTINGS[key] : value
  }
  const legacyTitle = (cmsHome?.hero_title_line1 || settings.hero_title_line1) === 'صحتك'
    && (cmsHome?.hero_title_line2 || settings.hero_title_line2) === 'في أمان'
  const heroTitle1 = legacyTitle ? DEFAULT_SETTINGS.hero_title_line1 : (cmsHome?.hero_title_line1 || settings.hero_title_line1 || DEFAULT_SETTINGS.hero_title_line1)
  const heroTitle2 = legacyTitle ? DEFAULT_SETTINGS.hero_title_line2 : (cmsHome?.hero_title_line2 || settings.hero_title_line2 || DEFAULT_SETTINGS.hero_title_line2)
  const legacyPrimary = !cmsHome?.hero_primary_label || (cmsHome.hero_primary_label === 'ابدأ مجاناً الآن' && (cmsHome.hero_primary_link || '/register') === '/register')
  const legacySecondary = !cmsHome?.hero_secondary_label || (cmsHome.hero_secondary_label === 'تصفح الأطباء' && (cmsHome.hero_secondary_link || '/doctors') === '/doctors')
  const heroPrimary = legacyPrimary ? { label: 'ابحث عن طبيب', link: '/doctors' } : { label: cmsHome.hero_primary_label, link: cmsHome.hero_primary_link || '/doctors' }
  const heroSecondary = legacySecondary ? { label: 'اسأل المساعد الذكي', link: '/ai-assistant' } : { label: cmsHome.hero_secondary_label, link: cmsHome.hero_secondary_link || '/ai-assistant' }

  const highlights = [
    { icon: Bot, title: 'المساعد الذكي', desc: 'اسأل عن صحتك أو تقاريرك بالكتابة أو الصوت أو صورة', link: '/ai-assistant' },
    { icon: Brain, title: 'الصحة النفسية', desc: 'تحدث مع مساعد نفسي أو ابحث عن طبيب نفسي', link: '/mental-health' },
    { icon: BellRing, title: 'تذكير الأدوية', desc: 'نظّم جرعاتك واستقبل تنبيهات بمواعيدها', link: '/medications' },
    { icon: HeartPulse, title: 'متابعة صحية', desc: 'احفظ تقاريرك وأدويتك وتابع صحتك وصحة أسرتك', link: '/medical-record' },
  ]
  const quickServices = [
    { icon: Stethoscope, title: 'الأطباء', link: '/doctors' },
    { icon: Building2, title: 'الدليل الطبي', link: '/directory' },
    { icon: FlaskConical, title: 'التحاليل', link: '/lab-requests' },
    { icon: Scan, title: 'الأشعة', link: '/radiology' },
    { icon: Pill, title: 'طلب أدوية', link: '/medication-orders' },
    { icon: LayoutGrid, title: 'كل الخدمات', link: '/services' },
  ]
  const [featuredDoctors, setFeaturedDoctors] = useState([])
  const [actualSpecs, setActualSpecs] = useState([])

  useEffect(() => {
    fetch('/api/doctors/filters')
      .then(r => (r.ok ? r.json() : null))
      .then(d => setActualSpecs(Array.isArray(d?.specialties) ? d.specialties : []))
      .catch(() => setActualSpecs([]))
  }, [])

  useEffect(() => {
    fetch('/api/doctors?page=1&per_page=3')
      .then(response => response.ok ? response.json() : null)
      .then(data => setFeaturedDoctors(data?.doctors || []))
      .catch(() => setFeaturedDoctors([]))
  }, [])

  const cmsFeatureCards = sectionCfg('features')?.cards
  const features = (cmsFeatureCards?.length ? cmsFeatureCards.map((c, i) => ({ icon: [Calendar, Stethoscope, Droplets, Bot, Shield, Phone][i % 6], title: c.title, description: c.text, color: 'bg-blue-50 text-blue-700', link: c.link || null, image_url: c.image_url })) : [
    {
      icon: Calendar,
      title: 'حجز المواعيد',
      description: 'ابحث عن طبيب واحجز موعدك عندما يفعّل الطبيب الحجز',
      color: 'bg-blue-50 text-blue-700',
      link: '/doctors'
    },
    {
      icon: Stethoscope,
      title: 'استشارات طبية',
      description: 'استشارة عن بُعد عندما يتيحها الطبيب المسجل في المنصة',
      color: 'bg-indigo-50 text-indigo-700',
      link: '/doctors'
    },
    {
      icon: Brain,
      title: 'الصحة النفسية',
      description: 'تحدث مع مساعد نفسي أو ابحث عن طبيب نفسي',
      color: 'bg-red-50 text-red-600',
      link: '/mental-health'
    },
    {
      icon: Bot,
      title: 'المساعد الذكي',
      description: 'مساعد معلوماتي يجيب عن أسئلتك الصحية العامة ويساعدك في فهم تقاريرك',
      color: 'bg-cyan-50 text-cyan-700',
      link: '/ai-assistant'
    },
    {
      icon: Shield,
      title: 'أمان البيانات',
      description: 'ملفك الطبي لا يظهر إلا لحسابك ومن تسمح له',
      color: 'bg-green-50 text-green-700',
      link: '/privacy'
    },
    {
      icon: Phone,
      title: 'الطوارئ',
      description: 'بطاقة طوارئ وتنبيه لجهات اتصالك مع موقعك — وفي الخطر اتصل بـ 123',
      color: 'bg-orange-50 text-orange-600',
      link: '/emergency'
    }
  ])

  const cmsServiceCards = sectionCfg('services')?.cards
  const legacyServiceLinks = { 'متابعة الأدوية': '/medications', 'تذكير ومتابعة الأدوية': '/medications', 'الوصفات الطبية': '/prescriptions', 'الملف الطبي': '/medical-record', 'صحة الأسرة': '/family-health' }
  const services = (cmsServiceCards?.length ? cmsServiceCards.map((c, i) => ({ icon: [FlaskConical, Scan, Pill, FileText, Activity, Users][i % 6], title: c.title, desc: c.text, link: (!c.link || c.link === '/dashboard') && legacyServiceLinks[c.title] ? legacyServiceLinks[c.title] : (c.link || '/services'), image_url: c.image_url })) : [
    { icon: FlaskConical, title: 'التحاليل المخبرية', desc: 'طلب التحاليل وعرض النتائج', link: '/lab-requests' },
    { icon: Scan, title: 'الأشعة والتصوير', desc: 'طلبات الأشعة ومتابعة النتائج', link: '/radiology' },
    { icon: Pill, title: 'تذكير ومتابعة الأدوية', desc: 'نظّم جرعاتك واستقبل تنبيهات بمواعيدها', link: '/medications' },
    { icon: FileText, title: 'الوصفات الطبية', desc: 'عرض وإدارة وصفاتك الطبية', link: '/prescriptions' },
    { icon: Activity, title: 'الملف الطبي', desc: 'سجلاتك الطبية في مكان واحد', link: '/medical-record' },
    { icon: Users, title: 'صحة الأسرة', desc: 'متابعة الصحة لجميع أفراد العائلة', link: '/family-health' },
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
      {/* Hero — في 5 ثوانٍ: ما صحتي، وماذا يقدم، وأين تبدأ */}
      <section className="home-hero relative mx-auto w-full max-w-7xl overflow-hidden rounded-b-[2rem] px-4 py-8 sm:px-8 sm:py-12 lg:mt-6 lg:rounded-[2rem] lg:px-12 lg:py-14"
        style={{ background: 'linear-gradient(135deg, var(--brand-ink) 0%, color-mix(in srgb, var(--brand-ink) 65%, var(--brand)) 40%, color-mix(in srgb, var(--brand-ink) 40%, var(--brand)) 100%)' }}>
        {cms?.identity?.hero_image_url && (
          <img src={cms.identity.hero_image_url} alt="" aria-hidden="true" className="absolute inset-0 h-full w-full object-cover opacity-25" />
        )}
        <div className="relative grid grid-cols-1 items-center gap-8 lg:grid-cols-2">
          <div className="min-w-0">
            <div className="inline-flex items-center gap-2 rounded-full border border-white/20 bg-white/10 px-4 py-2 text-sm font-medium text-blue-100 backdrop-blur-sm">
              <Activity className="h-4 w-4 shrink-0" />
              <span>{t(heroText('hero_badge'))}</span>
            </div>
            <h1 className="mt-5 text-4xl font-extrabold leading-[1.25] text-white sm:text-5xl lg:text-6xl">
              {t(heroTitle1)} {t(heroTitle2)}
            </h1>
            <p className="mt-4 max-w-lg text-base leading-relaxed text-blue-100 sm:text-lg">
              {t(heroText('hero_subtitle'))}
            </p>
            <div className="mt-6 flex flex-col gap-3 sm:flex-row sm:flex-wrap">
              <Link to={isAuthenticated ? '/dashboard' : heroPrimary.link}
                className="inline-flex min-h-12 items-center justify-center gap-2 rounded-2xl bg-white px-6 py-3 text-base font-bold text-blue-900 shadow-xl transition hover:bg-blue-50">
                <Stethoscope className="h-5 w-5 shrink-0" />
                <span>{t(isAuthenticated ? 'لوحة التحكم' : heroPrimary.label)}</span>
              </Link>
              <Link to={heroSecondary.link}
                className="inline-flex min-h-12 items-center justify-center gap-2 rounded-2xl border-2 border-white/30 px-6 py-3 text-base font-semibold text-white backdrop-blur-sm transition hover:bg-white/10">
                <Bot className="h-5 w-5 shrink-0" />
                <span>{t(heroSecondary.label)}</span>
              </Link>
            </div>
            {!isAuthenticated && (
              <p className="mt-4 text-sm text-blue-100">
                {t('جديد على صحتي؟')}{' '}
                <Link to="/register" className="font-bold text-white underline underline-offset-4">{t('أنشئ حساباً مجانياً')}</Link>
              </p>
            )}
          </div>

          {/* أهم أربع خدمات مميزة — كل بطاقة وجهة حقيقية */}
          <div className="grid grid-cols-2 gap-2 sm:gap-3">
            {highlights.map((item) => {
              const Icon = item.icon
              return (
                <Link key={item.link} to={item.link}
                  className="group min-w-0 rounded-2xl border border-white/20 bg-white/10 p-3 backdrop-blur-sm transition hover:bg-white/15 sm:p-4">
                  <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-xl bg-white/20">
                    <Icon className="h-5 w-5 text-white" />
                  </div>
                  <h2 className="text-base font-extrabold text-white">{t(item.title)}</h2>
                  <p className="mt-1 text-sm leading-relaxed text-blue-100">{t(item.desc)}</p>
                </Link>
              )
            })}
          </div>
        </div>
      </section>

      {/* وصول سريع لأهم الخدمات */}
      <nav aria-label={t('وصول سريع للخدمات')} className="mx-auto w-full max-w-7xl px-4 pt-5 sm:px-6 lg:px-8">
        <div className="grid grid-cols-3 gap-2 sm:gap-3 lg:grid-cols-6">
          {quickServices.map((item) => {
            const Icon = item.icon
            return (
              <Link key={item.link} to={item.link}
                className="flex min-h-20 min-w-0 flex-col items-center justify-center gap-2 rounded-2xl border p-3 text-center transition hover:-translate-y-0.5"
                style={{ background: 'var(--surface)', borderColor: 'var(--border)', color: 'var(--text)' }}>
                <Icon className="h-6 w-6 shrink-0" style={{ color: 'var(--brand)' }} />
                <span className="text-sm font-bold leading-tight">{t(item.title)}</span>
              </Link>
            )
          })}
        </div>
      </nav>

      {sectionVisible('specialties') && (
      <section className="mx-auto w-full max-w-7xl px-4 pt-6 sm:px-6 lg:px-8" style={{ order: sectionOrder('specialties') }}>
        <UnifiedSearch />
        <div className="mt-7 flex items-center justify-between">
          <h2 className="text-lg font-extrabold text-slate-900">{t(sectionCfg('specialties')?.title || 'ابحث حسب التخصص')}</h2>
          <Link to="/doctors" className="inline-flex min-h-11 items-center px-2 text-xs font-bold text-indigo-600">{t('عرض الكل')}</Link>
        </div>
        <div className="mt-4">
          <SpecialtyCapsules items={actualSpecs} t={t}
            linkFor={name => `/doctors?specialization=${encodeURIComponent(name)}`} />
        </div>
      </section>

      )}
      {sectionVisible('features') && (
      <section className="py-12 sm:py-16" style={{ background: 'var(--surface)', order: sectionOrder('features') }}>
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="text-center mb-8">
            <div className="inline-flex items-center gap-2 bg-blue-50 text-blue-700 rounded-full px-4 py-2 text-sm font-medium mb-4">
              <CheckCircle className="h-4 w-4" />
              <span>{t('ميزاتنا المتميزة')}</span>
            </div>
            <h2 className="text-3xl font-bold mb-3 sm:text-4xl" style={{ color: 'var(--text)' }}>{t(sectionCfg('features')?.title || 'لماذا تختار صحتي؟')}</h2>
            <p className="text-lg text-gray-500 max-w-2xl mx-auto">
              {t(sectionCfg('features')?.subtitle === 'نقدم مجموعة شاملة من الخدمات الطبية المتطورة لضمان حصولك على أفضل رعاية صحية' ? 'خدمات تساعدك في حياتك الصحية اليومية' : (sectionCfg('features')?.subtitle || 'خدمات تساعدك في حياتك الصحية اليومية'))}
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
      <section className="py-12 sm:py-16" style={{ background: 'var(--bg)', order: sectionOrder('services') }}>
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="text-center mb-8">
            <h2 className="text-3xl font-bold mb-3 sm:text-4xl" style={{ color: 'var(--text)' }}>{t(sectionCfg('services')?.title || 'خدماتنا الطبية')}</h2>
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
          <div><p className="text-xs font-bold uppercase tracking-wider text-indigo-500">{t(sectionCfg('doctors')?.subtitle || 'رعاية موثوقة')}</p><h2 className="mt-1 text-2xl font-extrabold text-slate-900">{t(sectionCfg('doctors')?.title && sectionCfg('doctors').title !== 'أفضل الأطباء' ? sectionCfg('doctors').title : 'أطباء على المنصة')}</h2></div>
          <Link to="/doctors" className="flex items-center gap-1 text-xs font-bold text-indigo-600">{t('عرض الكل')} <ChevronLeft className="h-4 w-4" /></Link>
        </div>
        {featuredDoctors.length > 0 ? <div className="grid gap-4 md:grid-cols-3">{featuredDoctors.map(doctor => {
          const doctorName = doctor.full_name || doctor.name || [doctor.first_name, doctor.last_name].filter(Boolean).join(' ') || t('طبيب معتمد')
          const doctorImage = doctor.profile_image || doctor.photo_url || doctor.image_url
          return <Link key={doctor.id} to={`/doctors/${doctor.id}`} className="group flex items-center gap-3 rounded-2xl border border-slate-100 bg-white p-3 shadow-[0_8px_24px_rgba(26,39,74,.06)] transition hover:-translate-y-1 hover:shadow-lg"><div className="h-16 w-16 shrink-0 overflow-hidden rounded-2xl bg-gradient-to-br from-indigo-100 to-sky-100">{doctorImage ? <img src={doctorImage} alt={doctorName} className="h-full w-full object-cover" /> : <div className="flex h-full items-center justify-center text-indigo-600"><Stethoscope className="h-7 w-7" /></div>}</div><div className="min-w-0 flex-1"><h3 className="truncate text-sm font-extrabold text-slate-900">{doctorName}</h3><p className="mt-0.5 truncate text-xs text-slate-500">{doctor.specialization || t('طب عام')}</p><div className="mt-1 flex items-center gap-1 text-[11px] font-bold text-amber-500"><span>★</span><span>{doctor.total_reviews > 0 && doctor.rating ? doctor.rating : t('لا تقييمات بعد')}</span><span className="font-normal text-slate-400">{doctor.bookable ? t('متاح للحجز') : t('تواصل مع العيادة')}</span></div></div><ChevronLeft className="h-5 w-5 shrink-0 text-slate-300 transition group-hover:-translate-x-1" /></Link>
        })}</div> : <Link to="/doctors" className="block rounded-2xl border border-dashed border-indigo-200 bg-indigo-50/40 p-6 text-center text-sm font-bold text-indigo-700">{t('استعرض الأطباء على المنصة')}</Link>}
      </section>

      )}
      {sectionVisible('contact') && (
      <section className="py-12 sm:py-16" style={{ background: 'var(--surface)', order: sectionOrder('contact') }} id="contact">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="text-center mb-8">
            <div className="inline-flex items-center gap-2 bg-blue-50 text-blue-700 rounded-full px-4 py-2 text-sm font-medium mb-4">
              <MessageSquare className="h-4 w-4" />
              <span>{t('تواصل معنا')}</span>
            </div>
            <h2 className="text-3xl font-bold mb-3 sm:text-4xl" style={{ color: 'var(--text)' }}>{t(sectionCfg('contact')?.title || 'خدمة العملاء والشكاوى والاقتراحات')}</h2>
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
      <section className="py-12 sm:py-16" style={{ background: 'linear-gradient(135deg, var(--brand-ink) 0%, color-mix(in srgb, var(--brand-ink) 65%, var(--brand)) 100%)', order: sectionOrder('cta') }}>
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
            <Link to={isAuthenticated ? '/dashboard' : '/login'}>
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

