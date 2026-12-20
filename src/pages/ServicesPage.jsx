import { useState } from 'react'
import { useLanguage } from '../contexts/LanguageContext'
import { useNavigate } from 'react-router-dom'
import { Button } from '@/components/ui/button'
import { DetailDrawer } from '../components/orders/OrdersUI'
import { 
  Calendar, 
  Video, 
  Pill, 
  FileText, 
  Heart, 
  Phone, 
  Home,
  Shield,
  Stethoscope,
  Brain,
  Baby,
  Activity,
  Droplets,
  MapPin,
  Clock,
  CheckCircle,
  ArrowRight,
  ArrowLeft
} from 'lucide-react'

export default function ServicesPage() {
  const { t } = useLanguage()
  const [selectedCategory, setSelectedCategory] = useState('all')
  const [openService, setOpenService] = useState(null)
  const navigate = useNavigate()

  const serviceCategories = [
    { id: 'all', name: 'جميع الخدمات', icon: Stethoscope },
    { id: 'consultation', name: 'الاستشارات الطبية', icon: Video },
    { id: 'home_visit', name: 'الزيارة المنزلية', icon: Home },
    { id: 'emergency', name: 'خدمات الطوارئ', icon: Phone },
    { id: 'specialized', name: 'خدمات متخصصة', icon: Heart }
  ]

  const services = [
    {
      id: 1,
      category: 'consultation',
      title: 'حجز المواعيد الطبية',
      description: 'احجز موعدك مع أفضل الأطباء في مختلف التخصصات بسهولة ويسر',
      icon: Calendar,
      features: ['حجز فوري', 'تأكيد الموعد', 'تذكيرات تلقائية', 'إلغاء مجاني'],
      price: 'مجاني',
      duration: 'فوري',
      popular: true
    },
    {
      id: 2,
      category: 'consultation',
      title: 'الاستشارات الطبية عن بُعد',
      description: 'احصل على استشارة طبية فورية من خلال مكالمات الفيديو مع أطباء معتمدين',
      icon: Video,
      features: ['متاح 24/7', 'أطباء معتمدون', 'سرية تامة', 'تقرير طبي'],
      price: 'السعر يحدد عند الطلب',
      duration: '30 دقيقة',
      popular: false
    },
    {
      id: 3,
      category: 'emergency',
      title: 'خدمة الطوارئ الطبية',
      description: 'خدمة طوارئ متاحة على مدار الساعة للحالات العاجلة والطارئة',
      icon: Phone,
      features: ['متاح 24/7', 'استجابة سريعة', 'فريق متخصص', 'تنسيق الإسعاف'],
      price: 'السعر يحدد عند الطلب',
      duration: 'فوري',
      popular: false
    },
    {
      id: 4,
      category: 'specialized',
      title: 'بنك الدم الرقمي',
      description: 'منصة لطلبات الدم وتسجيل المتبرعين والعثور على نقاط التبرع القريبة',
      icon: Droplets,
      features: ['شبكة متبرعين', 'طلبات طارئة', 'فحص الأهلية', 'تتبع التبرعات'],
      price: 'مجاني',
      duration: 'حسب الحاجة',
      popular: true
    },
    {
      id: 5,
      category: 'specialized',
      title: 'تحليل الصور الطبية بالذكاء الاصطناعي',
      description: 'تحليل متقدم للأشعة والصور الطبية باستخدام تقنيات الذكاء الاصطناعي',
      icon: Brain,
      features: ['تحليل دقيق', 'نتائج سريعة', 'تقرير مفصل', 'مراجعة طبية'],
      price: 'السعر يحدد عند الطلب',
      duration: '24 ساعة',
      popular: false
    },
    {
      id: 6,
      category: 'specialized',
      title: 'برامج الصحة النفسية',
      description: 'جلسات علاج نفسي وبرامج دعم للصحة النفسية والعقلية',
      icon: Heart,
      features: ['حجز طبيب نفسي حقيقي', 'شات دعم نفسي ذكي', 'تحويل للطبيب عند الحاجة', 'سرية تامة'],
      price: 'مجاني',
      duration: 'فوري',
      popular: false
    },
    {
      id: 7,
      category: 'specialized',
      title: 'رعاية الأمومة والطفولة',
      description: 'برامج شاملة لرعاية الحوامل والأطفال من الولادة حتى المراهقة',
      icon: Baby,
      features: ['متابعة الحمل', 'رعاية الأطفال', 'تطعيمات', 'استشارات تغذية'],
      price: 'السعر يحدد عند الطلب',
      duration: 'حسب البرنامج',
      popular: true
    },
    {
      id: 8,
      category: 'specialized',
      title: 'برامج اللياقة والتغذية',
      description: 'إرشادات لياقة وتغذية صحية ونصائح حسب مشكلتك، مع حجز أطباء التغذية وتوجيهك لمختص عند الحاجة',
      icon: Activity,
      features: ['إرشادات غذائية', 'نصائح لياقة', 'أسئلة وأجوبة فورية', 'توجيه لمختص'],
      price: 'السعر يحدد عند الطلب',
      duration: 'شهري',
      popular: false,
    },
    {
      id: 9,
      category: 'emergency',
      title: 'خدمة الإسعاف الذكي',
      description: 'خدمة إسعاف متطورة مع تتبع GPS وتنسيق مع أقرب المستشفيات',
      icon: MapPin,
      features: ['تتبع GPS', 'استجابة سريعة', 'تنسيق المستشفيات', 'فريق مدرب'],
      price: 'السعر يحدد عند الطلب',
      duration: '15-30 دقيقة',
      popular: false
    },
    {
      id: 10,
      category: 'home_visit',
      title: 'زيارة الطبيب المنزلية',
      description: 'يأتي إليك الطبيب في المنزل للكشف والتشخيص وكتابة الوصفة الطبية',
      icon: Stethoscope,
      features: ['كشف كامل في المنزل', 'وصفة طبية فورية', 'تقرير طبي موثّق', 'أطباء معتمدون'],
      price: 'السعر يحدد عند الطلب',
      duration: '45-60 دقيقة',
      popular: true
    },
    {
      id: 11,
      category: 'home_visit',
      title: 'تمريض منزلي — إقامة',
      description: 'خدمة تمريض احترافية للمرضى الذين يحتاجون رعاية تمريضية مستمرة في المنزل',
      icon: Heart,
      features: ['ممرض/ة معتمد/ة', 'رعاية 12 أو 24 ساعة', 'قياس العلامات الحيوية', 'تقارير يومية'],
      price: 'السعر يحدد عند الطلب',
      duration: 'حسب الحاجة',
      popular: false
    },
    {
      id: 12,
      category: 'home_visit',
      title: 'تمريض منزلي — إجراء طبي',
      description: 'إجراء تمريضي في المنزل كالحقن والتضميد وضغط الدم وقياس السكر وإعطاء الحقنة الوريدية',
      icon: Activity,
      features: ['حقن وريدية وعضلية', 'تضميد الجروح', 'قياس السكر والضغط', 'تركيب كانيولا'],
      price: 'السعر يحدد عند الطلب',
      duration: '20-30 دقيقة',
      popular: false
    },
    {
      id: 13,
      category: 'home_visit',
      title: 'تحاليل مخبرية منزلية',
      description: 'طلب التحاليل من منزلك — يأتي الفني لسحب العينة وإرسال النتيجة إلكترونياً',
      icon: CheckCircle,
      features: ['سحب عينات في المنزل', 'نتائج إلكترونية', 'تحاليل شاملة', 'تحليل يوم العمل'],
      price: 'السعر يحدد عند الطلب',
      duration: '24-48 ساعة',
      popular: false
    },
    {
      id: 14,
      category: 'home_visit',
      title: 'أشعة منزلية',
      description: 'وحدة أشعة متنقلة تأتي إلى منزلك لإجراء الأشعة السينية والموجات الصوتية',
      icon: MapPin,
      features: ['أشعة X متنقلة', 'موجات صوتية', 'تقرير فوري', 'تنسيق مع طبيبك'],
      price: 'السعر يحدد عند الطلب',
      duration: '30-60 دقيقة',
      popular: false
    }
  ]

  const tones = ['var(--tone-blue-surface)', 'var(--tone-indigo-surface)', 'var(--tone-red-surface)', 'var(--tone-cyan-surface)', 'var(--tone-green-surface)', 'var(--tone-orange-surface)']
  const filteredServices = selectedCategory === 'all' 
    ? services 
    : services.filter(service => service.category === selectedCategory)

  const serviceRoutes = {
    1: '/doctors',
    2: '/consultations',
    3: '/emergency',
    4: '/blood-bank',
    5: '/ai-assistant',
    6: '/mental-health',
    7: '/maternity-child',
    8: '/fitness-nutrition',
    9: '/emergency',
    10: '/nursing?type=' + encodeURIComponent('زيارة طبيب منزلية'),
    11: '/nursing?type=' + encodeURIComponent('تمريض منزلي — إقامة'),
    12: '/nursing?type=' + encodeURIComponent('إجراء تمريضي'),
    13: '/lab-requests',
    14: '/radiology'
  }

  const handleServiceRequest = (serviceId) => {
    const route = serviceRoutes[serviceId]
    if (route) navigate(route)
  }

  return (
    <div className="min-h-screen py-8" style={{ background: 'var(--bg)', color: 'var(--text)' }}>
      <div className="mx-auto w-full max-w-7xl px-4 sm:px-6 lg:px-8">
        {/* الرأس */}
        <div className="mb-8 text-center sm:mb-10">
          <h1 className="mb-3 text-3xl font-black sm:text-4xl">
            {t('خدماتنا الطبية')}
          </h1>
          <p className="mx-auto max-w-3xl text-base leading-8 sm:text-lg" style={{ color: 'var(--text-muted)' }}>
            {t('نقدم مجموعة شاملة من الخدمات الطبية المتطورة لضمان حصولك على أفضل رعاية صحية')}
          </p>
        </div>

        {/* فئات الخدمات */}
        <div className="mb-8">
          <div className="flex flex-wrap justify-center gap-2 sm:gap-3">
            {serviceCategories.map((category) => {
              const IconComponent = category.icon
              return (
                <button
                  key={category.id}
                  onClick={() => setSelectedCategory(category.id)}
                  aria-pressed={selectedCategory === category.id}
                  className="flex min-h-11 items-center rounded-full border px-4 py-2.5 transition active:scale-[0.98] sm:px-5"
                  style={selectedCategory === category.id
                    ? { background: 'var(--brand)', borderColor: 'var(--brand)', color: 'var(--brand-contrast)' }
                    : { background: 'var(--surface)', borderColor: 'var(--border)', color: 'var(--text)' }}
                >
                  <IconComponent className="h-5 w-5 ml-2" />
                  <span className="font-medium">{t(category.name)}</span>
                </button>
              )
            })}
          </div>
        </div>

        {/* عدد الخدمات */}
        <div className="mb-6">
          <p className="text-center text-sm font-semibold" style={{ color: 'var(--text-muted)' }}>
            {t('{count} خدمة متاحة', { count: filteredServices.length })}
          </p>
        </div>

        {/* قائمة الخدمات — بطاقات كالرئيسية، والضغط يفتح صفحة عائمة */}
        <div className="grid grid-cols-1 gap-6 md:grid-cols-2 lg:grid-cols-3">
          {filteredServices.map((service, i) => {
            const IconComponent = service.icon
            return (
              <button key={service.id} type="button" onClick={() => setOpenService(service)}
                className="group rounded-2xl border p-8 text-start transition-all duration-300 hover:-translate-y-1 hover:shadow-xl"
                style={{ background: 'var(--surface)', borderColor: 'var(--border)', color: 'var(--text)' }}>
                <div className="mb-5 flex h-14 w-14 items-center justify-center rounded-2xl" style={{ background: tones[i % tones.length] }}>
                  <IconComponent className="h-7 w-7" style={{ color: 'var(--brand)' }} />
                </div>
                <div className="flex items-start justify-between gap-2">
                  <h3 className="mb-3 text-xl font-bold">{t(service.title)}</h3>
                  {service.popular && (
                    <span className="shrink-0 rounded-full px-2.5 py-1 text-xs font-bold" style={{ background: 'var(--success-surface, var(--surface-2))', color: 'var(--success, var(--brand))' }}>
                      {t('الأكثر طلباً')}
                    </span>
                  )}
                </div>
                <p className="text-sm leading-relaxed" style={{ color: 'var(--text-muted)' }}>{t(service.description)}</p>
                <div className="mt-4 flex items-center gap-2 text-sm font-medium transition-all group-hover:gap-3" style={{ color: 'var(--brand)' }}>
                  <span>{t('تعرف أكثر')}</span>
                  <ArrowLeft className="h-4 w-4" />
                </div>
              </button>
            )
          })}
        </div>

        {/* صفحة الخدمة العائمة */}
        <DetailDrawer open={!!openService} onClose={() => setOpenService(null)}
          title={openService ? t(openService.title) : ''} subtitle={openService ? t(openService.description) : ''}>
          {openService && (
            <div className="space-y-5 p-5" style={{ color: 'var(--text)' }}>
              <div className="space-y-2">
                {openService.features.map((feature, index) => (
                  <div key={index} className="flex items-center text-sm" style={{ color: 'var(--text-muted)' }}>
                    <CheckCircle className="ml-2 h-4 w-4 shrink-0" style={{ color: 'var(--success, var(--brand))' }} />
                    <span>{t(feature)}</span>
                  </div>
                ))}
              </div>
              <div className="flex items-center justify-between text-sm" style={{ color: 'var(--text-muted)' }}>
                <div className="flex items-center"><Clock className="ml-1 h-4 w-4" /><span>{t(openService.duration)}</span></div>
                <div className="font-black" style={{ color: 'var(--brand)' }}>{t(openService.price)}</div>
              </div>
              <Button onClick={() => handleServiceRequest(openService.id)} className="flex w-full items-center justify-center">
                {t('طلب الخدمة')}
                <ArrowRight className="mr-2 h-4 w-4" />
              </Button>
            </div>
          )}
        </DetailDrawer>

        {/* قسم المزايا */}
        <div className="mt-10 rounded-3xl border p-6 shadow-sm sm:p-8" style={{ background: 'var(--surface)', borderColor: 'var(--border)' }}>
          <div className="text-center mb-8">
            <h2 className="mb-3 text-2xl font-black sm:text-3xl">
              {t('لماذا تختار خدماتنا؟')}
            </h2>
            <p className="mx-auto max-w-2xl leading-7" style={{ color: 'var(--text-muted)' }}>
              {t('نحن ملتزمون بتقديم أعلى مستويات الرعاية الصحية باستخدام أحدث التقنيات')}
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-8">
            <div className="text-center">
              <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-2xl" style={{ background: 'var(--info-surface, var(--surface-2))' }}>
                <Shield className="h-7 w-7" style={{ color: 'var(--brand)' }} />
              </div>
              <h3 className="mb-2 text-lg font-black">
                {t('أمان وخصوصية')}
              </h3>
              <p style={{ color: 'var(--text-muted)' }}>
                {t('بياناتك الطبية محمية بأعلى معايير الأمان والخصوصية')}
              </p>
            </div>

            <div className="text-center">
              <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-2xl" style={{ background: 'var(--info-surface, var(--surface-2))' }}>
                <Stethoscope className="h-7 w-7" style={{ color: 'var(--brand)' }} />
              </div>
              <h3 className="mb-2 text-lg font-black">
                {t('أطباء معتمدون')}
              </h3>
              <p style={{ color: 'var(--text-muted)' }}>
                {t('جميع أطبائنا معتمدون ومرخصون من الجهات المختصة')}
              </p>
            </div>

            <div className="text-center">
              <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-2xl" style={{ background: 'var(--info-surface, var(--surface-2))' }}>
                <Clock className="h-7 w-7" style={{ color: 'var(--brand)' }} />
              </div>
              <h3 className="mb-2 text-lg font-black">
                {t('متاح 24/7')}
              </h3>
              <p style={{ color: 'var(--text-muted)' }}>
                {t('خدماتنا متاحة على مدار الساعة لضمان حصولك على الرعاية عند الحاجة')}
              </p>
            </div>
          </div>
        </div>

        {/* دعوة للعمل */}
        <div className="mt-8 rounded-3xl p-6 text-center shadow-sm sm:p-8" style={{ background: 'linear-gradient(135deg, var(--brand-ink, var(--brand)) 0%, var(--brand) 100%)', color: 'var(--brand-contrast)' }}>
          <h3 className="mb-3 text-2xl font-black">
            {t('هل تحتاج مساعدة في اختيار الخدمة المناسبة؟')}
          </h3>
          <p className="mb-6 leading-7 opacity-90">
            {t('تواصل مع فريق الدعم الطبي للحصول على استشارة مجانية')}
          </p>
          <div className="flex flex-col sm:flex-row gap-4 justify-center">
            <Button onClick={() => { window.location.href = 'mailto:saheaty@gmail.com' }} style={{ background: 'var(--brand-contrast)', color: 'var(--brand)' }}>
              {t('تواصل معنا')}
            </Button>
            <Button onClick={() => navigate('/directory')} variant="outline" style={{ borderColor: 'var(--brand-contrast)', color: 'var(--brand-contrast)' }}>
              {t('دليل الخدمات')}
            </Button>
          </div>
        </div>
      </div>
    </div>
  )
}

