import { lazy, Suspense } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { Pill, ClipboardList, BookOpenCheck, BellRing } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'
import { useAuth } from '../contexts/AuthContext'

const PrescriptionsPage = lazy(() => import('./PrescriptionsPage'))
const MedicationOrderPage = lazy(() => import('./MedicationOrderPage'))
const MedicationTrackingPage = lazy(() => import('./MedicationTrackingPage'))
const DrugInfoPanel = lazy(() => import('../components/DrugInfoPanel'))

/**
 * خدمة واحدة «الصيدلية والأدوية» بتبويبات: الأدوية وبدائلها (للمريض)
 * أو الوصفات (للطبيب)، طلب الأدوية من الصيدلية، وتذكير ومتابعة
 * الأدوية مدمجًا هنا بكل وظائفه. المسارات القديمة باقية كما هي
 * (/prescriptions و/medication-orders و/medications) فلا تنكسر
 * روابط الإشعارات، ورابط /medications القديم يفتح قسم التذكير
 * والمتابعة داخل هذه الصفحة مباشرة.
 */
export default function PharmacyServicesPage() {
  const { t } = useLanguage()
  const { user } = useAuth()
  const location = useLocation()
  const tabParam = new URLSearchParams(location.search).get('tab')
  const isTracking = location.pathname.startsWith('/medications')
    || tabParam === 'tracking'
  const isOrders = !isTracking
    && (location.pathname.startsWith('/medication-orders')
      || tabParam === 'orders')
  const canOrder = ['patient', 'pharmacy'].includes(user?.user_type)
  const canTrack = ['patient', 'doctor', 'pharmacy'].includes(user?.user_type)
  const isDoctor = user?.user_type === 'doctor'
  const active = isTracking && canTrack ? 'tracking'
    : isOrders && canOrder ? 'orders' : 'info'

  const tabClass = (isActive) =>
    `flex min-h-11 items-center gap-2 rounded-full px-4 py-2 text-sm font-bold transition active:scale-[0.98] ${
      isActive ? 'shadow-sm' : ''
    }`
  const tabStyle = (isActive) => isActive
    ? { background: 'var(--brand)', color: 'var(--brand-contrast, #fff)' }
    : { background: 'var(--surface-2)', color: 'var(--text-muted)' }

  return (
    <div>
      <div className="mx-auto w-full max-w-7xl px-4 pt-6 sm:px-6 lg:px-8">
        <h1 className="mb-3 text-2xl font-bold" style={{ color: 'var(--text)' }}>
          {t('الصيدلية والأدوية')}
        </h1>
        <div className="flex flex-wrap gap-2" role="tablist" aria-label={t('الصيدلية والأدوية')}>
          <Link to="/prescriptions" role="tab" aria-selected={active === 'info'}
            className={`${tabClass(active === 'info')} max-w-full text-start leading-snug`} style={tabStyle(active === 'info')}>
            {isDoctor
              ? <><ClipboardList className="h-4 w-4 shrink-0" /> {t('الوصفات الدوائية')}</>
              : <><BookOpenCheck className="h-4 w-4 shrink-0" /> {t('الأدوية وبدائلها وتفاعل الأدوية وتوزيع الأدوية ونصائح حولها')}</>}
          </Link>
          {canOrder && (
            <Link to="/medication-orders" role="tab" aria-selected={active === 'orders'}
              className={tabClass(active === 'orders')} style={tabStyle(active === 'orders')}>
              <Pill className="h-4 w-4" /> {t('طلب الأدوية من الصيدلية')}
            </Link>
          )}
          {canTrack && (
            <Link to="/medications" role="tab" aria-selected={active === 'tracking'}
              data-medication-tracking-tab
              className={tabClass(active === 'tracking')} style={tabStyle(active === 'tracking')}>
              <BellRing className="h-4 w-4" /> {t('تذكير ومتابعة الأدوية')}
            </Link>
          )}
        </div>
      </div>
      <Suspense fallback={<div className="flex min-h-[40vh] items-center justify-center"><div className="h-10 w-10 animate-spin rounded-full border-b-2" style={{ borderColor: 'var(--brand)' }} /></div>}>
        {active === 'tracking'
          ? <MedicationTrackingPage embedded />
          : active === 'orders'
            ? <MedicationOrderPage />
            : isDoctor ? <PrescriptionsPage /> : <DrugInfoPanel />}
      </Suspense>
    </div>
  )
}
