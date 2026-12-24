/**
 * MedicationOrderPage — طلب أدوية من الصيدلية (Sprint X Feature 3)
 * ثلاثة خيارات:
 *   1. رفع وصفة ورقية (صورة)
 *   2. إدخال يدوي للأدوية
 *   3. اختيار من وصفات الطبيب في المنصة
 */
import { useCallback, useRef, useState, useEffect } from 'react'
import { useAuth } from '../contexts/AuthContext'
import { useLanguage } from '../contexts/LanguageContext'
import PharmacyPicker from '../components/PharmacyPicker'
import DictionaryAutocomplete from '../components/orders/DictionaryAutocomplete'
import { drugBadges } from '../components/DrugDictionarySearch'
import { referenceDose, routeLabel } from '../lib/dictionaryOrders'
import { calcAge } from '../lib/age'
import { DetailDrawer, OrdersHeader, StatusFilterBar, OrdersEmptyState, OrdersToast } from '../components/orders/OrdersUI'
import { ReviewForm, useReviewedIds } from '../components/ProviderReviews'
import {
  ShoppingBag, Plus, Upload, FileText, Pill, Building2,
  ChevronLeft, CheckCircle, Clock, XCircle, Trash2, Truck,
} from 'lucide-react'

const API = '/api'

const STATUS_CONFIG = {
  pending:   { label: 'قيد الانتظار', color: 'bg-warning-surface text-warning', icon: Clock },
  confirmed: { label: 'مؤكَّد',       color: 'bg-info-surface text-info',       icon: CheckCircle },
  out_for_delivery: { label: 'خرج للتوصيل', color: 'bg-warning-surface text-warning', icon: Truck },
  dispensed: { label: 'تم الصرف',     color: 'bg-success-surface text-success', icon: CheckCircle },
  delivered: { label: 'تم التوصيل',   color: 'bg-success-surface text-success', icon: CheckCircle },
  cancelled: { label: 'ملغى',         color: 'bg-danger-surface text-danger',   icon: XCircle },
}

// ربط حالات الـAPI بالحالات الخمس الموحدة (قيم الـAPI لا تتغير).
// «ملغى» حالة قائمة لا تنطبق على الخمس فتبقى شيبًا إضافيًا ظاهرًا،
// وحالة الاسترجاع الفرعية تظهر داخل تفاصيل الطلب كما هي.
const STATUS_GROUPS = {
  new: ['pending'],
  processing: ['confirmed'],
  ready: ['out_for_delivery'],
  completed: ['dispensed', 'delivered'],
  cancelled: ['cancelled'],
}

const ORDER_TYPES = {
  paper_prescription: { label: 'وصفة ورقية',       icon: Upload },
  manual:             { label: 'إدخال يدوي',       icon: Pill },
  from_prescription:  { label: 'من وصفة المنصة', icon: FileText },
}

const emptyMed = () => ({
  name: '', name_en: '', concentration: '', form: '', quantity: '1',
  dose: '', instructions: '', notes: '', drug_id: null,
  active_ingredient: '', route: '', reference_price_egp: null,
  sensitive: false, manual: true,
})

const authHeader = () => ({
  Authorization: `Bearer ${localStorage.getItem('token')}`,
})


const RETURN_LABELS = {
  requested: 'استرجاع مطلوب — بانتظار قرار الصيدلية',
  approved: 'تمت الموافقة على الاسترجاع',
  rejected: 'تم رفض طلب الاسترجاع',
  completed: 'اكتمل الاسترجاع',
}

function OrderSteps({ order }) {
  const { t } = useLanguage()
  if (order.status === 'cancelled') return null
  const steps = order.fulfillment_method === 'delivery'
    ? ['pending', 'confirmed', 'out_for_delivery', 'delivered']
    : ['pending', 'confirmed', 'dispensed']
  const labels = { pending: 'قيد الانتظار', confirmed: 'مؤكَّد', out_for_delivery: 'خرج للتوصيل', delivered: 'تم التوصيل', dispensed: 'تم الصرف' }
  const current = steps.indexOf(order.status)
  return (
    <div className="flex items-center gap-1 mb-3" aria-label={t('مراحل معالجة الطلب')}>
      {steps.map((step, i) => (
        <div key={step} className="flex items-center gap-1 flex-1 last:flex-none">
          <span className={`text-[11px] px-2 py-0.5 rounded-full whitespace-nowrap ${i <= current ? 'bg-brand text-brand-contrast font-medium' : 'bg-surface-2 text-ink-muted'}`}>
            {t(labels[step])}
          </span>
          {i < steps.length - 1 && <span className={`h-0.5 flex-1 rounded ${i < current ? 'bg-brand' : 'bg-surface-2'}`} />}
        </div>
      ))}
    </div>
  )
}

export default function MedicationOrderPage() {
  const { t } = useLanguage()
  const { user } = useAuth()
  const [orders, setOrders] = useState([])
  const [prescriptions, setPrescriptions] = useState([])
  const [loading, setLoading] = useState(true)
  const [showForm, setShowForm] = useState(false)
  const [busy, setBusy] = useState(false)
  const [toast, setToast] = useState(null)
  const [expanded, setExpanded] = useState(null)
  const [tab, setTab] = useState('all')

  // نموذج الطلب
  const [orderType, setOrderType] = useState('manual')
  const [prescriptionImage, setPrescriptionImage] = useState(null)
  const [selectedPrescriptionId, setSelectedPrescriptionId] = useState('')
  const [medications, setMedications] = useState([])
  const [drugPreview, setDrugPreview] = useState(null)
  const [addedNote, setAddedNote] = useState('')
  const drugSearchRef = useRef(null)
  const [preferredPharmacy, setPreferredPharmacy] = useState('')
  const [selectedPharmacyId, setSelectedPharmacyId] = useState('')
  const [fulfillmentMethod, setFulfillmentMethod] = useState('pickup')
  const [deliveryAddress, setDeliveryAddress] = useState('')
  const [orderNotes, setOrderNotes] = useState('')
  const [courierInputs, setCourierInputs] = useState({})
  const [returnInputs, setReturnInputs] = useState({})

  const isPharmacy = ['pharmacy', 'admin', 'super_admin'].includes(user?.user_type)
  const reviewed = useReviewedIds('pharmacy_order')

  const showToast = (msg, type = 'success') => {
    setToast({ msg, type })
    setTimeout(() => setToast(null), 3500)
  }

  const load = async () => {
    setLoading(true)
    try {
      const res = await fetch(`${API}/pharmacy-orders`, { headers: authHeader() })
      if (res.ok) { const data = await res.json(); setOrders(Array.isArray(data) ? data : data.orders || []) }
    } finally { setLoading(false) }
  }

  const loadPrescriptions = async () => {
    try {
      const res = await fetch(`${API}/prescriptions`, { headers: authHeader() })
      if (res.ok) {
        const data = await res.json()
        setPrescriptions(Array.isArray(data) ? data : data.prescriptions || [])
      }
    } catch (e) { console.error(e) }
  }

  useEffect(() => { load(); loadPrescriptions() }, [])

  const filtered = orders.filter(o => tab === 'all' || STATUS_GROUPS[tab]?.includes(o.status))
  const selected = orders.find(o => o.id === expanded) || null

  const patientAge = calcAge(user?.profile?.date_of_birth)
  const patientWeight = user?.profile?.weight || null
  const fetchDrugs = useCallback(async (query, signal) => {
    const res = await fetch(
      `/api/drugs/search?q=${encodeURIComponent(query)}`, { signal })
    if (!res.ok) throw new Error('drug search failed')
    const data = await res.json()
    return data.drugs || []
  }, [])
  const previewDrug = (drug) => {
    const ref = referenceDose(drug,
      { age: patientAge, weight: patientWeight })
    setDrugPreview({
      ...emptyMed(), manual: false,
      name: drug.name_ar || drug.name_en, name_en: drug.name_en || '',
      concentration: drug.strength || '', form: drug.dosage_form || '',
      dose: ref.dose, instructions: ref.instructions,
      dose_note: ref.note, dose_suggested: ref.suggested,
      drug_id: drug.id, active_ingredient: drug.active_ingredient || '',
      route: drug.route || '',
      reference_price_egp: drug.reference_price_egp ?? null,
      sensitive: Boolean(drug.sensitive),
      sensitive_message: drug.message || '',
    })
  }
  const previewFreeDrug = (text) => {
    const ref = referenceDose({}, { age: patientAge, weight: patientWeight })
    setDrugPreview({
      ...emptyMed(), name: text || '',
      dose: ref.child ? '' : 'حسب الوصفة',
      instructions: ref.child ? '' : 'حسب الوصفة',
      dose_note: ref.child ? ref.note
        : 'دواء مكتوب حرًا — اكتب الجرعة وطريقة الاستخدام كما في الوصفة',
    })
  }
  const addPreviewDrug = () => {
    if (!drugPreview?.name.trim()) {
      showToast(t('اكتب اسم الدواء أولًا'), 'error'); return
    }
    if (!drugPreview.dose.trim() || !drugPreview.instructions.trim()) {
      showToast(t('الجرعة وطريقة الاستخدام مطلوبتان لكل دواء'), 'error')
      return
    }
    setMedications(m => [...m, drugPreview])
    setAddedNote(`${t('اتضاف')}: ${drugPreview.name}`)
    setDrugPreview(null)
    drugSearchRef.current?.focus()
  }
  const removeMed = i => setMedications(m => m.filter((_, j) => j !== i))
  const updateMed = (i, field, val) => setMedications(m => m.map((item, j) => j === i ? { ...item, [field]: val } : item))

  const submitOrder = async e => {
    e.preventDefault()
    if (!selectedPharmacyId) { showToast(t('اختر صيدلية مسجلة على المنصة أولًا، أو تواصل مع صيدلية من الدليل الطبي بالاتصال أو واتساب.'), 'error'); return }
    setBusy(true)
    try {
      const fd = new FormData()
      fd.append('order_type', orderType)
      fd.append('preferred_pharmacy_name', preferredPharmacy)
      // id تسجيل المزوّد فقط — لا نرسل id منشأة الدليل أبداً.
      if (selectedPharmacyId) fd.append('preferred_pharmacy_id', selectedPharmacyId)
      fd.append('fulfillment_method', fulfillmentMethod)
      fd.append('delivery_address', deliveryAddress)
      fd.append('notes', orderNotes)

      if (orderType === 'paper_prescription' && prescriptionImage) {
        fd.append('prescription_image', prescriptionImage)
      } else if (orderType === 'from_prescription' && selectedPrescriptionId) {
        fd.append('source_prescription_id', selectedPrescriptionId)
      }

      const validMeds = medications.filter(m => m.name.trim())
      if (orderType === 'manual' && !validMeds.length) {
        showToast(t('أضف دواء واحدًا على الأقل من البحث أو الكتابة الحرة'), 'error')
        setBusy(false); return
      }
      if (orderType !== 'from_prescription'
          && validMeds.some(m => !String(m.dose || '').trim()
            || !String(m.instructions || '').trim())) {
        showToast(t('الجرعة وطريقة الاستخدام مطلوبتان لكل دواء'), 'error')
        setBusy(false); return
      }
      fd.append('medications_json', JSON.stringify(validMeds))

      const res = await fetch(`${API}/pharmacy-orders`, {
        method: 'POST',
        headers: authHeader(),
        body: fd,
      })
      const data = await res.json()
      if (res.ok) {
        showToast(`${t('تم إرسال طلب الدواء بنجاح')} — ${t('رقم الطلب')} #${data.id}`)
        setShowForm(false)
        setMedications([]); setDrugPreview(null); setAddedNote('')
        setPrescriptionImage(null)
        setSelectedPrescriptionId('')
        setPreferredPharmacy('')
        setSelectedPharmacyId('')
        setFulfillmentMethod('pickup')
        setDeliveryAddress('')
        setOrderNotes('')
        setPreferredPharmacy('')
        setOrderNotes('')
        load()
      } else showToast(data.message || t('حدث خطأ'), 'error')
    } finally { setBusy(false) }
  }

  const handleAction = async (orderId, action) => {
    setBusy(true)
    try {
      const res = await fetch(`${API}/pharmacy-orders/${orderId}/${action}`, {
        method: 'PUT', headers: { ...authHeader(), 'Content-Type': 'application/json' },
        body: JSON.stringify({}),
      })
      const data = await res.json()
      if (res.ok) { showToast(t('تم التحديث بنجاح')); load() }
      else showToast(data.message || t('حدث خطأ'), 'error')
    } finally { setBusy(false) }
  }

  const handleAssignCourier = async (orderId) => {
    const inputs = courierInputs[orderId] || {}
    if (!inputs.name?.trim() || !inputs.phone?.trim()) {
      showToast(t('اسم المندوب ورقم هاتفه مطلوبان'), 'error')
      return
    }
    setBusy(true)
    try {
      const res = await fetch(`${API}/pharmacy-orders/${orderId}/assign-courier`, {
        method: 'PUT', headers: { ...authHeader(), 'Content-Type': 'application/json' },
        body: JSON.stringify({ courier_name: inputs.name.trim(), courier_phone: inputs.phone.trim(), courier_notes: inputs.notes?.trim() || '' }),
      })
      const data = await res.json()
      if (res.ok) { showToast(t('تم إرسال المندوب')); setCourierInputs(c => ({ ...c, [orderId]: {} })); load() }
      else showToast(data.message || t('حدث خطأ'), 'error')
    } finally { setBusy(false) }
  }

  const handleDelivered = async (orderId) => {
    setBusy(true)
    try {
      const res = await fetch(`${API}/pharmacy-orders/${orderId}/delivered`, {
        method: 'PUT', headers: { ...authHeader(), 'Content-Type': 'application/json' },
        body: JSON.stringify({}),
      })
      const data = await res.json()
      if (res.ok) { showToast(t('تم تأكيد التوصيل')); load() }
      else showToast(data.message || t('حدث خطأ'), 'error')
    } finally { setBusy(false) }
  }

  const openUpload = async (path) => {
    // رابط الملف وحده لا يحمل التوكن (المصادقة بترويسة Bearer فقط)،
    // فنفتحه عبر fetch ثم blob — وإلا يرد الخادم 401 حتى للمريض.
    try {
      const res = await fetch(`/api/uploads/prescription_images/${path}`, { headers: authHeader() })
      if (!res.ok) { showToast(t('تعذر فتح صورة الوصفة'), 'error'); return }
      const blob = await res.blob()
      window.open(URL.createObjectURL(blob), '_blank')
    } catch { showToast(t('تعذر فتح صورة الوصفة'), 'error') }
  }

  const handleCancel = async (orderId) => {
    if (!confirm(t('هل تريد إلغاء هذا الطلب؟'))) return
    setBusy(true)
    try {
      const res = await fetch(`${API}/pharmacy-orders/${orderId}/cancel`, {
        method: 'PUT', headers: { ...authHeader(), 'Content-Type': 'application/json' },
        body: JSON.stringify({ reason: 'إلغاء من قِبَل المريض' }),
      })
      if (res.ok) { showToast(t('تم إلغاء الطلب')); load() }
    } finally { setBusy(false) }
  }


  const handleReturnRequest = async (orderId) => {
    const reason = (returnInputs[orderId]?.reason || '').trim()
    if (!reason) { showToast(t('اكتب سبب الاسترجاع أولًا'), 'error'); return }
    setBusy(true)
    try {
      const res = await fetch(`${API}/pharmacy-orders/${orderId}/return-request`, {
        method: 'POST', headers: { ...authHeader(), 'Content-Type': 'application/json' },
        body: JSON.stringify({ reason }),
      })
      const data = await res.json()
      if (res.ok) { showToast(t('تم إرسال طلب الاسترجاع إلى الصيدلية')); load() }
      else showToast(data.message || t('حدث خطأ'), 'error')
    } finally { setBusy(false) }
  }

  const handleReturnDecision = async (orderId, decision) => {
    const note = (returnInputs[orderId]?.note || '').trim()
    if (decision === 'rejected' && !note) { showToast(t('اكتب سبب رفض الاسترجاع'), 'error'); return }
    setBusy(true)
    try {
      const res = await fetch(`${API}/pharmacy-orders/${orderId}/return-decision`, {
        method: 'PUT', headers: { ...authHeader(), 'Content-Type': 'application/json' },
        body: JSON.stringify({ decision, note }),
      })
      const data = await res.json()
      if (res.ok) { showToast(t('تم تحديث حالة الاسترجاع')); load() }
      else showToast(data.message || t('حدث خطأ'), 'error')
    } finally { setBusy(false) }
  }

  const tabs = [
    { key: 'all', label: 'الكل' },
    { key: 'new', label: 'جديد' },
    { key: 'processing', label: 'قيد المعالجة' },
    { key: 'ready', label: 'جاهز' },
    { key: 'completed', label: 'مكتمل' },
    { key: 'cancelled', label: 'ملغى' },
  ].map(item => ({
    ...item,
    label: t(item.label),
    count: orders.filter(o => item.key === 'all' || STATUS_GROUPS[item.key].includes(o.status)).length,
  }))

  return (
    <div className="min-h-screen bg-page p-4 pb-28 md:p-8">
      <OrdersToast toast={toast} />

      <OrdersHeader
        icon={ShoppingBag}
        title={t('طلب الأدوية من الصيدلية')}
        description={t('أرسل وصفتك أو اطلب دواءك مباشرة')}
        actionLabel={t('طلب جديد')}
        onAction={() => setShowForm(true)}
        showAction={!isPharmacy}
      />

      {/* نموذج الطلب — يفتح في اللوحة العائمة بدل كارت داخل الصفحة */}
      <DetailDrawer open={showForm} onClose={() => setShowForm(false)} title={t('طلب دواء جديد')}>
          <form onSubmit={submitOrder} className="space-y-5">

            {/* نوع الطلب */}
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-2">{t('طريقة الطلب *')}</label>
              <div className="grid grid-cols-1 min-[420px]:grid-cols-3 gap-3">
                {Object.entries(ORDER_TYPES).map(([val, { label, icon: Icon }]) => (
                  <label key={val}
                    className={`flex items-center gap-3 p-3 rounded-xl border-2 cursor-pointer transition-colors
                      ${orderType === val ? 'border-brand bg-surface-2' : 'border-gray-200 hover:border-gray-300'}`}>
                    <input type="radio" name="order_type" value={val} checked={orderType === val}
                      onChange={() => setOrderType(val)} className="sr-only" />
                    <Icon size={18} className={orderType === val ? 'text-brand' : 'text-gray-400'} />
                    <span className={`text-sm font-medium ${orderType === val ? 'text-brand' : 'text-gray-700'}`}>{t(label)}</span>
                  </label>
                ))}
              </div>
            </div>

            {/* وصفة ورقية */}
            {orderType === 'paper_prescription' && (
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">{t('صورة الوصفة الطبية *')}</label>
                <input type="file" accept=".jpg,.jpeg,.png,.pdf,.webp"
                  required
                  onChange={e => setPrescriptionImage(e.target.files[0])}
                  className="w-full text-sm text-gray-500 file:ml-3 file:py-1.5 file:px-3 file:rounded-lg file:border-0 file:text-sm file:bg-surface-2 file:text-brand hover:file:opacity-80" />
                {prescriptionImage && <p className="text-xs text-brand mt-1">✓ {prescriptionImage.name}</p>}
                <p className="text-xs text-gray-400 mt-1">{t('ارفع صورة واضحة أو ملف PDF للروشتة لإرسالها إلى الصيدلية الأقرب.')}</p>
              </div>
            )}

            {/* وصفة المنصة */}
            {orderType === 'from_prescription' && (
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">{t('اختر الوصفة *')}</label>
                {prescriptions.length === 0 ? (
                  <p className="text-sm text-gray-400 py-2">{t('لا توجد وصفات متاحة')}</p>
                ) : (
                  <select required={orderType === 'from_prescription'}
                    className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-brand outline-none"
                    value={selectedPrescriptionId} onChange={e => setSelectedPrescriptionId(e.target.value)}>
                    <option value="">{t('-- اختر وصفة --')}</option>
                    {prescriptions.map(rx => (
                      <option key={rx.id} value={rx.id}>
                        {t('وصفة #{id} — {count} دواء — {date}', { id: rx.id, count: rx.items?.length || '?', date: rx.created_at ? new Date(rx.created_at).toLocaleDateString(document.documentElement.lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn') : '' })}
                      </option>
                    ))}
                  </select>
                )}
              </div>
            )}

            {/* قاموس الطلبات: شريط بحث وإضافة فوق الأدوية المضافة */}
            {(orderType === 'manual' || orderType === 'paper_prescription') && (
              <div className="min-w-0">
                <label className="mb-2 block text-sm font-medium text-ink">
                  {orderType === 'paper_prescription' ? t('أدوية الوصفة (اختياري — تُستخرج تلقائياً)') : t('الأدوية المطلوبة *')}
                </label>
                <DictionaryAutocomplete ref={drugSearchRef}
                  label="ابحث عن دواء وأضفه"
                  placeholder="ابحث بالعربي أو الإنجليزية أو المادة الفعالة"
                  fetchItems={fetchDrugs}
                  getPrimary={(drug) => drug.name_ar || drug.name_en}
                  getSecondary={(drug) => drug.name_en}
                  getBadges={(drug) => drugBadges(drug, t,
                    { age: patientAge, weight: patientWeight })}
                  selected={drugPreview}
                  selectedTitle="معاينة الدواء قبل الإضافة"
                  onChangeSelected={() => setDrugPreview(null)}
                  onSelect={previewDrug}
                  onFreeText={previewFreeDrug}
                  freeTextLabel="دواء مش في القايمة — كتابة حرة"
                  renderSelected={(m) => (
                    <div className="mt-2 min-w-0 space-y-2">
                      <p className="font-bold text-ink">
                        {m.name}{' '}
                        {m.name_en && <span dir="ltr" className="text-ink-muted">{m.name_en}</span>}
                      </p>
                      <p className="flex flex-wrap gap-1 text-xs text-ink-muted">
                        {[m.concentration, m.form && t(m.form),
                          routeLabel(m.route) && t(routeLabel(m.route)),
                          m.reference_price_egp != null
                            ? `${t('السعر المرجعي')}: ${m.reference_price_egp} ${t('جنيه')} — ${t('سعر الصيدلية هو المعتمد')}`
                            : t('السعر يحدد عند الطلب'),
                        ].filter(Boolean).map((badge, i) => (
                          <span key={i} className="rounded-full bg-surface-2 px-2 py-0.5 font-bold">{badge}</span>
                        ))}
                        {m.sensitive && (
                          <span className="rounded-full bg-warning-surface px-2 py-0.5 font-bold text-warning">
                            {t('دواء حساس للتبديل')}
                          </span>
                        )}
                      </p>
                      {m.sensitive && m.sensitive_message && (
                        <p className="rounded-xl bg-warning-surface p-2 text-xs font-bold text-warning">
                          {t(m.sensitive_message)}
                        </p>
                      )}
                      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                        <label className="text-xs font-bold text-ink">
                          {t('اسم الدواء *')}
                          <input value={m.name}
                            onChange={e => setDrugPreview(p => ({ ...p, name: e.target.value }))}
                            className="mt-1 min-h-11 w-full min-w-0 rounded-lg border border-line bg-surface px-3 py-2 text-sm" />
                        </label>
                        <label className="text-xs font-bold text-ink">
                          {t('التركيز')}
                          <input value={m.concentration}
                            onChange={e => setDrugPreview(p => ({ ...p, concentration: e.target.value }))}
                            placeholder={t('التركيز (مثال: 500 مجم)')}
                            className="mt-1 min-h-11 w-full min-w-0 rounded-lg border border-line bg-surface px-3 py-2 text-sm" />
                        </label>
                        <label className="text-xs font-bold text-ink">
                          {t('الجرعة *')}
                          <input value={m.dose}
                            onChange={e => setDrugPreview(p => ({ ...p, dose: e.target.value }))}
                            placeholder={t('مثال: قرص كل 6 ساعات')}
                            className="mt-1 min-h-11 w-full min-w-0 rounded-lg border border-line bg-surface px-3 py-2 text-sm" />
                        </label>
                        <label className="text-xs font-bold text-ink">
                          {t('طريقة الاستخدام *')}
                          <input value={m.instructions}
                            onChange={e => setDrugPreview(p => ({ ...p, instructions: e.target.value }))}
                            placeholder={t('مثال: بعد الأكل')}
                            className="mt-1 min-h-11 w-full min-w-0 rounded-lg border border-line bg-surface px-3 py-2 text-sm" />
                        </label>
                        <label className="text-xs font-bold text-ink">
                          {t('الكمية')}
                          <input value={m.quantity} inputMode="numeric"
                            onChange={e => setDrugPreview(p => ({ ...p, quantity: e.target.value }))}
                            className="mt-1 min-h-11 w-full min-w-0 rounded-lg border border-line bg-surface px-3 py-2 text-sm" />
                        </label>
                        <label className="text-xs font-bold text-ink">
                          {t('ملاحظات للصيدلي')}
                          <input value={m.notes}
                            onChange={e => setDrugPreview(p => ({ ...p, notes: e.target.value }))}
                            className="mt-1 min-h-11 w-full min-w-0 rounded-lg border border-line bg-surface px-3 py-2 text-sm" />
                        </label>
                      </div>
                      {m.dose_note && (
                        <p className="text-xs text-ink-muted">{t(m.dose_note)}</p>
                      )}
                      <button type="button" onClick={addPreviewDrug}
                        className="min-h-11 w-full rounded-xl bg-brand px-4 py-2 text-sm font-bold text-brand-contrast">
                        {t('إضافة الدواء إلى الطلب')}
                      </button>
                    </div>
                  )} />
                {addedNote && (
                  <p role="status" className="mt-2 rounded-xl bg-success-surface p-2 text-sm font-bold text-success">
                    ✓ {addedNote}
                  </p>
                )}
                {medications.length > 0 && (
                  <div className="mt-3 space-y-2">
                    <div className="flex items-center justify-between gap-2">
                      <h4 className="text-sm font-black text-ink">
                        {t('الأدوية المضافة')} ({medications.length})
                      </h4>
                      <button type="button"
                        onClick={() => {
                          if (!window.confirm(t('حذف الكل؟ ستُحذف كل الأدوية المضافة من القائمة.'))) return
                          setMedications([]); setAddedNote('')
                        }}
                        aria-label={t('حذف الكل')}
                        className="min-h-11 rounded-lg border border-line px-3 text-xs font-bold text-danger">
                        {t('حذف الكل')}
                      </button>
                    </div>
                    {medications.map((m, i) => (
                      <div key={i} className="min-w-0 rounded-xl border border-line bg-surface-2 p-3">
                        <div className="flex items-start justify-between gap-2">
                          <p className="min-w-0 font-bold text-ink">
                            {m.name}{' '}
                            {m.name_en && <span dir="ltr" className="text-ink-muted">{m.name_en}</span>}
                          </p>
                          <button type="button" onClick={() => removeMed(i)}
                            aria-label={t('حذف الدواء')}
                            className="flex min-h-11 shrink-0 items-center gap-1 rounded-lg border border-line bg-surface px-2 text-xs font-bold text-danger">
                            <Trash2 size={14} /> {t('حذف')}
                          </button>
                        </div>
                        <p className="mt-1 text-xs text-ink-muted">
                          {[m.concentration, m.form && t(m.form),
                            routeLabel(m.route) && t(routeLabel(m.route)),
                            m.quantity && `${t('الكمية')}: ${m.quantity}`,
                            m.reference_price_egp != null
                              ? `${t('السعر المرجعي')}: ${m.reference_price_egp} ${t('جنيه')}`
                              : t('السعر يحدد عند الطلب'),
                          ].filter(Boolean).join(' · ')}
                        </p>
                        <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2">
                          <label className="text-xs font-bold text-ink">
                            {t('الجرعة *')}
                            <input value={m.dose || ''}
                              onChange={e => updateMed(i, 'dose', e.target.value)}
                              className="mt-1 min-h-11 w-full min-w-0 rounded-lg border border-line bg-surface px-3 py-2 text-sm" />
                          </label>
                          <label className="text-xs font-bold text-ink">
                            {t('طريقة الاستخدام *')}
                            <input value={m.instructions || ''}
                              onChange={e => updateMed(i, 'instructions', e.target.value)}
                              className="mt-1 min-h-11 w-full min-w-0 rounded-lg border border-line bg-surface px-3 py-2 text-sm" />
                          </label>
                        </div>
                        {m.sensitive && (
                          <p className="mt-1 text-xs font-bold text-warning">
                            {t('دواء حساس للتبديل — لا تبدّل إلا بموافقة الطبيب أو الصيدلي')}
                          </p>
                        )}
                      </div>
                    ))}
                    <button type="button" onClick={() => drugSearchRef.current?.focus()}
                      className="min-h-11 w-full rounded-xl border border-line bg-surface px-4 py-2 text-sm font-bold text-brand">
                      + {t('إضافة دواء آخر')}
                    </button>
                  </div>
                )}
              </div>
            )}

            {/* الصيدلية المشتركة: بحث بالاسم/المدينة أو الأقرب للموقع */}
            <PharmacyPicker value={selectedPharmacyId}
              onChange={(id, pharmacy) => { setSelectedPharmacyId(id); setPreferredPharmacy(pharmacy?.name || '') }} />

            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">{t('طريقة الاستلام')}</label>
              <select value={fulfillmentMethod} onChange={e => setFulfillmentMethod(e.target.value)}
                className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-brand outline-none">
                <option value="pickup">{t('استلام من الصيدلية')}</option>
                <option value="delivery">{t('توصيل إلى المنزل')}</option>
              </select>
            </div>
            {fulfillmentMethod === 'delivery' && (
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">{t('عنوان التوصيل *')}</label>
                <input required value={deliveryAddress} onChange={e => setDeliveryAddress(e.target.value)}
                  placeholder={t('العنوان بالتفصيل')}
                  className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-brand outline-none" />
              </div>
            )}

            {/* ملاحظات */}
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">{t('ملاحظات')}</label>
              <textarea rows={2} className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-brand outline-none"
                value={orderNotes} onChange={e => setOrderNotes(e.target.value)} placeholder={t('أي معلومات إضافية...')} />
            </div>

            <p className="text-xs text-gray-500">{t('السعر يحدد عند الطلب، والتوفر تؤكده الصيدلية.')}</p>
            <div className="flex gap-3 justify-end">
              <button type="button" onClick={() => setShowForm(false)} className="px-4 py-2 text-sm text-gray-600 hover:text-gray-800">{t('إلغاء')}</button>
              <button type="submit" disabled={busy}
                className="bg-brand hover:opacity-90 text-brand-contrast px-6 py-2 rounded-lg text-sm font-medium disabled:opacity-60">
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
          icon={ShoppingBag}
          text={t('لا توجد طلبات')}
          actionLabel={t('طلب جديد')}
          onAction={() => setShowForm(true)}
          showAction={!isPharmacy}
        />
      ) : (
        <div className="space-y-3">
          {filtered.map(order => {
            const cfg = STATUS_CONFIG[order.status] || STATUS_CONFIG.pending
            const Icon = cfg.icon
            const TypeCfg = ORDER_TYPES[order.order_type] || ORDER_TYPES.manual
            const TypeIcon = TypeCfg.icon
            return (
              <div key={order.id} className="bg-white rounded-2xl shadow-sm border border-gray-100 overflow-hidden">
                <div className="flex items-center justify-between p-4 cursor-pointer hover:bg-surface-2"
                  onClick={() => setExpanded(order.id)}>
                  <div className="flex items-center gap-3">
                    <div className="bg-surface-2 text-brand p-2 rounded-lg"><TypeIcon size={18} /></div>
                    <div>
                      <p className="font-semibold text-gray-800">{t(TypeCfg.label)} <span className="text-xs text-gray-400">#{order.id}</span></p>
                      <p className="text-xs text-gray-500">
                        {t('{count} دواء', { count: order.medications?.length || 0 })}
                        {order.preferred_pharmacy_name && <> · {order.preferred_pharmacy_name}</>} · <a className="text-brand hover:underline" target="_blank" rel="noopener noreferrer" onClick={e => e.stopPropagation()} href={`https://wa.me/?text=${encodeURIComponent(`طلب دواء من صحتي رقم #${order.id}`)}`}>{t('مشاركة واتساب')}</a>
                        {' · '}{new Date(order.created_at).toLocaleDateString(document.documentElement.lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn')}
                      </p>
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className={`inline-flex shrink-0 items-center gap-1 whitespace-nowrap px-2 py-0.5 rounded-full text-xs font-medium ${cfg.color}`}>
                      <Icon size={11}/> {t(cfg.label)}
                    </span>
                    <span className="hidden items-center gap-0.5 text-xs font-medium text-brand sm:inline-flex">{t('التفاصيل')}<ChevronLeft size={14} className="ltr:-scale-x-100" /></span>
                  </div>
                </div>

              </div>
            )
          })}
        </div>
      )}

      {/* تفاصيل الطلب في اللوحة العائمة — كل الإجراءات القائمة كما هي */}
      <DetailDrawer
        open={!!selected}
        onClose={() => setExpanded(null)}
        title={selected ? `${t((ORDER_TYPES[selected.order_type] || ORDER_TYPES.manual).label)} #${selected.id}` : ''}
        subtitle={selected ? t((STATUS_CONFIG[selected.status] || STATUS_CONFIG.pending).label) : ''}
      >
        {selected && (
          <div>
        <OrderSteps order={selected} />
        {/* أدوية */}
        {selected.medications?.length > 0 && (
          <div className="bg-white rounded-xl border border-gray-100 p-3 mb-3">
            <h4 className="text-xs font-semibold text-gray-600 mb-2">{t('الأدوية المطلوبة')}</h4>
            <div className="space-y-1.5">
              {selected.medications.map((m, i) => (
                <div key={i} className="min-w-0 rounded-xl border border-line bg-surface-2 p-3 text-sm">
                  <p className="flex items-center gap-2 font-bold text-ink">
                    <Pill size={14} className="shrink-0 text-brand"/>
                    {m.name}
                    {m.name_en && <span dir="ltr" className="text-ink-muted">{m.name_en}</span>}
                  </p>
                  <p className="mt-1 text-xs text-ink-muted">
                    {[m.concentration || (!m.dose && m.dosage),
                      m.form && t(m.form),
                      routeLabel(m.route) && t(routeLabel(m.route)),
                      m.active_ingredient,
                      m.quantity && `${t('الكمية')}: ${m.quantity}`,
                      m.reference_price_egp != null
                        ? `${t('السعر المرجعي')}: ${m.reference_price_egp} ${t('جنيه')}`
                        : null,
                    ].filter(Boolean).join(' · ')}
                  </p>
                  {(m.dose || m.frequency) && (
                    <p className="mt-1 text-xs text-ink">
                      {t('الجرعة')}: <b>{m.dose || m.frequency}</b>
                      {m.duration ? ` · ${t('المدة')}: ${m.duration}` : ''}
                    </p>
                  )}
                  {m.instructions && (
                    <p className="mt-1 text-xs text-ink">
                      {t('طريقة الاستخدام')}: <b>{m.instructions}</b>
                    </p>
                  )}
                  {m.sensitive && (
                    <p className="mt-1 text-xs font-bold text-warning">
                      {t('دواء حساس للتبديل — لا تبدّل إلا بموافقة الطبيب أو الصيدلي')}
                    </p>
                  )}
                  {m.notes && <p className="mt-1 text-xs text-ink-muted">{t('ملاحظات')}: {m.notes}</p>}
                </div>
              ))}
            </div>
          </div>
        )}

        {/* صورة الوصفة */}
        {selected.prescription_image_path && (
          <div className="mb-3">
            <button type="button" onClick={() => openUpload(selected.prescription_image_path)}
              className="inline-flex items-center gap-1 text-sm text-brand hover:underline bg-surface-2 px-3 py-1.5 rounded-lg">
              <Upload size={13}/> {selected.prescription_image_name || t('صورة الوصفة')}
            </button>
          </div>
        )}

        {selected.notes && <p className="text-sm text-gray-500 mb-3">{t('ملاحظات: {notes}', { notes: selected.notes })}</p>}

        {/* التوصيل والمندوب */}
        {selected.fulfillment_method === 'delivery' && (
          <div className="bg-white rounded-xl border border-gray-100 p-3 mb-3">
            <h4 className="text-xs font-semibold text-gray-600 mb-2">{t('التوصيل إلى المنزل')}</h4>
            <p className="text-sm text-gray-600">{t('العنوان: {address}', { address: selected.delivery_address || '—' })}</p>
            {selected.courier_name && (
              <p className="text-sm text-gray-600 mt-1">{t('المندوب: {name}', { name: selected.courier_name })}{selected.courier_phone && <> — {selected.courier_phone}</>}</p>
            )}
            {selected.courier_notes && <p className="text-sm text-gray-500 mt-1">{t('ملاحظات المندوب: {notes}', { notes: selected.courier_notes })}</p>}
            {selected.out_for_delivery_at && <p className="text-xs text-gray-400 mt-1">{t('خرج للتوصيل في {date}', { date: new Date(selected.out_for_delivery_at).toLocaleDateString(document.documentElement.lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn') })}</p>}
            {selected.delivered_at && <p className="text-xs text-gray-400 mt-1">{t('تم التوصيل في {date}', { date: new Date(selected.delivered_at).toLocaleDateString(document.documentElement.lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn') })}</p>}
          </div>
        )}

        {/* إرسال مندوب توصيل */}
        {isPharmacy && selected.status === 'confirmed' && selected.fulfillment_method === 'delivery' && (
          <div className="bg-white rounded-xl border border-line p-3 mb-3 space-y-2">
            <h4 className="text-xs font-semibold text-gray-600">{t('إرسال مندوب توصيل')}</h4>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
              <input className="border border-gray-200 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-brand outline-none"
                value={courierInputs[selected.id]?.name || ''}
                onChange={e => setCourierInputs(c => ({ ...c, [selected.id]: { ...c[selected.id], name: e.target.value } }))}
                placeholder={t('اسم المندوب *')} />
              <input className="border border-gray-200 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-brand outline-none"
                value={courierInputs[selected.id]?.phone || ''}
                onChange={e => setCourierInputs(c => ({ ...c, [selected.id]: { ...c[selected.id], phone: e.target.value } }))}
                placeholder={t('رقم هاتف المندوب *')} />
            </div>
            <input className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-brand outline-none"
              value={courierInputs[selected.id]?.notes || ''}
              onChange={e => setCourierInputs(c => ({ ...c, [selected.id]: { ...c[selected.id], notes: e.target.value } }))}
              placeholder={t('ملاحظات للمندوب (اختياري)')} />
            <button onClick={() => handleAssignCourier(selected.id)} disabled={busy}
              className="flex items-center gap-1 bg-warning-surface text-warning border border-line hover:opacity-80 px-3 py-1.5 rounded-lg text-xs font-medium disabled:opacity-60">
              <Truck size={13}/> {t('إرسال المندوب')}
            </button>
          </div>
        )}

        {/* الاسترجاع */}
        {(['dispensed', 'delivered'].includes(selected.status)) && (
          <div className="bg-white rounded-xl border border-line p-3 mb-3 space-y-2">
            <h4 className="text-xs font-semibold text-gray-600">{t('استرجاع الدواء')}</h4>
            {selected.return_status && selected.return_status !== 'none' ? (
              <>
                <p className="text-sm text-gray-700">{t(RETURN_LABELS[selected.return_status] || selected.return_status)}</p>
                {selected.return_reason && <p className="text-xs text-gray-500">{t('السبب: {reason}', { reason: selected.return_reason })}</p>}
                {selected.return_decision_note && <p className="text-xs text-gray-500">{t('رد الصيدلية: {note}', { note: selected.return_decision_note })}</p>}
              </>
            ) : !isPharmacy ? (
              <>
                <p className="text-xs text-gray-500">{t('يمكنك طلب الاسترجاع خلال 14 يومًا من الاستلام. التسوية المالية تتم مع الصيدلية مباشرة.')}</p>
                <input className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-brand outline-none"
                  value={returnInputs[selected.id]?.reason || ''}
                  onChange={e => setReturnInputs(r => ({ ...r, [selected.id]: { ...r[selected.id], reason: e.target.value } }))}
                  placeholder={t('سبب الاسترجاع *')} />
                <button onClick={() => handleReturnRequest(selected.id)} disabled={busy}
                  className="bg-warning-surface text-warning border border-line hover:opacity-80 px-3 py-1.5 rounded-lg text-xs font-medium disabled:opacity-60">
                  {t('طلب استرجاع')}
                </button>
              </>
            ) : null}
            {isPharmacy && selected.return_status === 'requested' && (
              <>
                <input className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-brand outline-none"
                  value={returnInputs[selected.id]?.note || ''}
                  onChange={e => setReturnInputs(r => ({ ...r, [selected.id]: { ...r[selected.id], note: e.target.value } }))}
                  placeholder={t('ملاحظة القرار (سبب الرفض مطلوب عند الرفض)')} />
                <div className="flex flex-wrap gap-2">
                  <button onClick={() => handleReturnDecision(selected.id, 'approved')} disabled={busy}
                    className="bg-success-surface text-success border border-line hover:opacity-80 px-3 py-1.5 rounded-lg text-xs font-medium disabled:opacity-60">
                    {t('الموافقة على الاسترجاع')}
                  </button>
                  <button onClick={() => handleReturnDecision(selected.id, 'rejected')} disabled={busy}
                    className="bg-danger-surface text-danger border border-line hover:opacity-80 px-3 py-1.5 rounded-lg text-xs font-medium disabled:opacity-60">
                    {t('رفض الاسترجاع')}
                  </button>
                </div>
              </>
            )}
            {isPharmacy && selected.return_status === 'approved' && (
              <button onClick={() => handleReturnDecision(selected.id, 'completed')} disabled={busy}
                className="bg-success-surface text-success border border-line hover:opacity-80 px-3 py-1.5 rounded-lg text-xs font-medium disabled:opacity-60">
                {t('تأكيد اكتمال الاسترجاع')}
              </button>
            )}
          </div>
        )}

        {!isPharmacy && ['dispensed', 'delivered'].includes(selected.status) && reviewed && !reviewed.has(selected.id) && (
          <ReviewForm entityType="pharmacy_order" entityId={selected.id} title="قيّم الصيدلية" />
        )}
        {!isPharmacy && ['dispensed', 'delivered'].includes(selected.status) && reviewed?.has(selected.id) && (
          <p className="mt-3 text-sm font-semibold" style={{ color: 'var(--text-muted)' }}>
            {t('قيّمت هذه الخدمة — شكرًا لك.')}
          </p>
        )}

        {/* إجراءات الصيدلية */}
        <div className="flex flex-wrap gap-2 mt-2">
          {isPharmacy && selected.status === 'pending' && (
            <button onClick={() => handleAction(selected.id, 'confirm')} disabled={busy}
              className="flex items-center gap-1 bg-surface-2 text-brand border border-line hover:opacity-80 px-3 py-1.5 rounded-lg text-xs font-medium disabled:opacity-60">
              <CheckCircle size={13}/> {t('تأكيد الطلب')}
            </button>
          )}
          {isPharmacy && ['pending', 'confirmed'].includes(selected.status) && selected.fulfillment_method !== 'delivery' && (
            <button onClick={() => handleAction(selected.id, 'dispense')} disabled={busy}
              className="flex items-center gap-1 bg-success-surface text-success border border-line hover:opacity-80 px-3 py-1.5 rounded-lg text-xs font-medium disabled:opacity-60">
              <CheckCircle size={13}/> {t('صرف الدواء')}
            </button>
          )}
          {isPharmacy && selected.status === 'out_for_delivery' && (
            <button onClick={() => handleDelivered(selected.id)} disabled={busy}
              className="flex items-center gap-1 bg-success-surface text-success border border-line hover:opacity-80 px-3 py-1.5 rounded-lg text-xs font-medium disabled:opacity-60">
              <CheckCircle size={13}/> {t('تأكيد التوصيل')}
            </button>
          )}
          {!isPharmacy && selected.status === 'out_for_delivery' && (
            <button onClick={() => handleDelivered(selected.id)} disabled={busy}
              className="flex items-center gap-1 bg-success-surface text-success border border-line hover:opacity-80 px-3 py-1.5 rounded-lg text-xs font-medium disabled:opacity-60">
              <CheckCircle size={13}/> {t('تأكيد الاستلام')}
            </button>
          )}
          {!isPharmacy && ['pending', 'confirmed'].includes(selected.status) && (
            <button onClick={() => handleCancel(selected.id)} disabled={busy}
              className="flex items-center gap-1 bg-danger-surface text-danger border border-line hover:opacity-80 px-3 py-1.5 rounded-lg text-xs font-medium disabled:opacity-60">
              <XCircle size={13}/> {t('إلغاء الطلب')}
            </button>
          )}
          {selected.dispensed_at && (
            <span className="text-xs text-gray-400">{t('صُرف في {date}', { date: new Date(selected.dispensed_at).toLocaleDateString(document.documentElement.lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn') })}</span>
          )}
        </div>
          </div>
        )}
      </DetailDrawer>
    </div>
  )
}
