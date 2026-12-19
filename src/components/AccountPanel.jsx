import { Link, useNavigate } from 'react-router-dom'
import {
  Bell, Bot, Check, Globe, HelpCircle, KeyRound, LogOut, Moon,
  Settings, Shield, User,
} from 'lucide-react'
import { useAuth } from '../contexts/AuthContext'
import { useLanguage } from '../contexts/LanguageContext'
import { useNotifications } from '../contexts/NotificationContext'

// لوحة الحساب (المرحلة 5 من مواصفة الواجهة — بند 8): تفتح من الأفاتار في
// الهيدر. رأس صورة+اسم+إيميل، ثم حسابي/الإعدادات/تبديل الدور (يظهر فقط لو
// للمستخدم أكثر من دور فعلي في النظام — لا يوجد تبديل حسابات متعددة أصلاً،
// فلا زر ميت)/اللغة/الوضع الليلي سويتش/الإشعارات/مساعدة/تسجيل الخروج،
// وكل الوظائف القائمة موصولة كما هي (كلمة المرور، التقديم لدور مهني،
// لوحة الإدارة، المساعد الذكي). الموضع: ملاصق لزر الأفاتار بـinset-inline-end
// (لا left/right فيزيائي) وعرض لا يتجاوز الشاشة؛ القفل بالضغط بره وEscape
// يديره Navbar حول هذا المكوّن. الألوان من توكينز المرحلة 1 فقط.

const ROLE_LABELS = {
  patient: 'مستخدم', doctor: 'طبيب', nurse: 'تمريض', pharmacy: 'صيدلية',
  lab: 'معمل', radiology_center: 'مركز أشعة', hospital: 'مستشفى',
  blood_bank: 'بنك دم', admin: 'مدير', super_admin: 'مدير',
}

const rowClass = 'flex w-full items-center gap-3 px-4 py-2.5 text-sm transition-colors hover:bg-(--surface-2)'
const rowStyle = { color: 'var(--text)' }
const iconStyle = { color: 'var(--text-muted)' }

export default function AccountPanel({ darkMode, onToggleDark, onClose, onApplyRole, placement = 'header' }) {
  const { user, logout, switchRole, isAdmin, isRealAdmin, isRoleSwitched, switchableRoles, roleLabel } = useAuth()
  const navigate = useNavigate()
  const { lang, setLang, t } = useLanguage()
  const notifications = useNotifications()

  const fullName = [user?.profile?.first_name, user?.profile?.last_name].filter(Boolean).join(' ')
    || user?.email?.split('@')[0] || t('المستخدم')

  const handleLogout = async () => {
    await logout()
    notifications.success(t('تم إنهاء الجلسة وحذف بيانات الدخول من هذا الجهاز.'), t('تم تسجيل الخروج'))
    onClose()
  }

  const handleSwitchRole = async (role) => {
    if (role === user?.user_type) { onClose(); return }
    const result = await switchRole(role)
    if (result.success) {
      notifications.success(t('تم تبديل الدور وتحديث الصلاحيات.'), t('تم تبديل الدور'))
      onClose()
      // اللوحة والقائمة تتبعان الدور الجديد فورًا
      navigate(['admin', 'super_admin'].includes(role) ? '/admin' : '/dashboard')
    } else {
      notifications.error(t(result.message || 'تعذر تبديل الدور.'), t('لم يتم تبديل الدور'))
    }
  }

  const links = [
    { path: '/account-settings', label: 'حسابي', icon: User },
    { path: '/account-settings#settings', label: 'الإعدادات', icon: Settings },
    { path: '/account-settings#password', label: 'تغيير كلمة المرور', icon: KeyRound },
  ]
  const tailLinks = [
    { path: '/dashboard', label: 'الإشعارات', icon: Bell },
    { path: '/services', label: 'المساعدة', icon: HelpCircle },
  ]

  return (
    <div
      data-account-panel
      role="menu"
      aria-label={t('حسابي')}
      className="absolute z-20 overflow-y-auto rounded-2xl shadow-xl"
      style={{
        // header: تحت الأفاتار؛ bottom: فوق عنصر «حسابي» في البوتوم ناف (المرحلة 7)
        ...(placement === 'bottom'
          ? { bottom: 'calc(100% + 8px)', maxHeight: 'calc(100dvh - 168px)' }
          : { top: 'calc(100% + 8px)', maxHeight: 'calc(100dvh - 88px)' }),
        insetInlineEnd: 0,
        width: '20rem',
        maxWidth: 'calc(100vw - 32px)',
        background: 'var(--surface)',
        border: '1px solid var(--border)',
      }}
    >
      {/* الرأس: صورة + اسم + إيميل + الدور الحالي */}
      <div className="flex items-center gap-3 px-4 py-3.5" style={{ borderBottom: '1px solid var(--border)' }}>
        {user?.profile?.profile_image_url ? (
          <img src={user.profile.profile_image_url} alt={t('الصورة الشخصية')} className="h-11 w-11 shrink-0 rounded-xl object-cover" />
        ) : (
          <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl text-base font-bold"
            style={{ background: 'linear-gradient(135deg, var(--brand-ink) 0%, var(--brand) 100%)', color: 'var(--brand-contrast)' }}>
            {(user?.profile?.first_name || user?.email || 'U').charAt(0).toUpperCase()}
          </div>
        )}
        <div className="min-w-0">
          <p className="truncate text-sm font-bold" style={{ color: 'var(--text)' }}>{fullName}</p>
          <p className="truncate text-xs" style={{ color: 'var(--text-muted)' }}>{user?.email}</p>
          <p className="mt-0.5 text-xs font-semibold" style={{ color: 'var(--brand)' }}>
            {t(roleLabel)}
            {isRoleSwitched && (
              <span className="ms-1.5 rounded-full px-1.5 py-0.5 text-[10px] font-bold"
                style={{ background: 'var(--warning-surface)', color: 'var(--warning)' }}>
                {t('وضع تبديل الدور')}
              </span>
            )}
          </p>
        </div>
      </div>

      <div className="py-1.5">
        {links.map(({ path, label, icon: Icon }) => (
          <Link key={path} to={path} role="menuitem" className={rowClass} style={rowStyle} onClick={onClose}>
            <Icon className="h-4 w-4 shrink-0" style={iconStyle} />
            {t(label)}
          </Link>
        ))}

        {/* تبديل الدور: أدوار الحساب الفعلية، ولمدير المنصة حساب كامل
            لكل دور بسجله الخاص (الخادم يقرر القائمة switchable_roles). */}
        {switchableRoles.length > 1 && (
          <div className="px-4 py-2.5" style={{ borderTop: '1px solid var(--border)', borderBottom: '1px solid var(--border)' }}>
            <p className="mb-2 text-xs font-semibold" style={{ color: 'var(--text-muted)' }}>
              {t('تبديل الدور')}
            </p>
            <div className="flex flex-wrap gap-1.5">
              {switchableRoles.map(role => (
                <button
                  key={role}
                  type="button"
                  onClick={() => handleSwitchRole(role)}
                  aria-pressed={user.user_type === role}
                  className="rounded-lg px-2.5 py-1.5 text-xs font-semibold"
                  style={user.user_type === role
                    ? { background: 'var(--brand)', color: 'var(--brand-contrast)' }
                    : { background: 'var(--surface-2)', color: 'var(--text)' }}
                >
                  {t(ROLE_LABELS[role] || role)}
                </button>
              ))}
            </div>
            {isRealAdmin && (
              <p className="mt-2 text-[11px] leading-relaxed" style={{ color: 'var(--text-muted)' }}>
                {t('كل دور حساب كامل بسجله الخاص وصلاحياته. سجل المنشأة أو الطبيب لا يظهر للعامة إلا إذا نشرته بنفسك من الإعدادات بعد ملء بياناته الحقيقية، وإدارة المنصة من دور المدير.')}
              </p>
            )}
          </div>
        )}

        {user?.user_type === 'patient' && (
          <button
            type="button"
            onClick={onApplyRole}
            className="mx-3 my-1.5 w-[calc(100%-1.5rem)] rounded-lg px-3 py-2 text-start text-xs font-semibold"
            style={{ border: '1px solid var(--border)', background: 'var(--info-surface)', color: 'var(--info)' }}
          >
            {t('تقديم كطبيب أو تمريض')}
          </button>
        )}

        {/* اللغة */}
        <div className="flex items-center gap-3 px-4 py-2.5 text-sm" style={rowStyle}>
          <Globe className="h-4 w-4 shrink-0" style={iconStyle} />
          <span className="flex-1">{t('اللغة')}</span>
          <div className="flex gap-1" role="group" aria-label={t('اللغة')}>
            {[{ code: 'ar', label: 'العربية' }, { code: 'en', label: 'English' }].map(option => (
              <button
                key={option.code}
                type="button"
                onClick={() => setLang(option.code)}
                aria-pressed={lang === option.code}
                className="flex items-center gap-1 rounded-lg px-2 py-1 text-xs font-bold"
                style={lang === option.code
                  ? { background: 'var(--brand)', color: 'var(--brand-contrast)' }
                  : { background: 'var(--surface-2)', color: 'var(--text-muted)' }}
              >
                {option.label}
                {lang === option.code && <Check className="h-3 w-3" aria-hidden="true" />}
              </button>
            ))}
          </div>
        </div>

        {/* الوضع الليلي — سويتش */}
        <button
          type="button"
          role="switch"
          aria-checked={darkMode}
          onClick={onToggleDark}
          className={rowClass}
          style={rowStyle}
        >
          <Moon className="h-4 w-4 shrink-0" style={iconStyle} />
          <span className="flex-1 text-start">{t('الوضع الليلي')}</span>
          <span
            aria-hidden="true"
            className="relative h-6 w-11 shrink-0 rounded-full transition-colors"
            style={{ background: darkMode ? 'var(--brand)' : 'var(--surface-2)', border: '1px solid var(--border)' }}
          >
            <span
              className="absolute top-1/2 h-4.5 w-4.5 -translate-y-1/2 rounded-full transition-all"
              style={{
                insetInlineStart: darkMode ? 'calc(100% - 1.375rem)' : '0.1875rem',
                background: darkMode ? 'var(--brand-contrast)' : 'var(--surface)',
                border: '1px solid var(--border)',
              }}
            />
          </span>
        </button>

        {tailLinks.map(({ path, label, icon: Icon }) => (
          <Link key={path} to={path} role="menuitem" className={rowClass} style={rowStyle} onClick={onClose}>
            <Icon className="h-4 w-4 shrink-0" style={iconStyle} />
            {t(label)}
          </Link>
        ))}

        {isAdmin && (
          <Link to="/admin" role="menuitem" className={rowClass} style={{ color: 'var(--info)' }} onClick={onClose}>
            <Shield className="h-4 w-4 shrink-0" />
            {t('لوحة الإدارة')}
          </Link>
        )}
        <Link to="/ai-assistant" role="menuitem" className={`${rowClass} font-medium`} style={{ color: 'var(--brand)' }} onClick={onClose}>
          <Bot className="h-4 w-4 shrink-0" />
          {t('المساعد الذكي')}
        </Link>
      </div>

      <div className="py-1.5" style={{ borderTop: '1px solid var(--border)' }}>
        <button type="button" onClick={handleLogout} className={rowClass} style={{ color: 'var(--danger)' }}>
          <LogOut className="h-4 w-4 shrink-0" />
          {t('تسجيل الخروج')}
        </button>
      </div>
    </div>
  )
}
