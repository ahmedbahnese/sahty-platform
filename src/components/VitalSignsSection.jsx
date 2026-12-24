import { Fragment, useState, useEffect, useCallback, useRef } from 'react'
import { useLanguage } from '../contexts/LanguageContext'
import { EditDeleteButtons, optimisticDelete } from './RecordActionButtons'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from '@/components/ui/dialog'
import { Activity, Plus, Pencil, Trash2, Loader2, ZoomIn, Camera } from 'lucide-react'
import { formatTime12h, groupVitalSigns } from '../lib/vitalSigns'

export { formatTime12h, groupVitalSigns }

// العلامات الحيوية: قراءة واحدة في سطر واحد بالعربي، مثل قراءات غازات
// الدم — التاريخ والوقت ثم الحرارة والنبض والتنفس والضغط وتشبع
// الأكسجين وسكر الدم. نفس المكوّن في ملف المريض وملف فرد الأسرة.
export const VITAL_FIELDS = [
  { key: 'temperature', label: 'الحرارة', unit: '°C', placeholder: '37.0' },
  { key: 'heart_rate', label: 'النبض', unit: '/دقيقة', placeholder: '80' },
  { key: 'respiratory_rate', label: 'التنفس', unit: '/دقيقة', placeholder: '16' },
  { key: 'blood_pressure', label: 'الضغط', unit: '', placeholder: '120/80' },
  { key: 'spo2', label: 'تشبع الأكسجين', unit: '%', placeholder: '98' },
  { key: 'blood_sugar', label: 'سكر الدم', unit: 'mg/dL', placeholder: '110' },
]

export function vitalLine(r, t) {
  const parts = VITAL_FIELDS
    .filter(f => r[f.key])
    .map(f => `${t(f.label)} ${r[f.key]}${f.unit ? ` ${f.unit}` : ''}`)
  return parts.join(' · ') || '—'
}

// جدول العلامات: التاريخ مرة واحدة بخلية rowspan لكل يوم، والقراءات
// تحته مرتبة بالوقت، والوقت معروض 12 ساعة AM/PM كغازات الدم.
export function VitalSignsTable({ items, t, fmtDate, renderActions }) {
  const groups = groupVitalSigns(items)
  return (
    <div className="overflow-x-auto print:overflow-visible">
      <table className="w-full min-w-[720px] border-collapse text-sm print:min-w-0 print:text-xs">
        <thead>
          <tr style={{ background: 'var(--surface-2)', color: 'var(--text)' }}>
            <th className="px-3 py-2.5 text-start font-semibold">{t('التاريخ')}</th>
            <th className="px-3 py-2.5 text-start font-semibold">{t('الوقت')}</th>
            {VITAL_FIELDS.map(f => (
              <th key={f.key} className="px-3 py-2.5 text-center font-semibold">
                {t(f.label)}{f.unit ? <span className="font-normal" style={{ color: 'var(--text-muted)' }}> ({f.unit})</span> : null}
              </th>
            ))}
            {renderActions && <th className="print:hidden px-3 py-2.5 text-center font-semibold">{t('إجراء')}</th>}
          </tr>
        </thead>
        <tbody>
          {groups.map(g => (
            <Fragment key={g.date}>
              {g.readings.map((r, i) => (
                <tr key={r.id} style={{ borderBottom: '1px solid var(--border)' }}>
                  {i === 0 && (
                    <td rowSpan={g.readings.length}
                      className="whitespace-nowrap px-3 py-2.5 align-top text-base font-extrabold"
                      style={{
                        color: 'var(--text)', background: 'var(--surface-2)',
                        borderTop: '3px solid var(--brand)',
                      }}>
                      {fmtDate ? (fmtDate(g.date) || g.date) : g.date}
                    </td>
                  )}
                  <td className="whitespace-nowrap px-3 py-2.5">
                    <span className="font-bold" dir="ltr" style={{ color: 'var(--text)' }}>{formatTime12h(r.reading_time)}</span>
                    {r.notes && <span className="block text-xs" style={{ color: 'var(--text-muted)' }}>{r.notes}</span>}
                  </td>
                  {VITAL_FIELDS.map(f => (
                    <td key={f.key} className="px-3 py-2.5 text-center font-mono font-medium"
                      style={{ color: 'var(--text)' }}>{r[f.key] || '—'}</td>
                  ))}
                  {renderActions && <td className="print:hidden px-3 py-2.5">{renderActions(r)}</td>}
                </tr>
              ))}
            </Fragment>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export default function VitalSignsSection({ endpoint }) {
  const { t } = useLanguage()
  const [items, setItems] = useState([])
  const [open, setOpen] = useState(false)
  const [editing, setEditing] = useState(null)
  const [form, setForm] = useState({})
  const [loading, setLoading] = useState(false)
  const [lightbox, setLightbox] = useState(null)
  const fileRef = useRef()

  const headers = { 'Content-Type': 'application/json', Authorization: `Bearer ${localStorage.getItem('token')}` }
  const load = useCallback(() => {
    fetch(endpoint, { headers: { Authorization: headers.Authorization } })
      .then(r => r.json())
      .then(d => Array.isArray(d) && setItems(d))
      .catch(() => {})
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [endpoint])
  useEffect(() => { load() }, [load])

  const nowLocal = () => {
    const d = new Date()
    const pad = n => String(n).padStart(2, '0')
    return {
      reading_date: `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`,
      reading_time: `${pad(d.getHours())}:${pad(d.getMinutes())}`,
    }
  }
  const openAdd = () => { setEditing(null); setForm(nowLocal()); setOpen(true) }
  const openEdit = (item) => { setEditing(item); setForm({ ...item }); setOpen(true) }
  const save = async () => {
    setLoading(true)
    try {
      const res = await fetch(editing ? `${endpoint}/${editing.id}` : endpoint, {
        method: editing ? 'PUT' : 'POST', headers, body: JSON.stringify(form),
      }).then(r => r.json())
      if (res.id) { load(); setOpen(false) }
    } finally { setLoading(false) }
  }
  const remove = (id) => optimisticDelete({ items, setItems, id, t,
    confirmText: 'حذف هذه القراءة؟', successText: 'تم حذف القراءة بنجاح',
    failureText: 'تعذر الحذف — لم يُحذف شيء، حاول مرة أخرى',
    request: async () => {
      const res = await fetch(`${endpoint}/${id}`, { method: 'DELETE', headers })
      if (!res.ok) throw new Error('تعذر الحذف — لم يُحذف شيء، حاول مرة أخرى')
      return res.json().catch(() => ({}))
    } })
  const pickImage = (e) => {
    const file = e.target.files[0]
    if (!file) return
    const reader = new FileReader()
    reader.onload = () => setForm(f => ({ ...f, attachment_data: reader.result }))
    reader.readAsDataURL(file)
  }

  return (
    <>
      {lightbox && (
        <div className="fixed inset-0 bg-black/80 z-50 flex items-center justify-center p-4" onClick={() => setLightbox(null)}>
          <img src={lightbox} alt={t('صورة مرفقة')} className="max-w-full max-h-full rounded-xl object-contain" />
        </div>
      )}
      <div className="flex items-center justify-between mb-4">
        <h3 className="font-bold flex items-center gap-2" style={{ color: 'var(--text)' }}>
          <Activity className="w-5 h-5" style={{ color: 'var(--brand)' }} /> {t('العلامات الحيوية')}
        </h3>
        <Button onClick={openAdd} className="gap-2 bg-blue-600 hover:bg-blue-700">
          <Plus className="w-4 h-4" /> {t('إضافة قراءة')}
        </Button>
      </div>

      {items.length === 0 ? (
        <div className="text-center py-10" style={{ color: 'var(--text-muted)' }}>
          <Activity className="w-10 h-10 mx-auto mb-2 opacity-30" />
          <p>{t('لا توجد قراءات علامات حيوية بعد')}</p>
        </div>
      ) : (
        <VitalSignsTable items={items} t={t} renderActions={r => (
          <span className="flex items-center justify-center gap-1">
            {r.attachment_data && (
              <button onClick={() => setLightbox(r.attachment_data)} aria-label={t('عرض الصورة')} title={t('عرض الصورة')}
                className="text-blue-500 hover:text-blue-700"><ZoomIn className="w-4 h-4" /></button>
            )}
            <EditDeleteButtons compact onEdit={() => openEdit(r)} onDelete={() => remove(r.id)} />
          </span>
        )} />
      )}

      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-2xl">
          <DialogHeader>
            <DialogTitle>{editing ? t('تعديل قراءة العلامات الحيوية') : t('إضافة قراءة علامات حيوية')}</DialogTitle>
          </DialogHeader>
          <div className="grid grid-cols-2 gap-4 py-2">
            <div>
              <label className="text-xs mb-1 block" style={{ color: 'var(--text-muted)' }}>{t('التاريخ')}</label>
              <Input type="date" value={form.reading_date || ''} onChange={e => setForm({ ...form, reading_date: e.target.value })} />
            </div>
            <div>
              <label className="text-xs mb-1 block" style={{ color: 'var(--text-muted)' }}>{t('الوقت')}</label>
              <Input type="time" value={form.reading_time || ''} onChange={e => setForm({ ...form, reading_time: e.target.value })} />
            </div>
            {VITAL_FIELDS.map(f => (
              <div key={f.key}>
                <label className="text-xs mb-1 block" style={{ color: 'var(--text-muted)' }}>
                  {t(f.label)}{f.unit ? ` (${f.unit})` : ''}
                </label>
                <Input inputMode="decimal" placeholder={f.placeholder} value={form[f.key] || ''}
                  onChange={e => setForm({ ...form, [f.key]: e.target.value })} />
              </div>
            ))}
            <div className="col-span-2">
              <Input placeholder={t('ملاحظات')} value={form.notes || ''}
                onChange={e => setForm({ ...form, notes: e.target.value })} />
            </div>
            <div className="col-span-2 flex items-center gap-3">
              <Button type="button" variant="outline" className="gap-2" onClick={() => fileRef.current?.click()}>
                <Camera className="w-4 h-4" /> {t('صورة مرفقة (اختياري)')}
              </Button>
              {form.attachment_data && (
                <img src={form.attachment_data} alt="" className="h-12 w-12 rounded-lg object-cover border"
                  style={{ borderColor: 'var(--border)' }} />
              )}
              <input ref={fileRef} type="file" accept="image/*" className="hidden" onChange={pickImage} />
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setOpen(false)}>{t('إلغاء')}</Button>
            <Button onClick={save} disabled={loading} className="bg-blue-600 hover:bg-blue-700">
              {loading ? <Loader2 className="w-4 h-4 animate-spin" /> : t('حفظ')}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  )
}
