import { useState } from 'react'
import { ScrollText } from 'lucide-react'
import { useAuth } from '../contexts/AuthContext'
import { useLanguage } from '../contexts/LanguageContext'

// شاشة موافقة الشروط للقدامى (Phase 3): تظهر عند أول دخول بعد
// التحديث أو عند رفع نسخة الشروط، قبل الاستخدام الكامل. الخادم
// يمنع الطلبات العادية حتى تُسجل الموافقة؛ هنا قراءة الشروط
// والموافقة الصريحة وتسجيل الخروج فقط — بلا إغلاق فوري للحساب.
export default function TermsGate({ user }) {
  const { t } = useLanguage()
  const { acceptTerms, logout } = useAuth()
  const [consent, setConsent] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const version = user?.terms?.version || ''

  const submit = async (event) => {
    event.preventDefault()
    setError('')
    if (!consent) {
      setError('وافق على شروط الاستخدام وسياسة الخصوصية أولًا')
      return
    }
    setBusy(true)
    try {
      const result = await acceptTerms(version, 'legacy_prompt')
      if (!result.success) {
        setError(result.message || 'تعذر تسجيل موافقتك الآن، حاول مرة أخرى')
      }
    } catch {
      setError('تعذر تسجيل موافقتك الآن، حاول مرة أخرى')
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-lg items-center px-4 py-10">
      <section className="w-full rounded-3xl border border-line bg-surface p-6 shadow-sm">
        <div className="mb-4 flex h-14 w-14 items-center justify-center rounded-full bg-info-surface">
          <ScrollText className="h-7 w-7 text-brand" />
        </div>
        <h1 className="text-2xl font-black text-ink">
          {t('موافقة على شروط الاستخدام')}
        </h1>
        <p className="mt-3 leading-7 text-ink-muted">
          {t('حدّثنا شروط الاستخدام وسياسة الخصوصية. عشان تكمل استخدام حسابك بالكامل، راجع النسخة الحالية ووافق عليها صراحة. حسابك وبياناتك كما هي، ولن يُغلق حسابك بسبب هذه الخطوة.')}
        </p>
        {version && (
          <p className="mt-2 text-sm font-bold text-ink">
            {t('نسخة الشروط الحالية:')} <span dir="ltr">{version}</span>
          </p>
        )}
        <p className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-sm font-semibold">
          <a href="/terms" target="_blank" rel="noreferrer" className="text-brand hover:underline">
            {t('قراءة شروط الاستخدام')}
          </a>
          <a href="/privacy" target="_blank" rel="noreferrer" className="text-brand hover:underline">
            {t('قراءة سياسة الخصوصية')}
          </a>
        </p>
        <form onSubmit={submit} className="mt-5 grid gap-3">
          <label className="flex items-start gap-2 text-sm text-ink">
            <input
              type="checkbox"
              required
              checked={consent}
              onChange={(event) => setConsent(event.target.checked)}
              className="mt-1 h-4 w-4 rounded border-line accent-[var(--brand)]"
            />
            <span>{t('أوافق على شروط الاستخدام وسياسة الخصوصية')}</span>
          </label>
          {error && (
            <p role="alert" className="rounded-xl bg-danger-surface p-3 text-sm font-bold text-danger">
              {t(error)}
            </p>
          )}
          <button
            type="submit"
            disabled={busy}
            className="rounded-xl bg-brand px-4 py-3 font-black text-brand-contrast disabled:opacity-50"
          >
            {busy ? t('جارٍ تسجيل الموافقة...') : t('موافقة ومتابعة')}
          </button>
          <button
            type="button"
            onClick={logout}
            className="rounded-xl border border-line px-4 py-2.5 font-bold text-ink"
          >
            {t('تسجيل الخروج')}
          </button>
        </form>
      </section>
    </main>
  )
}
