import { useEffect, useState } from 'react'
import { useLanguage } from '../contexts/LanguageContext'
import { Link } from 'react-router-dom'
import { useAuth } from '../contexts/AuthContext'
import { useSettings, DEFAULT_SETTINGS } from '../contexts/SettingsContext'
import UnifiedSearch from '../components/UnifiedSearch'
import SpecialtyCapsules from '../components/SpecialtyCapsules'
import HomeHero from '../components/HomeHero'
import CustomerServiceSection from '../components/CustomerServiceSection'
import { 
  Heart, 
  Stethoscope, 
  Shield, 
  CheckCircle,
  ArrowLeft,
  ChevronLeft,
  Pill,
  FileText,
  Brain,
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

  // خدمات غير مكررة في المقدمة فقط — لا تكرار لنفس الخدمات في الصفحة.
  // وجهات المقدمة (طبيب/تحليل/أشعة/دواء/ملف/مساعد/دليل) لا تظهر هنا.
  const features = [
    {
      icon: Brain,
      title: 'الصحة النفسية',
      description: 'تحدث مع مساعد نفسي أو ابحث عن طبيب نفسي',
      color: 'bg-red-50 text-red-600',
      link: '/mental-health'
    },
    {
      icon: Pill,
      title: 'تذكير ومتابعة الأدوية',
      description: 'نظّم جرعاتك واستقبل تنبيهات بمواعيدها',
      color: 'bg-cyan-50 text-cyan-700',
      link: '/medications'
    },
    {
      icon: FileText,
      title: 'الوصفات الطبية',
      description: 'عرض وإدارة وصفاتك الطبية',
      color: 'bg-blue-50 text-blue-700',
      link: '/prescriptions'
    },
    {
      icon: Shield,
      title: 'أمان البيانات',
      description: 'ملفك الطبي لا يظهر إلا لحسابك ومن تسمح له',
      color: 'bg-green-50 text-green-700',
      link: '/privacy'
    }
  ]

  return (
    <div className="home-page flex min-h-screen flex-col pb-20 lg:pb-0" style={{ background: 'var(--bg)' }}>
      {/* مقدمة تشرح استخدامات صحتي في أول 5 ثوانٍ */}
      <HomeHero
        siteName={cms?.identity?.site_name || settings.site_name}
        t={t}
      />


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
      <section className="py-8 sm:py-10" style={{ background: 'var(--surface)', order: sectionOrder('features') }} aria-label={t('خدمات صحتي')}>
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {features.map((f) => {
              const Icon = f.icon
              return (
                <Link key={f.link} to={f.link} className="group block h-full rounded-3xl border p-5 transition-all duration-300 hover:-translate-y-1 hover:shadow-xl focus-visible:outline-none focus-visible:ring-2"
                  style={{ background: 'var(--bg)', borderColor: 'var(--border)', '--tw-ring-color': 'var(--brand)' }}>
                  <div className="flex h-full flex-col">
                    <div className="mb-4 flex items-center justify-between">
                      <span className="flex h-12 w-12 items-center justify-center rounded-2xl"
                        style={{ background: f.color.includes('blue') ? 'var(--tone-blue-surface)' : f.color.includes('red') ? 'var(--tone-red-surface)' : f.color.includes('cyan') ? 'var(--tone-cyan-surface)' : 'var(--tone-green-surface)' }}>
                        <Icon className={`h-6 w-6 ${f.color.split(' ')[1]}`} />
                      </span>
                      <ArrowLeft className="h-5 w-5 transition-transform group-hover:-translate-x-1" style={{ color: 'var(--text-muted)' }} />
                    </div>
                    <h3 className="mb-2 text-lg font-extrabold" style={{ color: 'var(--text)' }}>{t(f.title)}</h3>
                    <p className="text-sm leading-relaxed" style={{ color: 'var(--text-muted)' }}>{t(f.description)}</p>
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
          return <Link key={doctor.id} to={`/doctors/${doctor.id}`} className="group flex items-center gap-3 rounded-2xl border border-slate-100 bg-white p-3 shadow-[0_8px_24px_rgba(26,39,74,.06)] transition hover:-translate-y-1 hover:shadow-lg"><div className="h-16 w-16 shrink-0 overflow-hidden rounded-2xl bg-gradient-to-br from-indigo-100 to-sky-100">{doctorImage ? <img src={doctorImage} alt={doctorName} className="h-full w-full object-cover" /> : <div className="flex h-full items-center justify-center text-indigo-600"><Stethoscope className="h-7 w-7" /></div>}</div><div className="min-w-0 flex-1"><h3 className="break-words text-sm font-extrabold leading-snug text-slate-900">{doctorName}</h3><p className="mt-0.5 break-words text-xs leading-snug text-slate-500">{doctor.specialization || t('طب عام')}</p>{/* هـ1: التقييم سطر ثابت الارتفاع وحده (نجمة فقط عند وجود تقييم فعلي)، وحالة الحجز سطر تالٍ — لا تراكب ولا قص */}<div className="mt-1.5 flex min-h-5 items-center gap-1 text-xs font-bold" style={{ color: doctor.total_reviews > 0 && doctor.rating ? 'var(--rating)' : 'var(--text-muted)' }}>{doctor.total_reviews > 0 && doctor.rating ? <><span aria-hidden="true">★</span><span>{doctor.rating}</span><span className="font-normal" style={{ color: 'var(--text-muted)' }}>({doctor.total_reviews})</span></> : <span className="font-semibold">{t('لا تقييمات بعد')}</span>}</div><div className="mt-1 flex min-h-6 items-center"><span className="inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-bold" style={doctor.bookable ? { background: 'var(--success-surface)', color: 'var(--success)' } : { background: 'var(--surface-2)', color: 'var(--text-muted)' }}>{doctor.bookable ? t('متاح للحجز') : t('تواصل مع العيادة')}</span></div></div><ChevronLeft className="h-5 w-5 shrink-0 text-slate-300 transition group-hover:-translate-x-1" /></Link>
        })}</div> : <Link to="/doctors" className="block rounded-2xl border border-dashed border-indigo-200 bg-indigo-50/40 p-6 text-center text-sm font-bold text-indigo-700">{t('استعرض الأطباء على المنصة')}</Link>}
      </section>

      )}
      {sectionVisible('contact') && (
        <CustomerServiceSection
          title={sectionCfg('contact')?.title || 'خدمة العملاء والشكاوى والاقتراحات'}
          subtitle={sectionCfg('contact')?.subtitle || 'رأيك يهمنا — نتابع جميع الرسائل ونرد عليها في أقرب وقت'}
          order={sectionOrder('contact')}
        />
      )}
      {/* هـ2: ألوان CTA من توكنز --cta-* فقط — الفاتح كما كان،
          والداكن سطح/براند بنص مقروء لا لافندر+أبيض */}
      {sectionVisible('cta') && (
      <section className="py-12 sm:py-16" style={{ background: 'linear-gradient(135deg, var(--cta-from) 0%, var(--cta-to) 100%)', color: 'var(--cta-fg)', order: sectionOrder('cta') }}>
        <div className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 text-center">
          <div className="w-16 h-16 rounded-2xl flex items-center justify-center mx-auto mb-6" style={{ background: 'var(--cta-icon-bg)' }}>
            <Heart className="h-8 w-8" style={{ color: 'var(--cta-fg)' }} />
          </div>
          <h2 className="text-4xl font-bold mb-4" style={{ color: 'var(--cta-fg)' }}>{t(sectionCfg('cta')?.title || 'ابدأ رحلتك الصحية اليوم')}</h2>
          <p className="text-xl mb-10 max-w-2xl mx-auto leading-relaxed" style={{ color: 'var(--cta-muted)' }}>
            {t(sectionCfg('cta')?.subtitle || 'أنشئ حسابك وتابع ملفك الطبي ومواعيدك من مكان واحد')}
          </p>
          <div className="flex flex-col sm:flex-row gap-4 justify-center">
            {!isAuthenticated && (
              <Link to="/register">
                <button className="flex items-center gap-3 font-bold px-8 py-4 rounded-2xl transition-all shadow-xl text-base hover:opacity-90" style={{ background: 'var(--cta-btn-bg)', color: 'var(--cta-btn-fg)' }}>
                  <CheckCircle className="h-5 w-5" />
                  <span>{t('إنشاء حساب مجاني')}</span>
                </button>
              </Link>
            )}
            <Link to={isAuthenticated ? '/dashboard' : '/login'}>
              <button className="flex items-center gap-3 border-2 font-semibold px-8 py-4 rounded-2xl transition-all text-base hover:opacity-90" style={{ borderColor: 'var(--cta-outline)', color: 'var(--cta-fg)' }}>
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

