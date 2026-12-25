import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useLanguage } from '../contexts/LanguageContext'
import { browserTimezone } from './MedicationReminderControls'
import {
  Bell, CalendarPlus, FileText, FlaskConical, HeartPulse, MessageCircleQuestion, Pill,
} from 'lucide-react'

// لوحة المساعد الشخصي: ملخص من بيانات المستخدم نفسه + أفعال بتأكيد صريح
// قبل أي تغيير (حجز موعد، تذكير دواء) + تلخيص تحاليل وأسئلة للطبيب عبر الشات.
export default function PersonalAssistantPanel({ onAsk }) {
  const { t, lang } = useLanguage()
  const token = localStorage.getItem('token')
  const [summary, setSummary] = useState(null)
  const [action, setAction] = useState(null) // 'book' | 'med'
  const [message, setMessage] = useState('')
  const [doctors, setDoctors] = useState([])
  const [doctorId, setDoctorId] = useState('')
  const [slots, setSlots] = useState([])
  const [slot, setSlot] = useState('')
  const [med, setMed] = useState({ name: '', dosage: '', frequency: 'مرة يوميًا', time: '08:00' })
  const [busy, setBusy] = useState(false)
  const actionRef = useRef(null)
  // أي زر ينزل لمفعول ضغطته: نموذج الحجز/التذكير يظهر وينزل إليه.
  const scrollToAction = () => requestAnimationFrame(() =>
    actionRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' }))

  const headers = { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' }

  useEffect(() => {
    if (!token) return
    fetch('/api/ai/personal-summary', { headers })
      .then(r => (r.ok ? r.json() : null))
      .then(d => setSummary(d?.summary || null))
      .catch(() => {})
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  if (!token) {
    return (
      <div className="mb-8 rounded-2xl border border-blue-100 bg-white p-5 text-center shadow-sm">
        <HeartPulse className="mx-auto h-8 w-8 text-blue-600" />
        <h2 className="mt-2 text-lg font-bold text-gray-900">{t('مساعدك الطبي الشخصي')}</h2>
        <p className="mt-1 text-sm text-gray-600">
          {t('سجّل دخولك ليقرأ المساعد ملفك الطبي وأدويتك ومواعيدك، ويحجز لك ويذكّرك بأدويتك ويضيف تقاريرك لملفك بعد تأكيدك.')}
        </p>
        <Link to="/login" className="mt-4 inline-block rounded-xl bg-blue-600 px-5 py-2.5 text-sm font-bold text-white hover:bg-blue-700">
          {t('تسجيل الدخول')}
        </Link>
      </div>
    )
  }

  const openBooking = async () => {
    setAction('book'); setMessage(''); scrollToAction()
    // أداة بحث المساعد الحقيقية: القابلون للحجز فقط (معتمد + جدول + رسوم)
    const res = await fetch('/api/ai/booking/search', {
      method: 'POST', headers, body: JSON.stringify({}),
    })
    const data = res.ok ? await res.json() : { doctors: [] }
    setDoctors((data.doctors || []).filter(d => d.bookable))
  }

  const pickDoctor = async (id) => {
    setDoctorId(id); setSlot(''); setSlots([])
    if (!id) return
    const res = await fetch(`/api/ai/booking/doctors/${id}/availability?days=14`)
    const data = res.ok ? await res.json() : { slots: [] }
    setSlots((data.slots || []).filter(s => s.available).slice(0, 20))
  }

  const confirmBooking = async () => {
    const doctor = doctors.find(d => String(d.id) === String(doctorId))
    if (!doctor || !slot) return
    if (!window.confirm(t('تأكيد حجز موعد مع د. {name} في {date}؟', { name: `${doctor.first_name} ${doctor.last_name}`, date: new Date(slot).toLocaleString(document.documentElement.lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn') }))) return
    setBusy(true)
    try {
      const res = await fetch('/api/ai/booking/appointments', {
        method: 'POST', headers,
        body: JSON.stringify({ doctor_id: doctor.id, appointment_date: slot, appointment_type: 'in_person', confirmed: true, reason: 'حجز عبر المساعد الشخصي' }),
      })
      const data = await res.json().catch(() => ({}))
      setMessage(res.ok ? (data.message || t('تم حجز الموعد — ستجده في صفحة مواعيدي بانتظار تأكيد الطبيب')) : (data.error || data.message || t('تعذر الحجز')))
      if (res.ok) setAction(null)
    } finally { setBusy(false) }
  }

  const confirmMedication = async () => {
    if (!med.name.trim() || !med.dosage.trim()) { setMessage(t('اكتب اسم الدواء والجرعة')); return }
    if (!window.confirm(t('تأكيد إضافة {name} ({dosage}، {frequency}) مع تذكير يومي الساعة {time}؟', { name: med.name, dosage: med.dosage, frequency: t(med.frequency), time: med.time }))) return
    setBusy(true)
    try {
      const res = await fetch('/api/medications', {
        method: 'POST', headers,
        body: JSON.stringify({
          name: med.name.trim(), dosage: med.dosage.trim(), frequency: med.frequency,
          start_date: new Date().toISOString().slice(0, 10),
          schedule_times: [med.time], source: 'ai_assistant', timezone: browserTimezone(),
        }),
      })
      const data = await res.json().catch(() => ({}))
      setMessage(res.ok ? t('تمت إضافة الدواء وضبط التذكير اليومي') : (data.error || t('تعذرت الإضافة')))
      if (res.ok) setAction(null)
    } finally { setBusy(false) }
  }

  const next = summary?.upcoming_appointments?.[0]

  return (
    <div className="mb-8 rounded-2xl border border-blue-100 bg-white p-5 shadow-sm">
      <h2 className="flex items-center gap-2 text-lg font-black text-gray-900">
        <HeartPulse className="h-6 w-6 text-blue-600" /> {t('مساعدك الطبي الشخصي')}
      </h2>
      {summary ? (
        <div className="mt-3 grid gap-3 text-sm text-gray-700 sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-xl bg-blue-50 p-3">
            <p className="font-bold text-blue-900">{t('موعدك القادم')}</p>
            <p className="mt-1">{next ? `${next.doctor_name} — ${new Date(next.appointment_date).toLocaleString(document.documentElement.lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn')}` : t('لا مواعيد قادمة')}</p>
          </div>
          <div className="rounded-xl bg-emerald-50 p-3">
            <p className="font-bold text-emerald-900">{t('أدويتك الحالية')}</p>
            <p className="mt-1">{summary.medications?.length ? summary.medications.map(m => m.name).join(lang === 'en' ? ', ' : '، ') : t('لا أدوية مسجلة')}</p>
          </div>
          <div className="rounded-xl bg-amber-50 p-3">
            <p className="font-bold text-amber-900">{t('حالاتك وحساسيتك')}</p>
            <p className="mt-1">
              {[...(summary.chronic_diseases || []), ...(summary.allergies || []).map(a => t('حساسية: {allergen}', { allergen: a }))].join(lang === 'en' ? ', ' : '، ') || t('لا شيء مسجل')}
            </p>
          </div>
          <div className="rounded-xl bg-purple-50 p-3">
            <p className="font-bold text-purple-900">{t('أحدث تحاليلك')}</p>
            <p className="mt-1">{summary.latest_lab_tests?.length ? summary.latest_lab_tests.map(test => test.test_name).join(lang === 'en' ? ', ' : '، ') : t('لا تحاليل مسجلة')}</p>
          </div>
        </div>
      ) : (
        <p className="mt-2 text-sm text-gray-500">{t('المساعد يقرأ ملفك الطبي وأدويتك ومواعيدك قبل كل رد.')}</p>
      )}

      <div className="mt-4 flex flex-wrap gap-2">
        <button type="button" onClick={openBooking}
          className="flex items-center gap-2 rounded-xl bg-blue-600 px-4 py-2.5 text-sm font-bold text-white hover:bg-blue-700">
          <CalendarPlus className="h-4 w-4" /> {t('احجز موعدًا')}
        </button>
        <button type="button" onClick={() => { setAction('med'); setMessage(''); scrollToAction() }}
          className="flex items-center gap-2 rounded-xl border border-blue-200 px-4 py-2.5 text-sm font-bold text-blue-700 hover:bg-blue-50">
          <Bell className="h-4 w-4" /> {t('تذكير دواء')}
        </button>
        <button type="button" onClick={() => onAsk('لخص لي أحدث تحاليلي المسجلة في ملفي الطبي بلغة بسيطة، واذكر أي قيمة خارج المعدل الطبيعي إن وُجدت.')}
          className="flex items-center gap-2 rounded-xl border border-blue-200 px-4 py-2.5 text-sm font-bold text-blue-700 hover:bg-blue-50">
          <FlaskConical className="h-4 w-4" /> {t('لخّص تحاليلي')}
        </button>
        <button type="button" onClick={() => onAsk('جهّز لي أسئلة مهمة أسألها لطبيبي في زيارتي القادمة بناءً على ملفي الطبي وأدويتي ومواعيدي.')}
          className="flex items-center gap-2 rounded-xl border border-blue-200 px-4 py-2.5 text-sm font-bold text-blue-700 hover:bg-blue-50">
          <MessageCircleQuestion className="h-4 w-4" /> {t('أسئلة لطبيبي')}
        </button>
        <span className="flex items-center gap-2 rounded-xl bg-gray-50 px-4 py-2.5 text-sm text-gray-600">
          <FileText className="h-4 w-4" /> {t('لإضافة تقرير لملفك: ارفع صورته في تبويب تحليل الصور — سيتحقق المساعد من الاسم ويطلب تأكيدك قبل الحفظ الفعلي.')}
        </span>
      </div>

      {message && <p className="mt-3 text-sm font-bold text-emerald-700">{t(message)}</p>}

      {action === 'book' && (
        <div ref={actionRef} className="mt-4 scroll-mt-24 space-y-3 rounded-xl bg-gray-50 p-4">
          <p className="text-sm font-bold text-gray-800">{t('حجز موعد — لن يتم أي حجز إلا بعد تأكيدك الصريح')}</p>
          {doctors.length === 0 ? (
            <p className="text-sm text-gray-600">
              {t('لا يوجد طبيب قابل للحجز الإلكتروني حاليًا — تصفح')} <Link to="/doctors" className="font-bold text-blue-700 hover:underline">{t('صفحة الأطباء')}</Link> {t('للتواصل مع العيادات.')}
            </p>
          ) : (
            <>
              <select value={doctorId} onChange={e => pickDoctor(e.target.value)}
                className="w-full rounded-xl border border-gray-200 px-3 py-2.5 text-sm">
                <option value="">{t('اختر الطبيب')}</option>
                {doctors.map(d => (
                  <option key={d.id} value={d.id}>{t('د. {name} — {specialization}', { name: `${d.first_name} ${d.last_name}`, specialization: t(d.specialization) })}</option>
                ))}
              </select>
              {doctorId && (
                slots.length ? (
                  <div className="flex flex-wrap gap-2">
                    {slots.map(s => (
                      <button key={s.datetime} type="button" onClick={() => setSlot(s.datetime)}
                        className={`rounded-lg border px-3 py-2 text-xs font-bold ${slot === s.datetime ? 'border-blue-600 bg-blue-600 text-white' : 'border-gray-200 bg-white text-gray-700 hover:border-blue-300'}`}>
                        {new Date(s.datetime).toLocaleString(document.documentElement.lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn', { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}
                      </button>
                    ))}
                  </div>
                ) : <p className="text-sm text-gray-500">{t('لا أوقات متاحة لهذا الطبيب خلال أسبوعين.')}</p>
              )}
              <button type="button" onClick={confirmBooking} disabled={!slot || busy}
                className="rounded-xl bg-blue-600 px-5 py-2.5 text-sm font-bold text-white hover:bg-blue-700 disabled:opacity-50">
                {t('تأكيد الحجز')}
              </button>
            </>
          )}
        </div>
      )}

      {action === 'med' && (
        <div ref={actionRef} className="mt-4 scroll-mt-24 space-y-3 rounded-xl bg-gray-50 p-4">
          <p className="flex items-center gap-2 text-sm font-bold text-gray-800">
            <Pill className="h-4 w-4" /> {t('تذكير دواء — لن يُضاف شيء إلا بعد تأكيدك الصريح')}
          </p>
          <div className="grid gap-3 sm:grid-cols-2">
            <input value={med.name} onChange={e => setMed(m => ({ ...m, name: e.target.value }))}
              placeholder={t('اسم الدواء')} className="rounded-xl border border-gray-200 px-3 py-2.5 text-sm" />
            <input value={med.dosage} onChange={e => setMed(m => ({ ...m, dosage: e.target.value }))}
              placeholder={t('الجرعة (مثال: قرص 500 مجم)')} className="rounded-xl border border-gray-200 px-3 py-2.5 text-sm" />
            <select value={med.frequency} onChange={e => setMed(m => ({ ...m, frequency: e.target.value }))}
              className="rounded-xl border border-gray-200 px-3 py-2.5 text-sm">
              {['مرة يوميًا', 'مرتين يوميًا', '3 مرات يوميًا', 'عند الحاجة'].map(f => <option key={f} value={f}>{t(f)}</option>)}
            </select>
            <input type="time" value={med.time} onChange={e => setMed(m => ({ ...m, time: e.target.value }))}
              className="rounded-xl border border-gray-200 px-3 py-2.5 text-sm" aria-label={t('وقت التذكير')} />
          </div>
          <button type="button" onClick={confirmMedication} disabled={busy}
            className="rounded-xl bg-blue-600 px-5 py-2.5 text-sm font-bold text-white hover:bg-blue-700 disabled:opacity-50">
            {t('تأكيد الإضافة والتذكير')}
          </button>
        </div>
      )}
    </div>
  )
}
