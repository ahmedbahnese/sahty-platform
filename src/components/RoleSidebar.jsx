import { Component, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import {
  Activity,
  AlarmClock,
  AlertTriangle,
  BarChart3,
  Bell,
  Building2,
  Beaker,
  Bot,
  CalendarDays,
  Clock,
  Droplets,
  FlaskConical,
  HeartPulse,
  LogIn,
  Mail,
  Package,
  ScanLine,
  ScrollText,
  Star,
  UserPlus,
  BriefcaseMedical,
  ArrowDown,
  ArrowUp,
  Check,
  ChevronDown,
  ChevronLeft,
  EyeOff,
  GripVertical,
  Plus,
  RotateCcw,
  SlidersHorizontal,
  Trash2,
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
import {
  addGroup, defaultLayout, hideItem, moveGroupBy, moveGroupTo, moveItem,
  moveItemBy, removeGroup, renameGroup, sanitizeLayout, showItem, toggleGroup,
} from '../lib/sidebarCustomization'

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
    ['login', '/login', 'تسجيل الدخول', LogIn],
    ['register', '/register', 'إنشاء حساب', UserPlus],
  ],
  patient: [
    ['dashboard', '/dashboard', 'لوحة التحكم', LayoutDashboard],
    ['directory', '/directory', 'الدليل الطبي', Building2],
    ['doctors', '/doctors', 'الأطباء', Stethoscope],
    ['appointments', '/appointments', 'المواعيد', CalendarDays],
    ['medical-record', '/medical-record', 'الملف الطبي', ClipboardList],
    ['prescriptions', '/prescriptions', 'الصيدلية والأدوية', ScrollText],
    ['medications', '/medications', 'تذكير ومتابعة الأدوية', AlarmClock],
    ['lab-requests', '/lab-requests', 'التحاليل', Beaker],
    ['radiology', '/radiology', 'الأشعة', ScanLine],
    ['family-health', '/family-health', 'صحة الأسرة', Users],
    ['blood-bank', '/blood-bank', 'بنك الدم', Heart],
    ['emergency', '/emergency', 'الطوارئ', AlertTriangle],
    ['ai-assistant', '/ai-assistant', 'المساعد الذكي', Bot],
    ['notifications', '/dashboard', 'الإشعارات', Bell],
    ['settings', '/account-settings', 'الإعدادات', Settings],
  ],
  // لوحة الطبيب (مرحلة 3): بلا روابط قائمة الأطباء ولا الملف
  // الطبي العام — الوظائف باقية في المنصة لأصحابها، لا حذف بيانات.
  doctor: [
    ['dashboard', '/dashboard', 'لوحة التحكم', Home],
    ['provider', '/provider?tab=profile', 'بروفايل الطبيب', Stethoscope],
    ['provider-clinics', '/provider?tab=clinics', 'عياداتي', Building2],
    ['provider-services', '/provider?tab=services', 'خدماتي وأسعارها', ClipboardList],
    ['provider-hours', '/provider?tab=hours', 'أيام وساعات العمل', Clock],
    ['provider-schedule', '/provider?tab=schedule', 'جدول المواعيد', CalendarDays],
    ['provider-inbox', '/provider?tab=inbox', 'صندوق الطلبات', Inbox],
    ['provider-reviews', '/provider?tab=reviews', 'تقييمات الخدمة', Star],
    ['doctor-patients', '/doctor/patients', 'مرضاي', Users],
    ['appointments', '/appointments', 'مواعيد المرضى', CalendarDays],
    ['consultations', '/consultations', 'استشارات الفيديو', Video],
    ['prescriptions', '/prescriptions', 'الوصفات الدوائية', Pill],
    ['lab-requests', '/lab-requests', 'التحاليل', Beaker],
    ['radiology', '/radiology', 'الأشعة', ScanLine],
    ['directory', '/directory', 'الدليل الطبي', Building2],
    ['blood-bank', '/blood-bank', 'بنك الدم', Heart],
    ['ai-assistant', '/ai-assistant', 'المساعد الذكي', Bot],
    ['settings', '/account-settings', 'إعدادات الحساب', Settings],
  ],
  // لوحة التمريض (مرحلة 2): بلا روابط دليل الأطباء ولا الملف الطبي —
  // الوظائف باقية في المنصة لأصحابها، لا تُحذف أي بيانات أو صفحة.
  nurse: [
    ['dashboard', '/dashboard', 'لوحة التحكم', Home],
    ['provider', '/provider?tab=profile', 'بروفايل التمريض', HeartPulse],
    ['provider-services', '/provider?tab=services', 'خدمات التمريض وأسعارها', ClipboardList],
    ['provider-hours', '/provider?tab=hours', 'أيام وساعات العمل', Clock],
    ['provider-inbox', '/provider?tab=inbox', 'صندوق الطلبات والحجوزات', Inbox],
    ['nursing', '/nursing', 'طلبات التمريض', BriefcaseMedical],
    ['provider-reviews', '/provider?tab=reviews', 'تقييمات الخدمة', Star],
    ['consultations', '/consultations', 'الاستشارات', Video],
    ['blood-bank', '/blood-bank', 'بنك الدم', Heart],
    ['settings', '/account-settings', 'إعدادات الحساب', Settings],
  ],
  // لوحة الصيدلية (مرحلة 6): بلا ملف طبي/أطباء — مخزون بفئات وتوصيل.
  pharmacy: [
    ['dashboard', '/dashboard', 'لوحة التحكم', Home],
    ['provider', '/provider?tab=profile', 'بروفايل الصيدلية', Building2],
    ['provider-services', '/provider?tab=services', 'المخزون والمنتجات', Package],
    ['provider-hours', '/provider?tab=hours', 'ساعات العمل', Clock],
    ['provider-inbox', '/provider?tab=inbox', 'صندوق طلبات الأدوية', Inbox],
    ['provider-reviews', '/provider?tab=reviews', 'تقييمات الخدمة', Star],
    ['medication-orders', '/medication-orders', 'الصيدلية والأدوية', Pill],
    ['directory', '/directory', 'الدليل الطبي', Building2],
    ['settings', '/account-settings', 'إعدادات الحساب', Settings],
  ],
  // لوحة المعمل (مرحلة 5): بلا ملف طبي/أطباء — تحاليل ومزارع وسحب.
  lab: [
    ['dashboard', '/dashboard', 'لوحة التحكم', Home],
    ['provider', '/provider?tab=profile', 'بروفايل المعمل', Building2],
    ['provider-services', '/provider?tab=services', 'أنواع التحاليل والمزارع', FlaskConical],
    ['provider-hours', '/provider?tab=hours', 'ساعات العمل', Clock],
    ['provider-inbox', '/provider?tab=inbox', 'صندوق طلبات التحاليل', Inbox],
    ['provider-reviews', '/provider?tab=reviews', 'تقييمات الخدمة', Star],
    ['lab-requests', '/lab-requests', 'طلبات التحاليل والنتائج', Beaker],
    ['directory', '/directory', 'الدليل الطبي', Building2],
    ['settings', '/account-settings', 'إعدادات الحساب', Settings],
  ],
  // لوحة الأشعة (مرحلة 7): بلا ملف طبي/أطباء — فحوص بفئات ومنزلية.
  radiology_center: [
    ['dashboard', '/dashboard', 'لوحة التحكم', Home],
    ['provider', '/provider?tab=profile', 'بروفايل مركز الأشعة', Building2],
    ['provider-services', '/provider?tab=services', 'أنواع الأشعة', ScanLine],
    ['provider-hours', '/provider?tab=hours', 'ساعات العمل', Clock],
    ['provider-inbox', '/provider?tab=inbox', 'صندوق طلبات الأشعة', Inbox],
    ['provider-reviews', '/provider?tab=reviews', 'تقييمات الخدمة', Star],
    ['radiology', '/radiology', 'طلبات الأشعة والتقارير', FileText],
    ['directory', '/directory', 'الدليل الطبي', Building2],
    ['settings', '/account-settings', 'إعدادات الحساب', Settings],
  ],
  // لوحة المستشفى (مرحلة 4): بلا ملف طبي/أطباء/بانر طوارئ —
  // استقبال طلبات الأقسام ومستخدمون بصلاحيات.
  hospital: [
    ['dashboard', '/dashboard', 'لوحة التحكم', Home],
    ['provider', '/provider?tab=profile', 'بروفايل المستشفى', Building2],
    ['provider-requests', '/provider?tab=requests', 'استقبال الطلبات', Inbox],
    ['provider-services', '/provider?tab=services', 'خدمات المستشفى', Package],
    ['provider-staff', '/provider?tab=staff', 'المستخدمون والصلاحيات', Users],
    ['provider-hospital-settings', '/provider?tab=hospital-settings', 'إعدادات الإسعاف والطوارئ', ShieldCheck],
    ['provider-inbox', '/provider?tab=inbox', 'صندوق الطلبات', Mail],
    ['lab-requests', '/lab-requests', 'طلبات التحاليل', Beaker],
    ['radiology', '/radiology', 'طلبات الأشعة', ScanLine],
    ['directory', '/directory', 'الدليل الطبي', Building2],
    ['settings', '/account-settings', 'إعدادات الحساب', Settings],
  ],
  // المخزون والفصائل (مرحلة 8): لوحة خاصة لا دليل عام.
  blood_bank: [
    ['dashboard', '/dashboard', 'لوحة التحكم', Home],
    ['provider', '/provider?tab=profile', 'بروفايل المخزون والفصائل', Building2],
    ['provider-blood-inventory', '/provider?tab=blood-inventory', 'المخزون والفصائل', Droplets],
    ['provider-blood-requests', '/provider?tab=blood-requests', 'طلبات الدم', Inbox],
    ['provider-blood-donors', '/provider?tab=blood-donors', 'طلبات المتبرعين', Users],
    ['provider-services', '/provider?tab=services', 'أنواع الدم وأسعارها', Package],
    ['provider-hours', '/provider?tab=hours', 'ساعات العمل', Clock],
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
  const [editing, setEditing] = useState(false)
  const [newGroupTitle, setNewGroupTitle] = useState('')
  const [dragKey, setDragKey] = useState(null)
  const role = user?.user_type || 'guest'
  const links = NAVIGATION[role] || NAVIGATION.patient
  const byKey = useMemo(() => Object.fromEntries(links.map(link => [link[0], link])), [links])
  const allowedKeys = useMemo(() => links.map(link => link[0]), [links])
  // تخصيص محفوظ لكل مستخدم ودور على هذا الجهاز (كاللغة والمظهر)؛
  // يُنقّى ضد عناصر الدور فلا يظهر عنصر ممنوع بصلاحيات الدور أبدًا.
  const storageKey = `sahty-sidebar-${user?.id || 'guest'}-${role}`
  const [layout, setLayout] = useState(() => defaultLayout(allowedKeys))

  useEffect(() => {
    let saved = null
    try { saved = JSON.parse(localStorage.getItem(storageKey) || 'null') } catch { saved = null }
    setLayout(sanitizeLayout(saved, allowedKeys))
    setEditing(false)
    // allowedKeys تتغير بهوية القائمة فقط عند تغير الدور/المستخدم
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [storageKey])

  const update = (next) => {
    setLayout(next)
    try { localStorage.setItem(storageKey, JSON.stringify(next)) } catch { /* التخزين معطّل: يعمل للجلسة */ }
  }

  const matches = (key) => {
    const label = byKey[key]?.[2] || ''
    const q = query.trim().toLowerCase()
    return !q || label.includes(query.trim()) || t(label).toLowerCase().includes(q)
  }
  const searching = Boolean(query.trim())
  const isActive = path => location.pathname === path.split('?')[0] || (path === '/admin' && location.pathname.startsWith('/admin/'))
  const name = [user?.profile?.first_name, user?.profile?.last_name].filter(Boolean).join(' ') || user?.email?.split('@')[0] || t('المستخدم')
  const initial = name.charAt(0).toUpperCase()

  // سحب وإفلات باللمس والفأرة معًا (Pointer Events): المقبض وحده يبدأ
  // السحب حتى لا يتعارض مع تمرير القائمة، والترتيب يتحدث أثناء السحب.
  const startItemDrag = (event, key) => {
    event.preventDefault()
    setDragKey(key)
    const onMove = (e) => {
      const rows = [...document.querySelectorAll('[data-sidebar-item]')]
      let target = null
      for (const row of rows) {
        const rect = row.getBoundingClientRect()
        if (e.clientY < rect.top + rect.height / 2) { target = row; break }
      }
      setLayout(current => {
        let next
        if (target) {
          const groupId = target.getAttribute('data-sidebar-group')
          const group = current.groups.find(g => g.id === groupId)
          if (!group) return current
          let index = group.items.indexOf(target.getAttribute('data-sidebar-item'))
          const from = current.groups.find(g => g.items.includes(key))
          if (from?.id === groupId && from.items.indexOf(key) < index) index -= 1
          next = moveItem(current, key, groupId, Math.max(0, index))
        } else {
          const last = current.groups[current.groups.length - 1]
          next = moveItem(current, key, last.id, last.items.length)
        }
        try { localStorage.setItem(storageKey, JSON.stringify(next)) } catch { /* جلسة فقط */ }
        return next
      })
    }
    const onUp = () => {
      setDragKey(null)
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', onUp)
      window.removeEventListener('pointercancel', onUp)
    }
    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', onUp)
    window.addEventListener('pointercancel', onUp)
  }

  const startGroupDrag = (event, groupId) => {
    event.preventDefault()
    const onMove = (e) => {
      const heads = [...document.querySelectorAll('[data-sidebar-group-head]')]
      let index = heads.length - 1
      for (let i = 0; i < heads.length; i += 1) {
        const rect = heads[i].getBoundingClientRect()
        if (e.clientY < rect.top + rect.height / 2) { index = i; break }
      }
      setLayout(current => {
        const next = moveGroupTo(current, groupId, index)
        try { localStorage.setItem(storageKey, JSON.stringify(next)) } catch { /* جلسة فقط */ }
        return next
      })
    }
    const onUp = () => {
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', onUp)
      window.removeEventListener('pointercancel', onUp)
    }
    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', onUp)
    window.addEventListener('pointercancel', onUp)
  }

  const iconBtn = 'flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-ink-muted hover:bg-surface-2 hover:text-brand disabled:opacity-35'

  const renderLink = (key) => {
    const link = byKey[key]
    if (!link) return null
    const [, path, label, Icon] = link
    return (
      <Link
        key={key}
        to={path}
        onClick={onClose}
        title={collapsed ? t(label) : undefined}
        className={`flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-semibold transition ${
          isActive(path) ? 'bg-info-surface text-brand shadow-sm' : 'text-ink-muted hover:bg-surface-2 hover:text-brand'
        } ${collapsed ? 'justify-center' : ''}`}
        aria-current={isActive(path) ? 'page' : undefined}
      >
        <Icon className={`h-[18px] w-[18px] shrink-0 ${isActive(path) ? 'text-brand' : 'text-ink-muted'}`} />
        {!collapsed && <span>{t(label)}</span>}
      </Link>
    )
  }

  // أثناء التخصيص/الاختيار يظهر شكل كل عنصر كما في القائمة
  // (بلاطة أيقونة ملوّنة) واسمه كاملًا بلا قصّ، وأدوات النقل/
  // الإخفاء في صف ثانٍ حتى لا تزحم الاسم على شاشة الهاتف.
  const itemShape = (Icon, label) => (
    <span className="flex min-w-0 flex-1 items-center gap-2.5">
      <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl"
        style={{ background: 'var(--tone-blue-surface)', color: 'var(--brand)' }}
        aria-hidden="true">
        <Icon className="h-5 w-5" />
      </span>
      <span className="min-w-0 flex-1 break-words text-sm font-bold leading-5 text-ink">{t(label)}</span>
    </span>
  )

  const renderEditItem = (group, key) => {
    const link = byKey[key]
    if (!link) return null
    const [, , label, Icon] = link
    return (
      <div
        key={key}
        data-sidebar-item={key}
        data-sidebar-group={group.id}
        className={`rounded-xl border border-line bg-surface px-2 py-2 ${dragKey === key ? 'opacity-60 shadow-md' : ''}`}
      >
        <div className="flex items-center gap-1.5">
          <button type="button" aria-label={`${t('سحب للترتيب')}: ${t(label)}`} title={t('سحب للترتيب')}
            onPointerDown={e => startItemDrag(e, key)} style={{ touchAction: 'none' }}
            className={`${iconBtn} cursor-grab active:cursor-grabbing`}>
            <GripVertical className="h-4 w-4" />
          </button>
          {itemShape(Icon, label)}
          <button type="button" className={iconBtn} aria-label={`${t('إخفاء من القائمة')}: ${t(label)}`} title={t('إخفاء من القائمة')} onClick={() => update(hideItem(layout, key))}><EyeOff className="h-4 w-4" /></button>
        </div>
        <div className="mt-1.5 flex items-center gap-1 ps-9">
          <select
            aria-label={`${t('نقل إلى مجموعة')}: ${t(label)}`}
            value={group.id}
            onChange={e => update(moveItem(layout, key, e.target.value, Number.MAX_SAFE_INTEGER))}
            className="min-h-9 min-w-0 flex-1 rounded-lg border border-line bg-surface-2 px-2 py-1 text-xs text-ink"
          >
            {layout.groups.map(g => <option key={g.id} value={g.id}>{t(g.title)}</option>)}
          </select>
          <button type="button" className={iconBtn} aria-label={`${t('نقل لأعلى')}: ${t(label)}`} onClick={() => update(moveItemBy(layout, key, -1))}><ArrowUp className="h-4 w-4" /></button>
          <button type="button" className={iconBtn} aria-label={`${t('نقل لأسفل')}: ${t(label)}`} onClick={() => update(moveItemBy(layout, key, 1))}><ArrowDown className="h-4 w-4" /></button>
        </div>
      </div>
    )
  }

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
          <div className="mt-2 flex gap-2">
            {editing ? (
              <>
                <button type="button" onClick={() => setEditing(false)}
                  className="flex flex-1 items-center justify-center gap-2 rounded-xl bg-info-surface px-3 py-2 text-sm font-bold text-brand">
                  <Check className="h-4 w-4" />{t('تم')}
                </button>
                <button type="button" onClick={() => update(defaultLayout(allowedKeys))}
                  className="flex items-center justify-center gap-2 rounded-xl border border-line px-3 py-2 text-sm font-bold text-ink-muted hover:bg-surface-2">
                  <RotateCcw className="h-4 w-4" />{t('إعادة الافتراضي')}
                </button>
              </>
            ) : (
              <button type="button" onClick={() => setEditing(true)}
                className="flex flex-1 items-center justify-center gap-2 rounded-xl border border-dashed border-line px-3 py-2 text-sm font-bold text-ink-muted hover:bg-surface-2 hover:text-brand">
                <SlidersHorizontal className="h-4 w-4" />{t('تخصيص القائمة')}
              </button>
            )}
          </div>
          {editing && <p className="mt-2 text-xs leading-5 text-ink-muted">{t('اسحب من المقبض أو استخدم الأسهم للترتيب، وأخفِ أو أضف عناصر، ورتّبها تحت عناوين رئيسية. الإخفاء من القائمة فقط ولا يحذف أي وظيفة.')}</p>}
        </div>
      )}

      <nav className="flex-1 overflow-y-auto px-3 py-4" aria-label={t('التنقل الرئيسي')}>
        {!collapsed && <p className="mb-2 px-3 text-[11px] font-bold uppercase tracking-wider text-ink-muted">{t(ROLE_LABELS[role] || (role === 'guest' ? 'القائمة الرئيسية' : roleLabel))}</p>}
        {collapsed ? (
          <div className="space-y-1">
            {layout.groups.flatMap(g => g.items).map(renderLink)}
          </div>
        ) : (
          <div className="space-y-3">
            {layout.groups.map((group, groupIndex) => {
              const visibleItems = group.items.filter(matches)
              if (!editing && searching && visibleItems.length === 0) return null
              if (!editing && group.items.length === 0) return null
              const open = editing || searching || !group.collapsed
              return (
                <section key={group.id} aria-label={t(group.title)}>
                  {editing ? (
                    <div data-sidebar-group-head={group.id} className="mb-1 flex items-center gap-1 px-1">
                      <button type="button" aria-label={`${t('سحب المجموعة للترتيب')}: ${t(group.title)}`} title={t('سحب المجموعة للترتيب')}
                        onPointerDown={e => startGroupDrag(e, group.id)} style={{ touchAction: 'none' }}
                        className={`${iconBtn} cursor-grab active:cursor-grabbing`}>
                        <GripVertical className="h-4 w-4" />
                      </button>
                      <input
                        value={group.title}
                        aria-label={t('عنوان المجموعة الرئيسي')}
                        onChange={e => update({ ...layout, groups: layout.groups.map(g => g.id === group.id ? { ...g, title: e.target.value.slice(0, 60) } : g) })}
                        onBlur={e => { if (!e.target.value.trim()) update(renameGroup(layout, group.id, 'مجموعة')) }}
                        className="min-w-0 flex-1 rounded-lg border border-line bg-surface-2 px-2 py-1.5 text-sm font-black text-ink"
                      />
                      <button type="button" className={iconBtn} disabled={groupIndex === 0} aria-label={`${t('نقل المجموعة لأعلى')}: ${t(group.title)}`} onClick={() => update(moveGroupBy(layout, group.id, -1))}><ArrowUp className="h-4 w-4" /></button>
                      <button type="button" className={iconBtn} disabled={groupIndex === layout.groups.length - 1} aria-label={`${t('نقل المجموعة لأسفل')}: ${t(group.title)}`} onClick={() => update(moveGroupBy(layout, group.id, 1))}><ArrowDown className="h-4 w-4" /></button>
                      <button type="button" className={iconBtn} disabled={layout.groups.length <= 1} aria-label={`${t('حذف المجموعة (تنتقل عناصرها لمجموعة أخرى)')}: ${t(group.title)}`} title={t('حذف المجموعة (تنتقل عناصرها لمجموعة أخرى)')} onClick={() => update(removeGroup(layout, group.id))}><Trash2 className="h-4 w-4" /></button>
                    </div>
                  ) : (
                    <button type="button" onClick={() => update(toggleGroup(layout, group.id))} aria-expanded={open}
                      className="mb-1 flex w-full items-center justify-between rounded-lg px-3 py-1.5 text-start hover:bg-surface-2">
                      <span className="text-[11px] font-black uppercase tracking-wider text-ink-muted">{t(group.title)}</span>
                      <ChevronDown className={`h-4 w-4 text-ink-muted transition-transform ${open ? '' : '-rotate-90'}`} />
                    </button>
                  )}
                  {open && (
                    <div className={editing ? 'space-y-1 ps-2' : 'space-y-1 ps-1'}>
                      {(editing ? group.items : visibleItems).map(key => editing ? renderEditItem(group, key) : renderLink(key))}
                      {editing && group.items.length === 0 && <p className="px-2 py-2 text-xs text-ink-muted">{t('مجموعة فارغة — انقل إليها عناصر من قائمة «نقل إلى مجموعة»')}</p>}
                    </div>
                  )}
                </section>
              )
            })}
            {searching && !editing && layout.groups.every(g => g.items.filter(matches).length === 0) && (
              <p className="px-3 py-4 text-center text-xs text-ink-muted">{t('لا توجد نتائج')}</p>
            )}
            {editing && (
              <>
                <section aria-label={t('عناصر متاحة للإضافة')} className="rounded-2xl border border-dashed border-line p-2">
                  <p className="mb-1 px-1 text-[11px] font-black uppercase tracking-wider text-ink-muted">{t('عناصر متاحة للإضافة')}</p>
                  {layout.hidden.length === 0
                    ? <p className="px-1 py-1 text-xs text-ink-muted">{t('لا عناصر مخفية — كل عناصر دورك ظاهرة في القائمة')}</p>
                    : layout.hidden.map(key => {
                      const link = byKey[key]
                      if (!link) return null
                      const [, , label, Icon] = link
                      return (
                        <div key={key} className="flex items-center gap-2 rounded-xl px-2 py-1.5 hover:bg-surface-2">
                          {itemShape(Icon, label)}
                          <button type="button" onClick={() => update(showItem(layout, key))}
                            className="flex items-center gap-1 rounded-lg bg-info-surface px-2 py-1 text-xs font-bold text-brand">
                            <Plus className="h-3.5 w-3.5" />{t('إضافة')}
                          </button>
                        </div>
                      )
                    })}
                </section>
                <form className="flex gap-2" onSubmit={e => { e.preventDefault(); if (newGroupTitle.trim()) { update(addGroup(layout, newGroupTitle)); setNewGroupTitle('') } }}>
                  <input value={newGroupTitle} onChange={e => setNewGroupTitle(e.target.value)}
                    placeholder={t('عنوان رئيسي جديد')} aria-label={t('عنوان رئيسي جديد')}
                    className="min-w-0 flex-1 rounded-xl border border-line bg-surface-2 px-3 py-2 text-sm text-ink outline-none focus:border-(--brand)" />
                  <button type="submit" className="flex shrink-0 items-center gap-1 rounded-xl bg-info-surface px-3 py-2 text-sm font-bold text-brand">
                    <Plus className="h-4 w-4" />{t('مجموعة')}
                  </button>
                </form>
              </>
            )}
          </div>
        )}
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
// لو تعطل محتوى التخصيص لأي سبب، تفتح القائمة بروابط أساسية وزر
// إعادة ضبط بدل أن يبدو زر القائمة ميتًا.
class SidebarContentBoundary extends Component {
  state = { failed: false }
  static getDerivedStateFromError() { return { failed: true } }
  render() {
    if (!this.state.failed) return this.props.children
    const links = [
      ['/', 'الرئيسية'], ['/dashboard', 'لوحة التحكم'], ['/directory', 'الدليل الطبي'],
      ['/doctors', 'الأطباء'], ['/services', 'الخدمات'], ['/emergency', 'الطوارئ'],
      ['/account-settings', 'الإعدادات'],
    ]
    return (
      <div className="flex h-full flex-col bg-surface p-4 text-ink">
        <p className="mb-3 text-sm font-bold">تعذر عرض القائمة المخصصة — دي روابط أساسية، أو أعد ضبط التخصيص:</p>
        <nav className="space-y-1" aria-label="القائمة الأساسية">
          {links.map(([path, label]) => (
            <Link key={path} to={path} onClick={this.props.onClose}
              className="block rounded-xl px-3 py-2.5 text-sm font-semibold text-ink-muted hover:bg-surface-2 hover:text-brand">
              {label}
            </Link>
          ))}
        </nav>
        <button type="button" className="mt-4 rounded-xl border border-line px-3 py-2 text-sm font-bold"
          onClick={() => {
            try {
              Object.keys(localStorage).filter(k => k.startsWith('sahty-sidebar-'))
                .forEach(k => localStorage.removeItem(k))
            } catch { /* ignore */ }
            this.setState({ failed: false })
          }}>
          إعادة ضبط تخصيص القائمة
        </button>
      </div>
    )
  }
}

export default function RoleSidebar({ drawerOpen = false, onDrawerClose }) {
  const closeRef = useRef(null)

  useEffect(() => {
    if (!drawerOpen) return undefined
    const t = setTimeout(() => closeRef.current?.focus(), 30)
    const onKey = (e) => { if (e.key === 'Escape') onDrawerClose?.() }
    document.addEventListener('keydown', onKey)
    return () => { clearTimeout(t); document.removeEventListener('keydown', onKey) }
  }, [drawerOpen, onDrawerClose])

  // الفتح فوري ومتزامن مع حالة الزر: لا حالة تركيب مؤجلة قد تتعارض
  // مع إعادة رسم الشريط العلوي وتترك الزر بلا أثر ظاهر.
  if (!drawerOpen) return null
  return (
    <div className="fixed inset-x-0 bottom-0 top-[6.3125rem] z-[60] lg:top-16" role="dialog" aria-modal="true" aria-label="القائمة الجانبية" data-sidebar-drawer>
      <button type="button" aria-label="إغلاق القائمة" onClick={onDrawerClose} data-sidebar-backdrop
        className="sehaty-backdrop-anim absolute inset-0 h-full w-full cursor-default"
        style={{ background: 'rgba(0,0,0,0.45)', backdropFilter: 'blur(2px)' }} />
      <aside className="sehaty-drawer-anim absolute bottom-3 top-2 w-[min(20rem,calc(100vw-1.5rem))] overflow-hidden rounded-3xl"
        style={{ insetInlineStart: '0.75rem', background: 'var(--surface)', color: 'var(--text)' }}>
        <button ref={closeRef} type="button" onClick={onDrawerClose} aria-label="إغلاق القائمة الجانبية"
          className="absolute top-2 z-10 flex h-9 w-9 items-center justify-center rounded-xl hover:bg-(--surface-2)"
          style={{ insetInlineEnd: 8, color: 'var(--text-muted)' }}>
          <X className="h-5 w-5" />
        </button>
        <SidebarContentBoundary onClose={onDrawerClose}>
          <SidebarContent collapsed={false} onClose={onDrawerClose} floating />
        </SidebarContentBoundary>
      </aside>
    </div>
  )
}
