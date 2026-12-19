import { useEffect, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { useAuth } from '../contexts/AuthContext'
import { useNotifications } from '../contexts/NotificationContext'
import NotificationBell from './NotificationBell'
import RoleSidebar from './RoleSidebar'
import LanguageSwitcher from './LanguageSwitcher'
import { useLanguage } from '../contexts/LanguageContext'
import PwaInstallModal from './PwaInstallModal'
import { usePwaInstall } from '../lib/pwaInstall'
import { 
  Menu, 
  X, 
  Heart, 
  User, 
  LogOut, 
  Settings,
  Stethoscope,
  Shield,
  Phone,
  Droplets,
  ClipboardList,
  Calendar,
  FileText,
  FlaskConical,
  Scan,
  Bot,
  Bell,
  Pill,
  ChevronDown,
  LayoutDashboard,
  Sun,
  Moon,
  Download,
  Check
} from 'lucide-react'

export default function Navbar() {
  const [isOpen, setIsOpen] = useState(false)
  const [userMenuOpen, setUserMenuOpen] = useState(false)
  const [darkMode, setDarkMode] = useState(() => localStorage.getItem('sahty-theme') === 'dark')
  const [installOpen, setInstallOpen] = useState(false)
  const { installed: pwaInstalled } = usePwaInstall()
  const { user, logout, switchRole, applyRole, isAuthenticated, isAdmin, roleLabel } = useAuth()
  const notifications = useNotifications()
  const [roleFormOpen, setRoleFormOpen] = useState(false)
  const [roleForm, setRoleForm] = useState({ role: 'doctor', full_name: '', license_number: '', qualification: '', specialization: '' })
  const [roleMessage, setRoleMessage] = useState(null)
  const location = useLocation()
  const { t } = useLanguage()

  // صفحة الإدارة لها شريطها الجانبي وشريطها السفلي الخاصان بها —
  // إخفاء الشريط العام هنا يمنع ازدواج الشريطين على /admin.
  const isAdminPage = location.pathname === '/admin' || location.pathname.startsWith('/admin/')

  useEffect(() => {
    document.documentElement.classList.toggle('dark', darkMode)
    localStorage.setItem('sahty-theme', darkMode ? 'dark' : 'light')
  }, [darkMode])

  // مزامنة أيقونة المظهر مع المظهر الافتراضي للإدارة (push18):
  // SettingsContext يطبّق default_theme بعد جلب الإعدادات (بعد تحميل Navbar)،
  // فيرسل حدث 'sahty-theme-change' ليحدّث حالة darkMode هنا فوراً بدل
  // انتظار إعادة التحميل. تبديل المستخدم من الزر نفسه لا يرسل الحدث.
  useEffect(() => {
    const onThemeChange = (event) => {
      if (event?.detail === 'dark' || event?.detail === 'light') {
        setDarkMode(event.detail === 'dark')
      }
    }
    window.addEventListener('sahty-theme-change', onThemeChange)
    return () => window.removeEventListener('sahty-theme-change', onThemeChange)
  }, [])

  const handleLogout = async () => {
    await logout()
    notifications.success(t('تم إنهاء الجلسة وحذف بيانات الدخول من هذا الجهاز.'), t('تم تسجيل الخروج'))
    setUserMenuOpen(false)
  }

  const submitRoleApplication = async (event) => {
    event.preventDefault()
    const result = await applyRole(roleForm.role, roleForm)
    setRoleMessage({ type: result.success ? 'success' : 'error', text: result.message })
    if (result.success) {
      notifications.success(t(result.message || 'تم إرسال الطلب للمراجعة.'), t('تم إرسال الطلب'))
    } else {
      notifications.error(t(result.message || 'تعذر إرسال الطلب. راجع البيانات وحاول مرة أخرى.'), t('لم يتم إرسال الطلب'))
    }
    if (result.success) setRoleFormOpen(false)
  }

  const isActive = (path) => location.pathname === path

  const navLinks = [
    { path: '/doctors', label: 'الأطباء', icon: Stethoscope },
    { path: '/hospitals', label: 'الدليل الطبي', icon: LayoutDashboard },
    { path: '/services', label: 'الخدمات', icon: Shield },
    { path: '/blood-bank', label: 'بنك الدم', icon: Droplets },
    { path: '/emergency', label: 'الطوارئ', icon: Phone }
  ]

  // اختصارات قائمة الضيف على الموبايل فقط (الهيدر بلا بيلز — المرحلة 2)
  const serviceShortcuts = [
    { path: '/lab-requests', label: 'التحاليل', icon: FlaskConical },
    { path: '/radiology', label: 'الأشعة', icon: Scan },
    { path: '/medication-orders', label: 'الأدوية', icon: Pill },
    { path: '/blood-bank', label: 'بنك الدم', icon: Droplets },
  ]

  return (
    <nav className="sticky top-0 z-50 shadow-sm" style={{ background: 'var(--surface)', borderBottom: '1px solid var(--border)' }}>
      <div className="mx-auto max-w-7xl px-3 sm:px-6 lg:px-8">
        {/* هيدر سطر واحد 64px (المرحلة 2): لوجو يمين (RTL) ← مساحة ←
            تثبيت + جرس + لغة (كرة أرضية، ملاصقة للجرس) + وضع ليلي + أفاتار أقصى الشمال.
            بلا بيلز تنقّل: وجهاتها في السايدبار/البوتوم ناف/الفوتر. */}
        <div className="flex h-16 items-center gap-1 sm:gap-2">

          {/* Logo — اللوجو الوحيد في الموقع */}
          <Link to="/" className="flex shrink-0 items-center gap-2" aria-label={t('صحتي')}>
            <div className="flex h-8 w-8 items-center justify-center rounded-xl sm:h-9 sm:w-9"
              style={{ background: 'linear-gradient(135deg, var(--brand-ink) 0%, var(--brand) 100%)' }}>
              <Heart className="h-5 w-5" style={{ color: 'var(--brand-contrast)' }} />
            </div>
            <span className="whitespace-nowrap text-base font-bold sm:text-lg" style={{ color: 'var(--text)' }}>{t('صحتي')}</span>
          </Link>

          <div className="min-w-0 flex-1" />

          {/* Install as app — دائمًا متاح، يفتح نافذة التثبيت (أيقونة على الموبايل) */}
          <button type="button" onClick={() => setInstallOpen(true)}
            aria-label={pwaInstalled ? t('التطبيق مثبّت على جهازك') : t('تثبيت التطبيق')}
            title={pwaInstalled ? t('التطبيق مثبّت على جهازك') : t('تثبيت التطبيق')}
            className="flex h-9 shrink-0 items-center gap-1.5 rounded-xl px-2 text-sm font-bold transition-colors lg:px-3"
            style={pwaInstalled
              ? { color: 'var(--success)' }
              : { background: 'var(--brand)', color: 'var(--brand-contrast)' }}>
            {pwaInstalled ? <Check className="h-4 w-4" /> : <Download className="h-4 w-4" />}
            <span className="hidden lg:inline">{pwaInstalled ? t('مثبّت') : t('تثبيت التطبيق')}</span>
          </button>

          {/* Notification Bell — بجانب الكرة الأرضية مباشرة */}
          {isAuthenticated && <NotificationBell />}

          <span className="hidden shrink-0 lg:block"><LanguageSwitcher /></span>
          <span className="shrink-0 lg:hidden"><LanguageSwitcher compact /></span>

          {/* الوضع الليلي */}
          <button type="button" onClick={() => setDarkMode(value => !value)}
            aria-label={darkMode ? t('تفعيل الوضع الفاتح') : t('تفعيل الوضع الداكن')}
            title={darkMode ? t('الوضع الفاتح') : t('الوضع الداكن')}
            className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl transition-colors hover:bg-(--surface-2)"
            style={{ color: 'var(--text-muted)' }}>
            {darkMode ? <Sun className="h-5 w-5" /> : <Moon className="h-5 w-5" />}
          </button>

          {isAuthenticated ? (
            <div className="relative shrink-0">
              <button
                type="button"
                onClick={() => setUserMenuOpen(!userMenuOpen)}
                aria-label={t('حسابي')}
                aria-expanded={userMenuOpen}
                className="flex h-9 items-center gap-2 rounded-xl text-sm font-medium transition-colors hover:bg-(--surface-2) lg:border lg:px-3"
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
                <span className="hidden max-w-[120px] truncate lg:inline">
                  {user?.profile?.first_name || user?.email?.split('@')[0] || t('المستخدم')}
                </span>
                <ChevronDown className={`hidden h-4 w-4 transition-transform lg:block ${userMenuOpen ? 'rotate-180' : ''}`} style={{ color: 'var(--text-muted)' }} />
              </button>

              {userMenuOpen && (
                <>
                  <div className="fixed inset-0 z-10" onClick={() => setUserMenuOpen(false)} />
                  <div className="absolute top-full z-20 mt-2 w-56 max-w-[calc(100vw-32px)] overflow-hidden rounded-2xl py-2 shadow-xl"
                    style={{ insetInlineEnd: 0, background: 'var(--surface)', border: '1px solid var(--border)' }}>
                    <div className="px-4 py-3" style={{ borderBottom: '1px solid var(--border)' }}>
                      <p className="truncate text-sm font-semibold" style={{ color: 'var(--text)' }}>
                        {user?.profile?.first_name} {user?.profile?.last_name}
                      </p>
                      <p className="truncate text-xs" style={{ color: 'var(--text-muted)' }}>{user?.email}</p>
                      <p className="mt-1 text-xs font-semibold" style={{ color: 'var(--brand)' }}>{t(roleLabel)}</p>
                    </div>
                    <div className="max-h-[calc(100vh-9rem)] overflow-y-auto py-1">
                       {user?.active_roles?.length > 1 && (
                        <div className="px-4 py-2" style={{ borderBottom: '1px solid var(--border)' }}>
                          <p className="mb-2 text-xs font-semibold" style={{ color: 'var(--text-muted)' }}>{t('تبديل الدور')}</p>
                          <div className="flex flex-wrap gap-1">
                            {user.active_roles.map(role => (
                              <button
                                key={role}
                                onClick={async () => {
                                  const result = await switchRole(role)
                                  if (result.success) {
                                    notifications.success(t('تم تبديل الدور وتحديث الصلاحيات.'), t('تم تبديل الدور'))
                                    setUserMenuOpen(false)
                                  } else {
                                    notifications.error(t(result.message || 'تعذر تبديل الدور.'), t('لم يتم تبديل الدور'))
                                  }
                                }}
                                className="rounded-lg px-2 py-1 text-xs"
                                style={user.user_type === role
                                  ? { background: 'var(--brand)', color: 'var(--brand-contrast)' }
                                  : { background: 'var(--surface-2)', color: 'var(--text)' }}
                              >
                                {t({ patient: 'مستخدم', doctor: 'طبيب', nurse: 'ممرض', pharmacy: 'صيدلية', lab: 'معمل', radiology_center: 'أشعة', hospital: 'مستشفى' }[role] || role)}
                              </button>
                            ))}
                          </div>
                        </div>
                      )}
                      {user?.user_type === 'patient' && (
                        <button
                          onClick={() => { setRoleFormOpen(true); setUserMenuOpen(false); setRoleMessage(null) }}
                          className="mx-3 mb-2 w-[calc(100%-1.5rem)] rounded-lg px-3 py-2 text-right text-xs font-semibold"
                          style={{ border: '1px solid var(--border)', background: 'var(--info-surface)', color: 'var(--info)' }}
                        >
                          {t('تقديم كطبيب أو تمريض')}
                        </button>
                      )}
                       {[
                         { path: '/account-settings', label: 'الملف الشخصي', icon: User },
                         { path: '/account-settings#settings', label: 'الإعدادات', icon: Settings },
                         { path: '/account-settings#password', label: 'تغيير كلمة المرور', icon: Settings },
                         { path: '/dashboard', label: 'الإشعارات', icon: Bell },
                         { path: '/services', label: 'المساعدة', icon: Bot },
                       ].map(item => {
                        const Icon = item.icon
                        return (
                          <Link
                            key={item.path}
                            to={item.path}
                            className="flex items-center gap-3 px-4 py-2.5 text-sm transition-colors hover:bg-(--surface-2)"
                            style={{ color: 'var(--text)' }}
                            onClick={() => setUserMenuOpen(false)}
                          >
                            <Icon className="h-4 w-4" style={{ color: 'var(--text-muted)' }} />
                            {t(item.label)}
                          </Link>
                        )
                      })}
                      {isAdmin && (
                        <Link
                          to="/admin"
                          className="flex items-center gap-3 px-4 py-2.5 text-sm transition-colors hover:bg-(--surface-2)"
                          style={{ color: 'var(--info)' }}
                          onClick={() => setUserMenuOpen(false)}
                        >
                          <Settings className="h-4 w-4" />
                          {t('لوحة الإدارة')}
                        </Link>
                      )}
                      <Link
                        to="/ai-assistant"
                        className="flex items-center gap-3 px-4 py-2.5 text-sm font-medium transition-colors hover:bg-(--surface-2)"
                        style={{ color: 'var(--brand)' }}
                        onClick={() => setUserMenuOpen(false)}
                      >
                        <Bot className="h-4 w-4" />
                        {t('المساعد الذكي')}
                      </Link>
                    </div>
                    <div className="pt-1" style={{ borderTop: '1px solid var(--border)' }}>
                      <button
                        onClick={handleLogout}
                        className="flex w-full items-center gap-3 px-4 py-2.5 text-sm transition-colors hover:bg-(--surface-2)"
                        style={{ color: 'var(--danger)' }}
                      >
                        <LogOut className="h-4 w-4" />
                        {t('تسجيل الخروج')}
                      </button>
                    </div>
                  </div>
                </>
              )}
            </div>
          ) : (
            <div className="hidden shrink-0 items-center gap-2 lg:flex">
              <Link to="/login" className="rounded-xl px-4 py-2 text-sm font-medium transition-colors hover:bg-(--surface-2)" style={{ color: 'var(--text)' }}>
                {t('تسجيل الدخول')}
              </Link>
              <Link to="/register" className="rounded-xl px-5 py-2 text-sm font-semibold shadow-sm transition-opacity hover:opacity-90"
                style={{ background: 'linear-gradient(135deg, var(--brand-ink) 0%, var(--brand) 100%)', color: 'var(--brand-contrast)' }}>
                {t('إنشاء حساب')}
              </Link>
            </div>
          )}

          {/* قائمة الموبايل (سايدبار المسجل / قائمة الضيف) */}
          {!isAdminPage && (
            <button
              type="button"
              className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl transition-colors hover:bg-(--surface-2) lg:hidden"
              style={{ color: 'var(--text-muted)' }}
              onClick={() => setIsOpen(!isOpen)}
              aria-label={isOpen ? t('إغلاق القائمة') : t('فتح القائمة')}
              aria-expanded={isOpen}
            >
              {isOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
            </button>
          )}
        </div>
      </div>

       {isAuthenticated && !isAdminPage && <RoleSidebar open={isOpen} onClose={() => setIsOpen(false)} />}

       {/* Public mobile navigation remains available when no account is active. */}
       {!isAuthenticated && isOpen && (
         <div className="border-t border-gray-100 bg-white px-4 pb-4 pt-3 lg:hidden">
           <div className="space-y-1">
             {[...navLinks, ...serviceShortcuts.filter(x => x.path !== '/blood-bank')].map(link => {
               const Icon = link.icon
               return (
                 <Link
                   key={link.path}
                   to={link.path}
                   onClick={() => setIsOpen(false)}
                   className={`flex items-center gap-3 rounded-xl px-4 py-3 text-sm font-semibold ${
                     isActive(link.path) ? 'bg-blue-600 text-white' : 'text-slate-700 hover:bg-slate-50'
                   }`}
                 >
                   <Icon className="h-5 w-5" />
                   {t(link.label)}
                 </Link>
               )
             })}
           </div>
           <div className="mt-3 grid gap-2 border-t border-gray-100 pt-3">
             <Link to="/login" onClick={() => setIsOpen(false)} className="rounded-xl border border-slate-200 px-4 py-3 text-center text-sm font-semibold text-slate-700">
               {t('تسجيل الدخول')}
             </Link>
             <Link to="/register" onClick={() => setIsOpen(false)} className="rounded-xl bg-blue-700 px-4 py-3 text-center text-sm font-semibold text-white">
               {t('إنشاء حساب جديد')}
             </Link>
           </div>
         </div>
       )}

       {/* App-style bottom navigation on small screens — مخفي في /admin لأن صفحة الإدارة لها شريطها السفلي الخاص */}
       {!isAdminPage && (
       <div className="fixed inset-x-0 bottom-0 z-40 border-t border-slate-200/80 bg-white/95 px-4 pb-[max(.55rem,env(safe-area-inset-bottom))] pt-2 shadow-[0_-8px_30px_rgba(15,36,68,.08)] backdrop-blur lg:hidden dark:border-slate-800 dark:bg-slate-950/95">
         <div className="mx-auto grid max-w-md grid-cols-4 gap-1">
           {(isAuthenticated ? [
             { path: '/dashboard', label: 'الرئيسية', icon: LayoutDashboard },
             { path: '/doctors', label: 'الأطباء', icon: Stethoscope },
             { path: '/appointments', label: 'المواعيد', icon: Calendar },
             { path: '/account-settings', label: 'حسابي', icon: User },
           ] : [
             { path: '/', label: 'الرئيسية', icon: Heart },
             { path: '/doctors', label: 'الأطباء', icon: Stethoscope },
             { path: '/services', label: 'الخدمات', icon: Shield },
             { path: '/login', label: 'دخول', icon: User },
           ]).map(({ path, label, icon: Icon }) => <Link key={path} to={path} className={`flex min-h-12 flex-col items-center justify-center gap-0.5 rounded-xl text-[10px] font-bold transition ${isActive(path) || (path === '/dashboard' && location.pathname === '/') ? 'bg-indigo-50 text-indigo-600 dark:bg-indigo-950/60 dark:text-indigo-300' : 'text-slate-400 hover:bg-slate-50 dark:text-slate-500 dark:hover:bg-slate-900'}`}><Icon className="h-5 w-5" /><span>{t(label)}</span></Link>)}
         </div>
       </div>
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
              <label className="text-sm text-gray-700">{t('رقم الترخيص')}
                <input required value={roleForm.license_number} onChange={e => setRoleForm(f => ({ ...f, license_number: e.target.value }))} className="mt-1 w-full rounded-lg border border-gray-200 px-3 py-2" />
              </label>
              <label className="text-sm text-gray-700">{t('المؤهل')}
                <input required value={roleForm.qualification} onChange={e => setRoleForm(f => ({ ...f, qualification: e.target.value }))} className="mt-1 w-full rounded-lg border border-gray-200 px-3 py-2" />
              </label>
              {roleForm.role === 'doctor' && <label className="text-sm text-gray-700 sm:col-span-2">{t('التخصص')}
                <input value={roleForm.specialization} onChange={e => setRoleForm(f => ({ ...f, specialization: e.target.value }))} className="mt-1 w-full rounded-lg border border-gray-200 px-3 py-2" />
              </label>}
            </div>
            <div className="mt-6 flex justify-end gap-2">
              <button type="button" onClick={() => setRoleFormOpen(false)} className="rounded-lg px-4 py-2 text-sm text-gray-600 hover:bg-gray-50">{t('إلغاء')}</button>
              <button type="submit" className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700">{t('إرسال الطلب')}</button>
            </div>
          </form>
        </div>
      )}
      {installOpen && <PwaInstallModal open={installOpen} onClose={() => setInstallOpen(false)} />}
    </nav>
  )
}
