import { useCallback, useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useAuth } from '../../contexts/AuthContext'
import { useLanguage } from '../../contexts/LanguageContext'
import { orderApi } from '../../lib/orderFlow'
import { OrderCard, OrderDetail } from './MyOrdersPage'

/** لوحة /provider/orders فوق /provider: المسند لجهتي فقط. */
export default function ProviderOrdersPage() {
  const { token } = useAuth()
  const { t, lang } = useLanguage()
  const [params, setParams] = useSearchParams()
  const [orders, setOrders] = useState(null)
  const [error, setError] = useState('')
  const selectedKind = params.get('kind')
  const selectedId = params.get('order')

  const load = useCallback(() => {
    orderApi(token, '/provider/inbox')
      .then((data) => setOrders(data.items || data.orders || []))
      .catch((err) => setError(err.message))
  }, [token])
  useEffect(load, [load])

  return (
    <div className="mx-auto w-full max-w-3xl px-4 py-6" dir={lang === 'ar' ? 'rtl' : 'ltr'}>
      <h1 className="text-xl font-bold text-ink">{t('صندوق الاستقبال')}</h1>
      <p className="text-sm text-ink-muted">
        {t('كل ما تستقبله في مكان واحد حسب طريقة استقبال خدمتك — لا وصول عبر الأنواع ولا ملف طبي كامل.')}
      </p>
      {error ? <p role="alert" className="mt-4 font-bold">{error}</p> : null}
      {selectedKind && selectedId ? (
        <div className="mt-5">
          <button type="button" onClick={() => setParams({})}
            className="mb-4 min-h-11 font-bold">{t('← كل الطلبات')}</button>
          <OrderDetail kind={selectedKind} id={selectedId}
            providerMode onChanged={load} />
        </div>
      ) : orders === null ? (
        <div className="mt-5 space-y-3" aria-hidden="true">
          <div className="sehaty-skeleton h-28" />
          <div className="sehaty-skeleton h-28" />
        </div>
      ) : orders.length ? (
        <div className="mt-5 space-y-3">
          {orders.map((order) => (
            ['appointment', 'hospital_request', 'consultation', 'blood_request'].includes(order.kind) ? (
              <article key={`${order.kind}-${order.id}`}
                className="rounded-2xl bg-surface p-5">
                <div className="flex flex-wrap items-center gap-2">
                  <strong>{order.order_number}</strong>
                  <span>{t(order.acceptance_mode_label_ar || '')}</span>
                  <span>{t(order.status_label_ar || '')}</span>
                </div>
                {order.kind === 'appointment' ? (
                  <p>{order.patient_name} — {order.scheduled_at?.slice(0, 16).replace('T', ' ')}</p>
                ) : <p>{order.patient_name} — {t(order.title || '')}</p>}
                {order.receipt?.received_at ? (
                  <p className="text-sm text-ink-muted">{t('استُلم')}: {order.receipt.received_at.slice(0, 16).replace('T', ' ')}</p>
                ) : null}
                {order.kind === 'appointment' && ['scheduled', 'confirmed'].includes(order.status) ? (
                  <AlternativeForm order={order} token={token} t={t} onChanged={load} />
                ) : null}
              </article>
            ) : (
            <div key={`${order.kind}-${order.id}`}
              onClickCapture={(e) => {
                e.preventDefault()
                setParams({ kind: order.kind, order: String(order.id) })
              }}>
              <OrderCard order={order} />
              <p className="px-2 text-sm text-ink-muted">
                {t(order.acceptance_mode_label_ar || '')}
                {order.receipt?.received_at ? ` — ${t('استُلم')}: ${order.receipt.received_at.slice(0, 16).replace('T', ' ')}` : ''}
              </p>
            </div>
            )
          ))}
        </div>
      ) : (
        <p className="mt-5 rounded-2xl bg-surface p-5 text-ink-muted">
          {t('لا طلبات مسندة لجهتك بعد.')}
        </p>
      )}
    </div>
  )
}


function AlternativeForm({ order, token, t, onChanged }) {
  const [when, setWhen] = useState('')
  const [msg, setMsg] = useState('')
  const send = async () => {
    setMsg('')
    try {
      const res = await fetch(`/api/appointments/${order.id}/propose-alternative`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
        body: JSON.stringify({ alternative_date: when }),
      })
      const data = await res.json().catch(() => ({}))
      if (!res.ok) throw new Error(data.message || t('تعذر إرسال البديل.'))
      setMsg(data.message); onChanged()
    } catch (err) { setMsg(err.message) }
  }
  return (
    <div className="mt-3 flex flex-wrap items-center gap-2">
      <label>{t('اقترح ميعادًا بديلًا')}
        <input type="datetime-local" value={when}
          onChange={(e) => setWhen(e.target.value)} className="mx-2 min-h-11" />
      </label>
      <button type="button" onClick={send} disabled={!when}
        className="min-h-11 font-bold">{t('إرسال البديل للمريض')}</button>
      {order.alternative_status === 'pending' ? (
        <span>{t('بانتظار موافقة المريض على البديل')}</span>) : null}
      {msg ? <span role="status">{msg}</span> : null}
    </div>
  )
}
