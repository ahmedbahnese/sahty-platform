import { useCallback, useEffect, useState } from 'react'
import { Download, Eye, FileText, Upload } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'
import { showActionToast } from './RecordActionButtons'

// مستندات طبية B2 خاص: تصنيف وتاريخ وجهة ومعاينة آمنة وتنزيل وحالة.
// الرابط موقّع 5-10 دقائق بعد جلسة وصلاحية، ولا كاش عام/SW.
const CATEGORIES = [
  { id: 'lab', label: 'معامل' },
  { id: 'radiology', label: 'أشعة' },
  { id: 'prescription', label: 'روشتات' },
  { id: 'pharmacy_receipt', label: 'إيصالات صيدليات' },
]
const STATUS = {
  pending: 'قيد الانتظار', in_progress: 'قيد التنفيذ',
  completed: 'مكتمل', rejected: 'مرفوض', cancelled: 'ملغي',
}

export default function MedicalDocumentsSection() {
  const { t, lang } = useLanguage()
  const [docs, setDocs] = useState([])
  const [category, setCategory] = useState('lab')
  const [busy, setBusy] = useState(false)
  const token = () => localStorage.getItem('token')

  const load = useCallback(async () => {
    try {
      const res = await fetch('/api/medical-documents', {
        headers: { Authorization: `Bearer ${token()}` },
      })
      if (res.ok) setDocs((await res.json()).documents || [])
    } catch { /* قائمة فارغة عند تعذر الاتصال */ }
  }, [])
  useEffect(() => { load() }, [load])

  const upload = async (event) => {
    const file = event.target.files[0]
    event.target.value = ''
    if (!file) return
    if (file.size > 10 * 1024 * 1024) {
      showActionToast(t('حجم المستند يجب ألا يتجاوز 10 ميجابايت'), 'error')
      return
    }
    setBusy(true)
    try {
      const form = new FormData()
      form.append('file', file)
      form.append('category', category)
      const res = await fetch('/api/medical-documents', {
        method: 'POST',
        headers: { Authorization: `Bearer ${token()}` },
        body: form,
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.message || t('تعذر رفع المستند'))
      showActionToast(t('حُفظ المستند وربط بملفك الطبي'))
      load()
    } catch (error) {
      showActionToast(error.message, 'error')
    } finally { setBusy(false) }
  }

  const access = async (doc, action) => {
    try {
      const res = await fetch(`/api/medical-documents/${doc.id}/access`, {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${token()}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ action }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.message || t('تعذر فتح المستند'))
      window.open(data.url, '_blank', 'noopener')
    } catch (error) {
      showActionToast(error.message, 'error')
    }
  }

  return (
    <section className="rounded-2xl border border-line bg-surface p-4">
      <h3 className="flex items-center gap-2 font-bold text-ink">
        <FileText className="h-5 w-5" /> {t('المستندات الطبية')}
      </h3>
      <p className="mt-1 text-sm text-ink-muted">
        {t('تقارير معامل وأشعة وروشتات وإيصالات صيدليات — PDF أو صورة حتى 10 ميجابايت، محفوظة خاصة ولا تظهر إلا لك.')}
      </p>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <select value={category} onChange={(e) => setCategory(e.target.value)}
          aria-label={t('تصنيف المستند')}
          className="rounded-xl border border-line bg-surface px-3 py-2 text-ink">
          {CATEGORIES.map((c) => (
            <option key={c.id} value={c.id}>{t(c.label)}</option>
          ))}
        </select>
        <label className="inline-flex cursor-pointer items-center gap-2 rounded-xl bg-brand px-4 py-2 font-bold text-brand-contrast">
          <Upload className="h-4 w-4" /> {busy ? t('جارٍ الرفع...') : t('رفع مستند')}
          <input type="file" className="hidden" disabled={busy}
            accept="application/pdf,image/jpeg,image/png,image/webp"
            onChange={upload} />
        </label>
      </div>
      <div className="mt-4 grid gap-2">
        {docs.length === 0 && (
          <p className="text-sm text-ink-muted">{t('لا مستندات بعد')}</p>
        )}
        {docs.map((doc) => (
          <article key={doc.id}
            className="flex flex-wrap items-center gap-3 rounded-xl border border-line p-3">
            <FileText className="h-8 w-8 shrink-0 text-brand" />
            <div className="min-w-0 flex-1">
              <p className="font-bold text-ink">
                {t(CATEGORIES.find((c) => c.id === doc.category)?.label || doc.category)}
                {' · '}{t(STATUS[doc.status] || doc.status)}
              </p>
              <p className="text-xs text-ink-muted">
                {doc.facility_name ? `${doc.facility_name} · ` : ''}
                {doc.created_at
                  ? new Date(doc.created_at).toLocaleDateString(
                      lang === 'en' ? 'en-GB' : 'ar-EG')
                  : ''}
                {doc.status_reason ? ` · ${doc.status_reason}` : ''}
              </p>
            </div>
            <button type="button" onClick={() => access(doc, 'preview')}
              title={t('معاينة آمنة')} aria-label={t('معاينة آمنة')}
              className="inline-flex items-center gap-1 rounded-lg border border-line px-3 py-1.5 text-sm font-bold text-ink">
              <Eye className="h-4 w-4" /> {t('معاينة')}
            </button>
            <button type="button" onClick={() => access(doc, 'download')}
              title={t('تنزيل')} aria-label={t('تنزيل')}
              className="inline-flex items-center gap-1 rounded-lg border border-line px-3 py-1.5 text-sm font-bold text-ink">
              <Download className="h-4 w-4" /> {t('تنزيل')}
            </button>
          </article>
        ))}
      </div>
    </section>
  )
}
