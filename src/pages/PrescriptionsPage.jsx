import { useState, useEffect, useCallback } from 'react'
import { useAuth } from '../contexts/AuthContext'
import { useLanguage } from '../contexts/LanguageContext'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import PharmacyPicker from '../components/PharmacyPicker'
import {
  FileText, Plus, Send, CheckCircle, XCircle, Clock,
  Pill, RefreshCw, ChevronDown, User, Stethoscope,
  Calendar, AlertCircle, Trash2
} from 'lucide-react'

const API = '/api'

const STATUS_CONFIG = {
  active:            { label: 'نشطة',             color: 'bg-emerald-100 text-emerald-700', icon: CheckCircle },
  sent_to_pharmacy:  { label: 'أُرسلت للصيدلية',  color: 'bg-blue-100 text-blue-700',      icon: Send },
  dispensed:         { label: 'تم الصرف',          color: 'bg-purple-100 text-purple-700',  icon: CheckCircle },
  cancelled:         { label: 'ملغاة',             color: 'bg-red-100 text-red-700',        icon: XCircle },
}

const DRUG_FORMS = ['أقراص', 'كبسولات', 'شراب', 'حقن', 'كريم', 'قطرات', 'بخاخ', 'أخرى']
const FREQUENCIES = ['مرة يومياً', 'مرتان يومياً', 'ثلاث مرات يومياً', 'كل 8 ساعات', 'كل 6 ساعات', 'عند الحاجة', 'أسبوعياً']

function StatusBadge({ status }) {
  const { t } = useLanguage()
  const cfg = STATUS_CONFIG[status] || STATUS_CONFIG.active
  const Icon = cfg.icon
  return (
    <span className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-medium ${cfg.color}`}>
      <Icon className="w-3 h-3" />
      {t(cfg.label)}
    </span>
  )
}

function PrescriptionCard({ rx, onAction, userType }) {
  const { t } = useLanguage()
  const [expanded, setExpanded] = useState(false)

  return (
    <div className="rounded-2xl border bg-white shadow-sm border-gray-100">
      <div className="p-5">
        <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3">
          <div className="flex items-start gap-3">
            <div className="w-12 h-12 rounded-xl bg-purple-600 flex items-center justify-center shrink-0">
              <FileText className="w-6 h-6 text-white" />
            </div>
            <div>
              {userType === 'patient' ? (
                <p className="font-semibold text-gray-900">{rx.doctor?.name || t('طبيب')}</p>
              ) : userType === 'doctor' ? (
                <p className="font-semibold text-gray-900">{rx.patient?.name || t('مريض')}</p>
              ) : (
                <p className="font-semibold text-gray-900">{t('وصفة #{id}', { id: rx.id })}</p>
              )}
              <p className="text-sm text-gray-500">
                {userType === 'patient' ? rx.doctor?.specialization : rx.patient?.phone || ''}
              </p>
              <div className="flex flex-wrap items-center gap-3 mt-1.5 text-sm text-gray-600">
                <span className="flex items-center gap-1">
                  <Calendar className="w-3.5 h-3.5" />
                  {new Date(rx.created_at).toLocaleDateString(document.documentElement.lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn', { year: 'numeric', month: 'long', day: 'numeric' })}
                </span>
                <span className="flex items-center gap-1">
                  <Pill className="w-3.5 h-3.5" />
                  {rx.items?.length || 0} {rx.items?.length === 1 ? t('دواء') : t('أدوية')}
                </span>
                {rx.valid_until && (
                  <span className="text-xs bg-gray-100 px-2 py-0.5 rounded-md">
                    {t('صالحة حتى: {date}', { date: new Date(rx.valid_until).toLocaleDateString(document.documentElement.lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn') })}
                  </span>
                )}
              </div>
            </div>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <StatusBadge status={rx.status} />
            <button onClick={() => setExpanded(e => !e)} className="text-gray-400 hover:text-gray-600 p-1">
              <ChevronDown className={`w-4 h-4 transition-transform ${expanded ? 'rotate-180' : ''}`} />
            </button>
          </div>
        </div>

        {expanded && (
          <div className="mt-4 pt-4 border-t border-gray-50">
            {rx.diagnosis && (
              <p className="text-sm text-gray-600 mb-3"><span className="font-medium">{t('التشخيص:')}</span> {rx.diagnosis}</p>
            )}
            {rx.notes && (
              <p className="text-sm text-gray-600 mb-3"><span className="font-medium">{t('ملاحظات:')}</span> {rx.notes}</p>
            )}
            {rx.pharmacy_name && (
              <p className="text-sm text-gray-600 mb-3"><span className="font-medium">{t('الصيدلية:')}</span> {rx.pharmacy_name}</p>
            )}
            {rx.dispensed_at && (
              <p className="text-sm text-gray-600 mb-3">
                <span className="font-medium">{t('تاريخ الصرف:')}</span> {new Date(rx.dispensed_at).toLocaleString(document.documentElement.lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn')}
                {rx.dispensed_by && ` — ${rx.dispensed_by}`}
              </p>
            )}
            {/* الأدوية */}
            <div className="space-y-2 mt-3">
              <p className="text-sm font-semibold text-gray-800">{t('الأدوية الموصوفة:')}</p>
              {rx.items?.map(item => (
                <div key={item.id} className="bg-gray-50 rounded-xl p-3">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <p className="font-medium text-gray-900 text-sm">{item.drug_name}</p>
                      {item.generic_name && <p className="text-xs text-gray-500">{item.generic_name}</p>}
                    </div>
                    <span className="text-xs bg-purple-100 text-purple-700 px-2 py-0.5 rounded-md shrink-0">{item.form ? t(item.form) : ''}</span>
                  </div>
                  <div className="mt-2 flex flex-wrap gap-2 text-xs text-gray-600">
                    <span className="bg-white border rounded-md px-2 py-0.5">{t('الجرعة: {dosage}', { dosage: item.dosage })}</span>
                    <span className="bg-white border rounded-md px-2 py-0.5">{t('التكرار:')} {t(item.frequency)}</span>
                    {item.duration && <span className="bg-white border rounded-md px-2 py-0.5">{t('المدة: {duration}', { duration: item.duration })}</span>}
                    {item.quantity && <span className="bg-white border rounded-md px-2 py-0.5">{t('الكمية: {quantity}', { quantity: item.quantity })}</span>}
                  </div>
                  {item.instructions && <p className="text-xs text-gray-500 mt-1.5 italic">{item.instructions}</p>}
                </div>
              ))}
            </div>
          </div>
        )}

        {/* أزرار الإجراءات */}
        <div className="mt-4 flex flex-wrap gap-2">
          {userType === 'patient' && rx.status === 'active' && (
            <Button size="sm" className="bg-emerald-600 hover:bg-emerald-700 text-white flex items-center gap-1.5"
              onClick={() => onAction('order', rx)}>
              <Pill className="w-3.5 h-3.5" /> {t('طلب شراء الدواء')}
            </Button>
          )}
          {userType === 'doctor' && rx.status === 'active' && (
            <>
              <Button size="sm" className="bg-blue-600 hover:bg-blue-700 text-white flex items-center gap-1.5"
                onClick={() => onAction('send', rx)}>
                <Send className="w-3.5 h-3.5" /> {t('إرسال للصيدلية')}
              </Button>
              <Button size="sm" variant="outline" className="text-red-600 border-red-200 hover:bg-red-50"
                onClick={() => onAction('cancel', rx)}>{t('إلغاء الوصفة')}</Button>
            </>
          )}
          {userType === 'doctor' && rx.status === 'sent_to_pharmacy' && (
            <Button size="sm" className="bg-emerald-600 hover:bg-emerald-700 text-white flex items-center gap-1.5"
              onClick={() => onAction('dispense', rx)}>
              <CheckCircle className="w-3.5 h-3.5" /> {t('تأكيد الصرف')}
            </Button>
          )}
          {userType === 'pharmacy' && rx.status === 'sent_to_pharmacy' && (
            <Button size="sm" className="bg-emerald-600 hover:bg-emerald-700 text-white flex items-center gap-1.5"
              onClick={() => onAction('dispense', rx)}>
              <CheckCircle className="w-3.5 h-3.5" /> {t('تأكيد الصرف')}
            </Button>
          )}
        </div>
      </div>
    </div>
  )
}

// ── نموذج إنشاء وصفة ──────────────────────────────
function CreatePrescriptionModal({ onClose, onCreated, token, initialPatientId = '' }) {
  const { t } = useLanguage()
  const [patients, setPatients] = useState([])
  const [form, setForm] = useState({ patient_id: initialPatientId, diagnosis: '', notes: '', valid_until: '' })
  const [items, setItems] = useState([{ drug_name: '', generic_name: '', dosage: '', form: '', frequency: '', duration: '', quantity: '', instructions: '' }])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    fetch(`${API}/auth/patients`, { headers: { Authorization: `Bearer ${token}` } })
      .then(r => r.json())
      .then(d => setPatients(d.patients || []))
      .catch(() => {})
  }, [token])

  const setField = (k, v) => setForm(f => ({ ...f, [k]: v }))
  const setItem  = (i, k, v) => setItems(prev => prev.map((it, idx) => idx === i ? { ...it, [k]: v } : it))
  const addItem  = () => setItems(prev => [...prev, { drug_name: '', generic_name: '', dosage: '', form: '', frequency: '', duration: '', quantity: '', instructions: '' }])
  const removeItem = (i) => { if (items.length > 1) setItems(prev => prev.filter((_, idx) => idx !== i)) }

  const submit = async () => {
    if (!form.patient_id) { setError(t('يرجى اختيار المريض')); return }
    const validItems = items.filter(it => it.drug_name && it.dosage && it.frequency)
    if (validItems.length === 0) { setError(t('يرجى إضافة دواء واحد على الأقل بجميع الحقول المطلوبة')); return }
    setLoading(true); setError('')
    try {
      const res = await fetch(`${API}/prescriptions`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...form, patient_id: parseInt(form.patient_id), items: validItems })
      })
      const data = await res.json()
      if (res.ok) onCreated(data.prescription)
      else setError(data.message || t('حدث خطأ'))
    } finally { setLoading(false) }
  }

  return (
    <div className="fixed inset-0 bg-black/50 flex items-start justify-center z-50 p-4 overflow-y-auto">
      <div className="bg-white rounded-2xl shadow-xl w-full max-w-2xl my-8">
        <div className="p-6 border-b sticky top-0 bg-white rounded-t-2xl z-10">
          <h2 className="text-xl font-bold text-gray-900">{t('وصفة طبية جديدة')}</h2>
        </div>
        <div className="p-6 space-y-5">
          {error && <div className="bg-red-50 text-red-600 rounded-xl p-3 text-sm">{t(error)}</div>}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">{t('المريض *')}</label>
              <select value={form.patient_id} onChange={e => setField('patient_id', e.target.value)}
                className="w-full border rounded-xl px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-purple-500">
                <option value="">{t('اختر مريضاً…')}</option>
                {patients.map(p => (
                  <option key={p.id} value={p.id}>{p.first_name} {p.last_name}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">{t('صالحة حتى')}</label>
              <input type="date" value={form.valid_until} onChange={e => setField('valid_until', e.target.value)}
                min={new Date().toISOString().split('T')[0]}
                className="w-full border rounded-xl px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-purple-500" />
            </div>
          </div>
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">{t('التشخيص')}</label>
            <Input value={form.diagnosis} onChange={e => setField('diagnosis', e.target.value)} placeholder={t('التشخيص الطبي…')} />
          </div>
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">{t('ملاحظات')}</label>
            <textarea value={form.notes} onChange={e => setField('notes', e.target.value)}
              className="w-full border rounded-xl px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-purple-500 resize-none"
              rows={2} placeholder={t('ملاحظات إضافية…')} />
          </div>

          {/* الأدوية */}
          <div>
            <div className="flex items-center justify-between mb-3">
              <label className="text-sm font-semibold text-gray-800">{t('الأدوية *')}</label>
              <Button size="sm" variant="outline" onClick={addItem} className="flex items-center gap-1 text-xs">
                <Plus className="w-3.5 h-3.5" /> {t('إضافة دواء')}
              </Button>
            </div>
            <div className="space-y-4">
              {items.map((item, i) => (
                <div key={i} className="border rounded-xl p-4 bg-gray-50">
                  <div className="flex items-center justify-between mb-3">
                    <span className="text-sm font-medium text-gray-700">{t('دواء {n}', { n: i + 1 })}</span>
                    {items.length > 1 && (
                      <button onClick={() => removeItem(i)} className="text-red-400 hover:text-red-600 p-1">
                        <Trash2 className="w-4 h-4" />
                      </button>
                    )}
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label className="text-xs text-gray-600 mb-1 block">{t('اسم الدواء *')}</label>
                      <Input value={item.drug_name} onChange={e => setItem(i, 'drug_name', e.target.value)} placeholder={t('اسم الدواء التجاري')} />
                    </div>
                    <div>
                      <label className="text-xs text-gray-600 mb-1 block">{t('الاسم العلمي')}</label>
                      <Input value={item.generic_name} onChange={e => setItem(i, 'generic_name', e.target.value)} placeholder={t('الاسم العلمي (اختياري)')} />
                    </div>
                    <div>
                      <label className="text-xs text-gray-600 mb-1 block">{t('الجرعة *')}</label>
                      <Input value={item.dosage} onChange={e => setItem(i, 'dosage', e.target.value)} placeholder={t('مثال: 500 مجم')} />
                    </div>
                    <div>
                      <label className="text-xs text-gray-600 mb-1 block">{t('الشكل الدوائي')}</label>
                      <select value={item.form} onChange={e => setItem(i, 'form', e.target.value)}
                        className="w-full border rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-purple-500 bg-white">
                        <option value="">{t('اختر…')}</option>
                        {DRUG_FORMS.map(f => <option key={f} value={f}>{t(f)}</option>)}
                      </select>
                    </div>
                    <div>
                      <label className="text-xs text-gray-600 mb-1 block">{t('تكرار الجرعة *')}</label>
                      <select value={item.frequency} onChange={e => setItem(i, 'frequency', e.target.value)}
                        className="w-full border rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-purple-500 bg-white">
                        <option value="">{t('اختر…')}</option>
                        {FREQUENCIES.map(f => <option key={f} value={f}>{t(f)}</option>)}
                      </select>
                    </div>
                    <div>
                      <label className="text-xs text-gray-600 mb-1 block">{t('مدة العلاج')}</label>
                      <Input value={item.duration} onChange={e => setItem(i, 'duration', e.target.value)} placeholder={t('مثال: 7 أيام')} />
                    </div>
                    <div>
                      <label className="text-xs text-gray-600 mb-1 block">{t('الكمية')}</label>
                      <Input value={item.quantity} onChange={e => setItem(i, 'quantity', e.target.value)} placeholder={t('مثال: 20 قرص')} />
                    </div>
                    <div className="sm:col-span-2">
                      <label className="text-xs text-gray-600 mb-1 block">{t('تعليمات خاصة')}</label>
                      <Input value={item.instructions} onChange={e => setItem(i, 'instructions', e.target.value)} placeholder={t('مثال: تؤخذ بعد الأكل')} />
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
        <div className="p-6 border-t flex gap-3 justify-end sticky bottom-0 bg-white rounded-b-2xl">
          <Button variant="outline" onClick={onClose}>{t('إلغاء')}</Button>
          <Button onClick={submit} disabled={loading} className="bg-purple-600 hover:bg-purple-700 text-white">
            {loading ? t('جاري الإنشاء…') : t('إنشاء الوصفة')}
          </Button>
        </div>
      </div>
    </div>
  )
}

// ── طلب شراء دواء (المريض): من وصفة نشطة كما هي، أو طلب حر بالاسم والتركيز ──
function OrderMedicineModal({ rx, onClose, token }) {
  const { t } = useLanguage()
  const [pharmacyId, setPharmacyId] = useState('')
  const [fulfillment, setFulfillment] = useState('pickup')
  const [address, setAddress] = useState('')
  const [notes, setNotes] = useState('')
  const [meds, setMeds] = useState([{ name: '', concentration: '', form: '', quantity: '', notes: '' }])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [order, setOrder] = useState(null)

  const setMed = (i, k, v) => setMeds(prev => prev.map((m, idx) => idx === i ? { ...m, [k]: v } : m))

  const submit = async () => {
    if (!pharmacyId) { setError(t('اختر صيدلية مسجلة على المنصة أولًا')); return }
    if (fulfillment === 'delivery' && !address.trim()) { setError(t('اكتب عنوان التوصيل أولًا')); return }
    const validMeds = meds.filter(m => m.name.trim())
    if (!rx && validMeds.length === 0) { setError(t('اكتب اسم دواء واحد على الأقل')); return }
    setLoading(true); setError('')
    try {
      const res = await fetch(`${API}/pharmacy-orders`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify(rx ? {
          order_type: 'from_prescription',
          source_prescription_id: rx.id,
          preferred_pharmacy_id: parseInt(pharmacyId),
          fulfillment_method: fulfillment,
          delivery_address: fulfillment === 'delivery' ? address.trim() : '',
          notes: notes.trim(),
        } : {
          order_type: 'manual',
          medications_json: JSON.stringify(validMeds),
          preferred_pharmacy_id: parseInt(pharmacyId),
          fulfillment_method: fulfillment,
          delivery_address: fulfillment === 'delivery' ? address.trim() : '',
          notes: notes.trim(),
        })
      })
      const data = await res.json()
      if (res.ok) setOrder(data)
      else setError(data.message || t('حدث خطأ'))
    } catch {
      setError(t('تعذر إرسال الطلب، حاول مرة أخرى'))
    } finally { setLoading(false) }
  }

  return (
    <div className="fixed inset-0 bg-black/50 flex items-start justify-center z-50 p-4 overflow-y-auto">
      <div className="bg-white rounded-2xl shadow-xl w-full max-w-lg my-8">
        <div className="p-6 border-b">
          <h2 className="text-xl font-bold text-gray-900">{t('طلب شراء الدواء')}</h2>
          <p className="text-sm text-gray-500 mt-1">
            {rx
              ? t('أدوية الوصفة كما هي من غير أي تعديل، والسعر يحدد عند الطلب.')
              : t('اطلب دواءً بالاسم والتركيز من صيدلية مشتركة. السعر يحدد عند الطلب، والتوفر تؤكده الصيدلية.')}
          </p>
        </div>
        {order ? (
          <div className="p-6 space-y-4 text-center">
            <CheckCircle className="w-12 h-12 text-emerald-500 mx-auto" />
            <p className="font-semibold text-gray-900">{t('تم إرسال طلب الدواء بنجاح')}</p>
            <p className="text-sm text-gray-600">{t('رقم الطلب')} <span className="font-bold">#{order.id}</span></p>
            <div className="flex flex-wrap gap-3 justify-center pt-2">
              <a className="inline-flex items-center gap-1.5 bg-emerald-600 hover:bg-emerald-700 text-white text-sm font-medium px-4 py-2 rounded-xl"
                target="_blank" rel="noopener noreferrer"
                href={`https://wa.me/?text=${encodeURIComponent(`${t('طلب دواء من صحتي')} ${t('رقم الطلب')} #${order.id}`)}`}>
                {t('مشاركة واتساب')}
              </a>
              <a className="inline-flex items-center gap-1.5 border border-gray-200 hover:bg-gray-50 text-sm font-medium px-4 py-2 rounded-xl" href="/medication-orders">
                {t('متابعة طلبات الأدوية')}
              </a>
              <Button variant="outline" onClick={onClose}>{t('إغلاق')}</Button>
            </div>
          </div>
        ) : (
          <>
            <div className="p-6 space-y-4">
              {error && <div className="bg-red-50 text-red-600 rounded-xl p-3 text-sm">{t(error)}</div>}

              {rx ? (
                <div className="space-y-2">
                  <p className="text-sm font-semibold text-gray-800">{t('الأدوية الموصوفة:')}</p>
                  {rx.items?.map(item => (
                    <div key={item.id} className="bg-gray-50 rounded-xl p-3 text-sm">
                      <p className="font-medium text-gray-900">{item.drug_name}{item.generic_name ? ` — ${item.generic_name}` : ''}</p>
                      <p className="text-xs text-gray-600 mt-1">
                        {[item.dosage, item.form ? t(item.form) : '', t(item.frequency), item.duration, item.quantity].filter(Boolean).join(' · ')}
                      </p>
                      {item.instructions && <p className="text-xs text-gray-500 mt-1 italic">{item.instructions}</p>}
                    </div>
                  ))}
                </div>
              ) : (
                <div className="space-y-3">
                  <div className="flex items-center justify-between">
                    <p className="text-sm font-semibold text-gray-800">{t('الأدوية المطلوبة *')}</p>
                    <button type="button" onClick={() => setMeds(prev => [...prev, { name: '', concentration: '', form: '', quantity: '', notes: '' }])}
                      className="text-xs text-emerald-600 hover:text-emerald-800 flex items-center gap-1">
                      <Plus className="w-3.5 h-3.5" /> {t('إضافة دواء')}
                    </button>
                  </div>
                  {meds.map((m, i) => (
                    <div key={i} className="bg-gray-50 rounded-xl p-3 space-y-2">
                      <div className="grid grid-cols-2 gap-2">
                        <Input value={m.name} onChange={e => setMed(i, 'name', e.target.value)} placeholder={t('اسم الدواء *')} />
                        <Input value={m.concentration} onChange={e => setMed(i, 'concentration', e.target.value)} placeholder={t('التركيز (مثال: 500 مجم)')} />
                        <select value={m.form} onChange={e => setMed(i, 'form', e.target.value)}
                          className="w-full border rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500 bg-white">
                          <option value="">{t('الشكل الدوائي')}</option>
                          {DRUG_FORMS.map(f => <option key={f} value={f}>{t(f)}</option>)}
                        </select>
                        <Input value={m.quantity} onChange={e => setMed(i, 'quantity', e.target.value)} placeholder={t('الكمية (مثال: علبة)')} />
                      </div>
                      <div className="flex gap-2">
                        <Input value={m.notes} onChange={e => setMed(i, 'notes', e.target.value)} placeholder={t('ملاحظات على الدواء')} />
                        {meds.length > 1 && (
                          <button type="button" onClick={() => setMeds(prev => prev.filter((_, idx) => idx !== i))}
                            className="p-2 text-red-400 hover:text-red-600 shrink-0">
                            <Trash2 className="w-4 h-4" />
                          </button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}

              <PharmacyPicker token={token} value={pharmacyId} onChange={setPharmacyId} />

              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">{t('طريقة الاستلام')}</label>
                <select value={fulfillment} onChange={e => setFulfillment(e.target.value)}
                  className="w-full border rounded-xl px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500 bg-white">
                  <option value="pickup">{t('استلام من الصيدلية')}</option>
                  <option value="delivery">{t('توصيل للمنزل')}</option>
                </select>
              </div>
              {fulfillment === 'delivery' && (
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">{t('عنوان التوصيل *')}</label>
                  <Input value={address} onChange={e => setAddress(e.target.value)} placeholder={t('العنوان بالتفصيل…')} />
                </div>
              )}
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">{t('ملاحظات')}</label>
                <textarea value={notes} onChange={e => setNotes(e.target.value)} rows={2}
                  className="w-full border rounded-xl px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500 resize-none"
                  placeholder={t('ملاحظات إضافية للصيدلية…')} />
              </div>
              <p className="text-xs text-gray-500">{t('السعر يحدد عند الطلب')}</p>
            </div>
            <div className="p-6 border-t flex gap-3 justify-end">
              <Button variant="outline" onClick={onClose}>{t('إلغاء')}</Button>
              <Button onClick={submit} disabled={loading || !pharmacyId}
                className="bg-emerald-600 hover:bg-emerald-700 text-white flex items-center gap-1.5">
                <Send className="w-3.5 h-3.5" />
                {loading ? t('جاري الإرسال…') : t('إرسال طلب الشراء')}
              </Button>
            </div>
          </>
        )}
      </div>
    </div>
  )
}

function SendPharmacyModal({ rx, onClose, onSent, token }) {
  const { t } = useLanguage()
  const [pharmacyName, setPharmacyName] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const submit = async () => {
    setLoading(true); setError('')
    try {
      const res = await fetch(`${API}/prescriptions/${rx.id}/send-pharmacy`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ pharmacy_name: pharmacyName || 'الصيدلية' })
      })
      const data = await res.json()
      if (res.ok) onSent(data.prescription)
      else setError(data.message || t('حدث خطأ'))
    } finally { setLoading(false) }
  }

  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
      <div className="bg-white rounded-2xl shadow-xl w-full max-w-sm">
        <div className="p-6 border-b">
          <h2 className="text-xl font-bold text-gray-900">{t('إرسال إلى الصيدلية')}</h2>
        </div>
        <div className="p-6 space-y-4">
          {error && <div className="bg-red-50 text-red-600 rounded-xl p-3 text-sm">{t(error)}</div>}
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">{t('اسم الصيدلية')}</label>
            <Input value={pharmacyName} onChange={e => setPharmacyName(e.target.value)} placeholder={t('اسم الصيدلية (اختياري)')} />
          </div>
          <p className="text-sm text-gray-500">{t('سيتم إرسال الوصفة إلى الصيدلية المحددة لصرفها للمريض.')}</p>
        </div>
        <div className="p-6 border-t flex gap-3 justify-end">
          <Button variant="outline" onClick={onClose}>{t('إلغاء')}</Button>
          <Button onClick={submit} disabled={loading} className="bg-blue-600 hover:bg-blue-700 text-white flex items-center gap-1.5">
            <Send className="w-3.5 h-3.5" />
            {loading ? t('جاري الإرسال…') : t('إرسال')}
          </Button>
        </div>
      </div>
    </div>
  )
}

export default function PrescriptionsPage() {
  const { t } = useLanguage()
  const { user, token, isDoctor } = useAuth()
  const initialPatientId = new URLSearchParams(window.location.search).get('patient_id') || ''
  const isPharmacy = user?.user_type === 'pharmacy'

  const [prescriptions, setPrescriptions] = useState([])
  const [loading, setLoading]             = useState(true)
  const [activeTab, setActiveTab]         = useState('all')
  const [modal, setModal]                 = useState(null) // { type, rx? }
  const [toast, setToast]                 = useState('')

  const showToast = (msg) => { setToast(msg); setTimeout(() => setToast(''), 3000) }

  const fetchPrescriptions = useCallback(async () => {
    setLoading(true)
    try {
      const res = await fetch(`${API}/prescriptions`, { headers: { Authorization: `Bearer ${token}` } })
      const data = await res.json()
      setPrescriptions(data.prescriptions || [])
    } finally { setLoading(false) }
  }, [token])

  useEffect(() => { fetchPrescriptions() }, [fetchPrescriptions])

  const updateRx = (updated) => {
    setPrescriptions(prev => prev.map(rx => rx.id === updated.id ? updated : rx))
    setModal(null)
  }

  const handleAction = async (type, rx) => {
    if (type === 'order') { setModal({ type: 'order', rx }); return }
    if (type === 'send') { setModal({ type: 'send', rx }); return }
    if (type === 'cancel') {
      if (!window.confirm(t('هل تريد إلغاء هذه الوصفة؟'))) return
      const res = await fetch(`${API}/prescriptions/${rx.id}/cancel`, {
        method: 'POST', headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' }
      })
      if (res.ok) { updateRx({ ...rx, status: 'cancelled' }); showToast(t('تم إلغاء الوصفة')) }
      return
    }
    if (type === 'dispense') {
      const dispensedBy = window.prompt(t('اسم الصيدلي / الصيدلية:'), user?.profile?.legal_name || 'الصيدلية') || 'الصيدلية'
      const res = await fetch(`${API}/prescriptions/${rx.id}/dispense`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ dispensed_by: dispensedBy })
      })
      const data = await res.json()
      if (res.ok) { updateRx(data.prescription); showToast(t('تم تأكيد صرف الوصفة ✓')) }
      return
    }
  }

  const userType = isDoctor ? 'doctor' : isPharmacy ? 'pharmacy' : 'patient'

  const tabs = isDoctor
    ? [
        { key: 'all',           label: 'جميع الوصفات' },
        { key: 'active',        label: 'نشطة' },
        { key: 'sent_to_pharmacy', label: 'أُرسلت للصيدلية' },
        { key: 'dispensed',     label: 'تم الصرف' },
      ]
    : isPharmacy
    ? [
        { key: 'sent_to_pharmacy', label: 'وصفات للصرف' },
        { key: 'dispensed',        label: 'تم الصرف' },
      ]
    : [
        { key: 'all',       label: 'جميع الوصفات' },
        { key: 'active',    label: 'نشطة' },
        { key: 'dispensed', label: 'تم الصرف' },
      ]

  const filtered = activeTab === 'all'
    ? prescriptions
    : prescriptions.filter(rx => rx.status === activeTab)

  return (
    <div className="min-h-screen bg-gray-50">
      {/* هيدر */}
      <div className="bg-gradient-to-l from-purple-700 to-violet-600 text-white">
        <div className="max-w-4xl mx-auto px-4 py-8">
          <div className="flex items-center justify-between">
            <div>
              <h1 className="text-2xl font-bold">{t('الوصفات الدوائية')}</h1>
              <p className="text-purple-100 mt-1 text-sm">
                {isDoctor ? t('إدارة وصفاتك الطبية') : isPharmacy ? t('وصفات للصرف') : t('وصفاتك الطبية')}
              </p>
            </div>
            {isDoctor && (
              <Button onClick={() => setModal({ type: 'create' })}
                className="bg-white text-purple-700 hover:bg-purple-50 font-semibold flex items-center gap-2">
                <Plus className="w-4 h-4" /> {t('وصفة جديدة')}
              </Button>
            )}
            {!isDoctor && !isPharmacy && (
              <div className="flex flex-wrap gap-2">
                <Button onClick={() => setModal({ type: 'order-free' })}
                  className="bg-white text-purple-700 hover:bg-purple-50 font-semibold flex items-center gap-2">
                  <Pill className="w-4 h-4" /> {t('طلب شراء دواء')}
                </Button>
                <a href="/medication-orders"
                  className="inline-flex items-center gap-2 bg-white/15 hover:bg-white/25 text-white font-semibold px-4 py-2 rounded-lg text-sm">
                  {t('متابعة طلباتي')}
                </a>
              </div>
            )}
          </div>

          {/* إحصائيات */}
          <div className="grid grid-cols-4 gap-3 mt-6">
            {[
              { label: 'الكل',           value: prescriptions.length,                                        key: 'all' },
              { label: 'نشطة',           value: prescriptions.filter(r => r.status === 'active').length,    key: 'active' },
              { label: 'بالصيدلية',     value: prescriptions.filter(r => r.status === 'sent_to_pharmacy').length, key: 'sent' },
              { label: 'تم الصرف',     value: prescriptions.filter(r => r.status === 'dispensed').length,  key: 'dispensed' },
            ].map(s => (
              <div key={s.key} className="bg-white/10 rounded-xl p-3 text-center">
                <p className="text-2xl font-bold text-white">{s.value}</p>
                <p className="text-xs mt-0.5 text-purple-200">{t(s.label)}</p>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* المحتوى */}
      <div className="max-w-4xl mx-auto px-4 py-6">
        {/* تابز */}
        <div className="flex gap-1 bg-white rounded-xl p-1 shadow-sm border border-gray-100 mb-6 overflow-x-auto">
          {tabs.map(tabItem => (
            <button key={tabItem.key} onClick={() => setActiveTab(tabItem.key)}
              className={`flex-1 min-w-fit px-4 py-2 rounded-lg text-sm font-medium transition-colors whitespace-nowrap ${activeTab === tabItem.key ? 'bg-purple-600 text-white shadow-sm' : 'text-gray-600 hover:bg-gray-50'}`}>
              {t(tabItem.label)}
            </button>
          ))}
        </div>

        {loading ? (
          <div className="flex items-center justify-center py-20">
            <RefreshCw className="w-8 h-8 text-purple-400 animate-spin" />
          </div>
        ) : filtered.length === 0 ? (
          <div className="text-center py-20">
            <FileText className="w-12 h-12 text-gray-300 mx-auto mb-4" />
            <p className="text-gray-500 font-medium">{t('لا توجد وصفات')}</p>
            {isDoctor && (
              <Button onClick={() => setModal({ type: 'create' })} className="mt-4 bg-purple-600 hover:bg-purple-700 text-white">
                {t('أنشئ وصفة الآن')}
              </Button>
            )}
            {!isDoctor && !isPharmacy && (
              <div className="mt-4 flex flex-wrap gap-3 justify-center">
                <Button onClick={() => setModal({ type: 'order-free' })} className="bg-emerald-600 hover:bg-emerald-700 text-white flex items-center gap-1.5">
                  <Pill className="w-4 h-4" /> {t('طلب شراء دواء')}
                </Button>
                <a href="/medication-orders" className="inline-flex items-center border border-gray-200 hover:bg-gray-50 text-sm font-medium px-4 py-2 rounded-xl">
                  {t('متابعة طلباتي')}
                </a>
              </div>
            )}
          </div>
        ) : (
          <div className="space-y-4">
            {filtered.map(rx => (
              <PrescriptionCard key={rx.id} rx={rx} onAction={handleAction} userType={userType} />
            ))}
          </div>
        )}
      </div>

      {/* نوافذ */}
      {modal?.type === 'create' && (
        <CreatePrescriptionModal token={token} initialPatientId={initialPatientId} onClose={() => setModal(null)}
          onCreated={rx => { setPrescriptions(prev => [rx, ...prev]); setModal(null); showToast(t('تم إنشاء الوصفة ✓')) }} />
      )}
      {modal?.type === 'order' && (
        <OrderMedicineModal token={token} rx={modal.rx} onClose={() => setModal(null)} />
      )}
      {modal?.type === 'order-free' && (
        <OrderMedicineModal token={token} rx={null} onClose={() => setModal(null)} />
      )}
      {modal?.type === 'send' && (
        <SendPharmacyModal token={token} rx={modal.rx} onClose={() => setModal(null)}
          onSent={rx => { updateRx(rx); showToast(t('تم إرسال الوصفة للصيدلية ✓')) }} />
      )}

      {/* Toast */}
      {toast && (
        <div className="fixed bottom-6 left-1/2 -translate-x-1/2 bg-gray-900 text-white px-6 py-3 rounded-xl shadow-xl text-sm font-medium z-50">
          {t(toast)}
        </div>
      )}
    </div>
  )
}
