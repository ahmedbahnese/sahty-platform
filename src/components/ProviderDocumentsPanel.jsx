import { useCallback, useEffect, useState } from 'react'
import { AlertTriangle, Eye, FileCheck2, Loader2 } from 'lucide-react'
import { useAuth } from '../contexts/AuthContext'
import { useLanguage } from '../contexts/LanguageContext'
import ProviderDocumentsField, {
  appendProviderDocuments, providerDocumentError,
} from './ProviderDocumentsField'

// حالة مستندات الاعتماد للمالك + استكمال/رفع ثانٍ بعد needs_info.
// المعاينة برابط موقّع 5 دقائق من الخادم — لا رابط عام أبدًا.
const DOC_STATUS_AR = {
  pending: 'قيد المراجعة', approved: 'معتمد',
  rejected: 'مرفوض', needs_reupload: 'مطلوب إعادة رفعه',
}

export default function ProviderDocumentsPanel({ providerType }) {
  const { t } = useLanguage()
  const { token } = useAuth()
  const [state, setState] = useState(null)
  const [files, setFiles] = useState({})
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    if (!token || !providerType) return
    try {
      const res = await fetch(
        `/api/provider-documents/mine?provider_type=${providerType}`,
        { headers: { Authorization: `Bearer ${token}` } })
      const data = await res.json().catch(() => ({}))
      if (res.ok) setState(data)
    } catch { /* الحالة تبقى غير معروفة بلا ادعاء */ }
  }, [token, providerType])

  useEffect(() => { load() }, [load])

  if (!providerType || !state) return null
  // إعادة الرفع فقط بمستند مطلوب فعلًا (ناقص/مرفوض/مطلوب إعادة رفعه)
  // — لا بمجرد حالة more_information أو رفض بلا مستند.
  const needsUpload = state.reupload_required ?? (
    (state.documents_required && !state.documents_complete)
    || (state.documents || []).some(
      (d) => ['needs_reupload', 'rejected'].includes(d.status)))

  const preview = async (doc) => {
    setError('')
    try {
      const res = await fetch(`/api/provider-documents/${doc.id}/access`, {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${token}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ action: 'preview' }),
      })
      const data = await res.json().catch(() => ({}))
      if (!res.ok || !data.url) throw new Error(data.message)
      window.open(data.url, '_blank', 'noopener,noreferrer')
    } catch (err) {
      setError(err.message || t('تعذر فتح المستند الآن'))
    }
  }

  const submit = async (event) => {
    event.preventDefault()
    setMessage(''); setError('')
    const validation = providerDocumentError(files)
    if (validation) { setError(t(validation)); return }
    setBusy(true)
    try {
      const body = appendProviderDocuments(new FormData(), files)
      body.append('provider_type', providerType)
      const res = await fetch('/api/provider-documents', {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` },
        body,
      })
      const data = await res.json().catch(() => ({}))
      if (!res.ok) throw new Error(data.message)
      setMessage(t(data.message || 'تم رفع المستندات — طلبك قيد المراجعة من جديد'))
      setFiles({})
      load()
    } catch (err) {
      setError(err.message || t('تعذر رفع المستندات الآن'))
    } finally { setBusy(false) }
  }

  return (
    <section className="rounded-2xl p-4 shadow-sm sm:p-6"
      style={{
        background: 'var(--surface)', border: '1px solid var(--border)',
        color: 'var(--text)',
      }}>
      <h2 className="mb-2 flex items-center gap-2 text-lg font-black">
        <FileCheck2 className="h-5 w-5" /> {t('مستندات الاعتماد')}
      </h2>
      {needsUpload && (
        <p role="alert" className="mb-3 flex items-start gap-2 rounded-xl px-4 py-3 text-sm font-semibold"
          style={{ background: 'var(--warning-surface)', color: 'var(--warning)' }}>
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>
            {t('مطلوب استكمال / إعادة رفع')}
            {state.review_note ? `: ${state.review_note}` : ''}
          </span>
        </p>
      )}
      {state.documents?.length > 0 ? (
        <ul className="mb-3 space-y-2">
          {state.documents.map((doc) => (
            <li key={doc.id} className="flex flex-wrap items-center gap-2 text-sm">
              <span className="font-semibold">{t(doc.doc_label_ar)}</span>
              <span style={{ color: 'var(--text-muted)' }}>
                {t(DOC_STATUS_AR[doc.status] || doc.status)}
                {doc.review_note ? ` — ${doc.review_note}` : ''}
              </span>
              <button type="button" onClick={() => preview(doc)}
                className="flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-bold"
                style={{ background: 'var(--surface-2)', color: 'var(--text)' }}>
                <Eye className="h-3.5 w-3.5" /> {t('معاينة')}
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mb-3 text-sm" style={{ color: 'var(--text-muted)' }}>
          {t('لا مستندات مرفوعة بعد.')}
        </p>
      )}
      {message && (
        <p role="status" className="mb-3 rounded-xl px-4 py-2.5 text-sm font-semibold"
          style={{ background: 'var(--success-surface)', color: 'var(--success)' }}>
          {message}
        </p>
      )}
      {error && (
        <p role="alert" className="mb-3 rounded-xl px-4 py-2.5 text-sm font-semibold"
          style={{ background: 'var(--danger-surface)', color: 'var(--danger)' }}>
          {error}
        </p>
      )}
      {needsUpload && (
        <form onSubmit={submit} className="space-y-3">
          <ProviderDocumentsField files={files} onChange={setFiles} />
          <button type="submit" disabled={busy}
            className="rounded-xl px-5 py-2.5 text-sm font-bold disabled:opacity-60"
            style={{ background: 'var(--brand)', color: 'var(--brand-contrast)' }}>
            {busy
              ? <Loader2 className="inline h-4 w-4 animate-spin" />
              : t('رفع المستندات وإعادة الإرسال للمراجعة')}
          </button>
        </form>
      )}
    </section>
  )
}

export function ProviderDocumentsAutoPanel() {
  const { token } = useAuth()
  const [types, setTypes] = useState([])
  useEffect(() => {
    if (!token) return
    fetch('/api/provider-documents/mine', {
      headers: { Authorization: `Bearer ${token}` },
    }).then((r) => r.json()).then((data) => {
      const attention = (data.registrations || []).filter(
        (reg) => reg.reupload_required)
      setTypes(attention.map((reg) => reg.provider_type))
    }).catch(() => setTypes([]))
  }, [token])
  if (!types.length) return null
  return (
    <div className="space-y-4">
      {types.map((type) => (
        <ProviderDocumentsPanel key={type} providerType={type} />
      ))}
    </div>
  )
}
