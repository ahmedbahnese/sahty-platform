import { useCallback, useEffect, useState } from 'react'
import { AlertCircle, CheckCircle2, HelpCircle, Lightbulb, Loader2, RefreshCw } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'
import { formatCairoDateTime } from '../lib/dateFormat'

const TYPES = [
  { id: '', label: 'الكل' },
  { id: 'complaint', label: 'شكوى', icon: AlertCircle },
  { id: 'suggestion', label: 'اقتراح', icon: Lightbulb },
  { id: 'inquiry', label: 'استفسار', icon: HelpCircle },
]
const TYPE_LABELS = { complaint: 'شكوى', suggestion: 'اقتراح', inquiry: 'استفسار' }
const STATUS = [
  { id: 'new', label: 'جديدة' },
  { id: 'reviewed', label: 'قيد المراجعة' },
  { id: 'resolved', label: 'تم الرد / أُغلقت' },
]

export default function AdminFeedbackPanel({ headers, onMessage }) {
  const { t } = useLanguage()
  const [items, setItems] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [type, setType] = useState('')
  const [status, setStatus] = useState('')
  const [savingId, setSavingId] = useState(null)

  const load = useCallback(async () => {
    setLoading(true); setError('')
    try {
      const qs = new URLSearchParams()
      if (type) qs.set('type', type)
      if (status) qs.set('status', status)
      const res = await fetch(`/api/feedback${qs.toString() ? `?${qs}` : ''}`, { headers })
      const data = await res.json().catch(() => ({}))
      if (!res.ok) throw new Error(data.message || 'تعذر جلب الرسائل')
      setItems(Array.isArray(data.feedback) ? data.feedback : [])
    } catch (e) {
      setError(e.message || 'تعذر جلب الرسائل')
    } finally { setLoading(false) }
  }, [headers, type, status])

  useEffect(() => { load() }, [load])

  const update = async (item, patch) => {
    setSavingId(item.id)
    try {
      const res = await fetch(`/api/feedback/${item.id}`, {
        method: 'PATCH', headers: { ...headers, 'Content-Type': 'application/json' },
        body: JSON.stringify(patch),
      })
      const data = await res.json().catch(() => ({}))
      if (!res.ok) throw new Error(data.message || 'تعذر التحديث')
      setItems(prev => prev.map(x => (x.id === item.id ? data.feedback : x)))
      onMessage?.('تم تحديث الرسالة', 'success')
    } catch (e) {
      onMessage?.(e.message || 'تعذر التحديث', 'error')
    } finally { setSavingId(null) }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        {TYPES.map(x => (
          <button key={x.id || 'all'} onClick={() => setType(x.id)}
            className="min-h-11 rounded-full border px-4 text-sm font-bold"
            style={type === x.id
              ? { background: 'var(--brand)', color: 'var(--brand-contrast, #fff)', borderColor: 'var(--brand)' }
              : { background: 'var(--surface)', color: 'var(--text)', borderColor: 'var(--border)' }}>
            {t(x.label)}
          </button>
        ))}
        <select value={status} onChange={e => setStatus(e.target.value)} aria-label={t('الحالة')}
          className="min-h-11 rounded-full border px-3 text-sm font-bold"
          style={{ background: 'var(--surface)', color: 'var(--text)', borderColor: 'var(--border)' }}>
          <option value="">{t('كل الحالات')}</option>
          {STATUS.map(s => <option key={s.id} value={s.id}>{t(s.label)}</option>)}
        </select>
        <button onClick={load} className="inline-flex min-h-11 items-center gap-2 rounded-full border px-4 text-sm font-bold"
          style={{ background: 'var(--surface)', color: 'var(--text)', borderColor: 'var(--border)' }}>
          <RefreshCw className="h-4 w-4" />{t('تحديث')}
        </button>
        <span className="text-sm" style={{ color: 'var(--text-muted)' }}>{items.length} {t('رسالة')}</span>
      </div>

      {loading ? (
        <div className="flex items-center gap-2 py-10 text-sm" style={{ color: 'var(--text-muted)' }}>
          <Loader2 className="h-5 w-5 animate-spin" />{t('جارٍ التحميل…')}
        </div>
      ) : error ? (
        <div role="alert" className="rounded-2xl border p-4 text-sm font-bold"
          style={{ background: 'var(--danger-surface, var(--surface))', color: 'var(--danger, var(--text))', borderColor: 'var(--border)' }}>
          {t(error)} <button onClick={load} className="underline">{t('حاول مرة أخرى')}</button>
        </div>
      ) : items.length === 0 ? (
        <p className="py-10 text-center text-sm" style={{ color: 'var(--text-muted)' }}>{t('لا توجد رسائل مطابقة')}</p>
      ) : items.map(item => (
        <article key={item.id} className="rounded-3xl border p-5"
          style={{ background: 'var(--surface)', borderColor: 'var(--border)', color: 'var(--text)' }}>
          <div className="flex flex-wrap items-center gap-2">
            <strong>{t(TYPE_LABELS[item.type] || item.type)}</strong>
            <span dir="ltr" className="rounded-full px-2.5 py-1 text-xs font-extrabold"
              style={{ background: 'var(--bg)', color: 'var(--brand)' }}>{item.tracking_number}</span>
            <span className="text-xs" style={{ color: 'var(--text-muted)' }}>
              {item.created_at ? formatCairoDateTime(item.created_at) : ''}
            </span>
            <span className="ms-auto inline-flex items-center gap-1 text-xs font-bold" style={{ color: 'var(--text-muted)' }}>
              <CheckCircle2 className="h-4 w-4" />{t(STATUS.find(s => s.id === item.status)?.label || 'حالة غير معروفة')}
            </span>
          </div>
          <h3 className="mt-3 font-extrabold">{item.subject}</h3>
          <p className="mt-1 whitespace-pre-wrap text-sm leading-relaxed" style={{ color: 'var(--text-muted)' }}>{item.message}</p>
          <p className="mt-3 text-sm">
            {item.name}
            {item.phone && <> · <a dir="ltr" href={`tel:${item.phone}`}>{item.phone}</a></>}
            {item.email && <> · <a dir="ltr" href={`mailto:${item.email}`}>{item.email}</a></>}
          </p>
          <div className="mt-4 flex flex-wrap gap-2">
            <select value={item.status} disabled={savingId === item.id} aria-label={t('حالة الرسالة')}
              onChange={e => update(item, { status: e.target.value })}
              className="min-h-11 rounded-xl border px-3 text-sm font-bold"
              style={{ background: 'var(--bg)', color: 'var(--text)', borderColor: 'var(--border)' }}>
              {STATUS.map(s => <option key={s.id} value={s.id}>{t(s.label)}</option>)}
            </select>
            <input defaultValue={item.admin_notes || ''} placeholder={t('ملاحظة داخلية')}
              aria-label={t('ملاحظة داخلية')}
              onBlur={e => { if (e.target.value !== (item.admin_notes || '')) update(item, { admin_notes: e.target.value }) }}
              className="min-h-11 min-w-52 flex-1 rounded-xl border px-3 text-sm"
              style={{ background: 'var(--bg)', color: 'var(--text)', borderColor: 'var(--border)' }} />
          </div>
        </article>
      ))}
    </div>
  )
}
