import { useEffect, useState } from 'react'
import { Star } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'

/**
 * تقييمات مقدّمي الخدمات بنظام واحد (تمريض/طبيب/معمل/صيدلية/أشعة):
 * نموذج نجوم وتعليق بعد خدمة مكتملة، وقائمة عامة بخصوصية الاسم
 * الأول وحرف من الأخير، و«لا تقييمات بعد» عند غياب أي تقييم حقيقي.
 */

export function useReviewedIds(entityType) {
  const [reviewed, setReviewed] = useState(null)
  useEffect(() => {
    let cancelled = false
    fetch(`/api/provider/reviews/reviewed?entity_type=${entityType}`, {
      headers: { Authorization: `Bearer ${localStorage.getItem('token')}` },
    })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => { if (!cancelled) setReviewed(new Set(d?.reviewed_ids || [])) })
      .catch(() => { if (!cancelled) setReviewed(new Set()) })
    return () => { cancelled = true }
  }, [entityType])
  return reviewed
}

export function ReviewForm({ entityType, entityId, title }) {
  const { t } = useLanguage()
  const [rating, setRating] = useState(5)
  const [comment, setComment] = useState('')
  const [done, setDone] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  if (done) {
    return (
      <p className="mt-3 text-sm font-semibold" style={{ color: 'var(--success)' }}>
        {t('شكرًا، تم نشر تقييمك')}
      </p>
    )
  }

  const submit = async () => {
    setBusy(true); setError('')
    try {
      const res = await fetch('/api/provider/reviews', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${localStorage.getItem('token')}`,
        },
        body: JSON.stringify({
          entity_type: entityType, entity_id: entityId, rating, comment,
        }),
      })
      const data = await res.json().catch(() => ({}))
      if (!res.ok) throw new Error(data.message || t('تعذر نشر التقييم'))
      setDone(true)
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="mt-3 min-w-0 rounded-xl px-3.5 py-3"
      style={{ background: 'var(--surface-2)', color: 'var(--text)' }}>
      <p className="mb-2 text-sm font-bold">{t(title || 'قيّم الخدمة')}</p>
      <div className="flex flex-wrap items-center gap-2">
        <div className="flex gap-1" role="radiogroup" aria-label={t('التقييم من 5')}>
          {[1, 2, 3, 4, 5].map((n) => (
            <button key={n} type="button" role="radio" aria-checked={rating === n}
              aria-label={`${n} / 5`} onClick={() => setRating(n)}
              className="rounded-lg p-1">
              <Star className="h-6 w-6"
                style={{
                  color: n <= rating ? 'var(--warning, #d97706)' : 'var(--border)',
                  fill: n <= rating ? 'var(--warning, #d97706)' : 'transparent',
                }} />
            </button>
          ))}
        </div>
        <input value={comment} onChange={(e) => setComment(e.target.value)}
          placeholder={t('تعليقك (اختياري) — سيظهر باسمك الأول فقط')}
          className="min-w-0 flex-1 rounded-xl px-3 py-2.5 text-sm"
          style={{
            background: 'var(--surface)', color: 'var(--text)',
            border: '1px solid var(--border)',
          }} />
        <button type="button" onClick={submit} disabled={busy}
          className="flex items-center gap-1.5 rounded-xl px-4 py-2.5 text-sm font-bold disabled:opacity-60"
          style={{ background: 'var(--brand)', color: 'var(--brand-contrast, #fff)' }}>
          <Star className="h-4 w-4" /> {t('نشر التقييم')}
        </button>
      </div>
      {error && (
        <p role="alert" className="mt-2 text-sm font-semibold"
          style={{ color: 'var(--danger)' }}>{error}</p>
      )}
    </div>
  )
}

export function ReviewsList({ reviews, summary }) {
  const { t, lang } = useLanguage()
  const locale = lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn'
  return (
    <div className="min-w-0">
      {summary?.count > 0 ? (
        <p className="mb-3 flex items-center gap-1.5 text-sm font-bold"
          style={{ color: 'var(--text)' }}>
          <Star className="h-4 w-4"
            style={{ color: 'var(--warning, #d97706)', fill: 'var(--warning, #d97706)' }} />
          {summary.average} {t('من 5')} ({summary.count})
        </p>
      ) : (
        <p className="text-sm" style={{ color: 'var(--text-muted)' }}>
          {t('لا تقييمات بعد')}
        </p>
      )}
      <div className="space-y-4">
        {(reviews || []).map((r) => (
          <div key={r.id} className="min-w-0 border-b pb-4 last:border-0 last:pb-0"
            style={{ borderColor: 'var(--border)' }}>
            <div className="mb-1.5 flex flex-wrap items-center gap-2">
              <div className="flex gap-0.5">
                {Array.from({ length: 5 }, (_, i) => (
                  <Star key={i} className="h-3.5 w-3.5"
                    style={{
                      color: i < r.rating ? 'var(--warning, #d97706)' : 'var(--border)',
                      fill: i < r.rating ? 'var(--warning, #d97706)' : 'transparent',
                    }} />
                ))}
              </div>
              <span className="text-xs font-medium" style={{ color: 'var(--text)' }}>
                {r.reviewer_name || r.patient_name}
                {r.service_name ? ` · ${r.service_name}` : ''}
              </span>
              <span className="ms-auto text-xs" style={{ color: 'var(--text-muted)' }}>
                {r.created_at ? new Date(r.created_at).toLocaleDateString(locale) : ''}
              </span>
            </div>
            {(r.comment || r.review) && (
              <p className="text-sm leading-relaxed" style={{ color: 'var(--text-muted)' }}>
                {r.comment || r.review}
              </p>
            )}
            {r.reply && (
              <p className="mt-2 rounded-xl px-3 py-2 text-sm"
                style={{ background: 'var(--surface-2)', color: 'var(--text)' }}>
                <span className="font-bold">{t('رد مقدّم الخدمة')}: </span>{r.reply}
              </p>
            )}
          </div>
        ))}
      </div>
    </div>
  )
}
