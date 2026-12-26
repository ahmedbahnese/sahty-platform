import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ArrowLeft, ArrowRight } from 'lucide-react'
import LocationBar from '../../components/LocationBar'
import { saveManualLocation } from '../../lib/location'
import { useAuth } from '../../contexts/AuthContext'
import { useLanguage } from '../../contexts/LanguageContext'
import OrderTimeline from '../../components/orders/OrderTimeline'
import { PhoneAlarmGuide } from '../../components/MedicationReminderControls'
import { ORDER_KINDS, formatDateTime, money, orderApi } from '../../lib/orderFlow'
import { HomeCareOffers } from './HomeCarePage'

const FILTERS = [
  ['all', 'الكل'], ['needs_action', 'يحتاج إجراء'],
  ['in_progress', 'مراجعة أو تنفيذ'], ['completed', 'مكتمل'],
  ['closed', 'ملغي أو مرفوض'],
]

export function OrderCard({ order }) {
  const { t, lang } = useLanguage()
  return (
    <Link to={`/orders/${order.kind}/${order.id}`}
      className="block rounded-2xl border border-line bg-surface p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <b className="text-ink">{order.order_number}</b>
        <span className="rounded-full bg-surface-2 px-3 py-1 text-xs font-bold">
          {t(order.status_label_ar)}
        </span>
      </div>
      <p className="mt-2 text-sm text-ink">
        {t(ORDER_KINDS[order.kind]?.label || order.kind)} — {order.provider?.name || '—'}
      </p>
      <p className="text-sm text-ink-muted">
        {(order.items || []).map((i) => i.name).filter(Boolean).join('، ')}
      </p>
      <p className="mt-1 text-sm text-ink-muted">
        {formatDateTime(order.created_at, lang)} — {t('الإجمالي')}: {money(order.price?.total_egp)}
      </p>
      {order.kind === 'home_care' ? (
        <p className="mt-1 text-sm text-ink">
          {t(order.price?.patient_price_label_ar || '')}
          {order.price?.area_price_range
            ? ` — ${order.price.area_price_range.available
              ? `${t(order.price.area_price_range.message)}: ${money(order.price.area_price_range.min_egp)} — ${money(order.price.area_price_range.max_egp)}`
              : t(order.price.area_price_range.message)}`
            : ''}
          {order.provider_rejections?.count
            ? ` — ${t(order.provider_rejections.message_ar)} (${order.provider_rejections.count})`
              + (order.provider_rejections.reason_ar
                ? ` — ${t('السبب')}: ${order.provider_rejections.reason_ar}`
                : '')
            : ''}
        </p>
      ) : null}
      {order.inbox_card ? (
        <p className="mt-1 text-sm text-ink-muted">
          {order.inbox_card.patient_name} · {order.inbox_card.area_label}
          {' · '}{order.inbox_card.scheduled_at
            ? formatDateTime(order.inbox_card.scheduled_at, lang)
            : order.inbox_card.approx_time || t('الموعد غير محدد')}
          {' · '}{order.inbox_card.description}
        </p>
      ) : null}
      <p className="mt-1 text-sm font-bold text-ink">{t(order.next_step_ar)}</p>
    </Link>
  )
}

export function OrderDetail({ kind, id, providerMode = false, onChanged }) {
  const { token } = useAuth()
  const { t, lang } = useLanguage()
  const [order, setOrder] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [reason, setReason] = useState('')
  const [priceTotal, setPriceTotal] = useState('')
  const [appointmentAt, setAppointmentAt] = useState('')
  const [kidneyFile, setKidneyFile] = useState(null)
  const [kidneyDate, setKidneyDate] = useState('')
  const [kidneyMsg, setKidneyMsg] = useState('')

  const load = useCallback(() => {
    orderApi(token, `/orders/${kind}/${id}`)
      .then((data) => setOrder(data.order))
      .catch((err) => setError(err.message))
  }, [token, kind, id])
  useEffect(load, [load])

  const act = async (path, body = {}) => {
    if (busy) return
    setBusy(true); setError('')
    try {
      const data = await orderApi(token, path, {
        method: 'POST', body: JSON.stringify(body),
      })
      if (data.order) setOrder(data.order)
      onChanged?.()
    } catch (err) { setError(err.message) } finally { setBusy(false) }
  }

  const downloadIcs = async () => {
    const res = await fetch(`/api/orders/${kind}/${id}/ics`, {
      headers: { Authorization: `Bearer ${token}` },
    })
    if (!res.ok) { setError(t('ملف التقويم لموعد مؤكد فقط.')); return }
    const blob = await res.blob()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url; a.download = `saheaty-${kind}-${id}.ics`; a.click()
    URL.revokeObjectURL(url)
  }

  const openDocument = async (doc) => {
    try {
      const data = await orderApi(
        token, `/medical-documents/${doc.id}/access`, {
          method: 'POST', body: JSON.stringify({ action: 'preview' }),
        })
      window.open(data.url, '_blank', 'noopener')
    } catch (err) { setError(err.message) }
  }

  const uploadDocument = async (file) => {
    if (!file) return
    const form = new FormData()
    form.append('file', file)
    form.append('category', kind === 'pharmacy' ? 'prescription' : kind)
    form.append('order_type', kind)
    form.append('order_id', String(id))
    setBusy(true)
    try {
      await orderApi(token, '/medical-documents', {
        method: 'POST', body: form,
      })
      load()
    } catch (err) { setError(err.message) } finally { setBusy(false) }
  }

  const uploadKidney = async () => {
    if (!kidneyFile || busy) return
    const form = new FormData()
    form.append('file', kidneyFile)
    if (kidneyDate) form.append('test_date', kidneyDate)
    setBusy(true); setError(''); setKidneyMsg('')
    try {
      const data = await orderApi(
        token, `/radiology-requests/${id}/kidney-result`,
        { method: 'POST', body: form })
      setKidneyMsg(data.message || '')
      setKidneyFile(null)
      load()
    } catch (err) {
      // فشل الرفع يبقي الملف والإدخال لإعادة المحاولة
      setError(err.message)
    } finally { setBusy(false) }
  }

  if (error && !order) {
    return <p role="alert" className="rounded-lg bg-surface p-4 font-bold">{error}</p>
  }
  if (!order) return <div className="sehaty-skeleton h-40" aria-hidden="true" />

  const breakdown = order.price?.breakdown || {}
  return (
    <section className="space-y-5 rounded-2xl border border-line bg-surface p-5">
      <header>
        <h2 className="text-lg font-bold text-ink">
          {order.order_number} — {t(order.status_label_ar)}
        </h2>
        <p className="text-sm text-ink-muted">
          {t(ORDER_KINDS[kind]?.label || kind)} — {order.provider?.name}
          {order.provider?.address ? ` — ${order.provider.address}` : ''}
        </p>
        <p className="mt-1 text-sm font-bold">{t(order.next_step_ar)}</p>
      </header>
      {error ? <p role="alert" className="font-bold">{error}</p> : null}

      <div className="text-sm text-ink">
        <h3 className="font-bold">{t('العناصر والأسعار')}</h3>
        {(breakdown.items || order.items || []).map((line, i) => (
          <p key={i}>{line.name} × {line.quantity || 1} — {money(line.unit_price_egp)}</p>
        ))}
        <p>{t('فرعي')}: {money(breakdown.subtotal_egp)} — {t('خدمة')}: {money(breakdown.service_fee_egp)} — {t('توصيل')}: {money(breakdown.delivery_fee_egp)}</p>
        <p className="font-bold">{t('الإجمالي')}: {money(order.price?.total_egp)} ({t(order.price?.state_label_ar)})</p>
        {(order.price_history || []).map((h, i) => (
          <p key={i} className="text-ink-muted">
            {formatDateTime(h.created_at, lang)}: {money(h.old_total_egp)} ← {money(h.new_total_egp)}
            {h.reason ? ` — ${h.reason}` : ''}
          </p>
        ))}
      </div>

      {kind === 'home_care' ? (
        <HomeCareOffers order={order} providerMode={providerMode}
          onChanged={() => { load(); onChanged?.() }} />
      ) : null}

      <div className="text-sm text-ink">
        <h3 className="font-bold">{t('الموعد والتحضير')}</h3>
        <p>{t(order.appointment?.note)}</p>
        {order.appointment?.confirmed_datetime ? (
          <p>{formatDateTime(order.appointment.confirmed_datetime, lang)}</p>
        ) : null}
        {order.appointment?.proposed_datetime ? (
          <p>{t('مقترح')}: {formatDateTime(order.appointment.proposed_datetime, lang)}</p>
        ) : null}
        <p>{order.preparation?.text || t(order.preparation?.note || '')}</p>
        {order.address_snapshot ? (
          <div className="space-y-1">
            {(order.address_snapshot.place_name
              || order.address_snapshot.city
              || order.address_snapshot.governorate) ? (
              <p>{t('الموقع المحفوظ مع الطلب')}: {order.address_snapshot.place_name
                || [order.address_snapshot.city,
                  order.address_snapshot.governorate]
                  .filter(Boolean).join('، ')}</p>
            ) : null}
            {order.address_snapshot.address ? (
              <p>{t('العنوان')}: {order.address_snapshot.address}
                {order.address_snapshot.address_details
                  ? ` — ${order.address_snapshot.address_details}` : ''}</p>
            ) : null}
            {order.address_snapshot.latitude != null ? (
              <p>{t('موقع محدد بموافقتك محفوظ مع الطلب')}
                {order.address_snapshot.accuracy_m != null
                  ? ` — ${t('بدقة تقريبية')} ${Math.round(order.address_snapshot.accuracy_m)} ${t('متر')}`
                  : ''}</p>
            ) : (order.address_snapshot.source === 'manual' ? (
              <p>{t('إدخال يدوي محفوظ مع الطلب.')}</p>
            ) : null)}
          </div>
        ) : null}
      </div>

      {(order.exam_answers || []).length ? (
        <div className="text-sm">
          <h3 className="font-bold">{t('إجابات ما قبل الفحص')}</h3>
          {order.exam_answers.map((a) => (
            <p key={a.id}>{a.item_name_snapshot ? `${a.item_name_snapshot}: ` : ''}{a.question_text_snapshot}: {a.answer}{a.review_status === 'needs_review' ? ` (${t('يحتاج مراجعة الجهة')})` : ''}</p>
          ))}
        </div>
      ) : null}
      {kind === 'radiology' ? (
        <div className="space-y-2 text-sm">
          <h3 className="font-bold">{t('تحليل وظائف الكلى')}</h3>
          {(order.kidney_results || []).map((k) => (
            <p key={k.id} className="break-words">
              {t(k.status_label_ar || 'حالة غير معروفة')}
              {k.test_date ? ` — ${t('تاريخ التحليل')}: ${k.test_date}` : ''}
              {k.valid_until ? ` — ${t('صالح حتى')}: ${formatDateTime(k.valid_until, lang)}` : ''}
              {k.rejection_reason ? ` — ${k.rejection_reason}` : ''}
              {k.document_id ? (
                <button type="button"
                  onClick={() => openDocument({ id: k.document_id })}
                  className="ms-2 min-h-11 rounded-lg border border-line px-3 font-bold">
                  {t('معاينة الملف')}
                </button>
              ) : null}
            </p>
          ))}
          {!providerMode ? (
            <>
              <p className="break-words text-ink-muted">
                {t('ارفع تحليل وظائف الكلى هنا مع طلبك — يُحفظ مضغوطًا دون فقد بياناته في تخزين خاص ويراه مركز طلبك فقط. الرفع وحده ليس اعتمادًا، ولا تأكيد موعد قبل مراجعة مختص المركز عند اشتراط البروتوكول. PDF أو JPG أو PNG أو WebP حتى 10MB.')}
              </p>
              <div className="flex flex-wrap items-center gap-2">
                <label className="inline-flex min-h-11 cursor-pointer items-center rounded-lg border border-line px-4 font-bold">
                  {kidneyFile ? kidneyFile.name
                    : t('اختر ملف تحليل وظائف الكلى')}
                  <input type="file" className="hidden"
                    accept=".pdf,.jpg,.jpeg,.png,.webp"
                    onChange={(e) => setKidneyFile(
                      e.target.files?.[0] || null)} />
                </label>
                <input type="date" value={kidneyDate}
                  aria-label={t('تاريخ تحليل وظائف الكلى')}
                  onChange={(e) => setKidneyDate(e.target.value)}
                  className="min-h-11 rounded-lg border border-line bg-surface px-3" />
                <button type="button" disabled={!kidneyFile || busy}
                  onClick={uploadKidney}
                  className="min-h-11 rounded-lg bg-brand px-4 font-bold text-brand-contrast disabled:opacity-50">
                  {busy ? t('جارٍ الرفع…')
                    : t('رفع تحليل وظائف الكلى')}
                </button>
              </div>
              {kidneyMsg ? (
                <p role="status" className="font-bold">{t(kidneyMsg)}</p>
              ) : null}
            </>
          ) : null}
        </div>
      ) : null}

      <div>
        <h3 className="mb-2 font-bold">{t('المرفقات والنتائج')}</h3>
        {(order.documents || []).map((doc) => (
          <button key={doc.id} type="button" onClick={() => openDocument(doc)}
            className="mb-2 me-2 min-h-11 rounded-lg border border-line px-4">
            {t(doc.category)} — {doc.status}
          </button>
        ))}
        {kind !== 'home_care' || order.access_level === 'full' ? (
        <label className="inline-flex min-h-11 cursor-pointer items-center rounded-lg border border-line px-4">
          {t('إرفاق مستند (PDF/صورة حتى 10MB)')}
          <input type="file" className="hidden"
            accept=".pdf,.jpg,.jpeg,.png,.webp"
            onChange={(e) => uploadDocument(e.target.files?.[0])} />
        </label>
        ) : (
          <p className="text-sm text-ink-muted">
            {t('المرفقات تظهر بعد قبول عرض فقط.')}
          </p>
        )}
      </div>

      <div className="flex flex-wrap gap-2">
        {order.contact?.phone ? (
          <a href={`tel:${order.contact.phone}`}
            className="inline-flex min-h-11 items-center rounded-lg border border-line px-4">
            {t('اتصال')}
          </a>
        ) : null}
        {order.contact?.whatsapp_url ? (
          <a href={order.contact.whatsapp_url} target="_blank" rel="noreferrer"
            className="inline-flex min-h-11 items-center rounded-lg border border-line px-4">
            WhatsApp
          </a>
        ) : null}
        {order.appointment?.confirmed_datetime ? (
          <button type="button" onClick={downloadIcs}
            className="min-h-11 rounded-lg border border-line px-4">
            {t('إضافة للتقويم')}
          </button>
        ) : null}
      </div>
      {order.appointment?.confirmed_datetime ? <PhoneAlarmGuide /> : null}

      {!providerMode ? (
        <div className="flex flex-wrap gap-2">
          {order.price?.state === 'provider_confirmed' ? (
            <button type="button" disabled={busy}
              onClick={() => act(`/orders/${kind}/${id}/price/approve`)}
              className="min-h-11 rounded-lg bg-brand px-4 font-bold text-brand-contrast">
              {t('أوافق على السعر المعدّل')}
            </button>
          ) : null}
          {order.appointment?.proposed_datetime ? (
            <button type="button" disabled={busy}
              onClick={() => act(`/orders/${kind}/${id}/appointment`, {
                datetime: order.appointment.proposed_datetime, confirm: true,
              })}
              className="min-h-11 rounded-lg bg-brand px-4 font-bold text-brand-contrast">
              {t('أؤكد الموعد المقترح')}
            </button>
          ) : null}
          {order.status === 'needs_action' ? (
            <button type="button" disabled={busy}
              onClick={() => act(`/orders/${kind}/${id}/transition`, { to: 'submitted' })}
              className="min-h-11 rounded-lg bg-brand px-4 font-bold text-brand-contrast">
              {t('استكملت المطلوب — إعادة إرسال')}
            </button>
          ) : null}
          {kind !== 'home_care' && !['completed', 'cancelled', 'rejected', 'expired'].includes(order.status) ? (
            <button type="button" disabled={busy}
              onClick={() => {
                const why = window.prompt(t('سبب الإلغاء'))
                if (why) act(`/orders/${kind}/${id}/transition`, { to: 'cancelled', reason: why })
              }}
              className="min-h-11 rounded-lg border border-line px-4">
              {t('إلغاء الطلب')}
            </button>
          ) : null}
        </div>
      ) : (
        <div className="space-y-3">
          <input value={reason} onChange={(e) => setReason(e.target.value)}
            placeholder={t('سبب الرفض/طلب المعلومات/الإلغاء')}
            aria-label={t('السبب')}
            className="min-h-11 w-full rounded-lg border border-line bg-surface px-3" />
          <div className="flex flex-wrap gap-2">
            {(kind === 'home_care'
              ? [['needs_action', 'طلب معلومات'], ['cancelled', 'إلغاء بسبب']]
              : [['under_review', 'بدء مراجعة'], ['accepted', 'قبول'],
                ['needs_action', 'طلب معلومات'], ['rejected', 'رفض بسبب'],
                ['in_progress', 'بدء تنفيذ'], ['ready', 'جاهز'],
                ['completed', 'إكمال'], ['cancelled', 'إلغاء بسبب']]
            ).map(([to, label]) => (
              <button key={to} type="button" disabled={busy}
                onClick={() => act(`/orders/${kind}/${id}/transition`, { to, reason })}
                className="min-h-11 rounded-lg border border-line px-4 font-bold">
                {t(label)}
              </button>
            ))}
          </div>
          {kind !== 'home_care' ? (
          <div className="flex flex-wrap gap-2">
            <input type="number" min="0" value={priceTotal}
              onChange={(e) => setPriceTotal(e.target.value)}
              placeholder={t('إجمالي سعر مؤكد')}
              aria-label={t('إجمالي سعر مؤكد')}
              className="min-h-11 rounded-lg border border-line bg-surface px-3" />
            <button type="button" disabled={busy || !priceTotal || !reason}
              onClick={() => act(`/orders/${kind}/${id}/price`, {
                total_egp: Number(priceTotal), reason,
              })}
              className="min-h-11 rounded-lg bg-brand px-4 font-bold text-brand-contrast disabled:opacity-50">
              {t('تأكيد/تعديل سعر بسبب')}
            </button>
          </div>
          ) : null}
          {kind !== 'pharmacy' ? (
            <div className="flex flex-wrap gap-2">
              <input type="datetime-local" lang={lang === 'ar' ? 'ar-EG' : 'en'}
                value={appointmentAt}
                onChange={(e) => setAppointmentAt(e.target.value)}
                aria-label={t('موعد')}
                className="min-h-11 rounded-lg border border-line bg-surface px-3" />
              <button type="button" disabled={busy || !appointmentAt}
                onClick={() => act(`/orders/${kind}/${id}/appointment`, {
                  datetime: appointmentAt, confirm: false,
                })}
                className="min-h-11 rounded-lg border border-line px-4">
                {t('اقتراح موعد')}
              </button>
              <button type="button" disabled={busy || !appointmentAt}
                onClick={() => act(`/orders/${kind}/${id}/appointment`, {
                  datetime: appointmentAt, confirm: true,
                })}
                className="min-h-11 rounded-lg bg-brand px-4 font-bold text-brand-contrast disabled:opacity-50">
                {t('تأكيد موعد')}
              </button>
            </div>
          ) : null}
          <p className="text-sm text-ink-muted">
            {t('رفع النتائج/التقرير من «إرفاق مستند» أعلاه، ثم «جاهز». لا ترى ملف المريض الكامل.')}
          </p>
        </div>
      )}

      <div>
        <h3 className="mb-2 font-bold">{t('سجل الحالة')}</h3>
        <OrderTimeline timeline={order.timeline || []} />
      </div>
    </section>
  )
}

function SavedLocation() {
  const { token } = useAuth()
  const { t } = useLanguage()
  const [loc, setLoc] = useState(null)
  const [locLoaded, setLocLoaded] = useState(false)
  const [address, setAddress] = useState('')
  const [manual, setManual] = useState({ governorate: '', city: '' })
  const [msg, setMsg] = useState('')
  useEffect(() => {
    orderApi(token, '/orders/location')
      .then((d) => {
        setLoc(d.location)
        setAddress(d.location?.address || '')
        const saved = {
          governorate: d.location?.governorate || '',
          city: d.location?.city || '',
        }
        setManual(saved)
        // مزامنة إدخال الحساب اليدوي لجهازك كي تظهره LocationBar
        if (saved.governorate || saved.city) saveManualLocation(saved)
      })
      .catch(() => {})
      .finally(() => setLocLoaded(true))
  }, [token])

  const save = async (overrides = {}) => {
    const nextManual = overrides.manual || manual
    const payload = {
      address: overrides.address ?? address,
      governorate: nextManual.governorate || '',
      city: nextManual.city || '',
      place_name: [nextManual.city, nextManual.governorate]
        .filter(Boolean).join('، '),
      ...(overrides.coords ? {
        consent: true,
        latitude: overrides.coords.lat,
        longitude: overrides.coords.lng,
        accuracy_m: overrides.coords.accuracy,
      } : {}),
    }
    try {
      const data = await orderApi(token, '/orders/location', {
        method: 'PUT', body: JSON.stringify(payload),
      })
      setLoc(data.location)
      setMsg(t('حُفظ موقعك — يستخدم للترتيب والتوصيل فقط.'))
    } catch { setMsg(t('تعذر حفظ الموقع — العنوان اليدوي يكفي.')) }
  }

  return (
    <section className="mt-5 rounded-2xl border border-line bg-surface p-4">
      <h2 className="font-bold text-ink">{t('موقعي المحفوظ')}</h2>
      <p className="text-sm text-ink-muted">
        {t('اختياري وبموافقتك، للترتيب/المسافة/التوصيل فقط — لا سجل تحركات، وقابل للحذف.')}
        {loc?.place_name ? ` ${t('المحفوظ')}: ${loc.place_name}.` : ''}
        {loc?.latitude ? ` ${t('إحداثيات محفوظة بدقة تقريبية')} ${Math.round(loc.accuracy_m || 0)} ${t('متر')}.` : ''}
      </p>
      {locLoaded ? (
        <div className="mt-3">
          <LocationBar showManual
            onCoords={(best) => save({ coords: best })}
            onManual={(next) => { setManual(next); save({ manual: next }) }} />
        </div>
      ) : null}
      <div className="mt-3 flex flex-wrap gap-2">
        <input value={address} onChange={(e) => setAddress(e.target.value)}
          aria-label={t('عنواني')} placeholder={t('عنوان يدوي')}
          className="min-h-11 flex-1 rounded-lg border border-line bg-surface px-3" />
        <button type="button" onClick={() => save()}
          className="min-h-11 rounded-lg bg-brand px-4 font-bold text-brand-contrast">
          {t('حفظ العنوان')}
        </button>
        {loc ? (
          <button type="button" onClick={async () => {
            await orderApi(token, '/orders/location', { method: 'DELETE' })
            setLoc(null); setAddress('')
            setManual({ governorate: '', city: '' })
            saveManualLocation(null)
            setMsg(t('حُذف موقعك المحفوظ.'))
          }} className="min-h-11 rounded-lg border border-line px-4">{t('حذف')}</button>
        ) : null}
      </div>
      {msg ? <p role="status" className="mt-2 text-sm font-bold">{msg}</p> : null}
    </section>
  )
}

export default function MyOrdersPage() {
  const { kind, id } = useParams()
  const navigate = useNavigate()
  const { token, user } = useAuth()
  const { t, lang } = useLanguage()
  const [filter, setFilter] = useState('all')
  const [orders, setOrders] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    if (kind && id) return
    setOrders(null)
    orderApi(token, `/orders?filter=${filter}`)
      .then((data) => setOrders(data.orders || []))
      .catch((err) => setError(err.message))
  }, [token, filter, kind, id])

  const BackIcon = lang === 'ar' ? ArrowRight : ArrowLeft
  if (kind && id) {
    return (
      <div className="mx-auto w-full max-w-2xl px-4 py-6" dir={lang === 'ar' ? 'rtl' : 'ltr'}>
        <Link to="/orders"
          className="mb-4 inline-flex min-h-11 items-center gap-2 rounded-xl border border-line bg-surface px-4 font-bold text-ink">
          <BackIcon className="h-5 w-5" aria-hidden="true" />
          {t('رجوع إلى طلباتي')}
        </Link>
        <OrderDetail kind={kind} id={id} providerMode={user?.user_type === 'nurse'} />
      </div>
    )
  }

  return (
    <div className="mx-auto w-full max-w-2xl px-4 py-6" dir={lang === 'ar' ? 'rtl' : 'ltr'}>
      <button type="button"
        onClick={() => (window.history.length > 1
          ? navigate(-1) : navigate('/dashboard'))}
        className="mb-4 inline-flex min-h-11 items-center gap-2 rounded-xl border border-line bg-surface px-4 font-bold text-ink">
        <BackIcon className="h-5 w-5" aria-hidden="true" />
        {t('رجوع')}
      </button>
      <h1 className="text-xl font-bold text-ink">{t('طلباتي')}</h1>
      <div className="mt-4 flex flex-wrap gap-2">
        {Object.entries(ORDER_KINDS).map(([k, cfg]) => (
          <Link key={k} to={cfg.newPath}
            className="inline-flex min-h-11 items-center rounded-lg bg-brand px-4 font-bold text-brand-contrast">
            {t('طلب')} {t(cfg.label)}
          </Link>
        ))}
      </div>
      <div className="mt-4 flex flex-wrap gap-2" role="tablist" aria-label={t('فلترة الطلبات')}>
        {FILTERS.map(([value, label]) => (
          <button key={value} type="button" role="tab"
            aria-selected={filter === value}
            onClick={() => setFilter(value)}
            className={`min-h-11 rounded-full px-4 font-bold ${filter === value
              ? 'bg-brand text-brand-contrast' : 'border border-line'}`}>
            {t(label)}
          </button>
        ))}
      </div>
      <SavedLocation />
      {error ? <p role="alert" className="mt-4 font-bold">{error}</p> : null}
      {orders === null ? (
        <div className="mt-5 space-y-3" aria-hidden="true">
          <div className="sehaty-skeleton h-28" />
          <div className="sehaty-skeleton h-28" />
        </div>
      ) : orders.length ? (
        <div className="mt-5 space-y-3">
          {orders.map((order) => (
            <OrderCard key={`${order.kind}-${order.id}`} order={order} />
          ))}
        </div>
      ) : (
        <p className="mt-5 rounded-2xl bg-surface p-5 text-ink-muted">
          {t('لا طلبات في هذا التصنيف بعد.')}
        </p>
      )}
    </div>
  )
}
