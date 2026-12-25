import { useState, useEffect, useCallback, useMemo, useRef } from 'react'
import { useAuth } from '../contexts/AuthContext'
import { useLanguage } from '../contexts/LanguageContext'
import LocationBar from '../components/LocationBar'
import { DetailDrawer, OrdersHeader, StatusFilterBar, OrdersEmptyState, OrdersToast } from '../components/orders/OrdersUI'
import { ReviewForm, useReviewedIds } from '../components/ProviderReviews'
import { ExamAnswersView, ExamQuestionsForm, RequestInstructionsView, answersPayload, firstMissingQuestion } from '../components/LabImagingDictionary'
import DictionaryAutocomplete from '../components/orders/DictionaryAutocomplete'
import {
  LAB_CATEGORY_LABELS, labCategoryLabel, labDuplicateKey,
  labPreparation, sampleLabel, strictestPreparation,
} from '../lib/dictionaryOrders'
import { calcAge } from '../lib/age'
import { formatDistance } from '../lib/location'
import {
  FlaskConical, Plus, CheckCircle, XCircle, Upload, Bell,
  ChevronLeft, AlertTriangle, Clock, FileText,
  Building2, Home, Calendar, Paperclip, Info,
} from 'lucide-react'

const API = '/api'

const STATUS_CONFIG = {
  requested:        { label: 'بانتظار الاعتماد', color: 'bg-warning-surface text-warning', icon: Clock },
  approved:         { label: 'معتمد',             color: 'bg-info-surface text-info',       icon: CheckCircle },
  results_uploaded: { label: 'نتائج مرفوعة',     color: 'bg-surface-2 text-brand',         icon: Upload },
  completed:        { label: 'مكتمل',             color: 'bg-success-surface text-success', icon: CheckCircle },
  rejected:         { label: 'مرفوض',             color: 'bg-danger-surface text-danger',   icon: XCircle },
}

// ربط حالات الـAPI بالحالات الخمس الموحدة (قيم الـAPI لا تتغير).
// «مرفوض» حالة قائمة لا تنطبق على الخمس فتبقى شيبًا إضافيًا ظاهرًا.
const STATUS_GROUPS = {
  new: ['requested'],
  processing: ['approved'],
  ready: ['results_uploaded'],
  completed: ['completed'],
  rejected: ['rejected'],
}

const RESULT_STATUS = {
  normal:   { label: 'طبيعي',    color: 'text-success' },
  abnormal: { label: 'غير طبيعي', color: 'text-warning' },
  critical: { label: 'حرج',      color: 'text-danger' },
}

const CATEGORIES = ['hematology', 'chemistry', 'hormones', 'vitamins', 'immunology', 'microbiology', 'urine', 'stool', 'blood', 'culture', 'biochemistry', 'genetics', 'other']
const CATEGORY_LABELS = {
  blood: 'دم', urine: 'بول', culture: 'مزرعة', hormones: 'هرمونات',
  biochemistry: 'كيمياء حيوية', immunology: 'مناعة', genetics: 'جينات', other: 'أخرى',
}

const COMMON_TESTS = [
  { name: 'صورة دم كاملة CBC', category: 'blood' },
  { name: 'سكر صيام', category: 'biochemistry' },
  { name: 'وظائف الكبد', category: 'biochemistry' },
  { name: 'وظائف الكلى', category: 'biochemistry' },
  { name: 'تحليل البول', category: 'urine' },
  { name: 'كولسترول', category: 'biochemistry' },
  { name: 'هرمونات الغدة الدرقية', category: 'hormones' },
]

// التحضير من القاموس/البذرة/تعليمات المعمل — بلا صيام افتراضي
const parsePrep = (raw) => {
  if (!raw) return []
  try { const v = JSON.parse(raw); return Array.isArray(v) ? v : [String(v)] } catch { return [String(raw)] }
}

export default function LabRequestsPage() {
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
  const [labCenters, setLabCenters] = useState([])
  const [editingRequest, setEditingRequest] = useState(null)

  const isAdmin   = ['admin','super_admin','laboratory','lab'].includes(user?.user_type)
  const isPatient = user?.user_type === 'patient'
  const reviewed = useReviewedIds('lab_request')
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
      const res = await fetch(`${API}/lab-requests`, { headers })
      if (res.ok) setRequests(await res.json())
    } finally { setLoading(false) }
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
    fetch('/api/facilities?type=lab&per_page=100')
      .then(res => res.ok ? res.json() : null)
      .then(data => setLabCenters(data?.facilities || []))
      .catch(() => setLabCenters([]))
  }, [])

  const [centersNearest, setCentersNearest] = useState(false)
  const sortCentersByLocation = reading => {
    fetch(`/api/facilities?type=lab&per_page=100&nearest=1&lat=${reading.lat}&lng=${reading.lng}`)
      .then(res => res.ok ? res.json() : null)
      .then(data => { if (data?.facilities?.length) { setLabCenters(data.facilities); setCentersNearest(true) } })
      .catch(() => {})
  }

  const filtered = requests.filter(r => tab === 'all' || STATUS_GROUPS[tab]?.includes(r.status))
  const selected = requests.find(r => r.id === expanded) || null

  // ── نموذج الطلب ─────────────────────────────────────────
  const [form, setForm] = useState({
    urgency: 'routine', clinical_notes: '', ordering_doctor: '', patient_id: initialPatientId,
    lab_center_name: '', scheduled_datetime: '',
    home_collection: false,
    collection_address: '', collection_date: '', collection_time: '', collection_staff_name: '',
  })
  const [selectedTests, setSelectedTests] = useState([])
  const [testPreview, setTestPreview] = useState(null)
  const [addedNote, setAddedNote] = useState('')
  const [questionsByItem, setQuestionsByItem] = useState({})
  const labSearchRef = useRef(null)
  const [examAnswers, setExamAnswers] = useState({})
  const [requestDoc, setRequestDoc] = useState(null)
  const [preparationNotes, setPreparationNotes] = useState('')

  const prepSummary = strictestPreparation(selectedTests, labPreparation)
  const questionItems = useMemo(() => {
    const seen = new Set()
    return selectedTests.flatMap((test) => {
      const examId = test.test_id || 0
      if (seen.has(examId)) return []
      seen.add(examId)
      return [{ examId, name: test.name }]
    })
  }, [selectedTests])
  const patientContext = isPatient ? {
    gender: user?.profile?.gender || '',
    age: calcAge(user?.profile?.date_of_birth),
  } : {}
  const fetchLabTests = useCallback(async (query, signal) => {
    const res = await fetch(
      `/api/lab-tests/search?q=${encodeURIComponent(query)}`, { signal })
    if (!res.ok) throw new Error('lab search failed')
    const data = await res.json()
    return data.tests || []
  }, [])
  const previewTest = (row) => setTestPreview({
    name: row.name_ar, name_en: row.name_en, code: row.code,
    category: row.category || 'other', sample_type: row.sample_type,
    test_id: row.id, preparation: row.preparation || '',
    provider_offers: row.provider_offers || [], manual: false,
  })
  const previewFreeTest = (text) => setTestPreview({
    name: text || '', name_en: '', category: 'other',
    sample_type: '', test_id: null, preparation: '', manual: true,
  })
  const addTestEntry = (entry) => {
    if (!entry?.name.trim()) {
      showToast(t('اكتب اسم التحليل أولًا'), 'error'); return false
    }
    if (selectedTests.some(
      (test) => labDuplicateKey(test) === labDuplicateKey(entry))) {
      showToast(t('هذا التحليل مضاف بالفعل — المكرر غير مسموح'), 'error')
      return false
    }
    setSelectedTests(ts => [...ts, entry])
    setAddedNote(`${t('اتضاف')}: ${entry.name}`)
    return true
  }
  const addPreviewTest = () => {
    if (addTestEntry(testPreview)) {
      setTestPreview(null)
      labSearchRef.current?.focus()
    }
  }

  const removeTest = idx => setSelectedTests(ts => ts.filter((_, i) => i !== idx))

  const resetForm = () => {
    setSelectedTests([])
    setTestPreview(null); setAddedNote('')
    setExamAnswers({}); setQuestionsByItem({})
    setForm({ urgency:'routine', clinical_notes:'', ordering_doctor: '', patient_id:'', lab_center_name:'', scheduled_datetime:'', home_collection:false, collection_address:'', collection_date:'', collection_time:'', collection_staff_name:'' })
    setPreparationNotes('')
    setRequestDoc(null)
    setEditingRequest(null)
  }

  const startEdit = req => {
    setEditingRequest(req)
    setSelectedTests(req.tests?.length ? req.tests : [{ name: req.test_name, category: req.test_category || 'other' }])
    setExamAnswers({}); setTestPreview(null); setAddedNote('')
    setForm({
      urgency: req.urgency || 'routine', clinical_notes: req.clinical_notes || '',
      ordering_doctor: req.ordering_doctor || '', patient_id: req.patient_id || '',
      lab_center_name: req.lab_center_name || '', scheduled_datetime: req.scheduled_datetime?.slice(0, 16) || '',
      home_collection: !!req.home_collection, collection_address: req.collection_address || '',
      collection_date: req.collection_date || '', collection_time: req.collection_time || '',
      collection_staff_name: req.collection_staff_name || '',
    })
    setPreparationNotes(req.preparation_notes || '')
    setExpanded(null)
    setShowForm(true)
  }

  const deleteRequest = async req => {
    if (!window.confirm(t('هل تريد حذف طلب التحليل؟'))) return
    const res = await fetch(`${API}/lab-requests/${req.id}`, { method: 'DELETE', headers })
    const data = await res.json()
    if (res.ok) { showToast(t('تم حذف الطلب')); setExpanded(null); load() }
    else showToast(data.message ? t(data.message) : t('لا يمكن حذف الطلب'), 'error')
  }

  const submitRequest = async e => {
    e.preventDefault()
    const validTests = selectedTests.filter(t => t.name.trim())
    if (!validTests.length) { showToast(t('أدخل اسم تحليل واحد على الأقل'), 'error'); return }
    const keys = validTests.map(labDuplicateKey)
    if (new Set(keys).size !== keys.length) {
      showToast(t('هذا التحليل مضاف بالفعل — المكرر غير مسموح'), 'error'); return
    }
    const missing = firstMissingQuestion(
      questionItems, questionsByItem, examAnswers)
    if (missing) {
      showToast(`${t('أجب عن سؤال ما قبل الفحص')}: ${missing.question.question_ar}`, 'error')
      return
    }
    if (!isPatient && !form.patient_id) { showToast(t('يجب تحديد المريض من قائمة مرضاك'), 'error'); return }
    if (isDoctor) form.ordering_doctor = doctorLabel
    setBusy(true)
    try {
      const fd = new FormData()
      fd.append('test_name', validTests[0].name)
      fd.append('test_category', validTests[0].category)
      fd.append('tests_json', JSON.stringify(validTests))
      fd.append('answers_json', JSON.stringify(answersPayload(examAnswers, questionItems)))
      fd.append('preparation_notes', preparationNotes)
      Object.entries(form).forEach(([k, v]) => {
        if (k === 'home_collection') fd.append(k, v ? 'true' : 'false')
        else if (v) fd.append(k, v)
      })
      if (isPatient) fd.delete('patient_id')
      if (requestDoc) fd.append('request_doc', requestDoc)

      const res = await fetch(editingRequest ? `${API}/lab-requests/${editingRequest.id}` : `${API}/lab-requests`, {
        method: editingRequest ? 'PUT' : 'POST',
        ...(editingRequest ? { headers } : {}),
        ...(!editingRequest ? { headers: { Authorization: `Bearer ${token}` } } : {}),
        ...(editingRequest ? { body: JSON.stringify({
          tests: validTests, ...form, preparation_notes: preparationNotes,
          answers: answersPayload(examAnswers, questionItems),
        }) } : { body: fd }),
      })
      const data = await res.json()
      if (res.ok) {
        showToast(editingRequest ? t('تم تعديل طلب التحليل') : `${t('تم إرسال طلب التحليل بنجاح')} — ${t('رقم الطلب')} #${data.id}`)
        setShowForm(false)
        resetForm()
        load()
      } else showToast(data.message ? t(data.message) : t('حدث خطأ'), 'error')
    } finally { setBusy(false) }
  }

  // ── اعتماد ─────────────────────────────────────────────
  const [approveNotes, setApproveNotes] = useState('')
  const [approvePrepText, setApprovePrepText] = useState('')
  const [approvePrepNotes, setApprovePrepNotes] = useState('')
  const [approveAppt, setApproveAppt] = useState('')
  const [approvePrice, setApprovePrice] = useState('')
  const [instructionFile, setInstructionFile] = useState(null)
  const openApprove = (req) => {
    setActionModal({ type: 'approve', request: req })
    setApproveNotes('')
    setApprovePrepText(parsePrep(req.preparation_instructions).join('\n'))
    setApprovePrepNotes(req.preparation_notes || '')
    setApproveAppt(req.scheduled_datetime?.slice(0, 16) || '')
  }
  const handleApprove = async () => {
    setBusy(true)
    try {
      const res = await fetch(`${API}/lab-requests/${actionModal.request.id}/approve`, {
        method: 'PUT', headers, body: JSON.stringify({
          approval_notes: approveNotes,
          preparation_instructions: approvePrepText.split('\n').map(s => s.trim()).filter(Boolean),
          preparation_notes: approvePrepNotes,
          scheduled_datetime: approveAppt || null,
          price_egp: approvePrice === '' ? null : Number(approvePrice),
        }),
      })
      const data = await res.json()
      if (res.ok) {
        // تعليمات نهائية نص/ملف بعد التأكيد إن كتبها المركز
        if (approvePrepText.trim() || instructionFile) {
          const fd = new FormData()
          if (approvePrepText.trim()) fd.append('text', approvePrepText)
          if (instructionFile) fd.append('file', instructionFile)
          await fetch(`${API}/lab-requests/${actionModal.request.id}/instructions`, {
            method: 'POST', headers: { Authorization: `Bearer ${token}` }, body: fd,
          })
        }
        showToast(t('تم الاعتماد بنجاح')); setActionModal(null); load()
      }
      else showToast(data.message ? t(data.message) : t('حدث خطأ'), 'error')
    } finally { setBusy(false) }
  }

  // ── رفض ─────────────────────────────────────────────────
  const [rejectReason, setRejectReason] = useState('')
  const handleReject = async () => {
    setBusy(true)
    try {
      const res = await fetch(`${API}/lab-requests/${actionModal.request.id}/reject`, {
        method: 'PUT', headers, body: JSON.stringify({ rejection_reason: rejectReason }),
      })
      const data = await res.json()
      if (res.ok) { showToast(t('تم الرفض')); setActionModal(null); load() }
      else showToast(data.message ? t(data.message) : t('حدث خطأ'), 'error')
    } finally { setBusy(false) }
  }

  // ── رفع النتائج ─────────────────────────────────────────
  const [resultForm, setResultForm] = useState({
    lab_name:'', result_value:'', result_unit:'', reference_range:'',
    result_status:'normal', result_interpretation:'',
  })
  const [resultFile, setResultFile] = useState(null)

  const handleUploadResults = async () => {
    setBusy(true)
    try {
      const fd = new FormData()
      Object.entries(resultForm).forEach(([k,v]) => fd.append(k, v))
      if (resultFile) fd.append('result_file', resultFile)
      const res = await fetch(`${API}/lab-requests/${actionModal.request.id}/results`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` },
        body: fd,
      })
      const data = await res.json()
      if (res.ok) { showToast(t('تم رفع النتائج بنجاح')); setActionModal(null); load() }
      else showToast(data.message ? t(data.message) : t('حدث خطأ'), 'error')
    } finally { setBusy(false) }
  }

  // ── إشعار ───────────────────────────────────────────────
  const handleNotify = async req => {
    setBusy(true)
    try {
      const res = await fetch(`${API}/lab-requests/${req.id}/notify`, {
        method: 'POST', headers,
      })
      const data = await res.json()
      if (res.ok) { showToast(t('تم إرسال الإشعارات وحفظها في السجل الطبي')); load() }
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
    const cfg = { emergency:'bg-danger-surface text-danger font-bold', urgent:'bg-danger-surface text-danger', routine:'bg-surface-2 text-ink-muted' }
    const lbl = { emergency:'طارئ', urgent:'عاجل', routine:'روتيني' }
    return <span className={`text-xs px-2 py-0.5 rounded-full ${cfg[urgency]||cfg.routine}`}>{t(lbl[urgency]||urgency)}</span>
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
        icon={FlaskConical}
        title={t('طلبات التحاليل المخبرية')}
        description={t('إدارة طلبات التحاليل ونتائجها')}
        actionLabel={t('طلب تحليل جديد')}
        onAction={() => setShowForm(true)}
      />

      {/* نموذج الطلب — يفتح في اللوحة العائمة بدل كارت داخل الصفحة */}
      <DetailDrawer
        open={showForm}
        onClose={() => { setShowForm(false); resetForm() }}
        title={editingRequest ? t('تعديل طلب التحليل') : t('طلب تحليل جديد')}
      >
          <form onSubmit={submitRequest} className="space-y-5">

            {/* قاموس الطلبات: شريط بحث وإضافة فوق التحاليل المضافة */}
            <div className="min-w-0">
              <label className="mb-2 block text-sm font-medium text-ink">
                {t('التحاليل المطلوبة *')}
              </label>
              <DictionaryAutocomplete ref={labSearchRef}
                label="ابحث عن تحليل وأضفه"
                placeholder="ابحث عن تحليل بالعربي أو الإنجليزية"
                fetchItems={fetchLabTests}
                getBadges={(row) => [
                  t(labCategoryLabel(row.category)),
                  `${t('العينة')}: ${t(sampleLabel(row.sample_type))}`,
                  t(labPreparation(row).text),
                ]}
                selected={testPreview}
                selectedTitle="معاينة التحليل قبل الإضافة"
                onChangeSelected={() => setTestPreview(null)}
                onSelect={previewTest}
                onFreeText={previewFreeTest}
                freeTextLabel="مش موجود في القائمة — كتابة حرة"
                renderSelected={(m) => (
                  <div className="mt-2 min-w-0 space-y-2">
                    <p className="font-bold text-ink">
                      {m.name}{' '}
                      {m.name_en && <span dir="ltr" className="text-ink-muted">{m.name_en}</span>}
                    </p>
                    <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                      <label className="text-xs font-bold text-ink">
                        {t('اسم التحليل *')}
                        <input value={m.name}
                          onChange={e => setTestPreview(p => ({ ...p, name: e.target.value }))}
                          className="mt-1 min-h-11 w-full min-w-0 rounded-lg border border-line bg-surface px-3 py-2 text-sm" />
                      </label>
                      <label className="text-xs font-bold text-ink">
                        {t('التصنيف')}
                        <select value={m.category}
                          onChange={e => setTestPreview(p => ({ ...p, category: e.target.value }))}
                          className="mt-1 min-h-11 w-full min-w-0 rounded-lg border border-line bg-surface px-3 py-2 text-sm">
                          {CATEGORIES.map(c => (
                            <option key={c} value={c}>
                              {t(LAB_CATEGORY_LABELS[c] || CATEGORY_LABELS[c] || c)}
                            </option>
                          ))}
                        </select>
                      </label>
                    </div>
                    <p className="flex flex-wrap gap-1 text-xs text-ink-muted">
                      <span className="rounded-full bg-surface-2 px-2 py-0.5 font-bold">
                        {t('التصنيف')}: {t(labCategoryLabel(m.category))}
                      </span>
                      <span className="rounded-full bg-surface-2 px-2 py-0.5 font-bold">
                        {t('العينة')}: {t(sampleLabel(m.sample_type))}
                      </span>
                      <span className="rounded-full bg-warning-surface px-2 py-0.5 font-bold text-warning">
                        {t('التحضير')}: {t(labPreparation(m).text)}
                      </span>
                    </p>
                    {(m.provider_offers || []).map((offer, i) => (
                      <p key={i} className="text-xs font-bold text-brand">
                        {offer.provider_name}{offer.city ? ` (${offer.city})` : ''}:{' '}
                        {offer.price_egp != null
                          ? `${offer.price_egp} ${t('جنيه')}`
                          : t('السعر يحدد عند الطلب')}
                      </p>
                    ))}
                    <button type="button" onClick={addPreviewTest}
                      className="min-h-11 w-full rounded-xl bg-brand px-4 py-2 text-sm font-bold text-brand-contrast">
                      {t('إضافة التحليل إلى الطلب')}
                    </button>
                  </div>
                )} />
              <div className="mt-2 flex flex-wrap gap-2">
                {COMMON_TESTS.map(test => (
                  <button key={test.name} type="button"
                    onClick={() => addTestEntry({
                      name: test.name, category: test.category,
                      manual: true,
                    })}
                    className="min-h-11 rounded-full border border-line bg-surface-2 px-3 py-1 text-xs font-bold text-brand">
                    + {t(test.name)}
                  </button>
                ))}
              </div>
              {addedNote && (
                <p role="status" className="mt-2 rounded-xl bg-success-surface p-2 text-sm font-bold text-success">
                  ✓ {addedNote}
                </p>
              )}
              {selectedTests.length > 0 && (
                <div className="mt-3 space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <h4 className="text-sm font-black text-ink">
                      {t('التحاليل المضافة')} ({selectedTests.length})
                    </h4>
                    <button type="button"
                      onClick={() => {
                        if (!window.confirm(t('حذف الكل؟ ستُحذف كل التحاليل المضافة من القائمة.'))) return
                        setSelectedTests([]); setAddedNote('')
                      }}
                      aria-label={t('حذف الكل')}
                      className="min-h-11 rounded-lg border border-line px-3 text-xs font-bold text-danger">
                      {t('حذف الكل')}
                    </button>
                  </div>
                  {selectedTests.map((test, i) => (
                    <div key={`${labDuplicateKey(test)}-${i}`}
                      className="min-w-0 rounded-xl border border-line bg-surface-2 p-3">
                      <div className="flex items-start justify-between gap-2">
                        <p className="min-w-0 font-bold text-ink">
                          {test.name}{' '}
                          {test.name_en && <span dir="ltr" className="text-ink-muted">{test.name_en}</span>}
                        </p>
                        <button type="button" onClick={() => removeTest(i)}
                          aria-label={t('حذف التحليل')}
                          className="flex min-h-11 shrink-0 items-center gap-1 rounded-lg border border-line bg-surface px-2 text-xs font-bold text-danger">
                          <XCircle size={14} /> {t('حذف')}
                        </button>
                      </div>
                      <p className="mt-1 flex flex-wrap gap-1 text-xs text-ink-muted">
                        <span className="rounded-full bg-surface px-2 py-0.5 font-bold">
                          {t(labCategoryLabel(test.category))}
                        </span>
                        <span className="rounded-full bg-surface px-2 py-0.5 font-bold">
                          {t('العينة')}: {t(sampleLabel(test.sample_type))}
                        </span>
                        <span className="rounded-full bg-warning-surface px-2 py-0.5 font-bold text-warning">
                          {t('التحضير')}: {t(labPreparation(test).text)}
                        </span>
                        {test.manual && (
                          <span className="rounded-full bg-surface px-2 py-0.5 font-bold">
                            {t('كتابة حرة — يراجعه المعمل')}
                          </span>
                        )}
                      </p>
                    </div>
                  ))}
                  {prepSummary && (
                    <div className="rounded-xl border border-line bg-warning-surface p-3">
                      <h4 className="flex items-center gap-1 text-sm font-black text-warning">
                        <Info size={15} /> {t('أشد تحضير في القائمة')}
                      </h4>
                      <p className="mt-1 text-sm font-bold text-warning">
                        {prepSummary.strictest.name}: {t(prepSummary.strictest.text)}
                      </p>
                      <ul className="mt-1 list-disc ps-5 text-sm text-warning">
                        {prepSummary.texts.map((text) => (
                          <li key={text}>{t(text)}</li>
                        ))}
                      </ul>
                      <p className="mt-1 text-xs text-warning">
                        {t('تعليمات المعمل النهائية تؤكد التحضير قبل الموعد')}
                      </p>
                    </div>
                  )}
                  <button type="button"
                    onClick={() => labSearchRef.current?.focus()}
                    className="min-h-11 w-full rounded-xl border border-line bg-surface px-4 py-2 text-sm font-bold text-brand">
                    + {t('إضافة تحليل آخر')}
                  </button>
                </div>
              )}
            </div>
            <ExamQuestionsForm kind="lab" items={questionItems}
              answers={examAnswers} setAnswers={setExamAnswers}
              patientContext={patientContext}
              onQuestionsLoaded={setQuestionsByItem} />

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              {/* الأولوية */}
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">{t('الأولوية')}</label>
                <select className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-brand"
                  value={form.urgency} onChange={e => setForm(f => ({...f, urgency: e.target.value}))}>
                  <option value="routine">{t('روتيني')}</option>
                  <option value="urgent">{t('عاجل')}</option>
                  <option value="emergency">{t('طارئ')}</option>
                </select>
              </div>

              {/* مركز التحاليل */}
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1 flex items-center gap-1"><Building2 size={13}/>{' '}{t('مركز التحاليل')}</label>
                <div className="mb-2"><LocationBar onCoords={sortCentersByLocation} /></div>
                <select className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-brand"
                  value={form.lab_center_name} onChange={e => setForm(f=>({...f, lab_center_name: e.target.value}))}>
                  <option value="">{t('-- اختر مركزاً --')}</option>
                  {labCenters.map(c => <option key={c.id} value={c.name_ar}>{c.name_ar}{c.city ? ` — ${c.city}` : ''}{c.distance_km != null ? ` · ${formatDistance(c.distance_km, t)}` : centersNearest ? ` · ${t('المسافة غير محددة — العنوان فقط')}` : ''}</option>)}
                </select>
                <p className="text-xs mt-1" style={{ color: 'var(--text-muted)' }}>{t('الدليل الطبي للتواصل فقط — الطلب يصل لجهة مسجلة معتمدة تستقبل الطلبات على صحتي.')}</p>
              </div>

              {/* موعد التحليل */}
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1 flex items-center gap-1"><Calendar size={13}/>{' '}{t('موعد التحليل')}</label>
                <input type="datetime-local" className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-brand"
                  value={form.scheduled_datetime} onChange={e => setForm(f=>({...f, scheduled_datetime: e.target.value}))} />
              </div>

              {/* الطبيب الآمر */}
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">{t('الطبيب الآمر')}</label>
                <input readOnly={isDoctor} className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm bg-slate-50 focus:outline-none focus:ring-2 focus:ring-brand"
                  value={form.ordering_doctor} onChange={e => setForm(f => ({...f, ordering_doctor: e.target.value}))} placeholder={t('اسم الطبيب')} />
              </div>

              {!isPatient && (
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">{t('المريض *')}</label>
                  {isDoctor ? <select required value={form.patient_id} className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-brand" onChange={e => setForm(f => ({...f, patient_id: e.target.value}))}><option value="">{t('-- اختر مريضًا من مرضاك --')}</option>{doctorPatients.map(patient => <option key={patient.id} value={patient.id}>{patient.full_name} · {patient.medical_number} · {patient.phone}</option>)}</select> : <input required type="number" className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-brand" value={form.patient_id} onChange={e => setForm(f => ({...f, patient_id: e.target.value}))} />}
                </div>
              )}
            </div>

            {/* ملاحظات سريرية */}
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">{t('ملاحظات سريرية')}</label>
              <textarea rows={2} className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-brand"
                value={form.clinical_notes} onChange={e => setForm(f => ({...f, clinical_notes: e.target.value}))} placeholder={t('معلومات إضافية للمختبر...')} />
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">{t('ملاحظات التحضير الخاصة')}</label>
              <textarea rows={2} className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-brand"
                value={preparationNotes} onChange={e => setPreparationNotes(e.target.value)}
                placeholder={t('مثال: أوقف الدواء حسب تعليمات الطبيب...')} />
            </div>

            {/* وثيقة الطلب */}
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1 flex items-center gap-1">
                <Paperclip size={13}/>{t('وثيقة الطلب الأصلي (اختياري)')}</label>
              <input type="file" accept=".pdf,.jpg,.jpeg,.png"
                onChange={e => setRequestDoc(e.target.files[0])}
                className="w-full text-sm text-gray-500 file:ml-3 file:py-1.5 file:px-3 file:rounded-lg file:border-0 file:text-sm file:bg-surface-2 file:text-brand hover:file:opacity-80" />
              {requestDoc && <p className="text-xs text-brand mt-1">✓ {requestDoc.name}</p>}
            </div>

            {/* التحصيل المنزلي */}
            <div className="border border-line rounded-xl p-4 bg-surface-2/50">
              <label className="flex items-center gap-2 cursor-pointer">
                <input type="checkbox" checked={form.home_collection}
                  onChange={e => setForm(f=>({...f, home_collection: e.target.checked}))}
                  className="w-4 h-4 rounded text-brand" />
                <span className="font-medium text-brand flex items-center gap-1.5 text-sm">
                  <Home size={15}/>{t('التحصيل المنزلي (إرسال فني للمنزل)')}</span>
              </label>
              {form.home_collection && (
                <div className="mt-3 grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div className="sm:col-span-2">
                    <label className="block text-xs font-medium text-gray-600 mb-1">{t('العنوان *')}</label>
                    <input className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-brand outline-none"
                      value={form.collection_address} onChange={e => setForm(f=>({...f, collection_address:e.target.value}))} placeholder={t('العنوان الكامل للمنزل')} />
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-gray-600 mb-1">{t('التاريخ المفضّل *')}</label>
                    <input type="date" className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-brand outline-none"
                      value={form.collection_date} onChange={e => setForm(f=>({...f, collection_date:e.target.value}))} />
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-gray-600 mb-1">{t('الوقت المفضّل *')}</label>
                    <select className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-brand outline-none"
                      value={form.collection_time} onChange={e => setForm(f=>({...f, collection_time:e.target.value}))}>
                      <option value="">{t('-- اختر وقتاً --')}</option>
                      {['07:00','08:00','09:00','10:00','11:00','12:00','13:00','14:00','15:00','16:00'].map(t =>
                        <option key={t} value={t}>{t}</option>
                      )}
                    </select>
                  </div>
                </div>
              )}
            </div>

            <div className="flex gap-3 justify-end">
              <button type="button" onClick={() => { setShowForm(false); resetForm() }} className="px-4 py-2 text-sm text-gray-600 hover:text-gray-800">{t('إلغاء')}</button>
              <button type="submit" disabled={busy} className="bg-brand hover:opacity-90 text-brand-contrast px-6 py-2 rounded-lg text-sm font-medium disabled:opacity-60">
                {busy ? t('جاري الإرسال...') : t('إرسال الطلب')}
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
          icon={FlaskConical}
          text={t('لا توجد طلبات')}
          actionLabel={t('طلب تحليل جديد')}
          onAction={() => setShowForm(true)}
        />
      ) : (
        <div className="space-y-3">
          {filtered.map(req => (
            <div key={req.id} className="bg-white rounded-2xl shadow-sm border border-gray-100 overflow-hidden">
              <div className="flex items-center justify-between p-4 cursor-pointer hover:bg-surface-2 transition-colors"
                onClick={() => setExpanded(req.id)}>
                <div className="flex items-center gap-3">
                  <div className="bg-surface-2 text-brand p-2 rounded-lg"><FlaskConical size={18} /></div>
                  <div>
                    <p className="font-semibold text-gray-800">{req.test_name} <span className="text-xs text-gray-400">#{req.id}</span></p>
                    {req.patient_name && <p className="text-xs text-gray-500">{t('المريض: {name}', { name: req.patient_name })}</p>}
                    <p className="text-xs text-gray-500">
                      {t(CATEGORY_LABELS[req.test_category] || req.test_category)}
                      {req.lab_center_name && <> · {req.lab_center_name}</>}
                      {req.home_collection && <> · <span className="text-brand">{t('تحصيل منزلي')}</span></>}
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
        title={selected ? `${selected.test_name} #${selected.id}` : ''}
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
        {/* تفاصيل */}
        <div className="grid grid-cols-2 md:grid-cols-3 gap-3 mb-3 text-sm">
          {selected.ordering_doctor && <div><span className="text-gray-500">{t('الطبيب:')}{' '}</span><span className="font-medium">{selected.ordering_doctor}</span></div>}
          {selected.lab_center_name && <div><span className="text-gray-500">{t('المركز:')}{' '}</span><span className="font-medium">{selected.lab_center_name}</span></div>}
          {selected.lab_name && <div><span className="text-gray-500">{t('المختبر:')}{' '}</span><span className="font-medium">{selected.lab_name}</span></div>}
          {selected.scheduled_datetime && <div><span className="text-gray-500">{t('الموعد:')}{' '}</span><span className="font-medium">{new Date(selected.scheduled_datetime).toLocaleString(document.documentElement.lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn')}</span></div>}
          {selected.clinical_notes && <div className="col-span-2"><span className="text-gray-500">{t('ملاحظات:')}{' '}</span><span>{selected.clinical_notes}</span></div>}
          {selected.rejection_reason && <div className="col-span-2 text-red-600"><span className="font-medium">{t('سبب الرفض:')}{' '}</span>{selected.rejection_reason}</div>}
        </div>

        {/* تحاليل متعددة */}
        {selected.tests?.length > 0 && (
          <div className="mb-3 rounded-xl border border-line bg-surface p-3">
            <h4 className="mb-2 text-xs font-semibold text-ink">{t('التحاليل المطلوبة ({count})', { count: selected.tests.length })}</h4>
            <div className="grid gap-2">
              {selected.tests.map((test, i) => (
                <div key={i} className="min-w-0 rounded-lg bg-surface-2 p-2 text-xs text-ink">
                  <b>{test.name}</b>
                  {test.name_en && <span dir="ltr" className="text-ink-muted"> {test.name_en}</span>}
                  <span className="block text-ink-muted">
                    {t(labCategoryLabel(test.category))} · {t('العينة')}: {t(sampleLabel(test.sample_type))} · {t(labPreparation(test).text)}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}
        <ExamAnswersView answers={selected.exam_answers} />

        <RequestInstructionsView request={selected} token={token} />
        {selected.confirmed_price_egp != null && (
          <p className="mb-3 text-sm font-bold text-brand">
            {t('السعر المؤكد من المعمل')}: {selected.confirmed_price_egp} {t('جنيه')}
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
                  const res = await fetch(`${API}/lab-requests/${selected.id}/complete-info`, { method: 'POST', headers })
                  if (res.ok) { showToast(t('أُرسل الاستكمال لمراجعة المركز')); load() }
                }}>{t('استكملت البيانات — أرسل للمراجعة')}</button>
            )}
          </div>
        )}

        {/* تعليمات التحضير المبدئية — تختفي بعد تعليمات المركز النهائية */}
        {!selected.final_instruction && selected.preparation_instructions && (() => {
          try {
            const instr = JSON.parse(selected.preparation_instructions)
            return instr.length > 0 ? (
              <div className="bg-amber-50 border border-amber-100 rounded-xl p-3 mb-3">
                <h4 className="text-xs font-semibold text-amber-800 mb-1.5 flex items-center gap-1"><Info size={12}/>{' '}{t('تعليمات مبدئية — التعليمات النهائية بتيجي من المركز')}</h4>
                <ul className="text-xs text-amber-700 space-y-0.5">
                  {instr.map((p, i) => <li key={i}>• {t(p)}</li>)}
                </ul>
              </div>
            ) : null
          } catch { return null }
        })()}

        {/* ردّ المعمل عند الاعتماد */}
        {selected.approval_notes && (
          <div className="bg-success-surface border border-line rounded-xl p-3 mb-3">
            <h4 className="text-xs font-semibold text-success mb-1.5">{t('ردّ المعمل')}</h4>
            <p className="text-xs text-success">{selected.approval_notes}</p>
            {selected.approved_at && <p className="text-xs text-success mt-1">{t('اعتُمد في {date}', { date: new Date(selected.approved_at).toLocaleString(document.documentElement.lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn') })}</p>}
          </div>
        )}

        {/* وثيقة الطلب */}
        {selected.request_doc_path && (
          <div className="bg-surface-2 border border-line rounded-xl p-3 mb-3 flex items-center gap-2">
            <Paperclip size={14} className="text-brand"/>
            <a href={`/api/uploads/lab_request_docs/${selected.request_doc_path}`} target="_blank" rel="noopener noreferrer"
              className="text-sm text-brand hover:underline font-medium">
              {selected.request_doc_name || t('وثيقة الطلب الأصلي')}
            </a>
          </div>
        )}

        {/* تحصيل منزلي */}
        {selected.home_collection && (
          <div className="bg-surface-2 border border-line rounded-xl p-3 mb-3">
            <h4 className="text-xs font-semibold text-ink mb-1.5 flex items-center gap-1"><Home size={12}/>{' '}{t('تفاصيل التحصيل المنزلي')}</h4>
            <div className="text-xs text-ink-muted space-y-0.5">
              {selected.collection_address && <p>{t('العنوان: {address}', { address: selected.collection_address })}</p>}
              {selected.collection_date && <p>{t('التاريخ: {date}', { date: selected.collection_date })}</p>}
              {selected.collection_time && <p>{t('الوقت: {time}', { time: selected.collection_time })}</p>}
              {selected.collection_staff_name && <p>{t('الفني المعيَّن: {name}', { name: selected.collection_staff_name })}</p>}
            </div>
          </div>
        )}

        {/* النتائج */}
        {selected.result_value && (
          <div className="bg-white rounded-xl border border-gray-100 p-4 mb-3">
            <h4 className="font-semibold text-gray-700 mb-2 text-sm flex items-center gap-1"><FileText size={13}/>{' '}{t('النتائج')}</h4>
            <div className="grid grid-cols-2 gap-2 text-sm">
              <div><span className="text-gray-500">{t('القيمة:')}{' '}</span>
                <span className={`font-medium ${RESULT_STATUS[selected.result_status]?.color || ''}`}>
                  {selected.result_value} {selected.result_unit || ''}
                </span>
              </div>
              {selected.reference_range && <div><span className="text-gray-500">{t('المرجع:')}{' '}</span><span>{selected.reference_range}</span></div>}
              {selected.result_status && <div><span className="text-gray-500">{t('الحالة:')}{' '}</span>
                <span className={`font-medium ${RESULT_STATUS[selected.result_status]?.color || ''}`}>{t(RESULT_STATUS[selected.result_status]?.label || selected.result_status)}</span>
              </div>}
              {selected.result_interpretation && <div className="col-span-2"><span className="text-gray-500">{t('التفسير:')}{' '}</span><span>{selected.result_interpretation}</span></div>}
            </div>
            {selected.result_file_name && (
              <a href={`/api/uploads/lab_results/${selected.result_file_path}`} target="_blank" rel="noopener noreferrer"
                className="inline-flex items-center gap-1 mt-2 text-xs text-brand hover:underline">
                <FileText size={12}/> {selected.result_file_name}
              </a>
            )}
          </div>
        )}

        {isPatient && selected.status === 'completed' && reviewed && !reviewed.has(selected.id) && (
          <ReviewForm entityType="lab_request" entityId={selected.id} title="قيّم المعمل" />
        )}
        {isPatient && selected.status === 'completed' && reviewed?.has(selected.id) && (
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
              const res = await fetch(`${API}/lab-requests/${selected.id}/answers/review`, {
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
              const res = await fetch(`${API}/lab-requests/${selected.id}/request-info`, {
                method: 'POST', headers, body: JSON.stringify({ note }) })
              if (res.ok) { showToast(t('أُرسل طلب الاستكمال للمريض')); load() }
            }} className="flex items-center gap-1 bg-surface-2 text-brand border border-line hover:opacity-80 px-3 py-1.5 rounded-lg text-xs font-medium">
              {t('طلب استكمال بيانات')}</button>
          )}
          {isAdmin && selected.status === 'approved' && (
            <button onClick={() => { setActionModal({ type:'results', request:selected }); setResultForm({lab_name:'',result_value:'',result_unit:'',reference_range:'',result_status:'normal',result_interpretation:''}); setResultFile(null) }}
              className="flex items-center gap-1 bg-surface-2 text-brand border border-line hover:opacity-80 px-3 py-1.5 rounded-lg text-xs font-medium">
              <Upload size={13}/>{t('رفع النتائج')}</button>
          )}
          {isAdmin && selected.status === 'results_uploaded' && (
            <button onClick={() => handleNotify(selected)} disabled={busy}
              className="flex items-center gap-1 bg-surface-2 text-brand border border-line hover:opacity-80 px-3 py-1.5 rounded-lg text-xs font-medium disabled:opacity-60">
              <Bell size={13}/>{t('إشعار وحفظ في السجل الطبي')}</button>
          )}
          {selected.notified_at && <span className="text-xs text-gray-400">{t('أُشعر في {date}', { date: new Date(selected.notified_at).toLocaleDateString(document.documentElement.lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn') })}</span>}
        </div>
          </div>
        )}
      </DetailDrawer>

      {/* Modals */}
      {actionModal && (
        <div className="fixed inset-0 bg-black/40 flex items-center justify-center z-[70] p-4">
          <div className="bg-white rounded-2xl shadow-xl p-6 w-full max-w-md max-h-[90dvh] overflow-y-auto">
            {actionModal.type === 'approve' && (
              <>
                <h3 className="font-bold text-gray-900 mb-4">{t('اعتماد طلب التحليل — ردّ المعمل')}</h3>
                <div className="mb-3">
                  <label className="block text-sm font-medium text-gray-700 mb-1">{t('ميعاد التحليل')}</label>
                  <input type="datetime-local" className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-brand"
                    value={approveAppt} onChange={e => setApproveAppt(e.target.value)} />
                </div>
                <div className="mb-3">
                  <label className="block text-sm font-medium text-gray-700 mb-1">{t('تعليمات التجهيز (سطر لكل تعليمة)')}</label>
                  <textarea rows={3} className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-brand"
                    value={approvePrepText} onChange={e => setApprovePrepText(e.target.value)} placeholder={t('مثال:\nصيام 8 ساعات قبل التحليل\nأحضر بطاقة الهوية')} />
                </div>
                <div className="mb-3">
                  <label className="block text-sm font-medium text-gray-700 mb-1">{t('ملاحظات تحضير إضافية')}</label>
                  <textarea rows={2} className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-brand"
                    value={approvePrepNotes} onChange={e => setApprovePrepNotes(e.target.value)} placeholder={t('ملاحظات تحضير إضافية...')} />
                </div>
                <div className="mb-3">
                  <label className="block text-sm font-medium text-gray-700 mb-1">{t('السعر المؤكد بالجنيه')}</label>
                  <input type="number" min="0" className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-brand"
                    value={approvePrice} onChange={e => setApprovePrice(e.target.value)} placeholder={t('سعر المعمل المعتمد')} />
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
                <h3 className="font-bold text-gray-900 mb-4">{t('رفض طلب التحليل')}</h3>
                <textarea rows={3} className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-red-400 mb-4"
                  value={rejectReason} onChange={e => setRejectReason(e.target.value)} placeholder={t('سبب الرفض...')} />
              </>
            )}
            {actionModal.type === 'results' && (
              <>
                <h3 className="font-bold text-gray-900 mb-4">{t('رفع نتائج التحليل')}</h3>
                {[
                  ['lab_name','اسم المختبر'],['result_value','قيمة النتيجة'],
                  ['result_unit','الوحدة'],['reference_range','النطاق الطبيعي'],
                ].map(([k, lbl]) => (
                  <div key={k} className="mb-3">
                    <label className="block text-sm font-medium text-gray-700 mb-1">{t(lbl)}</label>
                    <input className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-brand"
                      value={resultForm[k]} onChange={e => setResultForm(f=>({...f,[k]:e.target.value}))} />
                  </div>
                ))}
                <div className="mb-3">
                  <label className="block text-sm font-medium text-gray-700 mb-1">{t('حالة النتيجة')}</label>
                  <select className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-brand"
                    value={resultForm.result_status} onChange={e => setResultForm(f=>({...f,result_status:e.target.value}))}>
                    <option value="normal">{t('طبيعي')}</option>
                    <option value="abnormal">{t('غير طبيعي')}</option>
                    <option value="critical">{t('حرج')}</option>
                  </select>
                </div>
                <div className="mb-3">
                  <label className="block text-sm font-medium text-gray-700 mb-1">{t('التفسير')}</label>
                  <textarea rows={2} className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-brand"
                    value={resultForm.result_interpretation} onChange={e => setResultForm(f=>({...f,result_interpretation:e.target.value}))} />
                </div>
                <div className="mb-4">
                  <label className="block text-sm font-medium text-gray-700 mb-1">{t('ملف النتائج (اختياري)')}</label>
                  <input type="file" accept=".pdf,.jpg,.jpeg,.png"
                    onChange={e => setResultFile(e.target.files[0])}
                    className="w-full text-sm text-gray-500 file:ml-3 file:py-1.5 file:px-3 file:rounded-lg file:border-0 file:text-sm file:bg-surface-2 file:text-brand" />
                </div>
              </>
            )}
            <div className="flex gap-3 justify-end">
              <button onClick={() => setActionModal(null)} className="px-4 py-2 text-sm text-gray-600 hover:text-gray-800">{t('إلغاء')}</button>
              <button disabled={busy} onClick={
                actionModal.type === 'approve' ? handleApprove :
                actionModal.type === 'reject'  ? handleReject  :
                handleUploadResults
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
