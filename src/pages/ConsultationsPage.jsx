import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { Video, MessageCircle, Upload, Send, FileText, Stethoscope, AlertTriangle, Search, CheckCircle2, XCircle, Trash2 } from 'lucide-react'
import { useAuth } from '../contexts/AuthContext'
import { useLanguage } from '../contexts/LanguageContext'
import { ReviewForm, useReviewedIds } from '../components/ProviderReviews'

const API = '/api/consultations'
const authHeaders = () => ({ Authorization: `Bearer ${localStorage.getItem('token')}` })

const STATUS_LABELS = { requested: 'بانتظار التأكيد', accepted: 'مؤكدة', declined: 'معتذر عنها', completed: 'مكتملة', cancelled: 'ملغاة' }

function ConsultationCard({ item, onDelete }) {
  const { t } = useLanguage()
  const deletable = ['cancelled', 'completed', 'declined'].includes(item.status)
  return (
    <article className="relative rounded-2xl border p-5 shadow-sm transition hover:-translate-y-0.5 hover:shadow-md"
      style={{ background: 'var(--surface)', borderColor: 'var(--border)', color: 'var(--text)' }}>
      <Link to={`/consultations/${item.id}`} className="block">
        <div className="flex items-start justify-between gap-3 pe-10">
          <div><p className="font-bold">{t('استشارة #{id}', { id: item.id })}</p><p className="mt-1 text-sm" style={{ color: 'var(--text-muted)' }}>{item.scheduled_at ? new Date(item.scheduled_at).toLocaleString(document.documentElement.lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn') : t('موعد غير محدد')}</p></div>
          <span className="rounded-full px-3 py-1 text-xs font-semibold" style={{ background: 'var(--info-surface, var(--surface-2))', color: 'var(--brand)' }}>{t(STATUS_LABELS[item.status] || item.status)}</span>
        </div>
        <div className="mt-4 flex flex-wrap gap-2 text-sm" style={{ color: 'var(--text-muted)' }}><span className="inline-flex items-center gap-1"><Video size={16}/> {t('فيديو')}</span><span className="inline-flex items-center gap-1"><MessageCircle size={16}/> {t('{count} رسالة', { count: item.messages?.length || 0 })}</span><span className="inline-flex items-center gap-1"><FileText size={16}/> {t('{count} ملف', { count: item.attachments?.length || 0 })}</span></div>
      </Link>
      {deletable && (
        <button type="button" onClick={() => onDelete(item)} aria-label={t('حذف الاستشارة')} title={t('حذف الاستشارة')}
          className="absolute end-3 top-3 flex h-10 w-10 items-center justify-center rounded-xl border transition active:scale-95"
          style={{ borderColor: 'var(--border)', color: 'var(--danger, #dc2626)', background: 'var(--surface)' }}>
          <Trash2 size={18} />
        </button>
      )}
    </article>
  )
}

export default function ConsultationsPage() {
  const { t } = useLanguage()
  const { id } = useParams()
  const [searchParams] = useSearchParams()
  const { user } = useAuth()
  const navigate = useNavigate()
  const [items, setItems] = useState([])
  const [current, setCurrent] = useState(null)
  const [doctorId, setDoctorId] = useState('')
  const [doctorQuery, setDoctorQuery] = useState('')
  const [doctorResults, setDoctorResults] = useState([])
  const [selectedDoctor, setSelectedDoctor] = useState(null)
  const [prefillType, setPrefillType] = useState('')
  const [scheduledAt, setScheduledAt] = useState('')
  const [body, setBody] = useState('')
  const [file, setFile] = useState(null)
  const [clinical, setClinical] = useState({ diagnosis: '', treatment_plan: '', prescription: '', referral_type: '', referral_note: '', emergency_requested: false })
  const [message, setMessage] = useState('')
  const [loading, setLoading] = useState(true)
  const reviewedConsultations = useReviewedIds('consultation')

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const response = await fetch(id ? `${API}/${id}` : API, { headers: authHeaders() })
      const data = await response.json()
      if (!response.ok) throw new Error(data.message || 'تعذر تحميل الاستشارات')
      if (id) setCurrent(data.consultation)
      else setItems(data.consultations || [])
    } catch (error) { setMessage(error.message) } finally { setLoading(false) }
  }, [id])
  useEffect(() => { load() }, [load])

  // تعبئة مسبقة من رابط ملف الطبيب: /consultations?doctor_id=<user_id>&type=mental
  useEffect(() => {
    const prefillId = searchParams.get('doctor_id')
    if (!prefillId) return
    setPrefillType(searchParams.get('type') || '')
    fetch(`/api/doctors/${prefillId}`)
      .then(r => r.ok ? r.json() : null)
      .then(data => {
        if (data?.doctor?.user_id) {
          setSelectedDoctor(data.doctor)
          setDoctorId(String(data.doctor.user_id))
        }
      })
      .catch(() => {})
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const searchDoctors = async (query) => {
    setDoctorQuery(query)
    if (query.trim().length < 2) { setDoctorResults([]); return }
    try {
      const response = await fetch(`/api/doctors?search=${encodeURIComponent(query)}&per_page=10`)
      const data = await response.json()
      setDoctorResults(data.doctors || [])
    } catch { setDoctorResults([]) }
  }

  const pickDoctor = (doctor) => {
    if (!doctor.user_id) { setMessage('لا يمكن طلب استشارة عن بعد لهذا الطبيب'); return }
    setSelectedDoctor(doctor)
    setDoctorId(String(doctor.user_id))
    setDoctorResults([])
    setDoctorQuery('')
  }

  const create = async (event) => {
    event.preventDefault(); setMessage('')
    const response = await fetch(API, { method: 'POST', headers: { ...authHeaders(), 'Content-Type': 'application/json' }, body: JSON.stringify({ doctor_id: Number(doctorId), scheduled_at: scheduledAt }) })
    const data = await response.json(); setMessage(data.message || data.error || 'تم')
    if (response.ok) { setDoctorId(''); setSelectedDoctor(null); setDoctorQuery(''); setDoctorResults([]); setScheduledAt(''); load() }
  }

  const reviewConsultation = async (action) => {
    const response = await fetch(`${API}/${id}/${action}`, { method: 'PATCH', headers: authHeaders() })
    const data = await response.json(); setMessage(data.message || 'تم')
    if (response.ok) setCurrent(data.consultation)
  }

  // قواعد جلسة الفيديو (مرحلة 3): الدخول عبر الخادم فقط — لا جلسة
  // إلا مقبولة وفي وقتها، وإعادة الدخول بنفس الرابط بعد انقطاع.

  const deleteConsultation = async (item = current) => {
    if (!item) return
    if (!window.confirm(t('حذف هذه الاستشارة من قائمتك؟ لن تظهر لك بعد الحذف.'))) return
    try {
      const response = await fetch(`${API}/${item.id}`, { method: 'DELETE', headers: authHeaders() })
      const data = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(data.message || 'تعذر حذف الاستشارة')
      setItems((prev) => prev.filter((row) => row.id !== item.id))
      setMessage(data.message || 'تم حذف الاستشارة من قائمتك')
      if (id) navigate('/consultations')
    } catch (error) { setMessage(error.message || 'تعذر حذف الاستشارة') }
  }

  const joinVideo = async () => {
    const response = await fetch(`${API}/${id}/join`, { method: 'POST', headers: authHeaders() })
    const data = await response.json()
    if (response.ok && data.meeting_url) { setMessage(data.message || ''); window.open(data.meeting_url, '_blank', 'noopener,noreferrer') }
    else setMessage(data.message || 'الجلسة غير متاحة الآن')
  }

  const cancelConsultation = async () => {
    const response = await fetch(`${API}/${id}/cancel`, { method: 'POST', headers: { ...authHeaders(), 'Content-Type': 'application/json' }, body: JSON.stringify({}) })
    const data = await response.json(); setMessage(data.message || 'تم إلغاء الاستشارة')
    if (response.ok) setCurrent(data.consultation)
  }

  const sendMessage = async (event) => {
    event.preventDefault()
    const response = await fetch(`${API}/${id}/messages`, { method: 'POST', headers: { ...authHeaders(), 'Content-Type': 'application/json' }, body: JSON.stringify({ body }) })
    const data = await response.json(); setMessage(data.message || 'تم إرسال الرسالة')
    if (response.ok) { setBody(''); load() }
  }

  const upload = async (event) => {
    event.preventDefault(); if (!file) return
    const form = new FormData(); form.append('file', file); form.append('kind', 'medical_report')
    const response = await fetch(`${API}/${id}/attachments`, { method: 'POST', headers: authHeaders(), body: form })
    const data = await response.json(); setMessage(data.message || 'تم رفع الملف')
    if (response.ok) { setFile(null); load() }
  }

  const complete = async (event) => {
    event.preventDefault()
    const response = await fetch(`${API}/${id}/complete`, { method: 'POST', headers: { ...authHeaders(), 'Content-Type': 'application/json' }, body: JSON.stringify({ ...clinical, prescription: clinical.prescription ? { text: clinical.prescription } : {} }) })
    const data = await response.json(); setMessage(data.message || 'تم حفظ النتيجة')
    if (response.ok) setCurrent(data.consultation)
  }

  if (loading) return <div className="mx-auto max-w-5xl p-8 text-center">{t('جارٍ تحميل الاستشارات...')}</div>
  if (id && !current) return <div className="mx-auto max-w-5xl space-y-5 p-4 sm:p-8"><Link to="/consultations" className="text-sm font-semibold text-blue-600">{t('← العودة للاستشارات')}</Link><div className="rounded-2xl border bg-white p-8 text-center dark:border-slate-700 dark:bg-slate-900"><p className="text-lg font-bold text-slate-900 dark:text-white">{t('الاستشارة غير موجودة أو تعذّر تحميلها')}</p>{message && <p className="mt-2 text-slate-500">{t(message)}</p>}</div></div>
  if (!id) return <div className="mx-auto max-w-6xl space-y-6 p-4 sm:p-8"><header><p className="text-sm font-semibold text-cyan-600">{t('الرعاية عن بُعد')}</p><h1 className="mt-2 text-3xl font-black text-slate-900 dark:text-white">{t('الاستشارات المرئية')}</h1><p className="mt-2 text-slate-500">{t('فيديو آمن، شات، تقارير، وتحويلات موثقة بين المريض والطبيب.')}</p></header>{user?.user_type === 'patient' && <form onSubmit={create} className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-700 dark:bg-slate-900"><h2 className="mb-4 font-bold">{t('طلب استشارة جديدة')}</h2>{prefillType === 'mental' && <p className="mb-4 rounded-xl bg-violet-50 p-3 text-sm text-violet-800 dark:bg-violet-950 dark:text-violet-100">{t('استشارة نفسية عن بُعد — اختر الطبيب النفسي والموعد المناسب.')}</p>}<div className="relative"><div className="flex items-center gap-2 rounded-xl border p-3 dark:bg-slate-800"><Search size={18} className="shrink-0 text-slate-400" /><input value={selectedDoctor ? t('د. {first_name} {last_name} — {specialization}', { first_name: selectedDoctor.first_name, last_name: selectedDoctor.last_name, specialization: selectedDoctor.specialization || '' }) : doctorQuery} onChange={e => { setSelectedDoctor(null); setDoctorId(''); searchDoctors(e.target.value) }} placeholder={t('ابحث عن الطبيب بالاسم أو التخصص...')} className="min-w-0 flex-1 bg-transparent outline-none" /></div>{doctorResults.length > 0 && <div className="absolute z-10 mt-1 max-h-64 w-full overflow-auto rounded-xl border bg-white shadow-lg dark:border-slate-700 dark:bg-slate-900">{doctorResults.map(d => <button type="button" key={d.id} onClick={() => pickDoctor(d)} className="block w-full px-4 py-3 text-right hover:bg-slate-50 dark:hover:bg-slate-800"><p className="font-bold">{t('د. {first_name} {last_name}', { first_name: d.first_name, last_name: d.last_name })}</p><p className="text-sm text-slate-500">{d.specialization}{d.clinic_name ? ` — ${d.clinic_name}` : ''}</p></button>)}</div>}</div><div className="mt-3 grid gap-3 sm:grid-cols-2"><input required type="datetime-local" value={scheduledAt} onChange={e => setScheduledAt(e.target.value)} className="rounded-xl border p-3 dark:bg-slate-800" /><p className="flex items-center rounded-xl bg-slate-50 px-3 text-sm text-slate-500 dark:bg-slate-800">{selectedDoctor ? t('الطبيب المختار: د. {first_name} {last_name}', { first_name: selectedDoctor.first_name, last_name: selectedDoctor.last_name }) : t('اختر طبيباً من البحث أعلاه')}</p></div><button disabled={!doctorId} className="mt-4 rounded-xl bg-blue-600 px-5 py-3 font-bold text-white disabled:opacity-50">{t('طلب الاستشارة')}</button></form>} {message && <p className="rounded-xl bg-amber-50 p-3 text-amber-800">{t(message)}</p>}{items.length === 0 ? <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-8 text-center dark:border-slate-700 dark:bg-slate-900"><p className="text-lg font-bold text-slate-900 dark:text-white">{t('لا توجد استشارات بعد')}</p><p className="mt-2 text-slate-500">{t('لم يتم طلب أي استشارة عن بُعد حتى الآن.')}</p>{user?.user_type === 'patient' ? <p className="mt-4 text-slate-500">{t('اطلب استشارتك الأولى من')} <Link to="/doctors" className="font-semibold text-blue-600">{t('صفحة الأطباء')}</Link> {t('أو من النموذج أعلاه.')}</p> : <p className="mt-4 text-slate-500">{t('الاستشارات تُطلب من حساب المريض؛ سجّل دخولك كمريض لطلب استشارة جديدة.')}</p>}</div> : <div className="grid gap-4 md:grid-cols-2">{items.map(item => <ConsultationCard item={item} key={item.id}/>)}</div>}</div>

  return <div className="mx-auto max-w-5xl space-y-5 p-4 sm:p-8"><Link to="/consultations" className="text-sm font-semibold text-blue-600">{t('← العودة للاستشارات')}</Link><header><h1 className="mt-3 text-3xl font-black text-slate-900 dark:text-white">{t('استشارة #{id}', { id: current?.id })}</h1><p className="text-slate-500">{t('الحالة:')} {t(STATUS_LABELS[current?.status] || current?.status)}</p></header>{message && <p className="rounded-xl bg-blue-50 p-3 text-blue-800 dark:bg-blue-950 dark:text-blue-100">{t(message)}</p>}<div className="grid gap-4 md:grid-cols-3"><div className="rounded-2xl border bg-white p-4 dark:border-slate-700 dark:bg-slate-900"><button type="button" onClick={joinVideo} disabled={!current?.join_available} className="flex w-full items-center justify-center gap-2 rounded-xl bg-blue-600 p-3 font-bold text-white disabled:cursor-not-allowed disabled:opacity-50"><Video/> {t('دخول غرفة الفيديو')}</button><p className="mt-2 text-center text-xs text-slate-500">{current?.join_available ? t('الجلسة مفتوحة الآن — إن انقطع الاتصال ارجع لنفس الزر داخل وقت الجلسة.') : current?.status === 'accepted' ? t('يفتح رابط الجلسة قبل الموعد بـ15 دقيقة ويغلق بعد مدتها.') : t('لا جلسة إلا بعد تأكيد الطبيب وفي وقت الموعد.')}</p>{['cancelled', 'completed', 'declined'].includes(current?.status) && <button type="button" onClick={() => deleteConsultation(current)} className="mt-2 flex w-full items-center justify-center gap-2 rounded-xl border p-2.5 text-sm font-bold" style={{ borderColor: 'var(--border)', color: 'var(--danger, #dc2626)' }}><Trash2 size={16}/> {t('حذف الاستشارة')}</button>}{['requested', 'accepted'].includes(current?.status) && <button type="button" onClick={cancelConsultation} className="mt-2 w-full rounded-xl bg-red-50 p-2.5 text-sm font-bold text-red-700 dark:bg-red-950 dark:text-red-200">{t('إلغاء الاستشارة')}</button>}</div><div className="rounded-2xl border bg-white p-4 dark:border-slate-700 dark:bg-slate-900"><p className="text-sm text-slate-500">{t('التشخيص')}</p><p className="mt-2 font-semibold">{current?.diagnosis || t('بانتظار الطبيب')}</p></div><div className="rounded-2xl border bg-white p-4 dark:border-slate-700 dark:bg-slate-900"><p className="text-sm text-slate-500">{t('خطة العلاج')}</p><p className="mt-2 font-semibold">{current?.treatment_plan || t('بانتظار الطبيب')}</p></div></div><section className="rounded-2xl border bg-white p-5 shadow-sm dark:border-slate-700 dark:bg-slate-900"><h2 className="mb-4 flex items-center gap-2 font-bold"><MessageCircle/> {t('المحادثة')}</h2><div className="max-h-80 space-y-2 overflow-auto">{(current?.messages || []).map(item => <div key={item.id} className={`rounded-xl p-3 ${item.sender_user_id === user?.id ? 'bg-blue-50 dark:bg-blue-950' : 'bg-slate-50 dark:bg-slate-800'}`}><p>{item.body}</p><small className="text-slate-400">{new Date(item.created_at).toLocaleString(document.documentElement.lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn')}</small></div>)}</div><form onSubmit={sendMessage} className="mt-4 flex gap-2"><input required value={body} onChange={e => setBody(e.target.value)} placeholder={t('اكتب رسالة للطبيب...')} className="min-w-0 flex-1 rounded-xl border p-3 dark:bg-slate-800"/><button className="rounded-xl bg-blue-600 px-4 text-white"><Send/></button></form></section><section className="rounded-2xl border bg-white p-5 shadow-sm dark:border-slate-700 dark:bg-slate-900"><h2 className="mb-4 flex items-center gap-2 font-bold"><Upload/> {t('التقارير والتحاليل والعلاجات')}</h2><div className="space-y-2">{(current?.attachments || []).map(item => <a key={item.id} className="block rounded-lg bg-slate-50 p-3 text-blue-700 dark:bg-slate-800 dark:text-blue-200" href={item.file_path} target="_blank" rel="noreferrer">{item.file_name}</a>)}</div><form onSubmit={upload} className="mt-4 flex flex-wrap items-center gap-3"><input required type="file" accept=".pdf,.png,.jpg,.jpeg,.webp,.dcm" onChange={e => setFile(e.target.files?.[0] || null)}/><button className="rounded-xl bg-cyan-600 px-4 py-2 font-bold text-white">{t('رفع الملف')}</button></form></section>{user?.user_type === 'doctor' && current?.status === 'requested' && <div className="rounded-2xl border border-amber-200 bg-amber-50 p-5 dark:border-amber-900 dark:bg-amber-950/30"><h2 className="mb-2 flex items-center gap-2 font-bold"><CheckCircle2 /> {t('طلب استشارة جديد بانتظار تأكيدك')}</h2><p className="text-sm text-slate-600 dark:text-slate-300">{t('أكّد الموعد ليظهر للمريض مع رابط غرفة الفيديو، أو اعتذر عنه.')}</p><div className="mt-4 flex gap-3"><button onClick={() => reviewConsultation('accept')} className="rounded-xl bg-emerald-600 px-5 py-2.5 font-bold text-white">{t('تأكيد الموعد')}</button><button onClick={() => reviewConsultation('decline')} className="rounded-xl bg-red-600 px-5 py-2.5 font-bold text-white">{t('الاعتذار عنه')}</button></div></div>}{user?.user_type === 'doctor' && <form onSubmit={complete} className="rounded-2xl border border-emerald-200 bg-emerald-50 p-5 dark:border-emerald-900 dark:bg-emerald-950/30"><h2 className="mb-4 flex items-center gap-2 font-bold"><Stethoscope/> {t('توثيق نتيجة الطبيب')}</h2><div className="grid gap-3 sm:grid-cols-2"><textarea required placeholder={t('التشخيص')} value={clinical.diagnosis} onChange={e => setClinical({ ...clinical, diagnosis: e.target.value })} className="rounded-xl border p-3"/><textarea required placeholder={t('خطة العلاج')} value={clinical.treatment_plan} onChange={e => setClinical({ ...clinical, treatment_plan: e.target.value })} className="rounded-xl border p-3"/><textarea placeholder={t('الروشتة والأدوية')} value={clinical.prescription} onChange={e => setClinical({ ...clinical, prescription: e.target.value })} className="rounded-xl border p-3"/><input placeholder={t('نوع التحويل (فحص/علاج/طوارئ)')} value={clinical.referral_type} onChange={e => setClinical({ ...clinical, referral_type: e.target.value })} className="rounded-xl border p-3"/></div><label className="mt-3 flex items-center gap-2"><input type="checkbox" checked={clinical.emergency_requested} onChange={e => setClinical({ ...clinical, emergency_requested: e.target.checked })}/><AlertTriangle size={18}/> {t('طلب طوارئ للحالة')}</label><button className="mt-4 rounded-xl bg-emerald-600 px-5 py-3 font-bold text-white">{t('حفظ التشخيص والروشتة')}</button></form>}{user?.user_type === 'patient' && current?.status === 'completed' && reviewedConsultations && !reviewedConsultations.has(current.id) && <ReviewForm entityType="consultation" entityId={current.id} title="قيّم الطبيب" />}{user?.user_type === 'patient' && current?.status === 'completed' && reviewedConsultations?.has(current.id) && <p className="text-sm font-semibold" style={{ color: 'var(--text-muted)' }}>{t('قيّمت هذه الخدمة — شكرًا لك.')}</p>}</div>
}
