import { useState, useEffect } from 'react'
import { Button } from '@/components/ui/button'
import { useLanguage } from '../contexts/LanguageContext'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { DetailDrawer } from '../components/orders/OrdersUI'
import {
  AddToCalendarButton, PhoneAlarmGuide, ReminderDaysPicker,
  ReminderPermissionPanel,
  browserTimezone, downloadMedicationCalendar,
} from '../components/MedicationReminderControls'
import {
  Pill, Plus, Check, X, Clock, AlertCircle, Calendar,
  Activity, TrendingUp, ChevronDown, ChevronUp, Trash2, Edit,
  Download, Bell, Users, BarChart3,
} from 'lucide-react'

const API = (path) => `/api/medications${path === '/' ? '' : path}`
const safeJson = async (res) => { try { return await res.json() } catch { return {} } }
const authHeader = () => ({
  'Content-Type': 'application/json',
  Authorization: `Bearer ${localStorage.getItem('token')}`,
})

// embedded: داخل تبويب «تذكير ومتابعة الأدوية» في الصيدلية والأدوية
// بكل الوظائف نفسها (إضافة/استيراد/إحصائيات/تذكير/تسجيل جرعات).
export default function MedicationTrackingPage({ embedded = false }) {
  const { t } = useLanguage()
  const [medications, setMedications] = useState([])
  const [todaySummary, setTodaySummary] = useState([])
  const [adherenceStats, setAdherenceStats] = useState(null)
  const [prescriptions, setPrescriptions] = useState([])
  const [loading, setLoading] = useState(true)
  const [showAddForm, setShowAddForm] = useState(false)
  const [showImport, setShowImport] = useState(false)
  const [showStats, setShowStats] = useState(false)
  const [expandedMed, setExpandedMed] = useState(null)
  const [aiAnalysis, setAiAnalysis] = useState(null)
  const [aiLoading, setAiLoading] = useState(false)
  const [msg, setMsg] = useState(null)
  const [importBusy, setImportBusy] = useState(false)
  const [importOptions, setImportOptions] = useState({ notify_family: false, notify_doctor_on_missed: false })

  const [form, setForm] = useState({
    name: '', generic_name: '', strength: '', route: '', prescriber_name: '',
    dosage: '', frequency: '', start_date: '', end_date: '',
    form: 'tablet', instructions: '', side_effects: '', schedule_times: ['08:00'],
    reminder_enabled: true, reminder_days: [],
    notify_family: false, notify_doctor_on_missed: false, missed_dose_threshold: 3,
  })
  const [dueReminders, setDueReminders] = useState([])
  // بعد حفظ دواء جديد: خطوة تقويم تلقائية ثم سؤال الملف الطبي
  const [postAdd, setPostAdd] = useState(null)
  const [reminderEdit, setReminderEdit] = useState(null)

  useEffect(() => { fetchData() }, [])

  const fetchData = async () => {
    setLoading(true)
    try {
      const [medsRes, todayRes, dueRes] = await Promise.all([
        fetch(API('/?status=all'), { headers: authHeader() }),
        fetch(API('/today-summary'), { headers: authHeader() }),
        fetch(API('/due-reminders'), { headers: authHeader() })
      ])
      const dueData = await safeJson(dueRes)
      if (dueData.success) setDueReminders(dueData.due || [])
      const medsData = await safeJson(medsRes)
      const todayData = await safeJson(todayRes)
      if (medsData.success) setMedications(medsData.medications)
      if (todayData.success) setTodaySummary(todayData.summary)
    } catch (e) { console.error(e) }
    setLoading(false)
  }

  const fetchStats = async () => {
    try {
      const res = await fetch(API('/adherence-stats'), { headers: authHeader() })
      const data = await safeJson(res)
      if (data.success) setAdherenceStats(data)
    } catch (e) { console.error(e) }
  }

  const fetchPrescriptions = async () => {
    try {
      const res = await fetch('/api/prescriptions?status=active', { headers: authHeader() })
      const data = await safeJson(res)
      if (Array.isArray(data)) setPrescriptions(data)
      else if (data.prescriptions) setPrescriptions(data.prescriptions)
    } catch (e) { console.error(e) }
  }

  const handleAddMedication = async (e) => {
    e.preventDefault()
    const times = form.schedule_times.filter(Boolean)
    const wantsCalendar = Boolean(form.reminder_enabled && times.length)
    try {
      const res = await fetch(API('/'), {
        method: 'POST', headers: authHeader(),
        // يبدأ خارج الملف الطبي حتى يجيب المستخدم على السؤال بعد
        // خطوة التقويم؛ نعم تُعلّمه ظاهرًا في نفس الصف بلا تكرار.
        body: JSON.stringify({ ...form, schedule_times: times, in_medical_record: false, timezone: browserTimezone() })
      })
      const data = await safeJson(res)
      if (data.success) {
        const med = data.medication || { name: form.name }
        setShowAddForm(false)
        setForm({ name: '', generic_name: '', strength: '', route: '', prescriber_name: '', dosage: '', frequency: '', start_date: '', end_date: '', form: 'tablet', instructions: '', side_effects: '', schedule_times: ['08:00'], reminder_enabled: true, reminder_days: [], notify_family: false, notify_doctor_on_missed: false, missed_dose_threshold: 3 })
        fetchData()
        // خطوة التقويم تلقائيًا فور الحفظ: تنزيل ملف ICS يفتحه
        // المستخدم في تقويم هاتفه — لا إضافة صامتة لجهازه.
        setPostAdd({
          med, step: 'calendar', busy: wantsCalendar, error: null,
          calendar: wantsCalendar ? 'downloading' : 'skipped',
        })
        if (wantsCalendar && med.id) {
          const result = await downloadMedicationCalendar(med.id)
          setPostAdd(cur => (cur && cur.med.id === med.id ? {
            ...cur, busy: false,
            calendar: result.ok ? 'done' : 'error',
            error: result.ok ? null : result.error,
          } : cur))
        }
      } else setMsg({ type: 'error', text: data.error || t('حدث خطأ') })
    } catch { setMsg({ type: 'error', text: t('تعذّر الوصول للخادم — تأكد من الإنترنت وحاول مرة أخرى') }) }
  }

  const retryPostAddCalendar = async () => {
    if (!postAdd?.med?.id) return
    setPostAdd(cur => ({ ...cur, busy: true, calendar: 'downloading', error: null }))
    const result = await downloadMedicationCalendar(postAdd.med.id)
    setPostAdd(cur => (cur ? {
      ...cur, busy: false,
      calendar: result.ok ? 'done' : 'error',
      error: result.ok ? null : result.error,
    } : cur))
  }

  const answerMedicalRecord = async (yes) => {
    if (!postAdd?.med?.id) { setPostAdd(null); return }
    if (!yes) {
      setPostAdd(null)
      setMsg({ type: 'success', text: t('تمت إضافة الدواء للمتابعة فقط، ولن يظهر في ملفك الطبي') })
      return
    }
    setPostAdd(cur => ({ ...cur, busy: true, error: null }))
    try {
      const res = await fetch(API(`/${postAdd.med.id}/medical-record`), {
        method: 'PUT', headers: authHeader(),
        body: JSON.stringify({ in_medical_record: true }),
      })
      const data = await safeJson(res)
      if (data.success) {
        setPostAdd(null)
        setMsg({ type: 'success', text: t('تمت إضافة الدواء للمتابعة ولملفك الطبي ✓') })
        fetchData()
      } else {
        // الخطأ يظهر داخل النافذة ويبقى السؤال لإعادة المحاولة
        setPostAdd(cur => (cur ? { ...cur, busy: false, error: data.error || t('تعذّر حفظ اختيار الملف الطبي — حاول مرة أخرى') } : cur))
      }
    } catch {
      setPostAdd(cur => (cur ? { ...cur, busy: false, error: t('تعذّر حفظ اختيار الملف الطبي — تأكد من الإنترنت وحاول مرة أخرى') } : cur))
    }
  }

  const addExistingToRecord = async (med) => {
    try {
      const res = await fetch(API(`/${med.id}/medical-record`), {
        method: 'PUT', headers: authHeader(),
        body: JSON.stringify({ in_medical_record: true }),
      })
      const data = await safeJson(res)
      if (data.success) {
        setMsg({ type: 'success', text: t('تمت إضافة الدواء لملفك الطبي ✓') })
        fetchData()
      } else setMsg({ type: 'error', text: data.error || t('تعذّر حفظ اختيار الملف الطبي — حاول مرة أخرى') })
    } catch { setMsg({ type: 'error', text: t('تعذّر حفظ اختيار الملف الطبي — تأكد من الإنترنت وحاول مرة أخرى') }) }
  }

  const closePostAdd = () => {
    // الإغلاق بلا جواب = الدواء في المتابعة فقط، ويُقال صراحة
    setPostAdd(null)
    setMsg({ type: 'success', text: t('تمت إضافة الدواء للمتابعة فقط، ولن يظهر في ملفك الطبي') })
  }

  const handleImportFromPrescription = async (prescriptionId) => {
    setImportBusy(true)
    try {
      const res = await fetch(API(`/import-from-prescription/${prescriptionId}`), {
        method: 'POST', headers: authHeader(),
        body: JSON.stringify(importOptions),
      })
      const data = await safeJson(res)
      if (data.success) {
        setMsg({ type: 'success', text: t('تم استيراد {count} دواء من الوصفة بنجاح', { count: data.imported }) })
        setShowImport(false)
        fetchData()
      } else setMsg({ type: 'error', text: data.error || t('حدث خطأ') })
    } catch { setMsg({ type: 'error', text: t('تعذّر الوصول للخادم — تأكد من الإنترنت وحاول مرة أخرى') }) }
    setImportBusy(false)
  }

  const logMedication = async (medId, status, doseAt) => {
    try {
      const res = await fetch(API(`/${medId}/log`), {
        method: 'POST', headers: authHeader(),
        body: JSON.stringify(doseAt ? { status, dose_at: doseAt } : { status })
      })
      const data = await safeJson(res)
      if (data.success) {
        setMsg({ type: 'success', text: status === 'taken' ? t('تم تسجيل تناول الدواء ✓') : status === 'skipped' ? t('تم تسجيل تخطي الجرعة') : t('تم تسجيل تفويت الدواء') })
        fetchData()
      } else setMsg({ type: 'error', text: data.error || t('تعذر تسجيل الجرعة') })
    } catch { setMsg({ type: 'error', text: t('تعذر تسجيل الجرعة — تأكد من الإنترنت وحاول مرة أخرى') }) }
  }

  // فتح الصفحة من تنبيه Push (أو زر تناولتها/تخطيتها فيه):
  // تسجيل حالة نفس الجرعة مرة واحدة ثم تنظيف الرابط.
  useEffect(() => {
    const params = new URLSearchParams(window.location.search)
    const medId = params.get('dose_med')
    const doseAt = params.get('dose_at')
    const action = params.get('dose_action')
    if (medId && doseAt && (action === 'taken' || action === 'skipped')) {
      window.history.replaceState({}, '', window.location.pathname)
      logMedication(Number(medId), action, doseAt)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const deleteMedication = async (medId) => {
    try {
      await fetch(API(`/${medId}`), { method: 'DELETE', headers: authHeader() })
      fetchData()
    } catch (e) { console.error(e) }
  }

  const saveReminderEdit = async (med) => {
    if (!reminderEdit || reminderEdit.id !== med.id) return
    try {
      const res = await fetch(API(`/${med.id}`), {
        method: 'PUT', headers: authHeader(),
        body: JSON.stringify({
          reminder_enabled: reminderEdit.enabled,
          schedule_times: reminderEdit.times.filter(Boolean),
          reminder_days: reminderEdit.days,
          timezone: browserTimezone(),
        }),
      })
      const data = await safeJson(res)
      if (data.success) {
        setMsg({ type: 'success', text: t('تم حفظ مواعيد التذكير وإلغاء التنبيهات القديمة ✓') })
        setReminderEdit(null)
        fetchData()
      } else setMsg({ type: 'error', text: data.error || t('تعذّر حفظ مواعيد التذكير') })
    } catch { setMsg({ type: 'error', text: t('تعذّر حفظ مواعيد التذكير — تأكد من الإنترنت') }) }
  }

  const runAIAnalysis = async () => {
    setAiLoading(true)
    try {
      const res = await fetch('/api/ai/medication-adherence', { headers: authHeader() })
      const data = await safeJson(res)
      if (data.success) setAiAnalysis(data.analysis)
      else setMsg({ type: 'error', text: data.error || t('لم يتمكن الذكاء الاصطناعي من التحليل') })
    } catch { setMsg({ type: 'error', text: t('خطأ في التحليل') }) }
    setAiLoading(false)
  }

  const frequencyOptions = [
    'مرة يومياً', 'مرتين يومياً', 'ثلاث مرات يومياً',
    'كل 8 ساعات', 'كل 12 ساعة', 'عند الحاجة', 'أسبوعياً',
  ]

  const formOptions = [
    { value: 'tablet', label: 'قرص' },
    { value: 'capsule', label: 'كبسولة' },
    { value: 'syrup', label: 'شراب' },
    { value: 'injection', label: 'حقنة' },
    { value: 'drops', label: 'قطرات' },
    { value: 'cream', label: 'كريم' },
  ]

  if (loading) return (
    <div className={`${embedded ? 'min-h-[40vh]' : 'min-h-screen'} flex items-center justify-center`}>
      <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-blue-600" />
    </div>
  )

  const todayDone = todaySummary.filter(s => s.is_complete).length
  const todayTotal = todaySummary.length
  const avgAdherence = medications.length > 0
    ? Math.round(medications.reduce((a, m) => a + (m.adherence_rate || 0), 0) / medications.length)
    : 0

  return (
    <div className={embedded ? 'py-6' : 'min-h-screen bg-gray-50 py-8'}>
      <div className="max-w-5xl mx-auto px-4">

        {/* Header */}
        <div className="flex flex-wrap items-center justify-between mb-8 gap-3">
          <div>
            <h2 className="text-3xl font-bold text-gray-900 flex items-center gap-2">
              <Pill className="text-blue-600" size={32} />
              {t('تذكير ومتابعة الأدوية')}
            </h2>
            <p className="text-gray-500 mt-1">{t('تتبع جدول أدويتك وسجل تناولها يومياً')}</p>
          </div>
          <div className="flex gap-2 flex-wrap">
            <Button variant="outline" onClick={async () => { setShowImport(v => !v); if (!showImport) await fetchPrescriptions() }}
              className="border-green-300 text-green-700 hover:bg-green-50">
              <Download size={16} className="ml-1" /> {t('استيراد من وصفة')}
            </Button>
            <Button variant="outline" onClick={async () => { setShowStats(v => !v); if (!showStats) await fetchStats() }}
              className="border-purple-300 text-purple-700 hover:bg-purple-50">
              <BarChart3 size={16} className="ml-1" /> {t('إحصائيات الالتزام')}
            </Button>
            <Button onClick={() => setShowAddForm(true)} className="bg-blue-600 hover:bg-blue-700">
              <Plus size={18} className="ml-1" /> {t('إضافة دواء')}
            </Button>
          </div>
        </div>

        {msg && (
          <Alert className={`mb-4 ${msg.type === 'success' ? 'border-green-500' : 'border-red-500'}`}>
            <AlertDescription className="flex items-center justify-between">
              {t(msg.text)}
              <button onClick={() => setMsg(null)} className="text-gray-400 hover:text-gray-600 text-xs ml-3">✕</button>
            </AlertDescription>
          </Alert>
        )}

        <ReminderPermissionPanel hasMedication={medications.length > 0} />

        {/* استيراد من وصفة */}
        {showImport && (
          <div className="bg-white rounded-xl shadow-sm border border-green-100 p-5 mb-6">
            <h2 className="text-lg font-bold text-gray-800 mb-4 flex items-center gap-2">
              <Download size={20} className="text-green-600" /> {t('استيراد الأدوية من وصفة طبيب')}
            </h2>
            <div className="flex gap-4 mb-4 text-sm">
              <label className="flex items-center gap-2 cursor-pointer">
                <input type="checkbox" checked={importOptions.notify_family}
                  onChange={e => setImportOptions(o => ({ ...o, notify_family: e.target.checked }))}
                  className="w-4 h-4 rounded text-blue-600" />
                <span className="flex items-center gap-1"><Users size={14} className="text-blue-500" /> {t('إشعار أفراد الأسرة عند التفويت')}</span>
              </label>
              <label className="flex items-center gap-2 cursor-pointer">
                <input type="checkbox" checked={importOptions.notify_doctor_on_missed}
                  onChange={e => setImportOptions(o => ({ ...o, notify_doctor_on_missed: e.target.checked }))}
                  className="w-4 h-4 rounded text-blue-600" />
                <span className="flex items-center gap-1"><Bell size={14} className="text-orange-500" /> {t('إشعار الطبيب عند التفويت المتكرر')}</span>
              </label>
            </div>
            {prescriptions.length === 0 ? (
              <p className="text-gray-400 text-sm py-4 text-center">{t('لا توجد وصفات نشطة متاحة للاستيراد')}</p>
            ) : (
              <div className="space-y-2">
                {prescriptions.map(rx => (
                  <div key={rx.id} className="flex items-center justify-between bg-gray-50 rounded-lg p-3 border border-gray-100">
                    <div className="text-sm">
                      <p className="font-medium text-gray-800">
                        {t('وصفة #{id} — {count} دواء', { id: rx.id, count: rx.items?.length || 0 })}
                      </p>
                      <p className="text-gray-400 text-xs">{rx.created_at ? new Date(rx.created_at).toLocaleDateString(document.documentElement.lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn') : ''}</p>
                    </div>
                    <button
                      disabled={importBusy}
                      onClick={() => handleImportFromPrescription(rx.id)}
                      className="bg-green-600 hover:bg-green-700 text-white px-3 py-1.5 rounded-lg text-xs font-medium disabled:opacity-60">
                      {importBusy ? t('جاري...') : t('استيراد')}
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* إحصائيات الالتزام */}
        {showStats && adherenceStats && (
          <div className="bg-white rounded-xl shadow-sm border border-purple-100 p-5 mb-6">
            <h2 className="text-lg font-bold text-gray-800 mb-4 flex items-center gap-2">
              <BarChart3 size={20} className="text-purple-600" /> {t('إحصائيات الالتزام (آخر {days} يوماً)', { days: adherenceStats.period_days })}
            </h2>
            <div className="flex items-center gap-4 mb-4">
              <div className="text-center">
                <p className="text-4xl font-bold text-purple-600">{adherenceStats.overall_adherence_rate}%</p>
                <p className="text-sm text-gray-500">{t('معدل الالتزام الإجمالي')}</p>
              </div>
            </div>
            <div className="space-y-3">
              {adherenceStats.medications.map(stat => (
                <div key={stat.medication_id} className="flex items-center gap-3">
                  <div className="flex-1">
                    <div className="flex justify-between text-sm mb-1">
                      <span className="font-medium text-gray-700">{stat.medication_name} ({stat.dosage})</span>
                      <span className={`font-bold ${stat.adherence_rate >= 80 ? 'text-green-600' : stat.adherence_rate >= 50 ? 'text-orange-500' : 'text-red-600'}`}>
                        {stat.adherence_rate}%
                      </span>
                    </div>
                    <div className="h-2 bg-gray-100 rounded-full overflow-hidden">
                      <div className={`h-full rounded-full transition-all ${stat.adherence_rate >= 80 ? 'bg-green-500' : stat.adherence_rate >= 50 ? 'bg-orange-500' : 'bg-red-500'}`}
                        style={{ width: `${stat.adherence_rate}%` }} />
                    </div>
                    <p className="text-xs text-gray-400 mt-0.5">
                      {t('أُخذ {taken} · فُوِّت {missed} · تُجووّز {skipped}', { taken: stat.taken, missed: stat.missed, skipped: stat.skipped })}
                    </p>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Today Summary */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-8">
          <div className="bg-white rounded-xl p-5 shadow-sm border border-gray-100">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-gray-500 text-sm">{t('جرعات اليوم')}</p>
                <p className="text-3xl font-bold text-blue-600">{todayDone}/{todayTotal}</p>
              </div>
              <Calendar className="text-blue-400" size={36} />
            </div>
          </div>
          <div className="bg-white rounded-xl p-5 shadow-sm border border-gray-100">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-gray-500 text-sm">{t('الأدوية النشطة')}</p>
                <p className="text-3xl font-bold text-green-600">{medications.length}</p>
              </div>
              <Activity className="text-green-400" size={36} />
            </div>
          </div>
          <div className="bg-white rounded-xl p-5 shadow-sm border border-gray-100">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-gray-500 text-sm">{t('متوسط الالتزام')}</p>
                <p className={`text-3xl font-bold ${avgAdherence >= 80 ? 'text-green-600' : avgAdherence >= 50 ? 'text-orange-500' : 'text-purple-600'}`}>
                  {avgAdherence}%
                </p>
              </div>
              <TrendingUp className="text-purple-400" size={36} />
            </div>
          </div>
        </div>

        {/* Today's Schedule */}
        {todaySummary.length > 0 && (
          <div className="bg-white rounded-xl shadow-sm border border-gray-100 p-5 mb-6">
            <h2 className="text-lg font-bold text-gray-800 mb-4 flex items-center gap-2">
              <Clock size={20} className="text-blue-500" /> {t('جدول اليوم')}
            </h2>
            <div className="space-y-3">
              {todaySummary.map((item, i) => (
                <div key={i} className={`flex items-center justify-between p-3 rounded-lg ${item.is_complete ? 'bg-green-50' : 'bg-gray-50'}`}>
                  <div className="flex items-center gap-3">
                    <div className={`w-2 h-2 rounded-full ${item.is_complete ? 'bg-green-500' : 'bg-gray-300'}`} />
                    <div>
                      <p className="font-medium text-gray-800">{item.medication.name}</p>
                      <p className="text-sm text-gray-500">{item.medication.dosage} — {t(item.medication.frequency)}</p>
                      {item.medication.source === 'prescription' && (
                        <span className="text-xs text-green-600 bg-green-50 px-1.5 py-0.5 rounded">{t('من وصفة طبيب')}</span>
                      )}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="text-xs text-gray-400">{item.taken_today}/{item.total_doses_today}</span>
                    {!item.is_complete && (
                      <>
                        <Button size="sm" onClick={() => logMedication(item.medication.id, 'taken')}
                          className="bg-green-500 hover:bg-green-600 text-white px-3 py-1 text-xs">
                          <Check size={14} className="ml-1" /> {t('تناولت')}
                        </Button>
                        <Button size="sm" variant="outline" onClick={() => logMedication(item.medication.id, 'missed')}
                          className="text-red-500 border-red-300 px-3 py-1 text-xs">
                          <X size={14} className="ml-1" /> {t('فوّت')}
                        </Button>
                      </>
                    )}
                    {item.is_complete && <span className="text-green-600 text-sm font-medium">{t('✓ مكتمل')}</span>}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* AI Analysis */}
        <div className="bg-white rounded-xl shadow-sm border border-blue-100 p-5 mb-6">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-lg font-bold text-gray-800 flex items-center gap-2">
              <Activity size={20} className="text-purple-500" /> {t('تحليل الالتزام بالذكاء الاصطناعي')}
            </h2>
            <Button onClick={runAIAnalysis} disabled={aiLoading} variant="outline"
              className="border-purple-300 text-purple-600 hover:bg-purple-50">
              {aiLoading ? t('جار التحليل...') : t('🤖 حلل التزامي')}
            </Button>
          </div>
          {aiAnalysis && (
            <div className="bg-purple-50 rounded-lg p-4 text-sm text-gray-700 whitespace-pre-wrap leading-relaxed">
              {aiAnalysis}
            </div>
          )}
          {!aiAnalysis && <p className="text-gray-400 text-sm">{t('اضغط على "حلل التزامي" للحصول على تقرير مخصص')}</p>}
        </div>

        {dueReminders.length > 0 && (
          <div role="status" className="mb-4 rounded-xl border border-amber-300 bg-amber-50 p-4">
            <p className="font-bold text-amber-900">{t('جرعات مستحقة الآن')}</p>
            {dueReminders.map(d => (
              <div key={`${d.medication_id}-${d.time}`} className="mt-2 flex flex-wrap items-center gap-2 text-sm text-amber-900">
                <span>{d.name}{d.dosage ? ` — ${d.dosage}` : ''} · {d.time}</span>
                <Button size="sm" onClick={() => logMedication(d.medication_id, 'taken', d.dose_at)} className="bg-green-600 hover:bg-green-700">{t('تناولتها')}</Button>
                <Button size="sm" variant="outline" onClick={() => logMedication(d.medication_id, 'missed', d.dose_at)}>{t('لم أتناولها')}</Button>
                <Button size="sm" variant="outline" onClick={() => logMedication(d.medication_id, 'skipped', d.dose_at)}>{t('تخطيتها')}</Button>
              </div>
            ))}
          </div>
        )}

        {/* Add Medication Form — صفحة عائمة فوق نفس الصفحة:
            درج جانبي ديسكتوب وbottom sheet موبايل، والتمرير محفوظ. */}
        <DetailDrawer open={showAddForm} onClose={() => setShowAddForm(false)}
          title={t('إضافة دواء للمتابعة')}
          subtitle={t('تتبع جدول أدويتك وسجل تناولها يومياً')}>
            <form onSubmit={handleAddMedication} className="space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <Label>{t('اسم الدواء *')}</Label>
                  <Input required value={form.name} onChange={e => setForm(f => ({...f, name: e.target.value}))} placeholder={t('اسم الدواء')} className="mt-1" />
                </div>
                <div>
                  <Label>{t('المادة الفعالة')}</Label>
                  <Input value={form.generic_name} onChange={e => setForm(f => ({...f, generic_name: e.target.value}))} className="mt-1" />
                </div>
                <div>
                  <Label>{t('التركيز')}</Label>
                  <Input value={form.strength} onChange={e => setForm(f => ({...f, strength: e.target.value}))} placeholder={t('مثال: 500mg')} className="mt-1" />
                </div>
                <div>
                  <Label>{t('جرعة الطبيب كما وصفها')}</Label>
                  <Input value={form.dosage} onChange={e => setForm(f => ({...f, dosage: e.target.value}))} placeholder={t('مثال: قرص واحد')} className="mt-1" />
                </div>
                <div>
                  <Label>{t('طريقة التناول')}</Label>
                  <select value={form.route} onChange={e => setForm(f => ({...f, route: e.target.value}))}
                    className="mt-1 w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500">
                    <option value="">{t('-- اختر --')}</option>
                    {['بالفم', 'حقن', 'موضعي', 'استنشاق', 'قطرة عين', 'أخرى'].map(o => <option key={o} value={o}>{t(o)}</option>)}
                  </select>
                </div>
                <div>
                  <Label>{t('الطبيب الواصف')}</Label>
                  <Input value={form.prescriber_name} onChange={e => setForm(f => ({...f, prescriber_name: e.target.value}))} className="mt-1" />
                </div>
                <div>
                  <Label>{t('الشكل الدوائي')}</Label>
                  <select value={form.form} onChange={e => setForm(f => ({...f, form: e.target.value}))}
                    className="mt-1 w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500">
                    {formOptions.map(o => <option key={o.value} value={o.value}>{t(o.label)}</option>)}
                  </select>
                </div>
                <div>
                  <Label>{t('مرات التناول')}</Label>
                  <select value={form.frequency} onChange={e => setForm(f => ({...f, frequency: e.target.value}))}
                    className="mt-1 w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500">
                    <option value="">{t('-- اختر --')}</option>
                    {frequencyOptions.map(o => <option key={o} value={o}>{t(o)}</option>)}
                  </select>
                </div>
                <div>
                  <Label>{t('تاريخ البدء')}</Label>
                  <Input type="date" value={form.start_date} onChange={e => setForm(f => ({...f, start_date: e.target.value}))} className="mt-1" />
                </div>
                <div>
                  <Label>{t('تاريخ الانتهاء')}</Label>
                  <Input type="date" value={form.end_date} onChange={e => setForm(f => ({...f, end_date: e.target.value}))} className="mt-1" />
                </div>
              </div>

              <label className="flex items-center gap-2 text-sm font-semibold cursor-pointer">
                <input type="checkbox" checked={form.reminder_enabled}
                  onChange={e => setForm(f => ({...f, reminder_enabled: e.target.checked}))}
                  className="w-4 h-4 rounded text-blue-600" />
                {t('تذكيرني بمواعيد الجرعات (يتوقف تلقائيًا بعد تاريخ الانتهاء)')}
              </label>
              {form.reminder_enabled && (
              <div>
                <Label>{t('أوقات التذكير')}</Label>
                <div className="flex flex-wrap gap-2 mt-1">
                  {form.schedule_times.map((t, i) => (
                    <div key={i} className="flex items-center gap-1">
                      <input type="time" value={t}
                        onChange={e => setForm(f => ({ ...f, schedule_times: f.schedule_times.map((v, j) => j === i ? e.target.value : v) }))}
                        className="border border-gray-200 rounded-lg px-2 py-1.5 text-sm focus:ring-2 focus:ring-blue-500 outline-none" />
                      {i > 0 && (
                        <button type="button" onClick={() => setForm(f => ({ ...f, schedule_times: f.schedule_times.filter((_, j) => j !== i) }))}
                          className="text-red-400 hover:text-red-600"><X size={14} /></button>
                      )}
                    </div>
                  ))}
                  <button type="button" onClick={() => setForm(f => ({ ...f, schedule_times: [...f.schedule_times, '12:00'] }))}
                    className="text-blue-600 hover:text-blue-800 text-xs flex items-center gap-1 border border-blue-200 px-2 py-1 rounded-lg">
                    <Plus size={12} /> {t('إضافة وقت')}
                  </button>
                </div>
              </div>
              )}

              {form.reminder_enabled && (
                <ReminderDaysPicker value={form.reminder_days}
                  onChange={days => setForm(f => ({ ...f, reminder_days: days }))} />
              )}

              <div>
                <Label>{t('تعليمات خاصة')}</Label>
                <Input value={form.instructions} onChange={e => setForm(f => ({...f, instructions: e.target.value}))} placeholder={t('مثال: بعد الأكل')} className="mt-1" />
              </div>

              {/* إعدادات الإشعارات */}
              <div className="bg-blue-50 rounded-xl p-4 border border-blue-100">
                <h4 className="text-sm font-semibold text-blue-800 mb-3 flex items-center gap-1"><Bell size={14}/> {t('إعدادات الإشعارات')}</h4>
                <div className="space-y-2">
                  <label className="flex items-center gap-2 cursor-pointer">
                    <input type="checkbox" checked={form.notify_family}
                      onChange={e => setForm(f => ({...f, notify_family: e.target.checked}))}
                      className="w-4 h-4 rounded text-blue-600" />
                    <span className="text-sm text-gray-700 flex items-center gap-1"><Users size={13} className="text-blue-500"/> {t('إشعار أفراد الأسرة عند تفويت جرعة')}</span>
                  </label>
                  <label className="flex items-center gap-2 cursor-pointer">
                    <input type="checkbox" checked={form.notify_doctor_on_missed}
                      onChange={e => setForm(f => ({...f, notify_doctor_on_missed: e.target.checked}))}
                      className="w-4 h-4 rounded text-blue-600" />
                    <span className="text-sm text-gray-700 flex items-center gap-1"><Bell size={13} className="text-orange-500"/> {t('إشعار الطبيب عند تكرار التفويت')}</span>
                  </label>
                  {form.notify_doctor_on_missed && (
                    <div className="flex items-center gap-2 mt-1 mr-6">
                      <span className="text-xs text-gray-500">{t('إشعار الطبيب بعد')}</span>
                      <input type="number" min={1} max={10} value={form.missed_dose_threshold}
                        onChange={e => setForm(f => ({...f, missed_dose_threshold: parseInt(e.target.value)}))}
                        className="w-14 border border-gray-200 rounded px-2 py-1 text-sm text-center" />
                      <span className="text-xs text-gray-500">{t('جرعات فائتة')}</span>
                    </div>
                  )}
                </div>
              </div>

              <div className="flex gap-3 justify-end">
                <Button type="button" variant="outline" onClick={() => setShowAddForm(false)}>{t('إلغاء')}</Button>
                <Button type="submit" className="bg-blue-600 hover:bg-blue-700">{t('حفظ الدواء')}</Button>
              </div>
            </form>
        </DetailDrawer>

        {/* بعد حفظ دواء جديد: تقويم تلقائي ثم سؤال الملف الطبي */}
        <DetailDrawer open={Boolean(postAdd)} onClose={closePostAdd}
          title={t('تمت إضافة الدواء للمتابعة ✓')}
          subtitle={postAdd?.med?.name || ''}>
          {postAdd?.step === 'calendar' && (
            <div className="space-y-4">
              <h3 className="font-bold flex items-center gap-2">
                <Calendar size={18} className="text-blue-600" />
                {t('إضافة الدواء للتقويم')}
              </h3>
              {postAdd.calendar === 'downloading' && (
                <p role="status" className="text-sm text-gray-600">{t('جاري إنشاء ملف تقويم الدواء...')}</p>
              )}
              {postAdd.calendar === 'done' && (
                <p role="status" className="text-sm text-green-700 font-medium">
                  {t('نزّلنا ملف تقويم الدواء — افتحه من التنزيلات لإضافته لتقويم هاتفك، وستصلك تنبيهاته بلا إنترنت. لا نضيف شيئًا لجهازك دون فتحك الملف.')}
                </p>
              )}
              {postAdd.calendar === 'skipped' && (
                <p role="status" className="text-sm text-gray-600">
                  {t('لم تُفعّل تذكيرًا بموعد للدواء، فلا ملف تقويم بعد. فعّل التذكير واكتب موعدًا من بطاقة الدواء ثم اضغط «أضف للتقويم».')}
                </p>
              )}
              {postAdd.calendar === 'error' && (
                <p role="alert" className="text-sm text-red-700 font-medium">{t(postAdd.error)}</p>
              )}
              <PhoneAlarmGuide />
              <div className="flex flex-wrap gap-3 justify-end">
                {(postAdd.calendar === 'error' || postAdd.calendar === 'done') && (
                  <Button type="button" variant="outline" disabled={postAdd.busy}
                    onClick={retryPostAddCalendar}>
                    {t('تنزيل ملف التقويم مرة أخرى')}
                  </Button>
                )}
                <Button type="button" disabled={postAdd.busy}
                  onClick={() => setPostAdd(cur => ({ ...cur, step: 'record', error: null }))}
                  className="bg-blue-600 hover:bg-blue-700">
                  {t('متابعة')}
                </Button>
              </div>
            </div>
          )}
          {postAdd?.step === 'record' && (
            <div className="space-y-4">
              <h3 className="font-bold">{t('هل تريد إضافته للملف الطبي؟')}</h3>
              <p className="text-sm text-gray-600">
                {t('إن أضفته سيظهر في ملفك الطبي وتقريرك وكارت الطوارئ. وإن لم تضفه سيبقى في متابعة الأدوية وتذكيراتها فقط.')}
              </p>
              {postAdd.error && (
                <p role="alert" className="text-sm text-red-700 font-medium">{t(postAdd.error)}</p>
              )}
              <div className="flex flex-wrap gap-3 justify-end">
                <Button type="button" variant="outline" disabled={postAdd.busy}
                  onClick={() => answerMedicalRecord(false)}>
                  {t('لا، للمتابعة فقط')}
                </Button>
                <Button type="button" disabled={postAdd.busy}
                  onClick={() => answerMedicalRecord(true)}
                  className="bg-blue-600 hover:bg-blue-700">
                  {postAdd.busy ? t('جاري...') : t('نعم، أضفه للملف الطبي')}
                </Button>
              </div>
            </div>
          )}
        </DetailDrawer>

        {/* Medications List */}
        <div className="space-y-4">
          <h2 className="text-lg font-bold text-gray-800">{t('أدويتي النشطة ({count})', { count: medications.length })}</h2>
          {medications.length === 0 ? (
            <div className="text-center py-12 bg-white rounded-xl border border-gray-100">
              <Pill size={40} className="mx-auto mb-3 text-gray-300" />
              <p className="text-gray-400">{t('لا توجد أدوية مضافة')}</p>
              <p className="text-sm text-gray-400 mt-1">{t('أضف دواء يدوياً أو استورد من وصفة طبيبك')}</p>
              <Button onClick={() => setShowAddForm(true)} className="mt-4 bg-brand text-brand-contrast hover:opacity-90">
                <Plus size={16} className="ml-1" /> {t('إضافة دواء')}
              </Button>
            </div>
          ) : (
            medications.map(med => (
              <div key={med.id} className="bg-white rounded-xl shadow-sm border border-gray-100 overflow-hidden">
                <div className="flex items-center justify-between p-4 cursor-pointer hover:bg-gray-50"
                  onClick={() => setExpandedMed(expandedMed === med.id ? null : med.id)}>
                  <div className="flex items-center gap-3">
                    <div className={`p-2 rounded-lg ${med.is_active ? 'bg-blue-50 text-blue-600' : 'bg-gray-50 text-gray-400'}`}>
                      <Pill size={18} />
                    </div>
                    <div>
                      <div className="flex items-center gap-2">
                        <p className="font-semibold text-gray-800">{med.name}</p>
                        {med.source === 'prescription' && (
                          <span className="text-xs text-green-600 bg-green-50 px-1.5 py-0.5 rounded">{t('وصفة طبيب')}</span>
                        )}
                        {med.in_medical_record === false && (
                          <span className="text-xs text-amber-700 bg-amber-50 px-1.5 py-0.5 rounded">{t('للمتابعة فقط — مش في الملف الطبي')}</span>
                        )}
                        {med.notify_family && <Users size={12} className="text-blue-500" title={t('إشعار الأسرة مفعّل')} />}
                        {med.notify_doctor_on_missed && <Bell size={12} className="text-orange-500" title={t('إشعار الطبيب مفعّل')} />}
                      </div>
                      <p className="text-sm text-gray-500">{med.dosage} — {t(med.frequency)}</p>
                    </div>
                  </div>
                  <div className="flex items-center gap-3">
                    <div className="text-center">
                      <p className={`text-lg font-bold ${med.adherence_rate >= 80 ? 'text-green-600' : med.adherence_rate >= 50 ? 'text-orange-500' : 'text-red-500'}`}>
                        {med.adherence_rate}%
                      </p>
                      <p className="text-xs text-gray-400">{t('التزام')}</p>
                    </div>
                    <button onClick={e => { e.stopPropagation(); deleteMedication(med.id) }}
                      className="p-1.5 text-red-400 hover:text-red-600 hover:bg-red-50 rounded-lg transition-colors">
                      <Trash2 size={15} />
                    </button>
                    {expandedMed === med.id ? <ChevronUp size={16} className="text-gray-400" /> : <ChevronDown size={16} className="text-gray-400" />}
                  </div>
                </div>

                {expandedMed === med.id && (
                  <div className="border-t border-gray-50 p-4 bg-gray-50/50">
                    <div className="grid grid-cols-2 md:grid-cols-3 gap-3 text-sm mb-3">
                      {med.form && <div><span className="text-gray-500">{t('الشكل:')} </span><span className="font-medium">{med.form}</span></div>}
                      {med.start_date && <div><span className="text-gray-500">{t('البدء:')} </span><span className="font-medium">{med.start_date}</span></div>}
                      {med.end_date && <div><span className="text-gray-500">{t('الانتهاء:')} </span><span className="font-medium">{med.end_date}</span></div>}
                      {med.instructions && <div className="col-span-2"><span className="text-gray-500">{t('التعليمات:')} </span><span>{med.instructions}</span></div>}
                    </div>
                    {med.schedules?.length > 0 && (
                      <div className="flex flex-wrap gap-2 mb-3">
                        {med.schedules.map((s, i) => (
                          <span key={i} className="text-xs bg-blue-50 text-blue-700 px-2 py-1 rounded-full flex items-center gap-1">
                            <Clock size={10} /> {s.time_of_day?.slice(0, 5)}
                          </span>
                        ))}
                      </div>
                    )}
                    <div className="flex flex-wrap gap-2 mt-2">
                      <button onClick={() => logMedication(med.id, 'taken')}
                        className="flex items-center gap-1 bg-green-50 text-green-700 border border-green-200 hover:bg-green-100 px-3 py-1.5 rounded-lg text-xs font-medium">
                        <Check size={13}/> {t('تناولتها')}
                      </button>
                      <button onClick={() => logMedication(med.id, 'missed')}
                        className="flex items-center gap-1 bg-red-50 text-red-700 border border-red-200 hover:bg-red-100 px-3 py-1.5 rounded-lg text-xs font-medium">
                        <X size={13}/> {t('لم أتناولها')}
                      </button>
                      <button onClick={() => logMedication(med.id, 'skipped')}
                        className="flex items-center gap-1 bg-gray-50 text-gray-700 border border-gray-200 hover:bg-gray-100 px-3 py-1.5 rounded-lg text-xs font-medium">
                        {t('تخطيتها')}
                      </button>
                      {med.reminder_enabled && (
                        <AddToCalendarButton medicationId={med.id} medicationName={med.name}
                          onError={text => setMsg({ type: 'error', text })} />
                      )}
                      {med.in_medical_record === false && (
                        <Button type="button" size="sm" variant="outline"
                          onClick={() => addExistingToRecord(med)}>
                          {t('أضفه للملف الطبي')}
                        </Button>
                      )}
                      <Button type="button" size="sm" variant="outline"
                        onClick={() => setReminderEdit(reminderEdit?.id === med.id ? null : {
                          id: med.id, enabled: Boolean(med.reminder_enabled),
                          times: med.schedule_times?.length ? med.schedule_times : ['08:00'],
                          days: med.reminder_days || [],
                        })}>
                        {t('تعديل مواعيد التذكير')}
                      </Button>
                    </div>
                    {med.reminder_enabled && (
                      <p className="text-xs text-gray-500 mt-2">
                        {t('ملف التقويم فيه حدثان منفصلان لكل موعد (قبل 30 دقيقة وعند الموعد) ويعمل بلا إنترنت بعد إضافته لتقويم الهاتف، وهو تنبيه تقويم لا ضبط منبه أصلي. إذا عدّلت المواعيد احذف أحداث التقويم القديمة وأضف الملف من جديد.')}
                      </p>
                    )}
                    {reminderEdit?.id === med.id && (
                      <div className="mt-3 space-y-3 rounded-lg border border-blue-100 bg-white p-3">
                        <label className="flex items-center gap-2 text-sm font-semibold cursor-pointer">
                          <input type="checkbox" checked={reminderEdit.enabled}
                            onChange={e => setReminderEdit(r => ({ ...r, enabled: e.target.checked }))}
                            className="w-4 h-4 rounded text-blue-600" />
                          {t('تذكيرني بمواعيد الجرعات')}
                        </label>
                        {reminderEdit.enabled && (
                          <>
                            <div className="flex flex-wrap gap-2">
                              {reminderEdit.times.map((time, i) => (
                                <span key={i} className="flex items-center gap-1">
                                  <input type="time" value={time} aria-label={t('موعد الجرعة')}
                                    onChange={e => setReminderEdit(r => ({ ...r, times: r.times.map((v, j) => j === i ? e.target.value : v) }))}
                                    className="border border-gray-200 rounded-lg px-2 py-1.5 text-sm" />
                                  {i > 0 && (
                                    <button type="button" aria-label={t('حذف الموعد')}
                                      onClick={() => setReminderEdit(r => ({ ...r, times: r.times.filter((_, j) => j !== i) }))}
                                      className="text-red-400 hover:text-red-600"><X size={14} /></button>
                                  )}
                                </span>
                              ))}
                              <button type="button"
                                onClick={() => setReminderEdit(r => ({ ...r, times: [...r.times, '20:00'] }))}
                                className="text-blue-600 text-xs border border-blue-200 px-2 py-1 rounded-lg">
                                {t('إضافة وقت')}
                              </button>
                            </div>
                            <ReminderDaysPicker value={reminderEdit.days}
                              onChange={days => setReminderEdit(r => ({ ...r, days }))} />
                          </>
                        )}
                        <div className="flex gap-2">
                          <Button type="button" size="sm" onClick={() => saveReminderEdit(med)}
                            className="bg-blue-600 hover:bg-blue-700">{t('حفظ التذكير')}</Button>
                          <Button type="button" size="sm" variant="outline"
                            onClick={() => setReminderEdit(null)}>{t('إلغاء')}</Button>
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  )
}
