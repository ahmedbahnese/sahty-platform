import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Building2,
  Beaker,
  Bot,
  CalendarDays,
  ChevronLeft,
  ClipboardList,
  FileText,
  Heart,
  Home,
  Inbox,
  LayoutDashboard,
  Pill,
  Search,
  Settings,
  ShieldCheck,
  Stethoscope,
  Users,
  Video,
  X,
} from 'lucide-react'
import { useAuth } from '../contexts/AuthContext'
import { useLanguage } from '../contexts/LanguageContext'

const ROLE_LABELS = {
  patient: 'حساب المريض',
  doctor: 'حساب الطبيب',
  nurse: 'حساب التمريض',
  pharmacy: 'حساب الصيدلية',
  lab: 'حساب المعمل',
  radiology_center: 'حساب مركز الأشعة',
  hospital: 'حساب المستشفى',
  blood_bank: 'حساب المخزون والفصائل',
  admin: 'لوحة الإدارة',
  super_admin: 'لوحة مدير النظام',
}

const NAVIGATION = {
  guest: [
    ['home', '/', 'الرئيسية', Home],
    ['directory', '/directory', 'الدليل الطبي', Building2],
    ['doctors', '/doctors', 'الأطباء', Stethoscope],
    ['services', '/services', 'الخدمات', ClipboardList],
    ['symptom-checker', '/symptom-checker', 'فاحص الأعراض', Activity],
    ['blood-bank', '/blood-bank', 'بنك الدم', Heart],
    ['emergency', '/emergency', 'الطوارئ', AlertTriangle],
    ['login', '/login', 'تسجيل الدخول', Users],
    ['register', '/register', 'إنشاء حساب', Settings],
  ],
  patient: [
    ['dashboard', '/dashboard', 'لوحة التحكم', Home],
    ['directory', '/directory', 'الدليل الطبي', Building2],
    ['doctors', '/doctors', 'الأطباء', Stethoscope],
    ['appointments', '/appointments', 'المواعيد', CalendarDays],
    ['medical-record', '/medical-record', 'الملف الطبي', ClipboardList],
    ['prescriptions', '/prescriptions', 'الصيدلية والأدوية', Pill],
    ['medications', '/medications', 'تذكير ومتابعة الأدوية', Pill],
    ['lab-requests', '/lab-requests', 'التحاليل', Beaker],
    ['radiology', '/radiology', 'الأشعة', Activity],
    ['family-health', '/family-health', 'صحة الأسرة', Users],
    ['blood-bank', '/blood-bank', 'بنك الدم', Heart],
    ['emergency', '/emergency', 'الطوارئ', AlertTriangle],
    ['ai-assistant', '/ai-assistant', 'المساعد الذكي', Bot],
    ['notifications', '/dashboard', 'الإشعارات', Activity],
    ['settings', '/account-settings', 'الإعدادات', Settings],
  ],
  // لوحة الطبيب (مرحلة 3): بلا روابط قائمة الأطباء ولا الملف
  // الطبي العام — الوظائف باقية في المنصة لأصحابها، لا حذف بيانات.
  doctor: [
    ['dashboard', '/dashboard', 'لوحة التحكم', Home],
    ['provider', '/provider?tab=profile', 'بروفايل الطبيب', Stethoscope],
    ['provider-clinics', '/provider?tab=clinics', 'عياداتي', Building2],
    ['provider-services', '/provider?tab=services', 'خدماتي وأسعارها', ClipboardList],
    ['provider-hours', '/provider?tab=hours', 'أيام وساعات العمل', CalendarDays],
    ['provider-schedule', '/provider?tab=schedule', 'جدول المواعيد', CalendarDays],
    ['provider-inbox', '/provider?tab=inbox', 'صندوق الطلبات', Inbox],
    ['provider-reviews', '/provider?tab=reviews', 'تقييمات الخدمة', Activity],
    ['doctor-patients', '/doctor/patients', 'مرضاي', Users],
    ['appointments', '/appointments', 'مواعيد المرضى', CalendarDays],
    ['consultations', '/consultations', 'استشارات الفيديو', Video],
    ['prescriptions', '/prescriptions', 'الوصفات الدوائية', Pill],
    ['lab-requests', '/lab-requests', 'التحاليل', Beaker],
    ['radiology', '/radiology', 'الأشعة', Activity],
    ['directory', '/directory', 'الدليل الطبي', Building2],
    ['blood-bank', '/blood-bank', 'بنك الدم', Heart],
    ['ai-assistant', '/ai-assistant', 'المساعد الذكي', Bot],
    ['settings', '/account-settings', 'إعدادات الحساب', Settings],
  ],
  // لوحة التمريض (مرحلة 2): بلا روابط دليل الأطباء ولا الملف الطبي —
  // الوظائف باقية في المنصة لأصحابها، لا تُحذف أي بيانات أو صفحة.
  nurse: [
    ['dashboard', '/dashboard', 'لوحة التحكم', Home],
    ['provider', '/provider?tab=profile', 'بروفايل التمريض', Heart],
    ['provider-services', '/provider?tab=services', 'خدمات التمريض وأسعارها', ClipboardList],
    ['provider-hours', '/provider?tab=hours', 'أيام وساعات العمل', CalendarDays],
    ['provider-inbox', '/provider?tab=inbox', 'صندوق الطلبات والحجوزات', Inbox],
    ['nursing', '/nursing', 'طلبات التمريض', Heart],
    ['provider-reviews', '/provider?tab=reviews', 'تقييمات الخدمة', Activity],
    ['consultations', '/consultations', 'الاستشارات', Video],
    ['blood-bank', '/blood-bank', 'بنك الدم', Heart],
    ['settings', '/account-settings', 'إعدادات الحساب', Settings],
  ],
  // لوحة الصيدلية (مرحلة 6): بلا ملف طبي/أطباء — مخزون بفئات وتوصيل.
  pharmacy: [
    ['dashboard', '/dashboard', 'لوحة التحكم', Home],
    ['provider', '/provider?tab=profile', 'بروفايل الصيدلية', Building2],
    ['provider-services', '/provider?tab=services', 'المخزون والمنتجات', ClipboardList],
    ['provider-hours', '/provider?tab=hours', 'ساعات العمل', CalendarDays],
    ['provider-inbox', '/provider?tab=inbox', 'صندوق طلبات الأدوية', Inbox],
    ['provider-reviews', '/provider?tab=reviews', 'تقييمات الخدمة', Activity],
    ['medication-orders', '/medication-orders', 'الصيدلية والأدوية', Pill],
    ['directory', '/directory', 'الدليل الطبي', Building2],
    ['settings', '/account-settings', 'إعدادات الحساب', Settings],
  ],
  // لوحة المعمل (مرحلة 5): بلا ملف طبي/أطباء — تحاليل ومزارع وسحب.
  lab: [
    ['dashboard', '/dashboard', 'لوحة التحكم', Home],
    ['provider', '/provider?tab=profile', 'بروفايل المعمل', Building2],
    ['provider-services', '/provider?tab=services', 'أنواع التحاليل والمزارع', ClipboardList],
    ['provider-hours', '/provider?tab=hours', 'ساعات العمل', CalendarDays],
    ['provider-inbox', '/provider?tab=inbox', 'صندوق طلبات التحاليل', Inbox],
    ['provider-reviews', '/provider?tab=reviews', 'تقييمات الخدمة', Activity],
    ['lab-requests', '/lab-requests', 'طلبات التحاليل والنتائج', Beaker],
    ['directory', '/directory', 'الدليل الطبي', Building2],
    ['settings', '/account-settings', 'إعدادات الحساب', Settings],
  ],
  // لوحة الأشعة (مرحلة 7): بلا ملف طبي/أطباء — فحوص بفئات ومنزلية.
  radiology_center: [
    ['dashboard', '/dashboard', 'لوحة التحكم', Home],
    ['provider', '/provider?tab=profile', 'بروفايل مركز الأشعة', Building2],
    ['provider-services', '/provider?tab=services', 'أنواع الأشعة', ClipboardList],
    ['provider-hours', '/provider?tab=hours', 'ساعات العمل', CalendarDays],
    ['provider-inbox', '/provider?tab=inbox', 'صندوق طلبات الأشعة', Inbox],
    ['provider-reviews', '/provider?tab=reviews', 'تقييمات الخدمة', Activity],
    ['radiology', '/radiology', 'طلبات الأشعة والتقارير', Activity],
    ['directory', '/directory', 'الدليل الطبي', Building2],
    ['settings', '/account-settings', 'إعدادات الحساب', Settings],
  ],
  // لوحة المستشفى (مرحلة 4): بلا ملف طبي/أطباء/بانر طوارئ —
  // استقبال طلبات الأقسام ومستخدمون بصلاحيات.
  hospital: [
    ['dashboard', '/dashboard', 'لوحة التحكم', Home],
    ['provider', '/provider?tab=profile', 'بروفايل المستشفى', Building2],
    ['provider-requests', '/provider?tab=requests', 'استقبال الطلبات', Inbox],
    ['provider-services', '/provider?tab=services', 'خدمات المستشفى', ClipboardList],
    ['provider-staff', '/provider?tab=staff', 'المستخدمون والصلاحيات', Users],
    ['provider-hospital-settings', '/provider?tab=hospital-settings', 'إعدادات الإسعاف والطوارئ', ShieldCheck],
    ['provider-inbox', '/provider?tab=inbox', 'صندوق الطلبات', Inbox],
    ['lab-requests', '/lab-requests', 'طلبات التحاليل', Beaker],
    ['radiology', '/radiology', 'طلبات الأشعة', Activity],
    ['directory', '/directory', 'الدليل الطبي', Building2],
    ['settings', '/account-settings', 'إعدادات الحساب', Settings],
  ],
  // المخزون والفصائل (مرحلة 8): لوحة خاصة لا دليل عام.
  blood_bank: [
    ['dashboard', '/dashboard', 'لوحة التحكم', Home],
    ['provider', '/provider?tab=profile', 'بروفايل المخزون والفصائل', Building2],
    ['provider-blood-inventory', '/provider?tab=blood-inventory', 'المخزون والفصائل', ClipboardList],
    ['provider-blood-requests', '/provider?tab=blood-requests', 'طلبات الدم', Inbox],
    ['provider-blood-donors', '/provider?tab=blood-donors', 'طلبات المتبرعين', Users],
    ['provider-services', '/provider?tab=services', 'أنواع الدم وأسعارها', ClipboardList],
    ['provider-hours', '/provider?tab=hours', 'ساعات العمل', CalendarDays],
    ['settings', '/account-settings', 'إعدادات الحساب', Settings],
  ],
  admin: [
    ['dashboard', '/admin', 'لوحة الإدارة', LayoutDashboard],
    ['directory', '/directory', 'الدليل الطبي', Building2],
    ['users', '/admin', 'إدارة المستخدمين', Users],
    ['reports', '/admin', 'التقارير', BarChart3],
    ['settings', '/account-settings', 'إعدادات الحساب', Settings],
  ],
  super_admin: [
    ['dashboard', '/admin', 'لوحة الإدارة', LayoutDashboard],
    ['directory', '/directory', 'الدليل الطبي', Building2],
    ['users', '/admin', 'إدارة المستخدمين', Users],
    ['reports', '/admin', 'التقارير', BarChart3],
    ['settings', '/account-settings', 'إعدادات الحساب', Settings],
  ],
}

function SidebarContent({ collapsed, onClose, floating = false }) {
  const { user, roleLabel } = useAuth()
  const { t } = useLanguage()
  const location = useLocation()
  const [query, setQuery] = useState('')
  const [showMore, setShowMore] = useState(false)
  const role = user?.user_type || 'guest'
  const links = NAVIGATION[role] || NAVIGATION.patient
  const filteredLinks = useMemo(
    () => links.filter(([, , label]) => label.includes(query.trim()) || t(label).toLowerCase().includes(query.trim().toLowerCase())),
    [links, query, t],
  )
  // أهم 6 عناصر ظاهرة (الدليل الطبي ثاني عنصر دائمًا) والباقي تحت «المزيد».
  // البحث يظهر كل النتائج، ولا تُحذف أي صفحة أو رابط.
  const visibleLinks = (query.trim() || showMore || collapsed) ? filteredLinks : filteredLinks.slice(0, 6)

  const isActive = path => location.pathname === path.split('?')[0] || (path === '/admin' && location.pathname.startsWith('/admin/'))
  const name = [user?.profile?.first_name, user?.profile?.last_name].filter(Boolean).join(' ') || user?.email?.split('@')[0] || t('المستخدم')
  const initial = name.charAt(0).toUpperCase()

  return (
    <div className="flex h-full flex-col bg-surface text-ink">
      {/* بلا لوجو: اللوجو الوحيد في الهيدر (المرحلة 2) — السايدبار يبدأ بأدواته ثم أول أيقونة تنقّل */}
      {!floating && (<div className={`flex items-center border-b px-3 py-2 ${collapsed ? 'justify-center' : 'justify-end'}`} style={{ borderColor: 'var(--border)' }}>
        <button type="button" onClick={onClose} className="rounded-xl p-2 text-ink-muted hover:bg-surface-2" aria-label={collapsed ? t('توسيع القائمة') : t('تصغير القائمة')}>
          <ChevronLeft className={`h-4 w-4 transition-transform ${collapsed ? 'rotate-180' : ''}`} />
        </button>
      </div>)}

      {!collapsed && (
        <div className="px-4 pt-4" style={floating ? { paddingInlineEnd: '3.5rem' } : undefined}>
          <label className="relative block">
            <Search className="absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-muted" />
            <input
              value={query}
              onChange={event => setQuery(event.target.value)}
              placeholder={t('بحث في القائمة')}
              aria-label={t('بحث في القائمة')}
              className="w-full rounded-xl border border-line bg-surface-2 py-2.5 pr-9 pl-3 text-sm text-ink outline-none transition focus:border-(--brand) focus:bg-surface"
            />
          </label>
        </div>
      )}

      <nav className="flex-1 overflow-y-auto px-3 py-4" aria-label={t('التنقل الرئيسي')}>
        {!collapsed && <p className="mb-2 px-3 text-[11px] font-bold uppercase tracking-wider text-ink-muted">{t(ROLE_LABELS[role] || (role === 'guest' ? 'القائمة الرئيسية' : roleLabel))}</p>}
        <div className="space-y-1">
          {visibleLinks.map(([key, path, label, Icon]) => (
            <Link
              key={key}
              to={path}
              onClick={onClose}
              title={collapsed ? t(label) : undefined}
              className={`flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-semibold transition ${
                isActive(path)
                  ? 'bg-info-surface text-brand shadow-sm'
                  : 'text-ink-muted hover:bg-surface-2 hover:text-brand'
              } ${collapsed ? 'justify-center' : ''}`}
              aria-current={isActive(path) ? 'page' : undefined}
            >
              <Icon className={`h-[18px] w-[18px] shrink-0 ${isActive(path) ? 'text-brand' : 'text-ink-muted'}`} />
              {!collapsed && <span>{t(label)}</span>}
            </Link>
          ))}
          {filteredLinks.length === 0 && <p className="px-3 py-4 text-center text-xs text-ink-muted">{t('لا توجد نتائج')}</p>}
          {!collapsed && !query.trim() && filteredLinks.length > 6 && (
            <button
              type="button"
              onClick={() => setShowMore(v => !v)}
              aria-expanded={showMore}
              className="mt-1 flex w-full items-center justify-center gap-2 rounded-xl border border-dashed border-line px-3 py-2.5 text-sm font-bold text-ink-muted hover:bg-surface-2"
            >
              {showMore ? t('عرض أقل') : t('المزيد ({count})', { count: filteredLinks.length - 6 })}
            </button>
          )}
        </div>
      </nav>

      {!collapsed && user && (
        <div className="border-t border-line p-3">
          <Link to="/account-settings" onClick={onClose} className="flex items-center gap-3 rounded-xl p-2 hover:bg-surface-2">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-(--brand-ink) to-(--brand) text-sm font-bold text-white">{initial}</span>
            <span className="min-w-0">
              <span className="block truncate text-sm font-bold text-ink">{name}</span>
              <span className="block truncate text-xs text-ink-muted">{t(roleLabel)}</span>
            </span>
          </Link>
        </div>
      )}
    </div>
  )
}

// السايدبار للديسكتوب فقط (المرحلة 7): على الموبايل لا هامبرجر ولا درج —
// كل وجهات السايدبار لكل دور موصولة من البوتوم ناف (5 عناصر) + لوحة
// الحساب + داشبورد الدور + الفوتر/بانر الطوارئ (عدّ آلي قبل/بعد)،
// فحذف الدرج لا يفقد أي وجهة.
export default function RoleSidebar({ drawerOpen = false, onDrawerClose }) {
  const closeRef = useRef(null)
  // حركة غلق ناعمة: تبقى القائمة مرسومة حتى تنتهي حركة الخروج
  const [mounted, setMounted] = useState(false)
  const [closing, setClosing] = useState(false)

  useEffect(() => {
    if (drawerOpen) {
      setMounted(true)
      setClosing(false)
      const t = setTimeout(() => closeRef.current?.focus(), 30)
      const onKey = (e) => { if (e.key === 'Escape') onDrawerClose?.() }
      document.addEventListener('keydown', onKey)
      return () => { clearTimeout(t); document.removeEventListener('keydown', onKey) }
    }
    if (mounted) {
      setClosing(true)
      const t = setTimeout(() => { setMounted(false); setClosing(false) }, 220)
      return () => clearTimeout(t)
    }
    return undefined
    // mounted مقصودة خارج الاعتماد حتى لا تعيد تشغيل الغلق
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [drawerOpen, onDrawerClose])

  // القائمة عائمة فوق الموقع عند الفتح فقط: لا شريط ثابت يحجز مكانًا،
  // فالموقع يظهر بالكامل بلا فراغ جانبي عند الفتح أو الغلق.
  return (
    <>
      {mounted && (
        // تبدأ تحت الشريط العلوي (64px) حتى يبقى زر «القائمة» ظاهرًا
        // وقابلًا للضغط للإغلاق، والموقع بعرضه الكامل بلا فراغ جانبي.
        <div className="fixed inset-x-0 bottom-0 top-[6.3125rem] z-[60] lg:top-16" role="dialog" aria-modal="true" aria-label="القائمة الجانبية" data-sidebar-drawer>
          <button type="button" aria-label="إغلاق القائمة" onClick={onDrawerClose} data-sidebar-backdrop
            className={`absolute inset-0 h-full w-full cursor-default ${closing ? 'sehaty-backdrop-closing' : 'sehaty-backdrop-anim'}`}
            style={{ background: 'rgba(0,0,0,0.45)', backdropFilter: 'blur(2px)' }} />
          <aside className={`sehaty-drawer-anim ${closing ? 'sehaty-drawer-closing' : ''} absolute bottom-3 top-2 w-[min(20rem,calc(100vw-1.5rem))] overflow-hidden rounded-3xl`}
            style={{ insetInlineStart: '0.75rem', background: 'var(--surface)', color: 'var(--text)' }}>
            <button ref={closeRef} type="button" onClick={onDrawerClose} aria-label="إغلاق القائمة الجانبية"
              className="absolute top-2 z-10 flex h-9 w-9 items-center justify-center rounded-xl hover:bg-(--surface-2)"
              style={{ insetInlineEnd: 8, color: 'var(--text-muted)' }}>
              <X className="h-5 w-5" />
            </button>
            <SidebarContent collapsed={false} onClose={onDrawerClose} floating />
          </aside>
        </div>
      )}
    </>
  )
}
