import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../contexts/AuthContext'
import { useLanguage } from '../contexts/LanguageContext'
import {
  Activity, AlertTriangle, Brain, Calendar, CheckCircle, Clock3, FileText, Heart,
  Hospital, Languages, LogOut, MapPin, Phone, Plus, ShieldCheck, Stethoscope,
  TestTube2, User, Users, Video, XCircle, ClipboardList, Pill, Syringe
} from 'lucide-react'
import FloatingWindow from '../components/FloatingWindow'
import PatientHubCard from '../components/PatientHubCard'
import PatientHubSection from '../components/PatientHubSection'
import FacilityLocationField from '../components/FacilityLocationField'
import { ProviderDocumentsAutoPanel } from '../components/ProviderDocumentsPanel'
import { isInEgypt } from '../lib/location'
import { APPROVAL_STATUS_LABELS } from '../lib/statusLabels'

const roleDescriptions = {
  patient: 'إدارة مواعيدك وملفك الصحي',
  doctor: 'إدارة المرضى والمواعيد والاستشارات',
  pharmacy: 'إدارة طلبات الصيدلية والخدمات',
  lab: 'إدارة الفحوصات والنتائج',
  radiology_center: 'إدارة الأشعة والتقارير',
  hospital: 'إدارة أقسام المستشفى والخدمات',
  nurse: 'إدارة طلبات الزيارات والرعاية التمريضية',
  blood_bank: 'إدارة طلبات الدم والمخزون والمتبرعين',
  admin: 'مراجعة المستخدمين والجهات الطبية وإعدادات المنصة',
  super_admin: 'الإدارة العليا والأمان والتدقيق',
}

function StatCard({ label, value, icon: Icon, tone = 'blue', onClick }) {
  const { t } = useLanguage()
  const tones = {
    blue: 'bg-blue-50 text-blue-600',
    green: 'bg-emerald-50 text-emerald-600',
    amber: 'bg-amber-50 text-amber-600',
    purple: 'bg-purple-50 text-purple-600',
  }
  return (
    <div
      onClick={onClick}
      role={onClick ? 'button' : undefined}
      tabIndex={onClick ? 0 : undefined}
      onKeyDown={onClick ? (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onClick() } } : undefined}
      className={`sehaty-interactive rounded-2xl border border-slate-100 bg-white p-4 shadow-sm sm:p-5 ${onClick ? 'cursor-pointer hover:shadow-lg hover:border-blue-200' : ''}`}
    >
      <div className="flex items-center gap-4">
        <div className={`rounded-xl p-3 ${tones[tone]}`}><Icon className="h-6 w-6" /></div>
        <div><p className="text-sm text-gray-500">{label}</p><p className="mt-1 text-3xl font-bold text-gray-900">{value}</p></div>
      </div>
      {onClick && <p className="mt-3 text-xs font-medium text-blue-600/80">{t('اضغط لعرض التفاصيل ←')}</p>}
    </div>
  )
}

const PROVIDER_QUICK_LINKS = {
  doctor: [
    { label: 'إدارة المرضى',      desc: 'ابحث وافتح الملفات الطبية المصرح بها', icon: Users,       color: 'blue',   to: '/doctor/patients' },
    { label: 'المواعيد',          desc: 'استعرض وأدر مواعيد مرضاك',        icon: Clock3,       color: 'blue',   to: '/appointments' },
    { label: 'الوصفات الطبية',    desc: 'اكتب ووافق على الوصفات',           icon: ClipboardList, color: 'purple', to: '/prescriptions' },
    { label: 'طلبات التحاليل',    desc: 'راجع نتائج التحاليل',              icon: TestTube2,    color: 'green',  to: '/lab-requests' },
    { label: 'طلبات الأشعة',      desc: 'راجع طلبات الأشعة والتقارير',     icon: Languages,    color: 'amber',  to: '/radiology' },
  ],
  lab: [
    { label: 'طلبات التحاليل',    desc: 'ارفع النتائج وأدر الطلبات',        icon: TestTube2,    color: 'green',  to: '/lab-requests' },
  ],
  radiology_center: [
    { label: 'طلبات الأشعة',      desc: 'ارفع الصور والتقارير',             icon: Languages,    color: 'amber',  to: '/radiology' },
  ],
  pharmacy: [
    { label: 'الوصفات الطبية',    desc: 'استعرض الوصفات المرسلة إليك',      icon: ClipboardList, color: 'purple', to: '/prescriptions' },
  ],
  hospital: [
    { label: 'التحاليل',          desc: 'إدارة طلبات التحاليل',             icon: TestTube2,    color: 'green',  to: '/lab-requests' },
    { label: 'الأشعة',            desc: 'إدارة طلبات الأشعة',              icon: Languages,    color: 'amber',  to: '/radiology' },
  ],
  blood_bank: [
    { label: 'بنك الدم', desc: 'طلبات الدم والمخزون والمتبرعون', icon: Heart, color: 'green', to: '/blood-bank' },
  ],
  nurse: [
    { label: 'طلبات التمريض', desc: 'راجع واقبل زيارات المرضى', icon: Heart, color: 'green', to: '/nursing' },
    { label: 'الاستشارات', desc: 'استشاراتك المرئية مع المرضى', icon: Video, color: 'blue', to: '/consultations' },
  ],
}

const LINK_COLORS = {
  blue:   'bg-blue-600',
  purple: 'bg-purple-600',
  green:  'bg-emerald-600',
  amber:  'bg-amber-500',
}


const DAYS_AR = ['الاثنين', 'الثلاثاء', 'الأربعاء', 'الخميس', 'الجمعة', 'السبت', 'الأحد']

function AvailabilityEditor({ token }) {
  const { t } = useLanguage()
  const [rows, setRows] = useState(null)
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState('')
  useEffect(() => {
    let cancelled = false
    fetch('/api/doctors/me', { headers: { Authorization: `Bearer ${token}` } })
      .then(r => r.ok ? r.json() : null)
      .then(data => {
        if (cancelled || !data) return
        // GET /api/doctors/me يرجع {doctor: {..., availability: [...]}}
        const byDay = {}
        ;((data.doctor || data).availability || []).forEach(a => { byDay[a.day_of_week] = a })
        setRows(DAYS_AR.map((_, d) => ({
          day_of_week: d,
          start_time: (byDay[d]?.start_time || '09:00').slice(0, 5),
          end_time: (byDay[d]?.end_time || '17:00').slice(0, 5),
          is_available: byDay[d] ? !!byDay[d].is_available : false,
        })))
      })
      .catch(() => {})
    return () => { cancelled = true }
  }, [token])
  const save = async () => {
    setSaving(true); setMessage('')
    try {
      const res = await fetch('/api/doctors/me/availability', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
        body: JSON.stringify({ availability: rows.filter(r => r.is_available).map(r => ({ day_of_week: r.day_of_week, start_time: r.start_time, end_time: r.end_time, is_available: true })) }),
      })
      const data = await res.json()
      setMessage(res.ok ? 'تم حفظ أوقات العمل بنجاح — ستظهر مواعيدك للمرضى' : (data.error || 'تعذر الحفظ'))
    } catch { setMessage('خطأ في الاتصال بالخادم') } finally { setSaving(false) }
  }
  if (!rows) return null
  return (
    <div className="rounded-2xl border border-gray-100 bg-white p-6 shadow-sm">
      <h3 className="text-lg font-bold text-gray-900">{t('أوقات العمل والمواعيد المتاحة')}</h3>
      <p className="mt-1 text-sm text-gray-500">{t('حدد الأيام والأوقات التي تستقبل فيها الحجوزات — تظهر للمرضى في صفحة ملفك.')}</p>
      <div className="mt-4 space-y-3">
        {rows.map((row, i) => (
          <div key={row.day_of_week} className="flex flex-wrap items-center gap-3 rounded-xl bg-gray-50 px-4 py-3">
            <label className="flex w-28 items-center gap-2 text-sm font-semibold text-gray-900">
              <input type="checkbox" checked={row.is_available} onChange={e => setRows(rs => rs.map((r, j) => j === i ? { ...r, is_available: e.target.checked } : r))} />
              {t(DAYS_AR[row.day_of_week])}
            </label>
            <input type="time" value={row.start_time} disabled={!row.is_available} onChange={e => setRows(rs => rs.map((r, j) => j === i ? { ...r, start_time: e.target.value } : r))} className="rounded-lg border px-2 py-1.5 text-sm disabled:opacity-40" />
            <span className="text-sm text-gray-400">{t('إلى')}</span>
            <input type="time" value={row.end_time} disabled={!row.is_available} onChange={e => setRows(rs => rs.map((r, j) => j === i ? { ...r, end_time: e.target.value } : r))} className="rounded-lg border px-2 py-1.5 text-sm disabled:opacity-40" />
          </div>
        ))}
      </div>
      <button onClick={save} disabled={saving} className="mt-4 rounded-xl bg-blue-600 px-5 py-2.5 text-sm font-bold text-white disabled:opacity-60">{saving ? t('جارٍ الحفظ...') : t('حفظ أوقات العمل')}</button>
      {message && <p className="mt-3 text-sm text-emerald-700">{t(message)}</p>}
    </div>
  )
}

function ConsultationFeeEditor({ token }) {
  const { t } = useLanguage()
  const [fee, setFee] = useState('')
  const [loaded, setLoaded] = useState(false)
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState('')
  useEffect(() => {
    let cancelled = false
    fetch('/api/doctors/me', { headers: { Authorization: `Bearer ${token}` } })
      .then(r => r.ok ? r.json() : null)
      .then(data => {
        if (cancelled || !data) return
        const value = (data.doctor || data).consultation_fee
        setFee(value === null || value === undefined ? '' : String(value))
        setLoaded(true)
      })
      .catch(() => {})
    return () => { cancelled = true }
  }, [token])
  const save = async () => {
    setSaving(true); setMessage('')
    try {
      const res = await fetch('/api/doctors/me', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
        body: JSON.stringify({ consultation_fee: fee === '' ? null : Number(fee) }),
      })
      const data = await res.json().catch(() => ({}))
      setMessage(res.ok ? 'تم حفظ سعر الكشف — سيظهر للمرضى في ملفك' : (data.error || 'تعذر الحفظ'))
    } catch { setMessage('خطأ في الاتصال بالخادم') } finally { setSaving(false) }
  }
  if (!loaded) return null
  return (
    <div className="rounded-2xl border border-gray-100 bg-white p-6 shadow-sm">
      <h3 className="text-lg font-bold text-gray-900">{t('سعر الكشف')}</h3>
      <p className="mt-1 text-sm text-gray-500">{t('حدد سعر الكشف بالجنيه كما تريده أن يظهر للمرضى. اتركه فارغًا إن لم ترد إظهاره.')}</p>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <input type="number" min="0" step="any" value={fee} onChange={e => setFee(e.target.value)}
          placeholder={t('مثال: 300')} aria-label={t('سعر الكشف بالجنيه')}
          className="w-40 rounded-xl border border-gray-200 px-3 py-2.5 text-sm outline-none focus:border-blue-400" />
        <span className="text-sm text-gray-500">{t('جنيه')}</span>
        <button onClick={save} disabled={saving} className="rounded-xl bg-blue-600 px-5 py-2.5 text-sm font-bold text-white disabled:opacity-60">{saving ? t('جارٍ الحفظ...') : t('حفظ سعر الكشف')}</button>
      </div>
      {message && <p className="mt-3 text-sm text-emerald-700">{t(message)}</p>}
    </div>
  )
}

function FacilityLocationEditor({ user, token }) {
  const { t } = useLanguage()
  const [value, setValue] = useState({
    latitude: user.profile?.latitude ?? null,
    longitude: user.profile?.longitude ?? null,
    accuracy_m: user.profile?.location_accuracy_m ?? null,
  })
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const headers = { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' }
  const save = async () => {
    if (!isInEgypt(Number(value.latitude), Number(value.longitude))) {
      setMessage(t('حدّد موقعك الحالي داخل المنشأة أولًا، أو أدخل إحداثيات صحيحة داخل مصر.'))
      return
    }
    setBusy(true); setMessage('')
    try {
      const res = await fetch('/api/auth/provider-location', {
        method: 'PUT', headers,
        body: JSON.stringify({
          latitude: Number(value.latitude), longitude: Number(value.longitude),
          location_accuracy_m: value.accuracy_m,
        }),
      })
      const data = await res.json().catch(() => ({}))
      setMessage(res.ok ? t('تم حفظ الموقع الدقيق — ستظهر للمرضى مرتبًا بالمسافة الفعلية.') : (data.message || t('تعذر حفظ الموقع. حاول مرة أخرى.')))
    } catch { setMessage(t('تعذر حفظ الموقع. حاول مرة أخرى.')) }
    finally { setBusy(false) }
  }
  const clear = async () => {
    setBusy(true); setMessage('')
    try {
      const res = await fetch('/api/auth/provider-location', { method: 'DELETE', headers })
      if (res.ok) {
        setValue({ latitude: null, longitude: null, accuracy_m: null })
        setMessage(t('تم مسح الموقع الدقيق.'))
      } else setMessage(t('تعذر مسح الموقع. حاول مرة أخرى.'))
    } catch { setMessage(t('تعذر مسح الموقع. حاول مرة أخرى.')) }
    finally { setBusy(false) }
  }
  return (
    <div className="rounded-2xl border border-gray-100 bg-white p-6 shadow-sm">
      <FacilityLocationField value={value} onChange={setValue} />
      <div className="mt-3 flex flex-wrap gap-2">
        <button onClick={save} disabled={busy}
          className="rounded-xl bg-emerald-600 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-700 disabled:opacity-60">
          {busy ? t('جاري الحفظ…') : t('حفظ موقع المنشأة')}
        </button>
        {(value.latitude != null || user.profile?.has_precise_location) && (
          <button onClick={clear} disabled={busy}
            className="rounded-xl border border-gray-200 px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 disabled:opacity-60">
            {t('مسح الموقع الدقيق')}
          </button>
        )}
      </div>
      {message && <p className="mt-3 text-sm text-emerald-700">{message}</p>}
    </div>
  )
}

function ProviderDashboard({ user, token }) {
  const { t } = useLanguage()
  const [stats, setStats] = useState(null)
  // النافذة العائمة المفتوحة: 'pending' | 'upcoming' | 'completed' | 'accreditation'
  const [openWindow, setOpenWindow] = useState(null)
  useEffect(() => {
    let cancelled = false
    fetch('/api/appointments/stats', { headers: { Authorization: `Bearer ${token}` } })
      .then(response => response.ok ? response.json() : null)
      .then(data => { if (!cancelled) setStats(data) })
      .catch(() => {})
    return () => { cancelled = true }
  }, [token])
  const typeLabel = {
    doctor: 'الطبيب', pharmacy: 'الصيدلية',
    lab: 'المعمل', radiology_center: 'مركز الأشعة', hospital: 'المستشفى', nurse: 'التمريض', blood_bank: 'بنك الدم',
  }[user.user_type] || 'مزود الخدمة'

  const quickLinks = PROVIDER_QUICK_LINKS[user.user_type] || []

  return (
    <div className="space-y-6">
      <div className="rounded-2xl bg-gradient-to-l from-blue-700 to-indigo-600 p-7 text-white">
        <p className="text-blue-100">{t('لوحة {type}', { type: t(typeLabel) })}</p>
        <h2 className="mt-2 text-2xl font-bold">{user.profile?.legal_name || user.profile?.first_name || user.email}</h2>
        <p className="mt-2 text-sm text-blue-100">{t('استخدم الروابط أدناه لأداء عملك مباشرة.')}</p>
      </div>

      {quickLinks.length > 0 && (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
          {quickLinks.map(l => (
            <Link key={l.to} to={l.to}
              className="group rounded-2xl border border-gray-100 bg-white p-6 shadow-sm hover:shadow-md hover:border-blue-200 transition-all">
              <div className={`w-12 h-12 rounded-xl ${LINK_COLORS[l.color]} flex items-center justify-center mb-4 group-hover:scale-110 transition-transform`}>
                <l.icon className="w-6 h-6 text-white" />
              </div>
              <h3 className="font-bold text-gray-900">{t(l.label)}</h3>
              <p className="text-sm text-gray-500 mt-1">{t(l.desc)}</p>
            </Link>
          ))}
        </div>
      )}

      <div className="grid gap-5 md:grid-cols-3">
        <StatCard label={t('المواعيد المعلقة')} value={stats?.pending ?? '—'} icon={Clock3} tone="amber" onClick={() => setOpenWindow('pending')} />
        <StatCard label={t('المواعيد القادمة')} value={stats?.upcoming ?? '—'} icon={Activity} tone="green" onClick={() => setOpenWindow('upcoming')} />
        <StatCard label={t('المواعيد المكتملة')} value={stats?.completed ?? '—'} icon={Heart} tone="purple" onClick={() => setOpenWindow('completed')} />
      </div>

      <div
        onClick={() => setOpenWindow('accreditation')}
        role="button"
        tabIndex={0}
        onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setOpenWindow('accreditation') } }}
        className="sehaty-interactive cursor-pointer rounded-2xl border border-gray-100 bg-white p-6 shadow-sm hover:shadow-lg hover:border-blue-200"
      >
        <h3 className="text-lg font-bold text-gray-900">{t('بيانات الاعتماد')}</h3>
        <div className="mt-4 grid gap-4 text-sm text-gray-600 md:grid-cols-2">
          {!['doctor', 'nurse'].includes(user.user_type) && <p><span className="font-semibold text-gray-900">{t('الترخيص:')}</span> {user.profile?.license_number || t('غير متاح')}</p>}
          <p><span className="font-semibold text-gray-900">{t('الحالة:')}</span> <span className="text-emerald-600">{t('معتمد')}</span></p>
          <p><span className="font-semibold text-gray-900">{t('العنوان:')}</span> {user.profile?.address || t('غير متاح')}</p>
          <p><span className="font-semibold text-gray-900">{t('المدينة:')}</span> {user.profile?.city || t('غير متاح')}</p>
        </div>
        <p className="mt-3 text-xs font-medium text-blue-600/80">{t('اضغط لعرض التفاصيل ←')}</p>
      </div>

      {user.user_type === 'doctor' && <><AvailabilityEditor token={token} /><ConsultationFeeEditor token={token} /></>}
      {['pharmacy', 'lab', 'radiology_center', 'hospital'].includes(user.user_type) && <FacilityLocationEditor user={user} token={token} />}

      {/* نوافذ عائمة — من البيانات المحملة بالفعل، بدون جلب جديد */}
      {openWindow === 'pending' && (
        <FloatingWindow title={t('المواعيد المعلقة')} icon={Clock3} onClose={() => setOpenWindow(null)}
          footer={<Link to="/appointments" className="text-sm font-bold text-blue-600 hover:text-blue-800">{t('فتح صفحة المواعيد ←')}</Link>}>
          <p className="text-sm text-gray-600">{t('لديك')} <span className="font-bold text-gray-900">{stats?.pending ?? '—'}</span> {t('موعداً معلقاً بانتظار التأكيد.')}</p>
          <p className="mt-2 text-xs text-gray-400">{t('قائمة المواعيد الكاملة وإجراءات التأكيد متاحة في صفحة المواعيد.')}</p>
        </FloatingWindow>
      )}
      {openWindow === 'upcoming' && (
        <FloatingWindow title={t('المواعيد القادمة')} icon={Activity} onClose={() => setOpenWindow(null)}
          footer={<Link to="/appointments" className="text-sm font-bold text-blue-600 hover:text-blue-800">{t('فتح صفحة المواعيد ←')}</Link>}>
          <p className="text-sm text-gray-600">{t('لديك')} <span className="font-bold text-gray-900">{stats?.upcoming ?? '—'}</span> {t('موعداً قادماً.')}</p>
          <p className="mt-2 text-xs text-gray-400">{t('قائمة المواعيد الكاملة متاحة في صفحة المواعيد.')}</p>
        </FloatingWindow>
      )}
      {openWindow === 'completed' && (
        <FloatingWindow title={t('المواعيد المكتملة')} icon={Heart} onClose={() => setOpenWindow(null)}
          footer={<Link to="/appointments" className="text-sm font-bold text-blue-600 hover:text-blue-800">{t('فتح صفحة المواعيد ←')}</Link>}>
          <p className="text-sm text-gray-600">{t('أكملت')} <span className="font-bold text-gray-900">{stats?.completed ?? '—'}</span> {t('موعداً.')}</p>
          <p className="mt-2 text-xs text-gray-400">{t('سجل المواعيد الكامل متاح في صفحة المواعيد.')}</p>
        </FloatingWindow>
      )}
      {openWindow === 'accreditation' && (
        <FloatingWindow title={t('بيانات الاعتماد')} icon={ShieldCheck} onClose={() => setOpenWindow(null)}
          footer={<Link to="/account-settings" className="text-sm font-bold text-blue-600 hover:text-blue-800">{t('فتح إعدادات الحساب ←')}</Link>}>
          <dl className="space-y-2 text-sm">
            <div className="flex justify-between gap-4 rounded-xl bg-gray-50 px-4 py-2.5"><dt className="text-gray-500">{t('الاسم')}</dt><dd className="font-semibold text-gray-900">{user.profile?.legal_name || user.profile?.first_name || user.email}</dd></div>
            {!['doctor', 'nurse'].includes(user.user_type) && <div className="flex justify-between gap-4 rounded-xl bg-gray-50 px-4 py-2.5"><dt className="text-gray-500">{t('الترخيص')}</dt><dd className="font-semibold text-gray-900">{user.profile?.license_number || t('غير متاح')}</dd></div>}
            <div className="flex justify-between gap-4 rounded-xl bg-emerald-50 px-4 py-2.5"><dt className="text-emerald-800">{t('الحالة')}</dt><dd className="font-semibold text-emerald-700">{t('معتمد')}</dd></div>
            <div className="flex justify-between gap-4 rounded-xl bg-gray-50 px-4 py-2.5"><dt className="text-gray-500">{t('العنوان')}</dt><dd className="font-semibold text-gray-900">{user.profile?.address || t('غير متاح')}</dd></div>
            <div className="flex justify-between gap-4 rounded-xl bg-gray-50 px-4 py-2.5"><dt className="text-gray-500">{t('المدينة')}</dt><dd className="font-semibold text-gray-900">{user.profile?.city || t('غير متاح')}</dd></div>
          </dl>
          <p className="mt-3 text-xs text-gray-400">{t('لتحديث بيانات الاعتماد تواصل مع إدارة المنصة من صفحة إعدادات الحساب.')}</p>
        </FloatingWindow>
      )}
    </div>
  )
}

// تنسيق التاريخ والوقت بالعربية (من بيانات محملة بالفعل — لا جلب جديد)
function fmtDateTime(iso, lang = 'ar') {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  const locale = lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn'
  return `${d.toLocaleDateString(locale, { weekday: 'long', day: 'numeric', month: 'long' })} • ${d.toLocaleTimeString(locale, { hour: '2-digit', minute: '2-digit' })}`
}

function fmtDate(iso, lang = 'ar') {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return d.toLocaleDateString(lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn', { weekday: 'long', day: 'numeric', month: 'long' })
}

// بطاقة نظرة عامة: سطر رئيسي + سطر توضيحي، تفتح نافذة عائمة أو صفحة
function OverviewCard({ label, main, sub, icon: Icon, tone = 'blue', onClick, to }) {
  const { t } = useLanguage()
  const tones = {
    blue: 'bg-blue-50 text-blue-600',
    green: 'bg-emerald-50 text-emerald-600',
    amber: 'bg-amber-50 text-amber-600',
    purple: 'bg-purple-50 text-purple-600',
  }
  const inner = (
    <>
      <div className="flex items-start gap-3">
        <div className={`shrink-0 rounded-xl p-3 ${tones[tone]}`}><Icon className="h-6 w-6" /></div>
        <div className="min-w-0">
          <p className="text-sm text-gray-500">{label}</p>
          <p className="mt-1 truncate text-lg font-bold text-gray-900">{main}</p>
          {sub && <p className="mt-0.5 truncate text-xs text-gray-500">{sub}</p>}
        </div>
      </div>
      <p className="mt-3 text-xs font-medium text-blue-600/80">{to ? t('فتح الصفحة ←') : t('اضغط لعرض التفاصيل ←')}</p>
    </>
  )
  const cls = 'sehaty-interactive rounded-2xl border border-slate-100 bg-white p-4 shadow-sm sm:p-5 cursor-pointer hover:shadow-lg hover:border-blue-200'
  if (to) return <Link to={to} className={cls}>{inner}</Link>
  return (
    <div
      onClick={onClick}
      role={onClick ? 'button' : undefined}
      tabIndex={onClick ? 0 : undefined}
      onKeyDown={onClick ? (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onClick() } } : undefined}
      className={cls}
    >{inner}</div>
  )
}

function PatientDashboard({ user }) {
  const { t, lang } = useLanguage()
  const { token } = useAuth()
  const [overview, setOverview] = useState(null)
  // النافذة العائمة المفتوحة: 'upcoming' | 'medications' | 'vaccinations'
  const [openWindow, setOpenWindow] = useState(null)
  useEffect(() => {
    let cancelled = false
    const headers = { Authorization: `Bearer ${token}` }
    const okJson = (promise) => promise.then((response) => (response.ok ? response.json() : null)).catch(() => null)
    Promise.all([
      okJson(fetch('/api/appointments', { headers })),
      okJson(fetch('/api/appointments/stats', { headers })),
      okJson(fetch('/api/medications', { headers })),
      okJson(fetch('/api/medications/today-summary', { headers })),
      okJson(fetch('/api/vaccinations', { headers })),
      okJson(fetch('/api/vaccinations/upcoming', { headers })),
    ]).then(([appointmentsData, appointmentsStats, medicationsData, todayData, vaccinationsData, vaccinationsUpcoming]) => {
      if (cancelled) return
      const appointmentList = Array.isArray(appointmentsData?.appointments) ? appointmentsData.appointments : []
      const now = new Date()
      const upcomingList = appointmentList
        .filter((a) => ['scheduled', 'confirmed'].includes(a.status) && new Date(a.appointment_date) > now)
        .sort((a, b) => new Date(a.appointment_date) - new Date(b.appointment_date))
      const medicationList = Array.isArray(medicationsData) ? medicationsData : (medicationsData?.medications || [])
      const todaySummary = Array.isArray(todayData?.summary) ? todayData.summary : []
      const remainingDoses = todaySummary.filter((s) => !s.is_complete)
      const vaccinationList = Array.isArray(vaccinationsData) ? vaccinationsData : (vaccinationsData?.vaccinations || [])
      const overdueList = Array.isArray(vaccinationsUpcoming?.overdue) ? vaccinationsUpcoming.overdue : []
      const upcomingVaccinations = Array.isArray(vaccinationsUpcoming?.upcoming) ? vaccinationsUpcoming.upcoming : []
      setOverview({
        upcomingCount: appointmentsStats?.upcoming ?? upcomingList.length,
        nextAppointment: upcomingList[0] ? {
          doctor: upcomingList[0].doctor?.name || null,
          specialization: upcomingList[0].doctor?.specialization || null,
          date: upcomingList[0].appointment_date,
          forMember: upcomingList[0].for_member_name || null,
        } : null,
        activeMedications: medicationList.filter((item) => item.is_active !== false).length,
        dosesRemaining: remainingDoses.length,
        nextMedicationName: remainingDoses[0]?.medication?.name || null,
        vaccinationsTotal: vaccinationList.length,
        overdueCount: overdueList.length,
        nextVaccine: upcomingVaccinations[0] ? {
          name: upcomingVaccinations[0].vaccine_name,
          date: upcomingVaccinations[0].next_due_date,
        } : null,
      })
    }).catch(() => {})
    return () => { cancelled = true }
  }, [token])

  const firstName = user?.profile?.first_name || ''
  const [expandedSections, setExpandedSections] = useState({})

  // شريط إجراءات سريعة — chips بارتفاع 64px، تمرير أفقي على الموبايل
  const quickChips = [
    { label: 'المساعد الذكي', icon: Brain, to: '/ai-assistant' },
    { label: 'فاحص الأعراض', icon: Activity, to: '/symptom-checker' },
    { label: 'احجز موعد', icon: Calendar, to: '/doctors' },
    { label: 'أقرب منشأة', icon: MapPin, to: '/hospitals' },
    { label: 'الطوارئ', icon: AlertTriangle, to: '/emergency', danger: true },
  ]

  // جسم الداشبورد: مصفوفة أقسام واحدة — كل وجهة مرة واحدة فقط.
  // أول 4 بطاقات ظاهرة، والباقي خلف «المزيد» (خطوتان على الأكثر).
  const sections = [
    {
      id: 'medical', title: 'خدماتي الطبية',
      items: [
        { label: 'الأطباء', desc: 'ابحث عن طبيب واحجز موعداً', icon: Stethoscope, to: '/doctors' },
        { label: 'مواعيدي', desc: 'مواعيدك المحجوزة وإدارتها', icon: Clock3, to: '/appointments' },
        { label: 'الاستشارات المرئية', desc: 'استشارة بالفيديو مع طبيبك', icon: Video, to: '/consultations' },
        { label: 'الملف الطبي', desc: 'الأمراض والعمليات والتحاليل والأشعة', icon: ClipboardList, to: '/medical-record' },
        { label: 'التقرير الطبي الشامل', desc: 'تقرير شامل قابل للطباعة', icon: FileText, to: '/medical-record?report=1' },
        { label: 'التمريض المنزلي', desc: 'اطلب زيارة تمريضية في المنزل وتابع طلباتك', icon: Heart, to: '/nursing' },
        { label: 'الدليل الطبي', desc: 'مستشفيات ومنشآت صحية قريبة منك', icon: Hospital, to: '/hospitals' },
      ],
    },
    {
      id: 'pharmacy', title: 'الصيدلية والأدوية',
      items: [
        { label: 'تذكير ومتابعة الأدوية', desc: 'جرعاتك وتذكيراتك اليومية', icon: Pill, to: '/medications' },
        { label: 'الصيدلية والأدوية', desc: 'بدائل الأدوية وتفاعلاتها وطلب أدويتك من أقرب صيدلية', icon: ClipboardList, to: '/prescriptions' },
        { label: 'دليل الصيدليات', desc: 'صيدليات قريبة منك', icon: MapPin, to: '/pharmacies' },
      ],
    },
    {
      id: 'labs', title: 'التحاليل والأشعة',
      items: [
        { label: 'طلبات التحاليل', desc: 'اطلب تحليلاً وتابع نتيجته', icon: TestTube2, to: '/lab-requests' },
        { label: 'طلبات الأشعة', desc: 'اطلب أشعة وتابع تقريرها', icon: TestTube2, to: '/radiology' },
        { label: 'دليل مراكز الأشعة', desc: 'مراكز أشعة قريبة منك', icon: MapPin, to: '/radiology-centers' },
        { label: 'دليل المعامل', desc: 'معامل تحاليل قريبة منك', icon: MapPin, to: '/labs-directory' },
      ],
    },
    {
      id: 'family', title: 'الأسرة والطوارئ',
      items: [
        { label: 'صحة الأسرة', desc: 'ملفات أفراد أسرتك وسجلاتهم', icon: Users, to: '/family-health' },
        { label: 'التطعيمات', desc: 'سجل تطعيماتك والجرعات القادمة', icon: Syringe, to: '/vaccinations' },
        { label: 'بنك الدم', desc: 'تبرع بالدم أو اطلب وحدات دم', icon: Heart, to: '/blood-bank' },
        { label: 'الطوارئ', desc: 'تحتاج مساعدة فورية؟ اطلب سيارة إسعاف أو راجع إرشادات الإسعافات الأولية وأرقام الطوارئ.', icon: AlertTriangle, to: '/emergency', emergency: true },
      ],
    },
    {
      id: 'tools', title: 'أدوات ومساعدة',
      items: [
        { label: 'المساعد الذكي', desc: 'اسأل عن صحتك بالكتابة أو الصوت أو صورة', icon: Brain, to: '/ai-assistant' },
        { label: 'فاحص الأعراض', desc: 'حلّل أعراضك واحصل على إرشاد أولي', icon: Activity, to: '/symptom-checker' },
        { label: 'الصحة النفسية', desc: 'احجز طبيباً نفسياً أو تحدث مع المساعد', icon: Heart, to: '/mental-health' },
        { label: 'الطبيب النفسي الذكي', desc: 'محادثة دعم نفسي مع الذكاء الاصطناعي', icon: Brain, to: '/mental-health/chat' },
        { label: 'الخدمات', desc: 'كل خدمات المنصة في مكان واحد', icon: ClipboardList, to: '/services' },
        { label: 'إعدادات الحساب', desc: 'بياناتك الشخصية وكلمة المرور', icon: User, to: '/account-settings' },
      ],
    },
  ]

  const nextAppt = overview?.nextAppointment

  return (
    <div className="space-y-6">
      {/* أول شاشة: الموعد القادم + كارتان صغيران + إجراءات سريعة */}
      <section>
        <h2 className="mb-3 text-lg font-bold text-ink">{firstName ? t('نظرة عامة على صحتك، {name}', { name: firstName }) : t('نظرة عامة على صحتك')}</h2>

        <div className="rounded-2xl border border-line bg-surface p-4 shadow-sm sm:p-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex min-w-0 items-start gap-3">
              <div className="shrink-0 rounded-xl bg-info-surface p-3 text-info"><Clock3 className="h-6 w-6" /></div>
              <div className="min-w-0">
                <p className="text-sm text-ink-muted">{t('الموعد القادم')}</p>
                {nextAppt ? (
                  <>
                    <p className="mt-1 line-clamp-2 text-lg font-bold text-ink">{nextAppt.doctor || t('طبيب')}</p>
                    <p className="mt-0.5 line-clamp-2 text-sm text-ink-muted">
                      {[nextAppt.specialization, fmtDateTime(nextAppt.date, lang),
                        nextAppt.forMember ? t('لصالح: {name}', { name: nextAppt.forMember }) : null]
                        .filter(Boolean).join(' • ')}
                    </p>
                  </>
                ) : (
                  <p className="mt-1 line-clamp-2 text-lg font-bold text-ink">{overview ? t('مفيش موعد قادم') : '…'}</p>
                )}
              </div>
            </div>
            {nextAppt ? (
              <button type="button" onClick={() => setOpenWindow('upcoming')}
                className="shrink-0 rounded-xl bg-brand px-5 py-2.5 text-sm font-bold text-brand-contrast">
                {t('تفاصيل الموعد')}
              </button>
            ) : overview ? (
              <Link to="/doctors" className="shrink-0 rounded-xl bg-brand px-5 py-2.5 text-sm font-bold text-brand-contrast">
                {t('احجز موعد')}
              </Link>
            ) : null}
          </div>
        </div>

        <div className="mt-4 grid grid-cols-2 gap-4">
          <button type="button" onClick={() => setOpenWindow('medications')}
            className="rounded-2xl border border-line bg-surface p-4 text-start shadow-sm">
            <span className="flex items-center gap-2 text-sm text-ink-muted">
              <span className="rounded-lg bg-success-surface p-1.5 text-success"><Pill className="h-4 w-4" /></span>
              {t('جرعات اليوم')}
            </span>
            <span className="mt-2 block text-3xl font-bold text-ink">{overview ? overview.dosesRemaining : '…'}</span>
            <span className="mt-1 line-clamp-2 text-xs text-ink-muted">
              {overview
                ? (overview.dosesRemaining > 0
                  ? (overview.nextMedicationName ? t('التالية: {v1}', { v1: overview.nextMedicationName }) : t('{v1} جرعة متبقية', { v1: overview.dosesRemaining }))
                  : t('كل جرعات اليوم مكتملة'))
                : ''}
            </span>
          </button>
          <button type="button" onClick={() => setOpenWindow('vaccinations')}
            className="rounded-2xl border border-line bg-surface p-4 text-start shadow-sm">
            <span className="flex items-center gap-2 text-sm text-ink-muted">
              <span className="rounded-lg bg-info-surface p-1.5 text-info"><Syringe className="h-4 w-4" /></span>
              {t('التطعيمات')}
            </span>
            <span className="mt-2 block text-3xl font-bold text-ink">
              {overview ? (overview.overdueCount > 0 ? overview.overdueCount : overview.vaccinationsTotal) : '…'}
            </span>
            <span className="mt-1 line-clamp-2 text-xs text-ink-muted">
              {overview
                ? (overview.overdueCount > 0
                  ? t('{v1} تطعيم متأخر', { v1: overview.overdueCount })
                  : (overview.nextVaccine
                    ? `${overview.nextVaccine.name} • ${fmtDate(overview.nextVaccine.date, lang)}`
                    : t('لا تطعيمات قادمة')))
                : ''}
            </span>
          </button>
        </div>

        <nav aria-label={t('إجراءات سريعة')} className="mt-4 flex gap-3 overflow-x-auto pb-1">
          {quickChips.map((chip) => (
            <Link key={chip.to} to={chip.to}
              className={`flex h-16 shrink-0 items-center gap-2.5 rounded-2xl border px-4 shadow-sm ${
                chip.danger
                  ? 'border-line bg-danger-surface text-danger'
                  : 'border-line bg-surface text-ink'
              }`}>
              <chip.icon className={`h-5 w-5 shrink-0 ${chip.danger ? '' : 'text-brand'}`} />
              <span className="whitespace-nowrap text-sm font-bold">{t(chip.label)}</span>
            </Link>
          ))}
        </nav>
      </section>

      {/* جسم الداشبورد: 4 أقسام + أدوات ومساعدة */}
      {sections.map((section) => {
        const expanded = !!expandedSections[section.id]
        const visible = expanded ? section.items : section.items.slice(0, 4)
        const hiddenCount = section.items.length - 4
        return (
          <section key={section.id}>
            <div className="mb-3 flex items-baseline justify-between gap-2">
              <h2 className="text-lg font-bold text-ink">{t(section.title)}</h2>
              {hiddenCount > 0 && (
                <button type="button"
                  onClick={() => setExpandedSections((s) => ({ ...s, [section.id]: !expanded }))}
                  aria-expanded={expanded}
                  className="shrink-0 text-sm font-bold text-brand">
                  {expanded ? t('عرض أقل') : t('المزيد ({count})', { count: hiddenCount })}
                </button>
              )}
            </div>
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              {visible.map((item) => item.emergency ? (
                <div key={item.to} className="rounded-2xl border border-line bg-danger-surface p-4 shadow-sm">
                  <div className="mb-2 flex h-10 w-10 items-center justify-center rounded-xl bg-danger text-brand-contrast">
                    <item.icon className="h-5 w-5" />
                  </div>
                  <h3 className="line-clamp-2 text-sm font-bold text-ink">{t(item.label)}</h3>
                  <p className="mt-1 line-clamp-2 text-xs text-ink-muted">{t(item.desc)}</p>
                  <p className="mt-2 text-xs font-bold text-danger">
                    {t('الإسعاف:')} <a href="tel:123" className="underline underline-offset-2">123</a>
                    {' '}•{' '}{t('الشرطة:')} <a href="tel:122" className="underline underline-offset-2">122</a>
                  </p>
                  <Link to={item.to} className="mt-2 inline-block text-xs font-bold text-danger underline underline-offset-2">
                    {t('فتح صفحة الطوارئ ←')}
                  </Link>
                </div>
              ) : (
                <Link key={item.to} to={item.to}
                  className="rounded-2xl border border-line bg-surface p-4 shadow-sm transition-shadow hover:shadow-md">
                  <div className="mb-2 flex h-10 w-10 items-center justify-center rounded-xl bg-surface-2 text-brand">
                    <item.icon className="h-5 w-5" />
                  </div>
                  <h3 className="line-clamp-2 text-sm font-bold text-ink">{t(item.label)}</h3>
                  <p className="mt-1 line-clamp-2 text-xs text-ink-muted">{t(item.desc)}</p>
                </Link>
              ))}
            </div>
          </section>
        )
      })}

      {/* نوافذ عائمة — من البيانات المحملة بالفعل، بدون جلب جديد */}
      {openWindow === 'upcoming' && (
        <FloatingWindow title={t('المواعيد القادمة')} icon={Clock3} onClose={() => setOpenWindow(null)}
          footer={<Link to="/appointments" className="text-sm font-bold text-blue-600 hover:text-blue-800">{t('فتح صفحة المواعيد ←')}</Link>}>
          <p className="text-sm text-gray-600">{t('لديك')} <span className="font-bold text-gray-900">{overview?.upcomingCount ?? '—'}</span> {t('موعداً قادماً.')}</p>
          {overview?.nextAppointment && (
            <p className="mt-2 text-sm text-gray-600">
              {t('أقرب موعد:')} <span className="font-bold text-gray-900">{overview.nextAppointment.doctor || t('طبيب')}</span>
              {' — '}{fmtDateTime(overview.nextAppointment.date, lang)}
              {overview.nextAppointment.forMember && <>{' '}({t('لصالح: {name}', { name: overview.nextAppointment.forMember })})</>}
            </p>
          )}
          <p className="mt-2 text-xs text-gray-400">{t('التفاصيل الكاملة لكل موعد — الطبيب والتاريخ والمكان — متاحة في صفحة المواعيد.')}</p>
        </FloatingWindow>
      )}
      {openWindow === 'medications' && (
        <FloatingWindow title={t('الأدوية النشطة')} icon={Pill} onClose={() => setOpenWindow(null)}
          footer={<Link to="/medications" className="text-sm font-bold text-blue-600 hover:text-blue-800">{t('فتح صفحة تذكير ومتابعة الأدوية ←')}</Link>}>
          <p className="text-sm text-gray-600">{t('لديك')} <span className="font-bold text-gray-900">{overview?.activeMedications ?? '—'}</span> {t('دواءً نشطاً حالياً.')}</p>
          {overview && (
            <p className="mt-2 text-sm text-gray-600">
              {overview.dosesRemaining > 0
                ? <>{t('متبقٍ')} <span className="font-bold text-gray-900">{overview.dosesRemaining}</span> {t('جرعة اليوم')}{overview.nextMedicationName ? <> — {t('التالية: {name}', { name: overview.nextMedicationName })}</> : ''}.</>
                : t('كل جرعات اليوم مكتملة.')}
            </p>
          )}
          <p className="mt-2 text-xs text-gray-400">{t('الجرعات ومواعيد التناول والتذكيرات متاحة في صفحة تذكير ومتابعة الأدوية.')}</p>
        </FloatingWindow>
      )}
      {openWindow === 'vaccinations' && (
        <FloatingWindow title={t('التطعيمات')} icon={Syringe} onClose={() => setOpenWindow(null)}
          footer={<Link to="/vaccinations" className="text-sm font-bold text-blue-600 hover:text-blue-800">{t('فتح صفحة التطعيمات ←')}</Link>}>
          <p className="text-sm text-gray-600">{t('لديك')} <span className="font-bold text-gray-900">{overview?.vaccinationsTotal ?? '—'}</span> {t('تطعيماً مسجلاً في ملفك.')}</p>
          {overview && overview.overdueCount > 0 && (
            <p className="mt-2 text-sm font-semibold text-red-600">{t('لديك {count} تطعيم متأخر — راجع صفحة التطعيمات.', { count: overview.overdueCount })}</p>
          )}
          {overview?.nextVaccine && (
            <p className="mt-2 text-sm text-gray-600">{t('التطعيم القادم:')} <span className="font-bold text-gray-900">{overview.nextVaccine.name}</span> — {fmtDate(overview.nextVaccine.date, lang)}</p>
          )}
          <p className="mt-2 text-xs text-gray-400">{t('سجل التطعيمات الكامل والجرعات القادمة متاح في صفحة التطعيمات.')}</p>
        </FloatingWindow>
      )}
    </div>
  )
}


// ────────────────────────────────────────────────────────────
// push20: لوحات مركزية لكل دور من أدوار مزودي الخدمة
// (طبيب / مستشفى / صيدلية / معمل / مركز أشعة).
// كل رقم في النظرة العامة يأتي من نقطة نهاية حقيقية تقبل الدور،
// وكل بطاقة تفتح صفحة موجودة يقبلها الدور — بلا روابط ميتة،
// بلا أسعار، بلا عدّادات حصة. الفشل في أي جلب يترك البطاقة
// على '…' بدل رقم مختلق (fail-open مثل لوحة المريض).
// ────────────────────────────────────────────────────────────

// جلب آمن: يرجع null عند أي فشل بدل رمي استثناء
function okJson(promise) {
  return promise.then((r) => (r.ok ? r.json() : null)).catch(() => null)
}

// القوائم تأتي مصفوفة مباشرة (طلبات التحاليل/الأشعة/الأدوية)
// أو داخل مفتاح (المواعيد/الاستشارات/الوصفات/المرضى) —
// نفس أنماط الصفحات التي تستدعي هذه النقاط أصلاً
function toList(data, ...keys) {
  if (Array.isArray(data)) return data
  for (const k of keys) {
    if (data && Array.isArray(data[k])) return data[k]
  }
  return []
}

const HUB_GRADIENTS = {
  doctor: 'from-blue-700 to-indigo-600',
  hospital: 'from-teal-700 to-cyan-600',
  pharmacy: 'from-emerald-700 to-green-600',
  lab: 'from-violet-700 to-purple-600',
  radiology_center: 'from-amber-600 to-orange-600',
}

function HubHero({ role, name, subtitle }) {
  const { t } = useLanguage()
  return (
    <div className={`rounded-2xl bg-gradient-to-l ${HUB_GRADIENTS[role] || HUB_GRADIENTS.doctor} p-7 text-white`}>
      <p className="text-sm text-white/80">{t(roleDescriptions[role] || 'لوحة مزود الخدمة')}</p>
      <h2 className="mt-2 text-2xl font-bold">{name}</h2>
      {subtitle && <p className="mt-2 text-sm text-white/85">{subtitle}</p>}
    </div>
  )
}

// حالات الاعتماد كما يرجعها الخادم فعلاً:
// ProviderRegistration.status ‏(pending/approved/rejected/more_information)‏
// أو Doctor.is_verified (true → approved ، false → pending)
const ACCREDITATION_STATUS = {
  approved: { label: 'معتمد', text: 'text-emerald-600', chip: 'bg-emerald-50 text-emerald-700' },
  pending: { label: 'قيد المراجعة', text: 'text-amber-600', chip: 'bg-amber-50 text-amber-700' },
  more_information: { label: APPROVAL_STATUS_LABELS.more_information, text: 'text-amber-600', chip: 'bg-amber-50 text-amber-700' },
  rejected: { label: 'مرفوض', text: 'text-red-600', chip: 'bg-red-50 text-red-700' },
}

// بطاقة بيانات الاعتماد — الحالة من الخادم فقط.
// إن لم تصل حالة معروفة لا يظهر أي ادعاء بالاعتماد.
function ProviderAccreditation({ user, status, canEdit, licenseNumber, address, city, phone }) {
  const { t } = useLanguage()
  const [open, setOpen] = useState(false)
  const meta = status ? ACCREDITATION_STATUS[status] : null
  const name = user.profile?.legal_name || user.profile?.first_name || user.email
  return (
    <>
      <div
        onClick={() => setOpen(true)}
        role="button"
        tabIndex={0}
        onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setOpen(true) } }}
        className="sehaty-interactive cursor-pointer rounded-2xl border border-gray-100 bg-white p-6 shadow-sm hover:shadow-lg hover:border-blue-200"
      >
        <h3 className="text-lg font-bold text-gray-900">{t('بيانات الاعتماد')}</h3>
        <div className="mt-4 grid gap-4 text-sm text-gray-600 md:grid-cols-2">
          {!['doctor', 'nurse'].includes(user.user_type) && <p><span className="font-semibold text-gray-900">{t('الترخيص:')}</span> {licenseNumber || user.profile?.license_number || t('غير متاح')}</p>}
          {meta && <p><span className="font-semibold text-gray-900">{t('الحالة:')}</span> <span className={meta.text}>{t(meta.label)}</span></p>}
          <p><span className="font-semibold text-gray-900">{t('العنوان:')}</span> {address || user.profile?.address || t('غير متاح')}</p>
          <p><span className="font-semibold text-gray-900">{t('المدينة:')}</span> {city || user.profile?.city || t('غير متاح')}</p>
          {phone && <p><span className="font-semibold text-gray-900">{t('الهاتف:')}</span> {phone}</p>}
        </div>
        <p className="mt-3 text-xs font-medium text-blue-600/80">{t('اضغط لعرض التفاصيل ←')}</p>
      </div>
      {open && (
        <FloatingWindow title={t('بيانات الاعتماد')} icon={ShieldCheck} onClose={() => setOpen(false)}
          footer={<Link to="/account-settings" className="text-sm font-bold text-blue-600 hover:text-blue-800">{t('فتح إعدادات الحساب ←')}</Link>}>
          <dl className="space-y-2 text-sm">
            <div className="flex justify-between gap-4 rounded-xl bg-gray-50 px-4 py-2.5"><dt className="text-gray-500">{t('الاسم')}</dt><dd className="font-semibold text-gray-900">{name}</dd></div>
            {!['doctor', 'nurse'].includes(user.user_type) && <div className="flex justify-between gap-4 rounded-xl bg-gray-50 px-4 py-2.5"><dt className="text-gray-500">{t('الترخيص')}</dt><dd className="font-semibold text-gray-900">{licenseNumber || user.profile?.license_number || t('غير متاح')}</dd></div>}
            {meta && <div className={`flex justify-between gap-4 rounded-xl px-4 py-2.5 ${meta.chip}`}><dt>{t('الحالة')}</dt><dd className="font-semibold">{t(meta.label)}</dd></div>}
            <div className="flex justify-between gap-4 rounded-xl bg-gray-50 px-4 py-2.5"><dt className="text-gray-500">{t('العنوان')}</dt><dd className="font-semibold text-gray-900">{address || user.profile?.address || t('غير متاح')}</dd></div>
            <div className="flex justify-between gap-4 rounded-xl bg-gray-50 px-4 py-2.5"><dt className="text-gray-500">{t('المدينة')}</dt><dd className="font-semibold text-gray-900">{city || user.profile?.city || t('غير متاح')}</dd></div>
            {phone && <div className="flex justify-between gap-4 rounded-xl bg-gray-50 px-4 py-2.5"><dt className="text-gray-500">{t('الهاتف')}</dt><dd className="font-semibold text-gray-900">{phone}</dd></div>}
          </dl>
          <p className="mt-3 text-xs text-gray-400">{canEdit ? t('يمكنك تحديث بياناتك المهنية من صفحة إعدادات الحساب.') : t('لتحديث بيانات الاعتماد تواصل مع إدارة المنصة من صفحة إعدادات الحساب.')}</p>
        </FloatingWindow>
      )}
    </>
  )
}

// ── الطبيب ──────────────────────────────────────────────────
// النظرة العامة: GET /api/appointments/stats (يقبل الطبيب) +
// GET /api/doctors/me (الملف + الإحصائيات) +
// GET /api/consultations (بانتظار التأكيد) +
// GET /api/doctors/me/patients (عدد المرضى) +
// GET /api/prescriptions (الوصفات النشطة).
// بلا بطاقة متابعة أدوية (الرابط ميت: يتطلب صف Patient).
function DoctorHub({ user, token }) {
  const { t } = useLanguage()
  const [overview, setOverview] = useState(null)
  const [doctor, setDoctor] = useState(null)
  const [openWindow, setOpenWindow] = useState(null) // 'appointments' | 'consultations'
  useEffect(() => {
    let cancelled = false
    const headers = { Authorization: `Bearer ${token}` }
    Promise.all([
      okJson(fetch('/api/appointments/stats', { headers })),
      okJson(fetch('/api/doctors/me', { headers })),
      okJson(fetch('/api/consultations', { headers })),
      okJson(fetch('/api/doctors/me/patients', { headers })),
      okJson(fetch('/api/prescriptions', { headers })),
    ]).then(([statsData, meData, consData, patientsData, rxData]) => {
      if (cancelled) return
      const consultations = toList(consData, 'consultations')
      const prescriptions = toList(rxData, 'prescriptions')
      setDoctor(meData?.doctor || null)
      setOverview({
        pendingAppointments: statsData?.pending ?? null,
        upcomingAppointments: statsData?.upcoming ?? null,
        completedAppointments: statsData?.completed ?? null,
        patientsCount: toList(patientsData, 'patients').length,
        pendingConsultations: consultations.filter((c) => c.status === 'requested').length,
        acceptedConsultations: consultations.filter((c) => c.status === 'accepted').length,
        completedConsultations: consultations.filter((c) => c.status === 'completed').length,
        activePrescriptions: prescriptions.filter((rx) => rx.status === 'active').length,
        sentPrescriptions: prescriptions.filter((rx) => rx.status === 'sent_to_pharmacy').length,
      })
    })
    return () => { cancelled = true }
  }, [token])

  const name = doctor
    ? ([doctor.first_name, doctor.last_name].filter(Boolean).join(' ') || user.email)
    : (user.profile?.first_name || user.profile?.legal_name || user.email)
  const doctorStatus = doctor?.is_verified === true ? 'approved' : doctor?.is_verified === false ? 'pending' : null
  const subtitle = doctor?.specialization
    ? (doctor.clinic_name
      ? t('تخصص: {specialization} • {clinic}', { specialization: doctor.specialization, clinic: doctor.clinic_name })
      : t('تخصص: {specialization}', { specialization: doctor.specialization }))
    : t('إدارة المرضى والمواعيد والاستشارات')

  const quickActions = [
    { label: t('لوحة الطبيب'), desc: t('بروفايلك وعياداتك وخدماتك وأسعارك وجدولك'), icon: Stethoscope, color: 'blue', to: '/provider' },
    { label: t('صندوق الطلبات'), desc: t('مواعيد واستشارات وزيارات مرضاك بحالات موحدة'), icon: ClipboardList, color: 'indigo', to: '/provider?tab=inbox' },
    { label: t('إدارة المرضى'), desc: t('مرضاك المرتبطون بك وملفاتهم المصرح بها فقط'), icon: Users, color: 'blue', to: '/doctor/patients' },
    { label: t('المواعيد'), desc: t('استعرض وأكّد مواعيد مرضاك'), icon: Clock3, color: 'blue', to: '/appointments' },
    { label: t('الاستشارات المرئية'), desc: t('استشارات الفيديو — قبول أو اعتذار أو توثيق'), icon: Video, color: 'indigo', to: '/consultations' },
    { label: t('الوصفات الطبية'), desc: t('اكتب الوصفات وأرسلها للصيدلية'), icon: ClipboardList, color: 'purple', to: '/prescriptions' },
  ]
  const requestServices = [
    { label: t('طلبات التحاليل'), desc: t('اطلب تحليلاً لأحد مرضاك وتابع حالة الطلب'), icon: TestTube2, color: 'green', to: '/lab-requests' },
    { label: t('طلبات الأشعة'), desc: t('اطلب أشعة لأحد مرضاك وتابع حالة الطلب'), icon: Languages, color: 'amber', to: '/radiology' },
  ]

  return (
    <div className="space-y-8">
      <HubHero role="doctor" name={name} subtitle={subtitle} />
      <section>
        <h2 className="mb-3 text-lg font-bold text-gray-900">{t('نظرة عامة على عملك')}</h2>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <OverviewCard
            label={t('المواعيد القادمة')} icon={Clock3} tone="blue"
            main={overview?.upcomingAppointments ?? '…'}
            sub={overview ? t('{v1} موعد بانتظار التأكيد', {v1: overview.pendingAppointments ?? 0}) : ''}
            onClick={() => setOpenWindow('appointments')}
          />
          <OverviewCard
            label={t('مرضاي')} icon={Users} tone="green"
            main={overview ? t('{v1} مريض', {v1: overview.patientsCount}) : '…'}
            sub={t('مرضى لديهم موعد معك')}
            to="/doctor/patients"
          />
          <OverviewCard
            label={t('استشارات بانتظار التأكيد')} icon={Video} tone="amber"
            main={overview ? t('{v1} استشارة', {v1: overview.pendingConsultations}) : '…'}
            sub={overview ? t('{v1} مؤكدة • {v2} مكتملة', {v1: overview.acceptedConsultations, v2: overview.completedConsultations}) : ''}
            onClick={() => setOpenWindow('consultations')}
          />
          <OverviewCard
            label={t('وصفات نشطة')} icon={ClipboardList} tone="purple"
            main={overview ? t('{v1} وصفة', {v1: overview.activePrescriptions}) : '…'}
            sub={overview ? t('{v1} وصفة أُرسلت للصيدلية', {v1: overview.sentPrescriptions}) : ''}
            to="/prescriptions"
          />
        </div>
      </section>

      <PatientHubSection title={t('إجراءات سريعة')} subtitle={t('أكثر ما تحتاجه في نقرة واحدة')}>
        {quickActions.map((a) => <PatientHubCard key={a.to} {...a} />)}
      </PatientHubSection>

      <PatientHubSection title={t('الطلبات والملفات')} subtitle={t('تحاليل وأشعة تطلبها لمرضاك وتتابع حالتها')}>
        {requestServices.map((s) => <PatientHubCard key={s.to} {...s} />)}
      </PatientHubSection>

      <AvailabilityEditor token={token} />
      <ConsultationFeeEditor token={token} />

      <ProviderAccreditation
        user={user} status={doctorStatus} canEdit
        licenseNumber={doctor?.license_number}
        address={doctor?.clinic_address}
        city={user.profile?.city}
        phone={doctor?.phone}
      />

      {openWindow === 'appointments' && (
        <FloatingWindow title={t('المواعيد')} icon={Clock3} onClose={() => setOpenWindow(null)}
          footer={<Link to="/appointments" className="text-sm font-bold text-blue-600 hover:text-blue-800">{t('فتح صفحة المواعيد ←')}</Link>}>
          <p className="text-sm text-gray-600">{t('لديك')} <span className="font-bold text-gray-900">{overview?.upcomingAppointments ?? '—'}</span> {t('موعداً قادماً، منها')} <span className="font-bold text-gray-900">{overview?.pendingAppointments ?? '—'}</span> {t('بانتظار التأكيد، وأكملت')} <span className="font-bold text-gray-900">{overview?.completedAppointments ?? '—'}</span> {t('موعداً.')}</p>
          <p className="mt-2 text-xs text-gray-400">{t('التأكيد والإتمام والإلغاء متاحة من صفحة المواعيد.')}</p>
        </FloatingWindow>
      )}
      {openWindow === 'consultations' && (
        <FloatingWindow title={t('الاستشارات')} icon={Video} onClose={() => setOpenWindow(null)}
          footer={<Link to="/consultations" className="text-sm font-bold text-blue-600 hover:text-blue-800">{t('فتح صفحة الاستشارات ←')}</Link>}>
          <p className="text-sm text-gray-600">{t('لديك')} <span className="font-bold text-gray-900">{overview?.pendingConsultations ?? '—'}</span> {t('استشارة بانتظار التأكيد، و')}<span className="font-bold text-gray-900">{overview?.acceptedConsultations ?? '—'}</span> {t('مؤكدة، و')}<span className="font-bold text-gray-900">{overview?.completedConsultations ?? '—'}</span> {t('مكتملة.')}</p>
          <p className="mt-2 text-xs text-gray-400">{t('القبول والاعتذار وتوثيق التشخيص وغرفة الفيديو متاحة من صفحة الاستشارات.')}</p>
        </FloatingWindow>
      )}
    </div>
  )
}


// ── المستشفى ───────────────────────────────────────────────
// النظرة العامة: GET /api/lab-requests + GET /api/radiology-requests
// (مصفوفتان مباشرتان، غير مخصصة لمستشفى معين — الأعداد موسومة
// بصراحة "على مستوى المنصة"). بلا بطاقة مواعيد (403 للخادم)،
// بلا بطاقة مرضى أو استشارات أو وصفات، وبلا بطاقة تحويل بنك دم
// (لا توجد صفحة لها). حالة الاعتماد من user.profile.status.
function HospitalHub({ user, token }) {
  const { t } = useLanguage()
  const [overview, setOverview] = useState(null)
  const [openWindow, setOpenWindow] = useState(null) // 'lab' | 'radiology'
  useEffect(() => {
    let cancelled = false
    const headers = { Authorization: `Bearer ${token}` }
    Promise.all([
      okJson(fetch('/api/lab-requests', { headers })),
      okJson(fetch('/api/radiology-requests', { headers })),
    ]).then(([labData, radData]) => {
      if (cancelled) return
      const lab = toList(labData, 'requests', 'lab_requests')
      const rad = toList(radData, 'requests', 'radiology_requests')
      setOverview({
        labPending: lab.filter((r) => r.status === 'requested').length,
        labApproved: lab.filter((r) => r.status === 'approved').length,
        labDone: lab.filter((r) => ['results_uploaded', 'completed'].includes(r.status)).length,
        radPending: rad.filter((r) => r.status === 'requested').length,
        radReports: rad.filter((r) => r.status === 'report_uploaded').length,
        radRejected: rad.filter((r) => r.status === 'rejected').length,
      })
    })
    return () => { cancelled = true }
  }, [token])

  const name = user.profile?.legal_name || user.profile?.first_name || user.email
  const services = [
    { label: t('طلبات التحاليل'), desc: t('اطّلع على طلبات التحاليل على المنصة'), icon: TestTube2, color: 'green', to: '/lab-requests' },
    { label: t('طلبات الأشعة'), desc: t('اطّلع على طلبات الأشعة على المنصة'), icon: Languages, color: 'amber', to: '/radiology' },
  ]
  const directoryServices = [
    { label: t('دليل المستشفيات'), desc: t('اعرض موقع مستشفاك في الدليل العام'), icon: Hospital, color: 'blue', to: '/hospitals' },
    { label: t('بنك الدم'), desc: t('اطلب وحدات دم أو سجّل تبرعاً من الصفحة العامة'), icon: Heart, color: 'red', to: '/blood-bank' },
  ]

  return (
    <div className="space-y-8">
      <HubHero role="hospital" name={name} subtitle={t('متابعة طلبات التحاليل والأشعة الواردة على المنصة')} />
      <section>
        <h2 className="mb-3 text-lg font-bold text-gray-900">{t('نظرة عامة على الطلبات')}</h2>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <OverviewCard
            label={t('طلبات تحاليل بانتظار المراجعة')} icon={TestTube2} tone="amber"
            main={overview ? t('{v1} طلب', {v1: overview.labPending}) : '…'}
            sub={t('على مستوى المنصة')}
            onClick={() => setOpenWindow('lab')}
          />
          <OverviewCard
            label={t('طلبات أشعة بانتظار المعالجة')} icon={Languages} tone="amber"
            main={overview ? t('{v1} طلب', {v1: overview.radPending}) : '…'}
            sub={t('على مستوى المنصة')}
            onClick={() => setOpenWindow('radiology')}
          />
          <OverviewCard
            label={t('نتائج تحاليل مكتملة')} icon={CheckCircle} tone="green"
            main={overview ? t('{v1} نتيجة', {v1: overview.labDone}) : '…'}
            sub={overview ? t('{v1} طلب معتمد', {v1: overview.labApproved}) : ''}
            to="/lab-requests"
          />
          <OverviewCard
            label={t('تقارير أشعة جاهزة')} icon={FileText} tone="blue"
            main={overview ? t('{v1} تقرير', {v1: overview.radReports}) : '…'}
            sub={overview ? t('{v1} طلب مرفوض', {v1: overview.radRejected}) : ''}
            to="/radiology"
          />
        </div>
      </section>

      <PatientHubSection title={t('الطلبات')} subtitle={t('اطّلع على الطلبات الواردة — القوائم تشمل كل الطلبات على المنصة')}>
        {services.map((s) => <PatientHubCard key={s.to} {...s} />)}
      </PatientHubSection>

      <PatientHubSection title={t('الدليل والخدمات')} subtitle={t('ظهور مستشفاك وخدمات عامة')}>
        {directoryServices.map((s) => <PatientHubCard key={s.to} {...s} />)}
      </PatientHubSection>

      <ProviderAccreditation user={user} status={user.profile?.status || null} />

      {openWindow === 'lab' && (
        <FloatingWindow title={t('طلبات التحاليل')} icon={TestTube2} onClose={() => setOpenWindow(null)}
          footer={<Link to="/lab-requests" className="text-sm font-bold text-blue-600 hover:text-blue-800">{t('فتح صفحة طلبات التحاليل ←')}</Link>}>
          <p className="text-sm text-gray-600">{t('يوجد')} <span className="font-bold text-gray-900">{overview?.labPending ?? '—'}</span> {t('طلب تحليل بانتظار المراجعة، و')}<span className="font-bold text-gray-900">{overview?.labDone ?? '—'}</span> {t('نتيجة مكتملة.')}</p>
          <p className="mt-2 text-xs text-gray-400">{t('هذه القائمة تشمل جميع الطلبات على المنصة؛ لا يوجد بعد عرض مخصص لطلبات مستشفاك فقط، ولا تملك المستشفى اعتماد الطلبات أو رفضها.')}</p>
        </FloatingWindow>
      )}
      {openWindow === 'radiology' && (
        <FloatingWindow title={t('طلبات الأشعة')} icon={Languages} onClose={() => setOpenWindow(null)}
          footer={<Link to="/radiology" className="text-sm font-bold text-blue-600 hover:text-blue-800">{t('فتح صفحة طلبات الأشعة ←')}</Link>}>
          <p className="text-sm text-gray-600">{t('يوجد')} <span className="font-bold text-gray-900">{overview?.radPending ?? '—'}</span> {t('طلب أشعة بانتظار المعالجة، و')}<span className="font-bold text-gray-900">{overview?.radReports ?? '—'}</span> {t('تقرير جاهز.')}</p>
          <p className="mt-2 text-xs text-gray-400">{t('هذه القائمة تشمل جميع الطلبات على المنصة؛ لا يوجد بعد عرض مخصص لطلبات مستشفاك فقط.')}</p>
        </FloatingWindow>
      )}
    </div>
  )
}

// ── الصيدلية ────────────────────────────────────────────────
// النظرة العامة: GET /api/prescriptions (المرسلة إليّ فقط) +
// GET /api/pharmacy-orders (طلبات الصيدلية فقط).
// بلا بطاقة /medications (رابط ميت: يتطلب صف Patient)،
// بلا بطاقة مواعيد (المسار لا يقبل الصيدلية أصلاً).
function PharmacyHub({ user, token }) {
  const { t } = useLanguage()
  const [overview, setOverview] = useState(null)
  const [openWindow, setOpenWindow] = useState(null) // 'prescriptions' | 'orders'
  useEffect(() => {
    let cancelled = false
    const headers = { Authorization: `Bearer ${token}` }
    Promise.all([
      okJson(fetch('/api/prescriptions', { headers })),
      okJson(fetch('/api/pharmacy-orders', { headers })),
    ]).then(([rxData, ordersData]) => {
      if (cancelled) return
      const prescriptions = toList(rxData, 'prescriptions')
      const orders = toList(ordersData, 'orders', 'pharmacy_orders')
      setOverview({
        rxToDispense: prescriptions.filter((rx) => rx.status === 'sent_to_pharmacy').length,
        rxDispensed: prescriptions.filter((rx) => rx.status === 'dispensed').length,
        rxActive: prescriptions.filter((rx) => rx.status === 'active').length,
        ordersPending: orders.filter((o) => o.status === 'pending').length,
        ordersConfirmed: orders.filter((o) => o.status === 'confirmed').length,
        ordersDispensed: orders.filter((o) => o.status === 'dispensed').length,
        ordersOutForDelivery: orders.filter((o) => o.status === 'out_for_delivery').length,
        ordersDelivered: orders.filter((o) => o.status === 'delivered').length,
      })
    })
    return () => { cancelled = true }
  }, [token])

  const name = user.profile?.legal_name || user.profile?.first_name || user.email
  const services = [
    { label: t('الوصفات الطبية'), desc: t('الوصفات المرسلة إليك — اعرضها واصرفها'), icon: ClipboardList, color: 'purple', to: '/prescriptions' },
    { label: t('طلبات الأدوية'), desc: t('طلبات الأدوية — تأكيد وإرسال مندوب وصرف'), icon: Pill, color: 'green', to: '/medication-orders' },
    { label: t('دليل الصيدليات'), desc: t('اعرض موقع صيدليتك في الدليل العام'), icon: MapPin, color: 'teal', to: '/pharmacies' },
    { label: t('إعدادات الحساب'), desc: t('بياناتك الشخصية وكلمة المرور'), icon: User, color: 'purple', to: '/account-settings' },
  ]

  return (
    <div className="space-y-8">
      <HubHero role="pharmacy" name={name} subtitle={t('صرف الوصفات وإدارة طلبات الأدوية')} />
      <section>
        <h2 className="mb-3 text-lg font-bold text-gray-900">{t('نظرة عامة على عملك')}</h2>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <OverviewCard
            label={t('وصفات بانتظار الصرف')} icon={ClipboardList} tone="amber"
            main={overview ? t('{v1} وصفة', {v1: overview.rxToDispense}) : '…'}
            sub={overview ? t('{v1} وصفة نشطة', {v1: overview.rxActive}) : ''}
            onClick={() => setOpenWindow('prescriptions')}
          />
          <OverviewCard
            label={t('وصفات تم صرفها')} icon={CheckCircle} tone="green"
            main={overview ? t('{v1} وصفة', {v1: overview.rxDispensed}) : '…'}
            sub={t('وصفات صرفتها من قبل')}
            to="/prescriptions"
          />
          <OverviewCard
            label={t('طلبات أدوية قيد الانتظار')} icon={Pill} tone="amber"
            main={overview ? t('{v1} طلب', {v1: overview.ordersPending}) : '…'}
            sub={overview ? t('{v1} مؤكد · {v2} خرج للتوصيل', {v1: overview.ordersConfirmed, v2: overview.ordersOutForDelivery}) : ''}
            onClick={() => setOpenWindow('orders')}
          />
          <OverviewCard
            label={t('طلبات أدوية تم صرفها')} icon={CheckCircle} tone="green"
            main={overview ? t('{v1} طلب', {v1: overview.ordersDispensed}) : '…'}
            sub={overview ? t('{v1} طلب تم توصيله', {v1: overview.ordersDelivered}) : ""}
            to="/medication-orders"
          />
        </div>
      </section>

      <PatientHubSection title={t('خدمات الصيدلية')} subtitle={t('كل ما يخص الصيدلية في مكان واحد')}>
        {services.map((s) => <PatientHubCard key={s.to} {...s} />)}
      </PatientHubSection>

      <ProviderAccreditation user={user} status={user.profile?.status || null} />

      {openWindow === 'prescriptions' && (
        <FloatingWindow title={t('الوصفات الطبية')} icon={ClipboardList} onClose={() => setOpenWindow(null)}
          footer={<Link to="/prescriptions" className="text-sm font-bold text-blue-600 hover:text-blue-800">{t('فتح صفحة الوصفات ←')}</Link>}>
          <p className="text-sm text-gray-600">{t('لديك')} <span className="font-bold text-gray-900">{overview?.rxToDispense ?? '—'}</span> {t('وصفة بانتظار الصرف، وصرفت')} <span className="font-bold text-gray-900">{overview?.rxDispensed ?? '—'}</span> {t('وصفة.')}</p>
          <p className="mt-2 text-xs text-gray-400">{t('تظهر هنا فقط الوصفات المرسلة إلى صيدليتك. الصرف متاح من صفحة الوصفات.')}</p>
        </FloatingWindow>
      )}
      {openWindow === 'orders' && (
        <FloatingWindow title={t('طلبات الأدوية')} icon={Pill} onClose={() => setOpenWindow(null)}
          footer={<Link to="/medication-orders" className="text-sm font-bold text-blue-600 hover:text-blue-800">{t('فتح صفحة طلبات الأدوية ←')}</Link>}>
          <p className="text-sm text-gray-600">{t('لديك')} <span className="font-bold text-gray-900">{overview?.ordersPending ?? '—'}</span> {t('طلب قيد الانتظار، و')}<span className="font-bold text-gray-900">{overview?.ordersConfirmed ?? '—'}</span> {t('مؤكد، و')}<span className="font-bold text-gray-900">{overview?.ordersDispensed ?? '—'}</span> {t('تم صرفه، و')}<span className="font-bold text-gray-900">{overview?.ordersDelivered ?? '—'}</span> {t('تم توصيله.')}</p>
          <p className="mt-2 text-xs text-gray-400">{t('التأكيد وإرسال المندوب والصرف والإلغاء متاحة من صفحة طلبات الأدوية.')}</p>
        </FloatingWindow>
      )}
    </div>
  )
}

// ── المعمل ──────────────────────────────────────────────────
// النظرة العامة: GET /api/lab-requests (مصفوفة مباشرة).
// الاعتماد يحدد التجهيز والميعاد والتعليمات، ورفع النتائج يعمل
// لأي طلب بعد اعتماده (أُصلح قيد الصلاحيات في push21)؛
// الرفض والإشعار تعمل.
// بلا بطاقة مواعيد (403)، بلا بطاقة أشعة (المسار لا يقبل المعمل).
function LabHub({ user, token }) {
  const { t } = useLanguage()
  const [overview, setOverview] = useState(null)
  const [openWindow, setOpenWindow] = useState(null) // 'requests'
  useEffect(() => {
    let cancelled = false
    const headers = { Authorization: `Bearer ${token}` }
    okJson(fetch('/api/lab-requests', { headers })).then((labData) => {
      if (cancelled) return
      const lab = toList(labData, 'requests', 'lab_requests')
      setOverview({
        pending: lab.filter((r) => r.status === 'requested').length,
        approved: lab.filter((r) => r.status === 'approved').length,
        uploaded: lab.filter((r) => r.status === 'results_uploaded').length,
        completed: lab.filter((r) => r.status === 'completed').length,
        rejected: lab.filter((r) => r.status === 'rejected').length,
      })
    })
    return () => { cancelled = true }
  }, [token])

  const name = user.profile?.legal_name || user.profile?.first_name || user.email
  const services = [
    { label: t('طلبات التحاليل'), desc: t('راجع الطلبات وحدد التجهيز والميعاد والتعليمات ثم اعتمدها أو ارفضها، وارفع النتائج بعد الاعتماد'), icon: TestTube2, color: 'green', to: '/lab-requests' },
    { label: t('دليل المعامل'), desc: t('اعرض موقع معملك في الدليل العام'), icon: MapPin, color: 'cyan', to: '/labs-directory' },
    { label: t('إعدادات الحساب'), desc: t('بياناتك الشخصية وكلمة المرور'), icon: User, color: 'purple', to: '/account-settings' },
  ]

  return (
    <div className="space-y-8">
      <HubHero role="lab" name={name} subtitle={t('تحديد التجهيز والميعاد والتعليمات والاعتماد ورفع النتائج')} />
      <section>
        <h2 className="mb-3 text-lg font-bold text-gray-900">{t('نظرة عامة على الطلبات')}</h2>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <OverviewCard
            label={t('طلبات بانتظار الاعتماد')} icon={Clock3} tone="amber"
            main={overview ? t('{v1} طلب', {v1: overview.pending}) : '…'}
            sub={overview ? t('{v1} طلب مرفوض', {v1: overview.rejected}) : ''}
            onClick={() => setOpenWindow('requests')}
          />
          <OverviewCard
            label={t('طلبات معتمدة')} icon={CheckCircle} tone="blue"
            main={overview ? t('{v1} طلب', {v1: overview.approved}) : '…'}
            sub={t('بانتظار رفع النتائج')}
            to="/lab-requests"
          />
          <OverviewCard
            label={t('نتائج مرفوعة')} icon={FileText} tone="purple"
            main={overview ? t('{v1} نتيجة', {v1: overview.uploaded}) : '…'}
            sub={t('بانتظار إشعار المريض')}
            to="/lab-requests"
          />
          <OverviewCard
            label={t('طلبات مكتملة')} icon={CheckCircle} tone="green"
            main={overview ? t('{v1} طلب', {v1: overview.completed}) : '…'}
            sub={t('اكتملت وأُشعر المريض')}
            to="/lab-requests"
          />
        </div>
      </section>

      <div className="rounded-2xl border border-green-200 bg-green-50 p-4 text-sm text-green-800">
        <span className="font-bold">{t('كيف تعمل الطلبات الآن:')}{' '}</span>
        {t('عند الاعتماد حدد التجهيز والميعاد والتعليمات لكل فحص من صفحة الطلبات، وبعدها ارفع النتائج لأي طلب معتمد — بما فيها طلبات المرضى والأطباء.')}
      </div>

      <PatientHubSection title={t('خدمات المعمل')} subtitle={t('كل ما يخص المعمل في مكان واحد')}>
        {services.map((s) => <PatientHubCard key={s.to} {...s} />)}
      </PatientHubSection>

      <ProviderAccreditation user={user} status={user.profile?.status || null} />

      {openWindow === 'requests' && (
        <FloatingWindow title={t('طلبات التحاليل')} icon={TestTube2} onClose={() => setOpenWindow(null)}
          footer={<Link to="/lab-requests" className="text-sm font-bold text-blue-600 hover:text-blue-800">{t('فتح صفحة طلبات التحاليل ←')}</Link>}>
          <p className="text-sm text-gray-600">{t('لديك')} <span className="font-bold text-gray-900">{overview?.pending ?? '—'}</span> {t('طلب بانتظار الاعتماد، و')}<span className="font-bold text-gray-900">{overview?.approved ?? '—'}</span> {t('معتمداً، و')}<span className="font-bold text-gray-900">{overview?.uploaded ?? '—'}</span> {t('نتيجة مرفوعة، و')}<span className="font-bold text-gray-900">{overview?.completed ?? '—'}</span> {t('مكتملاً.')}</p>
          <p className="mt-2 text-xs text-gray-400">{t('الاعتماد (مع التجهيز والميعاد والتعليمات) والرفض ورفع النتائج والإشعار متاحة من صفحة طلبات التحاليل. القائمة تشمل كل الطلبات على المنصة، وليست مخصصة لمعملك فقط.')}</p>
        </FloatingWindow>
      )}
    </div>
  )
}

// ── مركز الأشعة ─────────────────────────────────────────────
// النظرة العامة: GET /api/radiology-requests (مصفوفة مباشرة).
// الاعتماد موجود الآن (push21): المركز يحدد التجهيز والميعاد
// والتعليمات ثم يعتمد، وبعدها يرفع الصور والتقارير لأي طلب
// معتمد (أُصلح قيد الصلاحيات)؛ والرفض والمشاركة تعمل.
// بلا بطاقة مواعيد (403)، بلا بطاقة تحاليل (المسار لا يقبل المركز).
function RadiologyHub({ user, token }) {
  const { t } = useLanguage()
  const [overview, setOverview] = useState(null)
  const [openWindow, setOpenWindow] = useState(null) // 'requests'
  useEffect(() => {
    let cancelled = false
    const headers = { Authorization: `Bearer ${token}` }
    okJson(fetch('/api/radiology-requests', { headers })).then((radData) => {
      if (cancelled) return
      const rad = toList(radData, 'requests', 'radiology_requests')
      setOverview({
        pending: rad.filter((r) => r.status === 'requested').length,
        approved: rad.filter((r) => r.status === 'approved').length,
        images: rad.filter((r) => r.status === 'images_uploaded').length,
        reports: rad.filter((r) => r.status === 'report_uploaded').length,
        rejected: rad.filter((r) => r.status === 'rejected').length,
      })
    })
    return () => { cancelled = true }
  }, [token])

  const name = user.profile?.legal_name || user.profile?.first_name || user.email
  const services = [
    { label: t('طلبات الأشعة'), desc: t('راجع الطلبات وحدد التجهيز والميعاد والتعليمات ثم اعتمدها أو ارفضها، وارفع الصور والتقارير'), icon: Languages, color: 'amber', to: '/radiology' },
    { label: t('دليل مراكز الأشعة'), desc: t('اعرض موقع مركزك في الدليل العام'), icon: MapPin, color: 'amber', to: '/radiology-centers' },
    { label: t('إعدادات الحساب'), desc: t('بياناتك الشخصية وكلمة المرور'), icon: User, color: 'purple', to: '/account-settings' },
  ]

  return (
    <div className="space-y-8">
      <HubHero role="radiology_center" name={name} subtitle={t('تحديد التجهيز والميعاد والتعليمات والاعتماد ورفع الصور والتقارير')} />
      <section>
        <h2 className="mb-3 text-lg font-bold text-gray-900">{t('نظرة عامة على الطلبات')}</h2>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <OverviewCard
            label={t('طلبات بانتظار المعالجة')} icon={Clock3} tone="amber"
            main={overview ? t('{v1} طلب', {v1: overview.pending}) : '…'}
            sub={overview ? t('{v1} طلب مرفوض', {v1: overview.rejected}) : ''}
            onClick={() => setOpenWindow('requests')}
          />
          <OverviewCard
            label={t('طلبات معتمدة')} icon={CheckCircle} tone="blue"
            main={overview ? t('{v1} طلب', {v1: overview.approved}) : '…'}
            sub={t('بانتظار رفع الصور')}
            to="/radiology"
          />
          <OverviewCard
            label={t('تقارير جاهزة')} icon={CheckCircle} tone="purple"
            main={overview ? t('{v1} تقرير', {v1: overview.reports}) : '…'}
            sub={t('تقارير أشعة جاهزة')}
            to="/radiology"
          />
          <OverviewCard
            label={t('طلبات مرفوضة')} icon={XCircle} tone="red"
            main={overview ? t('{v1} طلب', {v1: overview.rejected}) : '…'}
            sub={t('طلبات رفضها المركز')}
            to="/radiology"
          />
        </div>
      </section>

      <div className="rounded-2xl border border-green-200 bg-green-50 p-4 text-sm text-green-800">
        <span className="font-bold">{t('كيف تعمل الطلبات الآن:')}{' '}</span>
        {t('عند الاعتماد حدد التجهيز والميعاد والتعليمات لكل فحص من صفحة الطلبات، وبعدها ارفع الصور والتقرير لأي طلب معتمد — بما فيها طلبات المرضى والأطباء.')}
      </div>

      <PatientHubSection title={t('خدمات مركز الأشعة')} subtitle={t('كل ما يخص المركز في مكان واحد')}>
        {services.map((s) => <PatientHubCard key={s.to} {...s} />)}
      </PatientHubSection>

      <ProviderAccreditation user={user} status={user.profile?.status || null} />

      {openWindow === 'requests' && (
        <FloatingWindow title={t('طلبات الأشعة')} icon={Languages} onClose={() => setOpenWindow(null)}
          footer={<Link to="/radiology" className="text-sm font-bold text-blue-600 hover:text-blue-800">{t('فتح صفحة طلبات الأشعة ←')}</Link>}>
          <p className="text-sm text-gray-600">{t('لديك')} <span className="font-bold text-gray-900">{overview?.pending ?? '—'}</span> {t('طلب بانتظار المعالجة، و')}<span className="font-bold text-gray-900">{overview?.approved ?? '—'}</span> {t('معتمداً، و')}<span className="font-bold text-gray-900">{overview?.images ?? '—'}</span> {t('طلب صوره مرفوعة، و')}<span className="font-bold text-gray-900">{overview?.reports ?? '—'}</span> {t('تقرير جاهز، و')}<span className="font-bold text-gray-900">{overview?.rejected ?? '—'}</span> {t('مرفوضاً.')}</p>
          <p className="mt-2 text-xs text-gray-400">{t('الاعتماد (مع التجهيز والميعاد والتعليمات) والرفض ورفع الصور والتقارير والمشاركة متاحة من صفحة طلبات الأشعة. القائمة تشمل كل الطلبات على المنصة، وليست مخصصة لمركزك فقط.')}</p>
        </FloatingWindow>
      )}
    </div>
  )
}


// ── لوحة التمريض (مرحلة 2) ──────────────────────────────────────────
// بلا روابط دليل الأطباء ولا الملف الطبي. أرقام حقيقية من صندوق
// الطلبات الموحد وتقييمات الخدمة — لا أرقام مخترعة.
function NurseHub({ user, token }) {
  const { t } = useLanguage()
  const [counts, setCounts] = useState(null)
  const [rating, setRating] = useState(null)
  useEffect(() => {
    let cancelled = false
    const headers = { Authorization: `Bearer ${token}` }
    fetch('/api/provider/inbox', { headers })
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => { if (!cancelled && data) setCounts(data.counts) })
      .catch(() => {})
    fetch('/api/provider/reviews', { headers })
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (!cancelled && data) setRating(data.rating_summary)
      })
      .catch(() => {})
    return () => { cancelled = true }
  }, [token])

  const links = [
    ['/provider?tab=profile', 'بروفايل التمريض', 'صورة وبيانات مهنية ومناطق خدمة وطرق تواصل', Heart],
    ['/provider?tab=services', 'خدمات التمريض وأسعارها', 'رعاية وإقامة منزلية وزيارات ومهام رعاية بأسعارك', ClipboardList],
    ['/provider?tab=hours', 'أيام وساعات العمل', 'جدولك وإغلاقاتك — الحجز خارجها مرفوض', Clock3],
    ['/provider?tab=inbox', 'صندوق الطلبات والحجوزات', 'طلبات المرضى بحالات موحدة وسجل تغيير', FileText],
    ['/nursing', 'طلبات التمريض', 'قبول وإتمام الزيارات المسندة إليك', Heart],
    ['/provider?tab=reviews', 'تقييمات الخدمة', 'رد على التقييمات أو أبلغ عن المخالف', ShieldCheck],
  ]
  const cardStyle = {
    background: 'var(--surface)', border: '1px solid var(--border)',
    color: 'var(--text)',
  }
  return (
    <div className="grid min-w-0 gap-4">
      <section className="rounded-2xl p-5 shadow-sm" style={cardStyle}>
        <h2 className="text-lg font-black">{t('لوحة التمريض')}</h2>
        <p className="mt-1 text-sm" style={{ color: 'var(--text-muted)' }}>
          {user.profile?.full_name || user.email}
          {' · '}
          {rating?.count
            ? `${t('متوسط التقييم')} ${rating.average} ${t('من 5')} (${rating.count})`
            : t('لا تقييمات بعد')}
        </p>
        <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
          {[
            ['new', 'طلبات جديدة'], ['under_review', 'قيد المراجعة'],
            ['accepted', 'مقبولة'], ['completed', 'مكتملة'],
          ].map(([key, label]) => (
            <Link key={key} to="/provider?tab=inbox"
              className="rounded-2xl px-4 py-3 text-center"
              style={{ background: 'var(--surface-2)', color: 'var(--text)' }}>
              <span className="block text-2xl font-black">
                {counts ? (counts[key] || 0) : '—'}
              </span>
              <span className="text-sm font-semibold">{t(label)}</span>
            </Link>
          ))}
        </div>
      </section>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {links.map(([path, label, desc, Icon]) => (
          <Link key={path} to={path} style={cardStyle}
            className="rounded-2xl p-4 shadow-sm">
            <Icon className="mb-2 h-6 w-6" style={{ color: 'var(--brand)' }} />
            <span className="block font-black">{t(label)}</span>
            <span className="mt-1 block text-sm"
              style={{ color: 'var(--text-muted)' }}>{t(desc)}</span>
          </Link>
        ))}
      </div>
    </div>
  )
}

export default function DashboardPage() {
  const { t } = useLanguage()
  const { user, token, isAdmin, roleLabel } = useAuth()
  const role = user?.user_type
  const name = user?.profile?.first_name || user?.profile?.legal_name || user?.email
  return (
    <div className="min-h-screen bg-transparent py-5 sm:py-8">
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <div className="mb-6 flex flex-col justify-between gap-4 sm:mb-8 md:flex-row md:items-center">
          <div><p className="text-sm font-semibold text-blue-600">{t(roleLabel)}</p><h1 className="mt-1 text-2xl font-bold text-gray-900 sm:text-3xl">{t('مرحباً، {name}', { name })}</h1><p className="mt-1 text-gray-500">{t(roleDescriptions[role] || 'إدارة المنصة والصلاحيات')}</p></div>
          {isAdmin && <div className="flex items-center gap-2 rounded-xl bg-blue-50 px-4 py-3 text-sm text-blue-800"><ShieldCheck className="h-5 w-5" /> {t('صلاحيات الإدارة مفعلة')}</div>}
        </div>
        <div className="mb-5 empty:mb-0">
          <ProviderDocumentsAutoPanel />
        </div>
        {role && role !== 'patient' && (
          <Link to="/provider"
            className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-2xl px-5 py-4 shadow-sm"
            style={{ background: 'var(--surface)', border: '1px solid var(--border)', color: 'var(--text)' }}>
            <span>
              <span className="block font-black">
                {role === 'nurse' ? t('لوحة التمريض') : t('مساحة مقدّم الخدمة')}
              </span>
              <span className="mt-0.5 block text-sm" style={{ color: 'var(--text-muted)' }}>
                {role === 'nurse'
                  ? t('بروفايلك وخدماتك وأسعارك وأوقات عملك وطلبات المرضى وتقييماتهم في مكان واحد.')
                  : t('الملف المهني والخدمات وأوقات العمل وصندوق الطلبات')}
              </span>
            </span>
            <span className="rounded-xl px-4 py-2 text-sm font-bold"
              style={{ background: 'var(--brand)', color: 'var(--brand-contrast)' }}>
              {t('فتح المساحة')}
            </span>
          </Link>
        )}
        {role === 'patient' ? <PatientDashboard user={user} />
          : role === 'doctor' ? <DoctorHub user={user} token={token} />
          : role === 'hospital' ? <HospitalHub user={user} token={token} />
          : role === 'pharmacy' ? <PharmacyHub user={user} token={token} />
          : role === 'lab' ? <LabHub user={user} token={token} />
          : role === 'radiology_center' ? <RadiologyHub user={user} token={token} />
          : role === 'nurse' ? <NurseHub user={user} token={token} />
          : <ProviderDashboard user={user} token={token} />}
      </div>
    </div>
  )
}