import { useCallback, useEffect, useState } from 'react'
import { Bell, Link2, Send, Trash2, Unlink } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'

const headers = () => ({
  'Content-Type': 'application/json',
  Authorization: `Bearer ${localStorage.getItem('token')}`,
})

const CATEGORIES = [
  ['order_status', 'حالات الطلبات'],
  ['appointments', 'المواعيد'],
  ['lab_results', 'جاهزية نتائج التحاليل'],
]

export default function TelegramSettings() {
  const { t, lang } = useLanguage()
  const [settings, setSettings] = useState(null)
  const [linkUrl, setLinkUrl] = useState('')
  const [message, setMessage] = useState(null)
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    try {
      const response = await fetch('/api/telegram/settings', { headers: headers() })
      const data = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(data.message || 'تعذر تحميل إعدادات تليجرام')
      setSettings(data.settings)
    } catch (error) {
      setMessage({ ok: false, text: error.message })
    }
  }, [])

  useEffect(() => { load() }, [load])

  const act = async (url, options = {}, successText) => {
    setBusy(true)
    setMessage(null)
    try {
      const response = await fetch(url, { headers: headers(), ...options })
      const data = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(data.message || 'تعذر تنفيذ الإجراء')
      if (data.settings) setSettings(data.settings)
      if (successText) setMessage({ ok: true, text: successText })
      return data
    } catch (error) {
      setMessage({ ok: false, text: error.message })
      return null
    } finally {
      setBusy(false)
    }
  }

  const createLink = async () => {
    const data = await act('/api/telegram/link-token', { method: 'POST' })
    if (data?.link_url) {
      setLinkUrl(data.link_url)
      setMessage({ ok: true, text: 'افتح الرابط في تليجرام واضغط بدء خلال 15 دقيقة لإتمام الربط' })
    }
  }

  const unlink = async () => {
    if (!window.confirm(t('متأكد؟ سيتوقف ربط تليجرام وإشعاراته فورًا'))) return
    const data = await act('/api/telegram/unlink', { method: 'POST' }, 'تم فصل ربط تليجرام')
    if (data) setLinkUrl('')
  }

  const toggle = (category, enabled) => act('/api/telegram/preferences', {
    method: 'PUT',
    body: JSON.stringify({ category, enabled }),
  })

  const clearLog = async () => {
    if (!window.confirm(t('مسح سجل تليجرام الخاص بك؟'))) return
    await act('/api/telegram/message-log', { method: 'DELETE' }, 'تم مسح سجل تليجرام')
  }

  const cardClass = 'rounded-2xl border border-line bg-surface p-5 shadow-sm'
  const primaryBtn = 'flex items-center gap-2 rounded-xl bg-brand px-4 py-2.5 text-sm font-semibold text-brand-contrast disabled:opacity-60'
  const ghostBtn = 'flex items-center gap-2 rounded-xl border border-line px-4 py-2.5 text-sm font-semibold text-ink disabled:opacity-60'

  return (
    <section className={cardClass}>
      <h2 className="mb-2 flex items-center gap-2 font-bold text-ink">
        <Send className="h-5 w-5" /> {t('ربط تليجرام')}
      </h2>
      <p className="mb-4 text-sm text-ink-muted">
        {t('اربط حسابك لاستقبال إشعارات صحتي على تليجرام. لا نرسل أي بيانات طبية في رسائل تليجرام.')}
      </p>

      {message && (
        <div role="status" className="mb-4 rounded-xl border border-line bg-surface p-3 text-sm text-ink">
          {t(message.text)}
        </div>
      )}

      {!settings ? (
        <p className="text-sm text-ink-muted">{t('جارٍ التحميل…')}</p>
      ) : !settings.enabled ? (
        <p className="text-sm text-ink-muted">{t('ربط تليجرام غير مفعّل بعد')}</p>
      ) : settings.linked ? (
        <div className="space-y-4">
          <p className="text-sm text-ink">
            {t('مربوط بتليجرام')}
            {settings.telegram_username ? ` @${settings.telegram_username}` : ''}
            {settings.linked_at ? ` — ${new Date(settings.linked_at).toLocaleString(lang === 'en' ? 'en-GB' : 'ar-EG')}` : ''}
          </p>
          <div className="space-y-3">
            {CATEGORIES.map(([category, label]) => (
              <label key={category} className="flex items-center justify-between gap-3 text-sm text-ink">
                <span className="flex items-center gap-2"><Bell className="h-4 w-4" />{t(label)}</span>
                <input
                  type="checkbox"
                  checked={Boolean(settings.preferences?.[category])}
                  disabled={busy}
                  onChange={(event) => toggle(category, event.target.checked)}
                  className="h-5 w-5 accent-[var(--brand)]"
                />
              </label>
            ))}
          </div>
          <div className="flex flex-wrap gap-2">
            <button type="button" className={ghostBtn} disabled={busy} onClick={unlink}>
              <Unlink className="h-4 w-4" /> {t('فصل تليجرام')}
            </button>
            <button type="button" className={ghostBtn} disabled={busy} onClick={clearLog}>
              <Trash2 className="h-4 w-4" /> {t('مسح سجل تليجرام')}
            </button>
          </div>
        </div>
      ) : (
        <div className="space-y-3">
          <button type="button" className={primaryBtn} disabled={busy} onClick={createLink}>
            <Link2 className="h-4 w-4" /> {t('ربط تليجرام')}
          </button>
          {linkUrl && (
            <a href={linkUrl} target="_blank" rel="noreferrer" className="block break-all text-sm font-semibold text-brand">
              {t('افتح بوت صحتي في تليجرام لإتمام الربط')}
            </a>
          )}
        </div>
      )}
    </section>
  )
}
