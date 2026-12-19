/**
 * MedicationOrderPage — طلب أدوية من الصيدلية (Sprint X Feature 3)
 * ثلاثة خيارات:
 *   1. رفع وصفة ورقية (صورة)
 *   2. إدخال يدوي للأدوية
 *   3. اختيار من وصفات الطبيب في المنصة
 */
import { useState, useEffect } from 'react'
import { useAuth } from '../contexts/AuthContext'
import { useLanguage } from '../contexts/LanguageContext'
import PharmacyPicker from '../components/PharmacyPicker'
import {
  ShoppingBag, Plus, Upload, FileText, Pill, Building2,
  ChevronDown, ChevronUp, CheckCircle, Clock, XCircle, Trash2, Truck,
} from 'lucide-react'

const API = '/api'

const STATUS_CONFIG = {
  pending:   { label: 'قيد الانتظار', color: 'bg-yellow-100 text-yellow-800', icon: Clock },
  confirmed: { label: 'مؤكَّد',       color: 'bg-blue-100 text-blue-800',    icon: CheckCircle },
  out_for_delivery: { label: 'خرج للتوصيل', color: 'bg-orange-100 text-orange-800', icon: Truck },
  dispensed: { label: 'تم الصرف',     color: 'bg-green-100 text-green-800',  icon: CheckCircle },
  delivered: { label: 'تم التوصيل',   color: 'bg-green-100 text-green-800',  icon: CheckCircle },
  cancelled: { label: 'ملغى',         color: 'bg-red-100 text-red-800',      icon: XCircle },
}

const ORDER_TYPES = {
  paper_prescription: { label: 'وصفة ورقية',       icon: Upload },
  manual:             { label: 'إدخال يدوي',       icon: Pill },
  from_prescription:  { label: 'من وصفة المنصة', icon: FileText },
}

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
          <span className={`text-[11px] px-2 py-0.5 rounded-full whitespace-nowrap ${i <= current ? 'bg-emerald-600 text-white font-medium' : 'bg-gray-100 text-gray-500'}`}>
            {t(labels[step])}
          </span>
          {i < steps.length - 1 && <span className={`h-0.5 flex-1 rounded ${i < current ? 'bg-emerald-500' : 'bg-gray-200'}`} />}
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
  const [medications, setMedications] = useState([{ name: '', concentration: '', form: '', quantity: '', notes: '' }])
  const [preferredPharmacy, setPreferredPharmacy] = useState('')
  const [selectedPharmacyId, setSelectedPharmacyId] = useState('')
  const [fulfillmentMethod, setFulfillmentMethod] = useState('pickup')
  const [deliveryAddress, setDeliveryAddress] = useState('')
  const [orderNotes, setOrderNotes] = useState('')
  const [courierInputs, setCourierInputs] = useState({})
  const [returnInputs, setReturnInputs] = useState({})

  const isPharmacy = ['pharmacy', 'admin', 'super_admin'].includes(user?.user_type)

  const showToast = (msg, type = 'success') => {
    setToast({ msg, type })
    setTimeout(() => setToast(null), 3500)
  }

  const load = async () => {
    setLoading(true)
    try {
      const res = await fetch(`${API}/pharmacy-orders`, { headers: authHeader() })
      if (res.ok) setOrders(await res.json())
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

  const filtered = orders.filter(o => tab === 'all' || o.status === tab)

  const addMed = () => setMedications(m => [...m, { name: '', concentration: '', form: '', quantity: '', notes: '' }])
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
        setMedications([{ name: '', concentration: '', form: '', quantity: '', notes: '' }])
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
    { key: 'pending', label: 'قيد الانتظار' },
    { key: 'confirmed', label: 'مؤكَّد' },
    { key: 'out_for_delivery', label: 'خرج للتوصيل' },
    { key: 'dispensed', label: 'تم الصرف' },
    { key: 'delivered', label: 'تم التوصيل' },
  ]

  return (
    <div className="min-h-screen bg-gray-50 p-4 md:p-8">
      {/* Toast */}
      {toast && (
        <div className={`fixed top-4 left-1/2 -translate-x-1/2 z-50 px-6 py-3 rounded-xl shadow-lg text-white text-sm font-medium
          ${toast.type === 'error' ? 'bg-red-500' : 'bg-green-500'}`}>
          {t(toast.msg)}
        </div>
      )}

      {/* Header */}
      <div className="flex items-center justify-between mb-6">
        <div className="flex items-center gap-3">
          <div className="bg-emerald-600 text-white p-2.5 rounded-xl"><ShoppingBag size={22} /></div>
          <div>
            <h1 className="text-xl font-bold text-gray-900">{t('طلب الأدوية من الصيدلية')}</h1>
            <p className="text-sm text-gray-500">{t('أرسل وصفتك أو اطلب دواءك مباشرة')}</p>
          </div>
        </div>
        {!isPharmacy && (
          <button onClick={() => setShowForm(v => !v)}
            className="flex items-center gap-2 bg-emerald-600 hover:bg-emerald-700 text-white px-4 py-2 rounded-lg text-sm font-medium transition-colors">
            <Plus size={16} /> {t('طلب جديد')}
          </button>
        )}
      </div>

      {/* نموذج الطلب */}
      {showForm && (
        <div className="bg-white rounded-2xl shadow-sm border border-gray-100 p-6 mb-6">
          <h2 className="font-semibold text-gray-800 mb-5">{t('طلب دواء جديد')}</h2>
          <form onSubmit={submitOrder} className="space-y-5">

            {/* نوع الطلب */}
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-2">{t('طريقة الطلب *')}</label>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                {Object.entries(ORDER_TYPES).map(([val, { label, icon: Icon }]) => (
                  <label key={val}
                    className={`flex items-center gap-3 p-3 rounded-xl border-2 cursor-pointer transition-colors
                      ${orderType === val ? 'border-emerald-500 bg-emerald-50' : 'border-gray-200 hover:border-gray-300'}`}>
                    <input type="radio" name="order_type" value={val} checked={orderType === val}
                      onChange={() => setOrderType(val)} className="sr-only" />
                    <Icon size={18} className={orderType === val ? 'text-emerald-600' : 'text-gray-400'} />
                    <span className={`text-sm font-medium ${orderType === val ? 'text-emerald-700' : 'text-gray-700'}`}>{t(label)}</span>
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
                  className="w-full text-sm text-gray-500 file:ml-3 file:py-1.5 file:px-3 file:rounded-lg file:border-0 file:text-sm file:bg-emerald-50 file:text-emerald-700 hover:file:bg-emerald-100" />
                {prescriptionImage && <p className="text-xs text-emerald-600 mt-1">✓ {prescriptionImage.name}</p>}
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
                    className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-emerald-500 outline-none"
                    value={selectedPrescriptionId} onChange={e => setSelectedPrescriptionId(e.target.value)}>
                    <option value="">{t('-- اختر وصفة --')}</option>
                    {prescriptions.map(rx => (
                      <option key={rx.id} value={rx.id}>
                        {t('وصفة #{id} — {count} دواء — {date}', { id: rx.id, count: rx.items?.length || '?', date: rx.created_at ? new Date(rx.created_at).toLocaleDateString(document.documentElement.lang === 'en' ? 'en-GB' : 'ar-SA') : '' })}
                      </option>
                    ))}
                  </select>
                )}
              </div>
            )}

            {/* قائمة الأدوية (للإدخال اليدوي وعند الرغبة في التعديل) */}
            {(orderType === 'manual' || orderType === 'paper_prescription') && (
              <div>
                <div className="flex items-center justify-between mb-2">
                  <label className="text-sm font-medium text-gray-700">
                    {orderType === 'paper_prescription' ? t('أدوية الوصفة (اختياري — تُستخرج تلقائياً)') : t('الأدوية المطلوبة *')}
                  </label>
                  <button type="button" onClick={addMed}
                    className="text-xs text-emerald-600 hover:text-emerald-800 flex items-center gap-1">
                    <Plus size={13}/> {t('إضافة دواء')}
                  </button>
                </div>
                <div className="space-y-2">
                  {medications.map((m, i) => (
                    <div key={i} className="bg-gray-50 rounded-xl p-3 space-y-2">
                      <div className="grid grid-cols-2 md:grid-cols-5 gap-2">
                        <input className="border border-gray-200 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-emerald-500 outline-none"
                          value={m.name} onChange={e => updateMed(i, 'name', e.target.value)} placeholder={t('اسم الدواء')} />
                        <input className="border border-gray-200 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-emerald-500 outline-none"
                          value={m.concentration} onChange={e => updateMed(i, 'concentration', e.target.value)} placeholder={t('التركيز (مثال: 500 مجم)')} />
                        <select className="border border-gray-200 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-emerald-500 outline-none bg-white"
                          value={m.form} onChange={e => updateMed(i, 'form', e.target.value)}>
                          <option value="">{t('الشكل الدوائي')}</option>
                          {['أقراص', 'كبسولات', 'شراب', 'حقن', 'كريم', 'قطرات', 'بخاخ', 'أخرى'].map(f => <option key={f} value={f}>{t(f)}</option>)}
                        </select>
                        <input className="border border-gray-200 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-emerald-500 outline-none"
                          value={m.quantity} onChange={e => updateMed(i, 'quantity', e.target.value)} placeholder={t('الكمية')} />
                        <div className="flex gap-1">
                          <input className="flex-1 border border-gray-200 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-emerald-500 outline-none"
                            value={m.notes} onChange={e => updateMed(i, 'notes', e.target.value)} placeholder={t('ملاحظات')} />
                          {i > 0 && (
                            <button type="button" onClick={() => removeMed(i)}
                              className="p-2 text-red-400 hover:text-red-600"><Trash2 size={15}/></button>
                          )}
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* الصيدلية المشتركة: بحث بالاسم/المدينة أو الأقرب للموقع */}
            <PharmacyPicker value={selectedPharmacyId}
              onChange={(id, pharmacy) => { setSelectedPharmacyId(id); setPreferredPharmacy(pharmacy?.name || '') }} />

            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">{t('طريقة الاستلام')}</label>
              <select value={fulfillmentMethod} onChange={e => setFulfillmentMethod(e.target.value)}
                className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-emerald-500 outline-none">
                <option value="pickup">{t('استلام من الصيدلية')}</option>
                <option value="delivery">{t('توصيل إلى المنزل')}</option>
              </select>
            </div>
            {fulfillmentMethod === 'delivery' && (
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">{t('عنوان التوصيل *')}</label>
                <input required value={deliveryAddress} onChange={e => setDeliveryAddress(e.target.value)}
                  placeholder={t('العنوان بالتفصيل')}
                  className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-emerald-500 outline-none" />
              </div>
            )}

            {/* ملاحظات */}
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">{t('ملاحظات')}</label>
              <textarea rows={2} className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-emerald-500 outline-none"
                value={orderNotes} onChange={e => setOrderNotes(e.target.value)} placeholder={t('أي معلومات إضافية...')} />
            </div>

            <p className="text-xs text-gray-500">{t('السعر يحدد عند الطلب، والتوفر تؤكده الصيدلية.')}</p>
            <div className="flex gap-3 justify-end">
              <button type="button" onClick={() => setShowForm(false)} className="px-4 py-2 text-sm text-gray-600 hover:text-gray-800">{t('إلغاء')}</button>
              <button type="submit" disabled={busy}
                className="bg-emerald-600 hover:bg-emerald-700 text-white px-6 py-2 rounded-lg text-sm font-medium disabled:opacity-60">
                {busy ? t('جاري الإرسال...') : t('إرسال الطلب')}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Tabs */}
      <div className="flex gap-1 bg-white rounded-xl p-1 border border-gray-100 mb-6 overflow-x-auto">
        {tabs.map(tabItem => (
          <button key={tabItem.key} onClick={() => setTab(tabItem.key)}
            className={`flex-shrink-0 px-4 py-2 rounded-lg text-sm font-medium transition-colors
              ${tab === tabItem.key ? 'bg-emerald-600 text-white' : 'text-gray-600 hover:bg-gray-50'}`}>
            {t(tabItem.label)}
            <span className={`mr-1.5 text-xs px-1.5 py-0.5 rounded-full
              ${tab === tabItem.key ? 'bg-emerald-500 text-white' : 'bg-gray-100 text-gray-500'}`}>
              {orders.filter(o => tabItem.key === 'all' || o.status === tabItem.key).length}
            </span>
          </button>
        ))}
      </div>

      {/* القائمة */}
      {loading ? (
        <div className="flex justify-center py-16"><div className="animate-spin rounded-full h-10 w-10 border-b-2 border-emerald-600" /></div>
      ) : filtered.length === 0 ? (
        <div className="text-center py-16 text-gray-400">
          <ShoppingBag size={40} className="mx-auto mb-3 opacity-40" />
          <p>{t('لا توجد طلبات')}</p>
        </div>
      ) : (
        <div className="space-y-3">
          {filtered.map(order => {
            const cfg = STATUS_CONFIG[order.status] || STATUS_CONFIG.pending
            const Icon = cfg.icon
            const TypeCfg = ORDER_TYPES[order.order_type] || ORDER_TYPES.manual
            const TypeIcon = TypeCfg.icon
            return (
              <div key={order.id} className="bg-white rounded-2xl shadow-sm border border-gray-100 overflow-hidden">
                <div className="flex items-center justify-between p-4 cursor-pointer hover:bg-gray-50"
                  onClick={() => setExpanded(expanded === order.id ? null : order.id)}>
                  <div className="flex items-center gap-3">
                    <div className="bg-emerald-50 text-emerald-600 p-2 rounded-lg"><TypeIcon size={18} /></div>
                    <div>
                      <p className="font-semibold text-gray-800">{t(TypeCfg.label)} <span className="text-xs text-gray-400">#{order.id}</span></p>
                      <p className="text-xs text-gray-500">
                        {t('{count} دواء', { count: order.medications?.length || 0 })}
                        {order.preferred_pharmacy_name && <> · {order.preferred_pharmacy_name}</>} · <a className="text-emerald-700 hover:underline" target="_blank" rel="noopener noreferrer" onClick={e => e.stopPropagation()} href={`https://wa.me/?text=${encodeURIComponent(`طلب دواء من صحتي رقم #${order.id}`)}`}>{t('مشاركة واتساب')}</a>
                        {' · '}{new Date(order.created_at).toLocaleDateString(document.documentElement.lang === 'en' ? 'en-GB' : 'ar-SA')}
                      </p>
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium ${cfg.color}`}>
                      <Icon size={11}/> {t(cfg.label)}
                    </span>
                    {expanded === order.id ? <ChevronUp size={16} className="text-gray-400"/> : <ChevronDown size={16} className="text-gray-400"/>}
                  </div>
                </div>

                {expanded === order.id && (
                  <div className="border-t border-gray-50 p-4 bg-gray-50/50">
                    <OrderSteps order={order} />
                    {/* أدوية */}
                    {order.medications?.length > 0 && (
                      <div className="bg-white rounded-xl border border-gray-100 p-3 mb-3">
                        <h4 className="text-xs font-semibold text-gray-600 mb-2">{t('الأدوية المطلوبة')}</h4>
                        <div className="space-y-1.5">
                          {order.medications.map((m, i) => (
                            <div key={i} className="flex items-center gap-3 text-sm">
                              <Pill size={13} className="text-emerald-500 flex-shrink-0"/>
                              <span className="font-medium">{m.name}</span>
                              {(m.concentration || m.dosage) && <span className="text-gray-400">({m.concentration || m.dosage})</span>}
                              {m.form && <span className="text-gray-400">{t(m.form)}</span>}
                              {m.quantity && <span className="text-gray-400">× {m.quantity}</span>}
                              {m.notes && <span className="text-gray-400 text-xs">— {m.notes}</span>}
                            </div>
                          ))}
                        </div>
                      </div>
                    )}

                    {/* صورة الوصفة */}
                    {order.prescription_image_path && (
                      <div className="mb-3">
                        <button type="button" onClick={() => openUpload(order.prescription_image_path)}
                          className="inline-flex items-center gap-1 text-sm text-emerald-600 hover:underline bg-emerald-50 px-3 py-1.5 rounded-lg">
                          <Upload size={13}/> {order.prescription_image_name || t('صورة الوصفة')}
                        </button>
                      </div>
                    )}

                    {order.notes && <p className="text-sm text-gray-500 mb-3">{t('ملاحظات: {notes}', { notes: order.notes })}</p>}

                    {/* التوصيل والمندوب */}
                    {order.fulfillment_method === 'delivery' && (
                      <div className="bg-white rounded-xl border border-gray-100 p-3 mb-3">
                        <h4 className="text-xs font-semibold text-gray-600 mb-2">{t('التوصيل إلى المنزل')}</h4>
                        <p className="text-sm text-gray-600">{t('العنوان: {address}', { address: order.delivery_address || '—' })}</p>
                        {order.courier_name && (
                          <p className="text-sm text-gray-600 mt-1">{t('المندوب: {name}', { name: order.courier_name })}{order.courier_phone && <> — {order.courier_phone}</>}</p>
                        )}
                        {order.courier_notes && <p className="text-sm text-gray-500 mt-1">{t('ملاحظات المندوب: {notes}', { notes: order.courier_notes })}</p>}
                        {order.out_for_delivery_at && <p className="text-xs text-gray-400 mt-1">{t('خرج للتوصيل في {date}', { date: new Date(order.out_for_delivery_at).toLocaleDateString(document.documentElement.lang === 'en' ? 'en-GB' : 'ar-SA') })}</p>}
                        {order.delivered_at && <p className="text-xs text-gray-400 mt-1">{t('تم التوصيل في {date}', { date: new Date(order.delivered_at).toLocaleDateString(document.documentElement.lang === 'en' ? 'en-GB' : 'ar-SA') })}</p>}
                      </div>
                    )}

                    {/* إرسال مندوب توصيل */}
                    {isPharmacy && order.status === 'confirmed' && order.fulfillment_method === 'delivery' && (
                      <div className="bg-white rounded-xl border border-orange-100 p-3 mb-3 space-y-2">
                        <h4 className="text-xs font-semibold text-gray-600">{t('إرسال مندوب توصيل')}</h4>
                        <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                          <input className="border border-gray-200 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-emerald-500 outline-none"
                            value={courierInputs[order.id]?.name || ''}
                            onChange={e => setCourierInputs(c => ({ ...c, [order.id]: { ...c[order.id], name: e.target.value } }))}
                            placeholder={t('اسم المندوب *')} />
                          <input className="border border-gray-200 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-emerald-500 outline-none"
                            value={courierInputs[order.id]?.phone || ''}
                            onChange={e => setCourierInputs(c => ({ ...c, [order.id]: { ...c[order.id], phone: e.target.value } }))}
                            placeholder={t('رقم هاتف المندوب *')} />
                        </div>
                        <input className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-emerald-500 outline-none"
                          value={courierInputs[order.id]?.notes || ''}
                          onChange={e => setCourierInputs(c => ({ ...c, [order.id]: { ...c[order.id], notes: e.target.value } }))}
                          placeholder={t('ملاحظات للمندوب (اختياري)')} />
                        <button onClick={() => handleAssignCourier(order.id)} disabled={busy}
                          className="flex items-center gap-1 bg-orange-50 text-orange-700 border border-orange-200 hover:bg-orange-100 px-3 py-1.5 rounded-lg text-xs font-medium disabled:opacity-60">
                          <Truck size={13}/> {t('إرسال المندوب')}
                        </button>
                      </div>
                    )}

                    {/* الاسترجاع */}
                    {(['dispensed', 'delivered'].includes(order.status)) && (
                      <div className="bg-white rounded-xl border border-amber-100 p-3 mb-3 space-y-2">
                        <h4 className="text-xs font-semibold text-gray-600">{t('استرجاع الدواء')}</h4>
                        {order.return_status && order.return_status !== 'none' ? (
                          <>
                            <p className="text-sm text-gray-700">{t(RETURN_LABELS[order.return_status] || order.return_status)}</p>
                            {order.return_reason && <p className="text-xs text-gray-500">{t('السبب: {reason}', { reason: order.return_reason })}</p>}
                            {order.return_decision_note && <p className="text-xs text-gray-500">{t('رد الصيدلية: {note}', { note: order.return_decision_note })}</p>}
                          </>
                        ) : !isPharmacy ? (
                          <>
                            <p className="text-xs text-gray-500">{t('يمكنك طلب الاسترجاع خلال 14 يومًا من الاستلام. التسوية المالية تتم مع الصيدلية مباشرة.')}</p>
                            <input className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-emerald-500 outline-none"
                              value={returnInputs[order.id]?.reason || ''}
                              onChange={e => setReturnInputs(r => ({ ...r, [order.id]: { ...r[order.id], reason: e.target.value } }))}
                              placeholder={t('سبب الاسترجاع *')} />
                            <button onClick={() => handleReturnRequest(order.id)} disabled={busy}
                              className="bg-amber-50 text-amber-700 border border-amber-200 hover:bg-amber-100 px-3 py-1.5 rounded-lg text-xs font-medium disabled:opacity-60">
                              {t('طلب استرجاع')}
                            </button>
                          </>
                        ) : null}
                        {isPharmacy && order.return_status === 'requested' && (
                          <>
                            <input className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:ring-2 focus:ring-emerald-500 outline-none"
                              value={returnInputs[order.id]?.note || ''}
                              onChange={e => setReturnInputs(r => ({ ...r, [order.id]: { ...r[order.id], note: e.target.value } }))}
                              placeholder={t('ملاحظة القرار (سبب الرفض مطلوب عند الرفض)')} />
                            <div className="flex flex-wrap gap-2">
                              <button onClick={() => handleReturnDecision(order.id, 'approved')} disabled={busy}
                                className="bg-green-50 text-green-700 border border-green-200 hover:bg-green-100 px-3 py-1.5 rounded-lg text-xs font-medium disabled:opacity-60">
                                {t('الموافقة على الاسترجاع')}
                              </button>
                              <button onClick={() => handleReturnDecision(order.id, 'rejected')} disabled={busy}
                                className="bg-red-50 text-red-700 border border-red-200 hover:bg-red-100 px-3 py-1.5 rounded-lg text-xs font-medium disabled:opacity-60">
                                {t('رفض الاسترجاع')}
                              </button>
                            </div>
                          </>
                        )}
                        {isPharmacy && order.return_status === 'approved' && (
                          <button onClick={() => handleReturnDecision(order.id, 'completed')} disabled={busy}
                            className="bg-green-50 text-green-700 border border-green-200 hover:bg-green-100 px-3 py-1.5 rounded-lg text-xs font-medium disabled:opacity-60">
                            {t('تأكيد اكتمال الاسترجاع')}
                          </button>
                        )}
                      </div>
                    )}

                    {/* إجراءات الصيدلية */}
                    <div className="flex flex-wrap gap-2 mt-2">
                      {isPharmacy && order.status === 'pending' && (
                        <button onClick={() => handleAction(order.id, 'confirm')} disabled={busy}
                          className="flex items-center gap-1 bg-blue-50 text-blue-700 border border-blue-200 hover:bg-blue-100 px-3 py-1.5 rounded-lg text-xs font-medium disabled:opacity-60">
                          <CheckCircle size={13}/> {t('تأكيد الطلب')}
                        </button>
                      )}
                      {isPharmacy && ['pending', 'confirmed'].includes(order.status) && order.fulfillment_method !== 'delivery' && (
                        <button onClick={() => handleAction(order.id, 'dispense')} disabled={busy}
                          className="flex items-center gap-1 bg-green-50 text-green-700 border border-green-200 hover:bg-green-100 px-3 py-1.5 rounded-lg text-xs font-medium disabled:opacity-60">
                          <CheckCircle size={13}/> {t('صرف الدواء')}
                        </button>
                      )}
                      {isPharmacy && order.status === 'out_for_delivery' && (
                        <button onClick={() => handleDelivered(order.id)} disabled={busy}
                          className="flex items-center gap-1 bg-green-50 text-green-700 border border-green-200 hover:bg-green-100 px-3 py-1.5 rounded-lg text-xs font-medium disabled:opacity-60">
                          <CheckCircle size={13}/> {t('تأكيد التوصيل')}
                        </button>
                      )}
                      {!isPharmacy && order.status === 'out_for_delivery' && (
                        <button onClick={() => handleDelivered(order.id)} disabled={busy}
                          className="flex items-center gap-1 bg-green-50 text-green-700 border border-green-200 hover:bg-green-100 px-3 py-1.5 rounded-lg text-xs font-medium disabled:opacity-60">
                          <CheckCircle size={13}/> {t('تأكيد الاستلام')}
                        </button>
                      )}
                      {!isPharmacy && ['pending', 'confirmed'].includes(order.status) && (
                        <button onClick={() => handleCancel(order.id)} disabled={busy}
                          className="flex items-center gap-1 bg-red-50 text-red-700 border border-red-200 hover:bg-red-100 px-3 py-1.5 rounded-lg text-xs font-medium disabled:opacity-60">
                          <XCircle size={13}/> {t('إلغاء الطلب')}
                        </button>
                      )}
                      {order.dispensed_at && (
                        <span className="text-xs text-gray-400">{t('صُرف في {date}', { date: new Date(order.dispensed_at).toLocaleDateString(document.documentElement.lang === 'en' ? 'en-GB' : 'ar-SA') })}</span>
                      )}
                    </div>
                  </div>
                )}
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
