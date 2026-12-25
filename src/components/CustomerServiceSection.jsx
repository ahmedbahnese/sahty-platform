import { useEffect, useRef, useState } from 'react'
import { AlertCircle, CheckCircle2, HelpCircle, Lightbulb, Loader2, MessageSquare, Send, X } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'

const TYPES = [
  { id: 'complaint', label: 'شكوى', desc: 'للإبلاغ عن أي مشكلة أو تجربة سيئة', icon: AlertCircle },
  { id: 'suggestion', label: 'اقتراح', desc: 'شارك أفكارك لتحسين خدماتنا', icon: Lightbulb },
  { id: 'inquiry', label: 'استفسار', desc: 'لأي سؤال أو طلب معلومات', icon: HelpCircle },
]

const inputStyle = {
  background: 'var(--bg)', color: 'var(--text)', borderColor: 'var(--border)',
}
const inputCls = 'w-full min-h-11 rounded-xl border px-4 py-2.5 text-sm focus:outline-none focus:ring-2'

export default function CustomerServiceSection({ title, subtitle, order }) {
  const { t } = useLanguage()
  const [step, setStep] = useState(null) // null | 'choose' | 'form' | 'success'
  const [form, setForm] = useState({ name: '', email: '', phone: '', type: '', subject: '', message: '' })
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState(null)
  const firstFieldRef = useRef(null)

  useEffect(() => {
    if (!step) return undefined
    const onKey = (e) => { if (e.key === 'Escape' && !loading) setStep(null) }
    document.addEventListener('keydown', onKey)
    document.body.style.overflow = 'hidden'
    if (step === 'form') firstFieldRef.current?.focus()
    return () => {
      document.removeEventListener('keydown', onKey)
      document.body.style.overflow = ''
    }
  }, [step, loading])

  const change = (e) => {
    setForm(prev => ({ ...prev, [e.target.name]: e.target.value }))
    setError('')
  }

  const choose = (type) => {
    setForm(prev => ({ ...prev, type }))
    setError('')
    setStep('form')
  }

  const closeAndTop = () => {
    setStep(null)
    setResult(null)
    setForm({ name: '', email: '', phone: '', type: '', subject: '', message: '' })
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }

  const submit = async (e) => {
    e.preventDefault()
    setLoading(true); setError('')
    try {
      const token = localStorage.getItem('token')
      const res = await fetch('/api/feedback', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
        body: JSON.stringify(form),
      })
      const data = await res.json().catch(() => ({}))
      if (!res.ok) throw new Error(data.message || 'تعذر إرسال الرسالة الآن، حاول مرة أخرى')
      setResult(data)
      setStep('success')
    } catch (err) {
      setError(err.message || 'حدث خطأ في الاتصال، حاول مرة أخرى')
    } finally { setLoading(false) }
  }

  const typeLabel = TYPES.find(x => x.id === form.type)?.label || ''

  return (
    <section className="py-12 sm:py-16" style={{ background: 'var(--surface)', order }} id="contact">
      <div className="mx-auto max-w-3xl px-4 text-center sm:px-6 lg:px-8">
        <div className="mb-4 inline-flex items-center gap-2 rounded-full px-4 py-2 text-sm font-bold"
          style={{ background: 'var(--bg)', color: 'var(--brand)' }}>
          <MessageSquare className="h-4 w-4" /><span>{t('تواصل معنا')}</span>
        </div>
        <h2 className="mb-3 text-3xl font-extrabold sm:text-4xl" style={{ color: 'var(--text)' }}>{t(title)}</h2>
        <p className="mx-auto max-w-2xl text-lg" style={{ color: 'var(--text-muted)' }}>{t(subtitle)}</p>
        <button type="button" onClick={() => setStep('choose')}
          className="mt-8 inline-flex min-h-12 items-center gap-2 rounded-2xl px-8 py-3.5 text-base font-extrabold shadow-lg transition hover:-translate-y-0.5 focus-visible:outline-none focus-visible:ring-2"
          style={{ background: 'var(--brand)', color: 'var(--brand-contrast, #fff)' }}>
          <MessageSquare className="h-5 w-5" />{t('تواصل معنا')}
        </button>
        <p className="mt-4 text-sm" style={{ color: 'var(--text-muted)' }}>
          {t('جميع الرسائل تصل مباشرة للمسؤولين فقط ولا تُنشر علناً.')}
        </p>
      </div>

      {step && (
        <div data-customer-service-modal="centered" className="fixed inset-0 z-[90] flex items-center justify-center p-3 sm:p-6"
          role="dialog" aria-modal="true" aria-label={t('خدمة العملاء والشكاوى والاقتراحات')}>
          <button type="button" aria-label={t('إغلاق')} disabled={loading}
            onClick={() => setStep(null)} className="absolute inset-0 bg-black/55 backdrop-blur-[2px]" />
          <div className="relative max-h-[92dvh] w-full max-w-lg overflow-y-auto rounded-[1.75rem] border p-5 shadow-2xl sm:p-7"
            style={{ background: 'var(--surface)', borderColor: 'var(--border)', color: 'var(--text)' }}>
            <button type="button" aria-label={t('إغلاق')} disabled={loading} onClick={() => setStep(null)}
              className="absolute end-4 top-4 flex h-11 w-11 items-center justify-center rounded-full border"
              style={{ borderColor: 'var(--border)', color: 'var(--text-muted)' }}>
              <X className="h-5 w-5" />
            </button>

            {step === 'choose' && (
              <>
                <h3 className="pe-12 text-2xl font-extrabold">{t('تواصل معنا')}</h3>
                <p className="mt-1 text-sm" style={{ color: 'var(--text-muted)' }}>{t('اختر نوع رسالتك')}</p>
                <div className="mt-6 space-y-3">
                  {TYPES.map(item => {
                    const Icon = item.icon
                    return (
                      <button key={item.id} type="button" onClick={() => choose(item.id)}
                        className="flex w-full min-h-16 items-center gap-4 rounded-2xl border p-4 text-start transition hover:-translate-y-0.5 hover:shadow-md focus-visible:outline-none focus-visible:ring-2"
                        style={{ background: 'var(--bg)', borderColor: 'var(--border)' }}>
                        <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl"
                          style={{ background: 'var(--surface)', color: 'var(--brand)' }}>
                          <Icon className="h-6 w-6" />
                        </span>
                        <span>
                          <span className="block text-lg font-extrabold">{t(item.label)}</span>
                          <span className="block text-sm" style={{ color: 'var(--text-muted)' }}>{t(item.desc)}</span>
                        </span>
                      </button>
                    )
                  })}
                </div>
              </>
            )}

            {step === 'form' && (
              <form onSubmit={submit} noValidate={false}>
                <h3 className="pe-12 text-2xl font-extrabold">{t(typeLabel)}</h3>
                <p className="mt-1 text-sm" style={{ color: 'var(--text-muted)' }}>
                  {t('رأيك يهمنا — نتابع جميع الرسائل ونرد عليها في أقرب وقت')}
                </p>
                <div className="mt-6 space-y-4">
                  <div>
                    <label htmlFor="cs-name" className="mb-1.5 block text-sm font-bold">{t('الاسم *')}</label>
                    <input id="cs-name" ref={firstFieldRef} name="name" value={form.name} onChange={change}
                      required minLength={2} maxLength={100} placeholder={t('أدخل اسمك الكامل')}
                      className={inputCls} style={inputStyle} />
                  </div>
                  <div className="grid gap-4 sm:grid-cols-2">
                    <div>
                      <label htmlFor="cs-phone" className="mb-1.5 block text-sm font-bold">{t('رقم الهاتف')}</label>
                      <input id="cs-phone" name="phone" value={form.phone} onChange={change} type="tel"
                        placeholder={t('للتواصل السريع (اختياري)')} className={inputCls} style={inputStyle} />
                    </div>
                    <div>
                      <label htmlFor="cs-email" className="mb-1.5 block text-sm font-bold">{t('البريد الإلكتروني')}</label>
                      <input id="cs-email" name="email" value={form.email} onChange={change} type="email"
                        placeholder={t('للرد عليك (اختياري)')} className={inputCls} style={inputStyle} />
                    </div>
                  </div>
                  <div>
                    <label htmlFor="cs-subject" className="mb-1.5 block text-sm font-bold">{t('الموضوع *')}</label>
                    <input id="cs-subject" name="subject" value={form.subject} onChange={change}
                      required maxLength={200} placeholder={t('عنوان مختصر لرسالتك')}
                      className={inputCls} style={inputStyle} />
                  </div>
                  <div>
                    <label htmlFor="cs-message" className="mb-1.5 block text-sm font-bold">{t('الرسالة *')}</label>
                    <textarea id="cs-message" name="message" value={form.message} onChange={change}
                      required minLength={5} maxLength={5000} rows={5}
                      placeholder={t('اكتب رسالتك بالتفصيل...')}
                      className={`${inputCls} resize-none`} style={inputStyle} />
                  </div>
                  {error && (
                    <div role="alert" className="rounded-xl border px-4 py-3 text-sm font-bold"
                      style={{ background: 'var(--danger-surface, var(--bg))', color: 'var(--danger, var(--text))', borderColor: 'var(--border)' }}>
                      {t(error)}
                    </div>
                  )}
                  <button type="submit" disabled={loading}
                    className="flex min-h-12 w-full items-center justify-center gap-2 rounded-2xl py-3.5 text-base font-extrabold transition hover:opacity-90 disabled:opacity-50"
                    style={{ background: 'var(--brand)', color: 'var(--brand-contrast, #fff)' }}>
                    {loading
                      ? <><Loader2 className="h-5 w-5 animate-spin" />{t('جاري الإرسال...')}</>
                      : <><Send className="h-5 w-5" />{t('إرسال')}</>}
                  </button>
                  <button type="button" disabled={loading} onClick={() => setStep('choose')}
                    className="min-h-11 w-full text-sm font-bold" style={{ color: 'var(--text-muted)' }}>
                    {t('رجوع لاختيار نوع الرسالة')}
                  </button>
                </div>
              </form>
            )}

            {step === 'success' && result && (
              <div className="py-6 text-center" role="status" aria-live="polite">
                <div className="mx-auto mb-5 flex h-20 w-20 items-center justify-center rounded-full"
                  style={{ background: 'var(--success-surface, var(--bg))', color: 'var(--success, var(--brand))' }}>
                  <CheckCircle2 className="h-11 w-11" />
                </div>
                <h3 className="text-2xl font-extrabold">{t('شكرًا لتواصلك معنا')}</h3>
                <p className="mx-auto mt-3 max-w-sm leading-relaxed" style={{ color: 'var(--text-muted)' }}>
                  {result.type === 'complaint'
                    ? <>{t('تم استلام شكواك، ويمكنك متابعتها برقم الشكوى')}{' '}
                        <strong dir="ltr" style={{ color: 'var(--brand)' }}>{result.tracking_number}</strong></>
                    : result.type === 'suggestion'
                      ? t('شكرًا لمساعدتنا باقتراحك، سنراجعه بعناية')
                      : t('سيتم الرد عليكم في أقرب وقت')}
                </p>
                <button type="button" onClick={closeAndTop} autoFocus
                  className="mt-8 inline-flex min-h-12 items-center rounded-2xl px-10 py-3.5 text-base font-extrabold transition hover:-translate-y-0.5"
                  style={{ background: 'var(--brand)', color: 'var(--brand-contrast, #fff)' }}>
                  {t('تمام')}
                </button>
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  )
}
