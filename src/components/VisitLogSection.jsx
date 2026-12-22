import { useState, useEffect, useCallback, useRef } from 'react'
import { useLanguage } from '../contexts/LanguageContext'
import { EditDeleteButtons, optimisticDelete } from './RecordActionButtons'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from '@/components/ui/dialog'
import { CalendarDays, Plus, Pencil, Trash2, Loader2, ZoomIn, Camera } from 'lucide-react'

// سجل الزيارات: متابعة زيارات الأطباء والفحوصات للمريض وفرد الأسرة
// بنفس المكوّن والنماذج والحقول والأزرار.
export const VISIT_FIELDS = [
  { key: 'provider', label: 'طبيب / تخصص أو فحص *', placeholder: 'د. أحمد — قلب / تحليل صورة دم' },
  { key: 'place', label: 'المكان', placeholder: 'عيادة / مستشفى / معمل' },
  { key: 'reason', label: 'السبب', placeholder: 'سبب الزيارة أو الفحص' },
  { key: 'result_notes', label: 'النتيجة / ملاحظات', placeholder: 'نتيجة الزيارة أو الفحص وملاحظات الطبيب' },
]

export function visitLine(r, t) {
  return [r.provider, r.place, r.reason, r.result_notes,
    r.follow_up_date ? `${t('متابعة')}: ${r.follow_up_date}` : null]
    .filter(Boolean).join(' · ') || '—'
}

export default function VisitLogSection({ endpoint }) {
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
      visit_date: `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`,
      visit_time: `${pad(d.getHours())}:${pad(d.getMinutes())}`,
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
    confirmText: 'حذف هذه الزيارة؟', successText: 'تم حذف الزيارة بنجاح',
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
          <CalendarDays className="w-5 h-5" style={{ color: 'var(--brand)' }} /> {t('سجل الزيارات')}
        </h3>
        <Button onClick={openAdd} className="gap-2 bg-blue-600 hover:bg-blue-700">
          <Plus className="w-4 h-4" /> {t('إضافة زيارة')}
        </Button>
      </div>

      {items.length === 0 ? (
        <div className="text-center py-10" style={{ color: 'var(--text-muted)' }}>
          <CalendarDays className="w-10 h-10 mx-auto mb-2 opacity-30" />
          <p>{t('لا توجد زيارات مسجلة بعد')}</p>
        </div>
      ) : (
        <div className="space-y-2">
          {items.map(r => (
            <div key={r.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-xl border px-3 py-2.5 text-sm"
              style={{ borderColor: 'var(--border)', background: 'var(--surface)' }}>
              <span className="font-bold whitespace-nowrap" style={{ color: 'var(--text)' }}>
                {r.visit_date || '—'}{r.visit_time ? ` · ${r.visit_time}` : ''}
              </span>
              <span style={{ color: 'var(--text)' }}>{visitLine(r, t)}</span>
              <span className="rounded-full px-2 py-0.5 text-xs font-semibold"
                style={{ background: 'var(--surface-2)', color: 'var(--brand)' }}>
                {r.source === 'appointment' ? t('تلقائي من موعد') : t('يدوي')}
              </span>
              <span className="ms-auto flex items-center gap-1">
                {r.attachment_data && (
                  <button onClick={() => setLightbox(r.attachment_data)} aria-label={t('عرض الصورة')} title={t('عرض الصورة')}
                    className="text-blue-500 hover:text-blue-700"><ZoomIn className="w-4 h-4" /></button>
                )}
                {r.source !== 'appointment' && (<>
                <EditDeleteButtons compact onEdit={() => openEdit(r)} onDelete={() => remove(r.id)} />
                </>)}
              </span>
            </div>
          ))}
        </div>
      )}

      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-2xl">
          <DialogHeader>
            <DialogTitle>{editing ? t('تعديل زيارة') : t('إضافة زيارة')}</DialogTitle>
          </DialogHeader>
          <div className="grid grid-cols-2 gap-4 py-2">
            <div>
              <label className="text-xs mb-1 block" style={{ color: 'var(--text-muted)' }}>{t('التاريخ')}</label>
              <Input type="date" value={form.visit_date || ''} onChange={e => setForm({ ...form, visit_date: e.target.value })} />
            </div>
            <div>
              <label className="text-xs mb-1 block" style={{ color: 'var(--text-muted)' }}>{t('الوقت')}</label>
              <Input type="time" value={form.visit_time || ''} onChange={e => setForm({ ...form, visit_time: e.target.value })} />
            </div>
            {VISIT_FIELDS.map(f => (
              <div key={f.key} className={f.key === 'result_notes' ? 'col-span-2' : ''}>
                <label className="text-xs mb-1 block" style={{ color: 'var(--text-muted)' }}>{t(f.label)}</label>
                <Input placeholder={t(f.placeholder)} value={form[f.key] || ''}
                  onChange={e => setForm({ ...form, [f.key]: e.target.value })} />
              </div>
            ))}
            <div>
              <label className="text-xs mb-1 block" style={{ color: 'var(--text-muted)' }}>{t('موعد متابعة')}</label>
              <Input type="date" value={form.follow_up_date || ''} onChange={e => setForm({ ...form, follow_up_date: e.target.value })} />
            </div>
            <div className="flex items-end gap-3">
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
            <Button onClick={save} disabled={loading || !form.provider} className="bg-blue-600 hover:bg-blue-700">
              {loading ? <Loader2 className="w-4 h-4 animate-spin" /> : t('حفظ')}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  )
}
