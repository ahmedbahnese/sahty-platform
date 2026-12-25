import { useState, useEffect, useCallback, useRef } from 'react'
import { useAuth } from '../contexts/AuthContext'
import { loadTranslator, useLanguage } from '../contexts/LanguageContext'
import { printMedicalDocument } from '../lib/printDocument'
import { formatReadingValue, formatTime12h, groupByDate } from '../lib/vitalSigns'
import {
  labCategoryLabel, labPreparation, referenceDose, routeLabel, sampleLabel,
} from '../lib/dictionaryOrders'
import AgeDobField from '../components/AgeDobField'
import DictionaryAutocomplete from '../components/orders/DictionaryAutocomplete'
import { drugBadges } from '../components/DrugDictionarySearch'
import VitalSignsSection, { VITAL_FIELDS, groupVitalSigns } from '../components/VitalSignsSection'
import BloodGasTable, { ABG_FIELDS } from '../components/BloodGasTable'
import { EditDeleteButtons, optimisticDelete } from '../components/RecordActionButtons'
import VisitLogSection, { visitLine } from '../components/VisitLogSection'
import MedicalDocumentsSection from '../components/MedicalDocumentsSection'
import {
  AddToCalendarButton, ReminderDaysPicker, browserTimezone,
} from '../components/MedicationReminderControls'
import { calcAge, formatDob } from '../lib/age'
import { bmiInfo } from '../lib/bmi'
import { useSearchParams } from 'react-router-dom'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '../components/ui/tabs'
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card'
import { Button } from '../components/ui/button'
import { Input } from '../components/ui/input'
import { Badge } from '../components/ui/badge'
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from '../components/ui/dialog'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '../components/ui/select'
import {
  Activity, AlertTriangle, Pill, Syringe, FlaskConical,
  RadioTower, History, Stethoscope, Plus, Pencil, Trash2,
  ClipboardList, Loader2, FileText, Camera, Upload, X,
  Weight, Ruler, Droplets, Heart, CheckCircle2, Clock,
  AlertCircle, ChevronDown, ChevronUp, FileDown, User, Building2,
  ZoomIn, Zap, Phone, MapPin, CalendarDays
} from 'lucide-react'

const API = '/api/medical-record'

export function useMedicalRecordApi(token, base = API) {
  const headers = { 'Authorization': `Bearer ${token}`, 'Content-Type': 'application/json' }
  const get = (path) => fetch(`${base}${path}`, { headers }).then(r => r.json())
  const post = (path, body) => fetch(`${base}${path}`, { method: 'POST', headers, body: JSON.stringify(body) }).then(r => r.json())
  const put = (path, body) => fetch(`${base}${path}`, { method: 'PUT', headers, body: JSON.stringify(body) }).then(r => r.json())
  const del = async (path) => {
    const res = await fetch(`${base}${path}`, { method: 'DELETE', headers })
    const data = await res.json().catch(() => ({}))
    if (!res.ok) throw new Error(data.message || data.error || 'تعذر الحذف — لم يُحذف شيء، حاول مرة أخرى')
    return data
  }
  return { get, post, put, del }
}

const useApi = useMedicalRecordApi

function FieldRow({ label, value, children }) {
  return (
    <div className="flex flex-col gap-1">
      <label className="text-xs font-medium text-gray-500">{label}</label>
      {children || <p className="text-sm text-gray-800">{value || '—'}</p>}
    </div>
  )
}

// اختيار لغة التقرير الشامل قبل عرضه: عربي أو English، للتقرير
// وحده (عرضًا وطباعة/PDF وصورة) دون تغيير لغة واجهة الموقع.
export function ReportLanguageDialog({ open, onClose, onChoose }) {
  const { t } = useLanguage()
  return (
    <Dialog open={open} onOpenChange={(o) => { if (!o) onClose() }}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <FileDown className="w-5 h-5" /> {t('تقرير طبي شامل')}
          </DialogTitle>
        </DialogHeader>
        <div className="space-y-3 py-2">
          <p className="text-sm font-bold">{t('اختر لغة التقرير')}</p>
          <p className="text-xs text-gray-500">
            {t('يظهر التقرير ويُطبع باللغة التي تختارها، دون تغيير لغة الموقع.')}
          </p>
          <div className="grid grid-cols-2 gap-3">
            <Button data-report-lang="ar" onClick={() => onChoose('ar')}
              className="min-h-14 bg-blue-600 text-base font-extrabold hover:bg-blue-700">
              عربي
            </Button>
            <Button data-report-lang="en" onClick={() => onChoose('en')}
              variant="outline" className="min-h-14 text-base font-extrabold">
              English
            </Button>
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>{t('إلغاء')}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

// خلية جدول التقرير: نص أو {text,rowSpan} (تاريخ مرة واحدة لكل يوم).
export const reportCellText = (cell) => (
  cell && typeof cell === 'object' ? (cell.text || '—') : (cell || '—'))

const severityColors = { mild: 'bg-yellow-100 text-yellow-800', moderate: 'bg-orange-100 text-orange-800', severe: 'bg-red-100 text-red-800' }
const statusColors = { active: 'bg-blue-100 text-blue-800', chronic: 'bg-purple-100 text-purple-800', resolved: 'bg-green-100 text-green-800', normal: 'bg-green-100 text-green-800', abnormal: 'bg-orange-100 text-orange-800', critical: 'bg-red-100 text-red-800' }
const statusLabels = { active: 'نشط', chronic: 'مزمن', resolved: 'شُفي', normal: 'طبيعي', abnormal: 'غير طبيعي', critical: 'حرج' }
const severityLabels = { mild: 'خفيف', moderate: 'متوسط', severe: 'شديد' }
const scanTypeLabels = { xray: 'أشعة X', mri: 'رنين مغناطيسي', ct: 'أشعة مقطعية', ultrasound: 'موجات صوتية', pet: 'PET Scan', mammo: 'ماموجرام' }
const outcomeLabels = { successful: 'ناجحة', complicated: 'مع مضاعفات', failed: 'فاشلة' }
const labWorkflowLabels = { pending: 'قيد الانتظار', in_progress: 'جارٍ التنفيذ', completed: 'مكتمل', cancelled: 'ملغي' }
const labWorkflowColors = { pending: 'bg-amber-100 text-amber-800', in_progress: 'bg-blue-100 text-blue-800', completed: 'bg-green-100 text-green-800', cancelled: 'bg-gray-100 text-gray-600' }
const medStatusLabels = { active: 'جارٍ', scheduled: 'لم يبدأ بعد', stopped: 'موقوف', completed: 'منتهٍ' }

// ── مكوّن رفع/تصوير صورة ──
function ImageUpload({ label, value, onChange }) {
  const { t } = useLanguage()
  const inputRef = useRef()

  // صورة طبية بلا فقد: الأصل كما هو (الخادم يضغط lossless فقط).
  // لا تصغير أبعاد ولا WebP lossy كنسخة وحيدة لأشعة/تقرير.
  const handleChange = async (e) => {
    const file = e.target.files[0]
    e.target.value = ''
    if (!file) return
    if (file.size > 4 * 1024 * 1024) {
      const { showActionToast } = await import('../components/RecordActionButtons')
      showActionToast('حجم الصورة أكبر من 4 ميجابايت — ارفع أصلًا أصغر أو PDF، ولن نصغّرها بفقد حفاظًا على دقتها الطبية', 'error')
      return
    }
    const reader = new FileReader()
    reader.onload = () => onChange(reader.result)
    reader.readAsDataURL(file)
  }

  const handleCamera = () => {
    inputRef.current.setAttribute('capture', 'environment')
    inputRef.current.click()
  }
  const handleUpload = () => {
    inputRef.current.removeAttribute('capture')
    inputRef.current.click()
  }

  return (
    <div className="col-span-2">
      <label className="text-xs font-medium text-gray-500 block mb-1.5">{label}</label>
      <input ref={inputRef} type="file" accept="image/*" onChange={handleChange} className="hidden" />
      
      {value ? (
        <div className="relative rounded-lg border border-gray-200 overflow-hidden bg-gray-50">
          <img src={value} alt={t('صورة مرفقة')} className="w-full max-h-52 object-contain" />
          <button
            type="button"
            onClick={() => onChange(null)}
            className="absolute top-2 left-2 bg-red-500 hover:bg-red-600 text-white rounded-full w-7 h-7 flex items-center justify-center shadow"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      ) : (
        <div className="flex gap-2">
          <button
            type="button"
            onClick={handleCamera}
            className="flex-1 border-2 border-dashed border-gray-300 rounded-lg py-3 px-2 text-sm text-gray-500 hover:border-blue-400 hover:text-blue-600 flex items-center justify-center gap-1.5 transition-colors"
          >
            <Camera className="w-4 h-4" /> {t('تصوير')}
          </button>
          <button
            type="button"
            onClick={handleUpload}
            className="flex-1 border-2 border-dashed border-gray-300 rounded-lg py-3 px-2 text-sm text-gray-500 hover:border-blue-400 hover:text-blue-600 flex items-center justify-center gap-1.5 transition-colors"
          >
            <Upload className="w-4 h-4" /> {t('رفع صورة')}
          </button>
        </div>
      )}
    </div>
  )
}

// ── بطاقة المقاييس الحيوية للمريض ──
function PatientVitalsCard({ api }) {
  const { t, lang } = useLanguage()
  const { refreshUser } = useAuth()
  const [profile, setProfile] = useState(null)
  const [editing, setEditing] = useState(false)
  const [form, setForm] = useState({})
  const [loading, setLoading] = useState(false)

  const load = useCallback(() => {
    api.get('/patient-profile').then(d => {
      if (d.id) { setProfile(d); setForm({ height: d.height || '', weight: d.weight || '', blood_type: d.blood_type || '', date_of_birth: d.date_of_birth || '', phone: d.phone || '', address: d.address || '' }) }
    })
  }, [api])

  useEffect(() => { load() }, [load])

  const [saveError, setSaveError] = useState('')
  const save = async () => {
    setLoading(true); setSaveError('')
    const res = await api.put('/patient-vitals', form)
    setLoading(false)
    if (res?.message && !res?.date_of_birth && !res?.height && !res?.weight) {
      setSaveError(res.message); return
    }
    refreshUser(); setEditing(false); load()
  }

  if (!profile) return null

  const age = calcAge(profile.date_of_birth)

  const bmi = bmiInfo(profile.height, profile.weight, age)

  const bloodTypeColors = { 'A+': 'bg-red-100 text-red-800', 'A-': 'bg-red-100 text-red-800', 'B+': 'bg-blue-100 text-blue-800', 'B-': 'bg-blue-100 text-blue-800', 'AB+': 'bg-purple-100 text-purple-800', 'AB-': 'bg-purple-100 text-purple-800', 'O+': 'bg-green-100 text-green-800', 'O-': 'bg-green-100 text-green-800' }

  return (
    <Card className="mb-6 border-blue-100 bg-gradient-to-l from-blue-50 to-white shadow-sm">
      <CardContent className="p-4">
        <div className="flex items-start justify-between gap-4">
          <div className="flex items-center gap-3 flex-wrap flex-1">
            <div className="flex items-center gap-1.5 bg-white rounded-lg px-3 py-2 border shadow-sm">
              <User className="w-4 h-4 text-blue-500" />
              <span className="text-sm font-semibold text-gray-800">{profile.first_name} {profile.last_name}</span>
              {age !== null && <span className="text-xs text-gray-500">({t('{age} سنة', { age })})</span>}
            </div>
            {profile.blood_type && (
              <div className={`flex items-center gap-1.5 rounded-lg px-3 py-2 border shadow-sm ${bloodTypeColors[profile.blood_type] || 'bg-gray-100'}`}>
                <Droplets className="w-4 h-4" />
                <span className="text-sm font-bold">{profile.blood_type}</span>
              </div>
            )}
            {profile.height && (
              <div className="flex items-center gap-1.5 bg-white rounded-lg px-3 py-2 border shadow-sm">
                <Ruler className="w-4 h-4 text-teal-500" />
                <span className="text-sm text-gray-700">{t('{height} سم', { height: profile.height })}</span>
              </div>
            )}
            {profile.weight && (
              <div className="flex items-center gap-1.5 bg-white rounded-lg px-3 py-2 border shadow-sm">
                <Weight className="w-4 h-4 text-orange-500" />
                <span className="text-sm text-gray-700">{t('{weight} كجم', { weight: profile.weight })}</span>
              </div>
            )}
            {bmi.bmi !== null && (
              <div className="flex items-center gap-1.5 bg-white rounded-lg px-3 py-2 border shadow-sm" title={t(bmi.note)}>
                <Activity className="w-4 h-4 text-indigo-500" />
                <span className="text-sm text-gray-700">{t('BMI {bmi} — {category}', { bmi: bmi.bmi, category: t(bmi.category) })}</span>
              </div>
            )}
            {profile.date_of_birth && (
              <div className="flex items-center gap-1.5 bg-white rounded-lg px-3 py-2 border shadow-sm">
                <CalendarDays className="w-4 h-4 text-violet-500" />
                <span className="text-sm text-gray-700">{formatDob(profile.date_of_birth)}</span>
              </div>
            )}
            {profile.phone && (
              <div className="flex items-center gap-1.5 bg-white rounded-lg px-3 py-2 border shadow-sm">
                <Phone className="w-4 h-4 text-emerald-500" />
                <span className="text-sm text-gray-700" dir="ltr">{profile.phone}</span>
              </div>
            )}
            {profile.address && (
              <div className="flex items-center gap-1.5 bg-white rounded-lg px-3 py-2 border shadow-sm">
                <MapPin className="w-4 h-4 text-rose-500" />
                <span className="text-sm text-gray-700">{profile.address}</span>
              </div>
            )}
            {profile.allergies?.length > 0 && (
              <div className="flex items-center gap-1.5 bg-red-50 rounded-lg px-3 py-2 border border-red-200 shadow-sm">
                <AlertTriangle className="w-4 h-4 text-red-500" />
                <span className="text-sm text-red-700 font-medium">
                  {t('حساسية: {list}', { list: profile.allergies.map(a => a.allergen).join(lang === 'en' ? ', ' : '، ') })}
                </span>
              </div>
            )}
          </div>
          <Button size="sm" variant="outline" onClick={() => setEditing(true)} className="shrink-0">
            <Pencil className="w-3.5 h-3.5 ml-1" /> {t('تعديل')}
          </Button>
        </div>
        {bmi.bmi !== null && (
          <p className="mt-2 text-xs text-gray-500">{t(bmi.note)}</p>
        )}
        {!profile.date_of_birth && (
          <button type="button" onClick={() => setEditing(true)}
            className="mt-3 flex w-full items-center gap-2 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-right text-sm font-semibold text-amber-900">
            <AlertCircle className="h-4 w-4 shrink-0" />
            {t('تاريخ ميلادك غير مسجل، فلا يظهر عمر. اضغط هنا لكتابة تاريخ ميلادك الصحيح — تاريخ التسجيل ليس تاريخ ميلادك.')}
          </button>
        )}
      </CardContent>

      <Dialog open={editing} onOpenChange={setEditing}>
        <DialogContent className="max-w-md">
          <DialogHeader><DialogTitle>{t('تحديث البيانات الحيوية')}</DialogTitle></DialogHeader>
          <div className="grid grid-cols-2 gap-4 py-2">
            <div>
              <label className="text-xs font-medium text-gray-600 block mb-1">{t('الطول (سم)')}</label>
              <Input type="number" placeholder="170" value={form.height || ''} onChange={e => setForm({ ...form, height: e.target.value })} />
            </div>
            <div>
              <label className="text-xs font-medium text-gray-600 block mb-1">{t('الوزن (كجم)')}</label>
              <Input type="number" placeholder="70" value={form.weight || ''} onChange={e => setForm({ ...form, weight: e.target.value })} />
            </div>
            <div>
              <label className="text-xs font-medium text-ink-muted block mb-1">{t('السن / تاريخ الميلاد')}</label>
              <AgeDobField id="record_date_of_birth" value={form.date_of_birth || ''}
                onChange={v => setForm({ ...form, date_of_birth: v })} />
            </div>
            <div>
              <label className="text-xs font-medium text-gray-600 block mb-1">{t('رقم التليفون')}</label>
              <Input type="tel" dir="ltr" placeholder="01012345678" value={form.phone || ''} onChange={e => setForm({ ...form, phone: e.target.value })} />
            </div>
            <div className="col-span-2">
              <label className="text-xs font-medium text-gray-600 block mb-1">{t('العنوان')}</label>
              <Input placeholder={t('العنوان')} value={form.address || ''} onChange={e => setForm({ ...form, address: e.target.value })} />
            </div>
            <div className="col-span-2">
              <label className="text-xs font-medium text-gray-600 block mb-1">{t('فصيلة الدم')}</label>
              <Select value={form.blood_type || ''} onValueChange={v => setForm({ ...form, blood_type: v })}>
                <SelectTrigger><SelectValue placeholder={t('اختر فصيلة الدم')} /></SelectTrigger>
                <SelectContent>
                  {['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-'].map(bt => (
                    <SelectItem key={bt} value={bt}>{bt}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          </div>
          {saveError && <p role="alert" className="rounded-lg border border-red-300 bg-red-50 px-3 py-2 text-sm font-semibold text-red-800">{t(saveError)}</p>}
          <DialogFooter>
            <Button variant="outline" onClick={() => setEditing(false)}>{t('إلغاء')}</Button>
            <Button onClick={save} disabled={loading} className="bg-blue-600 hover:bg-blue-700">
              {loading ? <Loader2 className="w-4 h-4 animate-spin" /> : t('حفظ')}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Card>
  )
}

// ── قائمة عامة ──
function SectionList({ items, renderCard, onAdd, addLabel }) {
  const { t } = useLanguage()
  return (
    <div className="space-y-4">
      <div className="flex justify-end">
        <Button onClick={onAdd} className="gap-2 bg-blue-600 hover:bg-blue-700">
          <Plus className="w-4 h-4" /> {addLabel}
        </Button>
      </div>
      {items.length === 0 ? (
        <div className="text-center py-16 text-gray-400">
          <FileText className="w-12 h-12 mx-auto mb-3 opacity-30" />
          <p>{t('لا توجد سجلات بعد')}</p>
        </div>
      ) : (
        <div className="grid gap-4">{items.map(renderCard)}</div>
      )}
    </div>
  )
}

// ══════════════════════════════════════════════
// الأمراض
// ══════════════════════════════════════════════
function DiseasesTab({ api }) {
  const { t } = useLanguage()
  const [items, setItems] = useState([])
  const [open, setOpen] = useState(false)
  const [editing, setEditing] = useState(null)
  const [form, setForm] = useState({})
  const [loading, setLoading] = useState(false)
  const [saveError, setSaveError] = useState('')

  const load = useCallback(() => api.get('/diseases').then(d => Array.isArray(d) && setItems(d)), [api])
  useEffect(() => { load() }, [load])

  const openAdd = () => { setEditing(null); setForm({ status: 'active' }); setOpen(true) }
  const openEdit = (item) => { setEditing(item); setForm({ ...item }); setOpen(true) }
  const save = async () => {
    if (!String(form.name || '').trim()) { setSaveError(t('اسم المرض مطلوب')); return }
    setLoading(true); setSaveError('')
    const res = editing ? await api.put(`/diseases/${editing.id}`, form) : await api.post('/diseases', form)
    setLoading(false)
    if (res.id) { await load(); setOpen(false) }
    else setSaveError(res.message || t('تعذر الحفظ — بياناتك كما كتبتها، حاول مرة أخرى'))
  }
  const remove = (id) => optimisticDelete({ items, setItems, id, t,
    confirmText: 'هل تريد حذف هذا السجل؟', successText: 'تم حذف السجل بنجاح',
    failureText: 'تعذر حذف السجل — لم يُحذف شيء، حاول مرة أخرى',
    request: () => api.del(`/diseases/${id}`) })

  return (
    <>
      <SectionList items={items} addLabel={t('إضافة مرض')} onAdd={openAdd} renderCard={(d) => (
        <Card key={d.id} className="border-r-4 border-r-blue-500">
          <CardContent className="p-5">
            <div className="flex items-start justify-between gap-4">
              <div className="flex-1 grid grid-cols-2 md:grid-cols-3 gap-4">
                <FieldRow label={t('اسم المرض')} value={d.name} />
                <FieldRow label={t('رمز ICD')} value={d.icd_code} />
                <FieldRow label={t('الحالة')}><Badge className={statusColors[d.status] || 'bg-gray-100'}>{t(statusLabels[d.status] || d.status)}</Badge></FieldRow>
                <FieldRow label={t('الشدة')}>{d.severity && <Badge className={severityColors[d.severity]}>{t(severityLabels[d.severity])}</Badge>}</FieldRow>
                <FieldRow label={t('تاريخ التشخيص')} value={d.diagnosis_date} />
                <FieldRow label={t('الطبيب المعالج')} value={d.treating_doctor} />
                <FieldRow label={t('المستشفى / العيادة')} value={d.hospital} />
                <FieldRow label={t('تاريخ الشفاء')} value={d.resolution_date} />
                {d.treatment_summary && <div className="col-span-full"><FieldRow label={t('ملخص العلاج')} value={d.treatment_summary} /></div>}
                {d.notes && <div className="col-span-full"><FieldRow label={t('ملاحظات')} value={d.notes} /></div>}
                {d.attachment_data && (
                  <div className="col-span-full">
                    <p className="text-xs font-medium text-gray-500 mb-1">{t('الروشتة المرفقة')}</p>
                    <img src={d.attachment_data} alt={t('الروشتة')} className="max-h-32 rounded border object-contain bg-gray-50" />
                  </div>
                )}
              </div>
              <div className="flex gap-2 shrink-0">
                <EditDeleteButtons compact itemName={d.name || d.allergen || d.test_name || d.vaccine_name || d.scan_type || ''} onEdit={() => openEdit(d)} onDelete={() => remove(d.id)} />
              </div>
            </div>
          </CardContent>
        </Card>
      )} />

      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-lg">
          <DialogHeader><DialogTitle>{editing ? t('تعديل مرض') : t('إضافة مرض')}</DialogTitle></DialogHeader>
          <div className="grid grid-cols-2 gap-4 py-2">
            <div className="col-span-2"><Input placeholder={t('اسم المرض *')} value={form.name || ''} onChange={e => setForm({ ...form, name: e.target.value })} /></div>
            <Input placeholder={t('رمز ICD')} value={form.icd_code || ''} onChange={e => setForm({ ...form, icd_code: e.target.value })} />
            <Select value={form.status || 'active'} onValueChange={v => setForm({ ...form, status: v })}>
              <SelectTrigger><SelectValue placeholder={t('الحالة')} /></SelectTrigger>
              <SelectContent><SelectItem value="active">{t('نشط')}</SelectItem><SelectItem value="chronic">{t('مزمن')}</SelectItem><SelectItem value="resolved">{t('شُفي')}</SelectItem></SelectContent>
            </Select>
            <Select value={form.severity || ''} onValueChange={v => setForm({ ...form, severity: v })}>
              <SelectTrigger><SelectValue placeholder={t('الشدة')} /></SelectTrigger>
              <SelectContent><SelectItem value="mild">{t('خفيف')}</SelectItem><SelectItem value="moderate">{t('متوسط')}</SelectItem><SelectItem value="severe">{t('شديد')}</SelectItem></SelectContent>
            </Select>
            <Input type="date" value={form.diagnosis_date || ''} onChange={e => setForm({ ...form, diagnosis_date: e.target.value })} />
            <Input placeholder={t('الطبيب المعالج')} value={form.treating_doctor || ''} onChange={e => setForm({ ...form, treating_doctor: e.target.value })} />
            <Input placeholder={t('المستشفى / العيادة')} value={form.hospital || ''} onChange={e => setForm({ ...form, hospital: e.target.value })} />
            <Input type="date" value={form.resolution_date || ''} onChange={e => setForm({ ...form, resolution_date: e.target.value })} />
            <div className="col-span-2"><Input placeholder={t('ملخص العلاج')} value={form.treatment_summary || ''} onChange={e => setForm({ ...form, treatment_summary: e.target.value })} /></div>
            <div className="col-span-2"><Input placeholder={t('ملاحظات')} value={form.notes || ''} onChange={e => setForm({ ...form, notes: e.target.value })} /></div>
            <ImageUpload label={t('📋 صورة الروشتة (اختياري)')} value={form.attachment_data || null} onChange={v => setForm({ ...form, attachment_data: v })} />
          </div>
          {saveError && <p role="alert" className="rounded-lg border border-red-300 bg-red-50 px-3 py-2 text-sm font-semibold text-red-800">{saveError}</p>}
          <DialogFooter>
            <Button variant="outline" onClick={() => setOpen(false)}>{t('إلغاء')}</Button>
            <Button onClick={save} disabled={loading} className="bg-blue-600 hover:bg-blue-700">{loading ? <Loader2 className="w-4 h-4 animate-spin" /> : t('حفظ')}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  )
}

// ══════════════════════════════════════════════
// العمليات الجراحية
// ══════════════════════════════════════════════
function SurgeriesTab({ api }) {
  const { t } = useLanguage()
  const [items, setItems] = useState([])
  const [open, setOpen] = useState(false)
  const [editing, setEditing] = useState(null)
  const [form, setForm] = useState({})
  const [loading, setLoading] = useState(false)

  const load = useCallback(() => api.get('/surgeries').then(d => Array.isArray(d) && setItems(d)), [api])
  useEffect(() => { load() }, [load])

  const openAdd = () => { setEditing(null); setForm({ outcome: 'successful' }); setOpen(true) }
  const openEdit = (item) => { setEditing(item); setForm({ ...item }); setOpen(true) }
  const save = async () => {
    setLoading(true)
    const res = editing ? await api.put(`/surgeries/${editing.id}`, form) : await api.post('/surgeries', form)
    setLoading(false)
    if (res.id) { load(); setOpen(false) }
  }
  const remove = (id) => optimisticDelete({ items, setItems, id, t,
    confirmText: 'هل تريد حذف هذا السجل؟', successText: 'تم حذف السجل بنجاح',
    failureText: 'تعذر حذف السجل — لم يُحذف شيء، حاول مرة أخرى',
    request: () => api.del(`/surgeries/${id}`) })

  return (
    <>
      <SectionList items={items} addLabel={t('إضافة عملية')} onAdd={openAdd} renderCard={(s) => (
        <Card key={s.id} className="border-r-4 border-r-purple-500">
          <CardContent className="p-5">
            <div className="flex items-start justify-between gap-4">
              <div className="flex-1 grid grid-cols-2 md:grid-cols-3 gap-4">
                <FieldRow label={t('اسم العملية')} value={s.name} />
                <FieldRow label={t('النوع')} value={s.surgery_type} />
                <FieldRow label={t('التاريخ')} value={s.surgery_date} />
                <FieldRow label={t('الجراح')} value={s.surgeon} />
                <FieldRow label={t('المستشفى')} value={s.hospital} />
                <FieldRow label={t('النتيجة')}>{s.outcome && <Badge className={s.outcome === 'successful' ? 'bg-green-100 text-green-800' : 'bg-orange-100 text-orange-800'}>{t(outcomeLabels[s.outcome])}</Badge>}</FieldRow>
                {s.complications && <div className="col-span-full"><FieldRow label={t('مضاعفات')} value={s.complications} /></div>}
              </div>
              <div className="flex gap-2 shrink-0">
                <EditDeleteButtons compact itemName={s.name || s.allergen || s.test_name || s.vaccine_name || s.scan_type || ''} onEdit={() => openEdit(s)} onDelete={() => remove(s.id)} />
              </div>
            </div>
          </CardContent>
        </Card>
      )} />

      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-lg">
          <DialogHeader><DialogTitle>{editing ? t('تعديل عملية جراحية') : t('إضافة عملية جراحية')}</DialogTitle></DialogHeader>
          <div className="grid grid-cols-2 gap-4 py-2">
            <div className="col-span-2"><Input placeholder={t('اسم العملية *')} value={form.name || ''} onChange={e => setForm({ ...form, name: e.target.value })} /></div>
            <Input placeholder={t('نوع العملية')} value={form.surgery_type || ''} onChange={e => setForm({ ...form, surgery_type: e.target.value })} />
            <Input type="date" value={form.surgery_date || ''} onChange={e => setForm({ ...form, surgery_date: e.target.value })} />
            <Input placeholder={t('الجراح')} value={form.surgeon || ''} onChange={e => setForm({ ...form, surgeon: e.target.value })} />
            <Input placeholder={t('المستشفى')} value={form.hospital || ''} onChange={e => setForm({ ...form, hospital: e.target.value })} />
            <Select value={form.anesthesia_type || ''} onValueChange={v => setForm({ ...form, anesthesia_type: v })}>
              <SelectTrigger><SelectValue placeholder={t('نوع التخدير')} /></SelectTrigger>
              <SelectContent><SelectItem value="general">{t('عامة')}</SelectItem><SelectItem value="local">{t('موضعية')}</SelectItem><SelectItem value="spinal">{t('نخاعية')}</SelectItem><SelectItem value="epidural">{t('فوق الجافية')}</SelectItem></SelectContent>
            </Select>
            <Select value={form.outcome || 'successful'} onValueChange={v => setForm({ ...form, outcome: v })}>
              <SelectTrigger><SelectValue placeholder={t('النتيجة')} /></SelectTrigger>
              <SelectContent><SelectItem value="successful">{t('ناجحة')}</SelectItem><SelectItem value="complicated">{t('مع مضاعفات')}</SelectItem><SelectItem value="failed">{t('فاشلة')}</SelectItem></SelectContent>
            </Select>
            <div className="col-span-2"><Input placeholder={t('مضاعفات (إن وجدت)')} value={form.complications || ''} onChange={e => setForm({ ...form, complications: e.target.value })} /></div>
            <div className="col-span-2"><Input placeholder={t('ملاحظات ما بعد العملية')} value={form.post_op_notes || ''} onChange={e => setForm({ ...form, post_op_notes: e.target.value })} /></div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setOpen(false)}>{t('إلغاء')}</Button>
            <Button onClick={save} disabled={loading} className="bg-blue-600 hover:bg-blue-700">{loading ? <Loader2 className="w-4 h-4 animate-spin" /> : t('حفظ')}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  )
}

// ══════════════════════════════════════════════
// الحساسية
// ══════════════════════════════════════════════
function AllergiesTab({ api }) {
  const { t } = useLanguage()
  const [items, setItems] = useState([])
  const [open, setOpen] = useState(false)
  const [editing, setEditing] = useState(null)
  const [form, setForm] = useState({})
  const [loading, setLoading] = useState(false)

  const load = useCallback(() => api.get('/allergies').then(d => Array.isArray(d) && setItems(d)), [api])
  useEffect(() => { load() }, [load])

  const openAdd = () => { setEditing(null); setForm({}); setOpen(true) }
  const openEdit = (item) => { setEditing(item); setForm({ ...item }); setOpen(true) }
  const save = async () => {
    setLoading(true)
    const res = editing ? await api.put(`/allergies/${editing.id}`, form) : await api.post('/allergies', form)
    setLoading(false)
    if (res.id) { load(); setOpen(false) }
  }
  const remove = (id) => optimisticDelete({ items, setItems, id, t,
    confirmText: 'هل تريد حذف هذا السجل؟', successText: 'تم حذف السجل بنجاح',
    failureText: 'تعذر حذف السجل — لم يُحذف شيء، حاول مرة أخرى',
    request: () => api.del(`/allergies/${id}`) })

  return (
    <>
      <SectionList items={items} addLabel={t('إضافة حساسية')} onAdd={openAdd} renderCard={(a) => (
        <Card key={a.id} className="border-r-4 border-r-red-400">
          <CardContent className="p-5">
            <div className="flex items-start justify-between gap-4">
              <div className="flex-1 grid grid-cols-2 md:grid-cols-3 gap-4">
                <FieldRow label={t('المسبب')} value={a.allergen} />
                <FieldRow label={t('الشدة')}>{a.severity && <Badge className={severityColors[a.severity]}>{t(severityLabels[a.severity])}</Badge>}</FieldRow>
                <FieldRow label={t('رد الفعل')} value={a.reaction} />
                {a.notes && <FieldRow label={t('ملاحظات')} value={a.notes} />}
              </div>
              <div className="flex gap-2 shrink-0">
                <EditDeleteButtons compact itemName={a.name || a.allergen || a.test_name || a.vaccine_name || a.scan_type || ''} onEdit={() => openEdit(a)} onDelete={() => remove(a.id)} />
              </div>
            </div>
          </CardContent>
        </Card>
      )} />

      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-md">
          <DialogHeader><DialogTitle>{editing ? t('تعديل حساسية') : t('إضافة حساسية')}</DialogTitle></DialogHeader>
          <div className="grid gap-4 py-2">
            <Input placeholder={t('المسبب للحساسية *')} value={form.allergen || ''} onChange={e => setForm({ ...form, allergen: e.target.value })} />
            <Select value={form.severity || ''} onValueChange={v => setForm({ ...form, severity: v })}>
              <SelectTrigger><SelectValue placeholder={t('الشدة')} /></SelectTrigger>
              <SelectContent><SelectItem value="mild">{t('خفيفة')}</SelectItem><SelectItem value="moderate">{t('متوسطة')}</SelectItem><SelectItem value="severe">{t('شديدة')}</SelectItem></SelectContent>
            </Select>
            <Input placeholder={t('رد الفعل')} value={form.reaction || ''} onChange={e => setForm({ ...form, reaction: e.target.value })} />
            <Input placeholder={t('ملاحظات')} value={form.notes || ''} onChange={e => setForm({ ...form, notes: e.target.value })} />
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setOpen(false)}>{t('إلغاء')}</Button>
            <Button onClick={save} disabled={loading} className="bg-blue-600 hover:bg-blue-700">{loading ? <Loader2 className="w-4 h-4 animate-spin" /> : t('حفظ')}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  )
}

// ══════════════════════════════════════════════
// الأدوية
// ══════════════════════════════════════════════

// إضافة أدوية متعددة مرة واحدة من قاموس الأدوية كما في طلب الأدوية:
// بحث ← معاينة قابلة للتعديل ← قائمة مضافة ← حفظ الكل دفعة واحدة.
// الجرعة المقترحة OTC فقط من بذرة القاموس، ولا جرعة طفل بلا وزن.
function BulkMedicationsDialog({ api, open, onClose, onSaved }) {
  const { t } = useLanguage()
  const [preview, setPreview] = useState(null)
  const [added, setAdded] = useState([])
  const [shared, setShared] = useState({
    start_date: new Date().toISOString().split('T')[0],
    end_date: '', prescriber_name: '',
  })
  const [profile, setProfile] = useState(null)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const searchRef = useRef(null)

  useEffect(() => {
    if (open) api.get('/patient-profile').then(d => d?.id && setProfile(d)).catch(() => {})
  }, [open, api])

  const age = calcAge(profile?.date_of_birth)
  const fetchDrugs = useCallback(async (query, signal) => {
    const res = await fetch(`/api/drugs/search?q=${encodeURIComponent(query)}`, { signal })
    if (!res.ok) throw new Error('drug search failed')
    const data = await res.json()
    return data.drugs || []
  }, [])

  const previewDrug = (drug) => {
    const ref = referenceDose(drug, { age, weight: profile?.weight || null })
    setPreview({
      name: drug.name_ar || drug.name_en || '', name_en: drug.name_en || '',
      generic_name: drug.active_ingredient || '',
      strength: drug.strength || '', form: drug.dosage_form || '',
      route: routeLabel(drug.route) || '',
      dosage: ref.suggested ? ref.dose : '',
      frequency: '', instructions: ref.suggested ? ref.instructions : '',
      dose_note: ref.note, sensitive: Boolean(drug.sensitive),
      sensitive_message: drug.message || '',
    })
  }
  const previewFree = (text) => {
    const ref = referenceDose({}, { age, weight: profile?.weight || null })
    setPreview({
      name: text || '', name_en: '', generic_name: '', strength: '',
      form: '', route: '', dosage: '', frequency: '', instructions: '',
      dose_note: ref.child ? ref.note
        : 'دواء مكتوب حرًا — اكتب الجرعة كما وصفها الطبيب',
      sensitive: false, sensitive_message: '',
    })
  }
  const addPreview = () => {
    if (!preview?.name.trim()) { setError(t('اكتب اسم الدواء أولًا')); return }
    setError('')
    setAdded(list => [...list, preview])
    setPreview(null)
    searchRef.current?.focus()
  }
  const updateAdded = (i, field, value) => setAdded(list =>
    list.map((item, j) => (j === i ? { ...item, [field]: value } : item)))

  const saveAll = async () => {
    if (!added.length) { setError(t('أضف دواء واحدًا على الأقل إلى القائمة')); return }
    if (added.some(m => !m.name.trim())) {
      setError(t('اسم الدواء مطلوب لكل دواء في القائمة')); return
    }
    setSaving(true); setError('')
    try {
      const res = await api.post('/medications/bulk', {
        items: added.map(m => ({
          name: m.name.trim(), generic_name: m.generic_name || '',
          strength: m.strength || '', form: m.form || '',
          route: m.route || '', dosage: m.dosage || '',
          frequency: m.frequency || '', instructions: m.instructions || '',
          prescriber_name: shared.prescriber_name || '',
          start_date: shared.start_date || '', end_date: shared.end_date || '',
          is_active: true, reminder_enabled: false, schedule_times: [],
        })),
      })
      if (res?.success && res.count) {
        onSaved(res.count)
        setAdded([]); setPreview(null)
        onClose()
      } else {
        setError(t(res?.message || res?.error
          || 'تعذر حفظ الأدوية — قائمتك كما هي، حاول مرة أخرى'))
      }
    } catch {
      setError(t('تعذر الاتصال بالخادم — لم يُحفظ شيء وقائمتك كما هي'))
    } finally { setSaving(false) }
  }

  const field = (label, value, onChange, placeholder = '') => (
    <label className="text-xs font-bold text-gray-700">
      {t(label)}
      <Input value={value || ''} placeholder={placeholder ? t(placeholder) : ''}
        onChange={e => onChange(e.target.value)} className="mt-1" />
    </label>
  )

  return (
    <Dialog open={open} onOpenChange={(o) => { if (!o && !saving) onClose() }}>
      <DialogContent className="max-w-2xl max-h-[92vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{t('إضافة أدوية متعددة')}</DialogTitle>
        </DialogHeader>
        <div className="space-y-4 py-2">
          <DictionaryAutocomplete ref={searchRef}
            label="ابحث عن دواء وأضفه"
            placeholder="ابحث بالعربي أو الإنجليزية أو المادة الفعالة"
            fetchItems={fetchDrugs}
            getPrimary={(drug) => drug.name_ar || drug.name_en}
            getSecondary={(drug) => drug.name_en}
            getBadges={(drug) => drugBadges(drug, t,
              { age, weight: profile?.weight || null })}
            selected={preview}
            selectedTitle="معاينة الدواء قبل الإضافة"
            onChangeSelected={() => setPreview(null)}
            onSelect={previewDrug}
            onFreeText={previewFree}
            freeTextLabel="دواء مش في القايمة — كتابة حرة"
            renderSelected={(m) => (
              <div className="mt-2 space-y-2">
                <p className="font-bold">
                  {m.name}{' '}
                  {m.name_en && <span dir="ltr" className="text-gray-500">{m.name_en}</span>}
                </p>
                {m.sensitive && (
                  <p className="rounded-xl bg-amber-50 px-3 py-2 text-xs font-bold text-amber-800">
                    {t(m.sensitive_message || 'دواء حساس للتبديل — لا تبدّل إلا بموافقة الطبيب أو الصيدلي')}
                  </p>
                )}
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {field('اسم الدواء *', m.name,
                    v => setPreview(p => ({ ...p, name: v })))}
                  {field('المادة الفعالة', m.generic_name,
                    v => setPreview(p => ({ ...p, generic_name: v })))}
                  {field('التركيز', m.strength,
                    v => setPreview(p => ({ ...p, strength: v })),
                    'التركيز (مثال: 500mg)')}
                  {field('الشكل', m.form,
                    v => setPreview(p => ({ ...p, form: v })))}
                  {field('جرعة الطبيب كما وصفها', m.dosage,
                    v => setPreview(p => ({ ...p, dosage: v })),
                    'مثال: قرص واحد')}
                  {field('مرات التناول', m.frequency,
                    v => setPreview(p => ({ ...p, frequency: v })),
                    'مرات التناول (مثال: مرتين يوميًا)')}
                  {field('طريقة التناول', m.route,
                    v => setPreview(p => ({ ...p, route: v })))}
                  {field('تعليمات خاصة', m.instructions,
                    v => setPreview(p => ({ ...p, instructions: v })),
                    'مثال: بعد الأكل')}
                </div>
                {m.dose_note && <p className="text-xs text-gray-500">{t(m.dose_note)}</p>}
                <Button type="button" onClick={addPreview}
                  className="min-h-11 w-full bg-blue-600 hover:bg-blue-700">
                  {t('إضافة الدواء إلى القائمة')}
                </Button>
              </div>
            )} />

          {added.length > 0 && (
            <div className="space-y-2">
              <div className="flex items-center justify-between gap-2">
                <h4 className="text-sm font-black">
                  {t('الأدوية المضافة')} ({added.length})
                </h4>
                <Button type="button" size="sm" variant="outline"
                  onClick={() => setAdded([])}>
                  {t('تفريغ القائمة')}
                </Button>
              </div>
              {added.map((m, i) => (
                <div key={i} className="rounded-xl border border-gray-100 bg-gray-50 p-3">
                  <div className="flex items-start justify-between gap-2">
                    <p className="font-bold">
                      {m.name}{' '}
                      {m.name_en && <span dir="ltr" className="text-gray-500">{m.name_en}</span>}
                    </p>
                    <Button type="button" size="sm" variant="outline"
                      aria-label={t('شيل الدواء')}
                      onClick={() => setAdded(list => list.filter((_, j) => j !== i))}>
                      <Trash2 className="w-4 h-4" /> {t('شيل')}
                    </Button>
                  </div>
                  <p className="mt-1 text-xs text-gray-500">
                    {[m.generic_name, m.strength, m.form && t(m.form),
                      m.route && t(m.route)].filter(Boolean).join(' · ')}
                  </p>
                  <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-3">
                    {field('جرعة الطبيب كما وصفها', m.dosage,
                      v => updateAdded(i, 'dosage', v), 'مثال: قرص واحد')}
                    {field('مرات التناول', m.frequency,
                      v => updateAdded(i, 'frequency', v),
                      'مرات التناول (مثال: مرتين يوميًا)')}
                    {field('تعليمات خاصة', m.instructions,
                      v => updateAdded(i, 'instructions', v), 'مثال: بعد الأكل')}
                  </div>
                </div>
              ))}
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                <label className="text-xs font-bold text-gray-700">
                  {t('تاريخ البداية')}
                  <Input type="date" value={shared.start_date} className="mt-1"
                    onChange={e => setShared(s => ({ ...s, start_date: e.target.value }))} />
                </label>
                <label className="text-xs font-bold text-gray-700">
                  {t('تاريخ الانتهاء')}
                  <Input type="date" value={shared.end_date} className="mt-1"
                    onChange={e => setShared(s => ({ ...s, end_date: e.target.value }))} />
                </label>
                {field('الطبيب الواصف', shared.prescriber_name,
                  v => setShared(s => ({ ...s, prescriber_name: v })))}
              </div>
            </div>
          )}
          {error && (
            <p role="alert" className="rounded-lg border border-red-300 bg-red-50 px-3 py-2 text-sm font-semibold text-red-800">
              {error}
            </p>
          )}
        </div>
        <DialogFooter>
          <Button variant="outline" disabled={saving} onClick={onClose}>{t('إلغاء')}</Button>
          <Button onClick={saveAll} disabled={saving || !added.length}
            className="bg-blue-600 hover:bg-blue-700">
            {saving ? <Loader2 className="w-4 h-4 animate-spin" />
              : t('حفظ {count} دواء مرة واحدة', { count: added.length })}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function MedicationsTab({ api }) {
  const { t } = useLanguage()
  const [items, setItems] = useState([])
  const [open, setOpen] = useState(false)
  const [editing, setEditing] = useState(null)
  const [form, setForm] = useState({})
  const [loading, setLoading] = useState(false)
  const [saveError, setSaveError] = useState('')
  const [logMsg, setLogMsg] = useState('')
  const [bulkOpen, setBulkOpen] = useState(false)

  const load = useCallback(() => api.get('/medications').then(d => Array.isArray(d) && setItems(d)), [api])
  useEffect(() => { load() }, [load])

  const openAdd = () => { setEditing(null); setSaveError(''); setForm({ is_active: true, reminder_enabled: false, schedule_times: [], reminder_days: [], start_date: new Date().toISOString().split('T')[0] }); setOpen(true) }
  const openEdit = (item) => { setEditing(item); setSaveError(''); setForm({ ...item, schedule_times: item.schedule_times || [], reminder_days: item.reminder_days || [] }); setOpen(true) }
  const save = async () => {
    if (!String(form.name || '').trim()) { setSaveError(t('اسم الدواء مطلوب')); return }
    if (form.reminder_enabled && !(form.schedule_times || []).filter(Boolean).length) {
      setSaveError(t('فعّلت التذكير — اكتب موعدًا واحدًا على الأقل مثل 08:00')); return
    }
    setLoading(true); setSaveError('')
    const payload = { ...form, schedule_times: (form.schedule_times || []).filter(Boolean), reminder_days: form.reminder_days || [], timezone: browserTimezone() }
    const res = editing ? await api.put(`/medications/${editing.id}`, payload) : await api.post('/medications', payload)
    setLoading(false)
    if (res.id) { await load(); setOpen(false) }
    else setSaveError(res.message || t('تعذر الحفظ — بياناتك كما كتبتها، حاول مرة أخرى'))
  }
  const logDose = async (med, status) => {
    const token = localStorage.getItem('token')
    const res = await fetch(`/api/medications/${med.id}/log`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ status }),
    }).then(r => r.json()).catch(() => ({}))
    setLogMsg(res.success
      ? (status === 'taken' ? t('تم تسجيل تناول {name} ✓', { name: med.name }) : status === 'skipped' ? t('تم تسجيل تخطي جرعة {name}', { name: med.name }) : t('تم تسجيل تفويت {name}', { name: med.name }))
      : (res.error || t('تعذر تسجيل الجرعة')))
  }
  const remove = (id) => optimisticDelete({ items, setItems, id, t,
    confirmText: 'هل تريد حذف هذا السجل؟', successText: 'تم حذف السجل بنجاح',
    failureText: 'تعذر حذف السجل — لم يُحذف شيء، حاول مرة أخرى',
    request: () => api.del(`/medications/${id}`) })

  const active = items.filter(m => m.is_active)
  const inactive = items.filter(m => !m.is_active)

  const MedCard = ({ m }) => (
    <Card className={`border-r-4 ${m.is_active ? 'border-r-green-500' : 'border-r-gray-300 opacity-75'}`}>
      <CardContent className="p-5">
        <div className="flex items-start justify-between gap-4">
          <div className="flex-1 grid grid-cols-2 md:grid-cols-3 gap-4">
            <FieldRow label={t('اسم الدواء')} value={m.name} />
            <FieldRow label={t('المادة الفعالة')} value={m.generic_name} />
            <FieldRow label={t('التركيز')} value={m.strength} />
            <FieldRow label={t('الشكل')} value={m.form} />
            <FieldRow label={t('جرعة الطبيب')} value={m.dosage} />
            <FieldRow label={t('طريقة التناول')} value={m.route} />
            <FieldRow label={t('مرات التناول')} value={m.frequency} />
            <FieldRow label={t('الطبيب الواصف')} value={m.prescriber_name} />
            <FieldRow label={t('مواعيد التذكير')} value={m.reminder_enabled && m.schedule_times?.length ? m.schedule_times.join('، ') : t('بدون تذكير')} />
            <FieldRow label={t('من')} value={m.start_date} />
            <FieldRow label={t('إلى')} value={m.end_date} />
            <FieldRow label={t('الحالة')}><Badge className={m.status === 'active' ? 'bg-green-100 text-green-800' : 'bg-gray-100 text-gray-600'}>{t(medStatusLabels[m.status] || (m.is_active ? 'جارٍ' : 'منتهٍ'))}</Badge></FieldRow>
            {m.status === 'active' && (
              <div className="col-span-full flex gap-2">
                <Button size="sm" onClick={() => logDose(m, 'taken')} className="bg-green-600 hover:bg-green-700">{t('تناولتها')}</Button>
                <Button size="sm" variant="outline" onClick={() => logDose(m, 'missed')}>{t('لم أتناولها')}</Button>
                <Button size="sm" variant="outline" onClick={() => logDose(m, 'skipped')}>{t('تخطيتها')}</Button>
                {m.reminder_enabled && m.schedule_times?.length > 0 && (
                  <AddToCalendarButton medicationId={m.id} medicationName={m.name}
                    onError={text => setLogMsg(text)} />
                )}
              </div>
            )}
            {m.instructions && <FieldRow label={t('التعليمات')} value={m.instructions} />}
            {m.attachment_data && (
              <div className="col-span-full">
                <p className="text-xs font-medium text-gray-500 mb-1">{t('الروشتة المرفقة')}</p>
                <img src={m.attachment_data} alt={t('الروشتة')} className="max-h-32 rounded border object-contain bg-gray-50" />
              </div>
            )}
          </div>
          <div className="flex gap-2 shrink-0">
            <EditDeleteButtons compact itemName={m.name || m.allergen || m.test_name || m.vaccine_name || m.scan_type || ''} onEdit={() => openEdit(m)} onDelete={() => remove(m.id)} />
          </div>
        </div>
      </CardContent>
    </Card>
  )

  return (
    <>
      {logMsg && <p role="status" className="mb-3 rounded-lg border border-blue-200 bg-blue-50 px-3 py-2 text-sm font-semibold text-blue-900">{logMsg}</p>}
      <div className="flex flex-wrap justify-end gap-2 mb-4">
        <Button variant="outline" onClick={() => setBulkOpen(true)}
          className="gap-2 border-blue-200 text-blue-700 hover:bg-blue-50">
          <Plus className="w-4 h-4" /> {t('إضافة أدوية متعددة')}
        </Button>
        <Button onClick={openAdd} className="gap-2 bg-blue-600 hover:bg-blue-700"><Plus className="w-4 h-4" /> {t('إضافة دواء')}</Button>
      </div>
      <BulkMedicationsDialog api={api} open={bulkOpen}
        onClose={() => setBulkOpen(false)}
        onSaved={async (count) => {
          setLogMsg(t('تمت إضافة {count} دواء بنجاح ✓', { count }))
          await load()
        }} />
      {items.length === 0 ? (
        <div className="text-center py-16 text-gray-400"><FileText className="w-12 h-12 mx-auto mb-3 opacity-30" /><p>{t('لا توجد سجلات بعد')}</p></div>
      ) : (
        <div className="space-y-6">
          {active.length > 0 && <div><h3 className="text-sm font-semibold text-green-700 mb-3 flex items-center gap-2"><span className="w-2 h-2 rounded-full bg-green-500 inline-block" />{t('الأدوية الحالية')}</h3><div className="grid gap-3">{active.map(m => <MedCard key={m.id} m={m} />)}</div></div>}
          {inactive.length > 0 && <div><h3 className="text-sm font-semibold text-gray-500 mb-3 flex items-center gap-2"><span className="w-2 h-2 rounded-full bg-gray-400 inline-block" />{t('الأدوية السابقة')}</h3><div className="grid gap-3">{inactive.map(m => <MedCard key={m.id} m={m} />)}</div></div>}
        </div>
      )}

      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-lg">
          <DialogHeader><DialogTitle>{editing ? t('تعديل دواء') : t('إضافة دواء')}</DialogTitle></DialogHeader>
          <div className="grid grid-cols-2 gap-4 py-2">
            <div className="col-span-2"><Input placeholder={t('اسم الدواء *')} value={form.name || ''} onChange={e => setForm({ ...form, name: e.target.value })} /></div>
            <Input placeholder={t('المادة الفعالة')} value={form.generic_name || ''} onChange={e => setForm({ ...form, generic_name: e.target.value })} />
            <Input placeholder={t('التركيز (مثال: 500mg)')} value={form.strength || ''} onChange={e => setForm({ ...form, strength: e.target.value })} />
            <Input placeholder={t('جرعة الطبيب كما وصفها')} value={form.dosage || ''} onChange={e => setForm({ ...form, dosage: e.target.value })} />
            <Input placeholder={t('مرات التناول (مثال: مرتين يوميًا)')} value={form.frequency || ''} onChange={e => setForm({ ...form, frequency: e.target.value })} />
            <Select value={form.route || ''} onValueChange={v => setForm({ ...form, route: v })}>
              <SelectTrigger><SelectValue placeholder={t('طريقة التناول')} /></SelectTrigger>
              <SelectContent><SelectItem value="بالفم">{t('بالفم')}</SelectItem><SelectItem value="حقن">{t('حقن')}</SelectItem><SelectItem value="موضعي">{t('موضعي')}</SelectItem><SelectItem value="استنشاق">{t('استنشاق')}</SelectItem><SelectItem value="قطرة عين">{t('قطرة عين')}</SelectItem><SelectItem value="أخرى">{t('أخرى')}</SelectItem></SelectContent>
            </Select>
            <Input placeholder={t('الطبيب الواصف')} value={form.prescriber_name || ''} onChange={e => setForm({ ...form, prescriber_name: e.target.value })} />
            <Select value={form.form || ''} onValueChange={v => setForm({ ...form, form: v })}>
              <SelectTrigger><SelectValue placeholder={t('الشكل')} /></SelectTrigger>
              <SelectContent><SelectItem value="tablet">{t('قرص')}</SelectItem><SelectItem value="capsule">{t('كبسولة')}</SelectItem><SelectItem value="syrup">{t('شراب')}</SelectItem><SelectItem value="injection">{t('حقنة')}</SelectItem><SelectItem value="drops">{t('قطرة')}</SelectItem><SelectItem value="cream">{t('مرهم')}</SelectItem></SelectContent>
            </Select>
            <Input placeholder={t('المدة')} value={form.duration || ''} onChange={e => setForm({ ...form, duration: e.target.value })} />
            <div><label className="text-xs text-gray-500 mb-1 block">{t('تاريخ البداية')}</label><Input type="date" value={form.start_date || ''} onChange={e => setForm({ ...form, start_date: e.target.value })} /></div>
            <div><label className="text-xs text-gray-500 mb-1 block">{t('تاريخ الانتهاء')}</label><Input type="date" value={form.end_date || ''} onChange={e => setForm({ ...form, end_date: e.target.value })} /></div>
            <div className="col-span-2"><Input placeholder={t('تعليمات خاصة')} value={form.instructions || ''} onChange={e => setForm({ ...form, instructions: e.target.value })} /></div>
            <label className="col-span-2 flex items-center gap-2 text-sm font-semibold">
              <input type="checkbox" checked={Boolean(form.reminder_enabled)}
                onChange={e => setForm({ ...form, reminder_enabled: e.target.checked, schedule_times: e.target.checked && !(form.schedule_times || []).length ? ['08:00'] : form.schedule_times })} />
              {t('تذكيرني بمواعيد الجرعات')}
            </label>
            {form.reminder_enabled && (
              <div className="col-span-2 space-y-2">
                {(form.schedule_times || []).map((time, i) => (
                  <div key={i} className="flex items-center gap-2">
                    <Input type="time" value={time} className="w-36"
                      onChange={e => setForm({ ...form, schedule_times: form.schedule_times.map((v, j) => j === i ? e.target.value : v) })} />
                    <Button type="button" size="sm" variant="outline"
                      onClick={() => setForm({ ...form, schedule_times: form.schedule_times.filter((_, j) => j !== i) })}>{t('حذف الموعد')}</Button>
                  </div>
                ))}
                <Button type="button" size="sm" variant="outline"
                  onClick={() => setForm({ ...form, schedule_times: [...(form.schedule_times || []), '20:00'] })}>{t('إضافة موعد')}</Button>
                <ReminderDaysPicker value={form.reminder_days || []}
                  onChange={days => setForm({ ...form, reminder_days: days })} />
                <p className="text-xs text-gray-500">{t('يتوقف التذكير تلقائيًا بعد تاريخ الانتهاء.')}</p>
              </div>
            )}
            <ImageUpload label={t('📋 صورة الروشتة (اختياري)')} value={form.attachment_data || null} onChange={v => setForm({ ...form, attachment_data: v })} />
          </div>
          {saveError && <p role="alert" className="rounded-lg border border-red-300 bg-red-50 px-3 py-2 text-sm font-semibold text-red-800">{saveError}</p>}
          <DialogFooter>
            <Button variant="outline" onClick={() => setOpen(false)}>{t('إلغاء')}</Button>
            <Button onClick={save} disabled={loading} className="bg-blue-600 hover:bg-blue-700">{loading ? <Loader2 className="w-4 h-4 animate-spin" /> : t('حفظ')}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  )
}

// ══════════════════════════════════════════════
// التطعيمات — مع جدول حسب العمر
// ══════════════════════════════════════════════

// جدول التطعيمات المصري
const VACCINE_SCHEDULE = [
  // إجبارية
  { key: 'bcg', nameAr: 'BCG (السل)', disease: 'السل', ageMonths: 0, ageLabel: 'عند الولادة', category: 'mandatory' },
  { key: 'hepb1', nameAr: 'التهاب الكبد B (1)', disease: 'التهاب الكبد B', ageMonths: 0, ageLabel: 'عند الولادة', category: 'mandatory' },
  { key: 'opv0', nameAr: 'شلل الأطفال الفموي (0)', disease: 'شلل الأطفال', ageMonths: 0, ageLabel: 'عند الولادة', category: 'mandatory' },
  { key: 'penta1', nameAr: 'الخماسي (1)', disease: 'دفتيريا / سعال / كزاز / هيموفيليس / كبد B', ageMonths: 2, ageLabel: 'شهران', category: 'mandatory' },
  { key: 'opv1', nameAr: 'شلل الأطفال الفموي (1)', disease: 'شلل الأطفال', ageMonths: 2, ageLabel: 'شهران', category: 'mandatory' },
  { key: 'pcv1', nameAr: 'المكورات الرئوية (1)', disease: 'التهاب رئوي / سحايا', ageMonths: 2, ageLabel: 'شهران', category: 'mandatory' },
  { key: 'rota1', nameAr: 'روتا فيروس (1)', disease: 'إسهال حاد', ageMonths: 2, ageLabel: 'شهران', category: 'mandatory' },
  { key: 'penta2', nameAr: 'الخماسي (2)', disease: 'دفتيريا / سعال / كزاز / هيموفيليس / كبد B', ageMonths: 4, ageLabel: '4 أشهر', category: 'mandatory' },
  { key: 'opv2', nameAr: 'شلل الأطفال الفموي (2)', disease: 'شلل الأطفال', ageMonths: 4, ageLabel: '4 أشهر', category: 'mandatory' },
  { key: 'pcv2', nameAr: 'المكورات الرئوية (2)', disease: 'التهاب رئوي / سحايا', ageMonths: 4, ageLabel: '4 أشهر', category: 'mandatory' },
  { key: 'rota2', nameAr: 'روتا فيروس (2)', disease: 'إسهال حاد', ageMonths: 4, ageLabel: '4 أشهر', category: 'mandatory' },
  { key: 'penta3', nameAr: 'الخماسي (3)', disease: 'دفتيريا / سعال / كزاز', ageMonths: 6, ageLabel: '6 أشهر', category: 'mandatory' },
  { key: 'opv3', nameAr: 'شلل الأطفال الفموي (3)', disease: 'شلل الأطفال', ageMonths: 6, ageLabel: '6 أشهر', category: 'mandatory' },
  { key: 'pcv3', nameAr: 'المكورات الرئوية (3)', disease: 'التهاب رئوي / سحايا', ageMonths: 6, ageLabel: '6 أشهر', category: 'mandatory' },
  { key: 'mmr1', nameAr: 'حصبة / حصبة ألمانية / نكاف (1)', disease: 'حصبة / حصبة ألمانية / نكاف', ageMonths: 9, ageLabel: '9 أشهر', category: 'mandatory' },
  { key: 'mena', nameAr: 'التهاب السحايا A', disease: 'التهاب السحايا البكتيري', ageMonths: 9, ageLabel: '9 أشهر', category: 'mandatory' },
  { key: 'varicella1', nameAr: 'جدري الماء (1)', disease: 'جدري الماء', ageMonths: 12, ageLabel: 'سنة', category: 'mandatory' },
  { key: 'hepa1', nameAr: 'التهاب الكبد A (1)', disease: 'التهاب الكبد A', ageMonths: 12, ageLabel: 'سنة', category: 'mandatory' },
  { key: 'penta4', nameAr: 'الخماسي منشط', disease: 'دفتيريا / سعال / كزاز', ageMonths: 18, ageLabel: '18 شهراً', category: 'mandatory' },
  { key: 'opv4', nameAr: 'شلل الأطفال الفموي (4)', disease: 'شلل الأطفال', ageMonths: 18, ageLabel: '18 شهراً', category: 'mandatory' },
  { key: 'mmr2', nameAr: 'حصبة / حصبة ألمانية / نكاف (2)', disease: 'حصبة / حصبة ألمانية / نكاف', ageMonths: 18, ageLabel: '18 شهراً', category: 'mandatory' },
  { key: 'dt_boost', nameAr: 'دفتيريا / كزاز (جرعة منشطة)', disease: 'دفتيريا / كزاز', ageMonths: 48, ageLabel: '4-5 سنوات', category: 'mandatory' },
  { key: 'opv5', nameAr: 'شلل الأطفال الفموي (5)', disease: 'شلل الأطفال', ageMonths: 48, ageLabel: '4-5 سنوات', category: 'mandatory' },
  { key: 'td', nameAr: 'كزاز / دفتيريا للمراهقين', disease: 'كزاز / دفتيريا', ageMonths: 132, ageLabel: '11-12 سنة', category: 'mandatory' },
  // إضافية
  { key: 'flu', nameAr: 'الإنفلونزا الموسمية (سنوياً)', disease: 'الإنفلونزا', ageMonths: 6, ageLabel: 'من 6 أشهر — سنوياً', category: 'optional' },
  { key: 'typhoid', nameAr: 'التيفود', disease: 'حمى التيفود', ageMonths: 24, ageLabel: 'من سنتين', category: 'optional' },
  { key: 'hpv', nameAr: 'فيروس الورم الحليمي (HPV)', disease: 'سرطان عنق الرحم', ageMonths: 132, ageLabel: '11-12 سنة (إناث)', category: 'optional' },
  { key: 'hepa2', nameAr: 'التهاب الكبد A (2)', disease: 'التهاب الكبد A', ageMonths: 18, ageLabel: '18-24 شهراً', category: 'optional' },
  { key: 'varicella2', nameAr: 'جدري الماء (2)', disease: 'جدري الماء', ageMonths: 48, ageLabel: '4-6 سنوات', category: 'optional' },
  { key: 'pneumo_adult', nameAr: 'المكورات الرئوية للبالغين', disease: 'التهاب رئوي', ageMonths: 780, ageLabel: 'من 65 سنة', category: 'optional' },
]

function VaccinationsTab({ api }) {
  const { t } = useLanguage()
  const [given, setGiven] = useState([])
  const [open, setOpen] = useState(false)
  const [editing, setEditing] = useState(null)
  const [form, setForm] = useState({})
  const [loading, setLoading] = useState(false)
  const [patient, setPatient] = useState(null)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const [confirmVaccine, setConfirmVaccine] = useState(null)
  const [confirmDate, setConfirmDate] = useState('')
  const [confirming, setConfirming] = useState(false)
  const [confirmError, setConfirmError] = useState('')
  const [selectedKeys, setSelectedKeys] = useState(() => new Set())
  const [bulkConfirmOpen, setBulkConfirmOpen] = useState(false)
  const [bulkDate, setBulkDate] = useState('')
  const [bulkSaving, setBulkSaving] = useState(false)
  const [bulkError, setBulkError] = useState('')
  const [activeView, setActiveView] = useState('schedule') // 'schedule' | 'given'

  const loadGiven = useCallback(() => api.get('/vaccinations').then(d => Array.isArray(d) && setGiven(d)), [api])
  const loadPatient = useCallback(() => api.get('/patient-profile').then(d => d.id && setPatient(d)), [api])

  useEffect(() => { loadGiven(); loadPatient() }, [loadGiven, loadPatient])

  // احسب العمر بالأشهر
  const ageMonths = patient?.date_of_birth ? (() => {
    const dob = new Date(patient.date_of_birth)
    const now = new Date()
    return (now.getFullYear() - dob.getFullYear()) * 12 + (now.getMonth() - dob.getMonth())
  })() : null

  // فلتر التطعيمات حسب العمر (±3 أشهر مستقبلاً)
  const relevantSchedule = ageMonths !== null
    ? VACCINE_SCHEDULE.filter(v => v.ageMonths <= ageMonths + 3)
    : VACCINE_SCHEDULE

  const isGiven = (v) => given.some(g => {
    const name = (g.vaccine_name || '').trim().toLowerCase()
    if (!name) return false
    if (name === v.nameAr.trim().toLowerCase()) return true
    // مفتاح الجدول كلمة مستقلة فقط (BCG) لا جزء من اسم آخر
    return name.split(/[^a-z0-9]+/).includes(v.key.toLowerCase())
  })

  const isOverdue = (v) => ageMonths !== null && v.ageMonths < ageMonths - 1 && !isGiven(v)
  const isDue = (v) => ageMonths !== null && Math.abs(v.ageMonths - ageMonths) <= 3 && !isGiven(v)

  const overdueVaccines = relevantSchedule.filter(isOverdue)
  const dueVaccines = relevantSchedule.filter(isDue)

  const mandatory = relevantSchedule.filter(v => v.category === 'mandatory')
  const optional = relevantSchedule.filter(v => v.category === 'optional')
  // تحديد فردي أو الكل من غير المسجل، ثم تسجيل المحدد بتاريخ واحد.
  const selectable = relevantSchedule.filter(v => !isGiven(v))
  const selectedVaccines = selectable.filter(v => selectedKeys.has(v.key))
  const allSelected = selectable.length > 0
    && selectedVaccines.length === selectable.length
  const toggleSelected = (key, checked) => setSelectedKeys(prev => {
    const next = new Set(prev)
    if (checked) next.add(key); else next.delete(key)
    return next
  })
  const confirmBulkRegister = async () => {
    if (!selectedVaccines.length || bulkSaving) return
    setBulkSaving(true); setBulkError('')
    try {
      const res = await api.post('/vaccinations/bulk', {
        date_given: bulkDate || new Date().toISOString().split('T')[0],
        items: selectedVaccines.map(v => ({
          vaccine_name: v.nameAr, disease_prevented: v.disease,
          dose_number: 1, total_doses: null,
        })),
      })
      if (res?.success) {
        await loadGiven()
        setNotice(res.skipped?.length
          ? t('تم تسجيل {count} تطعيم بنجاح ✓ — وتُخطي المسجل قبلًا: {names}',
            { count: res.count, names: res.skipped.join('، ') })
          : t('تم تسجيل {count} تطعيم بنجاح ✓', { count: res.count }))
        setSelectedKeys(new Set())
        setBulkConfirmOpen(false)
      } else {
        setBulkError(t(res?.message || res?.error
          || 'تعذر تسجيل التطعيمات، حاول مرة أخرى'))
      }
    } catch {
      setBulkError(t('تعذر الاتصال بالخادم، لم تُسجَّل التطعيمات — حاول مرة أخرى'))
    } finally { setBulkSaving(false) }
  }

  const openAdd = (prefill = {}) => { setEditing(null); setForm({ dose_number: 1, date_given: new Date().toISOString().split('T')[0], ...prefill }); setOpen(true) }
  const openEdit = (item) => { setEditing(item); setForm({ ...item }); setOpen(true) }
  const save = async () => {
    if (!form.vaccine_name?.trim()) { setError(t('اكتب اسم التطعيم أولًا')); return }
    setLoading(true); setError('')
    try {
      const payload = { ...form, vaccine_name: form.vaccine_name.trim(),
        dose_number: parseInt(form.dose_number) || 1,
        total_doses: form.total_doses === '' || form.total_doses == null || Number.isNaN(form.total_doses)
          ? null : (parseInt(form.total_doses) || null) }
      const res = editing ? await api.put(`/vaccinations/${editing.id}`, payload) : await api.post('/vaccinations', payload)
      if (res?.id) {
        await loadGiven()
        setNotice(t('تم تسجيل تطعيم {name} بنجاح ✓ — يمكنك تسجيل التالي الآن', { name: payload.vaccine_name }))
        setOpen(false)
      } else {
        setError(t(res?.error || res?.message || 'تعذر تسجيل التطعيم، حاول مرة أخرى'))
      }
    } catch {
      setError(t('تعذر الاتصال بالخادم، لم يُسجَّل التطعيم — حاول مرة أخرى'))
    } finally { setLoading(false) }
  }
  // تدفق أحمد: اختيار من الجدول ← «تسجيل» ← موافقة ← يظهر مسجلًا
  const confirmRegister = async () => {
    if (!confirmVaccine || confirming) return
    setConfirming(true); setConfirmError('')
    try {
      const res = await api.post('/vaccinations', {
        vaccine_name: confirmVaccine.nameAr,
        disease_prevented: confirmVaccine.disease,
        dose_number: 1, total_doses: null,
        date_given: confirmDate || new Date().toISOString().split('T')[0],
      })
      if (res?.id) {
        await loadGiven()
        setNotice(t('تم تسجيل تطعيم {name} بنجاح ✓', { name: confirmVaccine.nameAr }))
        setConfirmVaccine(null)
      } else {
        setConfirmError(t(res?.error || res?.message || 'تعذر تسجيل التطعيم، حاول مرة أخرى'))
      }
    } catch {
      setConfirmError(t('تعذر الاتصال بالخادم، لم يُسجَّل التطعيم — حاول مرة أخرى'))
    } finally { setConfirming(false) }
  }
  const remove = (id) => optimisticDelete({ items: given, setItems: setGiven, id, t,
    confirmText: 'حذف هذا التطعيم؟', successText: 'تم حذف التطعيم بنجاح',
    failureText: 'تعذر حذف التطعيم — لم يُحذف شيء، حاول مرة أخرى',
    request: () => api.del(`/vaccinations/${id}`) })

  const VaccineRow = ({ v }) => {
    const given_ = isGiven(v)
    const overdue_ = isOverdue(v)
    const due_ = isDue(v)
    return (
      <div className={`flex items-center justify-between p-3 rounded-lg border gap-3 ${given_ ? 'bg-green-50 border-green-200' : overdue_ ? 'bg-red-50 border-red-200' : due_ ? 'bg-yellow-50 border-yellow-200' : 'bg-white border-gray-100'}`}>
        <div className="flex items-center gap-3 flex-1 min-w-0">
          {!given_ && (
            <input type="checkbox" data-select-vaccine={v.key}
              aria-label={t('تحديد تطعيم {name}', { name: t(v.nameAr) })}
              checked={selectedKeys.has(v.key)}
              onChange={e => toggleSelected(v.key, e.target.checked)}
              className="h-5 w-5 shrink-0 rounded text-blue-600" />
          )}
          {given_
            ? <CheckCircle2 className="w-5 h-5 text-green-500 shrink-0" />
            : overdue_ ? <AlertCircle className="w-5 h-5 text-red-500 shrink-0" />
            : due_ ? <Clock className="w-5 h-5 text-yellow-500 shrink-0" />
            : <div className="w-5 h-5 rounded-full border-2 border-gray-300 shrink-0" />
          }
          <div className="min-w-0">
            <p className="text-sm font-medium text-gray-800 truncate">{t(v.nameAr)}</p>
            <p className="text-xs text-gray-500 truncate">{t(v.disease)} · {t(v.ageLabel)}</p>
          </div>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          {given_
            ? <Badge className="bg-green-100 text-green-700 text-xs">{t('✓ تم التطعيم')}</Badge>
            : overdue_ ? <Badge className="bg-red-100 text-red-700 text-xs">{t('متأخر')}</Badge>
            : due_ ? <Badge className="bg-yellow-100 text-yellow-700 text-xs">{t('موعده الآن')}</Badge>
            : null
          }
          {!given_ && (
            <Button size="sm" variant="outline" data-register-vaccine
              onClick={() => { setConfirmVaccine(v); setConfirmDate(new Date().toISOString().split('T')[0]); setConfirmError('') }}
              className="text-xs py-1 h-7">
              {t('تسجيل')}
            </Button>
          )}
        </div>
      </div>
    )
  }

  return (
    <div className="space-y-4">
      {notice && <p role="status" className="rounded-xl border border-green-200 bg-green-50 px-4 py-2.5 text-sm font-bold text-green-700">{notice}</p>}
      {/* تنبيهات */}
      {overdueVaccines.length > 0 && (
        <div className="bg-red-50 border border-red-200 rounded-xl p-4">
          <div className="flex items-center gap-2 mb-2">
            <AlertCircle className="w-5 h-5 text-red-500" />
            <p className="font-semibold text-red-800">{t('تطعيمات متأخرة ({count})', { count: overdueVaccines.length })}</p>
          </div>
          <p className="text-sm text-red-700">{overdueVaccines.map(v => t(v.nameAr)).join(' · ')}</p>
        </div>
      )}
      {dueVaccines.length > 0 && (
        <div className="bg-yellow-50 border border-yellow-200 rounded-xl p-4">
          <div className="flex items-center gap-2 mb-2">
            <Clock className="w-5 h-5 text-yellow-600" />
            <p className="font-semibold text-yellow-800">{t('تطعيمات موعدها الآن ({count})', { count: dueVaccines.length })}</p>
          </div>
          <p className="text-sm text-yellow-700">{dueVaccines.map(v => t(v.nameAr)).join(' · ')}</p>
        </div>
      )}

      {/* تبديل بين الجدول والتطعيمات المعطاة */}
      <div className="flex gap-2">
        <Button size="sm" variant={activeView === 'schedule' ? 'default' : 'outline'} onClick={() => setActiveView('schedule')} className={activeView === 'schedule' ? 'bg-blue-600' : ''}>
          {t('جدول التطعيمات')}
        </Button>
        <Button size="sm" variant={activeView === 'given' ? 'default' : 'outline'} onClick={() => setActiveView('given')} className={activeView === 'given' ? 'bg-blue-600' : ''}>
          {t('التطعيمات المُعطاة ({count})', { count: given.length })}
        </Button>
        <div className="flex-1" />
        <Button onClick={() => openAdd()} className="gap-1 bg-blue-600 hover:bg-blue-700 text-sm h-8 px-3">
          <Plus className="w-3.5 h-3.5" /> {t('إضافة تطعيم')}
        </Button>
      </div>

      {activeView === 'schedule' && (
        <div className="space-y-5">
          {selectable.length > 0 && (
            <div className="flex flex-wrap items-center gap-2 rounded-xl border border-blue-100 bg-blue-50 p-3">
              <label className="flex min-h-11 cursor-pointer items-center gap-2 text-sm font-bold text-blue-900">
                <input type="checkbox" data-select-all-vaccines
                  checked={allSelected}
                  onChange={e => setSelectedKeys(e.target.checked
                    ? new Set(selectable.map(v => v.key)) : new Set())}
                  className="h-5 w-5 rounded text-blue-600" />
                {t('تحديد الكل')}
              </label>
              <span className="text-sm text-blue-800">
                {t('المحدد: {count}', { count: selectedVaccines.length })}
              </span>
              <div className="flex-1" />
              {selectedVaccines.length > 0 && (
                <Button size="sm" variant="outline"
                  onClick={() => setSelectedKeys(new Set())}>
                  {t('إلغاء التحديد')}
                </Button>
              )}
              <Button size="sm" data-register-selected-vaccines
                disabled={!selectedVaccines.length}
                onClick={() => {
                  setBulkDate(new Date().toISOString().split('T')[0])
                  setBulkError(''); setBulkConfirmOpen(true)
                }}
                className="bg-blue-600 hover:bg-blue-700">
                {t('تسجيل المحدد ({count})', { count: selectedVaccines.length })}
              </Button>
            </div>
          )}
          {/* إجبارية */}
          <div>
            <h3 className="text-sm font-bold text-gray-700 mb-3 flex items-center gap-2">
              <Syringe className="w-4 h-4 text-blue-500" /> {t('التطعيمات الإجبارية')}
              {ageMonths !== null && <span className="text-xs font-normal text-gray-500">{t('(حسب عمر المريض: {age})', { age: ageMonths < 24 ? t('{count} شهراً', { count: ageMonths }) : t('{count} سنة', { count: Math.floor(ageMonths / 12) }) })}</span>}
            </h3>
            <div className="space-y-2">
              {mandatory.map(v => <VaccineRow key={v.key} v={v} />)}
              {mandatory.length === 0 && <p className="text-sm text-gray-400 text-center py-4">{t('لا توجد تطعيمات إجبارية للعمر الحالي')}</p>}
            </div>
          </div>
          {/* إضافية */}
          <div>
            <h3 className="text-sm font-bold text-gray-700 mb-3 flex items-center gap-2">
              <Heart className="w-4 h-4 text-pink-500" /> {t('التطعيمات الإضافية (اختيارية)')}
            </h3>
            <div className="space-y-2">
              {optional.map(v => <VaccineRow key={v.key} v={v} />)}
            </div>
          </div>
        </div>
      )}

      {activeView === 'given' && (
        <div className="space-y-3">
          {given.length === 0
            ? <div className="text-center py-12 text-gray-400"><Syringe className="w-12 h-12 mx-auto mb-3 opacity-30" /><p>{t('لم يتم تسجيل أي تطعيمات بعد')}</p></div>
            : given.map(g => (
              <Card key={g.id} className="border-r-4 border-r-green-400">
                <CardContent className="p-4">
                  <div className="flex items-start justify-between gap-4">
                    <div className="flex-1 grid grid-cols-2 md:grid-cols-4 gap-3">
                      <FieldRow label={t('التطعيم')} value={g.vaccine_name} />
                      <FieldRow label={t('المرض المقاوم')} value={g.disease_prevented} />
                      <FieldRow label={t('تاريخ الإعطاء')} value={g.date_given} />
                      <FieldRow label={t('الجرعة')} value={g.dose_number ? `${g.dose_number}/${g.total_doses || '?'}` : '—'} />
                      {g.provider && <FieldRow label={t('الجهة')} value={g.provider} />}
                      {g.reaction && <FieldRow label={t('التفاعل')} value={g.reaction} />}
                      {g.attachment_data && (
                        <div className="col-span-full">
                          <p className="text-xs text-gray-500 mb-1">{t('شهادة التطعيم')}</p>
                          <img src={g.attachment_data} alt={t('شهادة')} className="max-h-28 rounded border object-contain bg-gray-50" />
                        </div>
                      )}
                    </div>
                    <div className="flex gap-2 shrink-0">
                      <EditDeleteButtons compact itemName={g.name || g.allergen || g.test_name || g.vaccine_name || g.scan_type || ''} onEdit={() => openEdit(g)} onDelete={() => remove(g.id)} />
                    </div>
                  </div>
                </CardContent>
              </Card>
            ))}
        </div>
      )}

      <Dialog open={!!confirmVaccine} onOpenChange={(o) => { if (!o && !confirming) setConfirmVaccine(null) }}>
        <DialogContent className="max-w-md">
          <DialogHeader><DialogTitle>{t('موافقة على تسجيل التطعيم')}</DialogTitle></DialogHeader>
          {confirmVaccine && (
            <div className="space-y-3 py-2">
              <p className="text-sm text-gray-700">
                {t('هل توافق على تسجيل تطعيم «{name}»؟', { name: t(confirmVaccine.nameAr) })}
              </p>
              <p className="text-xs text-gray-500">{t(confirmVaccine.disease)} · {t(confirmVaccine.ageLabel)}</p>
              <div>
                <label className="text-xs text-gray-500 mb-1 block">{t('تاريخ التطعيم')}</label>
                <Input type="date" value={confirmDate} onChange={e => setConfirmDate(e.target.value)} />
              </div>
              {confirmError && <p role="alert" className="rounded-xl border border-red-200 bg-red-50 px-4 py-2.5 text-sm font-bold text-red-700">{confirmError}</p>}
            </div>
          )}
          <DialogFooter>
            <Button variant="outline" disabled={confirming} onClick={() => setConfirmVaccine(null)}>{t('إلغاء')}</Button>
            <Button data-confirm-register onClick={confirmRegister} disabled={confirming} className="bg-blue-600 hover:bg-blue-700">
              {confirming ? <Loader2 className="w-4 h-4 animate-spin" /> : t('موافقة وتسجيل')}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={bulkConfirmOpen}
        onOpenChange={(o) => { if (!o && !bulkSaving) setBulkConfirmOpen(false) }}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>{t('موافقة على تسجيل التطعيمات المحددة')}</DialogTitle>
          </DialogHeader>
          <div className="space-y-3 py-2">
            <p className="text-sm text-gray-700">
              {t('هل توافق على تسجيل {count} تطعيم بالتاريخ نفسه؟',
                { count: selectedVaccines.length })}
            </p>
            <ul className="max-h-48 space-y-1 overflow-y-auto rounded-xl bg-gray-50 p-3 text-sm">
              {selectedVaccines.map(v => (
                <li key={v.key}>• {t(v.nameAr)}
                  <span className="text-xs text-gray-500"> — {t(v.ageLabel)}</span>
                </li>
              ))}
            </ul>
            <div>
              <label className="text-xs text-gray-500 mb-1 block">
                {t('تاريخ التطعيم للكل')}
              </label>
              <Input type="date" value={bulkDate}
                onChange={e => setBulkDate(e.target.value)} />
            </div>
            {bulkError && <p role="alert" className="rounded-xl border border-red-200 bg-red-50 px-4 py-2.5 text-sm font-bold text-red-700">{bulkError}</p>}
          </div>
          <DialogFooter>
            <Button variant="outline" disabled={bulkSaving}
              onClick={() => setBulkConfirmOpen(false)}>{t('إلغاء')}</Button>
            <Button data-confirm-register-selected onClick={confirmBulkRegister}
              disabled={bulkSaving || !selectedVaccines.length}
              className="bg-blue-600 hover:bg-blue-700">
              {bulkSaving ? <Loader2 className="w-4 h-4 animate-spin" />
                : t('موافقة وتسجيل')}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-lg">
          <DialogHeader><DialogTitle>{editing ? t('تعديل تطعيم') : t('تسجيل تطعيم')}</DialogTitle></DialogHeader>
          <div className="grid grid-cols-2 gap-4 py-2">
            <div className="col-span-2"><Input placeholder={t('اسم التطعيم *')} value={form.vaccine_name || ''} onChange={e => setForm({ ...form, vaccine_name: e.target.value })} /></div>
            <div className="col-span-2"><Input placeholder={t('المرض الذي يقي منه')} value={form.disease_prevented || ''} onChange={e => setForm({ ...form, disease_prevented: e.target.value })} /></div>
            <Input type="number" placeholder={t('رقم الجرعة')} value={form.dose_number || ''} onChange={e => setForm({ ...form, dose_number: parseInt(e.target.value) })} />
            <Input type="number" placeholder={t('إجمالي الجرعات')} value={form.total_doses || ''} onChange={e => setForm({ ...form, total_doses: parseInt(e.target.value) })} />
            <div><label className="text-xs text-gray-500 mb-1 block">{t('تاريخ الإعطاء')}</label><Input type="date" value={form.date_given || ''} onChange={e => setForm({ ...form, date_given: e.target.value })} /></div>
            <div><label className="text-xs text-gray-500 mb-1 block">{t('الموعد القادم')}</label><Input type="date" value={form.next_due_date || ''} onChange={e => setForm({ ...form, next_due_date: e.target.value })} /></div>
            <div className="col-span-2"><Input placeholder={t('الجهة المقدِّمة (مستشفى / مركز صحي)')} value={form.provider || ''} onChange={e => setForm({ ...form, provider: e.target.value })} /></div>
            <Select value={form.administration_site || ''} onValueChange={v => setForm({ ...form, administration_site: v })}>
              <SelectTrigger><SelectValue placeholder={t('موضع الحقن')} /></SelectTrigger>
              <SelectContent>
                <SelectItem value="left_arm">{t('الذراع الأيسر')}</SelectItem>
                <SelectItem value="right_arm">{t('الذراع الأيمن')}</SelectItem>
                <SelectItem value="left_thigh">{t('الفخذ الأيسر')}</SelectItem>
                <SelectItem value="right_thigh">{t('الفخذ الأيمن')}</SelectItem>
                <SelectItem value="oral">{t('فموي')}</SelectItem>
              </SelectContent>
            </Select>
            <Input placeholder={t('رقم دفعة اللقاح')} value={form.batch_number || ''} onChange={e => setForm({ ...form, batch_number: e.target.value })} />
            <div className="col-span-2"><Input placeholder={t('تفاعل ما بعد التطعيم (إن وجد)')} value={form.reaction || ''} onChange={e => setForm({ ...form, reaction: e.target.value })} /></div>
            <div className="col-span-2"><Input placeholder={t('ملاحظات')} value={form.notes || ''} onChange={e => setForm({ ...form, notes: e.target.value })} /></div>
            <ImageUpload label={t('📜 صورة شهادة التطعيم (اختياري)')} value={form.attachment_data || null} onChange={v => setForm({ ...form, attachment_data: v })} />
          </div>
          {error && <p role="alert" className="rounded-xl border border-red-200 bg-red-50 px-4 py-2.5 text-sm font-bold text-red-700">{error}</p>}
          <DialogFooter>
            <Button variant="outline" onClick={() => setOpen(false)}>{t('إلغاء')}</Button>
            <Button onClick={save} disabled={loading} className="bg-blue-600 hover:bg-blue-700">{loading ? <Loader2 className="w-4 h-4 animate-spin" /> : t('حفظ')}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}

// ══════════════════════════════════════════════
// التحاليل المخبرية
// ══════════════════════════════════════════════

// إضافة تحاليل متعددة مرة واحدة من قاموس التحاليل: بحث ← معاينة ←
// قائمة مضافة بنتيجة لكل تحليل ← حفظ الكل دفعة واحدة.
function BulkLabTestsDialog({ api, open, onClose, onSaved }) {
  const { t } = useLanguage()
  const [preview, setPreview] = useState(null)
  const [added, setAdded] = useState([])
  const [shared, setShared] = useState({
    lab_name: '', ordering_doctor: '', requested_date: '',
    sample_date: '', result_date: new Date().toISOString().split('T')[0],
  })
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const searchRef = useRef(null)

  const fetchTests = useCallback(async (query, signal) => {
    const res = await fetch(`/api/lab-tests/search?q=${encodeURIComponent(query)}`, { signal })
    if (!res.ok) throw new Error('lab search failed')
    const data = await res.json()
    return data.tests || []
  }, [])
  const badges = (row) => [
    t(labCategoryLabel(row.category)),
    `${t('العينة')}: ${t(sampleLabel(row.sample_type))}`,
    t(labPreparation(row).text),
  ].filter(Boolean)

  const previewTest = (row) => setPreview({
    test_name: row.name_ar || row.name_en || '', name_en: row.name_en || '',
    test_category: row.category || '', result_value: '', unit: '',
    reference_range: '', status: 'normal',
    preparation: labPreparation(row).text,
  })
  const previewFree = (text) => setPreview({
    test_name: text || '', name_en: '', test_category: '',
    result_value: '', unit: '', reference_range: '', status: 'normal',
    preparation: '',
  })
  const addPreview = () => {
    if (!preview?.test_name.trim()) { setError(t('اكتب اسم التحليل أولًا')); return }
    setError('')
    setAdded(list => [...list, preview])
    setPreview(null)
    searchRef.current?.focus()
  }
  const updateAdded = (i, field, value) => setAdded(list =>
    list.map((item, j) => (j === i ? { ...item, [field]: value } : item)))

  const saveAll = async () => {
    if (!added.length) { setError(t('أضف تحليلًا واحدًا على الأقل إلى القائمة')); return }
    const missing = added.findIndex(m => !m.test_name.trim()
      || !String(m.result_value || '').trim())
    if (missing >= 0) {
      setError(t('اكتب نتيجة التحليل رقم {count} أولًا', { count: missing + 1 }))
      return
    }
    setSaving(true); setError('')
    try {
      const res = await api.post('/lab-tests/bulk', {
        items: added.map(m => ({
          test_name: m.test_name.trim(),
          test_category: m.test_category || '',
          result_value: String(m.result_value).trim(),
          unit: m.unit || '', reference_range: m.reference_range || '',
          status: m.status || 'normal', workflow_status: 'completed',
          lab_name: shared.lab_name || '',
          ordering_doctor: shared.ordering_doctor || '',
          requested_date: shared.requested_date || '',
          sample_date: shared.sample_date || '',
          result_date: shared.result_date || '',
          test_date: shared.result_date || '',
        })),
      })
      if (res?.success && res.count) {
        onSaved(res.count)
        setAdded([]); setPreview(null)
        onClose()
      } else {
        setError(t(res?.message || res?.error
          || 'تعذر حفظ التحاليل — قائمتك كما هي، حاول مرة أخرى'))
      }
    } catch {
      setError(t('تعذر الاتصال بالخادم — لم يُحفظ شيء وقائمتك كما هي'))
    } finally { setSaving(false) }
  }

  const field = (label, value, onChange, placeholder = '') => (
    <label className="text-xs font-bold text-gray-700">
      {t(label)}
      <Input value={value || ''} placeholder={placeholder ? t(placeholder) : ''}
        onChange={e => onChange(e.target.value)} className="mt-1" />
    </label>
  )
  const resultFields = (m, update) => (
    <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
      {field('اسم التحليل *', m.test_name, v => update('test_name', v))}
      {field('قيمة النتيجة *', m.result_value,
        v => update('result_value', v), 'قيمة النتيجة')}
      {field('الوحدة', m.unit, v => update('unit', v), 'الوحدة')}
      {field('المجال الطبيعي', m.reference_range,
        v => update('reference_range', v), 'المجال الطبيعي')}
      <label className="text-xs font-bold text-gray-700">
        {t('تقييم النتيجة')}
        <select value={m.status || 'normal'}
          onChange={e => update('status', e.target.value)}
          className="mt-1 min-h-11 w-full rounded-lg border border-gray-200 bg-white px-3 py-2 text-sm">
          <option value="normal">{t('طبيعي')}</option>
          <option value="abnormal">{t('غير طبيعي')}</option>
          <option value="critical">{t('حرج')}</option>
        </select>
      </label>
    </div>
  )

  return (
    <Dialog open={open} onOpenChange={(o) => { if (!o && !saving) onClose() }}>
      <DialogContent className="max-w-2xl max-h-[92vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{t('إضافة تحاليل متعددة')}</DialogTitle>
        </DialogHeader>
        <div className="space-y-4 py-2">
          <DictionaryAutocomplete ref={searchRef}
            label="ابحث عن تحليل وأضفه"
            placeholder="ابحث عن تحليل بالعربي أو الإنجليزية"
            fetchItems={fetchTests}
            getBadges={badges}
            selected={preview}
            selectedTitle="معاينة التحليل قبل الإضافة"
            onChangeSelected={() => setPreview(null)}
            onSelect={previewTest}
            onFreeText={previewFree}
            freeTextLabel="تحليل مش في القايمة — كتابة حرة"
            renderSelected={(m) => (
              <div className="mt-2 space-y-2">
                <p className="font-bold">
                  {m.test_name}{' '}
                  {m.name_en && <span dir="ltr" className="text-gray-500">{m.name_en}</span>}
                </p>
                {m.preparation && (
                  <p className="text-xs text-gray-500">{t(m.preparation)}</p>
                )}
                {resultFields(m, (f, v) =>
                  setPreview(p => ({ ...p, [f]: v })))}
                <Button type="button" onClick={addPreview}
                  className="min-h-11 w-full bg-blue-600 hover:bg-blue-700">
                  {t('إضافة التحليل إلى القائمة')}
                </Button>
              </div>
            )} />

          {added.length > 0 && (
            <div className="space-y-2">
              <div className="flex items-center justify-between gap-2">
                <h4 className="text-sm font-black">
                  {t('التحاليل المضافة')} ({added.length})
                </h4>
                <Button type="button" size="sm" variant="outline"
                  onClick={() => setAdded([])}>
                  {t('تفريغ القائمة')}
                </Button>
              </div>
              {added.map((m, i) => (
                <div key={i} className="rounded-xl border border-gray-100 bg-gray-50 p-3">
                  <div className="mb-2 flex items-start justify-between gap-2">
                    <p className="font-bold">
                      {m.test_name}{' '}
                      {m.name_en && <span dir="ltr" className="text-gray-500">{m.name_en}</span>}
                    </p>
                    <Button type="button" size="sm" variant="outline"
                      aria-label={t('شيل التحليل')}
                      onClick={() => setAdded(list => list.filter((_, j) => j !== i))}>
                      <Trash2 className="w-4 h-4" /> {t('شيل')}
                    </Button>
                  </div>
                  {resultFields(m, (f, v) => updateAdded(i, f, v))}
                </div>
              ))}
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                {field('اسم المعمل', shared.lab_name,
                  v => setShared(s => ({ ...s, lab_name: v })))}
                {field('الطبيب الطالب', shared.ordering_doctor,
                  v => setShared(s => ({ ...s, ordering_doctor: v })))}
                <label className="text-xs font-bold text-gray-700">
                  {t('تاريخ الطلب')}
                  <Input type="date" value={shared.requested_date} className="mt-1"
                    onChange={e => setShared(s => ({ ...s, requested_date: e.target.value }))} />
                </label>
                <label className="text-xs font-bold text-gray-700">
                  {t('تاريخ أخذ العينة')}
                  <Input type="date" value={shared.sample_date} className="mt-1"
                    onChange={e => setShared(s => ({ ...s, sample_date: e.target.value }))} />
                </label>
                <label className="text-xs font-bold text-gray-700">
                  {t('تاريخ النتيجة')}
                  <Input type="date" value={shared.result_date} className="mt-1"
                    onChange={e => setShared(s => ({ ...s, result_date: e.target.value }))} />
                </label>
              </div>
            </div>
          )}
          {error && (
            <p role="alert" className="rounded-lg border border-red-300 bg-red-50 px-3 py-2 text-sm font-semibold text-red-800">
              {error}
            </p>
          )}
        </div>
        <DialogFooter>
          <Button variant="outline" disabled={saving} onClick={onClose}>{t('إلغاء')}</Button>
          <Button onClick={saveAll} disabled={saving || !added.length}
            className="bg-blue-600 hover:bg-blue-700">
            {saving ? <Loader2 className="w-4 h-4 animate-spin" />
              : t('حفظ {count} تحليل مرة واحدة', { count: added.length })}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function LabTestsTab({ api }) {
  const { t } = useLanguage()
  const [items, setItems] = useState([])
  const [open, setOpen] = useState(false)
  const [editing, setEditing] = useState(null)
  const [form, setForm] = useState({})
  const [loading, setLoading] = useState(false)
  const [bloodTypeDetected, setBloodTypeDetected] = useState(null)
  const [lightbox, setLightbox] = useState(null)
  const [saveError, setSaveError] = useState('')
  const [bulkOpen, setBulkOpen] = useState(false)
  const [bulkNotice, setBulkNotice] = useState('')

  const load = useCallback(() => api.get('/lab-tests').then(d => Array.isArray(d) && setItems(d)), [api])
  useEffect(() => { load() }, [load])

  const openAdd = () => { setEditing(null); setSaveError(''); setForm({ status: 'normal', workflow_status: 'pending' }); setBloodTypeDetected(null); setOpen(true) }
  const openEdit = (item) => { setEditing(item); setSaveError(''); setForm({ ...item, workflow_status: item.workflow_status || 'pending' }); setBloodTypeDetected(null); setOpen(true) }

  const handleTestNameChange = (val) => {
    setForm(f => ({ ...f, test_name: val }))
    setBloodTypeDetected(
      val.toLowerCase().includes('فصيلة') || val.toLowerCase().includes('blood type') ||
      val.toLowerCase().includes('blood group') || val.toLowerCase().includes('abo')
    )
  }

  const save = async () => {
    if (!String(form.test_name || '').trim()) { setSaveError(t('اسم التحليل مطلوب')); return }
    setLoading(true); setSaveError('')
    const res = editing ? await api.put(`/lab-tests/${editing.id}`, form) : await api.post('/lab-tests', form)
    setLoading(false)
    if (res.id) { await load(); setOpen(false) }
    else setSaveError(res.message || t('تعذر الحفظ — بياناتك كما كتبتها، حاول مرة أخرى'))
  }
  const remove = (id) => optimisticDelete({ items, setItems, id, t,
    confirmText: 'هل تريد حذف هذا السجل؟', successText: 'تم حذف السجل بنجاح',
    failureText: 'تعذر حذف السجل — لم يُحذف شيء، حاول مرة أخرى',
    request: () => api.del(`/lab-tests/${id}`) })

  // Group by test_name for comparison table
  const grouped = items.reduce((acc, item) => {
    const key = item.test_name || 'غير مصنف'
    if (!acc[key]) acc[key] = []
    acc[key].push(item)
    return acc
  }, {})

  return (
    <>
      {lightbox && (
        <div className="fixed inset-0 bg-black/80 z-50 flex items-center justify-center p-4" onClick={() => setLightbox(null)}>
          <img src={lightbox} alt={t('نتيجة التحليل')} className="max-w-full max-h-full rounded-xl object-contain" />
        </div>
      )}

      {bulkNotice && <p role="status" className="mb-3 rounded-lg border border-green-200 bg-green-50 px-3 py-2 text-sm font-semibold text-green-800">{bulkNotice}</p>}
      <div className="flex flex-wrap justify-end gap-2 mb-4">
        <Button variant="outline" onClick={() => setBulkOpen(true)}
          className="gap-2 border-blue-200 text-blue-700 hover:bg-blue-50">
          <Plus className="w-4 h-4" /> {t('إضافة تحاليل متعددة')}
        </Button>
        <Button onClick={openAdd} className="gap-2 bg-blue-600 hover:bg-blue-700"><Plus className="w-4 h-4" /> {t('إضافة تحليل')}</Button>
      </div>
      <BulkLabTestsDialog api={api} open={bulkOpen}
        onClose={() => setBulkOpen(false)}
        onSaved={async (count) => {
          setBulkNotice(t('تمت إضافة {count} تحليل بنجاح ✓', { count }))
          await load()
        }} />

      {items.length === 0 ? (
        <div className="text-center py-16 text-gray-400">
          <FlaskConical className="w-12 h-12 mx-auto mb-3 opacity-30" />
          <p>{t('لا توجد تحاليل مخبرية مسجلة بعد')}</p>
        </div>
      ) : (
        <div className="space-y-6">
          {Object.entries(grouped).map(([testName, rows]) => {
            const refRange = rows.find(r => r.reference_range)?.reference_range
            const sorted = [...rows].sort((a, b) => (a.test_date || '').localeCompare(b.test_date || ''))
            return (
              <div key={testName} className="bg-white border border-gray-100 rounded-2xl shadow-sm overflow-hidden">
                {/* رأس التحليل */}
                <div className="flex items-center justify-between gap-3 px-4 py-3 bg-indigo-50 border-b border-indigo-100">
                  <div className="flex items-center gap-2">
                    <FlaskConical className="w-4 h-4 text-indigo-600" />
                    <span className="font-bold text-indigo-900 text-sm">{testName === 'غير مصنف' ? t('غير مصنف') : testName}</span>
                    {rows.length > 1 && (
                      <span className="text-xs bg-indigo-200 text-indigo-800 rounded-full px-2 py-0.5">{t('{count} نتيجة', { count: rows.length })}</span>
                    )}
                  </div>
                  {refRange && (
                    <div className="text-xs bg-green-50 text-green-700 border border-green-200 rounded-lg px-3 py-1">
                      <span className="opacity-60 ml-1">{t('المجال الطبيعي:')}</span>
                      <span className="font-mono font-medium">{refRange}</span>
                    </div>
                  )}
                </div>

                {/* جدول المقارنة */}
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[640px] text-sm">
                    <thead>
                      <tr className="text-xs text-gray-500 bg-gray-50 border-b border-gray-100">
                        <th className="text-right px-4 py-2">{t('الطلب / العينة / النتيجة')}</th>
                        <th className="text-center px-3 py-2">{t('النتيجة')}</th>
                        <th className="text-center px-3 py-2">{t('حالة التحليل')}</th>
                        <th className="text-center px-3 py-2">{t('تقييم النتيجة')}</th>
                        <th className="text-right px-3 py-2">{t('المعمل')}</th>
                        <th className="text-center px-3 py-2">{t('صورة')}</th>
                        <th className="text-center px-3 py-2">{t('إجراء')}</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-gray-50">
                      {sorted.map(row => (
                        <tr key={row.id} className={`hover:bg-gray-50/50 ${row.status === 'critical' ? 'bg-red-50/40' : row.status === 'abnormal' ? 'bg-orange-50/40' : ''}`}>
                          <td className="px-4 py-2.5 font-medium text-gray-800 whitespace-nowrap text-xs leading-5">
                            {row.requested_date && <div>{t('طلب: {date}', { date: row.requested_date })}</div>}
                            {row.sample_date && <div>{t('عينة: {date}', { date: row.sample_date })}</div>}
                            {(row.result_date || row.test_date) && <div>{t('نتيجة: {date}', { date: row.result_date || row.test_date })}</div>}
                            {!row.requested_date && !row.sample_date && !row.result_date && !row.test_date && '—'}
                            {row.status_history?.length > 0 && <div className="text-gray-400">{t('سجل التغيير: {count}', { count: row.status_history.length })}</div>}
                          </td>
                          <td className="px-3 py-2.5 text-center">
                            <span className="font-mono font-semibold text-gray-900">{row.result_value || '—'}</span>
                            {row.unit && <span className="text-xs text-gray-400 mr-1">{row.unit}</span>}
                          </td>
                          <td className="px-3 py-2.5 text-center">
                            <Badge className={`text-xs ${labWorkflowColors[row.workflow_status] || 'bg-gray-100'}`}>{t(labWorkflowLabels[row.workflow_status] || 'قيد الانتظار')}</Badge>
                          </td>
                          <td className="px-3 py-2.5 text-center">
                            {row.result_value
                              ? <Badge className={`text-xs ${statusColors[row.status] || 'bg-gray-100'}`}>{t(statusLabels[row.status] || row.status)}</Badge>
                              : <span className="text-gray-300">—</span>}
                          </td>
                          <td className="px-3 py-2.5 text-gray-500 text-xs">{row.lab_name || '—'}</td>
                          <td className="px-3 py-2.5 text-center">
                            {row.attachment_data
                              ? <button onClick={() => setLightbox(row.attachment_data)} className="text-blue-500 hover:text-blue-700"><ZoomIn className="w-4 h-4 mx-auto" /></button>
                              : <span className="text-gray-300">—</span>
                            }
                          </td>
                          <td className="px-3 py-2.5">
                            <div className="flex items-center justify-center gap-1">
                              <EditDeleteButtons compact itemName={row.name || row.allergen || row.test_name || row.vaccine_name || row.scan_type || ''} onEdit={() => openEdit(row)} onDelete={() => remove(row.id)} />
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )
          })}
        </div>
      )}

      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-lg">
          <DialogHeader><DialogTitle>{editing ? t('تعديل تحليل مخبري') : t('إضافة تحليل مخبري')}</DialogTitle></DialogHeader>
          <div className="grid grid-cols-2 gap-4 py-2">
            <div className="col-span-2">
              <Input placeholder={t('اسم التحليل *')} value={form.test_name || ''} onChange={e => handleTestNameChange(e.target.value)} />
              {bloodTypeDetected && (
                <p className="text-xs text-blue-600 mt-1 flex items-center gap-1">
                  <Droplets className="w-3 h-3" /> {t('سيتم تحديث فصيلة الدم تلقائياً من النتيجة')}
                </p>
              )}
            </div>
            <Select value={form.test_category || ''} onValueChange={v => setForm({ ...form, test_category: v })}>
              <SelectTrigger><SelectValue placeholder={t('التصنيف')} /></SelectTrigger>
              <SelectContent>
                <SelectItem value="blood">{t('دم')}</SelectItem><SelectItem value="urine">{t('بول')}</SelectItem>
                <SelectItem value="culture">{t('مزرعة')}</SelectItem><SelectItem value="hormones">{t('هرمونات')}</SelectItem>
                <SelectItem value="chemistry">{t('كيمياء')}</SelectItem><SelectItem value="immunology">{t('مناعة')}</SelectItem>
                <SelectItem value="other">{t('أخرى')}</SelectItem>
              </SelectContent>
            </Select>
            <Select value={form.workflow_status || 'pending'} onValueChange={v => setForm({ ...form, workflow_status: v })}>
              <SelectTrigger><SelectValue placeholder={t('حالة التحليل')} /></SelectTrigger>
              <SelectContent>
                <SelectItem value="pending">{t('قيد الانتظار')}</SelectItem>
                <SelectItem value="in_progress">{t('جارٍ التنفيذ')}</SelectItem>
                <SelectItem value="completed">{t('مكتمل')}</SelectItem>
                <SelectItem value="cancelled">{t('ملغي')}</SelectItem>
              </SelectContent>
            </Select>
            <div><label className="text-xs text-gray-500 mb-1 block">{t('تاريخ الطلب')}</label><Input type="date" value={form.requested_date || ''} onChange={e => setForm({ ...form, requested_date: e.target.value })} /></div>
            <div><label className="text-xs text-gray-500 mb-1 block">{t('تاريخ أخذ العينة')}</label><Input type="date" value={form.sample_date || ''} onChange={e => setForm({ ...form, sample_date: e.target.value })} /></div>
            <div><label className="text-xs text-gray-500 mb-1 block">{t('تاريخ النتيجة')}</label><Input type="date" value={form.result_date || form.test_date || ''} onChange={e => setForm({ ...form, result_date: e.target.value, test_date: e.target.value })} /></div>
            <Input placeholder={t('اسم المعمل')} value={form.lab_name || ''} onChange={e => setForm({ ...form, lab_name: e.target.value })} />
            <Input placeholder={t('الطبيب الطالب')} value={form.ordering_doctor || ''} onChange={e => setForm({ ...form, ordering_doctor: e.target.value })} />
            <Input placeholder={t('قيمة النتيجة')} value={form.result_value || ''} onChange={e => setForm({ ...form, result_value: e.target.value })} />
            <Input placeholder={t('الوحدة')} value={form.unit || ''} onChange={e => setForm({ ...form, unit: e.target.value })} />
            <Input placeholder={t('المجال الطبيعي')} value={form.reference_range || ''} onChange={e => setForm({ ...form, reference_range: e.target.value })} />
            <Select value={form.status || 'normal'} onValueChange={v => setForm({ ...form, status: v })}>
              <SelectTrigger><SelectValue placeholder={t('تقييم النتيجة')} /></SelectTrigger>
              <SelectContent><SelectItem value="normal">{t('طبيعي')}</SelectItem><SelectItem value="abnormal">{t('غير طبيعي')}</SelectItem><SelectItem value="critical">{t('حرج')}</SelectItem></SelectContent>
            </Select>
            <div className="col-span-2"><Input placeholder={t('التفسير')} value={form.interpretation || ''} onChange={e => setForm({ ...form, interpretation: e.target.value })} /></div>
            <ImageUpload label={t('🔬 صورة نتيجة التحليل (اختياري)')} value={form.attachment_data || null} onChange={v => setForm({ ...form, attachment_data: v })} />
            {editing?.status_history?.length > 0 && (
              <div className="col-span-2 rounded-lg bg-gray-50 p-3 text-xs text-gray-600">
                <p className="mb-1 font-bold">{t('سجل تغيير الحالة والتواريخ')}</p>
                {editing.status_history.map((entry, i) => (
                  <p key={i}>{String(entry.at || '').slice(0, 16).replace('T', ' ')} — {Object.entries(entry.changes || {}).map(([k, v]) => `${t(k)}: ${v?.[0] ?? '—'} ← ${v?.[1] ?? '—'}`).join('، ')}</p>
                ))}
              </div>
            )}
          </div>
          {saveError && <p role="alert" className="rounded-lg border border-red-300 bg-red-50 px-3 py-2 text-sm font-semibold text-red-800">{saveError}</p>}
          <DialogFooter>
            <Button variant="outline" onClick={() => setOpen(false)}>{t('إلغاء')}</Button>
            <Button onClick={save} disabled={loading} className="bg-blue-600 hover:bg-blue-700">{loading ? <Loader2 className="w-4 h-4 animate-spin" /> : t('حفظ')}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  )
}

// ══════════════════════════════════════════════
// الأشعة والتصوير الطبي
// ══════════════════════════════════════════════
function RadiologyTab({ api }) {
  const { t } = useLanguage()
  const [items, setItems] = useState([])
  const [open, setOpen] = useState(false)
  const [editing, setEditing] = useState(null)
  const [form, setForm] = useState({})
  const [loading, setLoading] = useState(false)

  const load = useCallback(() => api.get('/radiology').then(d => Array.isArray(d) && setItems(d)), [api])
  useEffect(() => { load() }, [load])

  const openAdd = () => { setEditing(null); setForm({ scan_type: 'xray' }); setOpen(true) }
  const openEdit = (item) => { setEditing(item); setForm({ ...item }); setOpen(true) }
  const save = async () => {
    setLoading(true)
    const res = editing ? await api.put(`/radiology/${editing.id}`, form) : await api.post('/radiology', form)
    setLoading(false)
    if (res.id) { load(); setOpen(false) }
  }
  const remove = (id) => optimisticDelete({ items, setItems, id, t,
    confirmText: 'هل تريد حذف هذا السجل؟', successText: 'تم حذف السجل بنجاح',
    failureText: 'تعذر حذف السجل — لم يُحذف شيء، حاول مرة أخرى',
    request: () => api.del(`/radiology/${id}`) })

  const [lightboxRad, setLightboxRad] = useState(null)

  return (
    <>
      {lightboxRad && (
        <div className="fixed inset-0 bg-black/85 z-50 flex items-center justify-center p-4" onClick={() => setLightboxRad(null)}>
          <img src={lightboxRad} alt={t('صورة طبية')} className="max-w-full max-h-[90vh] rounded-xl object-contain shadow-2xl" />
          <button className="absolute top-4 right-4 text-white bg-black/30 rounded-full p-2" onClick={() => setLightboxRad(null)}>✕</button>
        </div>
      )}
      <SectionList items={items} addLabel={t('إضافة أشعة')} onAdd={openAdd} renderCard={(r) => (
        <Card key={r.id} className="border-r-4 border-r-indigo-400">
          <CardContent className="p-5">
            <div className="flex items-start justify-between gap-4">
              {/* صورة مصغرة قابلة للنقر */}
              {r.attachment_data && (
                <button onClick={() => setLightboxRad(r.attachment_data)} className="shrink-0 group relative rounded-xl overflow-hidden border border-gray-200 bg-gray-50">
                  <img src={r.attachment_data} alt={t('أشعة')} className="w-24 h-20 object-cover group-hover:opacity-75 transition-opacity" />
                  <div className="absolute inset-0 flex items-center justify-center opacity-0 group-hover:opacity-100 bg-black/30 transition-opacity">
                    <ZoomIn className="w-6 h-6 text-white" />
                  </div>
                </button>
              )}
              <div className="flex-1 grid grid-cols-2 md:grid-cols-3 gap-4">
                <FieldRow label={t('نوع الأشعة')}><Badge className="bg-indigo-100 text-indigo-800">{t(scanTypeLabels[r.scan_type] || r.scan_type)}</Badge></FieldRow>
                <FieldRow label={t('الجزء المصوَّر')} value={r.body_part} />
                <FieldRow label={t('التاريخ')} value={r.scan_date} />
                <FieldRow label={t('المركز')} value={r.facility} />
                <FieldRow label={t('الطبيب الطالب')} value={r.ordering_doctor} />
                {r.findings && <div className="col-span-full"><FieldRow label={t('النتائج')} value={r.findings} /></div>}
                {r.impression && <div className="col-span-full"><FieldRow label={t('التفسير النهائي')} value={r.impression} /></div>}
                {r.report_data && (
                  <div className="col-span-full">
                    <p className="text-xs text-gray-500 mb-1">{t('صورة التقرير')}</p>
                    <button onClick={() => setLightboxRad(r.report_data)} className="group relative inline-block rounded-lg overflow-hidden border border-gray-200">
                      <img src={r.report_data} alt={t('تقرير')} className="max-h-32 rounded object-contain bg-gray-50 group-hover:opacity-75 transition-opacity" />
                    </button>
                  </div>
                )}
              </div>
              <div className="flex gap-2 shrink-0">
                <EditDeleteButtons compact itemName={r.name || r.allergen || r.test_name || r.vaccine_name || r.scan_type || ''} onEdit={() => openEdit(r)} onDelete={() => remove(r.id)} />
              </div>
            </div>
          </CardContent>
        </Card>
      )} />

      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-lg">
          <DialogHeader><DialogTitle>{editing ? t('تعديل أشعة / تصوير طبي') : t('إضافة أشعة / تصوير طبي')}</DialogTitle></DialogHeader>
          <div className="grid grid-cols-2 gap-4 py-2">
            <Select value={form.scan_type || 'xray'} onValueChange={v => setForm({ ...form, scan_type: v })}>
              <SelectTrigger><SelectValue placeholder={t('نوع الأشعة *')} /></SelectTrigger>
              <SelectContent>
                <SelectItem value="xray">{t('أشعة X')}</SelectItem><SelectItem value="mri">{t('رنين مغناطيسي')}</SelectItem>
                <SelectItem value="ct">{t('أشعة مقطعية CT')}</SelectItem><SelectItem value="ultrasound">{t('موجات صوتية')}</SelectItem>
                <SelectItem value="pet">PET Scan</SelectItem><SelectItem value="mammo">{t('ماموجرام')}</SelectItem>
              </SelectContent>
            </Select>
            <Input placeholder={t('الجزء المصوَّر *')} value={form.body_part || ''} onChange={e => setForm({ ...form, body_part: e.target.value })} />
            <Input type="date" value={form.scan_date || ''} onChange={e => setForm({ ...form, scan_date: e.target.value })} />
            <Input placeholder={t('المركز / المستشفى')} value={form.facility || ''} onChange={e => setForm({ ...form, facility: e.target.value })} />
            <Input placeholder={t('طبيب الأشعة')} value={form.radiologist || ''} onChange={e => setForm({ ...form, radiologist: e.target.value })} />
            <Input placeholder={t('الطبيب الطالب')} value={form.ordering_doctor || ''} onChange={e => setForm({ ...form, ordering_doctor: e.target.value })} />
            <div className="col-span-2"><Input placeholder={t('سبب الطلب')} value={form.reason || ''} onChange={e => setForm({ ...form, reason: e.target.value })} /></div>
            <div className="col-span-2"><Input placeholder={t('النتائج')} value={form.findings || ''} onChange={e => setForm({ ...form, findings: e.target.value })} /></div>
            <div className="col-span-2"><Input placeholder={t('التفسير النهائي')} value={form.impression || ''} onChange={e => setForm({ ...form, impression: e.target.value })} /></div>
            <div className="col-span-2"><Input placeholder={t('التوصيات')} value={form.recommendation || ''} onChange={e => setForm({ ...form, recommendation: e.target.value })} /></div>
            <ImageUpload label={t('🩻 صورة الأشعة (اختياري)')} value={form.attachment_data || null} onChange={v => setForm({ ...form, attachment_data: v })} />
            <ImageUpload label={t('📄 صورة التقرير (اختياري)')} value={form.report_data || null} onChange={v => setForm({ ...form, report_data: v })} />
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setOpen(false)}>{t('إلغاء')}</Button>
            <Button onClick={save} disabled={loading} className="bg-blue-600 hover:bg-blue-700">{loading ? <Loader2 className="w-4 h-4 animate-spin" /> : t('حفظ')}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  )
}

// ══════════════════════════════════════════════
// التاريخ المرضي
// ══════════════════════════════════════════════
function MedicalHistoryTab({ api }) {
  const { t } = useLanguage()
  const [data, setData] = useState(null)
  const [form, setForm] = useState({})
  const [editing, setEditing] = useState(false)
  const [loading, setLoading] = useState(false)
  const [familyForm, setFamilyForm] = useState({ disease: '', relation: '', notes: '' })

  const load = useCallback(() => api.get('/history').then(d => { setData(d); setForm({ ...d, family_history: d?.family_history || [] }) }), [api])
  useEffect(() => { load() }, [load])

  const save = async () => {
    setLoading(true)
    const res = await api.put('/history', form)
    setLoading(false)
    if (res && (res.patient_id || res.success)) { setData(res); setEditing(false) }
  }

  const addFamily = () => {
    if (!familyForm.disease) return
    setForm(f => ({ ...f, family_history: [...(f.family_history || []), { ...familyForm }] }))
    setFamilyForm({ disease: '', relation: '', notes: '' })
  }
  const removeFamily = (i) => setForm(f => ({ ...f, family_history: (f.family_history || []).filter((_, idx) => idx !== i) }))

  const smokeLabels = { never: 'لا يدخن', former: 'سبق له', current: 'مدخن' }
  const alcoholLabels = { never: 'لا', occasional: 'أحياناً', regular: 'منتظم' }
  const activityLabels = { sedentary: 'خامل', light: 'خفيف', moderate: 'معتدل', active: 'نشط' }

  if (!editing) return (
    <div className="space-y-6">
      <div className="flex justify-end">
        <Button onClick={() => setEditing(true)} className="gap-2 bg-blue-600 hover:bg-blue-700"><Pencil className="w-4 h-4" /> {t('تعديل التاريخ المرضي')}</Button>
      </div>
      {/* بطاقات التاريخ المرضي تظهر دائمًا كما في ملف فرد العائلة،
          والقيم الفارغة «—» حتى تُدخل من زر التعديل. */}
      {data === null ? (
        <div className="text-center py-16 text-gray-400"><History className="w-12 h-12 mx-auto mb-3 opacity-30" /></div>
      ) : (
        <div className="grid md:grid-cols-2 gap-6">
          <Card><CardHeader><CardTitle className="text-base">{t('العادات الصحية')}</CardTitle></CardHeader>
            <CardContent className="grid grid-cols-2 gap-4">
              <FieldRow label={t('التدخين')} value={data.smoking_status ? t(smokeLabels[data.smoking_status] || data.smoking_status) : '—'} />
              {data.smoking_years && <FieldRow label={t('سنوات التدخين')} value={t('{count} سنة', { count: data.smoking_years })} />}
              <FieldRow label={t('الكحول')} value={data.alcohol_use ? t(alcoholLabels[data.alcohol_use] || data.alcohol_use) : '—'} />
              <FieldRow label={t('النشاط البدني')} value={data.physical_activity ? t(activityLabels[data.physical_activity] || data.physical_activity) : '—'} />
            </CardContent>
          </Card>
          <Card><CardHeader><CardTitle className="text-base">{t('الحالات المزمنة والوراثية')}</CardTitle></CardHeader>
            <CardContent className="space-y-3">
              <FieldRow label={t('أمراض مزمنة')} value={data.chronic_conditions} />
              <FieldRow label={t('أمراض وراثية')} value={data.genetic_conditions} />
              <FieldRow label={t('ملاحظات')} value={data.general_notes} />
            </CardContent>
          </Card>
          {data.family_history?.length > 0 && (
            <Card className="md:col-span-2"><CardHeader><CardTitle className="text-base">{t('التاريخ العائلي')}</CardTitle></CardHeader>
              <CardContent>
                <div className="divide-y">
                  {data.family_history.map((f, i) => (
                    <div key={i} className="py-3 grid grid-cols-3 gap-4">
                      <FieldRow label={t('المرض')} value={f.disease} />
                      <FieldRow label={t('صلة القرابة')} value={f.relation} />
                      <FieldRow label={t('ملاحظات')} value={f.notes} />
                    </div>
                  ))}
                </div>
              </CardContent>
            </Card>
          )}
        </div>
      )}
    </div>
  )

  return (
    <div className="space-y-5">
      <div className="grid md:grid-cols-2 gap-4">
        <div>
          <label className="text-xs font-medium text-gray-600 block mb-1">{t('التدخين')}</label>
          <Select value={form.smoking_status || ''} onValueChange={v => setForm({ ...form, smoking_status: v })}>
            <SelectTrigger><SelectValue placeholder={t('اختر')} /></SelectTrigger>
            <SelectContent><SelectItem value="never">{t('لا يدخن')}</SelectItem><SelectItem value="former">{t('سبق له')}</SelectItem><SelectItem value="current">{t('مدخن حالياً')}</SelectItem></SelectContent>
          </Select>
        </div>
        <div>
          <label className="text-xs font-medium text-gray-600 block mb-1">{t('النشاط البدني')}</label>
          <Select value={form.physical_activity || ''} onValueChange={v => setForm({ ...form, physical_activity: v })}>
            <SelectTrigger><SelectValue placeholder={t('اختر')} /></SelectTrigger>
            <SelectContent><SelectItem value="sedentary">{t('خامل')}</SelectItem><SelectItem value="light">{t('خفيف')}</SelectItem><SelectItem value="moderate">{t('معتدل')}</SelectItem><SelectItem value="active">{t('نشط')}</SelectItem></SelectContent>
          </Select>
        </div>
        <div className="col-span-2"><Input placeholder={t('الأمراض المزمنة')} value={form.chronic_conditions || ''} onChange={e => setForm({ ...form, chronic_conditions: e.target.value })} /></div>
        <div className="col-span-2"><Input placeholder={t('الأمراض الوراثية')} value={form.genetic_conditions || ''} onChange={e => setForm({ ...form, genetic_conditions: e.target.value })} /></div>
        <div className="col-span-2"><Input placeholder={t('ملاحظات عامة')} value={form.general_notes || ''} onChange={e => setForm({ ...form, general_notes: e.target.value })} /></div>
      </div>

      <Card><CardHeader><CardTitle className="text-base">{t('التاريخ العائلي')}</CardTitle></CardHeader>
        <CardContent className="space-y-3">
          {(form.family_history || []).map((f, i) => (
            <div key={i} className="flex items-center gap-2 bg-gray-50 p-2 rounded-lg text-sm">
              <span className="flex-1">{f.disease} · {f.relation}</span>
              <button type="button" title={t('حذف من التاريخ العائلي')} aria-label={t('حذف من التاريخ العائلي')} className="inline-flex min-h-9 items-center gap-1 rounded-lg px-2 text-xs font-bold text-rose-700 hover:bg-rose-50" onClick={() => removeFamily(i)}><X className="w-3.5 h-3.5" />{t('حذف')}</button>
            </div>
          ))}
          <div className="grid grid-cols-3 gap-2">
            <Input placeholder={t('المرض')} value={familyForm.disease} onChange={e => setFamilyForm({ ...familyForm, disease: e.target.value })} />
            <Input placeholder={t('صلة القرابة')} value={familyForm.relation} onChange={e => setFamilyForm({ ...familyForm, relation: e.target.value })} />
            <Button variant="outline" onClick={addFamily}><Plus className="w-4 h-4" /></Button>
          </div>
        </CardContent>
      </Card>

      <div className="flex gap-2 justify-end">
        <Button variant="outline" onClick={() => setEditing(false)}>{t('إلغاء')}</Button>
        <Button onClick={save} disabled={loading} className="bg-blue-600 hover:bg-blue-700">{loading ? <Loader2 className="w-4 h-4 animate-spin" /> : t('حفظ التغييرات')}</Button>
      </div>
    </div>
  )
}

// ══════════════════════════════════════════════
// التقرير الطبي الشامل
// ══════════════════════════════════════════════
// التقرير الطبي الشامل الموحد: الملخص السريري + التقرير الشامل في مكان
// واحد داخل الملف الطبي فقط، وبنفس QR بطاقة الطوارئ القابل للإلغاء/التجديد
// الذي يفتح الملف الطبي الشامل للقراءة فقط مع صوره المحملة. عرض وطباعة وإرسال وحفظ صورة وPDF.
function MedicalReportModal({ api, open, onClose }) {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(false)
  const [qrUrl, setQrUrl] = useState(null)
  const [qrBase64, setQrBase64] = useState(null)
  const [shareMsg, setShareMsg] = useState('')
  // لغة التقرير وحدها: زر التقرير يفتح اختيار عربي/English أولًا،
  // ثم يظهر التقرير ويُطبع بتلك اللغة دون تغيير لغة الموقع.
  const [reportLang, setReportLang] = useState(null)
  const [rt, setRt] = useState(() => (s) => s)
  const chooseReportLang = async (next) => {
    const translator = await loadTranslator(next)
    setRt(() => translator)
    setReportLang(next)
    setShareMsg('')
  }

  useEffect(() => {
    if (!open) { setReportLang(null); return }
    setLoading(true)
    Promise.all([
      api.get('/clinical-summary'),
      api.get('/report'),
      api.get('/public-token'),
    ]).then(([summary, report, tok]) => {
      setData({ summary, report })
      setQrUrl(tok?.enabled && tok?.token
        ? `${window.location.origin}/public-record/${tok.token}` : null)
      // صورة QR من خادم صحتي — الرابط لا يُرسل لأي خدمة خارجية
      setQrBase64(tok?.enabled ? (tok?.qr_base64 || null) : null)
    }).catch(() => setData(null)).finally(() => setLoading(false))
  }, [open, api])

  if (!open) return null
  if (!reportLang) {
    return <ReportLanguageDialog open={open} onClose={onClose}
      onChoose={chooseReportLang} />
  }
  const summary = data?.summary
  const report = data?.report
  const patient = summary?.patient || {}
  const age = calcAge(patient.date_of_birth || report?.patient?.date_of_birth)
  // التطعيمات في التقرير الشامل للأطفال فقط (أقل من 18 سنة معروفة)؛
  // للبالغين لا تظهر، وبياناتها باقية في تبويب التطعيمات كما هي.
  const isChild = age !== null && age < 18
  const name = [patient.first_name, patient.last_name].filter(Boolean).join(' ')
    || report?.patient?.name || '—'
  const fmt = (iso) => iso
    ? new Date(iso).toLocaleDateString(reportLang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn')
    : '—'

  const sections = summary ? [
    { title: rt('التاريخ المرضي'), emptyText: rt('لا توجد أمراض مسجلة'),
      items: (summary.diseases || []).map(d => ({ title: d.name, meta: fmt(d.diagnosis_date), body: [rt(statusLabels[d.status] || d.status || ''), d.treating_doctor, d.hospital, d.treatment_summary, d.notes].filter(Boolean).join(' · ') })) },
    { title: rt('العمليات الجراحية'), emptyText: rt('لا توجد عمليات جراحية مسجلة'),
      items: (summary.surgeries || []).map(s => ({ title: s.name, meta: fmt(s.surgery_date), body: [s.hospital, s.surgeon, rt(outcomeLabels[s.outcome] || s.outcome || '')].filter(Boolean).join(' · ') })) },
    { title: rt('⚠ الحساسية'), emptyText: rt('لا توجد حساسية مسجلة'),
      items: (summary.allergies || []).map(a => ({ title: a.allergen, meta: rt(severityLabels[a.severity] || a.severity || ''), body: a.reaction || '' })) },
    { title: rt('الأدوية الحالية'), emptyText: rt('لا توجد أدوية حالية مسجلة'),
      table: { headers: [rt('الدواء'), rt('الجرعة'), rt('التكرار')], rows: (summary.current_medications || []).map(m => [m.name, m.dosage, rt(m.frequency || '')]) } },
    ...(isChild ? [{ title: rt('التطعيمات'), emptyText: rt('لا توجد تطعيمات مسجلة'),
      items: (report?.vaccinations || []).map(v => ({ title: rt(v.vaccine_name || v.name || '—'), meta: fmt(v.date_given || v.vaccination_date), body: v.notes || '' })) }] : []),
    { title: rt('التحاليل المخبرية'), emptyText: rt('لا توجد تحاليل مكتملة مسجلة'),
      table: { headers: [rt('التحليل'), rt('تاريخ الطلب'), rt('تاريخ العينة'), rt('تاريخ النتيجة'), rt('النتيجة'), rt('الحالة')], rows: (summary.lab_tests || []).map(l => [l.test_name, fmt(l.requested_date), fmt(l.sample_date), fmt(l.result_date || l.test_date), [l.result_value, l.unit].filter(Boolean).join(' '), rt(labWorkflowLabels[l.workflow_status] || statusLabels[l.status] || l.status || '')]) } },
    { title: rt('الأشعة والتصوير الطبي'), emptyText: rt('لا توجد أشعة مكتملة مسجلة'),
      items: (summary.radiology || []).map(r => ({ title: [rt(scanTypeLabels[r.scan_type] || r.scan_type || ''), r.body_part].filter(Boolean).join(' — '), meta: fmt(r.scan_date), body: [r.findings, r.impression].filter(Boolean).join(' · ') })) },
    { title: rt('العلامات الحيوية'), emptyText: rt('لا توجد قراءات علامات حيوية مسجلة'),
      table: { nowrap: true, align: ['start', 'start', ...VITAL_FIELDS.map(() => 'center'), 'start'],
        headers: [rt('التاريخ'), rt('الوقت'), ...VITAL_FIELDS.map(f => f.shortLabel), rt('ملاحظات')],
        rows: groupVitalSigns(summary.vital_signs || []).flatMap(g =>
          g.readings.map((r, i) => [
            ...(i === 0 ? [{ text: fmt(g.date), rowSpan: g.readings.length }] : []),
            formatTime12h(r.reading_time),
            ...VITAL_FIELDS.map(f => formatReadingValue(f, r[f.key])), r.notes || '—',
          ])) } },
    { title: rt('غازات الدم'), emptyText: rt('لا توجد قراءات غازات دم مسجلة'),
      table: { nowrap: true, align: ['start', 'start', 'start', ...ABG_FIELDS.map(() => 'center'), 'start'],
        headers: [rt('التاريخ'), rt('الوقت'), 'Mode', ...ABG_FIELDS.map(f => f.label), rt('ملاحظات')],
        rows: groupByDate(summary.blood_gas || []).flatMap(g =>
          g.readings.map((r, i) => [
            ...(i === 0 ? [{ text: fmt(g.date), rowSpan: g.readings.length }] : []),
            formatTime12h(r.reading_time), r.mode || '—',
            ...ABG_FIELDS.map(f => r[f.key] || '—'), r.notes || '—',
          ])) } },
    { title: rt('رسم القلب'), emptyText: rt('لا توجد رسومات قلب مسجلة'),
      items: (summary.ecg_records || []).map(r => ({ title: r.findings || rt('رسم قلب'), meta: fmt(r.ecg_date), body: [r.facility, r.ordering_doctor, r.notes].filter(Boolean).join(' · ') })) },
    { title: rt('زيارات الطبيب'), emptyText: rt('لا توجد زيارات طبية مكتملة مسجلة'),
      items: (summary.visits || []).map(v => ({ title: v.doctor?.name || rt('طبيب'), meta: fmt(v.appointment_date), body: [v.doctor?.specialization, v.reason].filter(Boolean).join(' · ') })) },
    { title: rt('سجل الزيارات'), emptyText: rt('لا توجد زيارات مسجلة بعد'),
      items: (summary.visit_log || []).map(r => ({ title: visitLine(r, rt), meta: [fmt(r.visit_date), r.visit_time ? formatTime12h(r.visit_time) : ''].filter(Boolean).join(' · '), body: '' })) },
  ] : []

  // تاريخ الميلاد ومعه السن في مربع واحد (لا مربع عمر منفصل)،
  // وBMI قيمته فقط بلا تصنيف أو ملاحظة في الطباعة والتقرير.
  const dob = patient.date_of_birth || report?.patient?.date_of_birth
  const patientRows = [
    [rt('الاسم'), name],
    [rt('تاريخ الميلاد'), dob
      ? `${formatDob(dob)}${age !== null ? ` (${rt('{count} سنة', { count: age })})` : ''}`
      : '—'],
    [rt('فصيلة الدم'), patient.blood_type || report?.patient?.blood_type || '—'],
    [rt('الهاتف'), patient.phone || report?.patient?.phone || '—'],
    [rt('الطول / الوزن'), rt('{height} سم / {weight} كجم', { height: patient.height || '—', weight: patient.weight || '—' })],
    [rt('مؤشر الكتلة BMI'), (() => { const b = bmiInfo(patient.height, patient.weight, age); return b.bmi === null ? '—' : String(b.bmi) })()],
  ]

  const printDoc = () => printMedicalDocument({
    t: rt, lang: reportLang, title: rt('التقرير الطبي الشامل'),
    patientRows, sections,
    qrBase64, qrLabel: rt('امسح لفتح الملف الطبي الشامل'),
  })

  const saveImage = () => {
    const lines = [rt('التقرير الطبي الشامل — صحتي'), '',
      ...patientRows.map(([k, v]) => `${k}: ${v}`), '']
    sections.forEach(s => {
      lines.push(`— ${s.title}`)
      const rows = s.items?.length
        ? s.items.map(i => `${i.title}${i.meta ? ` (${i.meta})` : ''}${i.body ? ` — ${i.body}` : ''}`)
        : s.table?.rows?.length ? s.table.rows.map(r => r.group ? `【${r.group}】` : r.map(reportCellText).join(' · ')) : [s.emptyText]
      rows.forEach(r => lines.push(`• ${r}`))
      lines.push('')
    })
    if (qrUrl) lines.push(qrUrl)
    const canvas = document.createElement('canvas')
    canvas.width = 1080
    canvas.height = Math.max(720, 230 + lines.length * 44)
    const ctx = canvas.getContext('2d')
    ctx.fillStyle = '#ffffff'; ctx.fillRect(0, 0, canvas.width, canvas.height)
    const grad = ctx.createLinearGradient(0, 0, canvas.width, 0)
    grad.addColorStop(0, '#0f2444'); grad.addColorStop(1, '#2563eb')
    ctx.fillStyle = grad; ctx.fillRect(0, 0, canvas.width, 120)
    ctx.fillStyle = '#ffffff'; ctx.font = 'bold 44px Tahoma, Arial'; ctx.textAlign = reportLang === 'en' ? 'left' : 'right'
    ctx.fillText(rt('صحتي'), reportLang === 'en' ? 48 : canvas.width - 48, 58)
    ctx.font = '24px Tahoma, Arial'; ctx.fillStyle = '#bfdbfe'
    ctx.fillText('sahty-platform.vercel.app', reportLang === 'en' ? 48 : canvas.width - 48, 94)
    const finish = () => {
      ctx.fillStyle = '#111827'; ctx.font = '30px Tahoma, Arial'; ctx.textAlign = reportLang === 'en' ? 'left' : 'right'
      lines.forEach((line, i) => ctx.fillText(String(line).slice(0, 90), reportLang === 'en' ? 48 : canvas.width - 48, 185 + i * 44, canvas.width - 96))
      const fy = canvas.height - 70
      ctx.fillStyle = '#2563eb'; ctx.fillRect(48, fy - 34, canvas.width - 96, 3)
      ctx.fillStyle = '#4b5563'; ctx.font = '24px Tahoma, Arial'; ctx.textAlign = 'center'
      ctx.fillText(`${rt('صحتي')} — sahty-platform.vercel.app · ${rt('هذا التقرير سري وخاص بالمريض')}`, canvas.width / 2, fy + 8)
      const a = document.createElement('a')
      a.href = canvas.toDataURL('image/png')
      a.download = 'sahty-medical-report.png'
      a.click()
    }
    const logo = new Image()
    logo.onload = () => { ctx.drawImage(logo, reportLang === 'en' ? canvas.width - 132 : 48, 18, 84, 84); finish() }
    logo.onerror = finish
    logo.src = '/icons/icon.svg?v=2'
  }

  const share = async () => {
    const text = `${rt('التقرير الطبي الشامل')} — ${name}`
    try {
      if (navigator.share) { await navigator.share({ title: text, text, url: qrUrl || window.location.href }); return }
      await navigator.clipboard.writeText(qrUrl || window.location.href)
      setShareMsg(rt('تم نسخ رابط الملف الطبي'))
    } catch { /* إلغاء المشاركة من المستخدم */ }
  }

  return (
    <Dialog open={open} onOpenChange={onClose}>
      <DialogContent className="max-w-3xl" dir={reportLang === 'en' ? 'ltr' : 'rtl'} lang={reportLang}>
        <DialogHeader>
          <div className="flex items-center gap-3 rounded-2xl p-4 text-white"
            style={{ background: 'linear-gradient(135deg, var(--brand-ink) 0%, var(--brand) 100%)' }}>
            <img src="/icons/icon.svg?v=2" alt="" className="h-12 w-12 rounded-xl bg-white" />
            <div>
              <div className="text-lg font-extrabold leading-tight">{rt('صحتي')}</div>
              <div className="text-xs opacity-80" dir="ltr">sahty-platform.vercel.app</div>
              <DialogTitle className="mt-1 flex items-center gap-2 text-base"><FileDown className="w-5 h-5" /> {rt('التقرير الطبي الشامل')}</DialogTitle>
            </div>
          </div>
        </DialogHeader>
        {loading ? (
          <div className="flex items-center justify-center py-12"><Loader2 className="w-8 h-8 animate-spin text-blue-500" /></div>
        ) : summary ? (
          <div className="space-y-4 py-2 max-h-[65vh] overflow-y-auto">
            <div className="flex flex-wrap items-start justify-between gap-4 rounded-xl p-4" style={{ background: 'var(--surface-2)' }}>
              <div className="grid grid-cols-2 gap-x-6 gap-y-2 text-sm">
                {patientRows.map(([k, v]) => <FieldRow key={k} label={k} value={v} />)}
              </div>
              {qrUrl && qrBase64 ? (
                <div className="text-center">
                  <img src={`data:image/png;base64,${qrBase64}`}
                    alt="QR" className="h-28 w-28 rounded-lg border" style={{ borderColor: 'var(--border)' }} />
                  <p className="mt-1 text-xs" style={{ color: 'var(--text-muted)' }}>{rt('نفس QR بطاقة الطوارئ — يفتح الملف الطبي الشامل للقراءة فقط')}</p>
                </div>
              ) : <p className="text-xs" style={{ color: 'var(--text-muted)' }}>{rt('مشاركة الملف ملغاة من إعداداتك')}</p>}
            </div>
            {sections.map(s => (
              <div key={s.title} className="rounded-xl border p-4" style={{ borderColor: 'var(--border)' }}>
                <h3 className="mb-2 font-bold">{s.title}</h3>
                {s.table?.rows?.length ? (
                  <div className="overflow-x-auto">
                    <table className="w-full min-w-max border-collapse text-sm">
                      <thead>
                        <tr style={{ background: 'var(--surface-2)', color: 'var(--text)' }}>
                          {s.table.headers.map((h, hi) => (
                            <th key={hi} className="whitespace-nowrap px-3 py-2.5 font-semibold"
                              style={{ textAlign: s.table.align?.[hi] || 'start' }}>{h}</th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {s.table.rows.map((row, ri) => row.group ? (
                          <tr key={ri}><td colSpan={s.table.headers.length}
                            className="px-3 py-2.5 text-base font-extrabold"
                            style={{ background: 'var(--surface-2)', color: 'var(--text)', borderTop: '3px solid var(--brand)' }}>
                            {row.group}</td></tr>
                        ) : (
                          <tr key={ri} style={{ borderBottom: '1px solid var(--border)' }}>
                            {row.map((cell, ci) => {
                              const isDate = cell && typeof cell === 'object' && cell.rowSpan
                              return (
                                <td key={ci} rowSpan={isDate ? cell.rowSpan : undefined}
                                  className={`whitespace-nowrap px-3 py-2.5 ${isDate ? 'align-top text-base font-extrabold' : 'font-medium'} ${s.table.align?.[ci] === 'center' ? 'text-center font-mono' : ''}`}
                                  style={isDate ? {
                                    background: 'var(--surface-2)', color: 'var(--text)',
                                    borderTop: '3px solid var(--brand)',
                                  } : { color: 'var(--text)' }}>
                                  {reportCellText(cell)}
                                </td>
                              )
                            })}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : s.items?.length ? (
                  <ul className="space-y-1 text-sm">
                    {s.items.map((i, idx) => (
                      <li key={idx}>
                        {i.title}{i.meta ? ` — ${i.meta}` : ''}{i.body ? ` · ${i.body}` : ''}
                      </li>
                    ))}
                  </ul>
                ) : <p className="text-sm" style={{ color: 'var(--text-muted)' }}>{s.emptyText}</p>}
              </div>
            ))}
            {shareMsg && <p className="text-center text-sm text-green-600">{shareMsg}</p>}
            <footer className="border-t-2 pt-3 text-center text-xs" style={{ borderColor: 'var(--brand)', color: 'var(--text-muted)' }}>
              <span className="inline-flex items-center gap-2 font-extrabold" style={{ color: 'var(--text)' }}>
                <img src="/icons/icon.svg?v=2" alt="" className="h-6 w-6 rounded-md" /> {rt('صحتي')}
              </span>
              <span dir="ltr"> — sahty-platform.vercel.app</span>
              <div className="mt-1">{rt('هذا التقرير سري وخاص بالمريض — لا يُستخدم إلا للأغراض الطبية')}</div>
            </footer>
          </div>
        ) : <p className="py-8 text-center text-sm">{rt('تعذّر تحميل التقرير')}</p>}
        <DialogFooter className="flex-wrap gap-2">
          <Button variant="outline" onClick={onClose}>{rt('إغلاق')}</Button>
          <Button variant="outline" onClick={() => setReportLang(null)}>
            {rt('تغيير لغة التقرير')}
          </Button>
          {summary && <>
            <Button variant="outline" onClick={share}>{rt('إرسال')}</Button>
            <Button variant="outline" onClick={saveImage}>{rt('حفظ كصورة')}</Button>
            <Button variant="outline" onClick={printDoc}>{rt('حفظ PDF')}</Button>
            <Button onClick={printDoc} className="bg-blue-600 hover:bg-blue-700 gap-2">
              <FileDown className="w-4 h-4" /> {rt('طباعة التقرير')}
            </Button>
          </>}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

// ══════════════════════════════════════════════
// غازات الدم (ABG)
// ══════════════════════════════════════════════
function BloodGasTab({ api }) {
  const { t } = useLanguage()
  const [items, setItems]     = useState([])
  const [open, setOpen]       = useState(false)
  const [editing, setEditing] = useState(null)
  const [form, setForm]       = useState({})
  const [loading, setLoading] = useState(false)
  const [lightbox, setLightbox] = useState(null)

  const load = useCallback(() => api.get('/blood-gas').then(d => Array.isArray(d) && setItems(d)), [api])
  useEffect(() => { load() }, [load])

  const openAdd  = () => { setEditing(null); setForm({ reading_date: new Date().toISOString().split('T')[0] }); setOpen(true) }
  const openEdit = (item) => { setEditing(item); setForm({ ...item }); setOpen(true) }
  const save = async () => {
    setLoading(true)
    const res = editing ? await api.put(`/blood-gas/${editing.id}`, form) : await api.post('/blood-gas', form)
    setLoading(false)
    if (res.id) { load(); setOpen(false) }
  }
  const remove = (id) => optimisticDelete({ items, setItems, id, t,
    confirmText: 'حذف هذه القراءة؟', successText: 'تم حذف السجل بنجاح',
    failureText: 'تعذر حذف السجل — لم يُحذف شيء، حاول مرة أخرى',
    request: () => api.del(`/blood-gas/${id}`) })

  return (
    <>
      {lightbox && (
        <div className="fixed inset-0 bg-black/80 z-50 flex items-center justify-center p-4" onClick={() => setLightbox(null)}>
          <img src={lightbox} alt={t('صورة مرفقة')} className="max-w-full max-h-full rounded-xl object-contain" />
        </div>
      )}

      <div className="flex justify-end mb-4">
        <Button onClick={openAdd} className="gap-2 bg-blue-600 hover:bg-blue-700"><Plus className="w-4 h-4" /> {t('إضافة قراءة')}</Button>
      </div>

      {/* معلومات المجالات الطبيعية */}
      <div className="flex flex-wrap gap-2 mb-4 p-3 bg-blue-50 rounded-xl border border-blue-100">
        {ABG_FIELDS.map(f => (
          <div key={f.key} className="bg-white rounded-lg px-2.5 py-1.5 border border-blue-100 text-center">
            <p className="text-xs font-bold text-blue-800">{f.label}</p>
            <p className="text-xs text-gray-500">{f.normal}</p>
          </div>
        ))}
      </div>

      {items.length === 0 ? (
        <div className="text-center py-16 text-gray-400">
          <Activity className="w-12 h-12 mx-auto mb-3 opacity-30" />
          <p>{t('لا توجد قراءات غازات دم بعد')}</p>
        </div>
      ) : (
        <BloodGasTable items={items} t={t} renderActions={r => (
          <span className="flex items-center justify-center gap-1.5">
            {r.attachment_data && (
              <button onClick={() => setLightbox(r.attachment_data)} aria-label={t('عرض الصورة')} title={t('عرض الصورة')}
                className="text-blue-500 hover:text-blue-700">
                <ZoomIn className="w-4 h-4" />
              </button>
            )}
            <EditDeleteButtons compact onEdit={() => openEdit(r)} onDelete={() => remove(r.id)} />
          </span>
        )} />
      )}

      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-2xl">
          <DialogHeader><DialogTitle>{editing ? t('تعديل قراءة غازات الدم') : t('إضافة قراءة غازات الدم')}</DialogTitle></DialogHeader>
          <div className="grid grid-cols-2 gap-4 py-2">
            <div>
              <label className="text-xs text-gray-500 mb-1 block">{t('التاريخ')}</label>
              <Input type="date" value={form.reading_date || ''} onChange={e => setForm({...form, reading_date: e.target.value})} />
            </div>
            <div>
              <label className="text-xs text-gray-500 mb-1 block">{t('الوقت')}</label>
              <Input type="time" value={form.reading_time || ''} onChange={e => setForm({...form, reading_time: e.target.value})} />
            </div>
            <div className="col-span-2">
              <label className="text-xs text-gray-500 mb-1 block">{t('وضع التنفس (Mode)')}</label>
              <Select value={form.mode || ''} onValueChange={v => setForm({...form, mode: v})}>
                <SelectTrigger><SelectValue placeholder={t('اختر وضع التنفس')} /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="Room Air">{t('Room Air (هواء الغرفة)')}</SelectItem>
                  <SelectItem value="O2 Mask">{t('O2 Mask (قناع أكسجين)')}</SelectItem>
                  <SelectItem value="Nasal Cannula">{t('Nasal Cannula (خرطوم أنفي)')}</SelectItem>
                  <SelectItem value="Ventilator">{t('Ventilator (جهاز تنفس)')}</SelectItem>
                  <SelectItem value="CPAP">CPAP</SelectItem>
                  <SelectItem value="BiPAP">BiPAP</SelectItem>
                </SelectContent>
              </Select>
            </div>
            {ABG_FIELDS.map(f => (
              <div key={f.key}>
                <label className="text-xs text-gray-500 mb-1 block">{f.label} <span className="text-gray-400">({f.normal})</span></label>
                <Input placeholder={f.label} value={form[f.key] || ''} onChange={e => setForm({...form, [f.key]: e.target.value})} />
              </div>
            ))}
            <div className="col-span-2">
              <Input placeholder={t('ملاحظات')} value={form.notes || ''} onChange={e => setForm({...form, notes: e.target.value})} />
            </div>
            <ImageUpload label={t('📊 صورة مرفقة (اختياري)')} value={form.attachment_data || null} onChange={v => setForm({...form, attachment_data: v})} />
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setOpen(false)}>{t('إلغاء')}</Button>
            <Button onClick={save} disabled={loading} className="bg-blue-600 hover:bg-blue-700">{loading ? <Loader2 className="w-4 h-4 animate-spin" /> : t('حفظ')}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  )
}

// ══════════════════════════════════════════════
// رسم القلب (ECG)
// ══════════════════════════════════════════════
function ECGTab({ api }) {
  const { t } = useLanguage()
  const [items, setItems]     = useState([])
  const [open, setOpen]       = useState(false)
  const [editing, setEditing] = useState(null)
  const [form, setForm]       = useState({})
  const [loading, setLoading] = useState(false)
  const [lightbox, setLightbox] = useState(null)

  const load = useCallback(() => api.get('/ecg').then(d => Array.isArray(d) && setItems(d)), [api])
  useEffect(() => { load() }, [load])

  const openAdd  = () => { setEditing(null); setForm({ ecg_date: new Date().toISOString().split('T')[0] }); setOpen(true) }
  const openEdit = (item) => { setEditing(item); setForm({...item}); setOpen(true) }
  const save = async () => {
    setLoading(true)
    const res = editing ? await api.put(`/ecg/${editing.id}`, form) : await api.post('/ecg', form)
    setLoading(false)
    if (res.id) { load(); setOpen(false) }
  }
  const remove = (id) => optimisticDelete({ items, setItems, id, t,
    confirmText: 'حذف هذا السجل؟', successText: 'تم حذف السجل بنجاح',
    failureText: 'تعذر حذف السجل — لم يُحذف شيء، حاول مرة أخرى',
    request: () => api.del(`/ecg/${id}`) })

  return (
    <>
      {lightbox && (
        <div className="fixed inset-0 bg-black/80 z-50 flex items-center justify-center p-4" onClick={() => setLightbox(null)}>
          <img src={lightbox} alt={t('رسم القلب')} className="max-w-full max-h-full rounded-xl object-contain" />
        </div>
      )}
      <div className="flex justify-end mb-4">
        <Button onClick={openAdd} className="gap-2 bg-blue-600 hover:bg-blue-700"><Plus className="w-4 h-4" /> {t('إضافة رسم قلب')}</Button>
      </div>

      {items.length === 0 ? (
        <div className="text-center py-16 text-gray-400">
          <Zap className="w-12 h-12 mx-auto mb-3 opacity-30" />
          <p>{t('لا توجد رسومات قلب مسجلة بعد')}</p>
        </div>
      ) : (
        <div className="grid gap-4">
          {items.map(r => (
            <Card key={r.id} className="border-r-4 border-r-red-400">
              <CardContent className="p-5">
                <div className="flex items-start justify-between gap-4">
                  <div className="flex gap-4 flex-1 min-w-0">
                    {r.attachment_data ? (
                      <button onClick={() => setLightbox(r.attachment_data)} className="shrink-0 group relative">
                        <img src={r.attachment_data} alt="ECG" className="w-24 h-16 object-cover rounded-lg border border-gray-200 group-hover:opacity-80 transition-opacity" />
                        <div className="absolute inset-0 flex items-center justify-center opacity-0 group-hover:opacity-100 bg-black/30 rounded-lg transition-opacity">
                          <ZoomIn className="w-5 h-5 text-white" />
                        </div>
                      </button>
                    ) : (
                      <div className="w-24 h-16 bg-gray-100 rounded-lg flex items-center justify-center shrink-0">
                        <Zap className="w-6 h-6 text-gray-300" />
                      </div>
                    )}
                    <div className="flex-1 grid grid-cols-2 md:grid-cols-3 gap-3">
                      <FieldRow label={t('التاريخ')} value={r.ecg_date} />
                      {r.facility && <FieldRow label={t('المركز')} value={r.facility} />}
                      {r.ordering_doctor && <FieldRow label={t('الطبيب')} value={r.ordering_doctor} />}
                      {r.findings && <div className="col-span-full"><FieldRow label={t('النتائج')} value={r.findings} /></div>}
                    </div>
                  </div>
                  <div className="flex gap-2 shrink-0">
                    <EditDeleteButtons compact itemName={r.name || r.allergen || r.test_name || r.vaccine_name || r.scan_type || ''} onEdit={() => openEdit(r)} onDelete={() => remove(r.id)} />
                  </div>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-lg">
          <DialogHeader><DialogTitle>{editing ? t('تعديل رسم قلب (ECG)') : t('إضافة رسم قلب (ECG)')}</DialogTitle></DialogHeader>
          <div className="grid grid-cols-2 gap-4 py-2">
            <div className="col-span-2">
              <label className="text-xs text-gray-500 mb-1 block">{t('تاريخ رسم القلب')}</label>
              <Input type="date" value={form.ecg_date || ''} onChange={e => setForm({...form, ecg_date: e.target.value})} />
            </div>
            <Input placeholder={t('المركز / المستشفى')} value={form.facility || ''} onChange={e => setForm({...form, facility: e.target.value})} />
            <Input placeholder={t('الطبيب المعالج')} value={form.ordering_doctor || ''} onChange={e => setForm({...form, ordering_doctor: e.target.value})} />
            <div className="col-span-2">
              <label className="text-xs text-gray-500 mb-1 block">{t('النتائج / الملاحظات')}</label>
              <textarea value={form.findings || ''} onChange={e => setForm({...form, findings: e.target.value})} rows={3} className="w-full border border-gray-200 rounded-xl px-3 py-2 text-sm resize-none focus:outline-none focus:ring-2 focus:ring-blue-400" placeholder={t('وصف موجات رسم القلب، أي ملاحظات...')} />
            </div>
            <ImageUpload label={t('📈 صورة رسم القلب *')} value={form.attachment_data || null} onChange={v => setForm({...form, attachment_data: v})} />
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setOpen(false)}>{t('إلغاء')}</Button>
            <Button onClick={save} disabled={loading} className="bg-blue-600 hover:bg-blue-700">{loading ? <Loader2 className="w-4 h-4 animate-spin" /> : t('حفظ')}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  )
}

// ══════════════════════════════════════════════
// الصفحة الرئيسية
// ══════════════════════════════════════════════
// تبويبات الملف الطبي نفسها للمريض ولفرد الأسرة: نفس الفتح والعرض
// والإدخال بالضبط، والفرق فقط في قاعدة الـAPI (ملفي أو ملف الفرد).
export function MedicalRecordTabs({ api, vitalSignsEndpoint, visitLogEndpoint, showDocuments = false }) {
  const { t } = useLanguage()
  const tabs = [
    { id: 'diseases',    label: t('الأمراض'),       icon: <Activity className="w-4 h-4" />,      component: <DiseasesTab api={api} /> },
    { id: 'surgeries',   label: t('العمليات'),       icon: <Stethoscope className="w-4 h-4" />,   component: <SurgeriesTab api={api} /> },
    { id: 'allergies',   label: t('الحساسية'),       icon: <AlertTriangle className="w-4 h-4" />, component: <AllergiesTab api={api} /> },
    { id: 'medications', label: t('الأدوية'),        icon: <Pill className="w-4 h-4" />,          component: <MedicationsTab api={api} /> },
    { id: 'vaccinations',label: t('التطعيمات'),      icon: <Syringe className="w-4 h-4" />,       component: <VaccinationsTab api={api} /> },
    { id: 'lab_tests',   label: t('التحاليل'),       icon: <FlaskConical className="w-4 h-4" />,  component: <LabTestsTab api={api} /> },
    { id: 'vital_signs', label: t('العلامات الحيوية'), icon: <Heart className="w-4 h-4" />, component: <VitalSignsSection endpoint={vitalSignsEndpoint} /> },
    { id: 'blood_gas',   label: t('غازات الدم'),     icon: <Activity className="w-4 h-4" />,      component: <BloodGasTab api={api} /> },
    { id: 'ecg',         label: t('رسم القلب'),      icon: <Zap className="w-4 h-4" />,           component: <ECGTab api={api} /> },
    { id: 'radiology',   label: t('الأشعة'),         icon: <RadioTower className="w-4 h-4" />,    component: <RadiologyTab api={api} /> },
    { id: 'history',     label: t('التاريخ المرضي'), icon: <History className="w-4 h-4" />,       component: <MedicalHistoryTab api={api} /> },
    { id: 'visit_log',   label: t('سجل الزيارات'),  icon: <CalendarDays className="w-4 h-4" />,  component: <VisitLogSection endpoint={visitLogEndpoint} /> },
    ...(showDocuments ? [{ id: 'documents', label: t('المستندات الطبية'), icon: <FileText className="w-4 h-4" />, component: <MedicalDocumentsSection /> }] : []),
  ]

  return (
        <Tabs defaultValue="diseases">
          <TabsList className="flex flex-wrap h-auto gap-1 bg-white border rounded-xl p-2 mb-6 shadow-sm">
            {tabs.map(tab => (
              <TabsTrigger
                key={tab.id}
                value={tab.id}
                className="flex items-center gap-1.5 rounded-lg px-3 py-2 text-sm data-[state=active]:bg-blue-600 data-[state=active]:text-white"
              >
                {tab.icon} {tab.label}
              </TabsTrigger>
            ))}
          </TabsList>

          {tabs.map(tab => (
            <TabsContent key={tab.id} value={tab.id}>
              <Card className="shadow-sm">
                <CardHeader className="border-b pb-4">
                  <div className="flex items-center gap-2">
                    <span className="text-blue-600">{tab.icon}</span>
                    <CardTitle className="text-lg">{tab.label}</CardTitle>
                  </div>
                </CardHeader>
                <CardContent className="pt-6">
                  {tab.component}
                </CardContent>
              </Card>
            </TabsContent>
          ))}
        </Tabs>
  )
}

export default function MedicalRecordPage() {
  const { token } = useAuth()
  const { t } = useLanguage()
  const [searchParams] = useSearchParams()
  const [reportOpen, setReportOpen] = useState(searchParams.get('report') === '1')
  const api = useApi(token)

  return (
    <div className="min-h-screen bg-gray-50 py-8">
      <div className="max-w-6xl mx-auto px-4">
        {/* رأس الصفحة */}
        <div className="flex items-center justify-between gap-4 mb-6">
          <div className="flex items-center gap-4">
            <div className="w-14 h-14 bg-gradient-to-br from-blue-500 to-blue-700 rounded-2xl flex items-center justify-center shadow-lg">
              <ClipboardList className="w-7 h-7 text-white" />
            </div>
            <div>
              <h1 className="text-2xl font-bold text-gray-900">{t('الملف الطبي الإلكتروني')}</h1>
              <p className="text-gray-500 text-sm mt-0.5">{t('سجلك الصحي الشامل في مكان واحد')}</p>
            </div>
          </div>
          <Button
            onClick={() => setReportOpen(true)}
            variant="outline"
            className="gap-2 border-blue-200 text-blue-700 hover:bg-blue-50"
          >
            <FileDown className="w-4 h-4" /> {t('تقرير طبي شامل')}
          </Button>
        </div>

        {/* المقاييس الحيوية */}
        <PatientVitalsCard api={api} />
        <MedicalReportModal api={api} open={reportOpen} onClose={() => setReportOpen(false)} />

        {/* التبويبات */}
        <MedicalRecordTabs api={api}
          vitalSignsEndpoint="/api/medical-record/vital-signs"
          visitLogEndpoint="/api/medical-record/visit-log" showDocuments />
      </div>
    </div>
  )
}
