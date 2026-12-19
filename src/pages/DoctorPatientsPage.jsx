import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  Activity, AlertTriangle, Beaker, Bot, CalendarDays, ChevronDown, ClipboardList,
  FileHeart, FlaskConical, HeartPulse, Loader2, Pill, Plus, Search, Stethoscope,
  Syringe, UserRound, X, ArrowUpRight, Clock3, ShieldCheck, ScanLine, Printer, Droplets,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { useAuth } from '../contexts/AuthContext'
import { useNavigate } from 'react-router-dom'
import { useLanguage, translateText } from '../contexts/LanguageContext'

const tabs = [
  ['summary', 'ملخص المريض', FileHeart],
  ['problems', 'مشكلات المريض', AlertTriangle],
  ['orders', 'الطلبات', ClipboardList],
  ['sheets', 'السجلات', ClipboardList],
  ['notes', 'الملاحظات السريرية', Stethoscope],
  ['vitals', 'العلامات الحيوية', HeartPulse],
  ['bmi', 'BMI', Activity],
  ['ai', 'مساعد الطبيب', Bot],
]


const formatDate = value => value ? new Date(value).toLocaleDateString(document.documentElement.lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn') : translateText('غير مسجل')
const display = value => value === null || value === undefined || value === '' ? translateText('غير مسجل') : value

function Metric({ label, value, icon: Icon, tone = 'blue' }) {
  const { t } = useLanguage()
  const tones = {
    blue: 'border-blue-100 bg-blue-50 text-blue-700',
    teal: 'border-teal-100 bg-teal-50 text-teal-700',
    amber: 'border-amber-100 bg-amber-50 text-amber-700',
    rose: 'border-rose-100 bg-rose-50 text-rose-700',
  }
  return <div className={`rounded-xl border p-3 ${tones[tone]}`}><div className="flex items-center gap-2 text-xs font-semibold"><Icon className="h-4 w-4" />{t(label)}</div><p className="mt-2 text-lg font-bold text-slate-900">{value}</p></div>
}

function RecordList({ items, empty = 'لا توجد سجلات محفوظة' }) {
  const { t } = useLanguage()
  if (!items?.length) return <p className="rounded-xl bg-slate-50 p-6 text-center text-sm text-slate-500">{t(empty)}</p>
  return <div className="space-y-2">{items.map((item, index) => <div key={item.id || `${item.created_at || item.test_date || index}`} className="rounded-xl border border-slate-100 bg-white p-3"><div className="flex items-start justify-between gap-3"><div><p className="font-semibold text-slate-800">{display(item.diagnosis || item.test_name || item.scan_type || item.name || item.title || t('سجل طبي'))}</p><p className="mt-1 text-xs text-slate-500">{formatDate(item.visit_date || item.test_date || item.scan_date || item.created_at || item.start_date)}</p></div>{item.status && <span className="rounded-full bg-blue-50 px-2 py-1 text-xs text-blue-700">{t(item.status)}</span>}</div>{(item.notes || item.result || item.treatment || item.findings) && <p className="mt-2 whitespace-pre-line text-sm text-slate-600">{item.notes || item.result || item.treatment || item.findings}</p>}</div>)}</div>
}

function PatientHeader({ patient, onClose, onPrint }) {
  const { t } = useLanguage()
  return <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
    <div className="flex items-center justify-between border-b border-slate-200 bg-gradient-to-l from-[#063b70] via-[#087f9b] to-[#12b8c6] px-4 py-2 text-white"><div className="flex items-center gap-2 text-sm"><span className="font-bold">{t('ملف المريض')}</span><span className="text-cyan-100">/</span><span>{t('لوحة الطبيب')}</span></div><div className="flex gap-2"><button className="rounded-lg p-2 hover:bg-white/10" title={t('طباعة التقرير الطبي')} onClick={onPrint}><Printer className="h-4 w-4" /></button><button className="rounded-lg p-2 hover:bg-white/10" title={t('إغلاق الملف')} onClick={onClose}><X className="h-4 w-4" /></button></div></div>
    <div className="grid gap-4 px-5 py-4 lg:grid-cols-[1.4fr_1fr_1fr]">
      <div className="flex items-center gap-3"><span className="rounded-full bg-cyan-50 p-3 text-cyan-700"><UserRound className="h-6 w-6" /></span><div><h2 className="text-xl font-bold text-slate-900">{patient.full_name}</h2><p className="mt-1 text-sm text-slate-500">{patient.medical_number} · {display(patient.phone)}</p></div></div>
      <div className="grid grid-cols-2 gap-3 text-sm"><div><span className="text-slate-400">{t('العمر')}</span><strong className="block text-slate-800">{display(patient.age || patient.date_of_birth ? (patient.age || formatDate(patient.date_of_birth)) : t('غير مسجل'))}</strong></div><div><span className="text-slate-400">{t('النوع')}</span><strong className="block text-slate-800">{display(patient.gender)}</strong></div></div>
      <div className="text-sm"><span className="text-slate-400">{t('آخر فحص')}</span><strong className="mt-1 block text-slate-800">{formatDate(patient.last_exam_date)}</strong><span className="mt-1 flex items-center gap-1 text-xs text-emerald-600"><ShieldCheck className="h-3.5 w-3.5" />{t('وصول الطبيب مصرح')}</span></div>
    </div>
  </div>
}

function DoctorAIPanel({ patient, headers }) {
  const { t } = useLanguage()
  const [symptoms, setSymptoms] = useState('')
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [decision, setDecision] = useState(null)
  const [editing, setEditing] = useState(false)
  const [editedText, setEditedText] = useState('')
  const [deciding, setDeciding] = useState(false)

  const generate = async () => {
    setBusy(true); setError(''); setResult(null); setDecision(null); setEditing(false)
    try {
      const response = await fetch(`/api/ai/doctor/patients/${patient.id}/assistant`, {
        method: 'POST',
        headers: { ...headers, 'Content-Type': 'application/json' },
        body: JSON.stringify({ symptoms: symptoms.trim() }),
      })
      const data = await response.json()
      if (!response.ok || !data.success) throw new Error(data.error || 'تعذر توليد الملخص حالياً')
      setResult(data)
      setEditedText(data.summary || '')
    } catch (err) { setError(err.message) } finally { setBusy(false) }
  }

  const decide = async nextDecision => {
    if (!result?.review_record_id) { setError(t('لا يوجد سجل مراجعة لهذه المخرجات — أعد التوليد')); return }
    setDeciding(true); setError('')
    try {
      const response = await fetch(`/api/ai/doctor/review-records/${result.review_record_id}`, {
        method: 'PATCH',
        headers: { ...headers, 'Content-Type': 'application/json' },
        body: JSON.stringify({
          decision: nextDecision,
          edited_text: nextDecision === 'edited' ? editedText.trim() : undefined,
        }),
      })
      const data = await response.json()
      if (!response.ok || !data.success) throw new Error(data.error || 'تعذر حفظ القرار')
      setDecision(nextDecision); setEditing(false)
    } catch (err) { setError(err.message) } finally { setDeciding(false) }
  }

  return <div className="space-y-4">
    <div className="rounded-xl border border-cyan-100 bg-cyan-50/60 p-4">
      <h3 className="mb-2 flex items-center gap-2 font-bold text-cyan-950"><Bot className="h-5 w-5" />{t('مساعد الطبيب')}</h3>
      <p className="mb-3 text-sm text-cyan-900">{t('يلخص ملف هذا المريض ويقترح تشخيصاً تفريقياً منظماً من الأعراض التي تدخلها. القرار النهائي للطبيب المعالج وحده — المخرجات مسودة مراجعة لا تُعتمد إلا بقبولك أو تعديلك.')}</p>
      <textarea value={symptoms} onChange={e => setSymptoms(e.target.value)} className="min-h-24 w-full rounded-xl border border-slate-200 bg-white p-3 text-sm" placeholder={t('الأعراض أو ملاحظاتك السريرية (اختياري)')} aria-label={t('الأعراض')} maxLength={2000} />
      <Button onClick={generate} disabled={busy} className="mt-3">{busy ? t('جارٍ التوليد...') : t('توليد الملخص والتفريقي')}</Button>
    </div>
    {error && <div role="alert" className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800">{t(error)}</div>}
    {result && <div className="space-y-4 rounded-xl border border-slate-100 bg-slate-50 p-4">
      <div>
        <h4 className="mb-2 font-bold text-slate-800">{t('ملخص الملف')}</h4>
        <p className="whitespace-pre-line rounded-xl bg-white p-4 text-sm leading-7 text-slate-700">{result.summary}</p>
      </div>
      {result.differential?.length > 0 && <div>
        <h4 className="mb-2 font-bold text-slate-800">{t('التشخيص التفريقي المقترح')}</h4>
        <div className="space-y-2">{result.differential.map((item, index) => (
          <div key={`${item.condition}-${index}`} className="rounded-xl bg-white p-4 text-sm">
            <p className="font-bold text-slate-900">{index + 1}. {item.condition}</p>
            {item.supporting && <p className="mt-1 text-slate-600"><strong>{t('يؤيده')}:</strong> {item.supporting}</p>}
            {item.against && <p className="mt-1 text-slate-600"><strong>{t('يعارضه')}:</strong> {item.against}</p>}
            {item.suggested_tests && <p className="mt-1 text-slate-600"><strong>{t('فحوص مقترحة للنظر فيها')}:</strong> {item.suggested_tests}</p>}
          </div>
        ))}</div>
      </div>}
      {result.red_flags?.length > 0 && <div className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800"><strong>{t('علامات خطر')}:</strong><ul className="mt-1 list-inside list-disc">{result.red_flags.map((flag, i) => <li key={i}>{flag}</li>)}</ul></div>}
      {result.missing_info?.length > 0 && <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-800"><strong>{t('معلومات ناقصة')}:</strong><ul className="mt-1 list-inside list-disc">{result.missing_info.map((info, i) => <li key={i}>{info}</li>)}</ul></div>}
      <p className="text-sm font-semibold text-amber-700">{t(result.disclaimer || 'القرار النهائي للطبيب المعالج وحده.')}</p>
      {result.review_warning && <p className="text-sm text-rose-700">{t(result.review_warning)}</p>}
      {decision ? (
        <p className="rounded-xl bg-emerald-50 p-4 text-sm font-semibold text-emerald-800">{t(decision === 'accepted' ? 'حُفظ قرارك: قبول المخرجات' : decision === 'edited' ? 'حُفظ قرارك: تعديل المخرجات بنصك' : 'حُفظ قرارك: رفض المخرجات')}</p>
      ) : editing ? (
        <div className="space-y-3">
          <textarea value={editedText} onChange={e => setEditedText(e.target.value)} className="min-h-32 w-full rounded-xl border border-slate-200 bg-white p-3 text-sm" aria-label={t('النص المعدل')} maxLength={6000} />
          <div className="flex flex-wrap gap-2">
            <Button onClick={() => decide('edited')} disabled={deciding || !editedText.trim()}>{deciding ? t('جارٍ الحفظ...') : t('حفظ التعديل')}</Button>
            <Button variant="outline" onClick={() => setEditing(false)} disabled={deciding}>{t('إلغاء')}</Button>
          </div>
        </div>
      ) : (
        <div className="flex flex-wrap gap-2">
          <Button onClick={() => decide('accepted')} disabled={deciding}>{t('قبول')}</Button>
          <Button variant="outline" onClick={() => setEditing(true)} disabled={deciding}>{t('تعديل')}</Button>
          <Button variant="outline" onClick={() => decide('rejected')} disabled={deciding} className="text-rose-700">{t('رفض')}</Button>
        </div>
      )}
    </div>}
  </div>
}

export default function DoctorPatientsPage() {
  const { t } = useLanguage()
  const { token } = useAuth()
  const navigate = useNavigate()
  const [search, setSearch] = useState('')
  const [examDate, setExamDate] = useState('')
  const [patients, setPatients] = useState([])
  const [selected, setSelected] = useState(null)
  const [record, setRecord] = useState(null)
  const [activeTab, setActiveTab] = useState('summary')
  const [ordersOpen, setOrdersOpen] = useState(false)
  const [loading, setLoading] = useState(false)
  const [recordLoading, setRecordLoading] = useState(false)
  const [message, setMessage] = useState('')
  const [reportForm, setReportForm] = useState({ diagnosis: '', symptoms: '', treatment: '', notes: '' })
  const [reportBusy, setReportBusy] = useState(false)
  const [vitalsForm, setVitalsForm] = useState({ blood_pressure: '', pulse: '', temperature: '', respiratory_rate: '', oxygen_saturation: '', weight: '', notes: '' })
  const [vitalsBusy, setVitalsBusy] = useState(false)

  const headers = useMemo(() => ({ Authorization: `Bearer ${token}` }), [token])
  const loadPatients = useCallback(async () => {
    setLoading(true); setMessage('')
    try {
      const params = new URLSearchParams()
      if (search.trim()) params.set('search', search.trim())
      if (examDate) params.set('exam_date', examDate)
      const response = await fetch(`/api/doctors/me/patients?${params}`, { headers })
      const data = await response.json()
      if (!response.ok) throw new Error(data.error || data.message || 'تعذر تحميل المرضى')
      setPatients(data.patients || [])
    } catch (error) { setMessage(error.message) } finally { setLoading(false) }
  }, [headers, search, examDate])

  useEffect(() => { loadPatients() }, [loadPatients])

  const openRecord = async patient => {
    setSelected(patient); setActiveTab('summary'); setRecordLoading(true); setMessage('')
    try {
      const response = await fetch(`/api/doctors/me/patients/${patient.id}/medical-record`, { headers })
      const data = await response.json()
      if (!response.ok) throw new Error(data.error || 'تعذر فتح الملف الطبي')
      setRecord(data)
    } catch (error) { setMessage(error.message); setRecord(null) } finally { setRecordLoading(false) }
  }

  const closeRecord = () => { setSelected(null); setRecord(null); setActiveTab('summary') }

  const openClinicalAction = (patient, action) => {
    const params = new URLSearchParams({ patient_id: String(patient.id), patient_name: patient.full_name || '' })
    const routes = {
      treatment: `/prescriptions?${params.toString()}`,
      lab: `/lab-requests?${params.toString()}`,
      radiology: `/radiology?${params.toString()}`,
      blood: `/blood-bank?${params.toString()}`,
    }
    if (routes[action]) navigate(routes[action])
  }

  const submitReport = async event => {
    event.preventDefault(); if (!selected) return
    setReportBusy(true)
    try {
      const response = await fetch(`/api/doctors/me/patients/${selected.id}/medical-records`, { method: 'POST', headers: { ...headers, 'Content-Type': 'application/json' }, body: JSON.stringify(reportForm) })
      const data = await response.json()
      if (!response.ok) throw new Error(data.error || 'تعذر حفظ التقرير')
      setRecord(previous => ({ ...previous, medical_records: [data.record, ...(previous.medical_records || [])] }))
      setReportForm({ diagnosis: '', symptoms: '', treatment: '', notes: '' }); setMessage('تم حفظ التقرير الطبي داخل ملف المريض'); setActiveTab('notes')
    } catch (error) { setMessage(error.message) } finally { setReportBusy(false) }
  }

  const submitVitals = async event => {
    event.preventDefault(); if (!selected) return
    const vital_signs = Object.fromEntries(Object.entries(vitalsForm).filter(([key, value]) => key !== 'notes' && value !== ''))
    if (!Object.keys(vital_signs).length) { setMessage('أدخل قراءة واحدة على الأقل للعلامات الحيوية'); return }
    setVitalsBusy(true)
    try {
      const response = await fetch(`/api/doctors/me/patients/${selected.id}/medical-records`, { method: 'POST', headers: { ...headers, 'Content-Type': 'application/json' }, body: JSON.stringify({ notes: vitalsForm.notes || 'تسجيل العلامات الحيوية', vital_signs }) })
      const data = await response.json()
      if (!response.ok) throw new Error(data.error || 'تعذر حفظ العلامات الحيوية')
      setRecord(previous => ({ ...previous, medical_records: [data.record, ...(previous.medical_records || [])] }))
      setVitalsForm({ blood_pressure: '', pulse: '', temperature: '', respiratory_rate: '', oxygen_saturation: '', weight: '', notes: '' })
      setMessage('تم حفظ قراءة العلامات الحيوية في التاريخ السريري')
    } catch (error) { setMessage(error.message) } finally { setVitalsBusy(false) }
  }

  const printRecord = () => {
    setTimeout(() => window.print(), 0)
  }

  const renderTab = () => {
    if (!record) return null
    const vitalHistory = (record.medical_records || []).filter(item => item.vital_signs && Object.keys(item.vital_signs).length)
    const vitals = vitalHistory[0]?.vital_signs || {}
    if (activeTab === 'summary') return <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4"><Metric label="السجلات الطبية" value={record.medical_records?.length || 0} icon={FileHeart} /><Metric label="التحاليل" value={record.lab_tests?.length || 0} icon={FlaskConical} tone="teal" /><Metric label="الأشعات" value={record.radiology?.length || 0} icon={ScanLine} tone="amber" /><Metric label="الأدوية" value={record.medications?.length || 0} icon={Pill} tone="rose" /><div className="md:col-span-2 xl:col-span-4 grid gap-4 lg:grid-cols-2"><div className="rounded-xl border border-slate-100 bg-slate-50 p-4"><h3 className="mb-3 flex items-center gap-2 font-bold text-slate-800"><AlertTriangle className="h-4 w-4 text-amber-600" />{t('الحساسيات')}</h3><RecordList items={record.allergies} empty="لا توجد حساسيات مسجلة" /></div><div className="rounded-xl border border-slate-100 bg-slate-50 p-4"><h3 className="mb-3 flex items-center gap-2 font-bold text-slate-800"><Activity className="h-4 w-4 text-blue-600" />{t('آخر السجلات')}</h3><RecordList items={record.medical_records?.slice(0, 4)} /></div></div></div>
    if (activeTab === 'problems') return <div className="grid gap-4 lg:grid-cols-2"><div className="rounded-xl border border-slate-100 bg-slate-50 p-4"><h3 className="mb-3 font-bold text-slate-800">{t('التشخيصات والأمراض')}</h3><RecordList items={record.diseases} empty="لا توجد تشخيصات مسجلة" /></div><div className="rounded-xl border border-slate-100 bg-slate-50 p-4"><h3 className="mb-3 font-bold text-slate-800">{t('العمليات والتطعيمات')}</h3><RecordList items={[...(record.surgeries || []), ...(record.vaccinations || [])]} empty="لا توجد سجلات" /></div></div>
    if (activeTab === 'orders') return <div className="grid gap-4 lg:grid-cols-3"><div className="rounded-xl border border-slate-100 bg-slate-50 p-4"><h3 className="mb-3 flex items-center gap-2 font-bold"><Beaker className="h-4 w-4 text-teal-600" />{t('طلبات التحاليل')}</h3><RecordList items={record.lab_requests} /></div><div className="rounded-xl border border-slate-100 bg-slate-50 p-4"><h3 className="mb-3 flex items-center gap-2 font-bold"><ScanLine className="h-4 w-4 text-indigo-600" />{t('طلبات الأشعة')}</h3><RecordList items={record.radiology_requests} /></div><div className="rounded-xl border border-slate-100 bg-slate-50 p-4"><h3 className="mb-3 flex items-center gap-2 font-bold"><Pill className="h-4 w-4 text-rose-600" />{t('الأدوية والوصفات')}</h3><RecordList items={record.medications} /></div></div>
    if (activeTab === 'sheets') return <div className="rounded-xl border border-slate-100 bg-slate-50 p-4"><h3 className="mb-3 font-bold text-slate-800">{t('السجلات والتقارير الطبية')}</h3><RecordList items={record.medical_records} /></div>
    if (activeTab === 'notes') return <div className="space-y-4"><div className="rounded-xl border border-teal-100 bg-teal-50/60 p-4"><h3 className="mb-3 flex items-center gap-2 font-bold text-teal-950"><Plus className="h-4 w-4" />{t('إضافة ملاحظة أو تقرير سريري')}</h3><form onSubmit={submitReport} className="grid gap-3 md:grid-cols-2"><Input value={reportForm.diagnosis} onChange={e => setReportForm(f => ({ ...f, diagnosis: e.target.value }))} placeholder={t('التشخيص')} aria-label={t('التشخيص')} /><Input value={reportForm.symptoms} onChange={e => setReportForm(f => ({ ...f, symptoms: e.target.value }))} placeholder={t('الأعراض')} aria-label={t('الأعراض')} /><textarea value={reportForm.treatment} onChange={e => setReportForm(f => ({ ...f, treatment: e.target.value }))} className="min-h-24 rounded-xl border border-slate-200 p-3 text-sm" placeholder={t('خطة العلاج')} aria-label={t('خطة العلاج')} /><textarea value={reportForm.notes} onChange={e => setReportForm(f => ({ ...f, notes: e.target.value }))} className="min-h-24 rounded-xl border border-slate-200 p-3 text-sm" placeholder={t('الملاحظات السريرية')} aria-label={t('الملاحظات السريرية')} /><Button type="submit" disabled={reportBusy} className="md:col-span-2">{reportBusy ? t('جارٍ الحفظ...') : t('حفظ التقرير في الملف')}</Button></form></div><RecordList items={record.medical_records} /></div>
    if (activeTab === 'vitals') return <div className="space-y-4"><div className="rounded-xl border border-rose-100 bg-rose-50/50 p-4"><h3 className="mb-4 flex items-center gap-2 font-bold text-slate-900"><HeartPulse className="h-5 w-5 text-rose-600" />{t('العلامات الحيوية وتاريخ ضغط الدم والنبض')}</h3><div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">{[['ضغط الدم', vitals.blood_pressure || vitals.bloodPressure || t('غير مسجل')], ['النبض', vitals.pulse || vitals.heart_rate || t('غير مسجل')], ['الحرارة', vitals.temperature || t('غير مسجل')], ['تشبع الأكسجين', vitals.oxygen_saturation || vitals.spo2 || t('غير مسجل')]].map(([label, value]) => <Metric key={label} label={label} value={value} icon={HeartPulse} tone="rose" />)}</div></div><div className="rounded-xl border border-slate-100 bg-slate-50 p-4"><h3 className="mb-3 font-bold text-slate-800">{t('السجل التاريخي للقراءات')}</h3>{vitalHistory.length ? <div className="overflow-x-auto"><table className="w-full min-w-[560px] text-right text-sm"><thead><tr className="border-b border-slate-200 text-xs text-slate-500"><th className="p-2">{t('التاريخ')}</th><th className="p-2">{t('ضغط الدم')}</th><th className="p-2">{t('النبض')}</th><th className="p-2">{t('الحرارة')}</th><th className="p-2">{t('ملاحظات')}</th></tr></thead><tbody>{vitalHistory.map(item => <tr key={item.id} className="border-b border-slate-100"><td className="p-2">{formatDate(item.visit_date)}</td><td className="p-2 font-semibold text-rose-700">{display(item.vital_signs.blood_pressure || item.vital_signs.bloodPressure)}</td><td className="p-2 font-semibold text-blue-700">{display(item.vital_signs.pulse || item.vital_signs.heart_rate)}</td><td className="p-2">{display(item.vital_signs.temperature)}</td><td className="p-2 text-slate-600">{display(item.notes)}</td></tr>)}</tbody></table></div> : <p className="rounded-xl bg-white p-6 text-center text-sm text-slate-500">{t('لا توجد قراءات تاريخية مسجلة.')}</p>}</div><div className="rounded-xl border border-teal-100 bg-teal-50/60 p-4"><h3 className="mb-3 flex items-center gap-2 font-bold text-teal-950"><Plus className="h-4 w-4" />{t('إضافة قراءة جديدة')}</h3><form onSubmit={submitVitals} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4"><Input value={vitalsForm.blood_pressure} onChange={e => setVitalsForm(f => ({ ...f, blood_pressure: e.target.value }))} placeholder={t('ضغط الدم مثل 120/80')} aria-label={t('ضغط الدم')} /><Input value={vitalsForm.pulse} onChange={e => setVitalsForm(f => ({ ...f, pulse: e.target.value }))} placeholder={t('النبض / دقيقة')} aria-label={t('النبض')} type="number" min="0" /><Input value={vitalsForm.temperature} onChange={e => setVitalsForm(f => ({ ...f, temperature: e.target.value }))} placeholder={t('الحرارة °C')} aria-label={t('الحرارة')} /><Input value={vitalsForm.oxygen_saturation} onChange={e => setVitalsForm(f => ({ ...f, oxygen_saturation: e.target.value }))} placeholder={t('تشبع الأكسجين %')} aria-label={t('تشبع الأكسجين')} /><Input value={vitalsForm.respiratory_rate} onChange={e => setVitalsForm(f => ({ ...f, respiratory_rate: e.target.value }))} placeholder={t('معدل التنفس')} aria-label={t('معدل التنفس')} /><Input value={vitalsForm.weight} onChange={e => setVitalsForm(f => ({ ...f, weight: e.target.value }))} placeholder={t('الوزن كجم')} aria-label={t('الوزن')} /><Input value={vitalsForm.notes} onChange={e => setVitalsForm(f => ({ ...f, notes: e.target.value }))} placeholder={t('ملاحظات القراءة')} aria-label={t('ملاحظات القراءة')} className="sm:col-span-2" /><Button type="submit" disabled={vitalsBusy} className="sm:col-span-2 lg:col-span-4">{vitalsBusy ? t('جارٍ الحفظ...') : t('حفظ القراءة في التاريخ السريري')}</Button></form></div></div>
    if (activeTab === 'ai') return <DoctorAIPanel key={record.patient.id} patient={record.patient} headers={headers} />
    return <div className="rounded-xl border border-slate-100 bg-slate-50 p-6 text-center"><Activity className="mx-auto mb-3 h-10 w-10 text-blue-300" /><h3 className="font-bold text-slate-800">{t('مؤشر كتلة الجسم')}</h3><p className="mt-2 text-sm text-slate-500">{display(vitals.bmi || vitals.BMI)}</p></div>
  }

  return <><style>{`@media print { @page { size: A4 landscape; margin: 12mm; } body * { visibility: hidden !important; } [data-print-area], [data-print-area] * { visibility: visible !important; } [data-print-area] { position: absolute; inset: 0; width: 100%; background: #fff; padding: 0; } [data-print-area] button, [data-print-area] nav { display: none !important; } }`}</style><div className="space-y-5">
    <header className="rounded-2xl bg-gradient-to-l from-[#063b70] to-[#0b9ca8] p-6 text-white shadow-sm"><p className="text-sm text-cyan-100">{t('لوحة الطبيب')}</p><h1 className="mt-2 text-2xl font-bold">{t('إدارة المرضى والملفات السريرية')}</h1><p className="mt-2 text-sm text-cyan-50">{t('ابحث بالاسم أو الرقم الطبي أو الهاتف أو تاريخ الفحص، ثم افتح الملف المصرح لك به.')}</p></header>
    <section className="rounded-2xl border border-slate-100 bg-white p-4 shadow-sm"><div className="grid gap-3 md:grid-cols-[1fr_220px_auto]"><div className="relative"><Search className="absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" /><Input value={search} onChange={e => setSearch(e.target.value)} onKeyDown={e => e.key === 'Enter' && loadPatients()} className="pr-10" placeholder={t('اسم المريض، الرقم الطبي، الهاتف أو الرقم القومي')} aria-label={t('بحث عن مريض')} /></div><div className="relative"><CalendarDays className="absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" /><Input value={examDate} onChange={e => setExamDate(e.target.value)} className="pr-10" type="date" aria-label={t('تاريخ الفحص')} /></div><Button onClick={loadPatients} disabled={loading}>{loading ? <Loader2 className="h-4 w-4 animate-spin" /> : t('بحث')}</Button></div></section>
    {message && <div role="alert" className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-rose-800">{t(message)}</div>}
    <section className="grid gap-4 lg:grid-cols-[minmax(280px,350px)_1fr]"><aside className="rounded-2xl border border-slate-100 bg-white p-4 shadow-sm"><div className="mb-3 flex items-center justify-between"><h2 className="font-bold text-slate-900">{t('قائمة المرضى')}</h2><span className="rounded-full bg-blue-50 px-2 py-1 text-xs text-blue-700">{patients.length}</span></div><div className="space-y-2">{patients.length === 0 && <p className="rounded-xl bg-slate-50 p-6 text-center text-sm text-slate-500">{t('لا توجد نتائج. ابحث عن مريض مرتبط بمواعيدك.')}</p>}{patients.map(patient => <div key={patient.id} className={`rounded-xl border p-3 text-right transition hover:border-cyan-300 hover:bg-cyan-50 ${selected?.id === patient.id ? 'border-cyan-500 bg-cyan-50' : 'border-slate-100'}`}><button onClick={() => openRecord(patient)} className="flex min-h-11 w-full items-center gap-3 text-right" aria-label={t('فتح الملف السريري للمريض {name}', { name: patient.full_name })}><span className="rounded-full bg-cyan-100 p-2 text-cyan-700"><UserRound className="h-4 w-4" /></span><span className="min-w-0"><strong className="block truncate text-sm text-slate-900">{patient.full_name}</strong><small className="block truncate text-xs text-slate-500">{patient.medical_number} · {patient.phone || t('هاتف غير مسجل')}</small></span><ArrowUpRight className="mr-auto h-4 w-4 shrink-0 text-slate-400" /></button><div className="mt-3 grid grid-cols-2 gap-2 border-t border-slate-100 pt-3 sm:grid-cols-4"><button type="button" onClick={() => openClinicalAction(patient, 'treatment')} className="flex min-h-11 items-center justify-center gap-1.5 rounded-lg bg-rose-50 px-2 py-2 text-xs font-bold text-rose-700 transition hover:bg-rose-100 active:scale-[.98]" aria-label={t('كتابة وصفة للمريض {name}', { name: patient.full_name })}><Pill className="h-4 w-4" />{t('علاج')}</button><button type="button" onClick={() => openClinicalAction(patient, 'lab')} className="flex min-h-11 items-center justify-center gap-1.5 rounded-lg bg-teal-50 px-2 py-2 text-xs font-bold text-teal-700 transition hover:bg-teal-100 active:scale-[.98]" aria-label={t('طلب تحليل للمريض {name}', { name: patient.full_name })}><FlaskConical className="h-4 w-4" />{t('تحليل')}</button><button type="button" onClick={() => openClinicalAction(patient, 'radiology')} className="flex min-h-11 items-center justify-center gap-1.5 rounded-lg bg-amber-50 px-2 py-2 text-xs font-bold text-amber-700 transition hover:bg-amber-100 active:scale-[.98]" aria-label={t('طلب أشعة للمريض {name}', { name: patient.full_name })}><ScanLine className="h-4 w-4" />{t('أشعة')}</button><button type="button" onClick={() => openClinicalAction(patient, 'blood')} className="flex min-h-11 items-center justify-center gap-1.5 rounded-lg bg-red-50 px-2 py-2 text-xs font-bold text-red-700 transition hover:bg-red-100 active:scale-[.98]" aria-label={t('طلب نقل دم للمريض {name}', { name: patient.full_name })}><Droplets className="h-4 w-4" />{t('نقل دم')}</button></div></div>)}</div></aside>
      <div data-print-area={selected ? 'true' : undefined} className="min-w-0 rounded-2xl border border-slate-100 bg-white p-3 shadow-sm">{!selected && <div className="flex min-h-72 flex-col items-center justify-center text-center text-slate-500"><FileHeart className="mb-3 h-14 w-14 text-cyan-300" /><p className="font-semibold">{t('اختر مريضاً لفتح الملف السريري')}</p><p className="mt-1 text-sm">{t('ستظهر هنا البيانات المصرح بها للطبيب فقط.')}</p></div>}{selected && (recordLoading ? <div className="flex min-h-72 items-center justify-center"><Loader2 className="h-8 w-8 animate-spin text-cyan-600" /></div> : record && <div className="space-y-3"><PatientHeader patient={record.patient} onClose={closeRecord} onPrint={printRecord} /><nav className="flex gap-1 overflow-x-auto border-b border-slate-200 pb-1" aria-label={t('أقسام الملف السريري')}>{tabs.map(([key, label, Icon]) => <button key={key} onClick={() => setActiveTab(key)} className={`flex shrink-0 items-center gap-2 rounded-t-lg px-3 py-3 text-xs font-semibold transition ${activeTab === key ? 'border-b-2 border-cyan-600 bg-cyan-50 text-cyan-800' : 'text-slate-500 hover:bg-slate-50 hover:text-slate-800'}`}><Icon className="h-4 w-4" />{t(label)}</button>)}<div className="relative mr-auto"><button onClick={() => setOrdersOpen(value => !value)} className="flex items-center gap-1 rounded-lg px-3 py-3 text-xs font-semibold text-slate-600 hover:bg-slate-50"><ClipboardList className="h-4 w-4" />{t('إجراءات')}<ChevronDown className="h-3 w-3" /></button>{ordersOpen && <div className="absolute left-0 top-11 z-10 w-48 rounded-xl border border-slate-200 bg-white p-2 text-sm shadow-xl"><button onClick={() => { setActiveTab('orders'); setOrdersOpen(false) }} className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-right hover:bg-cyan-50"><FlaskConical className="h-4 w-4" />{t('طلبات التحاليل والأشعة')}</button><button onClick={() => { setActiveTab('notes'); setOrdersOpen(false) }} className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-right hover:bg-cyan-50"><Stethoscope className="h-4 w-4" />{t('ملاحظة سريرية')}</button><button onClick={() => { setActiveTab('orders'); setOrdersOpen(false) }} className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-right hover:bg-cyan-50"><Pill className="h-4 w-4" />{t('الأدوية')}</button></div>}</div></nav><div className="rounded-xl bg-white p-1">{renderTab()}</div></div>)}</div>
    </section>
  </div></>
}
