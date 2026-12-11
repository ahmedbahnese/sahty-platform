import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../contexts/AuthContext'
import {
  Activity, AlertTriangle, Brain, Calendar, CheckCircle, Clock3, FileText, Heart,
  Hospital, Languages, LogOut, MapPin, Phone, Plus, ShieldCheck, Stethoscope,
  TestTube2, User, Users, Video, XCircle, ClipboardList, Pill, Syringe
} from 'lucide-react'
import FloatingWindow from '../components/FloatingWindow'
import PatientHubCard from '../components/PatientHubCard'
import PatientHubSection from '../components/PatientHubSection'

const roleDescriptions = {
  patient: 'إدارة مواعيدك وملفك الصحي',
  doctor: 'إدارة المرضى والمواعيد والاستشارات',
  pharmacy: 'إدارة طلبات الصيدلية والخدمات',
  lab: 'إدارة الفحوصات والنتائج',
  radiology_center: 'إدارة الأشعة والتقارير',
  hospital: 'إدارة أقسام المستشفى والخدمات',
  nurse: 'إدارة طلبات الزيارات والرعاية التمريضية',
  admin: 'مراجعة المستخدمين والجهات الطبية وإعدادات المنصة',
  super_admin: 'الإدارة العليا والأمان والتدقيق',
}

function StatCard({ label, value, icon: Icon, tone = 'blue', onClick }) {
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
      {onClick && <p className="mt-3 text-xs font-medium text-blue-600/80">اضغط لعرض التفاصيل ←</p>}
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
    { label: 'المواعيد',          desc: 'جدولة المواعيد',                   icon: Clock3,       color: 'blue',   to: '/appointments' },
  ],
  radiology_center: [
    { label: 'طلبات الأشعة',      desc: 'ارفع الصور والتقارير',             icon: Languages,    color: 'amber',  to: '/radiology' },
    { label: 'المواعيد',          desc: 'جدولة المواعيد',                   icon: Clock3,       color: 'blue',   to: '/appointments' },
  ],
  pharmacy: [
    { label: 'الوصفات الطبية',    desc: 'استعرض الوصفات المرسلة إليك',      icon: ClipboardList, color: 'purple', to: '/prescriptions' },
    { label: 'متابعة الأدوية',    desc: 'سجل إخراج الأدوية',               icon: Activity,     color: 'green',  to: '/medications' },
  ],
  hospital: [
    { label: 'المواعيد',          desc: 'إدارة مواعيد المستشفى',            icon: Clock3,       color: 'blue',   to: '/appointments' },
    { label: 'التحاليل',          desc: 'إدارة طلبات التحاليل',             icon: TestTube2,    color: 'green',  to: '/lab-requests' },
    { label: 'الأشعة',            desc: 'إدارة طلبات الأشعة',              icon: Languages,    color: 'amber',  to: '/radiology' },
  ],
  nurse: [
    { label: 'طلبات التمريض', desc: 'راجع واقبل زيارات المرضى', icon: Heart, color: 'green', to: '/nursing' },
    { label: 'المواعيد', desc: 'راجع الزيارات المجدولة', icon: Clock3, color: 'blue', to: '/appointments' },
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
      <h3 className="text-lg font-bold text-gray-900">أوقات العمل والمواعيد المتاحة</h3>
      <p className="mt-1 text-sm text-gray-500">حدد الأيام والأوقات التي تستقبل فيها الحجوزات — تظهر للمرضى في صفحة ملفك.</p>
      <div className="mt-4 space-y-3">
        {rows.map((row, i) => (
          <div key={row.day_of_week} className="flex flex-wrap items-center gap-3 rounded-xl bg-gray-50 px-4 py-3">
            <label className="flex w-28 items-center gap-2 text-sm font-semibold text-gray-900">
              <input type="checkbox" checked={row.is_available} onChange={e => setRows(rs => rs.map((r, j) => j === i ? { ...r, is_available: e.target.checked } : r))} />
              {DAYS_AR[row.day_of_week]}
            </label>
            <input type="time" value={row.start_time} disabled={!row.is_available} onChange={e => setRows(rs => rs.map((r, j) => j === i ? { ...r, start_time: e.target.value } : r))} className="rounded-lg border px-2 py-1.5 text-sm disabled:opacity-40" />
            <span className="text-sm text-gray-400">إلى</span>
            <input type="time" value={row.end_time} disabled={!row.is_available} onChange={e => setRows(rs => rs.map((r, j) => j === i ? { ...r, end_time: e.target.value } : r))} className="rounded-lg border px-2 py-1.5 text-sm disabled:opacity-40" />
          </div>
        ))}
      </div>
      <button onClick={save} disabled={saving} className="mt-4 rounded-xl bg-blue-600 px-5 py-2.5 text-sm font-bold text-white disabled:opacity-60">{saving ? 'جارٍ الحفظ...' : 'حفظ أوقات العمل'}</button>
      {message && <p className="mt-3 text-sm text-emerald-700">{message}</p>}
    </div>
  )
}

function ConsultationFeeEditor({ token }) {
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
      <h3 className="text-lg font-bold text-gray-900">سعر الكشف</h3>
      <p className="mt-1 text-sm text-gray-500">حدد سعر الكشف بالجنيه كما تريده أن يظهر للمرضى. اتركه فارغًا إن لم ترد إظهاره.</p>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <input type="number" min="0" step="any" value={fee} onChange={e => setFee(e.target.value)}
          placeholder="مثال: 300" aria-label="سعر الكشف بالجنيه"
          className="w-40 rounded-xl border border-gray-200 px-3 py-2.5 text-sm outline-none focus:border-blue-400" />
        <span className="text-sm text-gray-500">جنيه</span>
        <button onClick={save} disabled={saving} className="rounded-xl bg-blue-600 px-5 py-2.5 text-sm font-bold text-white disabled:opacity-60">{saving ? 'جارٍ الحفظ...' : 'حفظ سعر الكشف'}</button>
      </div>
      {message && <p className="mt-3 text-sm text-emerald-700">{message}</p>}
    </div>
  )
}

function ProviderDashboard({ user, token }) {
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
    lab: 'المعمل', radiology_center: 'مركز الأشعة', hospital: 'المستشفى', nurse: 'التمريض',
  }[user.user_type] || 'مزود الخدمة'

  const quickLinks = PROVIDER_QUICK_LINKS[user.user_type] || []

  return (
    <div className="space-y-6">
      <div className="rounded-2xl bg-gradient-to-l from-blue-700 to-indigo-600 p-7 text-white">
        <p className="text-blue-100">لوحة {typeLabel}</p>
        <h2 className="mt-2 text-2xl font-bold">{user.profile?.legal_name || user.profile?.first_name || user.email}</h2>
        <p className="mt-2 text-sm text-blue-100">استخدم الروابط أدناه لأداء عملك مباشرة.</p>
      </div>

      {quickLinks.length > 0 && (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
          {quickLinks.map(l => (
            <Link key={l.to} to={l.to}
              className="group rounded-2xl border border-gray-100 bg-white p-6 shadow-sm hover:shadow-md hover:border-blue-200 transition-all">
              <div className={`w-12 h-12 rounded-xl ${LINK_COLORS[l.color]} flex items-center justify-center mb-4 group-hover:scale-110 transition-transform`}>
                <l.icon className="w-6 h-6 text-white" />
              </div>
              <h3 className="font-bold text-gray-900">{l.label}</h3>
              <p className="text-sm text-gray-500 mt-1">{l.desc}</p>
            </Link>
          ))}
        </div>
      )}

      <div className="grid gap-5 md:grid-cols-3">
        <StatCard label="المواعيد المعلقة" value={stats?.pending ?? '—'} icon={Clock3} tone="amber" onClick={() => setOpenWindow('pending')} />
        <StatCard label="المواعيد القادمة" value={stats?.upcoming ?? '—'} icon={Activity} tone="green" onClick={() => setOpenWindow('upcoming')} />
        <StatCard label="المواعيد المكتملة" value={stats?.completed ?? '—'} icon={Heart} tone="purple" onClick={() => setOpenWindow('completed')} />
      </div>

      <div
        onClick={() => setOpenWindow('accreditation')}
        role="button"
        tabIndex={0}
        onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setOpenWindow('accreditation') } }}
        className="sehaty-interactive cursor-pointer rounded-2xl border border-gray-100 bg-white p-6 shadow-sm hover:shadow-lg hover:border-blue-200"
      >
        <h3 className="text-lg font-bold text-gray-900">بيانات الاعتماد</h3>
        <div className="mt-4 grid gap-4 text-sm text-gray-600 md:grid-cols-2">
          <p><span className="font-semibold text-gray-900">الترخيص:</span> {user.profile?.license_number || 'غير متاح'}</p>
          <p><span className="font-semibold text-gray-900">الحالة:</span> <span className="text-emerald-600">معتمد</span></p>
          <p><span className="font-semibold text-gray-900">العنوان:</span> {user.profile?.address || 'غير متاح'}</p>
          <p><span className="font-semibold text-gray-900">المدينة:</span> {user.profile?.city || 'غير متاح'}</p>
        </div>
        <p className="mt-3 text-xs font-medium text-blue-600/80">اضغط لعرض التفاصيل ←</p>
      </div>

      {user.user_type === 'doctor' && <><AvailabilityEditor token={token} /><ConsultationFeeEditor token={token} /></>}

      {/* نوافذ عائمة — من البيانات المحملة بالفعل، بدون جلب جديد */}
      {openWindow === 'pending' && (
        <FloatingWindow title="المواعيد المعلقة" icon={Clock3} onClose={() => setOpenWindow(null)}
          footer={<Link to="/appointments" className="text-sm font-bold text-blue-600 hover:text-blue-800">فتح صفحة المواعيد ←</Link>}>
          <p className="text-sm text-gray-600">لديك <span className="font-bold text-gray-900">{stats?.pending ?? '—'}</span> موعداً معلقاً بانتظار التأكيد.</p>
          <p className="mt-2 text-xs text-gray-400">قائمة المواعيد الكاملة وإجراءات التأكيد متاحة في صفحة المواعيد.</p>
        </FloatingWindow>
      )}
      {openWindow === 'upcoming' && (
        <FloatingWindow title="المواعيد القادمة" icon={Activity} onClose={() => setOpenWindow(null)}
          footer={<Link to="/appointments" className="text-sm font-bold text-blue-600 hover:text-blue-800">فتح صفحة المواعيد ←</Link>}>
          <p className="text-sm text-gray-600">لديك <span className="font-bold text-gray-900">{stats?.upcoming ?? '—'}</span> موعداً قادماً.</p>
          <p className="mt-2 text-xs text-gray-400">قائمة المواعيد الكاملة متاحة في صفحة المواعيد.</p>
        </FloatingWindow>
      )}
      {openWindow === 'completed' && (
        <FloatingWindow title="المواعيد المكتملة" icon={Heart} onClose={() => setOpenWindow(null)}
          footer={<Link to="/appointments" className="text-sm font-bold text-blue-600 hover:text-blue-800">فتح صفحة المواعيد ←</Link>}>
          <p className="text-sm text-gray-600">أكملت <span className="font-bold text-gray-900">{stats?.completed ?? '—'}</span> موعداً.</p>
          <p className="mt-2 text-xs text-gray-400">سجل المواعيد الكامل متاح في صفحة المواعيد.</p>
        </FloatingWindow>
      )}
      {openWindow === 'accreditation' && (
        <FloatingWindow title="بيانات الاعتماد" icon={ShieldCheck} onClose={() => setOpenWindow(null)}
          footer={<Link to="/account-settings" className="text-sm font-bold text-blue-600 hover:text-blue-800">فتح إعدادات الحساب ←</Link>}>
          <dl className="space-y-2 text-sm">
            <div className="flex justify-between gap-4 rounded-xl bg-gray-50 px-4 py-2.5"><dt className="text-gray-500">الاسم</dt><dd className="font-semibold text-gray-900">{user.profile?.legal_name || user.profile?.first_name || user.email}</dd></div>
            <div className="flex justify-between gap-4 rounded-xl bg-gray-50 px-4 py-2.5"><dt className="text-gray-500">الترخيص</dt><dd className="font-semibold text-gray-900">{user.profile?.license_number || 'غير متاح'}</dd></div>
            <div className="flex justify-between gap-4 rounded-xl bg-emerald-50 px-4 py-2.5"><dt className="text-emerald-800">الحالة</dt><dd className="font-semibold text-emerald-700">معتمد</dd></div>
            <div className="flex justify-between gap-4 rounded-xl bg-gray-50 px-4 py-2.5"><dt className="text-gray-500">العنوان</dt><dd className="font-semibold text-gray-900">{user.profile?.address || 'غير متاح'}</dd></div>
            <div className="flex justify-between gap-4 rounded-xl bg-gray-50 px-4 py-2.5"><dt className="text-gray-500">المدينة</dt><dd className="font-semibold text-gray-900">{user.profile?.city || 'غير متاح'}</dd></div>
          </dl>
          <p className="mt-3 text-xs text-gray-400">لتحديث بيانات الاعتماد تواصل مع إدارة المنصة من صفحة إعدادات الحساب.</p>
        </FloatingWindow>
      )}
    </div>
  )
}

// تنسيق التاريخ والوقت بالعربية (من بيانات محملة بالفعل — لا جلب جديد)
function fmtDateTime(iso) {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return `${d.toLocaleDateString('ar-EG', { weekday: 'long', day: 'numeric', month: 'long' })} • ${d.toLocaleTimeString('ar-EG', { hour: '2-digit', minute: '2-digit' })}`
}

function fmtDate(iso) {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return d.toLocaleDateString('ar-EG', { weekday: 'long', day: 'numeric', month: 'long' })
}

// بطاقة نظرة عامة: سطر رئيسي + سطر توضيحي، تفتح نافذة عائمة أو صفحة
function OverviewCard({ label, main, sub, icon: Icon, tone = 'blue', onClick, to }) {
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
      <p className="mt-3 text-xs font-medium text-blue-600/80">{to ? 'فتح الصفحة ←' : 'اضغط لعرض التفاصيل ←'}</p>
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
      okJson(fetch('/api/family/groups', { headers })),
    ]).then(([appointmentsData, appointmentsStats, medicationsData, todayData, vaccinationsData, vaccinationsUpcoming, familyData]) => {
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
      const groupList = Array.isArray(familyData?.groups) ? familyData.groups : []
      setOverview({
        upcomingCount: appointmentsStats?.upcoming ?? upcomingList.length,
        nextAppointment: upcomingList[0] ? {
          doctor: upcomingList[0].doctor?.name || 'طبيب',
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
        familyMembers: groupList.reduce((n, g) => n + (g.members_count || 0), 0),
      })
    }).catch(() => {})
    return () => { cancelled = true }
  }, [token])

  const firstName = user?.profile?.first_name || ''

  // إجراءات سريعة — نقرة واحدة إلى الصفحة الحقيقية
  const quickActions = [
    { label: 'أقرب منشأة طبية', desc: 'مستشفى أو صيدلية أو معمل قريب منك', icon: MapPin, color: 'blue', to: '/hospitals' },
    { label: 'احجز موعداً', desc: 'ابحث عن طبيب واحجز موعدك', icon: Calendar, color: 'green', to: '/doctors' },
    { label: 'اسأل المساعد الذكي', desc: 'اسأل عن صحتك بالكتابة أو الصوت أو صورة', icon: Brain, color: 'purple', to: '/ai-assistant' },
    { label: 'فاحص الأعراض', desc: 'حلّل أعراضك واحصل على إرشاد أولي', icon: Activity, color: 'amber', to: '/symptom-checker' },
  ]

  // (أ) الرعاية — الحجز والملف الطبي والأدوية والتحاليل والأشعة والأسرة
  const careServices = [
    { label: 'الأطباء', desc: 'ابحث عن طبيب واحجز موعداً', icon: Stethoscope, color: 'purple', to: '/doctors' },
    { label: 'مواعيدي', desc: 'مواعيدك المحجوزة وإدارتها', icon: Clock3, color: 'blue', to: '/appointments' },
    { label: 'الاستشارات المرئية', desc: 'استشارة بالفيديو مع طبيبك', icon: Phone, color: 'indigo', to: '/consultations' },
    { label: 'الملف الطبي', desc: 'الأمراض والعمليات والتحاليل والأشعة', icon: ClipboardList, color: 'blue', to: '/medical-record' },
    { label: 'التقرير الطبي الشامل', desc: 'تقرير شامل قابل للطباعة', icon: FileText, color: 'teal', to: '/clinical-summary' },
    { label: 'الوصفات الدوائية', desc: 'وصفاتك وأرسلها للصيدلية', icon: Pill, color: 'purple', to: '/prescriptions' },
    { label: 'طلب الأدوية', desc: 'اطلب أدويتك من أقرب صيدلية', icon: Plus, color: 'green', to: '/medication-orders' },
    { label: 'متابعة الأدوية', desc: 'جرعاتك وتذكيراتك اليومية', icon: Activity, color: 'teal', to: '/medications' },
    { label: 'طلبات التحاليل', desc: 'اطلب تحليلاً وتابع نتيجته', icon: TestTube2, color: 'cyan', to: '/lab-requests' },
    { label: 'طلبات الأشعة', desc: 'اطلب أشعة وتابع تقريرها', icon: TestTube2, color: 'amber', to: '/radiology' },
    { label: 'التطعيمات', desc: 'سجل تطعيماتك والجرعات القادمة', icon: Syringe, color: 'purple', to: '/vaccinations' },
    { label: 'صحة الأسرة', desc: 'ملفات أفراد أسرتك وسجلاتهم', icon: Users, color: 'amber', to: '/family-health' },
    { label: 'التمريض المنزلي', desc: 'اطلب زيارة تمريضية في المنزل وتابع طلباتك', icon: Heart, color: 'green', to: '/nursing' },
    { label: 'الدليل الطبي', desc: 'مستشفيات ومنشآت صحية قريبة منك', icon: Hospital, color: 'blue', to: '/hospitals' },
    { label: 'دليل الصيدليات', desc: 'صيدليات قريبة منك', icon: MapPin, color: 'teal', to: '/pharmacies' },
    { label: 'دليل المعامل', desc: 'معامل تحاليل قريبة منك', icon: MapPin, color: 'cyan', to: '/labs-directory' },
    { label: 'دليل مراكز الأشعة', desc: 'مراكز أشعة قريبة منك', icon: MapPin, color: 'amber', to: '/radiology-centers' },
  ]

  // (ب) أدوات صحية ذكية
  const healthTools = [
    { label: 'المساعد الذكي', desc: 'اسأل عن صحتك بالكتابة أو الصوت أو صورة', icon: Brain, color: 'blue', to: '/ai-assistant' },
    { label: 'فاحص الأعراض', desc: 'حلّل أعراضك واحصل على إرشاد أولي', icon: Activity, color: 'purple', to: '/symptom-checker' },
    { label: 'الصحة النفسية', desc: 'احجز طبيباً نفسياً أو تحدث مع المساعد', icon: Heart, color: 'red', to: '/mental-health' },
    { label: 'الطبيب النفسي الذكي', desc: 'محادثة دعم نفسي مع الذكاء الاصطناعي', icon: Brain, color: 'teal', to: '/mental-health/chat' },
  ]

  // (ج) الدعم — الطوارئ بارزة في الأعلى، ثم بنك الدم والخدمات والإعدادات
  const supportServices = [
    { label: 'بنك الدم', desc: 'تبرع بالدم أو اطلب وحدات دم', icon: Heart, color: 'red', to: '/blood-bank' },
    { label: 'الخدمات', desc: 'كل خدمات المنصة في مكان واحد', icon: ClipboardList, color: 'teal', to: '/services' },
    { label: 'إعدادات الحساب', desc: 'بياناتك الشخصية وكلمة المرور', icon: User, color: 'purple', to: '/account-settings' },
  ]

  return (
    <div className="space-y-8">
      {/* نظرة عامة على صحتك */}
      <section>
        <h2 className="mb-3 text-lg font-bold text-gray-900">نظرة عامة على صحتك{firstName ? `، ${firstName}` : ''}</h2>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <OverviewCard
            label="الموعد القادم" icon={Clock3} tone="blue"
            main={overview?.nextAppointment ? overview.nextAppointment.doctor : (overview ? 'لا مواعيد قادمة' : '…')}
            sub={overview?.nextAppointment
              ? `${fmtDateTime(overview.nextAppointment.date)}${overview.nextAppointment.forMember ? ` • لصالح: ${overview.nextAppointment.forMember}` : ''}`
              : 'احجز موعدك الأول من صفحة الأطباء'}
            onClick={() => setOpenWindow('upcoming')}
          />
          <OverviewCard
            label="جرعات اليوم" icon={Pill} tone="green"
            main={overview ? (overview.dosesRemaining > 0 ? `${overview.dosesRemaining} جرعة متبقية` : 'لا جرعات متبقية') : '…'}
            sub={overview?.nextMedicationName ? `التالية: ${overview.nextMedicationName}` : (overview ? 'كل جرعات اليوم مكتملة' : '')}
            onClick={() => setOpenWindow('medications')}
          />
          <OverviewCard
            label="التطعيمات" icon={Syringe} tone="purple"
            main={overview ? (overview.overdueCount > 0 ? `${overview.overdueCount} تطعيم متأخر` : (overview.nextVaccine ? overview.nextVaccine.name : 'لا تطعيمات قادمة')) : '…'}
            sub={overview?.nextVaccine ? `موعدها: ${fmtDate(overview.nextVaccine.date)}` : (overview ? `${overview.vaccinationsTotal} تطعيماً مسجلاً` : '')}
            onClick={() => setOpenWindow('vaccinations')}
          />
          <OverviewCard
            label="أفراد الأسرة" icon={Users} tone="amber"
            main={overview ? (overview.familyMembers > 0 ? `${overview.familyMembers} فرد مسجل` : 'أضف أفراد أسرتك') : '…'}
            sub="ملفات أفراد أسرتك وجهات اتصال الطوارئ"
            to="/family-health"
          />
        </div>
      </section>

      {/* إجراءات سريعة */}
      <PatientHubSection title="إجراءات سريعة" subtitle="أكثر ما تحتاجه في نقرة واحدة">
        {quickActions.map((a) => <PatientHubCard key={a.to} {...a} />)}
      </PatientHubSection>

      {/* الرعاية الصحية */}
      <PatientHubSection title="الرعاية الصحية" subtitle="الحجز والملف الطبي والأدوية والتحاليل والأشعة">
        {careServices.map((s) => <PatientHubCard key={s.to} {...s} />)}
      </PatientHubSection>

      {/* أدوات صحية ذكية */}
      <PatientHubSection title="أدوات صحية ذكية" subtitle="ذكاء اصطناعي يساعدك على فهم صحتك">
        {healthTools.map((t) => <PatientHubCard key={t.to} {...t} />)}
      </PatientHubSection>

      {/* الدعم والخدمات */}
      <section>
        <h2 className="mb-3 text-lg font-bold text-gray-900">الدعم والخدمات</h2>
        <div className="rounded-2xl bg-gradient-to-l from-rose-700 to-red-600 p-6 text-white shadow-sm sm:flex sm:items-center sm:justify-between sm:gap-6">
          <div className="flex items-start gap-4">
            <div className="shrink-0 rounded-xl bg-white/15 p-3"><AlertTriangle className="h-7 w-7" /></div>
            <div>
              <h3 className="text-xl font-bold">الطوارئ</h3>
              <p className="mt-1 text-sm text-red-100">تحتاج مساعدة فورية؟ اطلب سيارة إسعاف أو راجع إرشادات الإسعافات الأولية وأرقام الطوارئ.</p>
              <p className="mt-2 text-sm font-bold">
                الإسعاف: <a href="tel:123" className="underline underline-offset-2">123</a>
                {' '}•{' '}الشرطة: <a href="tel:122" className="underline underline-offset-2">122</a>
              </p>
            </div>
          </div>
          <Link to="/emergency" className="mt-4 inline-block shrink-0 rounded-xl bg-white px-5 py-2.5 text-sm font-bold text-red-700 transition-colors hover:bg-red-50 sm:mt-0">فتح صفحة الطوارئ ←</Link>
        </div>
        <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {supportServices.map((s) => <PatientHubCard key={s.to} {...s} />)}
        </div>
      </section>

      {/* نوافذ عائمة — من البيانات المحملة بالفعل، بدون جلب جديد */}
      {openWindow === 'upcoming' && (
        <FloatingWindow title="المواعيد القادمة" icon={Clock3} onClose={() => setOpenWindow(null)}
          footer={<Link to="/appointments" className="text-sm font-bold text-blue-600 hover:text-blue-800">فتح صفحة المواعيد ←</Link>}>
          <p className="text-sm text-gray-600">لديك <span className="font-bold text-gray-900">{overview?.upcomingCount ?? '—'}</span> موعداً قادماً.</p>
          {overview?.nextAppointment && (
            <p className="mt-2 text-sm text-gray-600">
              أقرب موعد: <span className="font-bold text-gray-900">{overview.nextAppointment.doctor}</span>
              {' — '}{fmtDateTime(overview.nextAppointment.date)}
              {overview.nextAppointment.forMember && <> (لصالح: {overview.nextAppointment.forMember})</>}
            </p>
          )}
          <p className="mt-2 text-xs text-gray-400">التفاصيل الكاملة لكل موعد — الطبيب والتاريخ والمكان — متاحة في صفحة المواعيد.</p>
        </FloatingWindow>
      )}
      {openWindow === 'medications' && (
        <FloatingWindow title="الأدوية النشطة" icon={Pill} onClose={() => setOpenWindow(null)}
          footer={<Link to="/medications" className="text-sm font-bold text-blue-600 hover:text-blue-800">فتح صفحة الأدوية ←</Link>}>
          <p className="text-sm text-gray-600">لديك <span className="font-bold text-gray-900">{overview?.activeMedications ?? '—'}</span> دواءً نشطاً حالياً.</p>
          {overview && (
            <p className="mt-2 text-sm text-gray-600">
              {overview.dosesRemaining > 0
                ? <>متبقٍ <span className="font-bold text-gray-900">{overview.dosesRemaining}</span> جرعة اليوم{overview.nextMedicationName ? <> — التالية: {overview.nextMedicationName}</> : ''}.</>
                : 'كل جرعات اليوم مكتملة.'}
            </p>
          )}
          <p className="mt-2 text-xs text-gray-400">الجرعات ومواعيد التناول والتذكيرات متاحة في صفحة الأدوية.</p>
        </FloatingWindow>
      )}
      {openWindow === 'vaccinations' && (
        <FloatingWindow title="التطعيمات" icon={Syringe} onClose={() => setOpenWindow(null)}
          footer={<Link to="/vaccinations" className="text-sm font-bold text-blue-600 hover:text-blue-800">فتح صفحة التطعيمات ←</Link>}>
          <p className="text-sm text-gray-600">لديك <span className="font-bold text-gray-900">{overview?.vaccinationsTotal ?? '—'}</span> تطعيماً مسجلاً في ملفك.</p>
          {overview && overview.overdueCount > 0 && (
            <p className="mt-2 text-sm font-semibold text-red-600">لديك {overview.overdueCount} تطعيم متأخر — راجع صفحة التطعيمات.</p>
          )}
          {overview?.nextVaccine && (
            <p className="mt-2 text-sm text-gray-600">التطعيم القادم: <span className="font-bold text-gray-900">{overview.nextVaccine.name}</span> — {fmtDate(overview.nextVaccine.date)}</p>
          )}
          <p className="mt-2 text-xs text-gray-400">سجل التطعيمات الكامل والجرعات القادمة متاح في صفحة التطعيمات.</p>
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
  return (
    <div className={`rounded-2xl bg-gradient-to-l ${HUB_GRADIENTS[role] || HUB_GRADIENTS.doctor} p-7 text-white`}>
      <p className="text-sm text-white/80">{roleDescriptions[role] || 'لوحة مزود الخدمة'}</p>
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
  more_information: { label: 'مطلوب معلومات إضافية', text: 'text-amber-600', chip: 'bg-amber-50 text-amber-700' },
  rejected: { label: 'مرفوض', text: 'text-red-600', chip: 'bg-red-50 text-red-700' },
}

// بطاقة بيانات الاعتماد — الحالة من الخادم فقط.
// إن لم تصل حالة معروفة لا يظهر أي ادعاء بالاعتماد.
function ProviderAccreditation({ user, status, canEdit, licenseNumber, address, city, phone }) {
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
        <h3 className="text-lg font-bold text-gray-900">بيانات الاعتماد</h3>
        <div className="mt-4 grid gap-4 text-sm text-gray-600 md:grid-cols-2">
          <p><span className="font-semibold text-gray-900">الترخيص:</span> {licenseNumber || user.profile?.license_number || 'غير متاح'}</p>
          {meta && <p><span className="font-semibold text-gray-900">الحالة:</span> <span className={meta.text}>{meta.label}</span></p>}
          <p><span className="font-semibold text-gray-900">العنوان:</span> {address || user.profile?.address || 'غير متاح'}</p>
          <p><span className="font-semibold text-gray-900">المدينة:</span> {city || user.profile?.city || 'غير متاح'}</p>
          {phone && <p><span className="font-semibold text-gray-900">الهاتف:</span> {phone}</p>}
        </div>
        <p className="mt-3 text-xs font-medium text-blue-600/80">اضغط لعرض التفاصيل ←</p>
      </div>
      {open && (
        <FloatingWindow title="بيانات الاعتماد" icon={ShieldCheck} onClose={() => setOpen(false)}
          footer={<Link to="/account-settings" className="text-sm font-bold text-blue-600 hover:text-blue-800">فتح إعدادات الحساب ←</Link>}>
          <dl className="space-y-2 text-sm">
            <div className="flex justify-between gap-4 rounded-xl bg-gray-50 px-4 py-2.5"><dt className="text-gray-500">الاسم</dt><dd className="font-semibold text-gray-900">{name}</dd></div>
            <div className="flex justify-between gap-4 rounded-xl bg-gray-50 px-4 py-2.5"><dt className="text-gray-500">الترخيص</dt><dd className="font-semibold text-gray-900">{licenseNumber || user.profile?.license_number || 'غير متاح'}</dd></div>
            {meta && <div className={`flex justify-between gap-4 rounded-xl px-4 py-2.5 ${meta.chip}`}><dt>الحالة</dt><dd className="font-semibold">{meta.label}</dd></div>}
            <div className="flex justify-between gap-4 rounded-xl bg-gray-50 px-4 py-2.5"><dt className="text-gray-500">العنوان</dt><dd className="font-semibold text-gray-900">{address || user.profile?.address || 'غير متاح'}</dd></div>
            <div className="flex justify-between gap-4 rounded-xl bg-gray-50 px-4 py-2.5"><dt className="text-gray-500">المدينة</dt><dd className="font-semibold text-gray-900">{city || user.profile?.city || 'غير متاح'}</dd></div>
            {phone && <div className="flex justify-between gap-4 rounded-xl bg-gray-50 px-4 py-2.5"><dt className="text-gray-500">الهاتف</dt><dd className="font-semibold text-gray-900">{phone}</dd></div>}
          </dl>
          <p className="mt-3 text-xs text-gray-400">{canEdit ? 'يمكنك تحديث بياناتك المهنية من صفحة إعدادات الحساب.' : 'لتحديث بيانات الاعتماد تواصل مع إدارة المنصة من صفحة إعدادات الحساب.'}</p>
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
    ? `تخصص: ${doctor.specialization}${doctor.clinic_name ? ` • ${doctor.clinic_name}` : ''}`
    : 'إدارة المرضى والمواعيد والاستشارات'

  const quickActions = [
    { label: 'إدارة المرضى', desc: 'ابحث وافتح الملفات الطبية المصرح بها', icon: Users, color: 'blue', to: '/doctor/patients' },
    { label: 'المواعيد', desc: 'استعرض وأكّد مواعيد مرضاك', icon: Clock3, color: 'blue', to: '/appointments' },
    { label: 'الاستشارات المرئية', desc: 'استشارات الفيديو — قبول أو اعتذار أو توثيق', icon: Video, color: 'indigo', to: '/consultations' },
    { label: 'الوصفات الطبية', desc: 'اكتب الوصفات وأرسلها للصيدلية', icon: ClipboardList, color: 'purple', to: '/prescriptions' },
  ]
  const requestServices = [
    { label: 'طلبات التحاليل', desc: 'اطلب تحليلاً لأحد مرضاك وتابع حالة الطلب', icon: TestTube2, color: 'green', to: '/lab-requests' },
    { label: 'طلبات الأشعة', desc: 'اطلب أشعة لأحد مرضاك وتابع حالة الطلب', icon: Languages, color: 'amber', to: '/radiology' },
  ]

  return (
    <div className="space-y-8">
      <HubHero role="doctor" name={name} subtitle={subtitle} />
      <section>
        <h2 className="mb-3 text-lg font-bold text-gray-900">نظرة عامة على عملك</h2>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <OverviewCard
            label="المواعيد القادمة" icon={Clock3} tone="blue"
            main={overview?.upcomingAppointments ?? '…'}
            sub={overview ? `${overview.pendingAppointments ?? 0} موعد بانتظار التأكيد` : ''}
            onClick={() => setOpenWindow('appointments')}
          />
          <OverviewCard
            label="مرضاي" icon={Users} tone="green"
            main={overview ? `${overview.patientsCount} مريض` : '…'}
            sub="مرضى لديهم موعد معك"
            to="/doctor/patients"
          />
          <OverviewCard
            label="استشارات بانتظار التأكيد" icon={Video} tone="amber"
            main={overview ? `${overview.pendingConsultations} استشارة` : '…'}
            sub={overview ? `${overview.acceptedConsultations} مؤكدة • ${overview.completedConsultations} مكتملة` : ''}
            onClick={() => setOpenWindow('consultations')}
          />
          <OverviewCard
            label="وصفات نشطة" icon={ClipboardList} tone="purple"
            main={overview ? `${overview.activePrescriptions} وصفة` : '…'}
            sub={overview ? `${overview.sentPrescriptions} وصفة أُرسلت للصيدلية` : ''}
            to="/prescriptions"
          />
        </div>
      </section>

      <PatientHubSection title="إجراءات سريعة" subtitle="أكثر ما تحتاجه في نقرة واحدة">
        {quickActions.map((a) => <PatientHubCard key={a.to} {...a} />)}
      </PatientHubSection>

      <PatientHubSection title="الطلبات والملفات" subtitle="تحاليل وأشعة تطلبها لمرضاك وتتابع حالتها">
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
        <FloatingWindow title="المواعيد" icon={Clock3} onClose={() => setOpenWindow(null)}
          footer={<Link to="/appointments" className="text-sm font-bold text-blue-600 hover:text-blue-800">فتح صفحة المواعيد ←</Link>}>
          <p className="text-sm text-gray-600">لديك <span className="font-bold text-gray-900">{overview?.upcomingAppointments ?? '—'}</span> موعداً قادماً، منها <span className="font-bold text-gray-900">{overview?.pendingAppointments ?? '—'}</span> بانتظار التأكيد، وأكملت <span className="font-bold text-gray-900">{overview?.completedAppointments ?? '—'}</span> موعداً.</p>
          <p className="mt-2 text-xs text-gray-400">التأكيد والإتمام والإلغاء متاحة من صفحة المواعيد.</p>
        </FloatingWindow>
      )}
      {openWindow === 'consultations' && (
        <FloatingWindow title="الاستشارات" icon={Video} onClose={() => setOpenWindow(null)}
          footer={<Link to="/consultations" className="text-sm font-bold text-blue-600 hover:text-blue-800">فتح صفحة الاستشارات ←</Link>}>
          <p className="text-sm text-gray-600">لديك <span className="font-bold text-gray-900">{overview?.pendingConsultations ?? '—'}</span> استشارة بانتظار التأكيد، و<span className="font-bold text-gray-900">{overview?.acceptedConsultations ?? '—'}</span> مؤكدة، و<span className="font-bold text-gray-900">{overview?.completedConsultations ?? '—'}</span> مكتملة.</p>
          <p className="mt-2 text-xs text-gray-400">القبول والاعتذار وتوثيق التشخيص وغرفة الفيديو متاحة من صفحة الاستشارات.</p>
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
    { label: 'طلبات التحاليل', desc: 'اطّلع على طلبات التحاليل على المنصة', icon: TestTube2, color: 'green', to: '/lab-requests' },
    { label: 'طلبات الأشعة', desc: 'اطّلع على طلبات الأشعة على المنصة', icon: Languages, color: 'amber', to: '/radiology' },
  ]
  const directoryServices = [
    { label: 'دليل المستشفيات', desc: 'اعرض موقع مستشفاك في الدليل العام', icon: Hospital, color: 'blue', to: '/hospitals' },
    { label: 'بنك الدم', desc: 'اطلب وحدات دم أو سجّل تبرعاً من الصفحة العامة', icon: Heart, color: 'red', to: '/blood-bank' },
  ]

  return (
    <div className="space-y-8">
      <HubHero role="hospital" name={name} subtitle="متابعة طلبات التحاليل والأشعة الواردة على المنصة" />
      <section>
        <h2 className="mb-3 text-lg font-bold text-gray-900">نظرة عامة على الطلبات</h2>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <OverviewCard
            label="طلبات تحاليل بانتظار المراجعة" icon={TestTube2} tone="amber"
            main={overview ? `${overview.labPending} طلب` : '…'}
            sub="على مستوى المنصة"
            onClick={() => setOpenWindow('lab')}
          />
          <OverviewCard
            label="طلبات أشعة بانتظار المعالجة" icon={Languages} tone="amber"
            main={overview ? `${overview.radPending} طلب` : '…'}
            sub="على مستوى المنصة"
            onClick={() => setOpenWindow('radiology')}
          />
          <OverviewCard
            label="نتائج تحاليل مكتملة" icon={CheckCircle} tone="green"
            main={overview ? `${overview.labDone} نتيجة` : '…'}
            sub={overview ? `${overview.labApproved} طلب معتمد` : ''}
            to="/lab-requests"
          />
          <OverviewCard
            label="تقارير أشعة جاهزة" icon={FileText} tone="blue"
            main={overview ? `${overview.radReports} تقرير` : '…'}
            sub={overview ? `${overview.radRejected} طلب مرفوض` : ''}
            to="/radiology"
          />
        </div>
      </section>

      <PatientHubSection title="الطلبات" subtitle="اطّلع على الطلبات الواردة — القوائم تشمل كل الطلبات على المنصة">
        {services.map((s) => <PatientHubCard key={s.to} {...s} />)}
      </PatientHubSection>

      <PatientHubSection title="الدليل والخدمات" subtitle="ظهور مستشفاك وخدمات عامة">
        {directoryServices.map((s) => <PatientHubCard key={s.to} {...s} />)}
      </PatientHubSection>

      <ProviderAccreditation user={user} status={user.profile?.status || null} />

      {openWindow === 'lab' && (
        <FloatingWindow title="طلبات التحاليل" icon={TestTube2} onClose={() => setOpenWindow(null)}
          footer={<Link to="/lab-requests" className="text-sm font-bold text-blue-600 hover:text-blue-800">فتح صفحة طلبات التحاليل ←</Link>}>
          <p className="text-sm text-gray-600">يوجد <span className="font-bold text-gray-900">{overview?.labPending ?? '—'}</span> طلب تحليل بانتظار المراجعة، و<span className="font-bold text-gray-900">{overview?.labDone ?? '—'}</span> نتيجة مكتملة.</p>
          <p className="mt-2 text-xs text-gray-400">هذه القائمة تشمل جميع الطلبات على المنصة؛ لا يوجد بعد عرض مخصص لطلبات مستشفاك فقط، ولا تملك المستشفى اعتماد الطلبات أو رفضها.</p>
        </FloatingWindow>
      )}
      {openWindow === 'radiology' && (
        <FloatingWindow title="طلبات الأشعة" icon={Languages} onClose={() => setOpenWindow(null)}
          footer={<Link to="/radiology" className="text-sm font-bold text-blue-600 hover:text-blue-800">فتح صفحة طلبات الأشعة ←</Link>}>
          <p className="text-sm text-gray-600">يوجد <span className="font-bold text-gray-900">{overview?.radPending ?? '—'}</span> طلب أشعة بانتظار المعالجة، و<span className="font-bold text-gray-900">{overview?.radReports ?? '—'}</span> تقرير جاهز.</p>
          <p className="mt-2 text-xs text-gray-400">هذه القائمة تشمل جميع الطلبات على المنصة؛ لا يوجد بعد عرض مخصص لطلبات مستشفاك فقط.</p>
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
    { label: 'الوصفات الطبية', desc: 'الوصفات المرسلة إليك — اعرضها واصرفها', icon: ClipboardList, color: 'purple', to: '/prescriptions' },
    { label: 'طلبات الأدوية', desc: 'طلبات الأدوية — تأكيد وإرسال مندوب وصرف', icon: Pill, color: 'green', to: '/medication-orders' },
    { label: 'دليل الصيدليات', desc: 'اعرض موقع صيدليتك في الدليل العام', icon: MapPin, color: 'teal', to: '/pharmacies' },
    { label: 'إعدادات الحساب', desc: 'بياناتك الشخصية وكلمة المرور', icon: User, color: 'purple', to: '/account-settings' },
  ]

  return (
    <div className="space-y-8">
      <HubHero role="pharmacy" name={name} subtitle="صرف الوصفات وإدارة طلبات الأدوية" />
      <section>
        <h2 className="mb-3 text-lg font-bold text-gray-900">نظرة عامة على عملك</h2>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <OverviewCard
            label="وصفات بانتظار الصرف" icon={ClipboardList} tone="amber"
            main={overview ? `${overview.rxToDispense} وصفة` : '…'}
            sub={overview ? `${overview.rxActive} وصفة نشطة` : ''}
            onClick={() => setOpenWindow('prescriptions')}
          />
          <OverviewCard
            label="وصفات تم صرفها" icon={CheckCircle} tone="green"
            main={overview ? `${overview.rxDispensed} وصفة` : '…'}
            sub="وصفات صرفتها من قبل"
            to="/prescriptions"
          />
          <OverviewCard
            label="طلبات أدوية قيد الانتظار" icon={Pill} tone="amber"
            main={overview ? `${overview.ordersPending} طلب` : '…'}
            sub={overview ? `${overview.ordersConfirmed} مؤكد · ${overview.ordersOutForDelivery} خرج للتوصيل` : ''}
            onClick={() => setOpenWindow('orders')}
          />
          <OverviewCard
            label="طلبات أدوية تم صرفها" icon={CheckCircle} tone="green"
            main={overview ? `${overview.ordersDispensed} طلب` : '…'}
            sub={overview ? `${overview.ordersDelivered} طلب تم توصيله` : ""}
            to="/medication-orders"
          />
        </div>
      </section>

      <PatientHubSection title="خدمات الصيدلية" subtitle="كل ما يخص الصيدلية في مكان واحد">
        {services.map((s) => <PatientHubCard key={s.to} {...s} />)}
      </PatientHubSection>

      <ProviderAccreditation user={user} status={user.profile?.status || null} />

      {openWindow === 'prescriptions' && (
        <FloatingWindow title="الوصفات الطبية" icon={ClipboardList} onClose={() => setOpenWindow(null)}
          footer={<Link to="/prescriptions" className="text-sm font-bold text-blue-600 hover:text-blue-800">فتح صفحة الوصفات ←</Link>}>
          <p className="text-sm text-gray-600">لديك <span className="font-bold text-gray-900">{overview?.rxToDispense ?? '—'}</span> وصفة بانتظار الصرف، وصرفت <span className="font-bold text-gray-900">{overview?.rxDispensed ?? '—'}</span> وصفة.</p>
          <p className="mt-2 text-xs text-gray-400">تظهر هنا فقط الوصفات المرسلة إلى صيدليتك. الصرف متاح من صفحة الوصفات.</p>
        </FloatingWindow>
      )}
      {openWindow === 'orders' && (
        <FloatingWindow title="طلبات الأدوية" icon={Pill} onClose={() => setOpenWindow(null)}
          footer={<Link to="/medication-orders" className="text-sm font-bold text-blue-600 hover:text-blue-800">فتح صفحة طلبات الأدوية ←</Link>}>
          <p className="text-sm text-gray-600">لديك <span className="font-bold text-gray-900">{overview?.ordersPending ?? '—'}</span> طلب قيد الانتظار، و<span className="font-bold text-gray-900">{overview?.ordersConfirmed ?? '—'}</span> مؤكد، و<span className="font-bold text-gray-900">{overview?.ordersDispensed ?? '—'}</span> تم صرفه، و<span className="font-bold text-gray-900">{overview?.ordersDelivered ?? '—'}</span> تم توصيله.</p>
          <p className="mt-2 text-xs text-gray-400">التأكيد وإرسال المندوب والصرف والإلغاء متاحة من صفحة طلبات الأدوية.</p>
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
    { label: 'طلبات التحاليل', desc: 'راجع الطلبات وحدد التجهيز والميعاد والتعليمات ثم اعتمدها أو ارفضها، وارفع النتائج بعد الاعتماد', icon: TestTube2, color: 'green', to: '/lab-requests' },
    { label: 'دليل المعامل', desc: 'اعرض موقع معملك في الدليل العام', icon: MapPin, color: 'cyan', to: '/labs-directory' },
    { label: 'إعدادات الحساب', desc: 'بياناتك الشخصية وكلمة المرور', icon: User, color: 'purple', to: '/account-settings' },
  ]

  return (
    <div className="space-y-8">
      <HubHero role="lab" name={name} subtitle="تحديد التجهيز والميعاد والتعليمات والاعتماد ورفع النتائج" />
      <section>
        <h2 className="mb-3 text-lg font-bold text-gray-900">نظرة عامة على الطلبات</h2>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <OverviewCard
            label="طلبات بانتظار الاعتماد" icon={Clock3} tone="amber"
            main={overview ? `${overview.pending} طلب` : '…'}
            sub={overview ? `${overview.rejected} طلب مرفوض` : ''}
            onClick={() => setOpenWindow('requests')}
          />
          <OverviewCard
            label="طلبات معتمدة" icon={CheckCircle} tone="blue"
            main={overview ? `${overview.approved} طلب` : '…'}
            sub="بانتظار رفع النتائج"
            to="/lab-requests"
          />
          <OverviewCard
            label="نتائج مرفوعة" icon={FileText} tone="purple"
            main={overview ? `${overview.uploaded} نتيجة` : '…'}
            sub="بانتظار إشعار المريض"
            to="/lab-requests"
          />
          <OverviewCard
            label="طلبات مكتملة" icon={CheckCircle} tone="green"
            main={overview ? `${overview.completed} طلب` : '…'}
            sub="اكتملت وأُشعر المريض"
            to="/lab-requests"
          />
        </div>
      </section>

      <div className="rounded-2xl border border-green-200 bg-green-50 p-4 text-sm text-green-800">
        <span className="font-bold">كيف تعمل الطلبات الآن: </span>
        عند الاعتماد حدد التجهيز والميعاد والتعليمات لكل فحص من صفحة الطلبات، وبعدها ارفع النتائج لأي طلب معتمد — بما فيها طلبات المرضى والأطباء.
      </div>

      <PatientHubSection title="خدمات المعمل" subtitle="كل ما يخص المعمل في مكان واحد">
        {services.map((s) => <PatientHubCard key={s.to} {...s} />)}
      </PatientHubSection>

      <ProviderAccreditation user={user} status={user.profile?.status || null} />

      {openWindow === 'requests' && (
        <FloatingWindow title="طلبات التحاليل" icon={TestTube2} onClose={() => setOpenWindow(null)}
          footer={<Link to="/lab-requests" className="text-sm font-bold text-blue-600 hover:text-blue-800">فتح صفحة طلبات التحاليل ←</Link>}>
          <p className="text-sm text-gray-600">لديك <span className="font-bold text-gray-900">{overview?.pending ?? '—'}</span> طلب بانتظار الاعتماد، و<span className="font-bold text-gray-900">{overview?.approved ?? '—'}</span> معتمداً، و<span className="font-bold text-gray-900">{overview?.uploaded ?? '—'}</span> نتيجة مرفوعة، و<span className="font-bold text-gray-900">{overview?.completed ?? '—'}</span> مكتملاً.</p>
          <p className="mt-2 text-xs text-gray-400">الاعتماد (مع التجهيز والميعاد والتعليمات) والرفض ورفع النتائج والإشعار متاحة من صفحة طلبات التحاليل. القائمة تشمل كل الطلبات على المنصة، وليست مخصصة لمعملك فقط.</p>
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
    { label: 'طلبات الأشعة', desc: 'راجع الطلبات وحدد التجهيز والميعاد والتعليمات ثم اعتمدها أو ارفضها، وارفع الصور والتقارير', icon: Languages, color: 'amber', to: '/radiology' },
    { label: 'دليل مراكز الأشعة', desc: 'اعرض موقع مركزك في الدليل العام', icon: MapPin, color: 'amber', to: '/radiology-centers' },
    { label: 'إعدادات الحساب', desc: 'بياناتك الشخصية وكلمة المرور', icon: User, color: 'purple', to: '/account-settings' },
  ]

  return (
    <div className="space-y-8">
      <HubHero role="radiology_center" name={name} subtitle="تحديد التجهيز والميعاد والتعليمات والاعتماد ورفع الصور والتقارير" />
      <section>
        <h2 className="mb-3 text-lg font-bold text-gray-900">نظرة عامة على الطلبات</h2>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <OverviewCard
            label="طلبات بانتظار المعالجة" icon={Clock3} tone="amber"
            main={overview ? `${overview.pending} طلب` : '…'}
            sub={overview ? `${overview.rejected} طلب مرفوض` : ''}
            onClick={() => setOpenWindow('requests')}
          />
          <OverviewCard
            label="طلبات معتمدة" icon={CheckCircle} tone="blue"
            main={overview ? `${overview.approved} طلب` : '…'}
            sub="بانتظار رفع الصور"
            to="/radiology"
          />
          <OverviewCard
            label="تقارير جاهزة" icon={CheckCircle} tone="purple"
            main={overview ? `${overview.reports} تقرير` : '…'}
            sub="تقارير أشعة جاهزة"
            to="/radiology"
          />
          <OverviewCard
            label="طلبات مرفوضة" icon={XCircle} tone="red"
            main={overview ? `${overview.rejected} طلب` : '…'}
            sub="طلبات رفضها المركز"
            to="/radiology"
          />
        </div>
      </section>

      <div className="rounded-2xl border border-green-200 bg-green-50 p-4 text-sm text-green-800">
        <span className="font-bold">كيف تعمل الطلبات الآن: </span>
        عند الاعتماد حدد التجهيز والميعاد والتعليمات لكل فحص من صفحة الطلبات، وبعدها ارفع الصور والتقرير لأي طلب معتمد — بما فيها طلبات المرضى والأطباء.
      </div>

      <PatientHubSection title="خدمات مركز الأشعة" subtitle="كل ما يخص المركز في مكان واحد">
        {services.map((s) => <PatientHubCard key={s.to} {...s} />)}
      </PatientHubSection>

      <ProviderAccreditation user={user} status={user.profile?.status || null} />

      {openWindow === 'requests' && (
        <FloatingWindow title="طلبات الأشعة" icon={Languages} onClose={() => setOpenWindow(null)}
          footer={<Link to="/radiology" className="text-sm font-bold text-blue-600 hover:text-blue-800">فتح صفحة طلبات الأشعة ←</Link>}>
          <p className="text-sm text-gray-600">لديك <span className="font-bold text-gray-900">{overview?.pending ?? '—'}</span> طلب بانتظار المعالجة، و<span className="font-bold text-gray-900">{overview?.approved ?? '—'}</span> معتمداً، و<span className="font-bold text-gray-900">{overview?.images ?? '—'}</span> طلب صوره مرفوعة، و<span className="font-bold text-gray-900">{overview?.reports ?? '—'}</span> تقرير جاهز، و<span className="font-bold text-gray-900">{overview?.rejected ?? '—'}</span> مرفوضاً.</p>
          <p className="mt-2 text-xs text-gray-400">الاعتماد (مع التجهيز والميعاد والتعليمات) والرفض ورفع الصور والتقارير والمشاركة متاحة من صفحة طلبات الأشعة. القائمة تشمل كل الطلبات على المنصة، وليست مخصصة لمركزك فقط.</p>
        </FloatingWindow>
      )}
    </div>
  )
}

export default function DashboardPage() {
  const { user, token, isAdmin, roleLabel } = useAuth()
  const role = user?.user_type
  const name = user?.profile?.first_name || user?.profile?.legal_name || user?.email
  return (
    <div className="min-h-screen bg-transparent py-5 sm:py-8">
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <div className="mb-6 flex flex-col justify-between gap-4 sm:mb-8 md:flex-row md:items-center">
          <div><p className="text-sm font-semibold text-blue-600">{roleLabel}</p><h1 className="mt-1 text-2xl font-bold text-gray-900 sm:text-3xl">مرحباً، {name}</h1><p className="mt-1 text-gray-500">{roleDescriptions[role] || 'إدارة المنصة والصلاحيات'}</p></div>
          {isAdmin && <div className="flex items-center gap-2 rounded-xl bg-blue-50 px-4 py-3 text-sm text-blue-800"><ShieldCheck className="h-5 w-5" /> صلاحيات الإدارة مفعلة</div>}
        </div>
        {role === 'patient' ? <PatientDashboard user={user} />
          : role === 'doctor' ? <DoctorHub user={user} token={token} />
          : role === 'hospital' ? <HospitalHub user={user} token={token} />
          : role === 'pharmacy' ? <PharmacyHub user={user} token={token} />
          : role === 'lab' ? <LabHub user={user} token={token} />
          : role === 'radiology_center' ? <RadiologyHub user={user} token={token} />
          : <ProviderDashboard user={user} token={token} />}
      </div>
    </div>
  )
}