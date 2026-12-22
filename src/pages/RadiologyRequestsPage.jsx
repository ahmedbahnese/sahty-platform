import { useState, useEffect, useCallback, useMemo } from 'react'
import { useAuth } from '../contexts/AuthContext'
import { useLanguage } from '../contexts/LanguageContext'
import LocationBar from '../components/LocationBar'
import { DetailDrawer, OrdersHeader, StatusFilterBar, OrdersEmptyState, OrdersToast } from '../components/orders/OrdersUI'
import { ReviewForm, useReviewedIds } from '../components/ProviderReviews'
import { DictionarySearch, ExamQuestionsForm, RequestInstructionsView, answersPayload } from '../components/LabImagingDictionary'
import { formatDistance } from '../lib/location'
import {
  Scan, Plus, Upload, Share2, XCircle, ChevronLeft,
  Clock, CheckCircle, AlertTriangle, FileText, Image, Calendar,
  Building2, Paperclip,
} from 'lucide-react'

const API = '/api'

const STATUS_CONFIG = {
  requested:       { label: 'بانتظار المعالجة', color: 'bg-warning-surface text-warning', icon: Clock },
  approved:        { label: 'معتمد',            color: 'bg-info-surface text-info',       icon: CheckCircle },
  images_uploaded: { label: 'صور مرفوعة',      color: 'bg-info-surface text-info',       icon: Image },
  report_uploaded: { label: 'تقرير مرفوع',     color: 'bg-surface-2 text-brand',         icon: FileText },
  shared:          { label: 'مشارك',            color: 'bg-success-surface text-success', icon: CheckCircle },
  rejected:        { label: 'مرفوض',            color: 'bg-danger-surface text-danger',   icon: XCircle },
}

// ربط حالات الـAPI بالحالات الخمس الموحدة (قيم الـAPI لا تتغير).
// «مرفوض» حالة قائمة لا تنطبق على الخمس فتبقى شيبًا إضافيًا ظاهرًا.
const STATUS_GROUPS = {
  new: ['requested'],
  processing: ['approved', 'images_uploaded'],
  ready: ['report_uploaded'],
  completed: ['shared'],
  rejected: ['rejected'],
}

const SCAN_TYPES = {
  xray:       'أشعة سينية (X-Ray)',
  mri:        'رنين مغناطيسي (MRI)',
  ct:         'طبقي محوري (CT)',
  ultrasound: 'موجات فوق صوتية',
  pet:        'بيت سكان (PET)',
  mammo:      'تصوير ثدي (Mammogram)',
  other:      'أخرى',
}

const RADIOLOGY_CENTERS = [
  'مركز الأشعة الطبي المتكامل',
  'مركز إم آر آي للأشعة',
  'مركز بصر للتصوير الطبي',
  'مركز الضوء للأشعة',
  'مستشفى الملك فيصل التخصصي',
  'أخرى',
]

const BODY_PARTS = [
  { code: 'head', label: 'الرأس والمخ' },
  { code: 'chest', label: 'الصدر' },
  { code: 'abdomen', label: 'البطن والحوض' },
  { code: 'spine', label: 'العمود الفقري' },
  { code: 'knee', label: 'الركبة' },
  { code: 'shoulder', label: 'الكتف' },
  { code: 'neck', label: 'الرقبة' },
  { code: 'other', label: 'جزء آخر' },
]

const parsePrep = (raw) => {
  if (!raw) return []
  try { const v = JSON.parse(raw); return Array.isArray(v) ? v : [String(v)] } catch { return [String(raw)] }
}

export default function RadiologyRequestsPage() {
  const { token, user } = useAuth()
  const { t } = useLanguage()
  const initialPatientId = new URLSearchParams(window.location.search).get('patient_id') || ''
  const [requests, setRequests]   = useState([])
  const [loading, setLoading]     = useState(true)
  const [tab, setTab]             = useState('all')
  const [expanded, setExpanded]   = useState(null)
  const [showForm, setShowForm]   = useState(Boolean(initialPatientId))
  const [actionModal, setActionModal] = useState(null)
  const [busy, setBusy]           = useState(false)
  const [toast, setToast]         = useState(null)
  const [radiologyCenters, setRadiologyCenters] = useState([])
  const [editingRequest, setEditingRequest] = useState(null)

  const isAdmin   = ['admin','super_admin','radiology_center'].includes(user?.user_type)
  const isPatient = user?.user_type === 'patient'
  const reviewed = useReviewedIds('radiology_request')
  const isDoctor = user?.user_type === 'doctor'
  const doctorLabel = [user?.profile?.first_name, user?.profile?.last_name].filter(Boolean).join(' ') || user?.email || ''
  const [doctorPatients, setDoctorPatients] = useState([])

  const headers = useMemo(() => ({ Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' }), [token])

  const showToast = (msg, type = 'success') => {
    setToast({ msg, type })
    setTimeout(() => setToast(null), 3500)
  }

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const res = await fetch(`${API}/radiology-requests`, { headers })
      if (res.ok) setRequests(await res.json())
    } finally {
      setLoading(false)
    }
  }, [headers])

  useEffect(() => { load() }, [load])
  useEffect(() => {
    if (!isDoctor) return
    fetch('/api/doctors/me/patients', { headers: { Authorization: `Bearer ${token}` } })
      .then(res => res.ok ? res.json() : null)
      .then(data => setDoctorPatients(data?.patients || []))
      .catch(() => setDoctorPatients([]))
  }, [isDoctor, token])
  useEffect(() => {
    fetch('/api/facilities?type=radiology&per_page=100')
      .then(res => res.ok ? res.json() : null)
      .then(data => setRadiologyCenters(data?.facilities || []))
      .catch(() => setRadiologyCenters([]))
  }, [])

  const [centersNearest, setCentersNearest] = useState(false)
  const sortCentersByLocation = reading => {
    fetch(`/api/facilities?type=radiology&per_page=100&nearest=1&lat=${reading.lat}&lng=${reading.lng}`)
      .then(res => res.ok ? res.json() : null)
      .then(data => { if (data?.facilities?.length) { setRadiologyCenters(data.facilities); setCentersNearest(true) } })
      .catch(() => {})
  }

  const filtered = requests.filter(r => tab === 'all' || STATUS_GROUPS[tab]?.includes(r.status))
  const selected = requests.find(r => r.id === expanded) || null

  // ── نموذج الطلب الجديد ──────────────────────────────────
  const [form, setForm] = useState({
    scan_type: 'xray', body_part: '', body_part_code: '', urgency: 'routine',
    clinical_reason: '', ordering_doctor: '', patient_id: initialPatientId,
    radiology_center_name: '', scheduled_datetime: '',
    patient_weight: '', requires_sedation: false, uses_contrast: false,
    preparation_required: false,
  })
  const [requestDoc, setRequestDoc] = useState(null)
  const [catalogExamId, setCatalogExamId] = useState(null)
  const [examAnswers, setExamAnswers] = useState({})
  const [kidneyFile, setKidneyFile] = useState(null)
  const [kidneyDate, setKidneyDate] = useState('')
  const [preparationChecklist, setPreparationChecklist] = useState([])
  const [preparationNotes, setPreparationNotes] = useState('')

  const submitRequest = async e => {
    e.preventDefault()
    if (!isPatient && !form.patient_id) { showToast(t('يجب تحديد المريض من قائمة مرضاك'), 'error'); return }
    if (isDoctor) form.ordering_doctor = doctorLabel
    setBusy(true)
    try {
      const fd = new FormData()
      Object.entries(form).forEach(([k, v]) => {
        if (typeof v === 'boolean') fd.append(k, v ? 'true' : 'false')
        else if (v) fd.append(k, v)
      })
      if (isPatient) fd.delete('patient_id')
      if (requestDoc) fd.append('request_doc', requestDoc)
      fd.append('preparation_checklist', JSON.stringify(preparationChecklist))
      if (catalogExamId) fd.append('exam_id', catalogExamId)
      fd.append('answers_json', JSON.stringify(answersPayload(examAnswers)))
      if (preparationNotes) fd.append('clinical_reason', `${form.clinical_reason || ''}\n${preparationNotes}`.trim())

      const res = editingRequest
        ? await fetch(`${API}/radiology-requests/${editingRequest.id}`, {
            method: 'PUT', headers,
            body: JSON.stringify({ ...form, preparation_checklist: preparationChecklist }),
          })
        : await fetch(`${API}/radiology-requests`, {
            method: 'POST',
            headers: { Authorization: `Bearer ${token}` },
            body: fd,
          })
      const data = await res.json()
      if (res.ok) {
        showToast(editingRequest ? t('تم تعديل طلب الأشعة') : `${t('تم إرسال طلب الأشعة بنجاح')} — ${t('رقم الطلب')} #${data.id}`)
        setShowForm(false)
        setForm({ scan_type:'xray', body_part:'', body_part_code:'', urgency:'routine', clinical_reason:'', ordering_doctor: '', patient_id:'', radiology_center_name:'', scheduled_datetime:'', patient_weight:'', requires_sedation:false, uses_contrast:false, preparation_required:false })
        setRequestDoc(null)
        setPreparationChecklist([])
        setPreparationNotes('')
        setEditingRequest(null)
        load()
      } else showToast(data.message ? t(data.message) : t('حدث خطأ'), 'error')
    } finally { setBusy(false) }
  }

  const startEdit = req => {
    setEditingRequest(req)
    setForm({
      scan_type: req.scan_type || 'xray',
      body_part: req.body_part || '',
      body_part_code: req.body_part_code || '',
      urgency: req.urgency || 'routine',
      clinical_reason: req.clinical_reason || '',
      ordering_doctor: req.ordering_doctor || '',
      patient_id: req.patient_id || '',
      radiology_center_name: req.radiology_center_name || '',
      scheduled_datetime: req.scheduled_datetime?.slice(0, 16) || '',
      patient_weight: req.patient_weight || '',
      requires_sedation: !!req.requires_sedation,
      uses_contrast: !!req.uses_contrast,
      preparation_required: !!req.preparation_required,
    })
    setPreparationChecklist(req.preparation_checklist || [])
    setExpanded(null)
    setShowForm(true)
  }

  const deleteRequest = async req => {
    if (!window.confirm(t('هل تريد حذف طلب الأشعة؟'))) return
    const res = await fetch(`${API}/radiology-requests/${req.id}`, {
      method: 'DELETE', headers: { Authorization: `Bearer ${token}` },
    })
    const data = await res.json()
    if (res.ok) { showToast(t('تم حذف الطلب')); setExpanded(null); load() }
    else showToast(data.message ? t(data.message) : t('لا يمكن حذف الطلب'), 'error')
  }

  // ── رفع الصور ────────────────────────────────────────────
  const [imageFiles, setImageFiles] = useState([])
  const [facilityInput, setFacilityInput] = useState('')

  const handleUploadImages = async () => {
    if (!imageFiles.length) { showToast(t('اختر صورة على الأقل'), 'error'); return }
    setBusy(true)
    try {
      const fd = new FormData()
      imageFiles.forEach(f => fd.append('images', f))
      if (facilityInput) fd.append('facility', facilityInput)
      const res = await fetch(`${API}/radiology-requests/${actionModal.request.id}/images`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` },
        body: fd,
      })
      const data = await res.json()
      if (res.ok) { showToast(t('تم رفع الصور بنجاح')); setActionModal(null); load() }
      else showToast(data.message ? t(data.message) : t('حدث خطأ'), 'error')
    } finally { setBusy(false) }
  }

  // ── رفع التقرير ──────────────────────────────────────────
  const [reportForm, setReportForm] = useState({
    facility: '', radiologist_name: '', findings: '',
    impression: '', recommendation: '',
  })
  const [reportFile, setReportFile] = useState(null)

  const handleUploadReport = async () => {
    setBusy(true)
    try {
      const fd = new FormData()
      Object.entries(reportForm).forEach(([k,v]) => fd.append(k, v))
      if (reportFile) fd.append('report_file', reportFile)
      const res = await fetch(`${API}/radiology-requests/${actionModal.request.id}/report`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` },
        body: fd,
      })
      const data = await res.json()
      if (res.ok) { showToast(t('تم رفع التقرير بنجاح')); setActionModal(null); load() }
      else showToast(data.message ? t(data.message) : t('حدث خطأ'), 'error')
    } finally { setBusy(false) }
  }

  // ── مشاركة النتائج ───────────────────────────────────────
  const handleShare = async req => {
    setBusy(true)
    try {
      const res = await fetch(`${API}/radiology-requests/${req.id}/share`, {
        method: 'POST', headers,
      })
      const data = await res.json()
      if (res.ok) { showToast(t('تم مشاركة النتائج وحفظها في السجل الطبي')); load() }
      else showToast(data.message ? t(data.message) : t('حدث خطأ'), 'error')
    } finally { setBusy(false) }
  }

  // ── رفض ─────────────────────────────────────────────────
  const [rejectReason, setRejectReason] = useState('')
  const handleReject = async () => {
    setBusy(true)
    try {
      const res = await fetch(`${API}/radiology-requests/${actionModal.request.id}/reject`, {
        method: 'PUT', headers, body: JSON.stringify({ rejection_reason: rejectReason }),
      })
      const data = await res.json()
      if (res.ok) { showToast(t('تم الرفض')); setActionModal(null); load() }
      else showToast(data.message ? t(data.message) : t('حدث خطأ'), 'error')
    } finally { setBusy(false) }
  }

  // ── اعتماد ──────────────────────────────────────────────
  const [approveNotes, setApproveNotes] = useState('')
  const [approvePrepText, setApprovePrepText] = useState('')
  const [approveChecklist, setApproveChecklist] = useState([])
  const [approveAppt, setApproveAppt] = useState('')
  const [approvePrice, setApprovePrice] = useState('')
  const [instructionFile, setInstructionFile] = useState(null)
  const openApprove = (req) => {
    setActionModal({ type: 'approve', request: req })
    setApproveNotes('')
    setApprovePrepText(parsePrep(req.preparation_instructions).join('\n'))
    setApproveChecklist(req.preparation_checklist || [])
    setApproveAppt(req.scheduled_datetime?.slice(0, 16) || '')
  }
  const handleApprove = async () => {
    setBusy(true)
    try {
      const res = await fetch(`${API}/radiology-requests/${actionModal.request.id}/approve`, {
        method: 'PUT', headers, body: JSON.stringify({
          approval_notes: approveNotes,
          preparation_instructions: approvePrepText.split('\n').map(s => s.trim()).filter(Boolean),
          preparation_checklist: approveChecklist,
          scheduled_datetime: approveAppt || null,
          price_egp: approvePrice === '' ? null : Number(approvePrice),
        }),
      })
      const data = await res.json()
      if (res.ok) {
        if (approvePrepText.trim() || instructionFile) {
          const fd = new FormData()
          if (approvePrepText.trim()) fd.append('text', approvePrepText)
          if (instructionFile) fd.append('file', instructionFile)
          await fetch(`${API}/radiology-requests/${actionModal.request.id}/instructions`, {
            method: 'POST', headers: { Authorization: `Bearer ${token}` }, body: fd,
          })
        }
        showToast(t('تم الاعتماد بنجاح')); setActionModal(null); load()
      }
      else showToast(data.message ? t(data.message) : t('حدث خطأ'), 'error')
    } finally { setBusy(false) }
  }

  // ── UI ───────────────────────────────────────────────────
  const StatusBadge = ({ status }) => {
    const cfg = STATUS_CONFIG[status] || { label: status, color: 'bg-gray-100 text-gray-700', icon: Clock }
    const Icon = cfg.icon
    return (
      <span className={`inline-flex shrink-0 items-center gap-1 whitespace-nowrap px-2 py-0.5 rounded-full text-xs font-medium ${cfg.color}`}>
        <Icon size={12} /> {t(cfg.label)}
      </span>
    )
  }

  const UrgencyBadge = ({ urgency }) => {
    const cfg = {
      emergency: 'bg-danger-surface text-danger font-bold',
      urgent:    'bg-danger-surface text-danger',
      routine:   'bg-surface-2 text-ink-muted',
    }
    const lbl = { emergency: 'طارئ', urgent: 'عاجل', routine: 'روتيني' }
    return <span className={`text-xs px-2 py-0.5 rounded-full ${cfg[urgency] || cfg.routine}`}>{t(lbl[urgency] || urgency)}</span>
  }

  const tabs = [
    { key: 'all',        label: 'الكل' },
    { key: 'new',        label: 'جديد' },
    { key: 'processing', label: 'قيد المعالجة' },
    { key: 'ready',      label: 'جاهز' },
    { key: 'completed',  label: 'مكتمل' },
    { key: 'rejected',   label: 'مرفوض' },
  ].map(item => ({
    ...item,
    label: t(item.label),
    count: requests.filter(r => item.key === 'all' || STATUS_GROUPS[item.key].includes(r.status)).length,
  }))

  return (
    <div className="min-h-screen bg-page p-4 pb-28 md:p-8">
      <OrdersToast toast={toast} />

      <OrdersHeader
        icon={Scan}
        title={t('طلبات الأشعة والتصوير الطبي')}
        description={t('إدارة طلبات الأشعة والتقارير الطبية')}
        actionLabel={t('طلب أشعة جديد')}
        onAction={() => setShowForm(true)}
      />

      {/* نموذج الطلب — يفتح في اللوحة العائمة بدل كارت داخل الصفحة */}
      <DetailDrawer
        open={showForm}
        onClose={() => { setShowForm(false); setEditingRequest(null) }}
        title={editingRequest ? t('تعديل طلب الأشعة') : t('طلب أشعة جديد')}
      >
          <form onSubmit={submitRequest} className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div className="sm:col-span-2">
              <DictionarySearch kind="imaging"
                onChoose={row => {
                  setCatalogExamId(row.id)
                  setForm(f => ({ ...f,
                    scan_type: row.modality === 'mammography' ? 'mammo'
                      : ['xray','mri','ct','ultrasound'].includes(row.modality) ? row.modality : 'other',
                    body_part: row.body_part || f.body_part,
                    uses_contrast: !!row.uses_contrast }))
                }}
                onFreeText={text => { setCatalogExamId(null); if (text) setForm(f => ({ ...f, body_part: text })) }} />
              <ExamQuestionsForm kind="imaging" examId={catalogExamId}
                answers={examAnswers} setAnswers={setExamAnswers} />
              {form.uses_contrast && (
                <p className="mb-4 rounded-xl border border-amber-200 bg-amber-50 p-3 text-sm font-bold text-amber-800">
                  {t('فحص بالصبغة: بعد إرسال الطلب ارفع نتيجة وظائف الكلى من تفاصيل الطلب، ولن يؤكد المركز الموعد قبل مراجعتها واعتمادها')}
                </p>
              )}
            </div>

            {/* نوع الأشعة */}
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">{t('نوع الأشعة *')}</label>
              <select required className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-brand"
                value={form.scan_type} onChange={e => setForm(f=>({...f,scan_type:e.target.value}))}>
                {Object.entries(SCAN_TYPES).map(([v,l]) => <option key={v} value={v}>{t(l)}</option>)}
              </select>
            </div>

            {/* الجزء المصوَّر */}
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">{t('الجزء المصوَّر *')}</label>
              <div className="flex gap-2">
                <select required value={form.body_part_code}
                  onChange={e => setForm(f => ({
                    ...f,
                    body_part_code: e.target.value,
                    body_part: BODY_PARTS.find(p => p.code === e.target.value)?.label || '',
                  }))}
                  className="flex-1 border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-brand">
                  <option value="">{t('اختر الجزء')}</option>
                  {BODY_PARTS.map(part => <option key={part.code} value={part.code}>{t(part.label)}</option>)}
                </select>
                <input required className="flex-1 border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-brand"
                  value={form.body_part} onChange={e=>setForm(f=>({...f,body_part:e.target.value}))} placeholder={t('أو اكتب يدوياً')} />
              </div>
            </div>

            {/* الأولوية */}
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">{t('الأولوية')}</label>
              <select className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-brand"
                value={form.urgency} onChange={e => setForm(f=>({...f,urgency:e.target.value}))}>
                <option value="routine">{t('روتيني')}</option>
                <option value="urgent">{t('عاجل')}</option>
                <option value="emergency">{t('طارئ')}</option>
              </select>
            </div>

            {/* مركز الأشعة */}
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1 flex items-center gap-1"><Building2 size={13}/>{' '}{t('مركز الأشعة')}</label>
                <div className="mb-2"><LocationBar onCoords={sortCentersByLocation} /></div>
              <select className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-brand"
                value={form.radiology_center_name} onChange={e => setForm(f=>({...f,radiology_center_name:e.target.value}))}>
                <option value="">{t('-- اختر مركز --')}</option>
                {radiologyCenters.map(c => <option key={c.id} value={c.name_ar}>{c.name_ar}{c.city ? ` — ${c.city}` : ''}{c.distance_km != null ? ` · ${formatDistance(c.distance_km, t)}` : centersNearest ? ` · ${t('المسافة غير محددة — العنوان فقط')}` : ''}</option>)}
              </select>
              {!radiologyCenters.length && <p className="text-xs text-amber-700 mt-1">{t('لا توجد مراكز أشعة متاحة في الدليل حالياً.')}</p>}
            </div>

            {/* موعد الفحص */}
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1 flex items-center gap-1"><Calendar size={13}/>{' '}{t('موعد الفحص')}</label>
              <input type="datetime-local" className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-brand"
                value={form.scheduled_datetime} onChange={e => setForm(f=>({...f,scheduled_datetime:e.target.value}))} />
            </div>

            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">{t('وزن المريض (كجم)')}</label>
              <input type="number" min="0" step="0.1" value={form.patient_weight}
                onChange={e => setForm(f => ({ ...f, patient_weight: e.target.value }))}
                className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-brand" />
            </div>

            {/* الطبيب الآمر */}
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">{t('الطبيب الآمر')}</label>
              <input readOnly={isDoctor} className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm bg-slate-50 focus:outline-none focus:ring-2 focus:ring-brand"
                value={form.ordering_doctor} onChange={e => setForm(f=>({...f,ordering_doctor:e.target.value}))} placeholder={t('اسم الطبيب')} />
            </div>

            {!isPatient && (
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">{t('المريض *')}</label>
                {isDoctor ? <select required value={form.patient_id} className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-brand" onChange={e => setForm(f => ({...f, patient_id: e.target.value}))}><option value="">{t('-- اختر مريضًا من مرضاك --')}</option>{doctorPatients.map(patient => <option key={patient.id} value={patient.id}>{patient.full_name} · {patient.medical_number} · {patient.phone}</option>)}</select> : <input required type="number" className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-brand" value={form.patient_id} onChange={e=>setForm(f=>({...f,patient_id:e.target.value}))} />}
              </div>
            )}

            <div className="sm:col-span-2 grid sm:grid-cols-2 gap-3 rounded-xl bg-surface-2 border border-line p-4">
              {[
                ['requires_sedation', 'الفحص يحتاج تخديراً'],
                ['uses_contrast', 'الفحص بصبغة'],
                ['preparation_required', 'يحتاج تحضيراً'],
              ].map(([key, label]) => (
                <label key={key} className="flex items-center gap-2 text-sm text-ink cursor-pointer">
                  <input type="checkbox" checked={form[key]}
                    onChange={e => setForm(f => ({ ...f, [key]: e.target.checked }))}
                    className="accent-brand" />
                  {t(label)}
                </label>
              ))}
            </div>

            {form.preparation_required && (
              <div className="sm:col-span-2 rounded-xl border border-amber-200 bg-amber-50 p-4">
                <label className="block text-sm font-medium text-amber-900 mb-2">{t('قائمة تحضير المريض')}</label>
                <div className="grid sm:grid-cols-2 gap-2">
                  {[
                    'الصيام حسب تعليمات المركز',
                    'إزالة المعادن والمجوهرات',
                    'إحضار التحاليل السابقة',
                    'إبلاغ المركز بالحساسية من الصبغة',
                  ].map(item => (
                    <label key={item} className="flex items-center gap-2 text-sm text-amber-800">
                      <input type="checkbox" checked={preparationChecklist.includes(item)}
                        onChange={e => setPreparationChecklist(items => e.target.checked
                          ? [...items, item] : items.filter(x => x !== item))}
                        className="accent-amber-600" />
                      {t(item)}
                    </label>
                  ))}
                </div>
                <textarea rows={2} value={preparationNotes}
                  onChange={e => setPreparationNotes(e.target.value)}
                  placeholder={t('تعليمات تحضير إضافية...')}
                  className="mt-3 w-full border border-amber-200 rounded-lg px-3 py-2 text-sm" />
              </div>
            )}

            {/* السبب السريري */}
            <div className="sm:col-span-2">
              <label className="block text-sm font-medium text-gray-700 mb-1">{t('السبب السريري')}</label>
              <textarea rows={2} className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-brand"
                value={form.clinical_reason} onChange={e => setForm(f=>({...f,clinical_reason:e.target.value}))} placeholder={t('سبب طلب الأشعة...')} />
            </div>

            {/* رفع وثيقة الطلب */}
            <div className="sm:col-span-2">
              <label className="block text-sm font-medium text-gray-700 mb-1 flex items-center gap-1">
                <Paperclip size={13}/>{t('وثيقة الطلب الأصلي (PDF أو صورة — اختياري)')}</label>
              <input type="file" accept=".pdf,.jpg,.jpeg,.png"
                onChange={e => setRequestDoc(e.target.files[0])}
                className="w-full text-sm text-gray-500 file:ml-3 file:py-1.5 file:px-3 file:rounded-lg file:border-0 file:text-sm file:font-medium file:bg-surface-2 file:text-brand hover:file:opacity-80" />
              {requestDoc && <p className="text-xs text-brand mt-1">✓ {requestDoc.name}</p>}
            </div>

            <div className="sm:col-span-2 flex gap-3 justify-end">
              <button type="button" onClick={() => { setShowForm(false); setEditingRequest(null) }} className="px-4 py-2 text-sm text-gray-600 hover:text-gray-800">{t('إلغاء')}</button>
              <button type="submit" disabled={busy} className="bg-brand hover:opacity-90 text-brand-contrast px-6 py-2 rounded-lg text-sm font-medium disabled:opacity-60">
                {busy ? t('جاري الحفظ...') : editingRequest ? t('حفظ التعديل') : t('إرسال الطلب')}
              </button>
            </div>
          </form>
      </DetailDrawer>

      <StatusFilterBar items={tabs} value={tab} onChange={setTab} />

      {/* القائمة */}
      {loading ? (
        <div className="flex justify-center py-16"><div className="animate-spin rounded-full h-10 w-10 border-b-2 border-brand" /></div>
      ) : filtered.length === 0 ? (
        <OrdersEmptyState
          icon={Scan}
          text={t('لا توجد طلبات')}
          actionLabel={t('طلب أشعة جديد')}
          onAction={() => setShowForm(true)}
        />
      ) : (
        <div className="space-y-3">
          {filtered.map(req => (
            <div key={req.id} className="bg-white rounded-2xl shadow-sm border border-gray-100 overflow-hidden">
              <div className="flex items-center justify-between p-4 cursor-pointer hover:bg-surface-2 transition-colors"
                onClick={() => setExpanded(req.id)}>
                <div className="flex items-center gap-3">
                  <div className="bg-surface-2 text-brand p-2 rounded-lg"><Scan size={18} /></div>
                  <div>
                    <p className="font-semibold text-gray-800">{t(SCAN_TYPES[req.scan_type] || req.scan_type)} <span className="text-xs text-gray-400">#{req.id}</span></p>
                    {req.patient_name && <p className="text-xs text-gray-500">{t('المريض: {name}', { name: req.patient_name })}</p>}
                    <p className="text-xs text-gray-500">
                      {req.body_part}
                      {req.radiology_center_name && <> · {req.radiology_center_name}</>}
                      {' · '}{new Date(req.created_at).toLocaleDateString(document.documentElement.lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn')}
                    </p>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <UrgencyBadge urgency={req.urgency} />
                  <StatusBadge status={req.status} />
                  <span className="hidden items-center gap-0.5 text-xs font-medium text-brand sm:inline-flex">{t('التفاصيل')}<ChevronLeft size={14} className="ltr:-scale-x-100" /></span>
                </div>
              </div>

            </div>
          ))}
        </div>
      )}

      {/* تفاصيل الطلب في اللوحة العائمة — كل الإجراءات القائمة كما هي */}
      <DetailDrawer
        open={!!selected}
        onClose={() => setExpanded(null)}
        title={selected ? `${t(SCAN_TYPES[selected.scan_type] || selected.scan_type)} #${selected.id}` : ''}
        subtitle={selected ? t((STATUS_CONFIG[selected.status] || { label: selected.status }).label) : ''}
      >
        {selected && (
          <div>
        {isPatient && ['requested', 'rejected'].includes(selected.status) && (
          <div className="flex gap-2 mb-3">
            <button onClick={() => startEdit(selected)} className="rounded-lg bg-surface-2 px-3 py-1.5 text-xs font-medium text-brand hover:opacity-80">{t('تعديل الطلب')}</button>
            <button onClick={() => deleteRequest(selected)} className="rounded-lg bg-red-50 px-3 py-1.5 text-xs font-medium text-red-700 hover:bg-red-100">{t('حذف الطلب')}</button>
          </div>
        )}
        <div className="grid grid-cols-2 md:grid-cols-3 gap-3 mb-4 text-sm">
          {selected.ordering_doctor && <div><span className="text-gray-500">{t('الطبيب الآمر:')}{' '}</span><span className="font-medium">{selected.ordering_doctor}</span></div>}
          {selected.radiology_center_name && <div><span className="text-gray-500">{t('المركز:')}{' '}</span><span className="font-medium">{selected.radiology_center_name}</span></div>}
          {selected.facility && selected.facility !== selected.radiology_center_name && <div><span className="text-gray-500">{t('المرفق:')}{' '}</span><span className="font-medium">{selected.facility}</span></div>}
          {selected.radiologist_name && <div><span className="text-gray-500">{t('الطبيب الشعاعي:')}{' '}</span><span className="font-medium">{selected.radiologist_name}</span></div>}
          {selected.scheduled_datetime && (
            <div><span className="text-gray-500">{t('موعد الفحص:')}{' '}</span>
              <span className="font-medium">{new Date(selected.scheduled_datetime).toLocaleString(document.documentElement.lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn')}</span>
            </div>
          )}
          {selected.clinical_reason && <div className="col-span-2"><span className="text-gray-500">{t('السبب:')}{' '}</span><span>{selected.clinical_reason}</span></div>}
          {selected.patient_weight && <div><span className="text-gray-500">{t('الوزن:')}{' '}</span><span className="font-medium">{selected.patient_weight} {t('كجم')}</span></div>}
          {selected.requires_sedation && <div className="text-warning">{t('يتطلب تخديراً')}</div>}
          {selected.uses_contrast && <div className="text-warning">{t('بصبغة')}</div>}
          {selected.preparation_checklist?.length > 0 && <div className="col-span-2 text-amber-700">{t('التحضير: {items}', { items: selected.preparation_checklist.map(x => t(x)).join(t('، ')) })}</div>}
          {!selected.final_instruction && selected.preparation_instructions && (() => {
            try {
              const instr = JSON.parse(selected.preparation_instructions)
              const list = Array.isArray(instr) ? instr : [String(instr)]
              return list.length > 0 ? (
                <div className="col-span-2 text-amber-700">{t('تعليمات المركز: {items}', { items: list.map(x => t(x)).join(t('، ')) })}</div>
              ) : null
            } catch {
              return <div className="col-span-2 text-amber-700">{t('تعليمات المركز: {items}', { items: t(selected.preparation_instructions) })}</div>
            }
          })()}
          {selected.rejection_reason && <div className="col-span-2 text-red-600"><span className="font-medium">{t('سبب الرفض:')}{' '}</span>{selected.rejection_reason}</div>}
        </div>

        <RequestInstructionsView request={selected} token={token} />
        {selected.confirmed_price_egp != null && (
          <p className="mb-3 text-sm font-bold text-brand">
            {t('السعر المؤكد من المركز')}: {selected.confirmed_price_egp} {t('جنيه')}
            {selected.availability_note ? ` · ${selected.availability_note}` : ''}
          </p>
        )}
        {selected.review_state === 'needs_center_review' && (
          <p className="mb-3 text-sm font-bold text-amber-700">{t('الطلب بانتظار مراجعة المركز قبل التأكيد')}</p>
        )}
        {selected.review_state === 'needs_info' && (
          <div className="mb-3 rounded-xl border border-amber-200 bg-amber-50 p-3">
            <p className="text-sm font-bold text-amber-800">{t('المركز يحتاج استكمال بيانات')}{selected.availability_note ? `: ${selected.availability_note}` : ''}</p>
            {isPatient && (
              <button type="button" className="mt-2 rounded-lg bg-brand px-3 py-1.5 text-xs font-bold text-brand-contrast"
                onClick={async () => {
                  const res = await fetch(`${API}/radiology-requests/${selected.id}/complete-info`, { method: 'POST', headers })
                  if (res.ok) { showToast(t('أُرسل الاستكمال لمراجعة المركز')); load() }
                }}>{t('استكملت البيانات — أرسل للمراجعة')}</button>
            )}
          </div>
        )}
        {selected.uses_contrast && (
          <div className="mb-3 rounded-xl border border-line bg-surface-2 p-3">
            <h4 className="mb-1.5 text-sm font-black text-ink">{t('نتيجة وظائف الكلى لفحص الصبغة')}</h4>
            {(selected.kidney_results || []).map(result => (
              <div key={result.id} className="mb-2 text-sm text-ink">
                <p>{t('الحالة')}: {t(result.status === 'accepted' ? 'مقبولة' : result.status === 'rejected' ? 'مرفوضة' : 'بانتظار مراجعة مختص المركز')}
                  {result.valid_until ? ` · ${t('صالحة حتى')} ${new Date(result.valid_until).toLocaleDateString(document.documentElement.lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn')}` : ''}
                  {result.rejection_reason ? ` · ${result.rejection_reason}` : ''}</p>
                {isAdmin && result.status === 'pending' && (
                  <span className="mt-1 flex gap-2">
                    <button type="button" className="rounded-lg bg-success-surface px-3 py-1 text-xs font-bold text-success"
                      onClick={async () => {
                        const validUntil = window.prompt(t('تاريخ انتهاء صلاحية النتيجة وفق بروتوكول مركزك (YYYY-MM-DD)'))
                        if (!validUntil) return
                        const res = await fetch(`${API}/radiology-requests/${selected.id}/kidney-result/${result.id}/review`, {
                          method: 'PUT', headers, body: JSON.stringify({ decision: 'accepted', valid_until: validUntil }) })
                        const data = await res.json().catch(() => ({}))
                        if (res.ok) { showToast(t('قُبلت نتيجة وظائف الكلى')); load() }
                        else showToast(data.message ? t(data.message) : t('حدث خطأ'), 'error')
                      }}>{t('قبول النتيجة')}</button>
                    <button type="button" className="rounded-lg bg-danger-surface px-3 py-1 text-xs font-bold text-danger"
                      onClick={async () => {
                        const reason = window.prompt(t('سبب رفض النتيجة'))
                        if (!reason) return
                        const res = await fetch(`${API}/radiology-requests/${selected.id}/kidney-result/${result.id}/review`, {
                          method: 'PUT', headers, body: JSON.stringify({ decision: 'rejected', rejection_reason: reason }) })
                        if (res.ok) { showToast(t('رُفضت النتيجة وأُشعر المريض')); load() }
                      }}>{t('رفض النتيجة')}</button>
                  </span>
                )}
              </div>
            ))}
            {isPatient && selected.status === 'requested' && (
              <div className="grid gap-2 sm:grid-cols-3">
                <input type="file" accept=".pdf,.jpg,.jpeg,.png,.webp"
                  onChange={e => setKidneyFile(e.target.files[0])}
                  className="text-sm text-gray-500 file:ml-3 file:rounded-lg file:border-0 file:bg-surface file:px-3 file:py-1.5 file:text-sm file:text-brand" />
                <input type="date" value={kidneyDate} onChange={e => setKidneyDate(e.target.value)}
                  aria-label={t('تاريخ تحليل وظائف الكلى')}
                  className="rounded-lg border border-gray-200 px-3 py-2 text-sm" />
                <button type="button" disabled={!kidneyFile || busy}
                  className="rounded-lg bg-brand px-4 py-2 text-sm font-bold text-brand-contrast disabled:opacity-60"
                  onClick={async () => {
                    const fd = new FormData()
                    fd.append('file', kidneyFile)
                    if (kidneyDate) fd.append('test_date', kidneyDate)
                    const res = await fetch(`${API}/radiology-requests/${selected.id}/kidney-result`, {
                      method: 'POST', headers: { Authorization: `Bearer ${token}` }, body: fd })
                    const data = await res.json().catch(() => ({}))
                    if (res.ok) { showToast(t('رُفعت النتيجة — بانتظار مراجعة مختص المركز')); setKidneyFile(null); load() }
                    else showToast(data.message ? t(data.message) : t('حدث خطأ'), 'error')
                  }}>{t('رفع نتيجة وظائف الكلى')}</button>
              </div>
            )}
          </div>
        )}

        {/* ردّ المركز عند الاعتماد */}
        {selected.approval_notes && (
          <div className="bg-success-surface border border-line rounded-xl p-3 mb-3">
            <h4 className="text-xs font-semibold text-success mb-1.5">{t('ردّ المركز')}</h4>
            <p className="text-xs text-success">{selected.approval_notes}</p>
            {selected.approved_at && <p className="text-xs text-success mt-1">{t('اعتُمد في {date}', { date: new Date(selected.approved_at).toLocaleString(document.documentElement.lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn') })}</p>}
          </div>
        )}

        {/* وثيقة الطلب الأصلي */}
        {selected.request_doc_path && (
          <div className="bg-surface-2 rounded-xl border border-line p-3 mb-3 flex items-center gap-2">
            <Paperclip size={14} className="text-brand" />
            <a href={`/api/uploads/radiology_request_docs/${selected.request_doc_path}`} target="_blank" rel="noopener noreferrer"
              className="text-sm text-brand hover:underline font-medium">
              {selected.request_doc_name || t('وثيقة الطلب الأصلي')}
            </a>
          </div>
        )}

        {/* الصور المرفوعة */}
        {selected.image_paths?.length > 0 && (
          <div className="bg-white rounded-xl border border-gray-100 p-3 mb-3">
            <h4 className="text-xs font-semibold text-gray-600 mb-2 flex items-center gap-1"><Image size={13}/> {t('الصور المرفوعة ({count})', { count: selected.image_paths.length })}</h4>
            <div className="flex flex-wrap gap-2">
              {selected.image_paths.map((img, i) => (
                <a key={i} href={`/api/uploads/radiology_images/${img.path}`} target="_blank" rel="noopener noreferrer"
                  className="text-xs text-brand hover:underline bg-surface-2 px-2 py-1 rounded">
                  {img.name || t('صورة {number}', { number: i + 1 })}
                </a>
              ))}
            </div>
          </div>
        )}

        {/* التقرير */}
        {(selected.findings || selected.impression) && (
          <div className="bg-white rounded-xl border border-gray-100 p-4 mb-4">
            <h4 className="font-semibold text-gray-700 mb-2 flex items-center gap-2 text-sm"><FileText size={14}/>{' '}{t('تقرير الأشعة')}</h4>
            {selected.findings && <div className="mb-1 text-sm"><span className="text-gray-500 font-medium">{t('النتائج:')}{' '}</span>{selected.findings}</div>}
            {selected.impression && <div className="mb-1 text-sm"><span className="text-gray-500 font-medium">{t('التفسير:')}{' '}</span>{selected.impression}</div>}
            {selected.recommendation && <div className="text-sm"><span className="text-gray-500 font-medium">{t('التوصيات:')}{' '}</span>{selected.recommendation}</div>}
            {selected.report_file_name && (
              <a href={`/api/uploads/radiology_reports/${selected.report_file_path}`} target="_blank" rel="noopener noreferrer"
                className="inline-flex items-center gap-1 mt-2 text-xs text-brand hover:underline">
                <FileText size={12}/> {selected.report_file_name}
              </a>
            )}
          </div>
        )}

        {isPatient && selected.status === 'shared' && reviewed && !reviewed.has(selected.id) && (
          <ReviewForm entityType="radiology_request" entityId={selected.id} title="قيّم مركز الأشعة" />
        )}
        {isPatient && selected.status === 'shared' && reviewed?.has(selected.id) && (
          <p className="mt-3 text-sm font-semibold" style={{ color: 'var(--text-muted)' }}>
            {t('قيّمت هذه الخدمة — شكرًا لك.')}
          </p>
        )}

        {/* إجراءات */}
        <div className="flex flex-wrap gap-2 mt-2">
          {isAdmin && selected.status === 'requested' && (
            <>
              <button onClick={() => openApprove(selected)}
                className="flex items-center gap-1 bg-success-surface text-success border border-line hover:opacity-80 px-3 py-1.5 rounded-lg text-xs font-medium">
                <CheckCircle size={13}/>{t('اعتماد')}</button>
              <button onClick={() => { setActionModal({ type:'reject', request:selected }); setRejectReason('') }}
                className="flex items-center gap-1 bg-danger-surface text-danger border border-line hover:opacity-80 px-3 py-1.5 rounded-lg text-xs font-medium">
                <XCircle size={13}/>{t('رفض')}</button>
            </>
          )}
          {isAdmin && selected.review_state === 'needs_center_review' && (
            <button onClick={async () => {
              const res = await fetch(`${API}/radiology-requests/${selected.id}/answers/review`, {
                method: 'PUT', headers, body: JSON.stringify({ decision: 'accepted' }) })
              const data = await res.json().catch(() => ({}))
              if (res.ok) { showToast(t('سُجلت مراجعة الإجابات')); load() }
              else showToast(data.message ? t(data.message) : t('حدث خطأ'), 'error')
            }} className="flex items-center gap-1 bg-warning-surface text-warning border border-line hover:opacity-80 px-3 py-1.5 rounded-lg text-xs font-medium">
              {t('مراجعة إجابات ما قبل الفحص')}</button>
          )}
          {isAdmin && selected.status === 'requested' && (
            <button onClick={async () => {
              const note = window.prompt(t('ما البيانات المطلوب استكمالها؟'))
              if (!note) return
              const res = await fetch(`${API}/radiology-requests/${selected.id}/request-info`, {
                method: 'POST', headers, body: JSON.stringify({ note }) })
              if (res.ok) { showToast(t('أُرسل طلب الاستكمال للمريض')); load() }
            }} className="flex items-center gap-1 bg-surface-2 text-brand border border-line hover:opacity-80 px-3 py-1.5 rounded-lg text-xs font-medium">
              {t('طلب استكمال بيانات')}</button>
          )}
          {isAdmin && ['requested', 'approved'].includes(selected.status) && (
            <button onClick={() => { setActionModal({ type:'images', request:selected }); setImageFiles([]); setFacilityInput('') }}
              className="flex items-center gap-1 bg-surface-2 text-brand border border-line hover:opacity-80 px-3 py-1.5 rounded-lg text-xs font-medium">
              <Upload size={13}/>{t('رفع صور')}</button>
          )}
          {isAdmin && selected.status === 'images_uploaded' && (
            <button onClick={() => { setActionModal({ type:'report', request:selected }); setReportForm({facility:'',radiologist_name:'',findings:'',impression:'',recommendation:''}); setReportFile(null) }}
              className="flex items-center gap-1 bg-surface-2 text-brand border border-line hover:opacity-80 px-3 py-1.5 rounded-lg text-xs font-medium">
              <FileText size={13}/>{t('رفع تقرير')}</button>
          )}
          {isAdmin && selected.status === 'report_uploaded' && (
            <button onClick={() => handleShare(selected)} disabled={busy}
              className="flex items-center gap-1 bg-success-surface text-success border border-line hover:opacity-80 px-3 py-1.5 rounded-lg text-xs font-medium disabled:opacity-60">
              <Share2 size={13}/>{t('مشاركة وحفظ في السجل الطبي')}</button>
          )}
          {selected.shared_at && (
            <span className="text-xs text-gray-400">
              {t('شورك في {date}', { date: new Date(selected.shared_at).toLocaleDateString(document.documentElement.lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn') })}
            </span>
          )}
        </div>
          </div>
        )}
      </DetailDrawer>

      {/* Modals */}
      {actionModal && (
        <div className="fixed inset-0 bg-black/40 flex items-center justify-center z-[70] p-4">
          <div className="bg-white rounded-2xl shadow-xl p-6 w-full max-w-md max-h-[90dvh] overflow-y-auto">
            {actionModal.type === 'images' && (
              <>
                <h3 className="font-bold text-gray-900 mb-4">{t('رفع صور الأشعة')}</h3>
                <div className="mb-3">
                  <label className="block text-sm font-medium text-gray-700 mb-1">{t('المرفق / المركز')}</label>
                  <input className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-brand outline-none"
                    value={facilityInput} onChange={e => setFacilityInput(e.target.value)} placeholder={t('اسم المركز')} />
                </div>
                <div className="mb-4">
                  <label className="block text-sm font-medium text-gray-700 mb-1">{t('الصور *')}</label>
                  <input type="file" multiple accept=".jpg,.jpeg,.png,.dcm,.tiff,.tif"
                    onChange={e => setImageFiles(Array.from(e.target.files))}
                    className="w-full text-sm text-gray-500 file:ml-3 file:py-1.5 file:px-3 file:rounded-lg file:border-0 file:text-sm file:bg-surface-2 file:text-brand" />
                  {imageFiles.length > 0 && <p className="text-xs text-brand mt-1">{t('{count} ملف مختار', { count: imageFiles.length })}</p>}
                </div>
              </>
            )}
            {actionModal.type === 'report' && (
              <>
                <h3 className="font-bold text-gray-900 mb-4">{t('رفع تقرير الأشعة')}</h3>
                {['facility','radiologist_name','findings','impression','recommendation'].map(k => {
                  const labels = { facility:'المرفق', radiologist_name:'اسم الطبيب الشعاعي', findings:'النتائج', impression:'التفسير', recommendation:'التوصيات' }
                  const multiline = ['findings','impression','recommendation'].includes(k)
                  return (
                    <div key={k} className="mb-3">
                      <label className="block text-sm font-medium text-gray-700 mb-1">{t(labels[k])}</label>
                      {multiline
                        ? <textarea rows={2} className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-brand"
                            value={reportForm[k]} onChange={e => setReportForm(f=>({...f,[k]:e.target.value}))} />
                        : <input className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-brand"
                            value={reportForm[k]} onChange={e => setReportForm(f=>({...f,[k]:e.target.value}))} />
                      }
                    </div>
                  )
                })}
                <div className="mb-3">
                  <label className="block text-sm font-medium text-gray-700 mb-1">{t('ملف التقرير (اختياري)')}</label>
                  <input type="file" accept=".pdf,.jpg,.jpeg,.png"
                    onChange={e => setReportFile(e.target.files[0])}
                    className="w-full text-sm text-gray-500 file:ml-3 file:py-1.5 file:px-3 file:rounded-lg file:border-0 file:text-sm file:bg-surface-2 file:text-brand" />
                </div>
              </>
            )}
            {actionModal.type === 'approve' && (
              <>
                <h3 className="font-bold text-gray-900 mb-4">{t('اعتماد طلب الأشعة — ردّ المركز')}</h3>
                <div className="mb-3">
                  <label className="block text-sm font-medium text-gray-700 mb-1">{t('ميعاد الفحص')}</label>
                  <input type="datetime-local" className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-brand"
                    value={approveAppt} onChange={e => setApproveAppt(e.target.value)} />
                </div>
                <div className="mb-3">
                  <label className="block text-sm font-medium text-gray-700 mb-2">{t('قائمة تحضير المريض')}</label>
                  <div className="grid grid-cols-1 gap-2">
                    {[
                      'الصيام حسب تعليمات المركز',
                      'إزالة المعادن والمجوهرات',
                      'إحضار التحاليل السابقة',
                      'إبلاغ المركز بالحساسية من الصبغة',
                    ].map(item => (
                      <label key={item} className="flex items-center gap-2 text-sm text-gray-700">
                        <input type="checkbox" checked={approveChecklist.includes(item)}
                          onChange={e => setApproveChecklist(items => e.target.checked
                            ? [...items, item] : items.filter(x => x !== item))}
                          className="accent-brand" />
                        {t(item)}
                      </label>
                    ))}
                  </div>
                </div>
                <div className="mb-3">
                  <label className="block text-sm font-medium text-gray-700 mb-1">{t('تعليمات التجهيز (سطر لكل تعليمة)')}</label>
                  <textarea rows={3} className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-brand"
                    value={approvePrepText} onChange={e => setApprovePrepText(e.target.value)} placeholder={t('مثال: صيام 8 ساعات قبل الفحص')} />
                </div>
                <div className="mb-3">
                  <label className="block text-sm font-medium text-gray-700 mb-1">{t('السعر المؤكد بالجنيه')}</label>
                  <input type="number" min="0" className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-brand"
                    value={approvePrice} onChange={e => setApprovePrice(e.target.value)} placeholder={t('سعر المركز المعتمد')} />
                </div>
                <div className="mb-3">
                  <label className="block text-sm font-medium text-gray-700 mb-1">{t('صورة أو ملف تعليمات التحضير النهائية')}</label>
                  <input type="file" accept=".pdf,.jpg,.jpeg,.png,.webp"
                    onChange={e => setInstructionFile(e.target.files[0])}
                    className="w-full text-sm text-gray-500 file:ml-3 file:py-1.5 file:px-3 file:rounded-lg file:border-0 file:text-sm file:bg-surface-2 file:text-brand" />
                </div>
                <div className="mb-4">
                  <label className="block text-sm font-medium text-gray-700 mb-1">{t('ملاحظات الاعتماد (اختياري)')}</label>
                  <textarea rows={2} className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-brand"
                    value={approveNotes} onChange={e => setApproveNotes(e.target.value)} placeholder={t('ملاحظات الاعتماد (اختياري)...')} />
                </div>
              </>
            )}
            {actionModal.type === 'reject' && (
              <>
                <h3 className="font-bold text-gray-900 mb-4">{t('رفض طلب الأشعة')}</h3>
                <textarea rows={3} className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-red-400 mb-4"
                  value={rejectReason} onChange={e => setRejectReason(e.target.value)} placeholder={t('سبب الرفض...')} />
              </>
            )}
            <div className="flex gap-3 justify-end">
              <button onClick={() => setActionModal(null)} className="px-4 py-2 text-sm text-gray-600 hover:text-gray-800">{t('إلغاء')}</button>
              <button disabled={busy} onClick={
                actionModal.type === 'images' ? handleUploadImages :
                actionModal.type === 'report' ? handleUploadReport :
                actionModal.type === 'approve' ? handleApprove :
                handleReject
              }
                className="bg-brand hover:opacity-90 text-brand-contrast px-5 py-2 rounded-lg text-sm font-medium disabled:opacity-60">
                {busy ? t('جاري...') : t('تأكيد')}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
