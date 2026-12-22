import { useEffect, useState } from 'react'
import { CheckCircle2, Pencil, Trash2, XCircle } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'

// أزرار تعديل/حذف موحدة: اسم ظاهر + tooltip + aria-label باسم العنصر،
// بدل أيقونة صامتة لا يعرف المستخدم ولا قارئ الشاشة وظيفتها.
export function EditDeleteButtons({ itemName = '', onEdit, onDelete, compact = false }) {
  const { t } = useLanguage()
  const editLabel = itemName
    ? t('تعديل {name}', { name: itemName }) : t('تعديل')
  const deleteLabel = itemName
    ? t('حذف {name}', { name: itemName }) : t('حذف')
  const base = compact
    ? 'inline-flex min-h-9 items-center gap-1 rounded-lg px-2 py-1 text-xs font-bold'
    : 'inline-flex min-h-10 items-center gap-1.5 rounded-lg px-3 py-2 text-sm font-bold'
  return (
    <span className="inline-flex shrink-0 items-center gap-1.5">
      {onEdit && (
        <button type="button" onClick={onEdit} title={editLabel}
          aria-label={editLabel}
          className={`${base} border border-line bg-surface text-ink hover:border-blue-400`}>
          <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
          {t('تعديل')}
        </button>
      )}
      {onDelete && (
        <button type="button" onClick={onDelete} title={deleteLabel}
          aria-label={deleteLabel}
          className={`${base} border border-rose-300 bg-surface text-rose-700 hover:bg-rose-50`}>
          <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
          {t('حذف')}
        </button>
      )}
    </span>
  )
}

// رسالة نجاح/فشل فورية بلا Refresh: أي مكوّن يطلق الحدث، والمضيف
// الواحد في App يعرضها فوق الشريط السفلي وبألوان الثيم.
export function showActionToast(message, type = 'success') {
  window.dispatchEvent(new CustomEvent('sahty-action-toast', {
    detail: { message, type, id: Date.now() },
  }))
}

export function ActionToastHost() {
  const { t } = useLanguage()
  const [toast, setToast] = useState(null)
  useEffect(() => {
    let timer
    const onToast = (event) => {
      setToast(event.detail)
      clearTimeout(timer)
      timer = setTimeout(() => setToast(null), 4500)
    }
    window.addEventListener('sahty-action-toast', onToast)
    return () => {
      window.removeEventListener('sahty-action-toast', onToast)
      clearTimeout(timer)
    }
  }, [])
  if (!toast) return null
  const ok = toast.type !== 'error'
  return (
    <div role={ok ? 'status' : 'alert'} aria-live="polite"
      className="fixed inset-x-4 bottom-24 z-[90] mx-auto flex max-w-md items-center gap-2 rounded-2xl border px-4 py-3 text-sm font-bold shadow-2xl lg:bottom-6"
      style={{
        background: 'var(--surface)', color: 'var(--text)',
        borderColor: ok ? 'var(--brand)' : '#e11d48',
      }}>
      {ok
        ? <CheckCircle2 className="h-5 w-5 shrink-0 text-emerald-600" aria-hidden="true" />
        : <XCircle className="h-5 w-5 shrink-0 text-rose-600" aria-hidden="true" />}
      <span className="flex-1">{t(toast.message)}</span>
      <button type="button" onClick={() => setToast(null)}
        aria-label={t('إغلاق')} title={t('إغلاق')}
        className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg hover:bg-surface-2">
        ×
      </button>
    </div>
  )
}

// حذف متفائل آمن: العنصر يختفي فورًا، ولو فشل الخادم يرجع مكانه
// بالضبط مع رسالة فشل — لا حذف صامت ولا نجاح كاذب.
export async function optimisticDelete({
  items, setItems, id, request, confirmText, successText, failureText, t,
}) {
  if (!window.confirm(t(confirmText))) return false
  const index = items.findIndex(item => item.id === id)
  const removed = index >= 0 ? items[index] : null
  if (removed) setItems(items.filter(item => item.id !== id))
  try {
    const result = await request()
    if (result && result.success === false) {
      throw new Error(result.message || result.error || failureText)
    }
    showActionToast(successText, 'success')
    return true
  } catch (err) {
    if (removed) {
      setItems(current => {
        const next = [...current]
        next.splice(Math.min(index, next.length), 0, removed)
        return next
      })
    }
    showActionToast(err?.message || failureText, 'error')
    return false
  }
}
