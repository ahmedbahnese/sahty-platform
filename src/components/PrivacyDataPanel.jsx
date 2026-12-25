import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ShieldCheck, Trash2, Loader2 } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'

// «الخصوصية وإدارة البيانات» (مرحلة 3): ما هو محفوظ فعلاً في
// حساب المستخدم من محادثات المساعدين، وحذف فعلي (محددة/نوع/
// صوت/الكل) — الحذف يزيل السجلات من الخادم لا يخفيها.

const authHeaders = () => ({
  'Content-Type': 'application/json',
  Authorization: `Bearer ${localStorage.getItem('token')}`,
})

export default function PrivacyDataPanel() {
  const { t } = useLanguage()
  const [summary, setSummary] = useState(null)
  const [conversations, setConversations] = useState([])
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [loadError, setLoadError] = useState('')

  const load = useCallback(async () => {
    try {
      const [summaryRes, listRes] = await Promise.all([
        fetch('/api/ai/conversations/privacy', { headers: authHeaders() }),
        fetch('/api/ai/conversations', { headers: authHeaders() }),
      ])
      const summaryData = await summaryRes.json().catch(() => ({}))
      const listData = await listRes.json().catch(() => ({}))
      if (!summaryRes.ok || !summaryData.success) {
        throw new Error(summaryData.error || t('تعذر تحميل بيانات الخصوصية'))
      }
      setSummary(summaryData)
      setConversations(listData.conversations || [])
      setLoadError('')
    } catch (err) {
      setLoadError(err.message)
    }
  }, [t])

  useEffect(() => { load() }, [load])

  const runDelete = async (label, request) => {
    if (!window.confirm(t(label))) return
    setBusy(true)
    setNotice('')
    try {
      const response = await request()
      const data = await response.json().catch(() => ({}))
      if (!response.ok || !data.success) {
        throw new Error(data.error || t('تعذر الحذف — لم يُحذف شيء'))
      }
      setNotice(t('تم الحذف فعلياً من الخادم.'))
      await load()
    } catch (err) {
      setNotice(err.message)
    } finally {
      setBusy(false)
    }
  }

  const deleteOne = (id) => runDelete(
    'حذف هذه المحادثة نهائياً من الخادم؟',
    () => fetch(`/api/ai/conversations/${id}`, {
      method: 'DELETE', headers: authHeaders(),
    }))

  const deleteScope = (scope, label) => runDelete(label,
    () => fetch('/api/ai/conversations', {
      method: 'DELETE', headers: authHeaders(),
      body: JSON.stringify({ scope }),
    }))

  if (loadError) {
    return (
      <div className="rounded-2xl border border-line bg-surface p-5 shadow-sm">
        <p className="text-sm font-medium" role="alert">{loadError}</p>
        <button type="button" onClick={load}
          className="mt-3 min-h-11 rounded-xl border border-line px-4 py-2 text-sm font-semibold">
          {t('إعادة المحاولة')}
        </button>
      </div>
    )
  }
  if (!summary) {
    return (
      <div className="flex items-center gap-2 rounded-2xl border border-line bg-surface p-5 text-sm shadow-sm">
        <Loader2 className="h-4 w-4 animate-spin" /> {t('جاري التحميل...')}
      </div>
    )
  }

  const kindLabel = (kind) => (kind === 'mental'
    ? t('دعم نفسي') : t('مساعد ذكي'))

  return (
    <div className="grid gap-5">
      <section className="rounded-2xl border border-line bg-surface p-5 shadow-sm">
        <h2 className="mb-3 flex items-center gap-2 font-bold text-ink">
          <ShieldCheck className="h-5 w-5 text-brand" />
          {t('الخصوصية وإدارة البيانات')}
        </h2>
        <ul className="space-y-2 text-sm leading-6 text-ink-muted">
          <li><strong className="text-ink">{t('المحفوظ:')}</strong> {t(summary.stored)}</li>
          <li><strong className="text-ink">{t('غير المحفوظ:')}</strong> {t(summary.not_stored)}</li>
          <li><strong className="text-ink">{t('الصوت:')}</strong> {t(summary.voice_processing)}</li>
          <li><strong className="text-ink">{t('الحذف والنسخ الاحتياطية:')}</strong> {t(summary.backup_notice)}</li>
        </ul>
        <div className="mt-4 grid grid-cols-2 gap-3 text-center sm:grid-cols-4">
          {[
            [t('محادثات مساعد ذكي'), summary.conversations.chat],
            [t('محادثات دعم نفسي'), summary.conversations.mental],
            [t('رسائل نصية'), summary.messages.text],
            [t('رسائل صوتية (نصاً)'), summary.messages.voice],
          ].map(([label, value]) => (
            <div key={label} className="rounded-xl bg-surface-2 px-2 py-3">
              <div className="text-xl font-black text-ink">{value}</div>
              <div className="text-xs text-ink-muted">{label}</div>
            </div>
          ))}
        </div>
        {notice && <p className="mt-3 text-sm font-medium text-brand" role="status">{notice}</p>}
        <div className="mt-4 flex flex-wrap gap-2">
          <button type="button" disabled={busy}
            onClick={() => deleteScope('voice', 'حذف كل بيانات الصوت (النصوص المفرّغة من الصوت) نهائياً؟')}
            className="min-h-11 rounded-xl border border-line px-4 py-2 text-sm font-semibold disabled:opacity-50">
            {t('حذف كل بيانات الصوت')}
          </button>
          <button type="button" disabled={busy}
            onClick={() => deleteScope('mental', 'حذف كل محادثات الدعم النفسي المحفوظة نهائياً؟')}
            className="min-h-11 rounded-xl border border-line px-4 py-2 text-sm font-semibold disabled:opacity-50">
            {t('حذف سجل الدعم النفسي')}
          </button>
          <button type="button" disabled={busy}
            onClick={() => deleteScope('chat', 'حذف كل محادثات المساعد الذكي المحفوظة نهائياً؟')}
            className="min-h-11 rounded-xl border border-line px-4 py-2 text-sm font-semibold disabled:opacity-50">
            {t('حذف سجل المساعد الذكي')}
          </button>
          <button type="button" disabled={busy}
            onClick={() => deleteScope('all', 'حذف كل سجل المحادثات (نص وصوت، ذكي ونفسي) نهائياً من الخادم؟')}
            className="inline-flex min-h-11 items-center gap-2 rounded-xl bg-red-600 px-4 py-2 text-sm font-bold text-white hover:bg-red-700 disabled:opacity-50">
            <Trash2 className="h-4 w-4" /> {t('حذف كل بيانات المحادثات')}
          </button>
        </div>
      </section>

      <section className="rounded-2xl border border-line bg-surface p-5 shadow-sm">
        <h3 className="mb-2 font-bold text-ink">{t('محادثاتي المحفوظة')}</h3>
        {conversations.length === 0 ? (
          <p className="text-sm text-ink-muted">
            {t('لا محادثات محفوظة. الحفظ اختياري من داخل كل مساعد.')}
          </p>
        ) : (
          <ul className="divide-y divide-line">
            {conversations.map((conversation) => (
              <li key={conversation.id} className="flex items-center gap-2 py-2">
                <Link
                  to={conversation.kind === 'mental' ? '/mental-health/chat' : '/ai-assistant'}
                  className="min-h-11 flex-1 py-1 text-right">
                  <span className="block truncate text-sm font-medium text-ink">
                    {conversation.title || t('محادثة محفوظة')}
                  </span>
                  <span className="text-xs text-ink-muted">
                    {kindLabel(conversation.kind)} · {conversation.message_count} {t('رسالة')}
                  </span>
                </Link>
                <button type="button" disabled={busy}
                  onClick={() => deleteOne(conversation.id)}
                  aria-label={t('حذف المحادثة')}
                  className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-lg text-rose-600 hover:bg-rose-50 disabled:opacity-50">
                  <Trash2 className="h-4 w-4" />
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}
