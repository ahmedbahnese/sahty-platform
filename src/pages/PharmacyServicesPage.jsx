import { lazy, Suspense } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { Pill, ClipboardList } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'
import { useAuth } from '../contexts/AuthContext'

const PrescriptionsPage = lazy(() => import('./PrescriptionsPage'))
const MedicationOrderPage = lazy(() => import('./MedicationOrderPage'))

/**
 * خدمة واحدة «الصيدلية والوصفات»: الوصفات الدوائية وطلب الأدوية من
 * الصيدلية في صفحة واحدة بتبويبين. المساران القدامى باقيان كما هما
 * (/prescriptions و/medication-orders) وكلٌّ يفتح تبويبه، فلا تنكسر
 * روابط الإشعارات أو الروابط العميقة. الطبيب يرى تبويب الوصفات فقط.
 */
export default function PharmacyServicesPage() {
  const { t } = useLanguage()
  const { user } = useAuth()
  const location = useLocation()
  const isOrders = location.pathname.startsWith('/medication-orders')
  const canOrder = ['patient', 'pharmacy'].includes(user?.user_type)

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
          {t('الصيدلية والوصفات')}
        </h1>
        <div className="flex flex-wrap gap-2" role="tablist" aria-label={t('الصيدلية والوصفات')}>
          <Link to="/prescriptions" role="tab" aria-selected={!isOrders}
            className={tabClass(!isOrders)} style={tabStyle(!isOrders)}>
            <ClipboardList className="h-4 w-4" /> {t('الوصفات الدوائية')}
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
        {isOrders && canOrder ? <MedicationOrderPage /> : <PrescriptionsPage />}
      </Suspense>
    </div>
  )
}
