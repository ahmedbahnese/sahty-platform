import { lazy, Suspense } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { Pill, ClipboardList, BookOpenCheck } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'
import { useAuth } from '../contexts/AuthContext'

const PrescriptionsPage = lazy(() => import('./PrescriptionsPage'))
const MedicationOrderPage = lazy(() => import('./MedicationOrderPage'))
const DrugInfoPanel = lazy(() => import('../components/DrugInfoPanel'))

/**
 * خدمة واحدة «الصيدلية والأدوية»: للمريض تبويب «الأدوية وبدائلها
 * وتفاعل الأدوية وتوزيع الأدوية ونصائح حولها» بدل تبويب الوصفات
 * الدوائية (طلب أحمد)، وطلب الأدوية من الصيدلية يبقى يعمل.
 * المساران القدامى باقيان (/prescriptions و/medication-orders) فلا
 * تنكسر روابط الإشعارات. الطبيب يرى تبويب الوصفات فقط كما كان.
 */
export default function PharmacyServicesPage() {
  const { t } = useLanguage()
  const { user } = useAuth()
  const location = useLocation()
  const isOrders = location.pathname.startsWith('/medication-orders')
  const canOrder = ['patient', 'pharmacy'].includes(user?.user_type)
  const isDoctor = user?.user_type === 'doctor'

  const tabClass = (active) =>
    `flex items-center gap-2 rounded-full px-4 py-2 text-sm font-bold transition active:scale-[0.98] ${
      active ? 'shadow-sm' : ''
    }`
  const tabStyle = (active) => active
    ? { background: 'var(--brand)', color: 'var(--brand-contrast, #fff)' }
    : { background: 'var(--surface-2)', color: 'var(--text-muted)' }

  return (
    <div>
      <div className="mx-auto w-full max-w-7xl px-4 pt-6 sm:px-6 lg:px-8">
        <h1 className="mb-3 text-2xl font-bold" style={{ color: 'var(--text)' }}>
          {t('الصيدلية والأدوية')}
        </h1>
        <div className="flex flex-wrap gap-2" role="tablist" aria-label={t('الصيدلية والأدوية')}>
          <Link to="/prescriptions" role="tab" aria-selected={!isOrders}
            className={`${tabClass(!isOrders)} max-w-full text-start leading-snug`} style={tabStyle(!isOrders)}>
            {isDoctor
              ? <><ClipboardList className="h-4 w-4 shrink-0" /> {t('الوصفات الدوائية')}</>
              : <><BookOpenCheck className="h-4 w-4 shrink-0" /> {t('الأدوية وبدائلها وتفاعل الأدوية وتوزيع الأدوية ونصائح حولها')}</>}
          </Link>
          {canOrder && (
            <Link to="/medication-orders" role="tab" aria-selected={isOrders}
              className={tabClass(isOrders)} style={tabStyle(isOrders)}>
              <Pill className="h-4 w-4" /> {t('طلب الأدوية من الصيدلية')}
            </Link>
          )}
        </div>
      </div>
      <Suspense fallback={<div className="flex min-h-[40vh] items-center justify-center"><div className="h-10 w-10 animate-spin rounded-full border-b-2" style={{ borderColor: 'var(--brand)' }} /></div>}>
        {isOrders && canOrder ? <MedicationOrderPage /> : isDoctor ? <PrescriptionsPage /> : <DrugInfoPanel />}
      </Suspense>
    </div>
  )
}
