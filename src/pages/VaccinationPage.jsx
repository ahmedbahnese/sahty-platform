import { useState, useEffect, useCallback } from 'react'
import { useLanguage } from '../contexts/LanguageContext'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Syringe, Plus, CheckCircle, Clock, AlertTriangle, Calendar,
  ChevronDown, ChevronUp, Users, User, X, Bell
} from 'lucide-react'

const API = (p) => `/api/vaccinations${p}`
const authHdr = () => ({
  'Content-Type': 'application/json',
  Authorization: `Bearer ${localStorage.getItem('token')}`
})

const STATUS_LABEL = { taken: 'مُؤخذ', recommended: 'موصى به', upcoming: 'قادم', overdue: 'متأخر' }
const STATUS_COLOR = {
  taken: 'bg-green-100 text-green-700 border-green-200',
  recommended: 'bg-blue-50 text-blue-700 border-blue-200',
  upcoming: 'bg-amber-50 text-amber-700 border-amber-200',
  overdue: 'bg-red-100 text-red-700 border-red-200',
}

function Badge({ status }) {
  const { t } = useLanguage()
  return (
    <span className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-medium border ${STATUS_COLOR[status] || 'bg-gray-100 text-gray-600'}`}>
      {status === 'taken' && <CheckCircle className="w-3 h-3" />}
      {status === 'overdue' && <AlertTriangle className="w-3 h-3" />}
      {status === 'upcoming' && <Clock className="w-3 h-3" />}
      {t(STATUS_LABEL[status] || status)}
    </span>
  )
}

// ── Vaccine keywords for categorisation ──────────────────────────────────────
const CHILD_VACCINE_KEYWORDS = [
  'bcg', 'السل', 'hepatitis b', 'هيبات', 'التهاب الكبد ب', 'dtp', 'dtap', 'الكزاز الدفتيريا', 'السعال الديكي',
  'polio', 'شلل الأطفال', 'ipv', 'opv', 'hib', 'المستدمية', 'pcv', 'العقدية', 'الرئوية',
  'mmr', 'الحصبة', 'النكاف', 'الحصبة الألمانية', 'varicella', 'الجديري', 'rotavirus', 'العجلي',
  'روتا', 'hepatitis a', 'التهاب الكبد أ', 'meningococcal b', 'السحائي b', 'hpv', 'بابيلوما'
]
const MANDATORY_KEYWORDS = [
  'bcg', 'السل', 'hepatitis b', 'hep b', 'التهاب الكبد ب', 'dtp', 'dtap', 'الكزاز',
  'polio', 'شلل الأطفال', 'hib', 'pcv', 'mmr', 'الحصبة', 'السحائي', 'meningococcal',
  'روتا', 'rotavirus', 'العجلي', 'الجديري', 'varicella'
]

function isChildVaccine(item) {
  const text = `${item.vaccine_name} ${item.disease_prevented || ''} ${item.recommended_ages || ''}`.toLowerCase()
  return CHILD_VACCINE_KEYWORDS.some(k => text.includes(k))
}
function isMandatory(item) {
  const text = `${item.vaccine_name} ${item.disease_prevented || ''}`.toLowerCase()
  return MANDATORY_KEYWORDS.some(k => text.includes(k))
}

// ── ScheduleTab component ─────────────────────────────────────────────────────
function ScheduleTab({ schedule, sources, expandSchedule, setExpandSchedule, onRegister, onRegisterMany }) {
  const { t } = useLanguage()
  const [scheduleFor, setScheduleFor] = useState(() => new URLSearchParams(window.location.search).get('schedule') === 'child' ? 'child' : 'adult') // 'adult' | 'child'
  const [selectedNames, setSelectedNames] = useState(() => new Set())

  const filtered = schedule.filter(item =>
    item.audience ? item.audience === scheduleFor
      : scheduleFor === 'child' ? isChildVaccine(item) : !isChildVaccine(item)
  )
  const mandatory = filtered.filter(item => item.category ? item.category === 'mandatory' : isMandatory(item))
  const additional = filtered.filter(item => item.category ? item.category !== 'mandatory' : !isMandatory(item))
  const source = sources?.[scheduleFor]
  // تحديد فردي أو الكل من غير المُؤخذ، ثم تسجيل المحدد بتاريخ واحد.
  const selectable = filtered.filter(item => item.status !== 'taken')
  const selectedItems = selectable.filter(item => selectedNames.has(item.vaccine_name))
  const allSelected = selectable.length > 0
    && selectedItems.length === selectable.length
  const toggleSelected = (name, checked) => setSelectedNames(prev => {
    const next = new Set(prev)
    if (checked) next.add(name); else next.delete(name)
    return next
  })

  const VaccineRow = ({ item }) => (
    <div className="flex items-center justify-between gap-3 bg-white border border-gray-100 rounded-xl px-4 py-3">
      {item.status !== 'taken' && (
        <input type="checkbox" data-select-vaccine={item.vaccine_name}
          aria-label={t('تحديد تطعيم {name}', { name: item.vaccine_name })}
          checked={selectedNames.has(item.vaccine_name)}
          onChange={e => toggleSelected(item.vaccine_name, e.target.checked)}
          className="h-5 w-5 shrink-0 rounded text-blue-600" />
      )}
      <div className="flex-1">
        <p className="font-medium text-gray-900 text-sm">{item.vaccine_name}</p>
        {item.disease_prevented && <p className="text-xs text-gray-500">{item.disease_prevented}</p>}
        {item.recommended_ages && <p className="text-xs text-gray-400 mt-0.5">{item.recommended_ages}</p>}
        {item.notes && <p className="text-xs text-gray-400 mt-0.5">{item.notes}</p>}
      </div>
      <div className="flex items-center gap-2 shrink-0">
        <Badge status={item.status} />
        {item.status !== 'taken' && (
          <button
            data-register-vaccine
            onClick={() => onRegister(item)}
            className="text-xs text-blue-600 hover:underline border border-blue-200 px-2 py-1 rounded-lg"
          >
            {t('سجّل')}
          </button>
        )}
      </div>
    </div>
  )

  return (
    <div className="space-y-4">
      {/* Toggle: adult/child */}
      <div className="flex rounded-xl overflow-hidden border border-gray-200 w-fit">
        {[{ id: 'adult', label: '🧑 البالغون' }, { id: 'child', label: '👶 الأطفال' }].map(opt => (
          <button
            key={opt.id}
            onClick={() => setScheduleFor(opt.id)}
            className={`px-5 py-2 text-sm font-medium transition-colors ${scheduleFor === opt.id ? 'bg-blue-600 text-white' : 'bg-white text-gray-600 hover:bg-gray-50'}`}
          >
            {t(opt.label)}
          </button>
        ))}
      </div>

      <p className="text-xs" style={{ color: 'var(--text-muted)' }}>
        {t('{schedule} — انقر «سجّل» لإضافة أي لقاح مُؤخذ.', { schedule: t(scheduleFor === 'adult' ? 'الجدول الموصى به للبالغين (18 سنة فأكثر)' : 'الجدول الموصى به للأطفال (0-18 سنة)') })}
      </p>
      <p className="rounded-2xl border px-4 py-3 text-xs leading-6"
        style={{ background: 'var(--surface-2)', borderColor: 'var(--border)', color: 'var(--text-muted)' }}>
        {t('الإجباري للأطفال في مصر: الأساسي من الولادة حتى 18 شهرًا وتطعيمات المدارس (سحائي وثنائي) وفق وزارة الصحة، والاختياري بتوصية طبيب الأطفال. للبالغين لا إجباري عام في مصر عدا فئات كالحوامل ومتطلبات سفر أو عمل، وباقي الجدول توصيات CDC مع مراجعة الطبيب حسب الحالة.')}
        {source?.url && (
          <> {t('مصدر الجدول')}: <a href={source.url} target="_blank" rel="noreferrer" className="font-bold underline" style={{ color: 'var(--brand)' }}>{source.name}</a></>
        )}
      </p>

      {selectable.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 rounded-xl border border-blue-100 bg-blue-50 p-3">
          <label className="flex min-h-11 cursor-pointer items-center gap-2 text-sm font-bold text-blue-900">
            <input type="checkbox" data-select-all-vaccines
              checked={allSelected}
              onChange={e => {
                setSelectedNames(e.target.checked
                  ? new Set(selectable.map(i => i.vaccine_name)) : new Set())
                if (e.target.checked) setExpandSchedule(true)
              }}
              className="h-5 w-5 rounded text-blue-600" />
            {t('تحديد الكل')}
          </label>
          <span className="text-sm text-blue-800">
            {t('المحدد: {count}', { count: selectedItems.length })}
          </span>
          <div className="flex-1" />
          {selectedItems.length > 0 && (
            <Button size="sm" variant="outline"
              onClick={() => setSelectedNames(new Set())}>
              {t('إلغاء التحديد')}
            </Button>
          )}
          <Button size="sm" data-register-selected-vaccines
            disabled={!selectedItems.length}
            onClick={() => onRegisterMany?.(selectedItems)}
            className="bg-blue-600 hover:bg-blue-700">
            {t('تسجيل المحدد ({count})', { count: selectedItems.length })}
          </Button>
        </div>
      )}

      {/* Mandatory section */}
      {mandatory.length > 0 && (
        <div className="space-y-2">
          <div className="flex items-center gap-2">
            <span className="w-2 h-2 rounded-full bg-red-500 inline-block" />
            <p className="text-xs font-semibold text-red-700 uppercase tracking-wide">{t('تطعيمات إجبارية ({count})', { count: mandatory.length })}</p>
          </div>
          {mandatory.map((item, i) => <VaccineRow key={i} item={item} />)}
        </div>
      )}

      {/* Additional section */}
      {additional.length > 0 && (
        <div className="space-y-2">
          <div className="flex items-center gap-2">
            <span className="w-2 h-2 rounded-full bg-blue-400 inline-block" />
            <p className="text-xs font-semibold text-blue-700 uppercase tracking-wide">{t('تطعيمات اختيارية ({count})', { count: additional.length })}</p>
          </div>
          <div className={`space-y-2 ${!expandSchedule && additional.length > 4 ? 'max-h-64 overflow-hidden relative' : ''}`}>
            {additional.map((item, i) => <VaccineRow key={i} item={item} />)}
            {!expandSchedule && additional.length > 4 && (
              <div className="absolute bottom-0 left-0 right-0 h-12 bg-gradient-to-t from-white to-transparent" />
            )}
          </div>
          {additional.length > 4 && (
            <button onClick={() => setExpandSchedule(e => !e)} className="flex items-center gap-1 text-sm text-blue-600 hover:underline mx-auto">
              {expandSchedule ? <><ChevronUp className="w-4 h-4" />{t('عرض أقل')}</> : <><ChevronDown className="w-4 h-4" />{t('عرض الكل ({count} لقاح)', { count: additional.length })}</>}
            </button>
          )}
        </div>
      )}

      {filtered.length === 0 && (
        <div className="text-center py-10 text-gray-400 text-sm">
          <Syringe className="w-10 h-10 mx-auto mb-2 opacity-30" />
          <p>{t('لا توجد لقاحات مطابقة لهذه الفئة')}</p>
          <button onClick={() => setScheduleFor(scheduleFor === 'adult' ? 'child' : 'adult')}
            className="mt-3 rounded-xl px-4 py-2 text-sm font-bold text-white" style={{ background: 'var(--brand)' }}>
            {t(scheduleFor === 'adult' ? '👶 الأطفال' : '🧑 البالغون')}
          </button>
        </div>
      )}
    </div>
  )
}

// ── AddVaccinationModal ────────────────────────────────────────────────────────
function AddVaccinationModal({ onClose, onSave, prefill = {}, scheduleList = [] }) {
  const { t } = useLanguage()
  const [form, setForm] = useState({
    vaccine_name: prefill.vaccine_name || '',
    disease_prevented: prefill.disease_prevented || '',
    dose_number: 1,
    total_doses: '',
    date_given: '',
    next_due_date: '',
    provider: '',
    batch_number: '',
    administration_site: '',
    reaction: '',
    notes: '',
  })
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [suggestions, setSuggestions] = useState([])

  // Autocomplete from schedule
  const handleVaccineNameChange = (val) => {
    setForm(f => ({ ...f, vaccine_name: val }))
    if (val.length >= 2) {
      const filtered = scheduleList.filter(s =>
        s.vaccine_name.toLowerCase().includes(val.toLowerCase()) ||
        (s.disease_prevented || '').toLowerCase().includes(val.toLowerCase())
      )
      setSuggestions(filtered.slice(0, 6))
    } else {
      setSuggestions([])
    }
  }

  const selectSuggestion = (item) => {
    setForm(f => ({ ...f, vaccine_name: item.vaccine_name, disease_prevented: item.disease_prevented || f.disease_prevented }))
    setSuggestions([])
  }

  const save = async () => {
    if (!form.vaccine_name.trim()) { setError(t('اكتب اسم اللقاح أولًا')); return }
    setSaving(true); setError('')
    try {
      const payload = { ...form,
        vaccine_name: form.vaccine_name.trim(),
        dose_number: parseInt(form.dose_number) || 1,
        total_doses: form.total_doses === '' ? null : (parseInt(form.total_doses) || null) }
      const res = await fetch(API(''), {
        method: 'POST',
        headers: authHdr(),
        body: JSON.stringify(payload),
      })
      const data = await res.json().catch(() => null)
      if (res.ok && data?.success) { onSave(data.vaccination); onClose() }
      else setError(t(data?.error || 'تعذر تسجيل التطعيم، حاول مرة أخرى'))
    } catch {
      setError(t('تعذر الاتصال بالخادم، لم يُسجَّل التطعيم — حاول مرة أخرى'))
    } finally { setSaving(false) }
  }

  return (
    <div className="fixed inset-0 bg-black/50 z-50 flex items-center justify-center p-4" onClick={onClose}>
      <div className="bg-white rounded-2xl shadow-2xl w-full max-w-lg max-h-[90vh] overflow-y-auto" onClick={e => e.stopPropagation()}>
        <div className="flex items-center justify-between p-5 border-b">
          <h3 className="text-lg font-bold text-gray-900 flex items-center gap-2">
            <Syringe className="w-5 h-5 text-blue-600" /> {t('تسجيل تطعيم')}
          </h3>
          <button onClick={onClose} className="text-gray-400 hover:text-gray-600"><X className="w-5 h-5" /></button>
        </div>
        <div className="p-5 space-y-4">
          <div className="relative">
            <Label>{t('اسم اللقاح *')}</Label>
            <Input
              value={form.vaccine_name}
              onChange={e => handleVaccineNameChange(e.target.value)}
              placeholder={t('ابدأ بالكتابة للاقتراحات من الجدول...')}
              className="mt-1"
              autoComplete="off"
            />
            {suggestions.length > 0 && (
              <div className="absolute z-10 mt-1 w-full bg-white border border-gray-200 rounded-xl shadow-lg overflow-hidden">
                {suggestions.map((s, i) => (
                  <button key={i} type="button" onClick={() => selectSuggestion(s)}
                    className="w-full text-right px-4 py-2.5 text-sm hover:bg-blue-50 hover:text-blue-700 border-b border-gray-50 last:border-0 transition-colors">
                    <span className="font-medium">{s.vaccine_name}</span>
                    {s.disease_prevented && <span className="text-gray-400 text-xs mr-2">— {s.disease_prevented}</span>}
                  </button>
                ))}
              </div>
            )}
          </div>
          <div>
            <Label>{t('المرض الذي يقي منه')}</Label>
            <Input value={form.disease_prevented} onChange={e => setForm(f => ({ ...f, disease_prevented: e.target.value }))} className="mt-1" />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <Label>{t('رقم الجرعة')}</Label>
              <Input type="number" min="1" value={form.dose_number} onChange={e => setForm(f => ({ ...f, dose_number: parseInt(e.target.value) || 1 }))} className="mt-1" />
            </div>
            <div>
              <Label>{t('إجمالي الجرعات')}</Label>
              <Input type="number" min="1" value={form.total_doses} onChange={e => setForm(f => ({ ...f, total_doses: e.target.value }))} className="mt-1" placeholder={t('اختياري')} />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <Label>{t('تاريخ التطعيم')}</Label>
              <Input type="date" value={form.date_given} onChange={e => setForm(f => ({ ...f, date_given: e.target.value }))} className="mt-1" />
            </div>
            <div>
              <Label>{t('موعد الجرعة التالية')}</Label>
              <Input type="date" value={form.next_due_date} onChange={e => setForm(f => ({ ...f, next_due_date: e.target.value }))} className="mt-1" />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <Label>{t('الجهة المقدِّمة')}</Label>
              <Input value={form.provider} onChange={e => setForm(f => ({ ...f, provider: e.target.value }))} className="mt-1" placeholder={t('مثال: مستشفى...')} />
            </div>
            <div>
              <Label>{t('موقع الحقن')}</Label>
              <select value={form.administration_site} onChange={e => setForm(f => ({ ...f, administration_site: e.target.value }))} className="mt-1 w-full border rounded-md px-3 py-2 text-sm">
                <option value="">{t('اختر...')}</option>
                <option value="ذراع يمين">{t('ذراع يمين')}</option>
                <option value="ذراع يسار">{t('ذراع يسار')}</option>
                <option value="فخذ يمين">{t('فخذ يمين')}</option>
                <option value="فخذ يسار">{t('فخذ يسار')}</option>
                <option value="عضلي">{t('عضلي')}</option>
                <option value="تحت الجلد">{t('تحت الجلد')}</option>
                <option value="فموي">{t('فموي')}</option>
              </select>
            </div>
          </div>
          <div>
            <Label>{t('رقم التشغيلة (Batch)')}</Label>
            <Input value={form.batch_number} onChange={e => setForm(f => ({ ...f, batch_number: e.target.value }))} className="mt-1" placeholder={t('اختياري')} />
          </div>
          <div>
            <Label>{t('تفاعل ما بعد التطعيم')}</Label>
            <Input value={form.reaction} onChange={e => setForm(f => ({ ...f, reaction: e.target.value }))} className="mt-1" placeholder={t('لا يوجد / ألم موضعي / ارتفاع حرارة...')} />
          </div>
          <div>
            <Label>{t('ملاحظات')}</Label>
            <textarea value={form.notes} onChange={e => setForm(f => ({ ...f, notes: e.target.value }))} rows={2} className="mt-1 w-full border rounded-md px-3 py-2 text-sm resize-none" />
          </div>
        </div>
        {error && <p role="alert" className="mx-5 mb-1 rounded-xl border border-red-200 bg-red-50 px-4 py-2.5 text-sm font-bold text-red-700">{error}</p>}
        <div className="flex justify-end gap-3 p-5 border-t">
          <Button variant="outline" onClick={onClose}>{t('إلغاء')}</Button>
          <Button onClick={save} disabled={saving || !form.vaccine_name.trim()} className="bg-blue-600 hover:bg-blue-700">
            {saving ? t('جاري الحفظ...') : t('حفظ التطعيم')}
          </Button>
        </div>
      </div>
    </div>
  )
}

// موافقة قبل التسجيل: اختيار من الجدول ← «تسجيل» ← موافقة ← مسجل.
// vaccines: قائمة محددة تُسجل كلها بتاريخ واحد بعد الموافقة.
function ConfirmRegisterModal({ vaccine, vaccines = null, date, setDate, error, saving, onCancel, onConfirm }) {
  const { t } = useLanguage()
  if (!vaccine && !vaccines?.length) return null
  const many = vaccines?.length > 0
  return (
    <div className="fixed inset-0 bg-black/50 z-50 flex items-center justify-center p-4" onClick={saving ? undefined : onCancel}>
      <div role="dialog" aria-modal="true" aria-label={t(many ? 'موافقة على تسجيل التطعيمات المحددة' : 'موافقة على تسجيل التطعيم')}
        className="bg-white rounded-2xl shadow-2xl w-full max-w-md" onClick={e => e.stopPropagation()}>
        <div className="flex items-center justify-between p-5 border-b">
          <h3 className="font-bold text-gray-900 flex items-center gap-2">
            <Syringe className="w-5 h-5 text-blue-600" /> {t(many ? 'موافقة على تسجيل التطعيمات المحددة' : 'موافقة على تسجيل التطعيم')}
          </h3>
          <button onClick={onCancel} disabled={saving}><X className="w-5 h-5 text-gray-400" /></button>
        </div>
        <div className="p-5 space-y-3">
          {many ? (
            <>
              <p className="text-sm text-gray-700">
                {t('هل توافق على تسجيل {count} تطعيم بالتاريخ نفسه؟',
                  { count: vaccines.length })}
              </p>
              <ul className="max-h-48 space-y-1 overflow-y-auto rounded-xl bg-gray-50 p-3 text-sm">
                {vaccines.map(v => <li key={v.vaccine_name}>• {v.vaccine_name}</li>)}
              </ul>
            </>
          ) : (
            <>
              <p className="text-sm text-gray-700">{t('هل توافق على تسجيل تطعيم «{name}»؟', { name: vaccine.vaccine_name })}</p>
              {vaccine.disease_prevented && <p className="text-xs text-gray-500">{vaccine.disease_prevented}</p>}
            </>
          )}
          <div>
            <Label>{t(many ? 'تاريخ التطعيم للكل' : 'تاريخ التطعيم')}</Label>
            <Input type="date" value={date} onChange={e => setDate(e.target.value)} className="mt-1" />
          </div>
          {error && <p role="alert" className="rounded-xl border border-red-200 bg-red-50 px-4 py-2.5 text-sm font-bold text-red-700">{error}</p>}
        </div>
        <div className="flex justify-end gap-3 p-5 border-t">
          <Button variant="outline" disabled={saving} onClick={onCancel}>{t('إلغاء')}</Button>
          <Button data-confirm-register data-confirm-register-selected={many || undefined} disabled={saving} onClick={onConfirm} className="bg-blue-600 hover:bg-blue-700">
            {saving ? t('جاري التسجيل...') : t('موافقة وتسجيل')}
          </Button>
        </div>
      </div>
    </div>
  )
}

function FamilyMemberVaccinations({ members }) {
  const { t } = useLanguage()
  const [selected, setSelected] = useState(null)
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(false)
  const [showAdd, setShowAdd] = useState(false)
  const [addPrefill, setAddPrefill] = useState({})
  const [notice, setNotice] = useState('')
  const [confirmVac, setConfirmVac] = useState(null)
  const [confirmVacList, setConfirmVacList] = useState(null)
  const [selectedNames, setSelectedNames] = useState(() => new Set())
  const [confirmDate, setConfirmDate] = useState('')
  const [confirmError, setConfirmError] = useState('')
  const [confirming, setConfirming] = useState(false)

  const loadMember = async (m) => {
    setSelectedNames(new Set())
    setSelected(m)
    setLoading(true)
    try {
      const res = await fetch(API(`/family-member/${m.id}`), { headers: authHdr() })
      const d = await res.json()
      if (d.success) setData(d)
    } finally { setLoading(false) }
  }

  const addMemberVac = async (form) => {
    const res = await fetch(API(`/family-member/${selected.id}`), {
      method: 'POST',
      headers: authHdr(),
      body: JSON.stringify(form),
    })
    const d = await res.json().catch(() => null)
    if (!res.ok || !d?.success) throw new Error(d?.error || 'تعذر تسجيل التطعيم، حاول مرة أخرى')
    setNotice(t('تم تسجيل تطعيم {name} بنجاح ✓', { name: form.vaccine_name }))
    if (selected) loadMember(selected)
    return d
  }

  const addMemberVacMany = async (items, dateGiven) => {
    const res = await fetch(API(`/family-member/${selected.id}/bulk`), {
      method: 'POST', headers: authHdr(),
      body: JSON.stringify({
        date_given: dateGiven,
        items: items.map(v => ({
          vaccine_name: v.vaccine_name,
          disease_prevented: v.disease_prevented || '',
        })),
      }),
    })
    const d = await res.json().catch(() => null)
    if (!res.ok || !d?.success) {
      throw new Error(d?.error || 'تعذر تسجيل التطعيمات، حاول مرة أخرى')
    }
    setNotice(d.skipped?.length
      ? t('تم تسجيل {count} تطعيم بنجاح ✓ — وتُخطي المسجل قبلًا: {names}',
        { count: d.count, names: d.skipped.join('، ') })
      : t('تم تسجيل {count} تطعيم بنجاح ✓', { count: d.count }))
    setSelectedNames(new Set())
    if (selected) loadMember(selected)
    return d
  }

  const selectable = (data?.schedule || []).filter(i => i.status !== 'taken')
  const selectedItems = selectable.filter(i => selectedNames.has(i.vaccine_name))
  const allSelected = selectable.length > 0
    && selectedItems.length === selectable.length
  const toggleSelected = (name, checked) => setSelectedNames(prev => {
    const next = new Set(prev)
    if (checked) next.add(name); else next.delete(name)
    return next
  })

  return (
    <div className="space-y-4">
      <p className="text-sm text-gray-500">{t('اختر فرداً من الأسرة لعرض جدول تطعيماته:')}</p>
      <div className="flex flex-wrap gap-2">
        {members.map(m => (
          <button key={m.id} onClick={() => loadMember(m)}
            className={`px-3 py-2 rounded-xl text-sm font-medium border transition-all ${selected?.id === m.id ? 'bg-blue-600 text-white border-blue-600' : 'bg-white text-gray-700 border-gray-200 hover:border-blue-300'}`}>
            <Users className="inline w-3.5 h-3.5 mr-1" />
            {m.full_name} ({m.relationship}){m.group_name ? ` — ${m.group_name}` : ''}
          </button>
        ))}
      </div>

      {notice && <p role="status" className="rounded-xl border border-green-200 bg-green-50 px-4 py-2.5 text-sm font-bold text-green-700">{notice}</p>}
      {loading && <p className="text-center text-gray-500 py-4">{t('جاري التحميل...')}</p>}

      {data && selected && !loading && (
        <div className="space-y-4">
          <div className="flex items-center justify-between">
            <h4 className="font-semibold text-gray-900">{t('تطعيمات {name}', { name: selected.first_name })}</h4>
            <Button size="sm" onClick={() => { setAddPrefill({}); setShowAdd(true) }} className="bg-blue-600 hover:bg-blue-700">
              <Plus className="w-4 h-4 ml-1" /> {t('إضافة')}
            </Button>
          </div>

          {/* الجرعات المسجلة */}
          {data.vaccinations?.length > 0 ? (
            <div className="space-y-2">
              <p className="text-xs text-gray-500 font-medium">{t('الجرعات المسجلة')}</p>
              {data.vaccinations.map(v => (
                <div key={v.id} className="bg-green-50 border border-green-200 rounded-xl px-4 py-3">
                  <div className="flex items-center justify-between">
                    <div>
                      <p className="font-medium text-gray-900 text-sm">{v.title}</p>
                      {v.description && <p className="text-xs text-gray-500">{v.description}</p>}
                    </div>
                    <div className="text-right text-xs text-gray-500">
                      {v.date && <p>{v.date}</p>}
                      {v.next_due_date && <p className="text-amber-600">{t('التالي: {date}', { date: v.next_due_date })}</p>}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          ) : <p className="text-sm text-gray-400">{t('لا توجد جرعات مسجلة بعد')}</p>}

          {/* الجدول المقترح للطفل */}
          {data.schedule?.length > 0 && (
            <div className="space-y-2">
              <p className="text-xs text-gray-500 font-medium">{t('الجدول المقترح')}</p>
              {selectable.length > 0 && (
                <div className="flex flex-wrap items-center gap-2 rounded-xl border border-blue-100 bg-blue-50 p-3">
                  <label className="flex min-h-11 cursor-pointer items-center gap-2 text-sm font-bold text-blue-900">
                    <input type="checkbox" data-select-all-vaccines
                      checked={allSelected}
                      onChange={e => setSelectedNames(e.target.checked
                        ? new Set(selectable.map(i => i.vaccine_name))
                        : new Set())}
                      className="h-5 w-5 rounded text-blue-600" />
                    {t('تحديد الكل')}
                  </label>
                  <span className="text-sm text-blue-800">
                    {t('المحدد: {count}', { count: selectedItems.length })}
                  </span>
                  <div className="flex-1" />
                  {selectedItems.length > 0 && (
                    <Button size="sm" variant="outline"
                      onClick={() => setSelectedNames(new Set())}>
                      {t('إلغاء التحديد')}
                    </Button>
                  )}
                  <Button size="sm" data-register-selected-vaccines
                    disabled={!selectedItems.length}
                    onClick={() => {
                      setConfirmVacList(selectedItems)
                      setConfirmDate(new Date().toISOString().split('T')[0])
                      setConfirmError('')
                    }}
                    className="bg-blue-600 hover:bg-blue-700">
                    {t('تسجيل المحدد ({count})', { count: selectedItems.length })}
                  </Button>
                </div>
              )}
              <div className="space-y-1.5 max-h-64 overflow-y-auto">
                {data.schedule.map((item, i) => (
                  <div key={i} className="flex items-center justify-between gap-3 bg-white border border-gray-100 rounded-lg px-3 py-2">
                    {item.status !== 'taken' && (
                      <input type="checkbox" data-select-vaccine={item.vaccine_name}
                        aria-label={t('تحديد تطعيم {name}', { name: item.vaccine_name })}
                        checked={selectedNames.has(item.vaccine_name)}
                        onChange={e => toggleSelected(item.vaccine_name, e.target.checked)}
                        className="h-5 w-5 shrink-0 rounded text-blue-600" />
                    )}
                    <div className="flex-1">
                      <p className="text-sm font-medium text-gray-800">{item.vaccine_name}</p>
                      {item.due_date && <p className="text-xs text-gray-400">{item.due_date}</p>}
                    </div>
                    <div className="flex items-center gap-2">
                      <Badge status={item.status} />
                      {item.status !== 'taken' && (
                        <button data-register-vaccine onClick={() => { setConfirmVac(item); setConfirmDate(new Date().toISOString().split('T')[0]); setConfirmError('') }}
                          className="text-xs text-blue-600 hover:underline">{t('سجّل')}</button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      <ConfirmRegisterModal vaccine={confirmVac} vaccines={confirmVacList}
        date={confirmDate} setDate={setConfirmDate}
        error={confirmError} saving={confirming}
        onCancel={() => { setConfirmVac(null); setConfirmVacList(null) }}
        onConfirm={async () => {
          if (confirming) return
          setConfirming(true); setConfirmError('')
          try {
            if (confirmVacList?.length) {
              await addMemberVacMany(confirmVacList,
                confirmDate || new Date().toISOString().split('T')[0])
              setConfirmVacList(null)
            } else {
              await addMemberVac({ vaccine_name: confirmVac.vaccine_name,
                disease_prevented: confirmVac.disease_prevented || '',
                date: confirmDate || new Date().toISOString().split('T')[0],
                next_due_date: '', provider: '', hospital_name: '', reaction: '' })
              setConfirmVac(null)
            }
          } catch (e) { setConfirmError(t(e.message || 'تعذر تسجيل التطعيم، حاول مرة أخرى')) }
          finally { setConfirming(false) }
        }} />
      {showAdd && (
        <AddMemberVacModal
          key={addPrefill.vaccine_name || 'new'}
          onClose={() => setShowAdd(false)}
          onSave={async (form) => { await addMemberVac(form); setShowAdd(false) }}
          prefill={addPrefill}
        />
      )}
    </div>
  )
}

function AddMemberVacModal({ onClose, onSave, prefill = {} }) {
  const { t } = useLanguage()
  const [form, setForm] = useState({
    vaccine_name: prefill.vaccine_name || '',
    disease_prevented: prefill.disease_prevented || '',
    date: '',
    next_due_date: '',
    provider: '',
    hospital_name: '',
    reaction: '',
  })
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const save = async () => {
    setSaving(true); setError('')
    try { await onSave({ ...form, vaccine_name: form.vaccine_name.trim() }) }
    catch (e) { setError(t(e.message || 'تعذر تسجيل التطعيم، حاول مرة أخرى')) }
    finally { setSaving(false) }
  }

  return (
    <div className="fixed inset-0 bg-black/50 z-50 flex items-center justify-center p-4" onClick={onClose}>
      <div className="bg-white rounded-2xl shadow-2xl w-full max-w-md" onClick={e => e.stopPropagation()}>
        <div className="flex items-center justify-between p-5 border-b">
          <h3 className="font-bold text-gray-900">{t('تسجيل تطعيم لفرد الأسرة')}</h3>
          <button onClick={onClose}><X className="w-5 h-5 text-gray-400" /></button>
        </div>
        <div className="p-5 space-y-3">
          <div>
            <Label>{t('اسم اللقاح *')}</Label>
            <Input value={form.vaccine_name} onChange={e => setForm(f => ({ ...f, vaccine_name: e.target.value }))} className="mt-1" />
          </div>
          <div>
            <Label>{t('المرض الذي يقي منه')}</Label>
            <Input value={form.disease_prevented} onChange={e => setForm(f => ({ ...f, disease_prevented: e.target.value }))} className="mt-1" />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div><Label>{t('تاريخ التطعيم *')}</Label><Input type="date" value={form.date} onChange={e => setForm(f => ({ ...f, date: e.target.value }))} className="mt-1" /></div>
            <div><Label>{t('الجرعة التالية')}</Label><Input type="date" value={form.next_due_date} onChange={e => setForm(f => ({ ...f, next_due_date: e.target.value }))} className="mt-1" /></div>
          </div>
          <div><Label>{t('الجهة')}</Label><Input value={form.provider} onChange={e => setForm(f => ({ ...f, provider: e.target.value }))} className="mt-1" /></div>
          <div><Label>{t('تفاعل')}</Label><Input value={form.reaction} onChange={e => setForm(f => ({ ...f, reaction: e.target.value }))} className="mt-1" /></div>
        </div>
        {error && <p role="alert" className="mx-5 mb-1 rounded-xl border border-red-200 bg-red-50 px-4 py-2.5 text-sm font-bold text-red-700">{error}</p>}
        <div className="flex justify-end gap-3 p-5 border-t">
          <Button variant="outline" onClick={onClose}>{t('إلغاء')}</Button>
          <Button onClick={save} disabled={saving || !form.vaccine_name.trim() || !form.date} className="bg-blue-600 hover:bg-blue-700">
            {saving ? t('حفظ...') : t('حفظ')}
          </Button>
        </div>
      </div>
    </div>
  )
}

export default function VaccinationPage() {
  const { t } = useLanguage()
  const [tab, setTab] = useState(() => new URLSearchParams(window.location.search).get('schedule') ? 'schedule' : 'my')
  const [vaccinations, setVaccinations] = useState([])
  const [schedule, setSchedule] = useState([])
  const [scheduleSources, setScheduleSources] = useState(null)
  const [upcoming, setUpcoming] = useState([])
  const [overdue, setOverdue] = useState([])
  const [familyMembers, setFamilyMembers] = useState([])
  const [loading, setLoading] = useState(true)
  const [showAdd, setShowAdd] = useState(false)
  const [addPrefill, setAddPrefill] = useState({})
  const [expandSchedule, setExpandSchedule] = useState(false)
  const [notice, setNotice] = useState('')
  const [confirmVac, setConfirmVac] = useState(null)
  const [confirmVacList, setConfirmVacList] = useState(null)
  const [confirmDate, setConfirmDate] = useState('')
  const [confirmError, setConfirmError] = useState('')
  const [confirming, setConfirming] = useState(false)

  const load = useCallback(async () => {
    setLoading(true)
    // كل طلب مستقل: فشل أي طلب (أو رد غير JSON) لا يوقف الباقي،
    // خصوصًا أفراد الأسرة الذين كانوا يختفون عند فشل طلب التطعيمات.
    const getJson = async (path) => {
      try {
        const res = await fetch(API(path), { headers: authHdr() })
        return await res.json().catch(() => null)
      } catch { return null }
    }
    const [vacData, schedData, upData, memData] = await Promise.all([
      getJson(''), getJson('/schedule'), getJson('/upcoming'), getJson('/family-members'),
    ])
    if (vacData?.success) setVaccinations(vacData.vaccinations || [])
    if (schedData?.success) { setSchedule(schedData.schedule || []); setScheduleSources(schedData.sources || null) }
    if (upData?.success) { setUpcoming(upData.upcoming || []); setOverdue(upData.overdue || []) }
    if (memData?.success) setFamilyMembers(memData.members || [])
    setLoading(false)
  }, [])

  useEffect(() => { load() }, [load])

  const onVacSaved = (vac) => {
    setVaccinations(prev => [vac, ...prev.filter(v => v.id !== vac.id)])
    setNotice(t('تم تسجيل تطعيم {name} بنجاح ✓ — يمكنك تسجيل التالي الآن', { name: vac.vaccine_name }))
    load()
  }

  const takenCount = vaccinations.filter(v => v.date_given).length

  return (
    <div className="min-h-screen bg-gray-50 py-8">
      <div className="max-w-5xl mx-auto px-4">
        {/* Header */}
        <div className="mb-8">
          <div className="flex items-center gap-3 mb-2">
            <div className="w-12 h-12 rounded-2xl bg-blue-600 flex items-center justify-center">
              <Syringe className="w-6 h-6 text-white" />
            </div>
            <div>
              <h1 className="text-2xl font-bold text-gray-900">{t('إدارة التطعيمات')}</h1>
              <p className="text-sm text-gray-500">{t('تتبع جدول تطعيماتك وتطعيمات أسرتك')}</p>
            </div>
          </div>

          {/* Stats */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 mt-5">
            <div className="bg-white rounded-xl p-4 border border-gray-100 shadow-sm text-center">
              <p className="text-2xl font-bold text-green-600">{takenCount}</p>
              <p className="text-xs text-gray-500 mt-0.5">{t('تطعيم مُكتمل')}</p>
            </div>
            <div className="bg-white rounded-xl p-4 border border-gray-100 shadow-sm text-center">
              <p className="text-2xl font-bold text-amber-500">{upcoming.length}</p>
              <p className="text-xs text-gray-500 mt-0.5">{t('قادم خلال 30 يوم')}</p>
            </div>
            <div className="bg-white rounded-xl p-4 border border-gray-100 shadow-sm text-center">
              <p className="text-2xl font-bold text-red-500">{overdue.length}</p>
              <p className="text-xs text-gray-500 mt-0.5">{t('متأخر')}</p>
            </div>
            <div className="bg-white rounded-xl p-4 border border-gray-100 shadow-sm text-center">
              <p className="text-2xl font-bold text-blue-600">{familyMembers.length}</p>
              <p className="text-xs text-gray-500 mt-0.5">{t('أفراد الأسرة')}</p>
            </div>
          </div>
        </div>

        {notice && <p role="status" className="mb-4 rounded-xl border border-green-200 bg-green-50 px-4 py-3 text-sm font-bold text-green-700">{notice}</p>}
        {/* Alerts */}
        {overdue.length > 0 && (
          <div className="mb-4 bg-red-50 border border-red-200 rounded-xl p-4 flex items-start gap-3">
            <AlertTriangle className="w-5 h-5 text-red-500 mt-0.5 shrink-0" />
            <div>
              <p className="font-semibold text-red-700">{t('لديك {count} تطعيم متأخر', { count: overdue.length })}</p>
              <ul className="mt-1 space-y-0.5">
                {overdue.slice(0, 3).map(v => (
                  <li key={v.id} className="text-sm text-red-600">{t('• {name} — كان موعده {date}', { name: v.vaccine_name, date: v.next_due_date })}</li>
                ))}
              </ul>
            </div>
          </div>
        )}
        {upcoming.length > 0 && (
          <div className="mb-4 bg-amber-50 border border-amber-200 rounded-xl p-4 flex items-start gap-3">
            <Bell className="w-5 h-5 text-amber-500 mt-0.5 shrink-0" />
            <div>
              <p className="font-semibold text-amber-700">{t('{count} تطعيم قادم خلال 30 يوماً', { count: upcoming.length })}</p>
              <ul className="mt-1 space-y-0.5">
                {upcoming.slice(0, 3).map(v => (
                  <li key={v.id} className="text-sm text-amber-700">{t('• {name} — {date}', { name: v.vaccine_name, date: v.next_due_date })}</li>
                ))}
              </ul>
            </div>
          </div>
        )}

        {/* Tabs */}
        <div className="bg-white rounded-2xl border border-gray-100 shadow-sm overflow-hidden">
          <div className="flex border-b border-gray-100">
            {[
              { id: 'my', label: 'تطعيماتي', icon: User },
              { id: 'schedule', label: 'الجدول الموصى به', icon: Calendar },
              { id: 'family', label: 'الأسرة', icon: Users },
            ].map(({ id, label, icon: Icon }) => (
              <button key={id} onClick={() => setTab(id)}
                className={`flex-1 flex items-center justify-center gap-2 py-3.5 text-sm font-medium transition-colors border-b-2 ${tab === id ? 'border-blue-500 text-blue-600 bg-blue-50/50' : 'border-transparent text-gray-500 hover:text-gray-700'}`}>
                <Icon className="w-4 h-4" />{t(label)}
              </button>
            ))}
          </div>

          <div className="p-5">
            {loading ? (
              <div className="text-center py-10 text-gray-400">
                <div className="animate-spin w-8 h-8 border-2 border-blue-400 border-t-transparent rounded-full mx-auto mb-2" />
                {t('جاري التحميل...')}
              </div>
            ) : (
              <>
                {/* --- تبويب تطعيماتي --- */}
                {tab === 'my' && (
                  <div className="space-y-4">
                    <div className="flex items-center justify-between">
                      <h3 className="font-semibold text-gray-900">{t('سجل تطعيماتي')}</h3>
                      <Button size="sm" onClick={() => { setAddPrefill({}); setShowAdd(true) }} className="bg-blue-600 hover:bg-blue-700">
                        <Plus className="w-4 h-4 ml-1" /> {t('إضافة تطعيم')}
                      </Button>
                    </div>

                    {vaccinations.length === 0 ? (
                      <div className="text-center py-10 text-gray-400">
                        <Syringe className="w-12 h-12 mx-auto mb-2 opacity-30" />
                        <p>{t('لا يوجد سجل تطعيمات بعد')}</p>
                        <Button size="sm" variant="outline" className="mt-3" onClick={() => { setAddPrefill({}); setShowAdd(true) }}>
                          {t('أضف أول تطعيم')}
                        </Button>
                      </div>
                    ) : (
                      <div className="space-y-2">
                        {vaccinations.map(v => (
                          <div key={v.id} className="bg-white border border-gray-100 rounded-xl px-4 py-3 shadow-sm flex items-center justify-between">
                            <div>
                              <p className="font-medium text-gray-900">{v.vaccine_name}</p>
                              {v.disease_prevented && <p className="text-xs text-gray-500">{t('يقي من: {disease}', { disease: v.disease_prevented })}</p>}
                              <div className="flex flex-wrap gap-2 mt-1 text-xs text-gray-400">
                                {v.date_given && <span>{t('تاريخ: {date}', { date: v.date_given })}</span>}
                                {v.provider && <span>{t('الجهة: {provider}', { provider: v.provider })}</span>}
                                {v.administration_site && <span>{t('الموقع: {site}', { site: t(v.administration_site) })}</span>}
                              </div>
                            </div>
                            <div className="text-right">
                              {v.next_due_date && (
                                <div className="text-xs text-amber-600 flex items-center gap-1 mb-1">
                                  <Clock className="w-3 h-3" /> {t('التالي: {date}', { date: v.next_due_date })}
                                </div>
                              )}
                              <Badge status="taken" />
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}

                {/* --- تبويب الجدول الموصى به --- */}
                {tab === 'schedule' && (
                  <ScheduleTab
                    schedule={schedule}
                    sources={scheduleSources}
                    expandSchedule={expandSchedule}
                    setExpandSchedule={setExpandSchedule}
                    onRegister={(item) => { setConfirmVac(item); setConfirmDate(new Date().toISOString().split('T')[0]); setConfirmError('') }}
                    onRegisterMany={(items) => { setConfirmVacList(items); setConfirmDate(new Date().toISOString().split('T')[0]); setConfirmError('') }}
                  />
                )}

                {/* --- تبويب الأسرة --- */}
                {tab === 'family' && (
                  familyMembers.length === 0 ? (
                    <div className="text-center py-10 text-gray-400">
                      <Users className="w-12 h-12 mx-auto mb-2 opacity-30" />
                      <p>{t('لم تضف أفراداً للأسرة بعد')}</p>
                      <a href="/family-health" className="mt-2 text-blue-600 hover:underline text-sm block">{t('إضافة أفراد الأسرة')}</a>
                    </div>
                  ) : (
                    <FamilyMemberVaccinations members={familyMembers} />
                  )
                )}
              </>
            )}
          </div>
        </div>
      </div>

      <ConfirmRegisterModal vaccine={confirmVac} vaccines={confirmVacList}
        date={confirmDate} setDate={setConfirmDate}
        error={confirmError} saving={confirming}
        onCancel={() => { setConfirmVac(null); setConfirmVacList(null) }}
        onConfirm={async () => {
          if (confirming) return
          setConfirming(true); setConfirmError('')
          try {
            if (confirmVacList?.length) {
              const res = await fetch(API('/bulk'), { method: 'POST', headers: authHdr(),
                body: JSON.stringify({
                  date_given: confirmDate || new Date().toISOString().split('T')[0],
                  items: confirmVacList.map(v => ({
                    vaccine_name: v.vaccine_name,
                    disease_prevented: v.disease_prevented || '',
                    dose_number: 1, total_doses: null,
                  })),
                }) })
              const data = await res.json().catch(() => null)
              if (res.ok && data?.success) {
                setNotice(data.skipped?.length
                  ? t('تم تسجيل {count} تطعيم بنجاح ✓ — وتُخطي المسجل قبلًا: {names}',
                    { count: data.count, names: data.skipped.join('، ') })
                  : t('تم تسجيل {count} تطعيم بنجاح ✓', { count: data.count }))
                setConfirmVacList(null)
                load()
              } else setConfirmError(t(data?.error || 'تعذر تسجيل التطعيمات، حاول مرة أخرى'))
            } else {
              const res = await fetch(API(''), { method: 'POST', headers: authHdr(),
                body: JSON.stringify({ vaccine_name: confirmVac.vaccine_name,
                  disease_prevented: confirmVac.disease_prevented || '',
                  dose_number: 1, total_doses: null,
                  date_given: confirmDate || new Date().toISOString().split('T')[0] }) })
              const data = await res.json().catch(() => null)
              if (res.ok && data?.success) { onVacSaved(data.vaccination); setConfirmVac(null) }
              else setConfirmError(t(data?.error || 'تعذر تسجيل التطعيم، حاول مرة أخرى'))
            }
          } catch { setConfirmError(t('تعذر الاتصال بالخادم، لم يُسجَّل التطعيم — حاول مرة أخرى')) }
          finally { setConfirming(false) }
        }} />
      {showAdd && (
        <AddVaccinationModal
          key={addPrefill.vaccine_name || 'new'}
          onClose={() => setShowAdd(false)}
          onSave={onVacSaved}
          prefill={addPrefill}
          scheduleList={schedule}
        />
      )}
    </div>
  )
}
