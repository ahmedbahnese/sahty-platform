import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../contexts/AuthContext'
import { useNotifications } from '../contexts/NotificationContext'
import NotificationBell from './NotificationBell'
import AccountPanel from './AccountPanel'
import RoleSidebar from './RoleSidebar'
import LanguageSwitcher from './LanguageSwitcher'
import { useLanguage } from '../contexts/LanguageContext'
import { useSettings } from '../contexts/SettingsContext'
import PwaInstallModal from './PwaInstallModal'
import ProviderDocumentsField, {
  appendProviderDocuments, providerDocumentError,
} from './ProviderDocumentsField'
import { usePwaInstall } from '../lib/pwaInstall'
import { useThemePreference } from '../lib/theme'
import {
  X,
  Heart,
  User,
  Stethoscope,
  Shield,
  Phone,
  ClipboardList,
  Calendar,
  Inbox,
  Building2,
  AlertTriangle,
  ChevronDown,
  LayoutDashboard,
  Sun,
  Moon,
  Monitor,
  Download,
  Check,
  Menu,
  Compass,
  Pill,
  FlaskConical,
  ScanLine,
  LayoutGrid,
  House
} from 'lucide-react'

export default function Navbar() {
  const [userMenuOpen, setUserMenuOpen] = useState(false)
  const [accountSheetOpen, setAccountSheetOpen] = useState(false)
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [servicesSheetOpen, setServicesSheetOpen] = useState(false)
  const [desktopServicesOpen, setDesktopServicesOpen] = useState(false)
  const [mobileServicesOpen, setMobileServicesOpen] = useState(false)
  const desktopServicesRef = useRef(null)
  const mobileServicesRef = useRef(null)
  const sidebarButtonRef = useRef(null)
  const closeSidebar = useCallback(() => { setSidebarOpen(false); sidebarButtonRef.current?.focus() }, [])
  const { preference: themePreference, darkMode, setPreference: setThemePreference } = useThemePreference()
  const [themeMenuOpen, setThemeMenuOpen] = useState(false)
  const themeMenuRef = useRef(null)
  const [installOpen, setInstallOpen] = useState(false)
  const { installed: pwaInstalled } = usePwaInstall()
  const { user, applyRole, isAuthenticated, isRoleSwitched, switchRole, roleLabel } = useAuth()
  const navigate = useNavigate()
  const accountRef = useRef(null)
  const avatarButtonRef = useRef(null)
  const notifications = useNotifications()
  const [roleFormOpen, setRoleFormOpen] = useState(false)
  const [roleForm, setRoleForm] = useState({ role: 'doctor', full_name: '', qualification: '', specialization: '' })
  const [roleMessage, setRoleMessage] = useState(null)
  const [roleTermsConsent, setRoleTermsConsent] = useState(false)
  const [roleDocumentFiles, setRoleDocumentFiles] = useState({})
  const location = useLocation()
  const { t } = useLanguage()
  const { cms } = useSettings()

  // صفحة الإدارة لها شريطها الجانبي وشريطها السفلي الخاصان بها —
  // إخفاء الشريط العام هنا يمنع ازدواج الشريطين على /admin.
  const isAdminPage = location.pathname === '/admin' || location.pathname.startsWith('/admin/')

  // قائمة المظهر الثلاثية تقفل بالضغط بره وبـEscape كقائمة الخدمات.
  useEffect(() => {
    if (!themeMenuOpen) return undefined
    const onDown = (e) => {
      if (themeMenuRef.current && !themeMenuRef.current.contains(e.target)) setThemeMenuOpen(false)
    }
    const onKey = (e) => { if (e.key === 'Escape') setThemeMenuOpen(false) }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [themeMenuOpen])

  // لوحة الحساب (المرحلة 5): تقفل بالضغط بره وبـEscape مع إرجاع التركيز
  // لزر الأفاتار — نفس نمط قائمة اللغة والجرس.
  useEffect(() => {
    if (!userMenuOpen && !accountSheetOpen) return
    const handler = (e) => {
      if (e.target.closest?.('[data-account-panel],[data-account-toggle]')) return
      if (accountRef.current && !accountRef.current.contains(e.target)) {
        setUserMenuOpen(false)
      }
      setAccountSheetOpen(false)
    }
    const onKey = (e) => {
      if (e.key === 'Escape') {
        setUserMenuOpen(false)
        setAccountSheetOpen(false)
        avatarButtonRef.current?.focus()
      }
    }
    document.addEventListener('mousedown', handler)
    document.addEventListener('touchstart', handler)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', handler)
      document.removeEventListener('touchstart', handler)
      document.removeEventListener('keydown', onKey)
    }
  }, [userMenuOpen, accountSheetOpen])

  useEffect(() => { setDesktopServicesOpen(false); setMobileServicesOpen(false); setServicesSheetOpen(false); setSidebarOpen(false) }, [location.pathname])
  useEffect(() => {
    if (!desktopServicesOpen && !mobileServicesOpen) return undefined
    const onDown = (e) => {
      if (desktopServicesRef.current && !desktopServicesRef.current.contains(e.target)) {
        setDesktopServicesOpen(false)
      }
      if (mobileServicesRef.current && !mobileServicesRef.current.contains(e.target)) {
        setMobileServicesOpen(false)
      }
    }
    const onKey = (e) => { if (e.key === 'Escape') { setDesktopServicesOpen(false); setMobileServicesOpen(false) } }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [desktopServicesOpen, mobileServicesOpen])

  const submitRoleApplication = async (event) => {
    event.preventDefault()
    if (!roleTermsConsent) {
      setRoleMessage({ type: 'error', text: 'وافق على شروط الاستخدام وسياسة الخصوصية أولًا' })
      return
    }
    const docError = providerDocumentError(roleDocumentFiles)
    if (docError) {
      setRoleMessage({ type: 'error', text: docError })
      notifications.error(t(docError), t('مستندات الاعتماد مطلوبة'))
      return
    }
    const body = new FormData()
    for (const [key, value] of Object.entries(roleForm)) body.append(key, value)
    appendProviderDocuments(body, roleDocumentFiles)
    const result = await applyRole(roleForm.role, body)
    setRoleMessage({ type: result.success ? 'success' : 'error', text: result.message })
    if (result.success) {
      notifications.success(t(result.message || 'تم إرسال الطلب للمراجعة.'), t('تم إرسال الطلب'))
    } else {
      notifications.error(t(result.message || 'تعذر إرسال الطلب. راجع البيانات وحاول مرة أخرى.'), t('لم يتم إرسال الطلب'))
    }
    if (result.success) setRoleFormOpen(false)
  }

  const isActive = (path) => location.pathname === path

  // بوتوم ناف الموبايل (المرحلة 7 — بند 6): 5 عناصر فقط، وهو التنقّل
  // الوحيد على الموبايل (لا هامبرجر ولا درج سايدبار): كل وجهات السايدبار
  // لكل دور موصولة منه + لوحة الحساب + داشبورد الدور + الفوتر/البانر
  // (عدّ آلي قبل/بعد — لا وجهة ضائعة). «حسابي» يفتح لوحة الحساب (المرحلة 5)
  // فوق البوتوم ناف بكل وجهاتها. الضيف: الخدمات/الطوارئ بدل المواعيد/
  // الملف الطبي (وجهات تحتاج حسابًا أصلًا) حتى لا تضيع وجهات قائمة الضيف.
  // ضبط الواجهة حسب الدور (أساس مقدّمي الخدمات مرحلة 1): المريض
  // كما هو؛ المقدّم لا يرى ملفًا طبيًا/مواعيد مريض في شريطه، بل
  // مساحته وصندوق طلباته وصفحة عمله. لا وظيفة محذوفة — كل وجهة
  // باقية لصاحبها وفي السايدبار/لوحة الحساب.
  const PROVIDER_WORK_PATH = {
    doctor: { path: '/appointments', label: 'المواعيد', icon: Calendar },
    nurse: { path: '/nursing', label: 'طلبات التمريض', icon: Heart },
    pharmacy: { path: '/medication-orders', label: 'طلبات الأدوية', icon: ClipboardList },
    lab: { path: '/lab-requests', label: 'طلبات التحاليل', icon: ClipboardList },
    radiology_center: { path: '/radiology', label: 'طلبات الأشعة', icon: ClipboardList },
    hospital: { path: '/provider?tab=requests', label: 'استقبال الطلبات', icon: ClipboardList },
    blood_bank: { path: '/provider?tab=blood-inventory', label: 'المخزون والفصائل', icon: Heart },
  }
  const providerWork = PROVIDER_WORK_PATH[user?.user_type]
  const bottomNavItems = isAuthenticated && providerWork ? [
    { path: '/dashboard', label: 'الرئيسية', icon: LayoutDashboard },
    { path: '/provider?tab=inbox', label: 'صندوق الطلبات', icon: Inbox },
    providerWork,
    { path: '/provider', label: 'مساحتي', icon: Building2 },
    { account: true, label: 'حسابي', icon: User },
  ] : isAuthenticated ? [
    // ترتيب أحمد للمريض: الرئيسية، الدليل، الأطباء، المواعيد،
    // الخدمات (قائمة عائمة لأعلى)، الملف الطبي. «حسابي» باقية في
    // الأفاتار والقائمة الجانبية فلا وجهة تضيع.
    { path: '/dashboard', label: 'الرئيسية', icon: LayoutDashboard },
    { path: '/directory', label: 'الدليل', icon: Compass },
    { path: '/doctors', label: 'الأطباء', icon: Stethoscope },
    { path: '/appointments', label: 'المواعيد', icon: Calendar },
    { services: true, label: 'الخدمات', icon: LayoutGrid },
    { path: '/medical-record', label: 'الملف الطبي', icon: ClipboardList },
  ] : [
    { path: '/', label: 'الرئيسية', icon: Heart },
    { path: '/doctors', label: 'الأطباء', icon: Stethoscope },
    { path: '/services', label: 'الخدمات', icon: Shield },
    { path: '/emergency', label: 'الطوارئ', icon: AlertTriangle },
    { path: '/login', label: 'دخول', icon: User },
  ]
  const bottomItemActive = (item) => item.account
    ? accountSheetOpen || isActive('/account-settings')
    : item.services
      ? servicesSheetOpen || ['/prescriptions', '/medication-orders', '/lab-requests', '/radiology', '/nursing', '/services']
        .some((path) => location.pathname.startsWith(path))
      : isActive(item.path.split('?')[0]) || (item.path === '/dashboard' && location.pathname === '/')
  const patientServiceLinks = [
    { path: '/medication-orders', label: 'الصيدلية', icon: Pill },
    { path: '/lab-requests', label: 'المعمل', icon: FlaskConical },
    { path: '/radiology', label: 'الأشعة', icon: ScanLine },
    { path: '/orders', label: 'طلباتي الموحدة', icon: ClipboardList },
    { path: '/nursing', label: 'الزيارات المنزلية', icon: House },
    { path: '/services', label: 'خدمات أخرى', icon: LayoutGrid },
  ]
  // الشريط العلوي بعد «صحتي» بترتيب أحمد: لوحة التحكم، الأطباء،
  // الدليل الطبي، الخدمات (قائمة منسدلة)، الطوارئ. عزل أدوار مقدمي
  // الخدمة السابق باقٍ: لا روابط أطباء/دليل في شريطهم العلوي.
  const topBarLinks = [
    { path: ['admin', 'super_admin'].includes(user?.user_type) ? '/admin' : '/dashboard', label: 'لوحة التحكم' },
    { path: '/doctors', label: 'الأطباء' },
    { path: '/directory', label: 'الدليل الطبي' },
    { services: true, label: 'الخدمات' },
    { path: '/emergency', label: 'الطوارئ' },
  ].filter((l) => !(
    (user?.user_type === 'nurse' && ['/doctors', '/directory'].includes(l.path))
    || (['doctor', 'hospital', 'lab', 'pharmacy', 'radiology_center', 'blood_bank'].includes(user?.user_type) && l.path === '/doctors')
  ))
  const servicesMenu = (onClose, mobile) => (
    <div role="menu" aria-label={t('الخدمات')}
      className={mobile
        ? 'sehaty-menu-pop fixed inset-x-4 top-[6.5rem] z-50 mx-auto w-auto max-w-sm rounded-3xl p-2'
        : 'sehaty-menu-pop absolute top-[calc(100%+8px)] z-50 w-64 max-w-[calc(100vw-2rem)] rounded-3xl p-2'}
      style={{ insetInlineStart: mobile ? undefined : 0, background: 'var(--surface)', color: 'var(--text)' }}>
      {patientServiceLinks.map((link) => {
        const LinkIcon = link.icon
        return (
          <Link key={link.path} to={link.path} role="menuitem"
            onClick={onClose}
            className="flex items-center gap-3 rounded-2xl px-3 py-2.5 text-sm font-bold transition hover:bg-(--surface-2) active:scale-[0.98]">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl"
              style={{ background: 'var(--info-surface)', color: 'var(--brand)' }}>
              <LinkIcon className="h-5 w-5" />
            </span>
            {t(link.label)}
          </Link>
        )
      })}
    </div>
  )
  const topBarItem = (l, mobile) => {
    const cls = mobile
      ? 'inline-flex min-h-11 items-center whitespace-nowrap rounded-lg px-1.5 py-0 text-[13px] font-bold transition-colors hover:bg-(--surface-2)'
      : 'inline-flex min-h-11 items-center whitespace-nowrap rounded-xl px-3 py-2 text-sm font-semibold transition-colors hover:bg-(--surface-2)'
    if (l.services) {
      const open = mobile ? mobileServicesOpen : desktopServicesOpen
      const setOpen = mobile ? setMobileServicesOpen : setDesktopServicesOpen
      return (
        <div key="services" ref={mobile ? mobileServicesRef : desktopServicesRef} className="relative">
          <button type="button" data-top-services-toggle
            onClick={() => setOpen(v => !v)}
            aria-haspopup="menu" aria-expanded={open}
            className={`flex items-center gap-0.5 ${cls}`}
            style={{ color: patientServiceLinks.some(x => location.pathname.startsWith(x.path)) ? 'var(--brand)' : 'var(--text)' }}>
            {t(l.label)}
            <ChevronDown className={`h-4 w-4 transition-transform duration-200 ${open ? 'rotate-180' : ''}`} />
          </button>
          {open && servicesMenu(() => setOpen(false), mobile)}
        </div>
      )
    }
    return (
      <Link key={l.path + l.label} to={l.path} className={cls}
        aria-current={location.pathname === l.path ? 'page' : undefined}
        style={{ color: location.pathname === l.path ? 'var(--brand)' : (l.path === '/emergency' ? 'var(--danger, #dc2626)' : 'var(--text)') }}>
        {t(l.label)}
      </Link>
    )
  }

  return (
    <>
    <nav className="sticky top-0 z-50 shadow-sm" style={{ background: 'var(--surface)', borderBottom: '1px solid var(--border)' }}>
      <div className="mx-auto max-w-7xl px-3 sm:px-6 lg:px-8">
        {/* هيدر سطر واحد 64px (المرحلة 2): لوجو يمين (RTL) ← مساحة ←
            تثبيت + جرس + لغة (كرة أرضية، ملاصقة للجرس) + وضع ليلي + أفاتار أقصى الشمال.
            بلا بيلز تنقّل: وجهاتها في السايدبار/البوتوم ناف/الفوتر. */}
        <div className="flex h-14 items-center gap-1 sm:gap-2 lg:h-16">

          {/* زر القائمة الجانبية أيقونة فقط كما كان، ودائمًا ظاهر مكتبيًا
              وهاتفيًا ولكل المستخدمين وكل الصفحات: القائمة عائمة فوق
              الموقع عند الفتح فقط، فلا تحجز مكانًا ولا تترك فراغًا. */}
          <button ref={sidebarButtonRef} type="button" data-sidebar-toggle
            onClick={() => setSidebarOpen(v => !v)}
            aria-label={sidebarOpen ? t('إغلاق القائمة الجانبية') : t('فتح القائمة الجانبية')}
            aria-haspopup="dialog" aria-expanded={sidebarOpen}
            title={t('القائمة الجانبية')}
            className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl transition-colors hover:bg-(--surface-2)"
            style={{ color: 'var(--text)' }}>
            <Menu className="h-5 w-5" />
          </button>

          {/* Logo — اللوجو الوحيد في الموقع */}
          <Link to="/" className="flex min-h-11 shrink-0 items-center gap-2" aria-label={t(cms?.identity?.site_name || 'صحتي')}>
            {cms?.identity?.logo_url ? (
              <img src={cms.identity.logo_url} alt={t('شعار صحتي')} className="sehaty-logo h-9 w-9 rounded-xl object-contain" />
            ) : (
              <img src="/icons/icon.svg?v=2" alt={t('شعار صحتي')} className="sehaty-logo h-8 w-8 rounded-xl sm:h-9 sm:w-9" />
            )}
            <span className="whitespace-nowrap text-base font-bold sm:text-lg" style={{ color: 'var(--text)' }}>{t(cms?.identity?.site_name || 'صحتي')}</span>
          </Link>

          {/* الشريط العلوي بعد «صحتي» بترتيب أحمد — مكتبيًا في نفس السطر */}
          <nav aria-label={t('القائمة العلوية')} data-top-bar className="hidden min-w-0 items-center gap-1 lg:flex">
            {topBarLinks.map((l) => topBarItem(l, false))}
          </nav>

          <div className="min-w-0 flex-1" />

          {/* Install as app — دائمًا متاح، يفتح نافذة التثبيت (أيقونة على الموبايل) */}
          <button type="button" onClick={() => setInstallOpen(true)}
            aria-label={pwaInstalled ? t('التطبيق مثبّت على جهازك') : t('تثبيت التطبيق')}
            title={pwaInstalled ? t('التطبيق مثبّت على جهازك') : t('تثبيت التطبيق')}
            className="flex h-11 min-w-11 shrink-0 items-center justify-center gap-1.5 rounded-xl px-2 text-[13px] font-semibold transition-colors hover:bg-(--surface-2) lg:px-2.5"
            style={{ color: pwaInstalled ? 'var(--success)' : 'var(--text-muted)' }}>
            {pwaInstalled ? <Check className="h-4 w-4" /> : <Download className="h-4 w-4" />}
            <span className="hidden lg:inline">{pwaInstalled ? t('مثبّت') : t('تثبيت التطبيق')}</span>
          </button>

          {/* Notification Bell — بجانب الكرة الأرضية مباشرة */}
          {isAuthenticated && <NotificationBell />}

          <span className="hidden shrink-0 lg:block"><LanguageSwitcher /></span>
          <span className="shrink-0 lg:hidden"><LanguageSwitcher compact /></span>

          {/* المظهر: فاتح / داكن / حسب النظام (الافتراضي حسب النظام) */}
          <div ref={themeMenuRef} className="relative shrink-0">
            <button type="button" onClick={() => setThemeMenuOpen(v => !v)}
              aria-label={t('المظهر')}
              aria-haspopup="menu" aria-expanded={themeMenuOpen}
              title={t(themePreference === 'dark' ? 'الوضع الداكن' : themePreference === 'light' ? 'الوضع الفاتح' : 'حسب النظام')}
              className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl transition-colors hover:bg-(--surface-2)"
              style={{ color: 'var(--text-muted)' }}>
              {themePreference === 'system'
                ? <Monitor className="h-5 w-5" />
                : darkMode ? <Moon className="h-5 w-5" /> : <Sun className="h-5 w-5" />}
            </button>
            {themeMenuOpen && (
              <div role="menu" aria-label={t('المظهر')}
                className="sehaty-menu-pop absolute top-[calc(100%+8px)] z-50 w-48 max-w-[calc(100vw-2rem)] rounded-3xl p-2"
                style={{ insetInlineEnd: 0, background: 'var(--layer)', color: 'var(--text)', border: '1px solid var(--border)' }}>
                {[
                  { value: 'light', label: 'الوضع الفاتح', icon: Sun },
                  { value: 'dark', label: 'الوضع الداكن', icon: Moon },
                  { value: 'system', label: 'حسب النظام', icon: Monitor },
                ].map(({ value, label, icon: Icon }) => (
                  <button key={value} type="button" role="menuitemradio"
                    aria-checked={themePreference === value}
                    onClick={() => { setThemePreference(value); setThemeMenuOpen(false) }}
                    className="flex w-full items-center gap-3 rounded-2xl px-3 py-2.5 text-sm font-bold transition hover:bg-(--surface-2) active:scale-[0.98]">
                    <Icon className="h-5 w-5" style={{ color: 'var(--brand)' }} />
                    <span className="flex-1 text-start">{t(label)}</span>
                    {themePreference === value && <Check className="h-4 w-4" style={{ color: 'var(--brand)' }} aria-hidden="true" />}
                  </button>
                ))}
              </div>
            )}
          </div>

          {isAuthenticated ? (
            <div ref={accountRef} className="relative shrink-0">
              <button
                ref={avatarButtonRef}
                type="button"
                onClick={() => setUserMenuOpen(!userMenuOpen)}
                aria-label={t('حسابي')}
                aria-haspopup="menu"
                aria-expanded={userMenuOpen}
                className="flex h-11 min-w-11 items-center justify-center gap-2 rounded-xl text-sm font-medium transition-colors hover:bg-(--surface-2) lg:border lg:px-3"
                style={{ color: 'var(--text)', borderColor: 'var(--border)' }}
              >
                {user?.profile?.profile_image_url ? (
                  <img src={user.profile.profile_image_url} alt={t('الصورة الشخصية')} className="h-8 w-8 rounded-lg object-cover lg:h-7 lg:w-7" />
                ) : (
                <div className="flex h-8 w-8 items-center justify-center rounded-lg text-xs font-bold lg:h-7 lg:w-7"
                  style={{ background: 'linear-gradient(135deg, var(--brand-ink) 0%, var(--brand) 100%)', color: 'var(--brand-contrast)' }}>
                  {(user?.profile?.first_name || user?.email || 'U').charAt(0).toUpperCase()}
                </div>
                )}
                <span className="hidden max-w-[170px] truncate lg:inline" title={user?.profile?.first_name || user?.email || ''}>
                  {user?.profile?.first_name || user?.email?.split('@')[0] || t('المستخدم')}
                </span>
                <ChevronDown className={`hidden h-4 w-4 transition-transform lg:block ${userMenuOpen ? 'rotate-180' : ''}`} style={{ color: 'var(--text-muted)' }} />
              </button>

              {userMenuOpen && (
                <AccountPanel
                  darkMode={darkMode}
                  onToggleDark={() => setThemePreference(darkMode ? 'light' : 'dark')}
                  onClose={() => setUserMenuOpen(false)}
                  onApplyRole={() => { setRoleFormOpen(true); setUserMenuOpen(false); setRoleMessage(null) }}
                />
              )}
            </div>
          ) : (
            <div className="hidden shrink-0 items-center gap-2 lg:flex">
              <Link to="/login" className="inline-flex min-h-11 items-center rounded-xl px-4 py-2 text-sm font-medium transition-colors hover:bg-(--surface-2)" style={{ color: 'var(--text)' }}>
                {t('تسجيل الدخول')}
              </Link>
              <Link to="/register" className="inline-flex min-h-11 items-center rounded-xl px-5 py-2 text-sm font-semibold shadow-sm transition-opacity hover:opacity-90"
                style={{ background: 'linear-gradient(135deg, var(--brand-ink) 0%, var(--brand) 100%)', color: 'var(--brand-contrast)' }}>
                {t('إنشاء حساب')}
              </Link>
            </div>
          )}

        </div>
        {/* هاتفيًا: نفس ترتيب الشريط العلوي في صف ثانٍ ظاهر كله بلا فيض */}
        <nav aria-label={t('القائمة العلوية')} data-top-bar-mobile
          className="flex items-center justify-between gap-0.5 border-t lg:hidden"
          style={{ borderColor: 'var(--border)' }}>
          {topBarLinks.map((l) => topBarItem(l, true))}
        </nav>
      </div>
    </nav>

    <RoleSidebar drawerOpen={sidebarOpen} onDrawerClose={closeSidebar} />

    {/* شريط الدور الحالي: يظهر لمدير المنصة فقط أثناء حساب دور آخر كامل،
        مع رجوع سريع لدور المدير. ألوان من متغيرات CSS فقط. */}
    {isRoleSwitched && !isAdminPage && (
      <div role="status"
        style={{ background: 'var(--warning-surface)', color: 'var(--warning)', borderBottom: '1px solid var(--border)' }}>
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-center gap-x-3 gap-y-0.5 px-3 py-1 text-[13px] font-bold sm:px-6 sm:text-sm">
          <span className="inline-flex items-center gap-1.5">
            <Shield className="h-4 w-4 shrink-0" aria-hidden="true" />
            {t('أنت الآن بحساب دور {role}', { role: t(roleLabel) })}
          </span>
          <button type="button"
            onClick={async () => {
              const result = await switchRole(user.real_role)
              if (result.success) navigate('/admin')
            }}
            className="inline-flex min-h-11 items-center rounded-full px-3 py-1 text-sm font-black"
            style={{ background: 'var(--brand)', color: 'var(--brand-contrast)' }}>
            {t('رجوع لدور المدير')}
          </button>
        </div>
      </div>
    )}

    {/* بانر الطوارئ (المرحلة 7): شريط أحمر sticky تحت الهيدر مباشرة —
        في تدفق الصفحة فلا يحجب محتوى، وزر أبيض بنص أحمر مقروء يتصل
        بالإسعاف 123، ورابط لصفحة الطوارئ. مخفي في /admin (لها تخطيطها). */}
    {!isAdminPage && !(['hospital', 'lab', 'pharmacy', 'radiology_center', 'blood_bank']
      .includes(user?.user_type)) && (
      <div className="sticky top-14 z-40 lg:top-16" role="region" aria-label={t('الطوارئ')}
        style={{ background: 'var(--danger-solid)', color: 'var(--on-danger)' }}>
        <div className="mx-auto flex max-w-7xl items-center justify-center gap-1.5 px-2 py-0.5 text-[13px] font-bold sm:gap-3 sm:px-6 sm:py-1 sm:text-sm">
          <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />
          <span className="whitespace-nowrap">{t('حالة طوارئ؟')}</span>
          <a href="tel:123" className="inline-flex min-h-8 items-center gap-1 rounded-full px-2.5 py-0.5 text-[13px] font-black shadow-sm transition-opacity hover:opacity-90 sm:min-h-9 sm:px-3 sm:text-sm"
            style={{ background: 'var(--danger-plate)', color: 'var(--danger-plate-text)' }}>
            <Phone className="h-3.5 w-3.5" aria-hidden="true" />
            {t('اتصل بالإسعاف')} <span dir="ltr">123</span>
          </a>
          <Link to="/emergency" className="whitespace-nowrap underline underline-offset-2 transition-opacity hover:opacity-90">
            {t('صفحة الطوارئ')}
          </Link>
        </div>
      </div>
    )}

       {/* بوتوم ناف الموبايل — 5 عناصر، مخفي في /admin (لها شريطها الخاص) */}
       {!isAdminPage && (
       <nav aria-label={t('التنقل السريع')} className="fixed inset-x-0 bottom-0 z-40 px-1.5 pb-[max(.4rem,env(safe-area-inset-bottom))] pt-1.5 lg:hidden"
         style={{ background: 'var(--surface)', borderTop: '1px solid var(--border)', boxShadow: '0 -8px 30px rgba(15,36,68,.08)' }}>
         <div className={`relative mx-auto grid max-w-md gap-1 ${bottomNavItems.length === 6 ? 'grid-cols-6' : 'grid-cols-5'}`}>
           {bottomNavItems.map((item) => {
             const Icon = item.icon
             const active = bottomItemActive(item)
             const itemClass = 'flex min-h-11 min-w-0 flex-col items-center justify-center gap-0.5 rounded-xl px-0.5 py-1 text-[10px] font-bold leading-[1.15] transition active:scale-95'
             const itemStyle = {
               paddingTop: 0, paddingBottom: 0,
               ...(active
                 ? { background: 'var(--info-surface)', color: 'var(--brand)' }
                 : { color: 'var(--text-muted)' }),
             }
             if (item.services) {
              return (
                <div key="services" className="relative min-w-0">
                  <button type="button" data-services-toggle
                    onClick={() => { setServicesSheetOpen(v => !v); setAccountSheetOpen(false) }}
                    aria-label={t('الخدمات')} aria-haspopup="menu" aria-expanded={servicesSheetOpen}
                    className={`${itemClass} w-full`} style={itemStyle}>
                    <Icon className="h-[18px] w-[18px] shrink-0" />
                    <span className="flex max-w-full items-center justify-center gap-0.5 text-center"><span className="break-words">{t(item.label)}</span><ChevronDown className={`h-3 w-3 shrink-0 transition-transform ${servicesSheetOpen ? '' : 'rotate-180'}`} /></span>
                  </button>
                  {servicesSheetOpen && (
                    <>
                      <button type="button" aria-label={t('إغلاق')} className="fixed inset-0 z-0 cursor-default"
                        onClick={() => setServicesSheetOpen(false)} />
                      <div role="menu" aria-label={t('الخدمات')}
                        className="sehaty-menu-pop fixed inset-x-4 bottom-24 z-10 mx-auto w-auto max-w-sm rounded-3xl p-2"
                        style={{ background: 'var(--surface)', borderColor: 'var(--border)', color: 'var(--text)' }}>
                        {patientServiceLinks.map((link) => {
                          const LinkIcon = link.icon
                          return (
                            <Link key={link.path} to={link.path} role="menuitem"
                              onClick={() => setServicesSheetOpen(false)}
                              className="flex items-center gap-3 rounded-2xl px-3 py-2.5 text-sm font-bold transition hover:bg-(--surface-2) active:scale-[0.98]">
                              <span className="flex h-9 w-9 items-center justify-center rounded-xl"
                                style={{ background: 'var(--info-surface)', color: 'var(--brand)' }}>
                                <LinkIcon className="h-5 w-5" />
                              </span>
                              {t(link.label)}
                            </Link>
                          )
                        })}
                      </div>
                    </>
                  )}
                </div>
              )
            }
            if (item.account) {
               return (
                 <div key="account" className="relative min-w-0">
                   <button type="button" data-account-toggle
                     onClick={() => { setAccountSheetOpen(v => !v); setUserMenuOpen(false) }}
                     aria-label={t('حسابي')} aria-haspopup="menu" aria-expanded={accountSheetOpen}
                     className={`${itemClass} w-full`} style={itemStyle}>
                     <Icon className="h-[18px] w-[18px] shrink-0" /><span className="max-w-full break-words text-center">{t(item.label)}</span>
                   </button>
                   {accountSheetOpen && (
                     <AccountPanel
                       placement="bottom"
                       darkMode={darkMode}
                       onToggleDark={() => setThemePreference(darkMode ? 'light' : 'dark')}
                       onClose={() => setAccountSheetOpen(false)}
                       onApplyRole={() => { setRoleFormOpen(true); setAccountSheetOpen(false); setRoleMessage(null) }}
                     />
                   )}
                 </div>
               )
             }
             return (
               <Link key={item.path} to={item.path} className={itemClass} style={itemStyle}
                 aria-current={active ? 'page' : undefined}>
                 <Icon className="h-[18px] w-[18px] shrink-0" /><span className="max-w-full break-words text-center">{t(item.label)}</span>
               </Link>
             )
           })}
         </div>
       </nav>
       )}

      {roleFormOpen && (
        <div className="fixed inset-0 z-[70] flex items-center justify-center bg-slate-950/40 p-4">
          <form onSubmit={submitRoleApplication} className="w-full max-w-lg rounded-2xl bg-white p-6 shadow-2xl">
            <div className="mb-5 flex items-start justify-between gap-4">
              <div>
                <h2 className="text-lg font-bold text-gray-900">{t('التقديم لدور مهني')}</h2>
                <p className="mt-1 text-xs text-gray-500">{t('سيظل حساب المريض متاحاً حتى اعتماد الطلب.')}</p>
              </div>
              <button type="button" onClick={() => setRoleFormOpen(false)} className="text-gray-400 hover:text-gray-700"><X className="h-5 w-5" /></button>
            </div>
            {roleMessage && <div className={`mb-4 rounded-lg p-3 text-sm ${roleMessage.type === 'success' ? 'bg-emerald-50 text-emerald-700' : 'bg-red-50 text-red-700'}`}>{t(roleMessage.text)}</div>}
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="text-sm text-gray-700 sm:col-span-2">{t('الدور المطلوب')}
                <select value={roleForm.role} onChange={e => setRoleForm(f => ({ ...f, role: e.target.value }))} className="mt-1 w-full rounded-lg border border-gray-200 px-3 py-2">
                  <option value="doctor">{t('طبيب')}</option>
                  <option value="nurse">{t('تمريض')}</option>
                </select>
              </label>
              <label className="text-sm text-gray-700 sm:col-span-2">{t('الاسم المهني')}
                <input required value={roleForm.full_name} onChange={e => setRoleForm(f => ({ ...f, full_name: e.target.value }))} className="mt-1 w-full rounded-lg border border-gray-200 px-3 py-2" />
              </label>
              <label className="text-sm text-gray-700">{t('المؤهل')}
                <input required value={roleForm.qualification} onChange={e => setRoleForm(f => ({ ...f, qualification: e.target.value }))} className="mt-1 w-full rounded-lg border border-gray-200 px-3 py-2" />
              </label>
              {roleForm.role === 'doctor' && <label className="text-sm text-gray-700 sm:col-span-2">{t('التخصص')}
                <input value={roleForm.specialization} onChange={e => setRoleForm(f => ({ ...f, specialization: e.target.value }))} className="mt-1 w-full rounded-lg border border-gray-200 px-3 py-2" />
              </label>}
            </div>
            <div className="mt-4 max-h-[45vh] overflow-y-auto">
              <ProviderDocumentsField files={roleDocumentFiles} onChange={setRoleDocumentFiles} />
            </div>
            <label className="mt-4 flex items-start gap-2 text-sm text-ink">
              <input
                type="checkbox"
                required
                checked={roleTermsConsent}
                onChange={(e) => setRoleTermsConsent(e.target.checked)}
                className="mt-1 h-4 w-4 rounded border-line accent-[var(--brand)]"
              />
              <span>
                {t('أوافق على شروط الاستخدام وسياسة الخصوصية')}{' '}
                <a href="/terms" target="_blank" rel="noreferrer" className="font-semibold text-brand hover:underline">
                  {t('قراءة شروط الاستخدام')}
                </a>
              </span>
            </label>
            <div className="mt-6 flex justify-end gap-2">
              <button type="button" onClick={() => setRoleFormOpen(false)} className="rounded-lg px-4 py-2 text-sm text-gray-600 hover:bg-gray-50">{t('إلغاء')}</button>
              <button type="submit" className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700">{t('إرسال الطلب')}</button>
            </div>
          </form>
        </div>
      )}
      {installOpen && <PwaInstallModal open={installOpen} onClose={() => setInstallOpen(false)} />}
    </>
  )
}
