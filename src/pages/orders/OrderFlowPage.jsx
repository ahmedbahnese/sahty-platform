import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useAuth } from '../../contexts/AuthContext'
import { useLanguage } from '../../contexts/LanguageContext'
import { ORDER_KINDS, formatDateTime, money, orderApi } from '../../lib/orderFlow'
import LocationBar from '../../components/LocationBar'
import { loadManualLocation } from '../../lib/location'

const STEPS = ['items', 'provider', 'options', 'questions', 'review']
const STEP_LABELS = {
  items: 'العناصر', provider: 'الجهة', options: 'طريقة التنفيذ',
  questions: 'أسئلة وتحضير', review: 'مراجعة وتأكيد',
}

export default function OrderFlowPage() {
  const { kind } = useParams()
  const { token } = useAuth()
  const { t, lang } = useLanguage()
  const navigate = useNavigate()
  const config = ORDER_KINDS[kind]
  const [step, setStep] = useState(0)
  const [availability, setAvailability] = useState(null)
  const [query, setQuery] = useState('')
  const [results, setResults] = useState([])
  const [hasMore, setHasMore] = useState(false)
  const [searching, setSearching] = useState(false)
  const [items, setItems] = useState([])
  const [manualName, setManualName] = useState('')
  const [reviewMsg, setReviewMsg] = useState('')
  const [providers, setProviders] = useState([])
  const [provider, setProvider] = useState(null)
  const [fulfillment, setFulfillment] = useState('pickup')
  const [address, setAddress] = useState('')
  const [addressDetails, setAddressDetails] = useState('')
  // موقع الطلب: إدخال يدوي (محافظة/مدينة بالكتابة) و/أو تحديد
  // GPS بموافقة — كلاهما يُحفظ مع الطلب في address_snapshot
  const [manualLocation, setManualLocation] = useState(
    () => loadManualLocation() || { governorate: '', city: '' })
  const [coords, setCoords] = useState(null)
  const [savedLocation, setSavedLocation] = useState(null)
  const [useSavedLocation, setUseSavedLocation] = useState(true)
  const [proposed, setProposed] = useState('')
  const [notes, setNotes] = useState('')
  const [questions, setQuestions] = useState([])
  const [answers, setAnswers] = useState({})
  const [kidneyFile, setKidneyFile] = useState(null)
  const [kidneyDate, setKidneyDate] = useState('')
  const [kidneyMsg, setKidneyMsg] = useState('')
  const [quote, setQuote] = useState(null)
  const [patientCeiling, setPatientCeiling] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [success, setSuccess] = useState(null)
  const idempotencyKey = useRef(
    localStorage.getItem(`sahty-order-idem-${kind}`)
    || (() => {
      const key = `web-${Date.now()}-${Math.random().toString(36).slice(2)}`
      localStorage.setItem(`sahty-order-idem-${kind}`, key)
      return key
    })())
  const draftKey = `sahty-order-draft-${kind}`

  // مسودة محلية + خادمية: الدخول يعيد لنفس خدمة/خطوة بلا فقد اختيارات
  useEffect(() => {
    try {
      const saved = JSON.parse(localStorage.getItem(draftKey) || 'null')
      if (saved) {
        setItems(saved.items || [])
        setProvider(saved.provider || null)
        setFulfillment(saved.fulfillment || 'pickup')
        setAddress(saved.address || '')
        setAddressDetails(saved.addressDetails || '')
        if (saved.manualLocation) setManualLocation(saved.manualLocation)
        if (saved.coords) setCoords(saved.coords)
        setProposed(saved.proposed || '')
        setNotes(saved.notes || '')
        setStep(Math.min(saved.step || 0, STEPS.length - 1))
      }
    } catch { /* مسودة تالفة تُتجاهل */ }
    if (!localStorage.getItem(draftKey)) {
      orderApi(token, `/orders/drafts/${kind}`)
        .then((data) => {
          const saved = data.draft?.payload
          if (!saved) return
          setItems(saved.items || [])
          setProvider(saved.provider || null)
          setFulfillment(saved.fulfillment || 'pickup')
          setAddress(saved.address || '')
          setAddressDetails(saved.addressDetails || '')
          if (saved.manualLocation) setManualLocation(saved.manualLocation)
          setProposed(saved.proposed || '')
          setNotes(saved.notes || '')
        }).catch(() => {})
    }
    orderApi(token, '/orders/location')
      .then((data) => setSavedLocation(data.location || null))
      .catch(() => setSavedLocation(null))
    orderApi(token, '/orders/availability')
      .then((data) => setAvailability(data.services?.[kind]))
      .catch(() => setAvailability(null))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [kind, token])

  useEffect(() => {
    const payload = {
      items, provider, fulfillment, address, addressDetails,
      manualLocation, proposed, notes, step,
    }
    // إحداثيات GPS في المسودة المحلية فقط حتى تأكيد الإرسال؛
    // مسودة الخادم بلا إحداثيات خام
    localStorage.setItem(draftKey, JSON.stringify({ ...payload, coords }))
    const timer = setTimeout(() => {
      orderApi(token, `/orders/drafts/${kind}`, {
        method: 'PUT',
        body: JSON.stringify({ step: STEPS[step], payload }),
      }).catch(() => {})
    }, 800)
    return () => clearTimeout(timer)
  }, [items, provider, fulfillment, address, addressDetails,
    manualLocation, coords, proposed, notes, step, kind, token, draftKey])

  // بحث واحد عربي/إنجليزي debounce 300ms، حتى 10 ومزيد
  useEffect(() => {
    if (query.trim().length < 2) { setResults([]); return undefined }
    setSearching(true)
    const timer = setTimeout(() => {
      orderApi(token, `/orders/catalog/${kind}?q=${encodeURIComponent(query.trim())}&limit=10`)
        .then((data) => { setResults(data.items || []); setHasMore(Boolean(data.has_more)) })
        .catch((err) => setError(err.message))
        .finally(() => setSearching(false))
    }, 300)
    return () => clearTimeout(timer)
  }, [query, kind, token])

  const loadMore = async () => {
    const data = await orderApi(
      token,
      `/orders/catalog/${kind}?q=${encodeURIComponent(query.trim())}&limit=10&offset=${results.length}`)
    setResults((prev) => [...prev, ...(data.items || [])])
    setHasMore(Boolean(data.has_more))
  }

  const itemIds = useMemo(
    () => items.filter((i) => i.item_id).map((i) => i.item_id), [items])

  const loadProviders = useCallback(async () => {
    setBusy(true); setError('')
    try {
      const params = new URLSearchParams({
        item_ids: itemIds.join(','), fulfillment,
      })
      if (coords) { params.set('lat', coords.lat); params.set('lng', coords.lng) }
      const data = await orderApi(token, `/orders/providers/${kind}?${params}`)
      setProviders(data.providers || [])
      if (!data.available) setError(data.message || t('لا توجد جهة مسجلة معتمدة تستقبل هذا الطلب حاليًا'))
    } catch (err) { setError(err.message) } finally { setBusy(false) }
  }, [itemIds, fulfillment, coords, kind, token, t])

  useEffect(() => {
    if (step === 1) loadProviders()
  }, [step, loadProviders])

  useEffect(() => {
    if (step !== 3 || kind === 'pharmacy' || !itemIds.length) return
    Promise.all(itemIds.map((id) => orderApi(
      token, `/orders/questions?kind=${kind}&item_id=${id}`)
      .then((d) => d.questions || []).catch(() => [])))
      .then((lists) => setQuestions(lists.flat()))
  }, [step, kind, itemIds, token])

  useEffect(() => {
    if (step !== 4 || !provider) return
    orderApi(token, '/orders/quote', {
      method: 'POST',
      body: JSON.stringify({
        kind, provider_registration_id: provider.registration_id,
        fulfillment, items,
      }),
    }).then(setQuote).catch((err) => setError(err.message))
  }, [step, provider, kind, fulfillment, items, token])

  if (!config) return <p className="p-4">{t('نوع طلب غير معروف.')}</p>

  const unavailable = availability && !availability.available

  const addItem = (entry) => {
    setItems((prev) => {
      const found = prev.find((i) => i.item_id && i.item_id === entry.item_id)
      if (found) {
        return prev.map((i) => (i === found
          ? { ...i, quantity: (i.quantity || 1) + 1 } : i))
      }
      return [...prev, { ...entry, quantity: 1 }]
    })
  }

  const useLocation = () => {
    // إذن بموافقة صريحة عند الضغط فقط؛ يدوي كامل بديل دائم
    if (!navigator.geolocation) {
      setError(t('الموقع غير مدعوم — أدخل العنوان يدويًا.'))
      return
    }
    navigator.geolocation.getCurrentPosition(
      (pos) => setCoords({
        lat: pos.coords.latitude, lng: pos.coords.longitude,
        accuracy: pos.coords.accuracy,
      }),
      () => setError(t('تعذر تحديد الموقع — أدخل العنوان يدويًا.')),
      { enableHighAccuracy: true, timeout: 12000 })
  }

  const next = () => {
    setError('')
    if (step === 0 && !items.length) {
      setError(t('اختر عنصرًا واحدًا على الأقل أولًا.')); return
    }
    if (step === 1 && !provider) {
      setError(t('اختر جهة مسجلة معتمدة أولًا.')); return
    }
    if (step === 2 && fulfillment !== 'pickup' && !address.trim() && !(useSavedLocation && savedLocation?.address)) {
      setError(t('اكتب العنوان أولًا.')); return
    }
    if (step === 3) {
      const missing = questions.find(
        (q) => q.required && !String(answers[q.id] || '').trim())
      if (missing) {
        setError(`${t('أجب عن سؤال ما قبل الفحص')}: ${missing.question_ar}`)
        return
      }
    }
    setStep((s) => Math.min(s + 1, STEPS.length - 1))
  }

  const submit = async () => {
    if (busy) return
    setBusy(true); setError(''); setKidneyMsg('')
    try {
      const data = await orderApi(token, `/orders/${kind}`, {
        method: 'POST',
        body: JSON.stringify({
          confirmed: true,
          idempotency_key: idempotencyKey.current,
          provider_registration_id: provider.registration_id,
          fulfillment, items, notes,
          patient_ceiling_egp: patientCeiling || null,
          location_mode: (useSavedLocation && savedLocation)
            ? 'account' : 'this_order',
          proposed_datetime: proposed || null,
          // الموقع بالتحديد أو الإدخال اليدوي يُحفظ مع الطلب نفسه
          // حتى عند الاستلام/الحضور إن أرفقه المريض بموافقته
          address_snapshot: {
            address, address_details: addressDetails,
            governorate: manualLocation.governorate || '',
            city: manualLocation.city || '',
            place_name: [manualLocation.city,
              manualLocation.governorate].filter(Boolean).join('، '),
            source: coords
              ? (manualLocation.governorate || manualLocation.city
                ? 'gps+manual' : 'gps')
              : 'manual',
            ...(coords ? {
              latitude: coords.lat, longitude: coords.lng,
              accuracy_m: coords.accuracy, consent: true,
            } : {}),
          },
          answers: Object.entries(answers).map(
            ([question_id, answer]) => ({
              question_id: Number(question_id), answer,
            })),
        }),
      })
      // تحليل وظائف الكلى مع الطلب: فشل الرفع لا يكمل الطلب
      // ولا يفقد إدخالك — نفس مفتاح التكرار يعيد نفس الطلب
      // عند إعادة المحاولة فلا يتكرر، والملف يبقى مختارًا.
      if (kind === 'radiology' && kidneyFile) {
        const form = new FormData()
        form.append('file', kidneyFile)
        if (kidneyDate) form.append('test_date', kidneyDate)
        const examId = items.find((i) => i.item_id)?.item_id
        if (examId) form.append('exam_id', String(examId))
        try {
          const up = await orderApi(
            token,
            `/radiology-requests/${data.order.id}/kidney-result`,
            { method: 'POST', body: form })
          setKidneyMsg(up.message || '')
        } catch (err) {
          setError(
            `${t('اتعمل الطلب لكن فشل رفع تحليل وظائف الكلى — الطلب لم يكتمل، وإدخالك وملفك محفوظان هنا. صحّح الملف واضغط تأكيد الإرسال تاني لإعادة الرفع دون تكرار الطلب.')} ${err.message}`)
          return
        }
      }
      localStorage.removeItem(draftKey)
      localStorage.removeItem(`sahty-order-idem-${kind}`)
      setSuccess(data)
    } catch (err) {
      setError(err.message)
    } finally { setBusy(false) }
  }

  if (success) {
    const order = success.order
    return (
      <div className="mx-auto w-full max-w-2xl px-4 py-6" dir={lang === 'ar' ? 'rtl' : 'ltr'}>
        <section className="rounded-2xl border border-line bg-surface p-5" role="status">
          <h1 className="text-xl font-bold text-ink">{t('تم إرسال طلبك')}</h1>
          <dl className="mt-4 space-y-2 text-sm text-ink">
            <div>{t('رقم الطلب')}: <b>{order.order_number}</b></div>
            <div>{t('النوع')}: {t(config.label)}</div>
            <div>{t('الجهة')}: {order.provider?.name}</div>
            <div>{t('وقت الإرسال')}: {formatDateTime(order.submitted_at, lang)}</div>
            <div>{t('الحالة')}: {t(order.status_label_ar)}</div>
            <div>{t('الموعد')}: {order.appointment?.confirmed_datetime
              ? formatDateTime(order.appointment.confirmed_datetime, lang)
              : t('غير مؤكد بعد')}</div>
            <div>{t('الخطوة التالية')}: {t(order.next_step_ar)}</div>
            {order.address_snapshot?.place_name || order.address_snapshot?.address ? (
              <div>{t('الموقع المحفوظ مع الطلب')}: {[order.address_snapshot.place_name, order.address_snapshot.address].filter(Boolean).join(' — ')}</div>
            ) : null}
            {kidneyMsg ? <div>{t(kidneyMsg)}</div> : null}
            <div>
              {success.notification?.notified
                ? t('أُرسل إشعار داخل التطبيق وسُجّل نجاحه.')
                : t('تعذر تأكيد إرسال الإشعار — تابع الطلب يدويًا من طلباتي.')}
            </div>
          </dl>
          <div className="mt-5 flex flex-wrap gap-3">
            <Link className="inline-flex min-h-11 items-center rounded-lg bg-brand px-4 font-bold text-brand-contrast"
              to={`/orders/${kind}/${order.id}`}>{t('متابعة الطلب')}</Link>
            {order.contact?.phone ? (
              <a className="inline-flex min-h-11 items-center rounded-lg border border-line px-4"
                href={`tel:${order.contact.phone}`}>{t('اتصال بالجهة')}</a>
            ) : null}
            <button type="button" onClick={() => navigate('/orders')}
              className="inline-flex min-h-11 items-center rounded-lg border border-line px-4">
              {t('طلباتي')}
            </button>
          </div>
        </section>
      </div>
    )
  }

  return (
    <div className="mx-auto w-full max-w-2xl px-4 py-6" dir={lang === 'ar' ? 'rtl' : 'ltr'}>
      <h1 className="text-xl font-bold text-ink">
        {t('طلب')} {t(config.label)}
      </h1>
      <ol className="mt-4 flex flex-wrap gap-2" aria-label={t('مراحل الطلب')}>
        {STEPS.map((name, index) => (
          <li key={name} aria-current={index === step ? 'step' : undefined}
            className={`rounded-full px-3 py-1.5 text-xs font-bold ${index === step
              ? 'bg-brand text-brand-contrast' : 'bg-surface-2 text-ink-muted'}`}>
            {index + 1}. {t(STEP_LABELS[name])}
          </li>
        ))}
      </ol>

      {unavailable ? (
        <section className="mt-5 rounded-2xl border border-line bg-surface p-5" role="alert">
          <p className="font-bold text-ink">
            {t(availability.message || 'لا توجد جهة مسجلة معتمدة تستقبل هذا الطلب حاليًا')}
          </p>
          <p className="mt-1 text-sm text-ink-muted">
            {t(availability.directory_note_ar || 'الدليل الطبي للتواصل المباشر فقط — لا يستقبل طلبات على صحتي')}
          </p>
          <button type="button" disabled aria-disabled="true"
            className="mt-4 min-h-11 rounded-lg bg-surface-2 px-4 font-bold text-ink-muted">
            {t('الطلب مقفول — لا جهة تستقبل')}
          </button>
          <Link to={config.directory}
            className="ms-3 inline-flex min-h-11 items-center rounded-lg border border-line px-4">
            {t('الدليل الطبي للتواصل فقط')}
          </Link>
        </section>
      ) : null}

      {error ? (
        <p role="alert" className="mt-4 rounded-lg border border-line bg-surface p-3 text-sm font-bold text-ink">
          {error}
        </p>
      ) : null}

      {!unavailable && step === 0 ? (
        <section className="mt-5 space-y-4">
          <label className="block text-sm font-bold text-ink">
            {t('ابحث بالعربية أو الإنجليزية')}
            <input value={query} onChange={(e) => setQuery(e.target.value)}
              className="mt-2 min-h-11 w-full rounded-lg border border-line bg-surface px-3"
              placeholder={t('اكتب حرفين على الأقل')} />
          </label>
          {searching ? (
            <div aria-hidden="true" className="space-y-2">
              <div className="sehaty-skeleton h-12" />
              <div className="sehaty-skeleton h-12" />
            </div>
          ) : null}
          <ul className="space-y-2">
            {results.map((row) => (
              <li key={row.item_id}>
                <button type="button" onClick={() => addItem({
                  item_id: row.item_id,
                  catalog_item_id: row.catalog_item_id || row.item_id,
                  name: lang === 'ar' ? row.name_ar : row.name_en,
                })}
                  className="min-h-11 w-full rounded-lg border border-line bg-surface px-3 text-start">
                  <span className="font-bold text-ink">
                    {lang === 'ar' ? row.name_ar : row.name_en}
                  </span>
                  <span className="block text-xs text-ink-muted">
                    {lang === 'ar' ? row.name_en : row.name_ar}
                    {row.reference_price_note ? ` — ${t(row.reference_price_note)}` : ''}
                  </span>
                </button>
              </li>
            ))}
          </ul>
          {hasMore ? (
            <button type="button" onClick={loadMore}
              className="min-h-11 rounded-lg border border-line px-4">{t('المزيد')}</button>
          ) : null}
          <div className="flex gap-2">
            <input value={manualName} onChange={(e) => setManualName(e.target.value)}
              aria-label={t('عنصر غير موجود في القاموس')}
              placeholder={t('مش لاقي العنصر؟ اكتبه واطلب مراجعته لإضافته للقاموس')}
              className="min-h-11 flex-1 rounded-lg border border-line bg-surface px-3" />
            <button type="button" disabled={!manualName.trim() || busy}
              onClick={async () => {
                setBusy(true); setReviewMsg('')
                try {
                  const data = await orderApi(token, '/orders/catalog-review', {
                    method: 'POST',
                    body: JSON.stringify({
                      kind, proposed_name_ar: manualName.trim(),
                    }),
                  })
                  setReviewMsg(data.message)
                  setManualName('')
                } catch (err) { setReviewMsg(err.message) } finally { setBusy(false) }
              }}
              className="min-h-11 rounded-lg bg-brand px-4 font-bold text-brand-contrast disabled:opacity-50">
              {t('اطلب مراجعته')}
            </button>
          </div>
          {reviewMsg ? <p role="status" className="text-sm text-ink-muted">{reviewMsg}</p> : null}
          <div className="flex flex-wrap gap-2" aria-label={t('العناصر المختارة')}>
            {items.map((item, index) => (
              <span key={index} className="inline-flex items-center gap-2 rounded-full bg-surface-2 px-3 py-2 text-sm">
                {item.name} × {item.quantity || 1}
                {item.manual ? ` (${t('يدوي — مراجعة')})` : ''}
                <button type="button" aria-label={t('حذف')}
                  className="min-h-11 rounded-lg px-2 font-bold"
                  style={{ color: 'var(--danger)' }}
                  onClick={() => setItems(items.filter((_, i) => i !== index))}>{t('حذف')}</button>
              </span>
            ))}
          </div>
        </section>
      ) : null}

      {!unavailable && step === 1 ? (
        <section className="mt-5 space-y-3">
          <h2 className="font-bold text-ink">{t('جهات مسجلة تستقبل الطلب على صحتي')}</h2>
          <p className="text-sm text-ink-muted">{t('الدليل الطبي للتواصل المباشر فقط — لا يستقبل طلبات على صحتي')}</p>
          <button type="button" onClick={useLocation}
            className="min-h-11 rounded-lg border border-line px-4">
            {t('استخدم موقعي لترتيب الأقرب (بموافقتي)')}
          </button>
          {(coords || manualLocation.governorate || manualLocation.city) ? (
            <p className="text-sm text-ink-muted">
              {coords
                ? `${t('موقع محدد بموافقتك بدقة تقريبية')} ${Math.round(coords.accuracy)} ${t('متر')}`
                : ''}
              {manualLocation.city || manualLocation.governorate
                ? ` ${[manualLocation.city, manualLocation.governorate].filter(Boolean).join('، ')}`
                : ''}
              {' — '}{t('يُحفظ موقعك مع الطلب عند تأكيد الإرسال، ويمكنك حذفه من خطوة طريقة التنفيذ.')}
            </p>
          ) : null}
          {busy ? <div className="sehaty-skeleton h-16" aria-hidden="true" /> : null}
          {providers.map((row) => (
            <button key={row.registration_id} type="button"
              onClick={() => setProvider(row)}
              aria-pressed={provider?.registration_id === row.registration_id}
              className={`block min-h-11 w-full rounded-xl border p-4 text-start ${provider?.registration_id === row.registration_id
                ? 'border-brand bg-surface' : 'border-line bg-surface'}`}>
              <span className="font-bold text-ink">{row.name}</span>
              <span className="block text-sm text-ink-muted">
                {[row.city, row.address].filter(Boolean).join(' — ')}
                {row.distance_km != null ? ` — ${row.distance_km} ${t('كم')}` : ''}
              </span>
              <span className="block text-sm text-ink-muted">
                {Object.values(row.item_prices || {}).filter((v) => v != null).length
                  ? `${t('أسعار الجهة المعلنة')}: ${Object.values(row.item_prices).map(money).join('، ')}`
                  : t('السعر يحدد عند الطلب — تؤكده الجهة')}
                {row.home_service ? ` — ${t('خدمة منزلية/توصيل متاحة')}` : ''}
              </span>
            </button>
          ))}
          {!busy && !providers.length ? (
            <p role="alert" className="rounded-lg bg-surface p-4 font-bold">
              {t('لا توجد جهة مسجلة معتمدة تستقبل هذا الطلب حاليًا')}
              <span className="mt-1 block text-sm font-normal text-ink-muted">{t('الدليل الطبي للتواصل المباشر فقط — لا يستقبل طلبات على صحتي')}</span>
            </p>
          ) : null}
        </section>
      ) : null}

      {!unavailable && step === 2 ? (
        <section className="mt-5 space-y-4">
          <fieldset>
            <legend className="font-bold text-ink">{t('طريقة التنفيذ')}</legend>
            <div className="mt-2 flex flex-wrap gap-2">
              {(kind === 'pharmacy'
                ? [['pickup', 'استلام من الصيدلية'], ['delivery', 'توصيل']]
                : [['pickup', 'حضور للجهة'], ['home', kind === 'lab' ? 'سحب منزلي إن متاح' : 'خدمة منزلية إن متاحة']]
              ).map(([value, label]) => (
                <button key={value} type="button" aria-pressed={fulfillment === value}
                  onClick={() => setFulfillment(value)}
                  className={`min-h-11 rounded-lg px-4 font-bold ${fulfillment === value
                    ? 'bg-brand text-brand-contrast' : 'border border-line'}`}>
                  {t(label)}
                </button>
              ))}
            </div>
          </fieldset>
          <div className="space-y-3 rounded-2xl border border-line bg-surface p-4">
            <h2 className="font-bold text-ink">{t('موقع الطلب')}</h2>
            <p className="text-sm text-ink-muted">
              {t('موقع حسابك المحفوظ هو الافتراضي. لو كتبت عنوانًا مختلفًا فهو لهذا الطلب فقط ولا يغيّر موقع حسابك.')}
            </p>
            {savedLocation ? (
              <label className="flex min-h-11 items-center gap-2 text-sm font-bold text-ink">
                <input type="checkbox" checked={useSavedLocation}
                  onChange={(e) => setUseSavedLocation(e.target.checked)} />
                {t('استخدم موقع حسابي المحفوظ')}: {[savedLocation.city, savedLocation.governorate, savedLocation.address].filter(Boolean).join(' — ')}
              </label>
            ) : null}
            <LocationBar showManual
              onCoords={(best) => setCoords(best)}
              onManual={(next) => setManualLocation(next)} />
            {coords ? (
              <div className="flex flex-wrap items-center gap-2">
                <p className="text-sm font-bold text-ink">
                  {t('تم تحديد الموقع بدقة تقريبية')} {Math.round(coords.accuracy)} {t('متر')}
                  {' — '}{t('سيُحفظ مع الطلب بموافقتك.')}
                </p>
                <button type="button" onClick={() => setCoords(null)}
                  className="min-h-11 rounded-lg border border-line px-3 text-sm font-bold"
                  style={{ color: 'var(--danger)' }}>
                  {t('حذف موقعي المحدد')}
                </button>
              </div>
            ) : null}
            <label className="block text-sm font-bold">
              {fulfillment !== 'pickup'
                ? t('العنوان (لازم للجهة فقط)')
                : t('العنوان (اختياري عند الاستلام أو الحضور)')}
              <input value={address} onChange={(e) => setAddress(e.target.value)}
                className="mt-2 min-h-11 w-full rounded-lg border border-line bg-surface px-3" />
            </label>
            <label className="block text-sm font-bold">
              {t('تفاصيل العنوان')}
              <input value={addressDetails}
                onChange={(e) => setAddressDetails(e.target.value)}
                className="mt-2 min-h-11 w-full rounded-lg border border-line bg-surface px-3" />
            </label>
          </div>
          {kind !== 'pharmacy' ? (
            <label className="block text-sm font-bold">
              {t('موعد مقترح (غير مؤكد حتى تؤكده الجهة)')}
              <input type="datetime-local" lang={lang === 'ar' ? 'ar-EG' : 'en'}
                value={proposed} onChange={(e) => setProposed(e.target.value)}
                className="mt-2 min-h-11 w-full rounded-lg border border-line bg-surface px-3" />
            </label>
          ) : null}
          <label className="block text-sm font-bold">
            {t('ملاحظات للجهة')}
            <textarea value={notes} onChange={(e) => setNotes(e.target.value)}
              className="mt-2 w-full rounded-lg border border-line bg-surface px-3 py-2" rows={3} />
          </label>
        </section>
      ) : null}

      {!unavailable && step === 3 ? (
        <section className="mt-5 space-y-4">
          <p className="rounded-lg bg-surface p-4 text-sm text-ink">
            {t('تعليمات التحضير النهائية تؤكدها الجهة قبل الموعد — لا تعتمد صيامًا أو إيقاف دواء دونها. إجاباتك تراجعها الجهة، ولا قرار آلي بالتشخيص أو الصبغة أو التخدير.')}
          </p>
          {kind === 'pharmacy' ? (
            <p className="text-sm text-ink-muted">
              {t('توافر الدواء تؤكده الصيدلية عند المراجعة. يمكنك إرفاق الروشتة من تفاصيل الطلب بعد الإرسال.')}
            </p>
          ) : null}
          {kind === 'radiology' && questions.some(
            (q) => q.code === 'contrast_kidney'
              || (q.question_ar || '').includes('مرض بالكلى')) ? (
            <div className="space-y-2 rounded-lg border border-line bg-surface p-4">
              <p className="font-bold text-ink">
                {t('ارفع تحليل وظائف الكلى مع الطلب (اختياري الآن، وقد يطلبه المركز قبل تأكيد الموعد)')}
              </p>
              <p className="break-words text-sm text-ink-muted">
                {t('الصورة تُحفظ مضغوطة دون فقد بياناتها في تخزين خاص، ويراها مركز طلبك فقط برابط مؤقت بعد صلاحية. الرفع وحده ليس اعتمادًا — يراجعه مختص المركز، ولا تأكيد موعد قبل مراجعته عند اشتراط البروتوكول. PDF أو JPG أو PNG أو WebP حتى 10MB.')}
              </p>
              <label className="inline-flex min-h-11 cursor-pointer items-center rounded-lg border border-line px-4 font-bold">
                {kidneyFile ? kidneyFile.name
                  : t('اختر ملف تحليل وظائف الكلى')}
                <input type="file" className="hidden"
                  accept=".pdf,.jpg,.jpeg,.png,.webp"
                  onChange={(e) => setKidneyFile(
                    e.target.files?.[0] || null)} />
              </label>
              {kidneyFile ? (
                <button type="button"
                  onClick={() => setKidneyFile(null)}
                  className="ms-2 min-h-11 rounded-lg border border-line px-3 font-bold">
                  {t('حذف الملف')}
                </button>
              ) : null}
              <label className="block text-sm font-bold">
                {t('تاريخ تحليل وظائف الكلى')}
                <input type="date" value={kidneyDate}
                  onChange={(e) => setKidneyDate(e.target.value)}
                  className="mt-1 block min-h-11 rounded-lg border border-line bg-surface px-3" />
              </label>
            </div>
          ) : null}
          {questions.map((q) => (
            <label key={q.id} className="block text-sm font-bold text-ink">
              {q.question_ar}{q.required ? ' *' : ''}
              {Array.isArray(q.options) && q.options.length ? (
                <select value={answers[q.id] || ''}
                  onChange={(e) => setAnswers({ ...answers, [q.id]: e.target.value })}
                  className="mt-2 min-h-11 w-full rounded-lg border border-line bg-surface px-3">
                  <option value="">{t('اختر')}</option>
                  {q.options.map((option) => (
                    <option key={option} value={option}>{option}</option>
                  ))}
                </select>
              ) : (
                <input value={answers[q.id] || ''}
                  onChange={(e) => setAnswers({ ...answers, [q.id]: e.target.value })}
                  className="mt-2 min-h-11 w-full rounded-lg border border-line bg-surface px-3" />
              )}
            </label>
          ))}
        </section>
      ) : null}

      {!unavailable && step === 4 ? (
        <section className="mt-5 rounded-2xl border border-line bg-surface p-5">
          <h2 className="font-bold text-ink">{t('راجع قبل تأكيد الإرسال')}</h2>
          {!quote ? <div className="sehaty-skeleton mt-4 h-24" aria-hidden="true" /> : (
            <div className="mt-4 space-y-2 text-sm text-ink">
              <p>{t('الجهة')}: <b>{quote.provider?.name}</b></p>
              {(quote.price?.breakdown?.items || []).map((line, index) => (
                <p key={index}>
                  {line.name} × {line.quantity} — {money(line.unit_price_egp)}
                  {line.manual ? ` (${t('يدوي — يحتاج مراجعة وسعر من الجهة')})` : ''}
                </p>
              ))}
              <p>{t('المجموع الفرعي')}: {money(quote.price?.breakdown?.subtotal_egp)}</p>
              <p>{t('رسوم خدمة')}: {money(quote.price?.breakdown?.service_fee_egp)}</p>
              <p>{t('رسوم توصيل/منزلي')}: {money(quote.price?.breakdown?.delivery_fee_egp)}</p>
              <p className="text-base font-bold">
                {t('الإجمالي')}: {money(quote.price?.breakdown?.total_egp)}
              </p>
              {quote.price?.price_summary?.provider_ceiling_egp != null ? (
                <p>{t('سقف سعر الجهة المعلن')}: {money(quote.price.price_summary.provider_ceiling_egp)}</p>
              ) : (
                <p className="font-bold">{t('السعر بعد قبول الجهة — اكتب حدك الأقصى')}</p>
              )}
              <label className="block font-bold">
                {t('حدك الأقصى للسعر بالجنيه (اختياري إن السعر معلن)')}
                <input type="number" min="1" inputMode="decimal"
                  value={patientCeiling}
                  onChange={(e) => setPatientCeiling(e.target.value)}
                  className="mt-1 block min-h-11 w-full rounded-lg border border-line bg-surface px-3" />
              </label>
              <p className="text-ink-muted">
                {t('أي سعر فوق حدك الأقصى لن يُنفذ إلا بموافقتك الصريحة.')}
              </p>
              <p className="text-ink-muted">{t(quote.note)}</p>
              <p>{t('الموعد')}: {proposed
                ? `${formatDateTime(proposed, lang)} (${t('مقترح غير مؤكد')})`
                : t('لم يُحدد — تؤكده الجهة')}</p>
              {(manualLocation.city || manualLocation.governorate) ? (
                <p>{t('الموقع اليدوي المحفوظ مع الطلب')}: {[manualLocation.city, manualLocation.governorate].filter(Boolean).join('، ')}</p>
              ) : null}
              {coords ? (
                <p>{t('موقع محدد بموافقتك يُحفظ مع الطلب بدقة تقريبية')} {Math.round(coords.accuracy)} {t('متر')}</p>
              ) : null}
              {address ? <p>{t('العنوان')}: {address}{addressDetails ? ` — ${addressDetails}` : ''}</p> : null}
              {kind === 'radiology' && kidneyFile ? (
                <p>{t('تحليل وظائف الكلى المرفق مع الطلب')}: {kidneyFile.name}</p>
              ) : null}
              <p className="text-ink-muted">
                {t('تعليمات التحضير النهائية من الجهة. لن يُرسل الطلب قبل ضغط تأكيد الإرسال.')}
              </p>
            </div>
          )}
          <button type="button" disabled={busy || !quote} onClick={submit}
            className="mt-5 min-h-11 w-full rounded-lg bg-brand px-4 font-bold text-brand-contrast disabled:opacity-50">
            {busy ? t('جارٍ الإرسال…') : t('تأكيد إرسال الطلب')}
          </button>
        </section>
      ) : null}

      {!unavailable ? (
        <nav className="mt-6 flex justify-between gap-3">
          <button type="button" disabled={step === 0}
            onClick={() => setStep((s) => Math.max(0, s - 1))}
            className="min-h-11 rounded-lg border border-line px-4 disabled:opacity-40">
            {t('السابق')}
          </button>
          {step < STEPS.length - 1 ? (
            <button type="button" onClick={next}
              className="min-h-11 rounded-lg bg-brand px-5 font-bold text-brand-contrast">
              {t('التالي')}
            </button>
          ) : null}
        </nav>
      ) : null}
    </div>
  )
}
