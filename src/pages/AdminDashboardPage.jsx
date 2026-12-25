import { useEffect, useMemo, useState, useCallback } from 'react'
import { formatCairoDateTime } from '../lib/dateFormat'
import { useAuth } from '../contexts/AuthContext'
import { Navigate } from 'react-router-dom'
import { Button } from '@/components/ui/button'
import {
  Activity, AlertCircle, BarChart3, Bot, Building2, CheckCircle2,
  ChevronRight, Clock3, FileText, FlaskConical, Heart,
  Hospital, Loader2, LogOut, Radio, RefreshCw, Search,
  ShieldCheck, Settings, Stethoscope, Pill, Users, XCircle, Eye, Globe,
  TrendingUp, UserCheck, UserX, AlertTriangle, Filter, UserPlus, Trash2,
  KeyRound, Copy, X, Star, MessageSquare,
} from 'lucide-react'
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip,
  ResponsiveContainer, PieChart, Pie, Cell, Legend,
} from 'recharts'
import FloatingWindow from '../components/FloatingWindow'
import AdminSettingsPanel from '../components/AdminSettingsPanel'
import AdminCmsPanel from '../components/AdminCmsPanel'
import AdminDoctorsEditor from '../components/AdminDoctorsEditor'
import AdminFeedbackPanel from '../components/AdminFeedbackPanel'
import { useLanguage, translateText } from '../contexts/LanguageContext'
import { APPROVAL_STATUS_LABELS } from '../lib/statusLabels'

// ─── constants ────────────────────────────────────────────────────────────────
const PROVIDER_META = {
  doctor:          { label: 'الأطباء',          icon: Stethoscope, color: 'blue'   },
  hospital:        { label: 'المستشفيات',        icon: Hospital,    color: 'indigo' },
  pharmacy:        { label: 'الصيدليات',         icon: Pill,        color: 'emerald'},
  lab:             { label: 'المعامل',           icon: FlaskConical,color: 'amber'  },
  radiology_center:{ label: 'مراكز الأشعة',     icon: Radio,       color: 'purple' },
  nurse:           { label: 'الممرضون',          icon: Heart,       color: 'teal'   },
  blood_bank:      { label: 'بنوك الدم',         icon: Heart,       color: 'rose'   },
}

const STATUS_LABELS = APPROVAL_STATUS_LABELS
const STATUS_COLORS = { pending: 'amber', approved: 'emerald', rejected: 'red', more_information: 'blue' }

const PIE_COLORS = ['#3B82F6','#6366F1','#10B981','#F59E0B','#8B5CF6','#EF4444']

const NAV = [
  { id: 'overview',   label: 'الرئيسية',        icon: BarChart3    },
  { id: 'approvals',  label: 'اعتماد الجهات',   icon: CheckCircle2 },
  { id: 'users',      label: 'المستخدمون',      icon: Users        },
  { id: 'doctors',    label: 'أطباء الدليل',    icon: Stethoscope  },
  { id: 'ai',         label: 'المساعد الذكي',   icon: Bot          },
  { id: 'audit',      label: 'سجل النشاط',      icon: FileText     },
  { id: 'reviews',    label: 'تقييمات مُبلَّغة', icon: Star         },
  { id: 'feedback',   label: 'خدمة العملاء',     icon: MessageSquare },
  { id: 'cms',        label: 'إدارة محتوى الموقع', icon: Globe     },
  { id: 'settings',   label: 'إعدادات الموقع',  icon: Settings    },
]

// ─── helpers ──────────────────────────────────────────────────────────────────
function Badge({ status }) {
  const { t } = useLanguage()
  const color = STATUS_COLORS[status] || 'gray'
  const cls = {
    amber:   'bg-amber-50 text-amber-700 border-amber-200',
    emerald: 'bg-emerald-50 text-emerald-700 border-emerald-200',
    red:     'bg-red-50 text-red-700 border-red-200',
    blue:    'bg-blue-50 text-blue-700 border-blue-200',
    gray:    'bg-gray-50 text-gray-700 border-gray-200',
  }
  return (
    <span className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold ${cls[color]}`}>
      {t(STATUS_LABELS[status] || 'حالة غير معروفة')}
    </span>
  )
}

function StatCard({ label, value, icon: Icon, tone = 'blue', sub, onClick }) {
  const { t } = useLanguage()
  const tones = {
    blue:   'bg-blue-50 text-blue-600',
    green:  'bg-emerald-50 text-emerald-600',
    amber:  'bg-amber-50 text-amber-600',
    purple: 'bg-purple-50 text-purple-600',
    red:    'bg-red-50 text-red-600',
    indigo: 'bg-indigo-50 text-indigo-600',
  }
  return (
    <div
      onClick={onClick}
      role={onClick ? 'button' : undefined}
      tabIndex={onClick ? 0 : undefined}
      onKeyDown={onClick ? (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onClick() } } : undefined}
      className={`sehaty-interactive rounded-2xl border border-gray-100 bg-white p-5 shadow-sm ${onClick ? 'cursor-pointer hover:shadow-lg hover:border-blue-200' : ''}`}
    >
      <div className="flex items-start gap-4">
        <div className={`rounded-xl p-3 ${tones[tone]}`}><Icon className="h-6 w-6" /></div>
        <div className="flex-1 min-w-0">
          <p className="break-words text-sm font-semibold leading-snug text-ink-muted" title={t(label)}>{t(label)}</p>
          <p className="mt-1 break-words text-3xl font-bold leading-tight text-gray-900">{value ?? '—'}</p>
          {sub && <p className="mt-0.5 break-words text-xs leading-snug text-ink-muted">{t(sub)}</p>}
        </div>
        {onClick && <Eye className="h-4 w-4 shrink-0 text-gray-300" />}
      </div>
      {onClick && <p className="mt-3 text-xs font-medium text-blue-600/80">{t('اضغط لعرض التفاصيل ←')}</p>}
    </div>
  )
}

function Alert({ message, type = 'info', onClose }) {
  const { t } = useLanguage()
  if (!message) return null
  const styles = {
    info:    'bg-blue-50 border-blue-200 text-blue-800',
    success: 'bg-emerald-50 border-emerald-200 text-emerald-800',
    error:   'bg-red-50 border-red-200 text-red-800',
  }
  return (
    <div className={`flex items-center justify-between rounded-xl border p-4 ${styles[type]}`}>
      <span className="text-sm font-medium">{t(message)}</span>
      {onClose && <button onClick={onClose} className="ml-3 text-current opacity-60 hover:opacity-100">✕</button>}
    </div>
  )
}

// ─── Admin fetch helpers (rate-limit fix, 2026-11-28) ────────────────────────
// Admin API calls used to hang forever on a slow or rate-limited backend
// (no timeout anywhere), and failures surfaced only as a bare generic
// message with no HTTP status — so a 429 looked identical to a crash.
// These helpers give every admin load a 15 s timeout and a status-aware
// error message.
const FETCH_TIMEOUT_MS = 15000

async function fetchWithTimeout(url, options = {}, timeoutMs = FETCH_TIMEOUT_MS) {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), timeoutMs)
  try {
    return await fetch(url, { ...options, signal: controller.signal })
  } finally {
    clearTimeout(timer)
  }
}

function loadErrorMessage(base, res, err) {
  if (err?.name === 'AbortError') return translateText('{base} (انتهت مهلة الاتصال — حاول مرة أخرى)', { base: translateText(base) })
  if (res?.status === 429) return translateText('{base} (429 — تجاوزت حد الطلبات، حاول بعد دقيقة)', { base: translateText(base) })
  if (res?.status) return `${translateText(base)} (${res.status})`
  return translateText(base)
}

// ─── Overview Section ─────────────────────────────────────────────────────────
function OverviewSection({ stats, loading, token, onReload }) {
  const { t } = useLanguage()
  // النافذة العائمة المفتوحة: 'users' | 'active' | 'pending' | 'approved' | `provider:<key>`
  const [openWindow, setOpenWindow] = useState(null)
  const [roleMsg, setRoleMsg] = useState(null)
  const [roleBusy, setRoleBusy] = useState(null)
  const [roleLicense, setRoleLicense] = useState('')
  const breakdown = stats?.orderable_breakdown?.totals || {}
  const toggleRolePublished = async (role) => {
    const body = { role: role.provider_type, published: !role.published }
    if (!role.published && role.provider_type === 'doctor') {
      const license = roleLicense.trim()
        || window.prompt(t('أدخل رقم الترخيص الحقيقي قبل النشر'))
      if (!license) return
      setRoleLicense(license)
      body.license_number = license
    }
    setRoleBusy(role.provider_type)
    try {
      const res = await fetchWithTimeout('/api/auth/role-profile/publish', {
        method: 'PUT',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      })
      const data = await res.json().catch(() => ({}))
      setRoleMsg({ ok: res.ok, text: data.message || '' })
      if (res.ok && onReload) onReload()
    } catch {
      setRoleMsg({ ok: false, text: t('تعذر الاتصال — حاول مرة أخرى') })
    } finally { setRoleBusy(null) }
  }

  if (loading) return <Skeleton />

  const roleData = Object.entries(stats?.users_by_role || {}).map(([k, v]) => ({
    name: t({ patient:'مريض', doctor:'طبيب', pharmacy:'صيدلية', lab:'معمل',
            radiology_center:'أشعة', hospital:'مستشفى', admin:'مدير', super_admin:'مدير عام' }[k] || k),
    value: v,
  })).filter(d => d.value > 0)

  const providerData = Object.entries(stats?.providers || {}).map(([k, v]) => ({
    name: t(PROVIDER_META[k]?.label || k),
    pending: v.pending,
    approved: v.approved,
    rejected: v.rejected,
  }))

  const totalApproved = stats?.approved_providers ?? '—'
  const activePct = stats?.total_users ? Math.round((stats.active_users || 0) / stats.total_users * 100) : 0

  // محتوى النوافذ العائمة — كلها من بيانات /api/admin/stats المحملة بالفعل
  const renderWindow = () => {
    if (!openWindow) return null
    if (openWindow === 'users') {
      return (
        <FloatingWindow title={t('توزيع المستخدمين حسب الدور')} icon={Users} onClose={() => setOpenWindow(null)}>
          <div className="space-y-2">
            <p className="text-sm text-gray-500">{t('إجمالي المستخدمين:')} <span className="font-bold text-gray-900">{stats?.total_users ?? '—'}</span></p>
            {roleData.length === 0 && <p className="text-sm text-ink-muted">{t('لا توجد بيانات بعد.')}</p>}
            {roleData.map(d => (
              <div key={d.name} className="flex items-center justify-between rounded-xl bg-gray-50 px-4 py-2.5">
                <span className="text-sm font-medium text-gray-700">{d.name}</span>
                <span className="text-sm font-bold text-gray-900">{d.value}</span>
              </div>
            ))}
          </div>
        </FloatingWindow>
      )
    }
    if (openWindow === 'active') {
      return (
        <FloatingWindow title={t('الحسابات النشطة')} icon={UserCheck} onClose={() => setOpenWindow(null)}>
          <div className="space-y-3">
            <div className="flex items-center justify-between rounded-xl bg-emerald-50 px-4 py-3">
              <span className="text-sm font-medium text-emerald-800">{t('حسابات نشطة')}</span>
              <span className="text-xl font-bold text-emerald-700">{stats?.active_users ?? '—'}</span>
            </div>
            <div className="flex items-center justify-between rounded-xl bg-gray-50 px-4 py-3">
              <span className="text-sm font-medium text-gray-700">{t('من إجمالي')}</span>
              <span className="text-sm font-bold text-gray-900">{t('{total} ({pct}٪)', { total: stats?.total_users ?? '—', pct: activePct })}</span>
            </div>
            <p className="text-xs text-ink-muted">{t('الحسابات غير النشطة هي الفرق بين الإجمالي والنشط، وتشمل الحسابات المعطلة من تبويب المستخدمين.')}</p>
          </div>
        </FloatingWindow>
      )
    }
    if (openWindow === 'pending') {
      return (
        <FloatingWindow title={t('طلبات بانتظار الاعتماد')} icon={Clock3} onClose={() => setOpenWindow(null)}>
          <div className="space-y-2">
            <p className="text-sm text-gray-500">{t('الإجمالي بانتظار الاعتماد:')} <span className="font-bold text-amber-600">{stats?.pending_approvals ?? '—'}</span></p>
            {providerData.map(d => (
              <div key={d.name} className="flex items-center justify-between rounded-xl bg-gray-50 px-4 py-2.5">
                <span className="text-sm font-medium text-gray-700">{d.name}</span>
                <span className="text-sm font-bold text-amber-600">{d.pending ?? 0}</span>
              </div>
            ))}
            <p className="text-xs text-ink-muted">{t('لمراجعة الطلبات انتقل إلى تبويب «اعتماد الجهات».')}</p>
          </div>
        </FloatingWindow>
      )
    }
    if (openWindow === 'approved') {
      return (
        <FloatingWindow title={t('الجهات المعتمدة')} icon={ShieldCheck} onClose={() => setOpenWindow(null)}>
          <div className="space-y-2">
            <p className="text-sm text-gray-500">{t('إجمالي الجهات المعتمدة:')} <span className="font-bold text-emerald-600">{totalApproved}</span></p>
            {providerData.map(d => (
              <div key={d.name} className="rounded-xl bg-gray-50 px-4 py-2.5">
                <div className="flex items-center justify-between">
                  <span className="text-sm font-medium text-gray-700">{d.name}</span>
                  <span className="text-sm font-bold text-emerald-600">{t('{count} معتمد', { count: d.approved ?? 0 })}</span>
                </div>
                <div className="mt-1 flex gap-4 text-xs text-ink-muted">
                  <span>{t('بانتظار: {count}', { count: d.pending ?? 0 })}</span>
                  <span>{t('مرفوض: {count}', { count: d.rejected ?? 0 })}</span>
                </div>
              </div>
            ))}
          </div>
        </FloatingWindow>
      )
    }
    if (openWindow?.startsWith('provider:')) {
      const key = openWindow.split(':')[1]
      const meta = PROVIDER_META[key] || {}
      const p = stats?.providers?.[key] || {}
      return (
        <FloatingWindow title={t(meta.label || key)} icon={meta.icon || Building2} onClose={() => setOpenWindow(null)}>
          <div className="space-y-2">
            <div className="flex items-center justify-between rounded-xl bg-emerald-50 px-4 py-3">
              <span className="text-sm font-medium text-emerald-800">{t('معتمد')}</span>
              <span className="text-xl font-bold text-emerald-700">{p.approved ?? 0}</span>
            </div>
            <div className="flex items-center justify-between rounded-xl bg-amber-50 px-4 py-3">
              <span className="text-sm font-medium text-amber-800">{t('بانتظار الاعتماد')}</span>
              <span className="text-xl font-bold text-amber-700">{p.pending ?? 0}</span>
            </div>
            <div className="flex items-center justify-between rounded-xl bg-red-50 px-4 py-3">
              <span className="text-sm font-medium text-red-800">{t('مرفوض')}</span>
              <span className="text-xl font-bold text-red-700">{p.rejected ?? 0}</span>
            </div>
          </div>
        </FloatingWindow>
      )
    }
    return null
  }

  return (
    <div className="space-y-6">
      {/* ترويسة متدرجة */}
      <div className="rounded-2xl bg-gradient-to-l from-blue-700 to-indigo-600 p-6 text-white shadow-md sm:p-7">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="text-sm font-semibold text-blue-100">{t('لوحة تحكم الإدارة')}</p>
            <h2 className="mt-1 text-2xl font-bold">{t('نظرة عامة على حالة المنصة')}</h2>
            <p className="mt-1 text-sm text-blue-100">{t('تابع المستخدمين والجهات وطلبات الاعتماد لحظة بلحظة — اضغط أي بطاقة لعرض تفاصيلها.')}</p>
          </div>
          <div className="flex gap-2">
            <span className="rounded-full bg-white/15 px-3 py-1.5 text-xs font-bold backdrop-blur">
              {t('{count} مستخدم', { count: stats?.total_users ?? '—' })}
            </span>
            <span className="rounded-full bg-amber-400/90 px-3 py-1.5 text-xs font-bold text-amber-950">
              {t('{count} بانتظار الاعتماد', { count: stats?.pending_approvals ?? 0 })}
            </span>
          </div>
        </div>
      </div>

      {/* KPI cards */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard label="إجمالي المستخدمين"        value={stats?.total_users}        icon={Users}         tone="blue"   onClick={() => setOpenWindow('users')} />
        <StatCard label="الحسابات النشطة"          value={stats?.active_users}       icon={UserCheck}     tone="green"  onClick={() => setOpenWindow('active')} />
        <StatCard label="طلبات بانتظار الاعتماد"   value={stats?.pending_approvals}  icon={Clock3}        tone="amber"  onClick={() => setOpenWindow('pending')} />
        <StatCard label="قابلة للطلب الآن"
          value={breakdown.orderable_now ?? '—'}
          sub="بنفس تعريف نماذج الطلب"
          icon={ShieldCheck} tone="purple" onClick={() => setOpenWindow('approved')} />
      </div>

      {/* Provider breakdown cards */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        {Object.entries(PROVIDER_META).map(([key, meta]) => {
          const p = stats?.providers?.[key] || {}
          const Icon = meta.icon
          return (
            <div
              key={key}
              onClick={() => setOpenWindow(`provider:${key}`)}
              role="button"
              tabIndex={0}
              onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setOpenWindow(`provider:${key}`) } }}
              className="sehaty-interactive cursor-pointer rounded-2xl border border-gray-100 bg-white p-4 shadow-sm hover:shadow-lg hover:border-blue-200"
            >
              <div className="flex items-center gap-2 mb-3">
                <div className={`rounded-lg p-2 bg-${meta.color}-50`}>
                  <Icon className={`h-4 w-4 text-${meta.color}-600`} />
                </div>
                <span className="text-sm font-semibold text-gray-700">{t(meta.label)}</span>
                <Eye className="mr-auto h-4 w-4 text-gray-300" />
              </div>
              <div className="space-y-1 text-sm">
                <div className="flex justify-between"><span className="text-gray-500">{t('معتمد')}</span><span className="font-bold text-emerald-600">{p.approved ?? 0}</span></div>
                <div className="flex justify-between"><span className="text-gray-500">{t('بانتظار')}</span><span className="font-bold text-amber-600">{p.pending ?? 0}</span></div>
                <div className="flex justify-between"><span className="text-gray-500">{t('مرفوض')}</span><span className="font-bold text-red-500">{p.rejected ?? 0}</span></div>
              </div>
            </div>
          )
        })}
      </div>

      {/* تفصيل المعتمدة بنفس تعريف «قابل للطلب» + أدوار المدير */}
      <div className="rounded-2xl border border-gray-100 bg-white p-5 shadow-sm">
        <h3 className="text-base font-bold text-gray-900">{t('الجهات المعتمدة — تفصيل قابلية الطلب')}</h3>
        <p className="mt-1 text-xs text-ink-muted">{t('إجمالي المعتمدة {total}: خارجية {external} + أدوار مدير منشورة {pub} + أدوار مدير غير منشورة {unpub}. القابلة للطلب الآن هي ما تراه نماذج المرضى حرفيًا.', { total: breakdown.approved_total ?? totalApproved, external: breakdown.external ?? 0, pub: breakdown.admin_role_published ?? 0, unpub: breakdown.admin_role_unpublished ?? 0 })}</p>
        <div className="mt-3 grid gap-2 text-sm sm:grid-cols-3">
          <div className="flex justify-between rounded-xl bg-gray-50 px-4 py-2.5"><span className="text-gray-500">{t('قابلة للطلب الآن')}</span><span className="font-bold text-emerald-600">{breakdown.orderable_now ?? 0}</span></div>
          <div className="flex justify-between rounded-xl bg-gray-50 px-4 py-2.5"><span className="text-gray-500">{t('موقوفة الاستقبال')}</span><span className="font-bold text-amber-600">{breakdown.accepting_stopped ?? 0}</span></div>
          <div className="flex justify-between rounded-xl bg-gray-50 px-4 py-2.5"><span className="text-gray-500">{t('بلا عناصر أو خدمة')}</span><span className="font-bold text-red-500">{breakdown.no_offering ?? 0}</span></div>
        </div>
        <h4 className="mt-5 text-sm font-bold text-gray-900">{t('أدوارك كمدير — نشر صريح لكل دور بعد استكمال بياناته')}</h4>
        <p className="mt-1 text-xs text-ink-muted">{t('كل دور حساب كامل يعمل داخل حسابك؛ لا يظهر للمرضى ولا يستقبل منهم إلا بعد نشره صراحة هنا.')}</p>
        {roleMsg && <p role="alert" className={`mt-3 rounded-xl px-4 py-2.5 text-sm font-semibold ${roleMsg.ok ? 'bg-emerald-50 text-emerald-800' : 'bg-red-50 text-red-800'}`}>{t(roleMsg.text)}</p>}
        <div className="mt-3 space-y-2">
          {(stats?.admin_roles || []).map((role) => (
            <div key={role.provider_type} className="flex flex-wrap items-center gap-2 rounded-xl bg-gray-50 px-4 py-3">
              <span className="font-bold text-gray-800">{t(role.label_ar)}</span>
              <span className="text-sm text-gray-500">{t(role.state_label_ar)}</span>
              {role.missing?.length > 0 && (
                <span className="text-xs text-amber-700">{t('النواقص:')} {role.missing.map((m) => t(m.label_ar)).join('، ')}</span>
              )}
              <span className="text-xs text-ink-muted">{t('التالي:')} {t(role.next_action_ar)}</span>
              {role.exists && (
                <button type="button" disabled={roleBusy === role.provider_type}
                  onClick={() => toggleRolePublished(role)}
                  className="ms-auto min-h-11 rounded-xl bg-white px-3 py-2 text-sm font-bold text-blue-700 shadow-sm disabled:opacity-50">
                  {t(role.published ? 'إيقاف النشر' : 'نشر صريح للعامة')}
                </button>
              )}
            </div>
          ))}
        </div>
      </div>

      {/* Charts */}
      <div className="grid gap-6 lg:grid-cols-2">
        <div className="sehaty-interactive rounded-2xl border border-gray-100 bg-white p-6 shadow-sm hover:shadow-md">
          <h3 className="mb-4 text-base font-bold text-gray-900">{t('توزيع المستخدمين حسب الدور')}</h3>
          <ResponsiveContainer width="100%" height={220}>
            <PieChart>
              <Pie data={roleData} dataKey="value" nameKey="name" cx="50%" cy="50%" outerRadius={80} label={({name,value})=>`${name}: ${value}`}>
                {roleData.map((_, i) => <Cell key={i} fill={PIE_COLORS[i % PIE_COLORS.length]} />)}
              </Pie>
              <Tooltip />
            </PieChart>
          </ResponsiveContainer>
        </div>

        <div className="sehaty-interactive rounded-2xl border border-gray-100 bg-white p-6 shadow-sm hover:shadow-md">
          <h3 className="mb-4 text-base font-bold text-gray-900">{t('حالة طلبات الجهات الطبية')}</h3>
          <ResponsiveContainer width="100%" height={220}>
            <BarChart data={providerData} margin={{top:0,right:0,left:-20,bottom:0}}>
              <CartesianGrid strokeDasharray="3 3" stroke="#f0f0f0" />
              <XAxis dataKey="name" tick={{fontSize:11}} />
              <YAxis tick={{fontSize:11}} allowDecimals={false} />
              <Tooltip />
              <Legend wrapperStyle={{fontSize:12}} />
              <Bar dataKey="approved" name={t('معتمد')}   fill="#10B981" radius={[4,4,0,0]} />
              <Bar dataKey="pending"  name={t('بانتظار')} fill="#F59E0B" radius={[4,4,0,0]} />
              <Bar dataKey="rejected" name={t('مرفوض')}  fill="#EF4444" radius={[4,4,0,0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      {renderWindow()}
    </div>
  )
}

// ─── Approvals Section ────────────────────────────────────────────────────────
function ApprovalsSection({ headers, onMessage }) {
  const { t } = useLanguage()
  const [typeFilter, setTypeFilter]     = useState('all')
  const [statusFilter, setStatusFilter] = useState('pending')
  const [providers, setProviders]       = useState([])
  const [loading, setLoading]           = useState(true)
  const [search, setSearch]             = useState('')
  const [reviewNote, setReviewNote]     = useState({})
  const [verifiedNumbers, setVerifiedNumbers] = useState({})
  const [detailProvider, setDetailProvider] = useState(null)

  const [loadError, setLoadError] = useState(null)

  const load = useCallback(async () => {
    setLoading(true)
    setLoadError(null)
    let res
    try {
      const params = new URLSearchParams({ status: statusFilter })
      if (typeFilter !== 'all') params.set('provider_type', typeFilter)
      res = await fetchWithTimeout(`/api/admin/providers?${params}`, { headers })
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      setProviders(await res.json())
    } catch (err) {
      const message = loadErrorMessage('تعذر تحميل الطلبات', res, err)
      setLoadError(message)
      onMessage(message, 'error')
    }
    finally { setLoading(false) }
  }, [typeFilter, statusFilter, headers, onMessage])

  useEffect(() => { load() }, [load])

  const review = async (id, status) => {
    if (status === 'more_information' && !(reviewNote[id] || '').trim()) {
      onMessage(t('اكتب سبب طلب إعادة الرفع/الاستكمال ليظهر للمقدّم'), 'error')
      return false
    }
    const res = await fetch(`/api/admin/providers/${id}/review`, {
      method: 'PATCH',
      headers: { ...headers, 'Content-Type': 'application/json' },
      body: JSON.stringify({ status, review_note: reviewNote[id] || '', ...(verifiedNumbers[id] || {}) }),
    })
    const data = await res.json()
    if (!res.ok) { onMessage(data.message || 'تعذر تحديث الطلب', 'error'); return false }
    onMessage(
      status === 'approved' ? t('✅ تم اعتماد الجهة وتفعيل حسابها')
        : status === 'more_information' ? t('طُلب استكمال/إعادة رفع المستندات من المقدّم')
          : t('❌ تم رفض الطلب'),
      status === 'approved' ? 'success' : 'info')
    load()
    return true
  }

  const openDocument = async (doc, action) => {
    const res = await fetch(`/api/provider-documents/${doc.id}/access`, {
      method: 'POST',
      headers: { ...headers, 'Content-Type': 'application/json' },
      body: JSON.stringify({ action }),
    })
    const data = await res.json().catch(() => ({}))
    if (!res.ok || !data.url) {
      onMessage(data.message || t('تعذر فتح المستند الآن'), 'error')
      return
    }
    window.open(data.url, '_blank', 'noopener,noreferrer')
  }

  const renderDocuments = (provider) => (
    <div className="mt-3 rounded-lg bg-gray-50 px-3 py-2">
      <p className="text-xs font-semibold text-gray-700">{t('مستندات الاعتماد')}</p>
      {provider.admin_warning_ar && (
        <p className="mt-1 text-xs font-medium text-amber-700">
          ⚠️ {t(provider.admin_warning_ar)}
        </p>
      )}
      {provider.documents?.length ? (
        <ul className="mt-1.5 space-y-1.5">
          {provider.documents.map((doc) => (
            <li key={doc.id} className="flex flex-wrap items-center gap-2 text-xs text-gray-600">
              <span className="font-medium">{t(doc.doc_label_ar)}</span>
              <span>{t({ pending: 'قيد المراجعة', approved: 'معتمد', rejected: 'مرفوض', needs_reupload: 'مطلوب إعادة رفعه' }[doc.status] || doc.status)}</span>
              <button type="button" onClick={() => openDocument(doc, 'preview')}
                className="rounded-md bg-white px-2 py-1 font-semibold text-blue-700 ring-1 ring-gray-200 hover:bg-blue-50">
                {t('معاينة')}
              </button>
              <button type="button" onClick={() => openDocument(doc, 'download')}
                className="rounded-md bg-white px-2 py-1 font-semibold text-blue-700 ring-1 ring-gray-200 hover:bg-blue-50">
                {t('تحميل')}
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-1 text-xs text-gray-500">{t('لا مستندات مرفوعة.')}</p>
      )}
      {provider.documents_required && !provider.documents_complete && (
        <p className="mt-1 text-xs font-medium text-red-600">
          {t('المستندات ناقصة — لا يمكن الاعتماد قبل اكتمالها.')}
        </p>
      )}
    </div>
  )

  const filtered = providers.filter(p =>
    !search || p.legal_name?.includes(search) || p.license_number?.includes(search) || p.city?.includes(search)
  )

  return (
    <div className="space-y-5">
      {/* Filters */}
      <div className="rounded-2xl border border-gray-100 bg-white p-4 shadow-sm">
        <div className="flex flex-wrap gap-3">
          {/* Type tabs */}
          <div className="flex flex-wrap gap-1">
            <button
              onClick={() => setTypeFilter('all')}
              className={`rounded-lg px-3 py-1.5 text-sm font-medium transition-colors ${typeFilter==='all' ? 'bg-gray-900 text-white' : 'text-gray-600 hover:bg-gray-100'}`}
            >{t('الكل')}</button>
            {Object.entries(PROVIDER_META).map(([key, meta]) => (
              <button
                key={key}
                onClick={() => setTypeFilter(key)}
                className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium transition-colors ${typeFilter===key ? 'bg-gray-900 text-white' : 'text-gray-600 hover:bg-gray-100'}`}
              >
                <meta.icon className="h-3.5 w-3.5" />{t(meta.label)}
              </button>
            ))}
          </div>

          <div className="flex-1" />

          {/* Status */}
          <div className="flex gap-1 rounded-lg border border-gray-200 p-1">
            {['pending','approved','rejected','more_information'].map(s => (
              <button key={s}
                onClick={() => setStatusFilter(s)}
                className={`rounded-md px-3 py-1 text-sm font-medium transition-colors ${statusFilter===s ? 'bg-blue-600 text-white' : 'text-gray-600 hover:bg-gray-100'}`}
              >{t(STATUS_LABELS[s])}</button>
            ))}
          </div>

          {/* Search */}
          <div className="relative">
            <Search className="absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-muted" />
            <input
              value={search} onChange={e => setSearch(e.target.value)}
              placeholder={t('بحث بالاسم أو الترخيص...')}
              className="rounded-lg border border-gray-200 py-1.5 pr-9 pl-3 text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100 w-52"
            />
          </div>
        </div>
      </div>

      {/* List */}
      <div className="space-y-3">
        {loading && <div className="flex justify-center py-16"><Loader2 className="h-8 w-8 animate-spin text-blue-600" /></div>}
        {!loading && loadError && (
          <div className="rounded-2xl border border-red-200 bg-red-50 p-6 text-center">
            <p className="text-sm font-medium text-red-700">{t(loadError)}</p>
            <Button size="sm" variant="outline" onClick={load} className="mt-3 gap-2">
              <RefreshCw className="h-4 w-4" /> {t('إعادة المحاولة')}
            </Button>
          </div>
        )}
        {!loading && filtered.length === 0 && (
          <div className="rounded-2xl border border-dashed border-gray-200 bg-white p-12 text-center text-ink-muted">
            <CheckCircle2 className="mx-auto h-10 w-10 mb-3 opacity-30" />
            <p className="font-medium">{t('لا توجد طلبات في هذه القائمة')}</p>
          </div>
        )}
        {!loading && filtered.map(provider => {
          const meta = PROVIDER_META[provider.provider_type] || {}
          const Icon = meta.icon || Building2
          return (
            <div
              key={provider.id}
              onClick={(e) => { if (e.target.closest('button, textarea, input, select, a')) return; setDetailProvider(provider) }}
              role="button"
              tabIndex={0}
              onKeyDown={(e) => { if ((e.key === 'Enter' || e.key === ' ') && !e.target.closest('button, textarea, input, select, a')) { e.preventDefault(); setDetailProvider(provider) } }}
              className="sehaty-interactive cursor-pointer rounded-2xl border border-gray-100 bg-white p-5 shadow-sm hover:shadow-lg hover:border-blue-200"
            >
              <div className="flex flex-col gap-4 md:flex-row md:items-start">
                {/* Info */}
                <div className="flex flex-1 items-start gap-4">
                  <div className={`rounded-xl p-3 bg-${meta.color || 'blue'}-50 shrink-0`}>
                    <Icon className={`h-6 w-6 text-${meta.color || 'blue'}-600`} />
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="text-base font-bold text-gray-900">{provider.legal_name}</h3>
                      <Badge status={provider.status} />
                      <span className="rounded-full bg-gray-100 px-2 py-0.5 text-xs text-gray-600">{t(meta.label)}</span>
                    </div>
                    <div className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1 text-sm text-gray-500">
                      {!['doctor', 'nurse'].includes(provider.provider_type)
                        && provider.license_number
                        && !/^(ADMIN-ROLE-|PENDING-)/.test(provider.license_number)
                        && <span>📋 {provider.license_number}</span>}
                      {provider.city && <span>📍 {provider.city}</span>}
                      <span>✉️ {provider.user?.email}</span>
                      {provider.phone && <span>📞 {provider.phone}</span>}
                      {provider.has_precise_location
                        ? <a href={`https://www.google.com/maps?q=${provider.latitude},${provider.longitude}`} target="_blank" rel="noopener noreferrer" className="font-medium text-emerald-600 hover:underline">🎯 {t('الموقع الدقيق محدد')}</a>
                        : <span className="font-medium text-amber-600">🎯 {t('الموقع الدقيق غير محدد')}</span>}
                    </div>
                    {provider.effective_status?.reason_ar && (
                      <p className="mt-1 text-xs text-gray-500">
                        {provider.effective_status.visible
                          ? t('ظاهر للمرضى') : t('مش ظاهر للمرضى')}
                        {' — '}{t(provider.effective_status.reason_ar)}
                        {provider.home_care_receiving
                          && !provider.home_care_receiving.receiving
                          ? ` · ${t('الزيارة المنزلية')}: ${t(provider.home_care_receiving.reason_ar)}`
                          : ''}
                      </p>
                    )}
                    {provider.review_note && (
                      <p className="mt-2 text-xs text-ink-muted bg-gray-50 rounded-lg px-3 py-2">
                        <span className="font-medium">{t('ملاحظة الاعتماد:')}</span> {provider.review_note}
                      </p>
                    )}
                    {renderDocuments(provider)}
                    {provider.reviewed_at && (
                      <p className="mt-1 text-xs text-ink-muted">
                        {t('تمت المراجعة: {date}', { date: new Date(provider.reviewed_at).toLocaleDateString(document.documentElement.lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn') })}
                      </p>
                    )}
                  </div>
                </div>

                {/* Actions */}
                {['pending', 'more_information'].includes(statusFilter) && (
                  <div className="flex flex-col gap-2 shrink-0 md:w-64">
                    {['doctor', 'nurse'].includes(provider.provider_type) && (
                      <div className="space-y-1">
                        <p className="text-xs text-gray-500">{t('أرقام موثقة من المستندات (اختياري — للإدارة فقط، لا تظهر للعامة)')}</p>
                        {[['verified_license_number', 'رقم الترخيص الموثق'], ['verified_syndicate_number', 'الرقم النقابي الموثق'], ['verified_national_id', 'رقم الهوية الموثق']].map(([field, label]) => (
                          <input key={field} dir="ltr" placeholder={t(label)}
                            value={verifiedNumbers[provider.id]?.[field] ?? provider[field] ?? ''}
                            onChange={e => setVerifiedNumbers(prev => ({ ...prev, [provider.id]: { ...(prev[provider.id] || {}), [field]: e.target.value } }))}
                            className="w-full rounded-lg border border-gray-200 p-2 text-sm outline-none focus:border-blue-400" />
                        ))}
                      </div>
                    )}
                    <textarea
                      rows={2}
                      placeholder={t('ملاحظة/سبب إعادة الرفع (إلزامي عند طلب الاستكمال)...')}
                      value={reviewNote[provider.id] || ''}
                      onChange={e => setReviewNote(prev => ({...prev, [provider.id]: e.target.value}))}
                      className="w-full rounded-lg border border-gray-200 p-2 text-sm resize-none outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
                    />
                    <div className="flex gap-2">
                      <Button className="flex-1 bg-emerald-600 hover:bg-emerald-700 text-white" size="sm" onClick={() => review(provider.id, 'approved')}>
                        <CheckCircle2 className="ml-1 h-4 w-4" /> {t('اعتماد')}
                      </Button>
                      <Button className="flex-1" variant="outline" size="sm" onClick={() => review(provider.id, 'rejected')}>
                        <XCircle className="ml-1 h-4 w-4 text-red-500" /> {t('رفض')}
                      </Button>
                    </div>
                    <Button variant="outline" size="sm" onClick={() => review(provider.id, 'more_information')}>
                      {t('طلب استكمال المعلومات')}
                    </Button>
                  </div>
                )}
              </div>
            </div>
          )
        })}
      </div>

      {/* نافذة عائمة بتفاصيل الجهة — نفس إجراءات الاعتماد */}
      {detailProvider && (() => {
        const meta = PROVIDER_META[detailProvider.provider_type] || {}
        const Icon = meta.icon || Building2
        const isPending = ['pending', 'more_information'].includes(detailProvider.status)
        return (
          <FloatingWindow
            title={detailProvider.legal_name}
            icon={Icon}
            onClose={() => setDetailProvider(null)}
            footer={isPending ? (
              <div className="space-y-2">
                <textarea
                  rows={2}
                  placeholder={t('ملاحظة/سبب إعادة الرفع (إلزامي عند طلب الاستكمال)...')}
                  value={reviewNote[detailProvider.id] || ''}
                  onChange={e => setReviewNote(prev => ({ ...prev, [detailProvider.id]: e.target.value }))}
                  className="w-full rounded-lg border border-gray-200 p-2 text-sm resize-none outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
                />
                <div className="flex gap-2">
                  <Button className="flex-1 bg-emerald-600 hover:bg-emerald-700 text-white" size="sm" onClick={() => { review(detailProvider.id, 'approved'); setDetailProvider(null) }}>
                    <CheckCircle2 className="ml-1 h-4 w-4" /> {t('اعتماد')}
                  </Button>
                  <Button className="flex-1" variant="outline" size="sm" onClick={() => { review(detailProvider.id, 'rejected'); setDetailProvider(null) }}>
                    <XCircle className="ml-1 h-4 w-4 text-red-500" /> {t('رفض')}
                  </Button>
                  <Button variant="outline" size="sm" onClick={() => { review(detailProvider.id, 'more_information'); setDetailProvider(null) }}>
                    {t('استكمال المعلومات')}
                  </Button>
                </div>
              </div>
            ) : null}
          >
            <div className="space-y-3">
              <div className="flex flex-wrap items-center gap-2">
                <Badge status={detailProvider.status} />
                <span className="rounded-full bg-gray-100 px-2 py-0.5 text-xs text-gray-600">{t(meta.label)}</span>
              </div>
              <dl className="space-y-2 text-sm">
                {!['doctor', 'nurse'].includes(detailProvider.provider_type) && <div className="flex justify-between gap-4 rounded-xl bg-gray-50 px-4 py-2.5"><dt className="text-gray-500">{t('رقم الترخيص')}</dt><dd className="font-semibold text-gray-900">{detailProvider.license_number || '—'}</dd></div>}
                <div className="flex justify-between gap-4 rounded-xl bg-gray-50 px-4 py-2.5"><dt className="text-gray-500">{t('المدينة')}</dt><dd className="font-semibold text-gray-900">{detailProvider.city || '—'}</dd></div>
                <div className="flex justify-between gap-4 rounded-xl bg-gray-50 px-4 py-2.5"><dt className="text-gray-500">{t('البريد الإلكتروني')}</dt><dd className="font-semibold text-gray-900 break-all">{detailProvider.user?.email || '—'}</dd></div>
                {detailProvider.phone && <div className="flex justify-between gap-4 rounded-xl bg-gray-50 px-4 py-2.5"><dt className="text-gray-500">{t('الهاتف')}</dt><dd className="font-semibold text-gray-900" dir="ltr">{detailProvider.phone}</dd></div>}
                {detailProvider.reviewed_at && <div className="flex justify-between gap-4 rounded-xl bg-gray-50 px-4 py-2.5"><dt className="text-gray-500">{t('تمت المراجعة')}</dt><dd className="font-semibold text-gray-900">{new Date(detailProvider.reviewed_at).toLocaleDateString(document.documentElement.lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn')}</dd></div>}
              </dl>
              {detailProvider.review_note && (
                <p className="text-xs text-gray-500 bg-gray-50 rounded-lg px-3 py-2">
                  <span className="font-medium">{t('ملاحظة الاعتماد:')}</span> {detailProvider.review_note}
                </p>
              )}
              {renderDocuments(detailProvider)}
            </div>
          </FloatingWindow>
        )
      })()}
    </div>
  )
}

// ─── Users Section ────────────────────────────────────────────────────────────
function UsersSection({ headers, onMessage }) {
  const { t } = useLanguage()
  const { user: currentUser } = useAuth()
  const [users, setUsers] = useState([])
  const [loading, setLoading] = useState(true)
  const [search, setSearch] = useState('')
  const [roleFilter, setRole] = useState('all')
  const [loadError, setLoadError] = useState(null)
  const [showCreate, setShowCreate] = useState(false)
  const [creating, setCreating] = useState(false)
  const [temporaryPassword, setTemporaryPassword] = useState('')
  const [createForm, setCreateForm] = useState({ name: '', email: '', phone: '', role: 'patient', password: '' })
  const [passwordTarget, setPasswordTarget] = useState(null)
  const [passwordForm, setPasswordForm] = useState({ new_password: '', confirm_password: '' })
  const [savingPassword, setSavingPassword] = useState(false)
  const [deleteTarget, setDeleteTarget] = useState(null)
  const [deleteImpact, setDeleteImpact] = useState(null)
  const [deleteStep, setDeleteStep] = useState(1)
  const [deleteAck, setDeleteAck] = useState(false)
  const [deleteConfirmation, setDeleteConfirmation] = useState('')
  const [deleting, setDeleting] = useState(false)

  const ROLE_LABELS_MAP = {
    patient: 'مريض', doctor: 'طبيب', pharmacy: 'صيدلية', lab: 'معمل',
    radiology_center: 'مركز أشعة', hospital: 'مستشفى', blood_bank: 'بنك دم',
    nurse: 'ممرض', admin: 'مدير', super_admin: 'مدير عام',
  }
  const panelStyle = { background: 'var(--surface)', color: 'var(--text)', borderColor: 'var(--border)' }
  const inputStyle = { background: 'var(--surface)', color: 'var(--text)', borderColor: 'var(--border)' }
  const mutedStyle = { color: 'var(--text-muted)' }

  const load = useCallback(async () => {
    setLoading(true)
    setLoadError(null)
    let res
    try {
      res = await fetchWithTimeout('/api/admin/users', { headers })
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      setUsers(await res.json())
    } catch (err) {
      const message = loadErrorMessage('تعذر تحميل المستخدمين', res, err)
      setLoadError(message)
      onMessage(message, 'error')
    } finally { setLoading(false) }
  }, [headers, onMessage])
  useEffect(() => { load() }, [load])

  const toggle = async (user) => {
    const res = await fetch(`/api/admin/users/${user.id}/status`, {
      method: 'PATCH',
      headers: { ...headers, 'Content-Type': 'application/json' },
      body: JSON.stringify({ is_active: !user.is_active }),
    })
    if (res.ok) {
      onMessage(user.is_active ? t('تم تعطيل الحساب') : t('تم تفعيل الحساب'), 'success')
      load()
    } else {
      const d = await res.json().catch(() => ({}))
      onMessage(d.message || 'تعذر تحديث الحساب', 'error')
    }
  }

  const createUser = async (event) => {
    event.preventDefault()
    setCreating(true)
    setTemporaryPassword('')
    try {
      const payload = { ...createForm }
      if (!payload.password) delete payload.password
      const res = await fetch('/api/admin/users', {
        method: 'POST',
        headers: { ...headers, 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      })
      const data = await res.json().catch(() => ({}))
      if (!res.ok) throw new Error(data.message || 'تعذر إنشاء المستخدم')
      onMessage(data.message || 'تم إنشاء المستخدم', 'success')
      setCreateForm({ name: '', email: '', phone: '', role: 'patient', password: '' })
      if (data.temporary_password) setTemporaryPassword(data.temporary_password)
      else setShowCreate(false)
      load()
    } catch (err) {
      onMessage(err.message, 'error')
    } finally { setCreating(false) }
  }

  const passwordScore = (value) => [
    value.length >= 10,
    /[A-Za-z]/.test(value),
    /\d/.test(value),
    /[^A-Za-z0-9]/.test(value),
    value.length >= 14,
  ].filter(Boolean).length

  const savePassword = async (event) => {
    event.preventDefault()
    if (!passwordTarget) return
    setSavingPassword(true)
    try {
      const res = await fetch(`/api/admin/users/${passwordTarget.id}/password`, {
        method: 'PATCH',
        headers: { ...headers, 'Content-Type': 'application/json' },
        body: JSON.stringify(passwordForm),
      })
      const data = await res.json().catch(() => ({}))
      if (!res.ok) throw new Error(data.message || 'تعذر تغيير كلمة المرور')
      onMessage(data.message, 'success')
      setPasswordTarget(null)
      setPasswordForm({ new_password: '', confirm_password: '' })
    } catch (err) {
      onMessage(err.message, 'error')
    } finally { setSavingPassword(false) }
  }

  const openDelete = async (user) => {
    setDeleteTarget(user)
    setDeleteImpact(null)
    setDeleteStep(1)
    setDeleteAck(false)
    setDeleteConfirmation('')
    try {
      const res = await fetch(`/api/admin/users/${user.id}/deletion-impact`, { headers })
      const data = await res.json().catch(() => ({}))
      if (!res.ok) throw new Error(data.message || 'تعذر حساب أثر الحذف')
      setDeleteImpact(data)
    } catch (err) {
      onMessage(err.message, 'error')
      setDeleteTarget(null)
    }
  }

  const deleteUser = async () => {
    if (!deleteTarget) return
    setDeleting(true)
    try {
      const res = await fetch(`/api/admin/users/${deleteTarget.id}`, {
        method: 'DELETE',
        headers: { ...headers, 'Content-Type': 'application/json' },
        body: JSON.stringify({
          confirmation: deleteConfirmation,
          acknowledge_linked_data: deleteAck,
        }),
      })
      const data = await res.json().catch(() => ({}))
      if (!res.ok) throw new Error(data.message || 'تعذر حذف الحساب')
      onMessage(data.message, 'success')
      setDeleteTarget(null)
      load()
    } catch (err) {
      onMessage(err.message, 'error')
    } finally { setDeleting(false) }
  }

  const filtered = users.filter(u => {
    const matchRole = roleFilter === 'all' || u.user_type === roleFilter
    const haystack = `${u.email || ''} ${u.username || ''} ${u.provider?.legal_name || ''}`.toLowerCase()
    return matchRole && (!search || haystack.includes(search.toLowerCase()))
  })

  const modalShell = (title, onClose, children) => (
    <div className="fixed inset-0 z-50 flex items-end justify-center p-0 sm:items-center sm:p-4" role="dialog" aria-modal="true" aria-label={t(title)}>
      <button type="button" aria-label={t('إغلاق')} className="absolute inset-0 bg-black/50" onClick={onClose} />
      <div className="relative max-h-[92vh] w-full max-w-lg overflow-y-auto rounded-t-3xl border p-5 shadow-2xl sm:rounded-3xl" style={panelStyle}>
        <div className="mb-4 flex items-center justify-between gap-3">
          <h3 className="text-lg font-bold">{t(title)}</h3>
          <button type="button" onClick={onClose} aria-label={t('إغلاق')} className="rounded-full border p-2" style={inputStyle}><X className="h-4 w-4" /></button>
        </div>
        {children}
      </div>
    </div>
  )

  const field = (label, control, hint) => (
    <label className="block space-y-1.5 text-sm font-medium">
      <span>{t(label)}</span>
      {control}
      {hint && <span className="block text-xs font-normal" style={mutedStyle}>{t(hint)}</span>}
    </label>
  )
  const inputClass = 'w-full rounded-xl border px-3 py-2.5 text-sm outline-none focus:ring-2'

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-lg font-bold">{t('المستخدمون')}</h3>
          <p className="text-sm" style={mutedStyle}>{t('إضافة مستخدم وتعيين دوره مباشرة، أو تغيير كلمة سره، أو حذف حسابه.')}</p>
        </div>
        <Button onClick={() => { setTemporaryPassword(''); setShowCreate(true) }} className="gap-2">
          <UserPlus className="h-4 w-4" /> {t('إضافة مستخدم')}
        </Button>
      </div>

      <div className="rounded-2xl border p-4 shadow-sm" style={panelStyle}>
        <div className="flex flex-wrap gap-3">
          <div className="flex flex-wrap gap-1">
            {['all', ...Object.keys(ROLE_LABELS_MAP)].map(r => (
              <button key={r} type="button" onClick={() => setRole(r)}
                className="rounded-lg px-3 py-1.5 text-xs font-medium"
                style={roleFilter === r
                  ? { background: 'var(--brand)', color: 'var(--brand-contrast)' }
                  : { color: 'var(--text-muted)' }}>
                {t(r === 'all' ? 'الكل' : ROLE_LABELS_MAP[r])}
              </button>
            ))}
          </div>
          <div className="flex-1" />
          <div className="relative w-full sm:w-64">
            <Search className="absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2" style={mutedStyle} />
            <input value={search} onChange={e => setSearch(e.target.value)}
              placeholder={t('بحث بالبريد أو الاسم...')}
              className="w-full rounded-lg border py-2 pr-9 pl-3 text-sm outline-none" style={inputStyle} />
          </div>
        </div>
      </div>

      {!loading && loadError && (
        <div className="rounded-2xl border p-6 text-center" style={{ background: 'var(--danger-surface)', borderColor: 'var(--danger)', color: 'var(--danger)' }}>
          <p className="text-sm font-medium">{t(loadError)}</p>
          <Button size="sm" variant="outline" onClick={load} className="mt-3 gap-2">
            <RefreshCw className="h-4 w-4" /> {t('إعادة المحاولة')}
          </Button>
        </div>
      )}

      <div className="overflow-hidden rounded-2xl border shadow-sm" style={panelStyle}>
        {loading ? (
          <div className="flex justify-center py-16"><Loader2 className="h-8 w-8 animate-spin" style={{ color: 'var(--brand)' }} /></div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-right text-sm [&_td]:break-words [&_th]:break-words">
              <thead className="border-b" style={{ borderColor: 'var(--border)', background: 'var(--surface-2)' }}>
                <tr>
                  <th className="px-5 py-3 font-semibold">{t('المستخدم')}</th>
                  <th className="px-5 py-3 font-semibold">{t('الدور')}</th>
                  <th className="px-5 py-3 font-semibold">{t('الحالة')}</th>
                  <th className="px-5 py-3 font-semibold">{t('آخر دخول')}</th>
                  <th className="px-5 py-3 font-semibold">{t('إجراء')}</th>
                </tr>
              </thead>
              <tbody>
                {filtered.length === 0 && (
                  <tr><td colSpan={5} className="py-12 text-center" style={mutedStyle}>{t('لا توجد نتائج')}</td></tr>
                )}
                {filtered.map(u => (
                  <tr key={u.id} className="border-b last:border-0" style={{ borderColor: 'var(--border)' }}>
                    <td className="px-5 py-3">
                      <div className="break-words font-semibold leading-snug">{u.provider?.legal_name || u.username || '—'}</div>
                      <div className="break-all text-xs leading-snug" style={mutedStyle} title={u.email || ''}>{u.email}</div>
                      {u.must_change_password && <div className="mt-1 text-xs font-medium" style={{ color: 'var(--danger)' }}>{t('بانتظار تغيير كلمة السر المؤقتة')}</div>}
                    </td>
                    <td className="px-5 py-3">
                      <span className="rounded-full px-2.5 py-0.5 text-xs font-medium" style={{ background: 'var(--surface-2)', color: 'var(--text)' }}>
                        {t(ROLE_LABELS_MAP[u.user_type] || u.user_type)}
                      </span>
                    </td>
                    <td className="px-5 py-3">
                      <span className="inline-flex items-center gap-1 text-xs font-semibold" style={{ color: u.is_active ? 'var(--success)' : 'var(--danger)' }}>
                        {u.is_active ? <><UserCheck className="h-3.5 w-3.5" />{t('نشط')}</> : <><UserX className="h-3.5 w-3.5" />{t('معطل')}</>}
                      </span>
                    </td>
                    <td className="px-5 py-3 text-xs" style={mutedStyle}>
                      {u.last_login ? new Date(u.last_login).toLocaleDateString(document.documentElement.lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn') : '—'}
                    </td>
                    <td className="px-5 py-3">
                      <div className="flex flex-wrap items-center gap-2">
                        <Button size="sm" variant="outline" disabled={u.id === currentUser?.id}
                          onClick={() => toggle(u)}
                          style={{ color: u.is_active ? 'var(--danger)' : 'var(--success)', borderColor: 'var(--border)', background: 'var(--surface)' }}>
                          {t(u.is_active ? 'تعطيل' : 'تفعيل')}
                        </Button>
                        <button type="button" title={t('تغيير كلمة المرور')} aria-label={t('تغيير كلمة المرور')}
                          onClick={() => { setPasswordTarget(u); setPasswordForm({ new_password: '', confirm_password: '' }) }}
                          className="rounded-lg border p-2" style={inputStyle}>
                          <KeyRound className="h-4 w-4" />
                        </button>
                        <button type="button" title={t('حذف الحساب')} aria-label={t('حذف الحساب')}
                          disabled={u.id === currentUser?.id}
                          onClick={() => openDelete(u)}
                          className="rounded-lg border p-2 disabled:opacity-40"
                          style={{ color: 'var(--danger)', borderColor: 'var(--danger)', background: 'var(--danger-surface)' }}>
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="border-t px-5 py-3 text-xs" style={{ borderColor: 'var(--border)', ...mutedStyle }}>
          {t('{shown} مستخدم من أصل {total}', { shown: filtered.length, total: users.length })}
        </div>
      </div>

      {showCreate && modalShell('إضافة مستخدم', () => setShowCreate(false), temporaryPassword ? (
        <div className="space-y-4">
          <div className="rounded-2xl border p-4" style={{ background: 'var(--success-surface)', borderColor: 'var(--success)', color: 'var(--text)' }}>
            <p className="font-bold">{t('تم إنشاء المستخدم')}</p>
            <p className="mt-1 text-sm">{t('كلمة السر المؤقتة تظهر مرة واحدة فقط. انسخها وسلّمها للمستخدم بأمان، وسيُطلب منه تغييرها عند أول دخول.')}</p>
            <div className="mt-3 flex items-center gap-2">
              <code className="min-w-0 flex-1 break-all rounded-xl border px-3 py-2 text-center font-bold" style={inputStyle} dir="ltr">{temporaryPassword}</code>
              <button type="button" className="rounded-xl border p-2.5" style={inputStyle} aria-label={t('نسخ كلمة السر المؤقتة')}
                onClick={async () => { try { if (!navigator.clipboard) throw new Error('no clipboard'); await navigator.clipboard.writeText(temporaryPassword); onMessage(t('تم نسخ كلمة السر المؤقتة'), 'success') } catch { onMessage(t('تعذر النسخ التلقائي — انسخ كلمة السر يدويًا'), 'error') } }}>
                <Copy className="h-4 w-4" />
              </button>
            </div>
          </div>
          <Button className="w-full" onClick={() => { setTemporaryPassword(''); setShowCreate(false) }}>{t('تم')}</Button>
        </div>
      ) : (
        <form onSubmit={createUser} className="space-y-4">
          {field('الاسم', <input required value={createForm.name} onChange={e => setCreateForm({ ...createForm, name: e.target.value })} className={inputClass} style={inputStyle} />)}
          {field('البريد الإلكتروني', <input required type="email" dir="ltr" value={createForm.email} onChange={e => setCreateForm({ ...createForm, email: e.target.value })} className={inputClass} style={inputStyle} />)}
          {field('رقم الهاتف', <input type="tel" dir="ltr" value={createForm.phone} onChange={e => setCreateForm({ ...createForm, phone: e.target.value })} className={inputClass} style={inputStyle} />)}
          {field('الدور', (
            <select value={createForm.role} onChange={e => setCreateForm({ ...createForm, role: e.target.value })} className={inputClass} style={inputStyle}>
              {Object.entries(ROLE_LABELS_MAP).map(([value, label]) => <option key={value} value={value}>{t(label)}</option>)}
            </select>
          ), 'يُعيّن الدور مباشرة ومعتمدًا من المدير العام.')}
          {field('كلمة سر مؤقتة (اختياري)', <input type="password" autoComplete="new-password" value={createForm.password} onChange={e => setCreateForm({ ...createForm, password: e.target.value })} className={inputClass} style={inputStyle} />,
            'اتركها فارغة لتوليد كلمة سر آمنة تظهر مرة واحدة. 10 أحرف على الأقل مع حرف ورقم.')}
          <Button type="submit" disabled={creating} className="w-full gap-2">
            {creating && <Loader2 className="h-4 w-4 animate-spin" />} {t('إنشاء المستخدم')}
          </Button>
        </form>
      ))}

      {passwordTarget && modalShell('تغيير كلمة المرور', () => setPasswordTarget(null), (
        <form onSubmit={savePassword} className="space-y-4">
          <p className="text-sm" style={mutedStyle}>{passwordTarget.email}</p>
          {field('كلمة المرور الجديدة', <input required type="password" autoComplete="new-password" value={passwordForm.new_password} onChange={e => setPasswordForm({ ...passwordForm, new_password: e.target.value })} className={inputClass} style={inputStyle} />)}
          <div aria-label={t('قوة كلمة المرور')}>
            <div className="flex gap-1">
              {[1, 2, 3, 4, 5].map(step => (
                <span key={step} className="h-2 flex-1 rounded-full" style={{ background: step <= passwordScore(passwordForm.new_password) ? 'var(--success)' : 'var(--border)' }} />
              ))}
            </div>
            <p className="mt-1 text-xs" style={mutedStyle}>{t('10 أحرف على الأقل مع حرف ورقم، والأقوى بإضافة رمز وطول أكبر.')}</p>
          </div>
          {field('تأكيد كلمة المرور', <input required type="password" autoComplete="new-password" value={passwordForm.confirm_password} onChange={e => setPasswordForm({ ...passwordForm, confirm_password: e.target.value })} className={inputClass} style={inputStyle} />)}
          <p className="rounded-xl border p-3 text-sm" style={{ background: 'var(--surface-2)', borderColor: 'var(--border)' }}>
            {t('ستُبطل جلسات المستخدم القديمة، وسيُطلب منه تغيير كلمة السر عند أول دخول.')}
          </p>
          <Button type="submit" disabled={savingPassword} className="w-full gap-2">
            {savingPassword && <Loader2 className="h-4 w-4 animate-spin" />} {t('حفظ كلمة المرور الجديدة')}
          </Button>
        </form>
      ))}

      {deleteTarget && modalShell('حذف الحساب', () => setDeleteTarget(null), !deleteImpact ? (
        <div className="flex justify-center py-10"><Loader2 className="h-8 w-8 animate-spin" style={{ color: 'var(--brand)' }} /></div>
      ) : deleteStep === 1 ? (
        <div className="space-y-4">
          <div className="rounded-2xl border p-4" style={{ background: 'var(--danger-surface)', borderColor: 'var(--danger)' }}>
            <p className="font-bold" style={{ color: 'var(--danger)' }}>{deleteTarget.email}</p>
            <p className="mt-2 text-sm leading-7">{t(deleteImpact.warning)}</p>
          </div>
          <ul className="space-y-2 text-sm">
            {[
              ['المواعيد', deleteImpact.impact.appointments],
              ['الاستشارات', deleteImpact.impact.consultations],
              ['طلبات التحاليل والأشعة', (deleteImpact.impact.lab_requests || 0) + (deleteImpact.impact.radiology_requests || 0)],
              ['طلبات الأدوية والوصفات', (deleteImpact.impact.pharmacy_orders || 0) + (deleteImpact.impact.prescriptions || 0)],
              ['الجلسات التي ستُلغى', deleteImpact.impact.sessions],
            ].map(([label, value]) => (
              <li key={label} className="flex justify-between rounded-xl border px-3 py-2" style={{ borderColor: 'var(--border)' }}>
                <span>{t(label)}</span><strong>{value || 0}</strong>
              </li>
            ))}
          </ul>
          <label className="flex items-start gap-2 text-sm">
            <input type="checkbox" checked={deleteAck} onChange={e => setDeleteAck(e.target.checked)} className="mt-1" />
            <span>{t('راجعت أثر الحذف وأفهم أن السجلات المرتبطة ستبقى من دون بيانات تعريفية.')}</span>
          </label>
          <Button disabled={!deleteAck} className="w-full" onClick={() => setDeleteStep(2)}>{t('متابعة الحذف')}</Button>
        </div>
      ) : (
        <div className="space-y-4">
          <p className="text-sm leading-7">{t('للتأكيد النهائي اكتب «حذف» أو بريد المستخدم. لا يمكن التراجع بعد التنفيذ.')}</p>
          {field('تأكيد الحذف', <input value={deleteConfirmation} onChange={e => setDeleteConfirmation(e.target.value)} className={inputClass} style={inputStyle} />)}
          <div className="flex gap-2">
            <Button variant="outline" className="flex-1" onClick={() => setDeleteStep(1)}>{t('رجوع')}</Button>
            <button type="button" disabled={deleting || !['حذف', deleteTarget.email].includes(deleteConfirmation.trim())}
              onClick={deleteUser}
              className="flex flex-1 items-center justify-center gap-2 rounded-xl px-4 py-2.5 text-sm font-bold disabled:opacity-40"
              style={{ background: 'var(--danger-solid)', color: 'var(--brand-contrast)' }}>
              {deleting && <Loader2 className="h-4 w-4 animate-spin" />} <Trash2 className="h-4 w-4" /> {t('حذف الحساب نهائيًا')}
            </button>
          </div>
        </div>
      ))}
    </div>
  )
}

// ─── Audit Log Section ────────────────────────────────────────────────────────
function AuditSection({ headers }) {
  const { t } = useLanguage()
  const [logs, setLogs]       = useState([])
  const [loading, setLoading] = useState(true)
  const [detailLog, setDetailLog] = useState(null)

  useEffect(() => {
    const load = async () => {
      try {
        const res = await fetch('/api/admin/audit-logs', { headers })
        if (!res.ok) return
        setLogs(await res.json())
      } catch { /* silent */ }
      finally { setLoading(false) }
    }
    load()
  }, [headers])

  const ACTION_ICON = {
    provider_approved: '✅',
    provider_rejected: '❌',
    user_status_changed: '👤',
    user_registration: '📋',
    user_logout: '🚪',
  }

  return (
    <div className="rounded-2xl border border-gray-100 bg-white shadow-sm overflow-hidden">
      <div className="border-b border-gray-100 px-6 py-4">
        <h2 className="text-base font-bold text-gray-900">{t('سجل نشاط الإدارة')}</h2>
        <p className="text-sm text-gray-500">{t('يُحذف سجل نشاط الإدارة تلقائيًا بعد 24 ساعة من كل إجراء')}</p>
      </div>
      {loading ? (
        <div className="flex justify-center py-16"><Loader2 className="h-8 w-8 animate-spin text-blue-600" /></div>
      ) : logs.length === 0 ? (
        <div className="py-16 text-center text-ink-muted">
          <FileText className="mx-auto h-10 w-10 mb-3 opacity-30" />
          <p>{t('لا يوجد سجل نشاط بعد')}</p>
        </div>
      ) : (
        <div className="divide-y divide-gray-50">
          {logs.map(log => (
            <div
              key={log.id}
              onClick={() => setDetailLog(log)}
              role="button"
              tabIndex={0}
              onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setDetailLog(log) } }}
              className="sehaty-interactive flex cursor-pointer items-start gap-4 px-6 py-4 hover:bg-gray-50/50"
            >
              <span className="text-xl shrink-0 mt-0.5">{ACTION_ICON[log.action] || '📌'}</span>
              <div className="flex-1 min-w-0">
                <p className="text-sm font-medium text-gray-900">{t(log.description)}</p>
                <p className="mt-0.5 text-xs text-gray-500">{log.user_email} · {log.action}</p>
              </div>
              <time className="text-xs text-ink-muted shrink-0">
                {log.created_at ? `${formatCairoDateTime(log.created_at, document.documentElement.lang)} ${t('بتوقيت القاهرة')}` : '—'}
              </time>
            </div>
          ))}
        </div>
      )}
      {detailLog && (
        <FloatingWindow title={t('تفاصيل الإجراء')} icon={FileText} onClose={() => setDetailLog(null)}>
          <div className="space-y-3">
            <p className="text-sm font-medium text-gray-900">{t(detailLog.description)}</p>
            <dl className="space-y-2 text-sm">
              <div className="flex justify-between gap-4 rounded-xl bg-gray-50 px-4 py-2.5"><dt className="text-gray-500">{t('الإجراء')}</dt><dd className="font-semibold text-gray-900">{detailLog.action}</dd></div>
              <div className="flex justify-between gap-4 rounded-xl bg-gray-50 px-4 py-2.5"><dt className="text-gray-500">{t('المستخدم')}</dt><dd className="font-semibold text-gray-900 break-all">{detailLog.user_email || '—'}</dd></div>
              {detailLog.resource && <div className="flex justify-between gap-4 rounded-xl bg-gray-50 px-4 py-2.5"><dt className="text-gray-500">{t('المورد')}</dt><dd className="font-semibold text-gray-900">{detailLog.resource}{detailLog.resource_id ? ` #${detailLog.resource_id}` : ''}</dd></div>}
              <div className="flex justify-between gap-4 rounded-xl bg-gray-50 px-4 py-2.5"><dt className="text-gray-500">{t('الوقت')}</dt><dd className="font-semibold text-gray-900">{detailLog.created_at ? `${formatCairoDateTime(detailLog.created_at, document.documentElement.lang)} ${t('بتوقيت القاهرة')}` : '—'}</dd></div>
              {detailLog.ip_address && <div className="flex justify-between gap-4 rounded-xl bg-gray-50 px-4 py-2.5"><dt className="text-gray-500">{t('عنوان IP')}</dt><dd className="font-semibold text-gray-900" dir="ltr">{detailLog.ip_address}</dd></div>}
              {typeof detailLog.success === 'boolean' && <div className="flex justify-between gap-4 rounded-xl bg-gray-50 px-4 py-2.5"><dt className="text-gray-500">{t('النتيجة')}</dt><dd className={`font-semibold ${detailLog.success ? 'text-emerald-600' : 'text-red-600'}`}>{t(detailLog.success ? 'ناجح' : 'فاشل')}</dd></div>}
              {detailLog.error_message && <div className="rounded-xl bg-red-50 px-4 py-2.5 text-sm text-red-700">{t(detailLog.error_message)}</div>}
            </dl>
            {(detailLog.old_values || detailLog.new_values) && (
              <div className="space-y-2">
                {detailLog.old_values && <div><p className="mb-1 text-xs font-semibold text-gray-500">{t('القيم السابقة')}</p><pre className="max-h-32 overflow-auto rounded-xl bg-gray-50 p-3 text-xs text-gray-700" dir="ltr">{JSON.stringify(detailLog.old_values, null, 2)}</pre></div>}
                {detailLog.new_values && <div><p className="mb-1 text-xs font-semibold text-gray-500">{t('القيم الجديدة')}</p><pre className="max-h-32 overflow-auto rounded-xl bg-gray-50 p-3 text-xs text-gray-700" dir="ltr">{JSON.stringify(detailLog.new_values, null, 2)}</pre></div>}
              </div>
            )}
          </div>
        </FloatingWindow>
      )}
    </div>
  )
}

// ─── AI Assistant Section (دفعة 2) ────────────────────────────────────────────
// أرقام مقاسة فعلياً آخر 7 أيام فقط؛ «غير مقاس» حيث لا بيانات، ولا قيمة
// مفتاح ولا نصوص مستخدمين في هذه اللوحة.
function AISection({ headers }) {
  const { t } = useLanguage()
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    setLoading(true); setError('')
    try {
      const res = await fetchWithTimeout('/api/admin/ai/overview', { headers })
      if (!res.ok) throw new Error(loadErrorMessage('تعذر تحميل حالة المساعد الذكي', res))
      setData(await res.json())
    } catch (err) {
      setError(err.message || translateText('تعذر تحميل حالة المساعد الذكي'))
    } finally { setLoading(false) }
  }, [headers])

  useEffect(() => { load() }, [load])

  if (loading) return <div className="flex justify-center py-16"><Loader2 className="h-8 w-8 animate-spin text-blue-600" /></div>
  if (error) return <div className="rounded-2xl border border-red-200 bg-red-50 p-6 text-red-800"><p className="font-semibold">{error}</p><Button size="sm" variant="outline" onClick={load} className="mt-3">{t('إعادة المحاولة')}</Button></div>
  if (!data) return null

  const measured = value => (value === null || value === undefined || value === 'غير مقاس') ? t('غير مقاس') : value
  const runs = data.runs || {}
  const safety = data.safety_events?.by_type || {}
  const quota = data.quota_usage || {}
  const quotaTotals = quota.totals || {}

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-gray-500">{t(data.note || 'أرقام مقاسة فعلياً آخر 7 أيام؛ «غير مقاس» حيث لا بيانات.')}</p>
        <Button size="sm" variant="outline" onClick={load} className="gap-2"><RefreshCw className="h-4 w-4" />{t('تحديث')}</Button>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard label="تشغيلات آخر 7 أيام" value={runs.measured ? runs.total : t('غير مقاس')} icon={Bot} />
        <StatCard label="ناجحة / فاشلة" value={runs.measured ? `${runs.success} / ${runs.failure}` : t('غير مقاس')} icon={CheckCircle2} tone="green" />
        <StatCard label="نسبة النجاح" value={typeof runs.success_rate === 'number' ? `${Math.round(runs.success_rate * 100)}%` : t('غير مقاس')} icon={TrendingUp} tone="indigo" />
        <StatCard label="متوسط الزمن (مللي ثانية)" value={measured(runs.avg_latency_ms)} icon={Clock3} tone="amber" />
      </div>

      <section className="rounded-2xl border border-gray-100 bg-white p-5 shadow-sm">
        <h2 className="mb-3 font-bold text-gray-900">{t('حالة المحركات')}</h2>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[640px] text-right text-sm [&_td]:break-words [&_th]:break-words">
            <thead><tr className="border-b border-gray-100 text-xs text-gray-500"><th className="p-2">{t('المزود')}</th><th className="p-2">{t('الموديل')}</th><th className="p-2">{t('النوع')}</th><th className="p-2">{t('الدور')}</th><th className="p-2">{t('المفتاح')}</th><th className="p-2">{t('التكلفة')}</th></tr></thead>
            <tbody>
              {(data.engines || []).map(engine => (
                <tr key={`${engine.provider}-${engine.kind}-${engine.model}`} className="border-b border-gray-50">
                  <td className="p-2 font-semibold" dir="ltr">{engine.provider}</td>
                  <td className="p-2" dir="ltr">{engine.model}</td>
                  <td className="p-2">{t(engine.kind)}</td>
                  <td className="p-2">{t(engine.role === 'primary' ? 'أساسي' : engine.role === 'fallback' ? 'احتياطي' : 'مهيأ فقط')}</td>
                  <td className="p-2">{engine.key_configured ? <span className="text-emerald-600 font-semibold">{t('مضبوط')}</span> : <span className="text-red-600 font-semibold">{t('غير مضبوط')}</span>}</td>
                  <td className="p-2">{t('غير مقاس')}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="rounded-2xl border border-gray-100 bg-white p-5 shadow-sm">
        <h2 className="mb-3 font-bold text-gray-900">{t('التشغيل حسب المزود والمهمة — آخر 7 أيام')}</h2>
        {runs.by_provider_task?.length ? (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] text-right text-sm [&_td]:break-words [&_th]:break-words">
              <thead><tr className="border-b border-gray-100 text-xs text-gray-500"><th className="p-2">{t('المزود')}</th><th className="p-2">{t('المهمة')}</th><th className="p-2">{t('العدد')}</th><th className="p-2">{t('نجاح')}</th><th className="p-2">{t('فشل')}</th><th className="p-2">{t('متوسط الزمن (مللي ثانية)')}</th></tr></thead>
              <tbody>
                {runs.by_provider_task.map(row => (
                  <tr key={`${row.provider}-${row.task}`} className="border-b border-gray-50">
                    <td className="p-2 font-semibold" dir="ltr">{row.provider}</td>
                    <td className="p-2" dir="ltr">{row.task}</td>
                    <td className="p-2">{row.total}</td>
                    <td className="p-2 text-emerald-600">{row.success}</td>
                    <td className="p-2 text-red-600">{row.failure}</td>
                    <td className="p-2">{measured(row.avg_latency_ms)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <p className="rounded-xl bg-gray-50 p-6 text-center text-sm text-gray-500">{t('غير مقاس — لا تشغيلات مسجلة آخر 7 أيام')}</p>}
        {runs.error_codes?.length > 0 && (
          <p className="mt-3 text-xs text-gray-500">{t('رموز الأخطاء')}: {runs.error_codes.map(item => `${item.error_code} (${item.count})`).join('، ')}</p>
        )}
      </section>

      <div className="grid gap-4 lg:grid-cols-2">
        <section className="rounded-2xl border border-gray-100 bg-white p-5 shadow-sm">
          <h2 className="mb-3 font-bold text-gray-900">{t('أحداث السلامة — آخر 7 أيام')}</h2>
          <ul className="space-y-2 text-sm">
            <li className="flex justify-between rounded-xl bg-gray-50 px-4 py-2.5"><span>{t('طوارئ')}</span><strong>{safety.emergency ?? 0}</strong></li>
            <li className="flex justify-between rounded-xl bg-gray-50 px-4 py-2.5"><span>{t('أزمة نفسية')}</span><strong>{safety.crisis ?? 0}</strong></li>
            <li className="flex justify-between rounded-xl bg-gray-50 px-4 py-2.5"><span>{t('رفض جرعة')}</span><strong>{safety.dosage_refusal ?? 0}</strong></li>
          </ul>
          <p className="mt-3 text-xs text-ink-muted">{t('عدادات بالنوع فقط — بلا نصوص مستخدمين.')}</p>
        </section>

        <section className="rounded-2xl border border-gray-100 bg-white p-5 shadow-sm">
          <h2 className="mb-3 font-bold text-gray-900">{t('استخدام الحصص المجمع — آخر 7 أيام')}</h2>
          {quota.measured ? (
            <>
              <ul className="space-y-2 text-sm">
                <li className="flex justify-between rounded-xl bg-gray-50 px-4 py-2.5"><span>{t('رسائل الشات')}</span><strong>{quotaTotals.chat ?? 0}</strong></li>
                <li className="flex justify-between rounded-xl bg-gray-50 px-4 py-2.5"><span>{t('تحليل الصور')}</span><strong>{quotaTotals.image ?? 0}</strong></li>
                <li className="flex justify-between rounded-xl bg-gray-50 px-4 py-2.5"><span>{t('فحص الأعراض')}</span><strong>{quotaTotals.symptom ?? 0}</strong></li>
                <li className="flex justify-between rounded-xl bg-gray-50 px-4 py-2.5"><span>{t('رسائل الدعم النفسي')}</span><strong>{quotaTotals.mental ?? 0}</strong></li>
                <li className="flex justify-between rounded-xl bg-gray-50 px-4 py-2.5"><span>{t('مستخدمون نشطون / صفوف ضيوف')}</span><strong>{quota.active_users ?? 0} / {quota.guest_rows ?? 0}</strong></li>
              </ul>
              <p className="mt-3 text-xs text-ink-muted">{t('مجمع فقط — بلا معرّفات مستخدمين أو عناوين ضيوف.')}</p>
            </>
          ) : <p className="rounded-xl bg-gray-50 p-6 text-center text-sm text-gray-500">{t('غير مقاس — لا استخدام مسجل آخر 7 أيام')}</p>}
        </section>
      </div>
    </div>
  )
}

function Skeleton() {
  return (
    <div className="space-y-4 animate-pulse">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[...Array(4)].map((_,i)=><div key={i} className="h-24 rounded-2xl bg-gray-100" />)}
      </div>
      <div className="h-64 rounded-2xl bg-gray-100" />
    </div>
  )
}


function ReportedReviewsSection({ headers, onMessage }) {
  const { t, lang } = useLanguage()
  const [reviews, setReviews] = useState(null)
  const load = useCallback(async () => {
    try {
      const res = await fetch('/api/provider/reviews/reported', { headers })
      const data = await res.json().catch(() => ({}))
      setReviews(res.ok ? (data.reviews || []) : [])
    } catch { setReviews([]) }
  }, [headers])
  useEffect(() => { load() }, [load])
  const moderate = async (id, action) => {
    const res = await fetch(`/api/provider/reviews/${id}/moderate`, {
      method: 'POST',
      headers: { ...headers, 'Content-Type': 'application/json' },
      body: JSON.stringify({ action }),
    })
    if (res.ok) { onMessage(t('تم تحديث حالة التقييم')); load() }
    else onMessage(t('تعذر تحديث حالة التقييم'), 'error')
  }
  const locale = lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn'
  if (reviews === null) return <Skeleton />
  return (
    <section className="min-w-0 rounded-2xl p-5 shadow-sm"
      style={{ background: 'var(--surface)', border: '1px solid var(--border)', color: 'var(--text)' }}>
      <h2 className="mb-1 text-base font-bold">{t('تقييمات مُبلَّغة بانتظار المراجعة')}</h2>
      <p className="mb-4 text-sm" style={{ color: 'var(--text-muted)' }}>
        {t('التقييم المُبلَّغ مخفي عن العامة حتى تقرر إعادته أو إخفاءه نهائيًا.')}
      </p>
      {reviews.length === 0 ? (
        <p className="text-sm" style={{ color: 'var(--text-muted)' }}>
          {t('لا توجد تقييمات مُبلَّغة الآن.')}
        </p>
      ) : (
        <div className="space-y-3">
          {reviews.map((r) => (
            <div key={r.id} className="min-w-0 rounded-xl p-4" style={{ background: 'var(--surface-2)' }}>
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <span className="inline-flex items-center gap-1 font-bold">
                  <Star className="h-4 w-4" style={{ color: 'var(--warning, #d97706)', fill: 'var(--warning, #d97706)' }} />
                  {r.rating} / 5
                </span>
                <span className="font-bold">{r.provider_name}</span>
                <span style={{ color: 'var(--text-muted)' }}>{t(r.provider_role)}</span>
                <span className="ms-auto text-xs" style={{ color: 'var(--text-muted)' }}>
                  {r.created_at ? new Date(r.created_at).toLocaleDateString(locale) : ''}
                </span>
              </div>
              <p className="mt-1 text-xs" style={{ color: 'var(--text-muted)' }}>
                {r.reviewer_name}{r.service_name ? ` · ${r.service_name}` : ''}
              </p>
              {r.comment && <p className="mt-2 text-sm">{r.comment}</p>}
              {r.report_reason && (
                <p className="mt-2 text-sm" style={{ color: 'var(--danger)' }}>
                  {t('سبب الإبلاغ')}: {r.report_reason}
                </p>
              )}
              <div className="mt-3 flex flex-wrap gap-2">
                <button type="button" onClick={() => moderate(r.id, 'restore')}
                  className="rounded-xl px-4 py-2 text-sm font-bold"
                  style={{ background: 'var(--brand)', color: 'var(--brand-contrast, #fff)' }}>
                  {t('إعادة النشر')}
                </button>
                <button type="button" onClick={() => moderate(r.id, 'hide')}
                  className="rounded-xl px-4 py-2 text-sm font-bold"
                  style={{ background: 'var(--danger-surface)', color: 'var(--danger)', border: '1px solid var(--border)' }}>
                  {t('إخفاء نهائي')}
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  )
}

// ─── Main Component ───────────────────────────────────────────────────────────
export default function AdminDashboardPage() {
  const { t } = useLanguage()
  const { user, token, isAdmin, logout } = useAuth()
  const [section, setSection]   = useState('overview')
  const [stats, setStats]       = useState(null)
  const [statsLoading, setStatsLoading] = useState(true)
  const [alert, setAlert]       = useState(null)

  const headers = useMemo(() => ({ Authorization: `Bearer ${token}` }), [token])

  const loadStats = useCallback(async () => {
    setStatsLoading(true)
    try {
      const res = await fetchWithTimeout('/api/admin/stats', { headers })
      if (res.ok) setStats(await res.json())
    } catch { /* silent */ }
    finally { setStatsLoading(false) }
  }, [headers])

  useEffect(() => { loadStats() }, [loadStats])

  // useCallback on purpose: ApprovalsSection/UsersSection list `onMessage`
  // in their load() deps, so a new showAlert identity on every parent render
  // re-ran their load() effect. On a failed load that looped forever — each
  // failure re-rendered the parent, which re-triggered the load, which
  // failed again — hammering /api/admin/* and re-exhausting the rate-limit
  // budget every hour. A stable identity breaks the loop.
  const showAlert = useCallback((message, type = 'info') => {
    setAlert({ message, type })
    setTimeout(() => setAlert(null), 5000)
  }, [])

  if (!isAdmin) return <Navigate to="/dashboard" replace />

  const adminName = user?.profile?.first_name
    ? `${user.profile.first_name} ${user.profile.last_name || ''}`.trim()
    : user?.email

  return (
    <div className="min-h-screen bg-gray-50 flex">
      {/* ── Sidebar ── */}
      <aside className="sticky top-14 hidden h-[calc(100vh-3.5rem)] w-64 shrink-0 flex-col self-start border-l border-gray-200 bg-white md:flex lg:top-16 lg:h-[calc(100vh-4rem)]">
        {/* Logo */}
        <div className="flex items-center gap-3 border-b border-gray-100 px-5 py-5">
          <div className="rounded-xl bg-blue-600 p-2">
            <ShieldCheck className="h-5 w-5 text-white" />
          </div>
          <div>
            <p className="text-sm font-bold text-gray-900">{t('لوحة الإدارة')}</p>
            <p className="text-xs text-gray-500">{t('صحتك في أمان')}</p>
          </div>
        </div>

        {/* Admin info */}
        <div className="border-b border-gray-100 px-5 py-4">
          <p className="text-xs text-ink-muted mb-1">{t('مرحباً،')}</p>
          <p className="break-words text-sm font-semibold leading-snug text-gray-900" title={adminName || ''}>{adminName}</p>
          <span className="mt-1 inline-block rounded-full bg-blue-50 px-2 py-0.5 text-xs text-blue-700">
            {t(user?.user_type === 'super_admin' ? 'مدير عام' : 'مدير')}
          </span>
        </div>

        {/* Nav */}
        <nav className="flex-1 px-3 py-4 space-y-1">
          {NAV.map(item => (
            <button key={item.id}
              onClick={() => setSection(item.id)}
              className={`flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-colors text-right
                ${section === item.id
                  ? 'bg-blue-600 text-white shadow-sm'
                  : 'text-gray-600 hover:bg-gray-100'}`}
            >
              <item.icon className="h-4 w-4 shrink-0" />
              {t(item.label)}
              {item.id === 'approvals' && stats?.pending_approvals > 0 && (
                <span className={`mr-auto rounded-full px-1.5 py-0.5 text-xs font-bold ${section===item.id ? 'bg-white text-blue-700' : 'bg-amber-100 text-amber-700'}`}>
                  {stats.pending_approvals}
                </span>
              )}
            </button>
          ))}
        </nav>

        {/* Bottom actions */}
        <div className="border-t border-gray-100 p-3 space-y-1">
          <button onClick={loadStats} className="flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-sm text-gray-500 hover:bg-gray-100 transition-colors">
            <RefreshCw className="h-4 w-4" /> {t('تحديث البيانات')}
          </button>
          <button onClick={logout} className="flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-sm text-red-500 hover:bg-red-50 transition-colors">
            <LogOut className="h-4 w-4" /> {t('تسجيل الخروج')}
          </button>
        </div>
      </aside>

      {/* ── Mobile nav bar ── */}
      <div className="md:hidden fixed bottom-0 inset-x-0 z-50 flex gap-1 overflow-x-auto border-t px-2 py-2"
        style={{ background: 'var(--surface)', borderColor: 'var(--border)' }}>
        {NAV.map(item => (
          <button key={item.id} onClick={() => setSection(item.id)}
            className="flex shrink-0 flex-col items-center gap-1 whitespace-nowrap rounded-xl px-3 py-1.5 text-xs font-medium transition-colors"
            style={{ color: section === item.id ? 'var(--brand)' : 'var(--text-muted)' }}
          >
            <item.icon className="h-5 w-5" />
            {t(item.label)}
          </button>
        ))}
      </div>

      {/* ── Main content ── */}
      <main className="flex-1 min-w-0 overflow-auto pb-20 md:pb-0">
        {/* Header */}
        <div className="sticky top-0 z-10 border-b border-gray-200 bg-white/85 px-4 py-3 shadow-sm backdrop-blur-md sm:px-6 sm:py-4">
          <div className="flex items-center justify-between">
            <div>
              <h1 className="text-xl font-bold text-gray-900">
                {t(NAV.find(n => n.id === section)?.label)}
              </h1>
              <p className="text-sm text-gray-500">
                {section === 'overview'  && t('نظرة عامة على حالة المنصة')}
                {section === 'approvals' && t('مراجعة واعتماد الجهات الطبية')}
                {section === 'users'     && t('إدارة حسابات المستخدمين')}
                {section === 'doctors'   && t('سعر الكشف وأيام التوفر لأطباء الدليل')}
                {section === 'ai'        && t('حالة المحركات والتشغيل والسلامة والحصص المجمعة')}
                {section === 'audit'     && t('سجل الإجراءات الإدارية')}
                {section === 'reviews'   && t('مراجعة التقييمات المُبلَّغة من مقدّمي الخدمات')}
                {section === 'feedback'  && t('الشكاوى والاقتراحات والاستفسارات الواردة من المستخدمين')}
                {section === 'cms'       && t('محتوى الموقع العام: مسودة ومعاينة ونشر فوري')}
                {section === 'settings'  && t('إعدادات الموقع والتحكم في المنصة')}
              </p>
            </div>
            {section === 'overview' && (
              <Button size="sm" variant="outline" onClick={loadStats} className="hidden md:flex gap-2">
                <RefreshCw className="h-4 w-4" /> {t('تحديث')}
              </Button>
            )}
          </div>
        </div>

        <div className="space-y-5 p-4 sm:p-6">
          {/* Alert */}
          {alert && <Alert message={alert.message} type={alert.type} onClose={() => setAlert(null)} />}

          {/* Content */}
          {section === 'overview'  && <OverviewSection  stats={stats} loading={statsLoading} token={token} onReload={loadStats} />}
          {section === 'approvals' && <ApprovalsSection headers={headers} onMessage={showAlert} />}
          {section === 'users'     && <UsersSection     headers={headers} onMessage={showAlert} />}
          {section === 'doctors'   && <AdminDoctorsEditor headers={headers} onMessage={showAlert} />}
          {section === 'ai'        && <AISection headers={headers} />}
          {section === 'audit'     && <AuditSection     headers={headers} />}
          {section === 'reviews'   && <ReportedReviewsSection headers={headers} onMessage={showAlert} />}
          {section === 'feedback'  && <AdminFeedbackPanel headers={headers} onMessage={showAlert} />}
          {section === 'cms'       && <AdminCmsPanel />}
          {section === 'settings'  && <AdminSettingsPanel />}
        </div>
      </main>
    </div>
  )
}
