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
    orderApi(token, '/provider/orders')
      .then((data) => setOrders(data.orders || []))
      .catch((err) => setError(err.message))
  }, [token])
  useEffect(load, [load])

  return (
    <div className="mx-auto w-full max-w-3xl px-4 py-6" dir={lang === 'ar' ? 'rtl' : 'ltr'}>
      <h1 className="text-xl font-bold text-ink">{t('طلبات الجهة')}</h1>
      <p className="text-sm text-ink-muted">
        {t('الطلبات المسندة لجهتك فقط — لا وصول عبر الأنواع ولا ملف طبي كامل.')}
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
            <div key={`${order.kind}-${order.id}`}
              onClickCapture={(e) => {
                e.preventDefault()
                setParams({ kind: order.kind, order: String(order.id) })
              }}>
              <OrderCard order={order} />
            </div>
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
