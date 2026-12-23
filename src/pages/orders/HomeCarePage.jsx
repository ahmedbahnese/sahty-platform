import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '../../contexts/AuthContext'
import { useLanguage } from '../../contexts/LanguageContext'
import { formatDateTime, money, orderApi } from '../../lib/orderFlow'

const CATEGORIES = [
  ['home_visit', 'زيارة تمريضية منزلية'],
  ['home_care_stay', 'تمريض منزلي — إقامة'],
  ['care_task', 'إجراء تمريضي منزلي'],
  ['other', 'خدمة رعاية منزلية أخرى'],
]

/** إنشاء طلب رعاية منزلية: مباشر لمقدم بعينه أو مفتوح لعروض
 * مغطّي المنطقة. العنوان التفصيلي والتواصل بعد قبول عرض فقط. */
export default function HomeCareOrderPage() {
  const { token } = useAuth()
  const { t, lang } = useLanguage()
  const navigate = useNavigate()
  const [mode, setMode] = useState('open')
  const [category, setCategory] = useState('home_visit')
  const [area, setArea] = useState('')
  const [address, setAddress] = useState('')
  const [description, setDescription] = useState('')
  const [scheduledAt, setScheduledAt] = useState('')
  const [validity, setValidity] = useState(48)
  const [providers, setProviders] = useState(null)
  const [selected, setSelected] = useState(null)
  const [availability, setAvailability] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [success, setSuccess] = useState(null)
  const idem = useRef(`web-hc-${Date.now()}-${Math.random()
    .toString(36).slice(2)}`)

  useEffect(() => {
    orderApi(token, '/orders/availability')
      .then((d) => setAvailability(d.services?.home_care))
      .catch(() => setAvailability(null))
  }, [token])

  const loadProviders = useCallback(() => {
    const params = new URLSearchParams({ category })
    if (mode === 'open' && area.trim()) params.set('area', area.trim())
    orderApi(token, `/orders/providers/home_care?${params}`)
      .then((d) => {
        setProviders(d.providers || [])
        if (!d.available) setError(d.message || '')
      })
      .catch((err) => { setProviders([]); setError(err.message) })
  }, [token, category, mode, area])

  useEffect(() => {
    if (mode === 'direct') loadProviders()
  }, [mode, loadProviders])

  const submit = async () => {
    if (busy) return
    setBusy(true); setError('')
    try {
      const data = await orderApi(token, '/orders/home_care', {
        method: 'POST',
        body: JSON.stringify({
          confirmed: true, idempotency_key: idem.current,
          dispatch_mode: mode, service_category: category,
          area_label: area.trim(),
          address_snapshot: { address: address.trim() },
          description: description.trim(),
          scheduled_at: scheduledAt || null,
          offer_validity_hours: Number(validity) || 48,
          requested_nurse_id: selected?.provider_user_id || null,
          provider_service_id: selected?.service_id || null,
        }),
      })
      setSuccess(data)
    } catch (err) { setError(err.message) } finally { setBusy(false) }
  }

  const locked = availability && !availability.available
  const canSubmit = !locked && area.trim() && address.trim()
    && description.trim() && (mode === 'open' || selected)

  if (success) {
    const order = success.order
    return (
      <div className="mx-auto w-full max-w-2xl px-4 py-6"
        dir={lang === 'ar' ? 'rtl' : 'ltr'}>
        <section className="rounded-2xl border border-line bg-surface p-5">
          <h1 className="text-lg font-bold text-ink">
            {t('أُرسل طلب الرعاية المنزلية')} — {order.order_number}
          </h1>
          <p className="mt-2 text-sm text-ink">{t(order.next_step_ar)}</p>
          <p className="mt-1 text-sm font-bold">
            {success.notification?.notified
              ? t('وصل إشعار فعلي للمقدمين المؤهلين.')
              : t('لم يصل إشعار فعلي بعد — تابع العروض من طلباتي، وقد تحتاج متابعة يدوية.')}
          </p>
          <Link to={`/orders/home_care/${order.id}`}
            className="mt-4 inline-flex min-h-11 items-center rounded-lg bg-brand px-4 font-bold text-brand-contrast">
            {t('متابعة العروض')}
          </Link>
        </section>
      </div>
    )
  }

  return (
    <div className="mx-auto w-full max-w-2xl px-4 py-6"
      dir={lang === 'ar' ? 'rtl' : 'ltr'}>
      <h1 className="text-xl font-bold text-ink">{t('طلب رعاية منزلية')}</h1>
      <p className="text-sm text-ink-muted">
        {t('قبل قبول عرض يرى المقدمون المنطقة والوقت التقريبي والوصف اللازم فقط — العنوان التفصيلي والتواصل للمقبول فقط. السعر النهائي بعرض تقبله أنت.')}
      </p>
      {locked ? (
        <p role="alert" className="mt-4 rounded-lg bg-surface p-4 font-bold">
          {t(availability.message)}
        </p>
      ) : null}
      {error ? <p role="alert" className="mt-4 font-bold">{error}</p> : null}

      <div className="mt-5 space-y-4 rounded-2xl border border-line bg-surface p-5">
        <div className="flex flex-wrap gap-2" role="tablist"
          aria-label={t('طريقة الطلب')}>
          {[['open', 'طلب مفتوح لعروض مغطّي المنطقة'],
            ['direct', 'طلب مباشر لمقدم بعينه']].map(([value, label]) => (
            <button key={value} type="button" role="tab"
              aria-selected={mode === value}
              onClick={() => { setMode(value); setSelected(null) }}
              className={`min-h-11 rounded-full px-4 font-bold ${mode === value
                ? 'bg-brand text-brand-contrast' : 'border border-line'}`}>
              {t(label)}
            </button>
          ))}
        </div>
        <label className="block text-sm font-bold">
          {t('تصنيف الخدمة')}
          <select value={category}
            onChange={(e) => { setCategory(e.target.value); setSelected(null) }}
            className="mt-1 min-h-11 w-full rounded-lg border border-line bg-surface px-3">
            {CATEGORIES.map(([value, label]) => (
              <option key={value} value={value}>{t(label)}</option>
            ))}
          </select>
        </label>
        <label className="block text-sm font-bold">
          {t('المنطقة العامة (تظهر للمقدمين قبل القبول)')}
          <input value={area} onChange={(e) => setArea(e.target.value)}
            placeholder={t('مثال: مدينة نصر')}
            className="mt-1 min-h-11 w-full rounded-lg border border-line bg-surface px-3" />
        </label>
        {mode === 'open' ? (
          <button type="button" onClick={loadProviders}
            className="min-h-11 rounded-lg border border-line px-4 font-bold">
            {t('تحقق من مقدمين يغطون المنطقة')}
          </button>
        ) : null}
        {providers !== null && mode === 'open' ? (
          <p className="text-sm text-ink-muted">
            {providers.length
              ? `${t('مقدمون مؤهلون يغطون المنطقة')}: ${providers.length}`
              : t('لا مقدم معتمد يغطي هذه المنطقة لهذه الخدمة حاليًا — الطلب مقفول لها.')}
          </p>
        ) : null}
        {mode === 'direct' ? (
          <div className="space-y-2">
            {(providers || []).map((provider) => (
              <div key={provider.provider_user_id}
                className="rounded-lg border border-line p-3">
                <p className="font-bold text-ink">
                  {provider.name}
                  {provider.rating_summary?.count
                    ? ` — ${provider.rating_summary.average} (${provider.rating_summary.count})`
                    : ''}
                </p>
                <p className="text-sm text-ink-muted">
                  {(provider.service_areas || []).join('، ')}
                </p>
                {(provider.services || []).map((svc) => (
                  <button key={svc.id} type="button"
                    onClick={() => setSelected({
                      provider_user_id: provider.provider_user_id,
                      service_id: svc.id,
                    })}
                    className={`mt-2 me-2 min-h-11 rounded-lg px-3 font-bold ${selected?.service_id === svc.id
                      ? 'bg-brand text-brand-contrast'
                      : 'border border-line'}`}>
                    {svc.name} — {t(svc.estimated_label)}
                  </button>
                ))}
              </div>
            ))}
            {providers !== null && !providers.length ? (
              <p className="text-sm font-bold">
                {t('لا مقدم معتمد يقدم هذه الخدمة حاليًا.')}
              </p>
            ) : null}
          </div>
        ) : null}
        <label className="block text-sm font-bold">
          {t('وصف لازم مختصر (يظهر قبل القبول بلا عنوان أو تواصل)')}
          <textarea value={description}
            onChange={(e) => setDescription(e.target.value)} rows={3}
            className="mt-1 w-full rounded-lg border border-line bg-surface px-3 py-2" />
        </label>
        <label className="block text-sm font-bold">
          {t('العنوان التفصيلي (للمقبول فقط)')}
          <input value={address} onChange={(e) => setAddress(e.target.value)}
            className="mt-1 min-h-11 w-full rounded-lg border border-line bg-surface px-3" />
        </label>
        <div className="flex flex-wrap gap-3">
          <label className="text-sm font-bold">
            {t('موعد مقترح (اختياري)')}
            <input type="datetime-local" value={scheduledAt}
              onChange={(e) => setScheduledAt(e.target.value)}
              className="mt-1 block min-h-11 rounded-lg border border-line bg-surface px-3" />
          </label>
          <label className="text-sm font-bold">
            {t('صلاحية استقبال العروض (ساعات)')}
            <input type="number" min="1" max="336" value={validity}
              onChange={(e) => setValidity(e.target.value)}
              className="mt-1 block min-h-11 w-28 rounded-lg border border-line bg-surface px-3" />
          </label>
        </div>
        <button type="button" disabled={busy || !canSubmit}
          onClick={submit}
          className="min-h-11 rounded-lg bg-brand px-5 font-bold text-brand-contrast disabled:opacity-50">
          {t('مراجعة وأؤكد إرسال الطلب')}
        </button>
        <button type="button" onClick={() => navigate('/orders')}
          className="ms-2 min-h-11 rounded-lg border border-line px-4 font-bold">
          {t('طلباتي')}
        </button>
      </div>
    </div>
  )
}

/** عروض طلب رعاية منزلية داخل التفاصيل: مريض يقبل/يرفض، مقدم
 * يقدم/يسحب عرضه — حسب ما أعاده الخادم وصلاحية المشاهد. */
export function HomeCareOffers({ order, providerMode, onChanged }) {
  const { token } = useAuth()
  const { t, lang } = useLanguage()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [price, setPrice] = useState('')
  const [duration, setDuration] = useState('')
  const [proposed, setProposed] = useState('')
  const [note, setNote] = useState('')
  const offers = order.offers || []
  const open = ['submitted', 'under_review', 'needs_action']
    .includes(order.status)

  const act = async (path, body = {}) => {
    if (busy) return
    setBusy(true); setError('')
    try {
      await orderApi(token, path, {
        method: 'POST', body: JSON.stringify(body),
      })
      onChanged?.()
    } catch (err) { setError(err.message) } finally { setBusy(false) }
  }

  return (
    <div className="text-sm text-ink">
      <h3 className="font-bold">{t('عروض المقدمين')}</h3>
      <p className="text-ink-muted">
        {t(order.area_label || '')}
        {order.approx_time ? ` — ${order.approx_time}` : ''}
        {order.expires_at
          ? ` — ${t('العروض حتى')} ${formatDateTime(order.expires_at, lang)}`
          : ''}
      </p>
      {error ? <p role="alert" className="font-bold">{error}</p> : null}
      {offers.length ? offers.map((offer) => (
        <div key={offer.id} className="mt-2 rounded-lg border border-line p-3">
          <p className="font-bold">
            {offer.provider?.name || '—'} — {money(offer.price_egp)}
            {' '}({t(offer.status_label_ar)})
          </p>
          <p className="text-ink-muted">
            {offer.provider?.qualification || ''}
            {offer.provider?.rating_summary?.count
              ? ` — ${offer.provider.rating_summary.average} (${offer.provider.rating_summary.count})`
              : ''}
            {offer.duration_minutes
              ? ` — ${offer.duration_minutes} ${t('دقيقة')}` : ''}
            {offer.proposed_datetime
              ? ` — ${formatDateTime(offer.proposed_datetime, lang)}` : ''}
            {offer.expires_at
              ? ` — ${t('صالح حتى')} ${formatDateTime(offer.expires_at, lang)}`
              : ''}
          </p>
          {offer.note ? <p>{offer.note}</p> : null}
          {open && offer.status === 'pending' && !providerMode ? (
            <div className="mt-2 flex flex-wrap gap-2">
              <button type="button" disabled={busy}
                onClick={() => act(
                  `/orders/home_care/${order.id}/offers/${offer.id}/accept`)}
                className="min-h-11 rounded-lg bg-brand px-4 font-bold text-brand-contrast">
                {t('أقبل هذا العرض — سعر نهائي')}
              </button>
              <button type="button" disabled={busy}
                onClick={() => {
                  const why = window.prompt(t('سبب رفض العرض (اختياري)'))
                  if (why !== null) {
                    act(`/orders/home_care/${order.id}/offers/${offer.id}/reject`,
                      { reason: why })
                  }
                }}
                className="min-h-11 rounded-lg border border-line px-4 font-bold">
                {t('رفض العرض')}
              </button>
            </div>
          ) : null}
          {open && offer.status === 'pending' && providerMode ? (
            <button type="button" disabled={busy}
              onClick={() => act(
                `/orders/home_care/${order.id}/offers/${offer.id}/withdraw`)}
              className="mt-2 min-h-11 rounded-lg border border-line px-4 font-bold">
              {t('سحب عرضي')}
            </button>
          ) : null}
        </div>
      )) : (
        <p className="mt-1 text-ink-muted">
          {t('لا عروض بعد — السعر النهائي بعرض مقبول فقط.')}
        </p>
      )}
      {providerMode && open && order.access_level === 'preview' ? (
        <div className="mt-3 space-y-2 rounded-lg border border-line p-3">
          <p className="font-bold">{t('قدّم عرضك')}</p>
          <div className="flex flex-wrap gap-2">
            <input type="number" min="0" value={price}
              onChange={(e) => setPrice(e.target.value)}
              placeholder={t('سعر عرضك بالجنيه')}
              aria-label={t('سعر عرضك بالجنيه')}
              className="min-h-11 rounded-lg border border-line bg-surface px-3" />
            <input type="number" min="1" value={duration}
              onChange={(e) => setDuration(e.target.value)}
              placeholder={t('المدة بالدقائق (اختياري)')}
              aria-label={t('المدة بالدقائق')}
              className="min-h-11 rounded-lg border border-line bg-surface px-3" />
            <input type="datetime-local" value={proposed}
              onChange={(e) => setProposed(e.target.value)}
              aria-label={t('موعد مقترح')}
              className="min-h-11 rounded-lg border border-line bg-surface px-3" />
          </div>
          <input value={note} onChange={(e) => setNote(e.target.value)}
            placeholder={t('ملاحظة للمريض (اختياري)')}
            aria-label={t('ملاحظة للمريض')}
            className="min-h-11 w-full rounded-lg border border-line bg-surface px-3" />
          <button type="button" disabled={busy || !price}
            onClick={() => act(`/orders/home_care/${order.id}/offers`, {
              price_egp: Number(price),
              duration_minutes: duration ? Number(duration) : null,
              proposed_datetime: proposed || null,
              note: note || null,
            })}
            className="min-h-11 rounded-lg bg-brand px-4 font-bold text-brand-contrast disabled:opacity-50">
            {t('إرسال العرض')}
          </button>
          {order.dispatch_mode === 'direct' ? (
            <button type="button" disabled={busy}
              onClick={() => {
                const why = window.prompt(t('سبب الاعتذار'))
                if (why) {
                  act(`/orders/home_care/${order.id}/decline`,
                    { reason: why })
                }
              }}
              className="ms-2 min-h-11 rounded-lg border border-line px-4 font-bold">
              {t('اعتذار عن الطلب')}
            </button>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}
