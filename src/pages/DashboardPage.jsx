import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../contexts/AuthContext'
import {
  Activity, Clock3, FileText, Heart,
  Hospital, Languages, LogOut, ShieldCheck, Stethoscope,
  TestTube2, Users, ClipboardList, Pill, Syringe
} from 'lucide-react'
import FloatingWindow from '../components/FloatingWindow'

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

      {user.user_type === 'doctor' && <AvailabilityEditor token={token} />}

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

function PatientDashboard() {
  const { token } = useAuth()
  const [stats, setStats] = useState(null)
  // النافذة العائمة المفتوحة: 'upcoming' | 'medications' | 'vaccinations'
  const [openWindow, setOpenWindow] = useState(null)
  useEffect(() => {
    let cancelled = false
    const headers = { Authorization: `Bearer ${token}` }
    Promise.all([
      fetch('/api/appointments/stats', { headers }).then(response => response.ok ? response.json() : null),
      fetch('/api/medications', { headers }).then(response => response.ok ? response.json() : []),
      fetch('/api/vaccinations', { headers }).then(response => response.ok ? response.json() : []),
    ]).then(([appointments, medications, vaccinations]) => {
      if (cancelled) return
      const medicationList = Array.isArray(medications) ? medications : (medications?.medications || [])
      const vaccinationList = Array.isArray(vaccinations) ? vaccinations : (vaccinations?.vaccinations || [])
      setStats({
        upcoming: appointments?.upcoming ?? 0,
        activeMedications: medicationList.filter(item => item.is_active !== false).length,
        vaccinations: vaccinationList.length,
      })
    }).catch(() => {})
    return () => { cancelled = true }
  }, [token])
  const quickLinks = [
    { label: 'الملف الطبي الإلكتروني', desc: 'الأمراض، العمليات، التحاليل، الأشعة والمزيد', icon: ClipboardList, color: 'blue', to: '/medical-record' },
    { label: 'التقرير الطبي الشامل', desc: 'تقرير طبي شامل قابل للطباعة', icon: FileText, color: 'teal', to: '/clinical-summary' },
    { label: 'الأطباء', desc: 'ابحث عن طبيب وحجز موعد', icon: Stethoscope, color: 'purple', to: '/doctors' },
    { label: 'بنك الدم', desc: 'التبرع بالدم وطلبات الدم', icon: Heart, color: 'red', to: '/blood-bank' },
  ]
  const tones = { blue: 'bg-blue-600', teal: 'bg-teal-600', purple: 'bg-purple-600', red: 'bg-rose-600' }
  return (
    <div className="space-y-6">
      <div className="grid gap-5 md:grid-cols-3">
        <StatCard label="المواعيد القادمة" value={stats?.upcoming ?? '—'} icon={Clock3} onClick={() => setOpenWindow('upcoming')} />
        <StatCard label="الأدوية النشطة" value={stats?.activeMedications ?? '—'} icon={Pill} tone="green" onClick={() => setOpenWindow('medications')} />
        <StatCard label="التطعيمات" value={stats?.vaccinations ?? '—'} icon={Syringe} tone="purple" onClick={() => setOpenWindow('vaccinations')} />
      </div>
      <div className="grid gap-4 md:grid-cols-3">
        {quickLinks.map(l => (
          <Link key={l.to} to={l.to} className="group rounded-2xl border border-gray-100 bg-white p-6 shadow-sm hover:shadow-md hover:border-blue-200 transition-all">
            <div className={`w-12 h-12 rounded-xl ${tones[l.color]} flex items-center justify-center mb-4 group-hover:scale-110 transition-transform`}>
              <l.icon className="w-6 h-6 text-white" />
            </div>
            <h3 className="font-bold text-gray-900">{l.label}</h3>
            <p className="text-sm text-gray-500 mt-1">{l.desc}</p>
          </Link>
        ))}
      </div>

      {/* نوافذ عائمة — من البيانات المحملة بالفعل، بدون جلب جديد */}
      {openWindow === 'upcoming' && (
        <FloatingWindow title="المواعيد القادمة" icon={Clock3} onClose={() => setOpenWindow(null)}
          footer={<Link to="/appointments" className="text-sm font-bold text-blue-600 hover:text-blue-800">فتح صفحة المواعيد ←</Link>}>
          <p className="text-sm text-gray-600">لديك <span className="font-bold text-gray-900">{stats?.upcoming ?? '—'}</span> موعداً قادماً.</p>
          <p className="mt-2 text-xs text-gray-400">التفاصيل الكاملة لكل موعد — الطبيب والتاريخ والمكان — متاحة في صفحة المواعيد.</p>
        </FloatingWindow>
      )}
      {openWindow === 'medications' && (
        <FloatingWindow title="الأدوية النشطة" icon={Pill} onClose={() => setOpenWindow(null)}
          footer={<Link to="/medications" className="text-sm font-bold text-blue-600 hover:text-blue-800">فتح صفحة الأدوية ←</Link>}>
          <p className="text-sm text-gray-600">لديك <span className="font-bold text-gray-900">{stats?.activeMedications ?? '—'}</span> دواءً نشطاً حالياً.</p>
          <p className="mt-2 text-xs text-gray-400">الجرعات ومواعيد التناول والتذكيرات متاحة في صفحة الأدوية.</p>
        </FloatingWindow>
      )}
      {openWindow === 'vaccinations' && (
        <FloatingWindow title="التطعيمات" icon={Syringe} onClose={() => setOpenWindow(null)}
          footer={<Link to="/vaccinations" className="text-sm font-bold text-blue-600 hover:text-blue-800">فتح صفحة التطعيمات ←</Link>}>
          <p className="text-sm text-gray-600">لديك <span className="font-bold text-gray-900">{stats?.vaccinations ?? '—'}</span> تطعيماً مسجلاً في ملفك.</p>
          <p className="mt-2 text-xs text-gray-400">سجل التطعيمات الكامل والجرعات القادمة متاح في صفحة التطعيمات.</p>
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
        {role === 'patient' ? <PatientDashboard /> : <ProviderDashboard user={user} token={token} />}
      </div>
    </div>
  )
}