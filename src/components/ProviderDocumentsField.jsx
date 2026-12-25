import { useEffect, useState } from 'react'
import { FileCheck2, FileText } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'

// مستندات اعتماد إلزامية لكل مقدّم (بند 4): ترخيص + وجه/ظهر بطاقة،
// JPG/PNG/PDF حتى 5MB، معاينة قبل الإرسال ورفض واجهة فوري —
// والخادم يعيد نفس التحقق (400) فلا اعتماد على الواجهة وحدها.
export const PROVIDER_DOCUMENT_FIELDS = [
  ['doc_license', 'ترخيص مزاولة المهنة *'],
  ['doc_id_front', 'بطاقة الرقم القومي — الوجه *'],
  ['doc_id_back', 'بطاقة الرقم القومي — الظهر *'],
]
export const MAX_PROVIDER_DOCUMENT_BYTES = 5 * 1024 * 1024
const ALLOWED_TYPES = ['image/jpeg', 'image/png', 'application/pdf']

export function providerDocumentError(files) {
  for (const [field, label] of PROVIDER_DOCUMENT_FIELDS) {
    const file = files?.[field]
    if (!file) return `مستند «${label.replace(' *', '')}» مطلوب — ارفعه بصيغة JPG أو PNG أو PDF`
    if (!ALLOWED_TYPES.includes(file.type)) {
      return `صيغة «${label.replace(' *', '')}» غير مدعومة — JPG أو PNG أو PDF فقط`
    }
    if (file.size > MAX_PROVIDER_DOCUMENT_BYTES) {
      return `حجم «${label.replace(' *', '')}» يتجاوز 5 ميجابايت — صغّر الملف وحاول مرة أخرى`
    }
    if (file.size === 0) return `ملف «${label.replace(' *', '')}» فارغ — ارفع ملفًا صحيحًا`
  }
  return ''
}

export function appendProviderDocuments(formData, files) {
  for (const [field] of PROVIDER_DOCUMENT_FIELDS) {
    if (files?.[field]) formData.append(field, files[field])
  }
  return formData
}

export default function ProviderDocumentsField({ files, onChange }) {
  const { t } = useLanguage()
  const [previews, setPreviews] = useState({})

  useEffect(() => {
    const urls = {}
    for (const [field] of PROVIDER_DOCUMENT_FIELDS) {
      const file = files?.[field]
      if (file && file.type.startsWith('image/')) {
        urls[field] = URL.createObjectURL(file)
      }
    }
    setPreviews(urls)
    return () => Object.values(urls).forEach((url) => URL.revokeObjectURL(url))
  }, [files])

  return (
    <div className="rounded-xl border border-line bg-surface-2 p-5 space-y-4">
      <h3 className="flex items-center gap-2 font-semibold text-ink">
        <FileCheck2 className="h-4 w-4" /> {t('مستندات الاعتماد الإلزامية')}
      </h3>
      <p className="text-xs text-ink-muted">
        {t('الترخيص ووجه البطاقة وظهرها — JPG أو PNG أو PDF، حتى 5 ميجابايت لكل ملف. تُحفظ في تخزين خاص ولا تظهر للعامة؛ تراجعها الإدارة فقط.')}
      </p>
      <div className="grid gap-4 md:grid-cols-3">
        {PROVIDER_DOCUMENT_FIELDS.map(([field, label]) => {
          const file = files?.[field]
          return (
            <div key={field} className="min-w-0">
              <label htmlFor={field} className="mb-1 block text-sm font-semibold text-ink">
                {t(label)}
              </label>
              <input
                id={field} name={field} type="file" required
                accept="image/jpeg,image/png,application/pdf"
                className="w-full rounded-md border border-line bg-surface px-3 py-2 text-sm text-ink"
                onChange={(e) => onChange({ ...files, [field]: e.target.files?.[0] || null })}
              />
              {file && (
                <div className="mt-2">
                  {previews[field]
                    ? <img src={previews[field]} alt={t(label)} className="max-h-36 w-full rounded-lg object-contain" />
                    : (
                      <p className="flex items-center gap-1.5 text-xs text-ink-muted">
                        <FileText className="h-4 w-4 shrink-0" />
                        <span className="min-w-0 break-all">{file.name}</span>
                      </p>
                    )}
                  <p className="mt-1 text-xs text-ink-muted">
                    {(file.size / 1024 / 1024).toFixed(2)} MB
                  </p>
                </div>
              )}
            </div>
          )
        })}
      </div>
    </div>
  )
}
