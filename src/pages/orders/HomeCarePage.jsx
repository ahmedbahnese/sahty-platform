import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '../../contexts/AuthContext'
import { useLanguage } from '../../contexts/LanguageContext'
import { formatDateTime, money, orderApi } from '../../lib/orderFlow'
import { getAccuratePosition } from '../../lib/location'
import ProviderDocumentsField, {
  appendProviderDocuments, providerDocumentError,
} from '../../components/ProviderDocumentsField'

const CATEGORIES = [
  ['home_visit', 'زيارة تمريضية منزلية'],
  ['home_care_stay', 'تمريض منزلي — إقامة'],
  ['care_task', 'إجراء تمريضي منزلي'],
  ['other', 'خدمة رعاية منزلية أخرى'],
]

/** إنشاء طلب رعاية منزلية: مباشر لمقدم بعينه أو مفتوح لعروض
 * مغطّي المنطقة. العنوان التفصيلي والتواصل بعد قبول عرض فقط. */
export default function HomeCareOrderPage() {
  const { token, user } = useAuth()
  const { t, lang } = useLanguage()
  const navigate = useNavigate()
  const [mode, setMode] = useState('open')
  const [category, setCategory] = useState('home_visit')
  const [area, setArea] = useState('')
  const [governorate, setGovernorate] = useState('')
  const [city, setCity] = useState('')
  const [geoOptions, setGeoOptions] = useState(null)
  const [coords, setCoords] = useState(null)
  const [locating, setLocating] = useState(false)
  const [address, setAddress] = useState('')
  const [savedLocation, setSavedLocation] = useState(null)
  const [useSavedLocation, setUseSavedLocation] = useState(true)
  const [description, setDescription] = useState('')
  const [scheduledAt, setScheduledAt] = useState('')
  const [validity, setValidity] = useState(48)
  const [patientPrice, setPatientPrice] = useState('')
  const [patientPriceNote, setPatientPriceNote] = useState('')
  const [providers, setProviders] = useState(null)
  const [selected, setSelected] = useState(null)
  // بحث اختيار الممرض بالكتابة: اسم الممرض أو محافظة/مدينة تغطيته
  const [nurseQuery, setNurseQuery] = useState('')
  const [availability, setAvailability] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [success, setSuccess] = useState(null)
  const [nurseApplyOpen, setNurseApplyOpen] = useState(false)
  const [nurseApplyForm, setNurseApplyForm] = useState({
    full_name: '', qualification: '',
  })
  const [nurseApplyFiles, setNurseApplyFiles] = useState({})
  const [nurseApplyError, setNurseApplyError] = useState('')
  const [nurseApplySuccess, setNurseApplySuccess] = useState('')
  const [nurseApplyBusy, setNurseApplyBusy] = useState(false)
  const idem = useRef(`web-hc-${Date.now()}-${Math.random()
    .toString(36).slice(2)}`)

  useEffect(() => {
    orderApi(token, '/orders/home_care/coverage-options')
      .then(setGeoOptions).catch(() => setGeoOptions(null))
  }, [token])

  useEffect(() => {
    orderApi(token, '/orders/location').then((d) => {
      const loc = d.location || null
      setSavedLocation(loc)
      if (loc) {
        setGovernorate((v) => v || loc.governorate || '')
        setCity((v) => v || loc.city || '')
        setAddress((v) => v || loc.address || '')
      }
    }).catch(() => setSavedLocation(null))
  }, [token])

  useEffect(() => {
    orderApi(token, '/orders/availability')
      .then((d) => setAvailability(d.services?.home_care))
      .catch(() => setAvailability(null))
  }, [token])

  // المحافظة/المدينة كتابة باقتراحات القائمة المغلقة: لا تُرسل
  // للمطابقة إلا قيمة كاملة من الاقتراحات (الخادم يطابق مغلقًا)
  const governorateExact = Boolean(geoOptions?.governorates
    ?.includes(governorate))
  const cityExact = Boolean(governorateExact
    && geoOptions?.cities_by_governorate?.[governorate]?.includes(city))

  const loadProviders = useCallback(() => {
    const params = new URLSearchParams({ category })
    if (nurseQuery.trim()) params.set('q', nurseQuery.trim())
    if (governorateExact) params.set('governorate', governorate)
    if (cityExact) params.set('city', city)
    if (coords) {
      params.set('lat', coords.latitude)
      params.set('lng', coords.longitude)
    }
    orderApi(token, `/orders/providers/home_care?${params}`)
      .then((d) => {
        setProviders(d.providers || [])
        if (!d.available) setError(d.message || '')
      })
      .catch((err) => { setProviders([]); setError(err.message) })
  }, [token, category, nurseQuery, governorate, city,
    governorateExact, cityExact, coords])

  useEffect(() => {
    if (mode !== 'direct') return undefined
    // كتابة البحث/المحافظة: انتظار قصير حتى لا طلب مع كل حرف
    const timer = setTimeout(loadProviders, 300)
    return () => clearTimeout(timer)
  }, [mode, loadProviders])

  const locateMe = () => {
    if (!navigator.geolocation) {
      setError(t('المتصفح لا يدعم تحديد الموقع — اختر محافظتك ومدينتك يدويًا.'))
      return
    }
    setLocating(true)
    getAccuratePosition()
      .then((best) => {
        setCoords({
          latitude: best.lat, longitude: best.lng,
          accuracy_m: best.accuracy,
        })
      })
      .catch(() => {
        setError(t('تعذر تحديد موقعك — يمكنك المتابعة بالمحافظة والمدينة فقط.'))
      })
      .finally(() => setLocating(false))
  }

  const submit = async () => {
    if (busy) return
    setBusy(true); setError('')
    try {
      const data = await orderApi(token, '/orders/home_care', {
        method: 'POST',
        body: JSON.stringify({
          confirmed: true, idempotency_key: idem.current,
          dispatch_mode: mode, service_category: category,
          location_mode: (useSavedLocation && savedLocation)
            ? 'account' : 'this_order',
          governorate, city,
          area_label: area.trim() || `${city}، ${governorate}`,
          address_snapshot: {
            address: address.trim(),
            governorate, city,
            source: coords ? 'gps+manual' : 'manual',
            ...(coords ? { ...coords, consent: true } : {}),
          },
          description: description.trim(),
          scheduled_at: scheduledAt || null,
          offer_validity_hours: Number(validity) || 48,
          patient_price_amount: patientPrice
            ? Number(patientPrice) : null,
          patient_price_currency: 'EGP',
          patient_price_note: patientPriceNote.trim() || null,
          requested_nurse_id: selected?.provider_user_id || null,
          provider_service_id: selected?.service_id || null,
        }),
      })
      setSuccess(data)
    } catch (err) { setError(err.message) } finally { setBusy(false) }
  }


  const submitNurseApply = async (event) => {
    event.preventDefault()
    if (nurseApplyBusy) return
    setNurseApplyError(''); setNurseApplySuccess('')
    if (!nurseApplyForm.full_name.trim()
      || !nurseApplyForm.qualification.trim()) {
      setNurseApplyError(t('الاسم الكامل والمؤهل التمريضي مطلوبان'))
      return
    }
    const docError = providerDocumentError(nurseApplyFiles)
    if (docError) { setNurseApplyError(t(docError)); return }
    setNurseApplyBusy(true)
    try {
      const body = new FormData()
      body.append('full_name', nurseApplyForm.full_name.trim())
      body.append('qualification', nurseApplyForm.qualification.trim())
      appendProviderDocuments(body, nurseApplyFiles)
      const response = await fetch('/api/nursing/role-request', {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` },
        body,
      })
      const data = await response.json().catch(() => ({}))
      if (!response.ok) {
        throw new Error(data.message || t('تعذر إرسال طلب التمريض'))
      }
      setNurseApplySuccess(t(data.message
        || 'تم إرسال طلب التسجيل كممرض بنجاح'))
    } catch (err) {
      setNurseApplyError(err.message || t('تعذر إرسال طلب التمريض'))
    } finally { setNurseApplyBusy(false) }
  }

  const locked = availability && !availability.available
  const canSubmit = !locked && governorateExact && cityExact
    && address.trim()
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
        <div role="alert" className="mt-4 rounded-lg bg-surface p-4">
          <p className="font-bold">
            {t(availability.message || 'لا توجد جهة مسجلة معتمدة تستقبل هذا الطلب حاليًا')}
          </p>
          <p className="mt-1 text-sm text-ink-muted">
            {t(availability.directory_note_ar || 'الدليل الطبي للتواصل المباشر فقط — لا يستقبل طلبات على صحتي')}
          </p>
          <button type="button" disabled aria-disabled="true"
            className="mt-3 min-h-11 rounded-lg bg-surface-2 px-4 font-bold text-ink-muted">
            {t('الطلب مقفول — لا جهة تستقبل')}
          </button>
        </div>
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
        {savedLocation ? (
          <label className="flex min-h-11 items-center gap-2 text-sm font-bold text-ink">
            <input type="checkbox" checked={useSavedLocation}
              onChange={(e) => setUseSavedLocation(e.target.checked)} />
            {t('استخدم موقع حسابي المحفوظ (الافتراضي) — إلغاء التأشير يعني عنوانًا لهذا الطلب فقط')}
          </label>
        ) : null}
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="block min-w-0 text-sm font-bold">
            {t('المحافظة')}
            <input type="text" list="home-care-governorates"
              value={governorate}
              onChange={(e) => {
                setGovernorate(e.target.value)
                if (!geoOptions?.cities_by_governorate
                  ?.[e.target.value]?.includes(city)) setCity('')
                setSelected(null)
              }}
              placeholder={t('اكتب المحافظة…')}
              aria-label={t('المحافظة')}
              autoComplete="address-level1"
              className="mt-1 min-h-11 w-full rounded-lg border border-line bg-surface px-3" />
            <datalist id="home-care-governorates">
              {(geoOptions?.governorates || []).map((gov) => (
                <option key={gov} value={gov} />
              ))}
            </datalist>
          </label>
          <label className="block min-w-0 text-sm font-bold">
            {t('المدينة')}
            <input type="text" list="home-care-cities"
              value={city}
              onChange={(e) => {
                setCity(e.target.value)
                setSelected(null)
              }}
              placeholder={t('اكتب المدينة…')}
              aria-label={t('المدينة')}
              autoComplete="address-level2"
              className="mt-1 min-h-11 w-full rounded-lg border border-line bg-surface px-3" />
            <datalist id="home-care-cities">
              {(geoOptions?.cities_by_governorate?.[governorate]
                || []).map((value) => (
                  <option key={value} value={value} />
                ))}
            </datalist>
          </label>
        </div>
        {((governorate && !governorateExact)
          || (city && governorateExact && !cityExact)) ? (
          <p className="text-sm font-bold" style={{ color: 'var(--warning)' }}>
            {t('اكتب واختر المحافظة والمدينة من الاقتراحات — مطابقة تغطية الممرضين تتم بقائمة محافظات ومدن محددة.')}
          </p>
        ) : null}
        <label className="block text-sm font-bold">
          {t('حي أو منطقة عامة (اختياري، تظهر للمقدمين قبل القبول)')}
          <input value={area} onChange={(e) => setArea(e.target.value)}
            placeholder={t('مثال: مدينة نصر')}
            className="mt-1 min-h-11 w-full rounded-lg border border-line bg-surface px-3" />
        </label>
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" onClick={locateMe}
            className="min-h-11 rounded-lg border border-line px-4 font-bold">
            {locating ? t('جارٍ تحديد الموقع…')
              : t('استخدم موقعي الحالي بموافقتي')}
          </button>
          {coords ? (
            <>
              <span className="text-sm font-bold">
                {t('تم تحديد موقعك بموافقتك — تُحسب المسافة خادميًا ولا تظهر إحداثياتك للمقدمين.')}
              </span>
              <button type="button" onClick={() => setCoords(null)}
                className="min-h-11 rounded-lg border border-line px-3 font-bold">
                {t('حذف موقعي')}
              </button>
            </>
          ) : (
            <span className="text-sm text-ink-muted">
              {t('الموقع اختياري: بدونه المطابقة بالمحافظة والمدينة فقط ولا مسافة محسوبة.')}
            </span>
          )}
        </div>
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
            <label className="block text-sm font-bold">
              {t('اختر الممرض — ابحث بالاسم أو المحافظة')}
              <input type="search" value={nurseQuery}
                onChange={(e) => {
                  setNurseQuery(e.target.value); setSelected(null)
                }}
                placeholder={t('اكتب اسم الممرض أو محافظته…')}
                aria-label={t('ابحث باسم الممرض أو المحافظة')}
                className="mt-1 min-h-11 w-full rounded-lg border border-line bg-surface px-3" />
            </label>
            {nurseQuery.trim() ? (
              <button type="button"
                onClick={() => { setNurseQuery(''); setSelected(null) }}
                className="min-h-11 rounded-lg border border-line px-3 text-sm font-bold"
                style={{ color: 'var(--danger)' }}>
                {t('حذف البحث')}
              </button>
            ) : null}
            {(providers || []).map((provider) => (
              <div key={provider.provider_user_id}
                className="rounded-lg border border-line p-3">
                <p className="font-bold text-ink">
                  {provider.name}
                  {provider.rating_summary?.count
                    ? ` — ${provider.rating_summary.average} (${provider.rating_summary.count})`
                    : ''}
                </p>
                <p className="break-words text-sm text-ink-muted">
                  {(provider.coverage || []).map((row) => (
                    `${row.city}، ${row.governorate}`
                    + (row.radius_km
                      ? ` (${t('نطاق')} ${row.radius_km} ${t('كم')})`
                      : ''))).join(' — ')
                    || (provider.service_areas || []).join('، ')}
                </p>
                <p className="break-words text-sm text-ink-muted">
                  {t(provider.distance_label_ar || '')}
                  {provider.eta
                    ? ` ${t(provider.eta.eta_label_ar)}` : ''}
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
                {nurseQuery.trim()
                  ? t('لا ممرض مطابق لبحثك بالاسم أو المحافظة حاليًا — جرّب كتابة أخرى أو احذف البحث.')
                  : t('لا مقدم معتمد يقدم هذه الخدمة حاليًا.')}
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
        <div className="space-y-2 rounded-lg border border-line p-3">
          <p className="text-sm font-bold">
            {t('سعرك (اختياري) — سعر تقديري قابل للتفاوض، والنهائي بعرض تقبله أنت')}
          </p>
          <div className="flex flex-wrap gap-2">
            <input type="number" min="1" value={patientPrice}
              onChange={(e) => setPatientPrice(e.target.value)}
              placeholder={t('سعرك بالجنيه (اختياري)')}
              aria-label={t('سعرك بالجنيه اختياري')}
              className="min-h-11 rounded-lg border border-line bg-surface px-3" />
            <input value={patientPriceNote}
              onChange={(e) => setPatientPriceNote(e.target.value)}
              placeholder={t('ملاحظة عن السعر (اختياري)')}
              aria-label={t('ملاحظة عن السعر')}
              className="min-h-11 flex-1 rounded-lg border border-line bg-surface px-3" />
          </div>
          <p className="text-sm text-ink-muted">
            {t('المقدم يقدر يقبل سعرك كما هو أو يقترح سعر تاني بسبب — ولو سبته فارغًا هيقدم عرضه بسعره.')}
          </p>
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

      {user?.user_type !== 'nurse' ? (
        <section className="mt-6 rounded-2xl border border-line bg-surface p-5 text-center">
          <h2 className="text-lg font-bold text-ink">
            {t('هل تريد تقديم خدمات التمريض؟')}
          </h2>
          <p className="mt-1 text-sm text-ink-muted">
            {t('أرسل مؤهلاتك من حسابك الحالي، وسيبقى دور المريض فعالًا حتى الاعتماد.')}
          </p>
          <button type="button"
            onClick={() => {
              if (!token) { navigate('/login'); return }
              setNurseApplyForm((form) => ({
                ...form,
                full_name: form.full_name || user?.full_name
                  || user?.name || '',
              }))
              setNurseApplyError(''); setNurseApplySuccess('')
              setNurseApplyOpen(true)
            }}
            className="mt-4 min-h-11 rounded-lg bg-brand px-6 font-bold text-brand-contrast">
            {t('تقديم طلب')}
          </button>
        </section>
      ) : null}

      {nurseApplyOpen ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-3"
          role="dialog" aria-modal="true"
          aria-label={t('هل تريد تقديم خدمات التمريض؟')}
          onClick={() => setNurseApplyOpen(false)}>
          <form onSubmit={submitNurseApply}
            onClick={(event) => event.stopPropagation()}
            className="max-h-[92vh] w-full max-w-lg overflow-y-auto rounded-2xl border border-line bg-surface p-5 shadow-xl">
            <div className="mb-4 flex items-start justify-between gap-3">
              <h2 className="text-lg font-bold text-ink">
                {t('هل تريد تقديم خدمات التمريض؟')}
              </h2>
              <button type="button" onClick={() => setNurseApplyOpen(false)}
                className="min-h-11 shrink-0 rounded-lg border border-line px-3 font-bold text-ink">
                {t('إغلاق')}
              </button>
            </div>
            {nurseApplySuccess ? (
              <div className="space-y-4 text-center">
                <p role="status" className="rounded-lg bg-surface-2 p-4 font-bold text-ink">
                  {nurseApplySuccess}
                </p>
                <button type="button" onClick={() => setNurseApplyOpen(false)}
                  className="min-h-11 rounded-lg bg-brand px-6 font-bold text-brand-contrast">
                  {t('تمام')}
                </button>
              </div>
            ) : (
              <div className="space-y-4">
                <label className="block text-sm font-bold text-ink">
                  {t('الاسم الكامل *')}
                  <input required value={nurseApplyForm.full_name}
                    onChange={(e) => setNurseApplyForm({
                      ...nurseApplyForm, full_name: e.target.value,
                    })}
                    className="mt-1 min-h-11 w-full rounded-lg border border-line bg-surface px-3 font-normal" />
                </label>
                <label className="block text-sm font-bold text-ink">
                  {t('المؤهل التمريضي *')}
                  <input required value={nurseApplyForm.qualification}
                    onChange={(e) => setNurseApplyForm({
                      ...nurseApplyForm, qualification: e.target.value,
                    })}
                    className="mt-1 min-h-11 w-full rounded-lg border border-line bg-surface px-3 font-normal" />
                </label>
                <ProviderDocumentsField files={nurseApplyFiles}
                  onChange={setNurseApplyFiles} />
                {nurseApplyError ? (
                  <p role="alert" className="rounded-lg bg-surface-2 p-3 text-sm font-bold text-ink">
                    {nurseApplyError}
                  </p>
                ) : null}
                <button type="submit" disabled={nurseApplyBusy}
                  className="min-h-11 w-full rounded-lg bg-brand px-6 font-bold text-brand-contrast disabled:opacity-50">
                  {nurseApplyBusy ? t('جارٍ الإرسال…') : t('إرسال')}
                </button>
              </div>
            )}
          </form>
        </div>
      ) : null}
    </div>
  )
}

/** عروض طلب رعاية منزلية داخل التفاصيل: مقارنة وترتيب، رفع سعر،
 * إلغاء متدرج بمبلغ قبل التنفيذ، تعديل قبل القبول وطلب تغيير
 * بعده، وصول وتقرير زيارة وتأكيد اكتمال (مرحلة 2). */
export function HomeCareOffers({ order, providerMode, onChanged }) {
  const { token } = useAuth()
  const { t, lang } = useLanguage()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [msg, setMsg] = useState('')
  const [price, setPrice] = useState('')
  const [duration, setDuration] = useState('')
  const [proposed, setProposed] = useState('')
  const [note, setNote] = useState('')
  const [reason, setReason] = useState('')
  const [sort, setSort] = useState('price')
  const [compare, setCompare] = useState([])
  const [raisePrice, setRaisePrice] = useState('')
  const [myPrice, setMyPrice] = useState('')
  const [myPriceNote, setMyPriceNote] = useState('')
  const [declineReason, setDeclineReason] = useState('')
  const [declineNote, setDeclineNote] = useState('')
  const [range, setRange] = useState(null)
  const [editDesc, setEditDesc] = useState('')
  const [editWhen, setEditWhen] = useState('')
  const [reportDone, setReportDone] = useState('')
  const [reportVitals, setReportVitals] = useState('')
  const [reportFollow, setReportFollow] = useState('')
  const offers = [...(order.offers || [])].sort((a, b) => {
    if (sort === 'rating') {
      return (b.provider?.rating_summary?.average || 0)
        - (a.provider?.rating_summary?.average || 0)
    }
    if (sort === 'distance') {
      return (a.distance_km ?? 99999) - (b.distance_km ?? 99999)
    }
    if (sort === 'duration') {
      return (a.duration_minutes || 9999) - (b.duration_minutes || 9999)
    }
    return (a.price_egp || 0) - (b.price_egp || 0)
  })
  const open = ['submitted', 'under_review', 'needs_action']
    .includes(order.status)
  const quote = order.cancellation?.quote

  const act = async (path, body = {}) => {
    if (busy) return null
    setBusy(true); setError(''); setMsg('')
    try {
      const data = await orderApi(token, path, {
        method: 'POST', body: JSON.stringify(body),
      })
      if (data.message) setMsg(data.message)
      onChanged?.()
      return data
    } catch (err) { setError(err.message); return null }
    finally { setBusy(false) }
  }

  const loadRange = async () => {
    try {
      const data = await orderApi(
        token, `/orders/home_care/${order.id}/price-range`)
      setRange(data.range)
    } catch (err) { setError(err.message) }
  }

  const cancelOrder = async () => {
    const fee = quote?.fee_egp || 0
    const text = fee
      ? `${t('الإلغاء دلوقتي عليه')} ${money(fee)} — ${t('متأكد؟')}`
      : t('الإلغاء مجاني دلوقتي — متأكد؟')
    if (!window.confirm(text)) return
    const why = window.prompt(t('سبب الإلغاء'))
    if (!why) return
    await act(`/orders/home_care/${order.id}/transition`, {
      to: 'cancelled', reason: why, confirm_fee: true,
    })
  }

  const compared = offers.filter((o) => compare.includes(o.id))

  return (
    <div className="text-sm text-ink">
      <h3 className="font-bold">{t('العروض اللي وصلتلك')}</h3>
      <p className="text-ink-muted">
        {t(order.area_label || '')}
        {order.city && order.governorate
          ? ` — ${t(order.city)}، ${t(order.governorate)}` : ''}
        {providerMode && order.distance_label_ar
          ? ` — ${t(order.distance_label_ar)}` : ''}
        {providerMode && order.eta
          ? ` ${t(order.eta.eta_label_ar)}` : ''}
        {order.approx_time ? ` — ${order.approx_time}` : ''}
        {order.expires_at
          ? ` — ${t('العروض حتى')} ${formatDateTime(order.expires_at, lang)}`
          : ''}
        {order.dispatch?.status
          ? ` — ${t('دفعة التوزيع')} ${order.dispatch.batch} (${order.dispatch.recipients_count})`
          : ''}
      </p>
      <p className="text-ink-muted">{t(order.cancellation?.policy_label_ar || '')}</p>
      {error ? <p role="alert" className="font-bold">{error}</p> : null}
      {msg ? <p role="status" className="font-bold">{msg}</p> : null}
      {!providerMode && open
        && order.provider_rejections?.count ? (
          <div className="mt-3 space-y-2 rounded-lg border border-line p-3"
            role="status">
            <p className="font-bold">
              {t(order.provider_rejections.message_ar)}
              {` (${order.provider_rejections.count})`}
              {order.provider_rejections.reason_ar
                ? ` — ${t('السبب')}: ${order.provider_rejections.reason_ar}`
                : ''}
            </p>
            <p className="text-ink-muted">
              {t('طلبك لسه مفتوح لباقي مقدمي الخدمة — تقدر تبعته لحد تاني أو تزوّد السعر.')}
            </p>
            <div className="flex flex-wrap gap-2">
              <button type="button" disabled={busy}
                onClick={() => act(
                  `/orders/home_care/${order.id}/redispatch`)}
                className="min-h-11 rounded-lg bg-brand px-4 font-bold text-brand-contrast disabled:opacity-50">
                {t('ابعت لحد تاني')}
              </button>
              <button type="button" disabled={busy}
                onClick={() => {
                  const el = document.getElementById(
                    'home-care-raise-price')
                  el?.scrollIntoView({ behavior: 'smooth' })
                  el?.focus()
                }}
                className="min-h-11 rounded-lg border border-line px-4 font-bold">
                {t('زوّد السعر')}
              </button>
            </div>
          </div>
        ) : null}
      <p className="mt-2 font-bold">
        {t(order.price?.patient_price_label_ar
          || order.patient_price?.patient_price_label_ar || '')}
        {order.price?.patient_price_note
          ? ` — ${order.price.patient_price_note}` : ''}
      </p>
      {order.price?.area_price_range ? (
        <p className="text-ink-muted">
          {order.price.area_price_range.available
            ? `${t(order.price.area_price_range.message)}: ${money(order.price.area_price_range.min_egp)} — ${money(order.price.area_price_range.max_egp)}`
            : t(order.price.area_price_range.message)}
        </p>
      ) : null}

      {!providerMode && open ? (
        <div className="mt-3 space-y-2 rounded-lg border border-line p-3">
          <p className="font-bold">{t('ارفع السعر لجذب مقدمين')}</p>
          <p className="text-ink-muted">
            {order.price?.patient_price_egp
              ? `${t('سعرك الحالي')}: ${money(order.price.patient_price_egp)} — `
              : ''}
            {t('الحدود')}: {money(order.price?.raise_bounds?.min_egp)}
            {' — '}{money(order.price?.raise_bounds?.max_egp)}
          </p>
          {range ? (
            <p>{range.available
              ? `${t(range.message)}: ${money(range.min_egp)} — ${money(range.max_egp)}`
              : t(range.message)}</p>
          ) : (
            <button type="button" onClick={loadRange}
              className="min-h-11 rounded-lg border border-line px-4 font-bold">
              {t('سعر منطقتي المعتاد')}
            </button>
          )}
          <div className="flex flex-wrap gap-2">
            <input type="number" min="1" value={myPrice}
              onChange={(e) => setMyPrice(e.target.value)}
              placeholder={t('حدد سعرك بالجنيه')}
              aria-label={t('حدد سعرك بالجنيه')}
              className="min-h-11 rounded-lg border border-line bg-surface px-3" />
            <input value={myPriceNote}
              onChange={(e) => setMyPriceNote(e.target.value)}
              placeholder={t('ملاحظة عن السعر (اختياري)')}
              aria-label={t('ملاحظة عن السعر')}
              className="min-h-11 flex-1 rounded-lg border border-line bg-surface px-3" />
            <button type="button" disabled={busy || !myPrice}
              onClick={() => act(
                `/orders/home_care/${order.id}/patient-price`, {
                  patient_price_amount: Number(myPrice),
                  patient_price_currency: 'EGP',
                  patient_price_note: myPriceNote || null,
                })}
              className="min-h-11 rounded-lg border border-line px-4 font-bold disabled:opacity-50">
              {t('احفظ سعري')}
            </button>
          </div>
          <div className="flex flex-wrap gap-2">
            <input id="home-care-raise-price" type="number" min="1"
              value={raisePrice}
              onChange={(e) => setRaisePrice(e.target.value)}
              placeholder={t('السعر الجديد بالجنيه')}
              aria-label={t('السعر الجديد بالجنيه')}
              className="min-h-11 rounded-lg border border-line bg-surface px-3" />
            <button type="button" disabled={busy || !raisePrice}
              onClick={() => act(
                `/orders/home_care/${order.id}/price-raise`,
                { price_egp: Number(raisePrice) })}
              className="min-h-11 rounded-lg bg-brand px-4 font-bold text-brand-contrast disabled:opacity-50">
              {t('ارفع السعر')}
            </button>
          </div>
          <div className="flex flex-wrap gap-2">
            <input value={editDesc}
              onChange={(e) => setEditDesc(e.target.value)}
              placeholder={t('عدّل الوصف اللازم')}
              aria-label={t('عدّل الوصف')}
              className="min-h-11 flex-1 rounded-lg border border-line bg-surface px-3" />
            <input type="datetime-local" value={editWhen}
              onChange={(e) => setEditWhen(e.target.value)}
              aria-label={t('عدّل الموعد المقترح')}
              className="min-h-11 rounded-lg border border-line bg-surface px-3" />
            <button type="button" disabled={busy || (!editDesc && !editWhen)}
              onClick={() => act(`/orders/home_care/${order.id}/edit`, {
                description: editDesc || null,
                scheduled_at: editWhen || null,
              })}
              className="min-h-11 rounded-lg border border-line px-4 font-bold disabled:opacity-50">
              {t('عدّل الطلب')}
            </button>
          </div>
        </div>
      ) : null}

      {!providerMode && ['accepted', 'scheduled'].includes(order.status) ? (
        <div className="mt-3 space-y-2 rounded-lg border border-line p-3">
          <p className="font-bold">{t('طلب تغيير بعد القبول')}</p>
          {order.change_request ? (
            <p>{t('حالة طلب التغيير')}: {order.change_request.status}</p>
          ) : null}
          <div className="flex flex-wrap gap-2">
            <input type="datetime-local" value={editWhen}
              onChange={(e) => setEditWhen(e.target.value)}
              aria-label={t('موعد جديد مطلوب')}
              className="min-h-11 rounded-lg border border-line bg-surface px-3" />
            <input value={editDesc}
              onChange={(e) => setEditDesc(e.target.value)}
              placeholder={t('ملاحظة التغيير')}
              aria-label={t('ملاحظة التغيير')}
              className="min-h-11 flex-1 rounded-lg border border-line bg-surface px-3" />
            <button type="button" disabled={busy || (!editDesc && !editWhen)}
              onClick={() => act(
                `/orders/home_care/${order.id}/change-request`, {
                  scheduled_at: editWhen || null,
                  note: editDesc || null,
                })}
              className="min-h-11 rounded-lg border border-line px-4 font-bold disabled:opacity-50">
              {t('ابعت طلب تغيير')}
            </button>
          </div>
        </div>
      ) : null}

      {providerMode && order.change_request?.status === 'pending' ? (
        <div className="mt-3 rounded-lg border border-line p-3">
          <p className="font-bold">{t('المريض طلب تغييرًا')}</p>
          <p>{order.change_request.note || ''}
            {order.change_request.scheduled_at
              ? ` — ${formatDateTime(order.change_request.scheduled_at, lang)}`
              : ''}</p>
          <div className="mt-2 flex gap-2">
            <button type="button" disabled={busy}
              onClick={() => act(
                `/orders/home_care/${order.id}/change-request/decide`,
                { approve: true })}
              className="min-h-11 rounded-lg bg-brand px-4 font-bold text-brand-contrast">
              {t('أوافق على التغيير')}
            </button>
            <button type="button" disabled={busy}
              onClick={() => act(
                `/orders/home_care/${order.id}/change-request/decide`,
                { approve: false })}
              className="min-h-11 rounded-lg border border-line px-4 font-bold">
              {t('أرفض — الاتفاق الأصلي قائم')}
            </button>
          </div>
        </div>
      ) : null}

      <label className="mt-3 block text-sm font-bold">
        {t('ترتيب العروض')}
        <select value={sort} onChange={(e) => setSort(e.target.value)}
          className="ms-2 min-h-11 rounded-lg border border-line bg-surface px-3">
          <option value="price">{t('الأرخص')}</option>
          <option value="rating">{t('الأعلى تقييمًا')}</option>
          <option value="duration">{t('الأقصر مدة')}</option>
          <option value="distance">{t('الأقرب مسافة مستقيمة')}</option>
        </select>
      </label>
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
              : ` — ${t('لا تقييمات بعد')}`}
            {offer.duration_minutes
              ? ` — ${offer.duration_minutes} ${t('دقيقة')}` : ''}
            {offer.proposed_datetime
              ? ` — ${formatDateTime(offer.proposed_datetime, lang)}` : ''}
            {offer.expires_at
              ? ` — ${t('صالح حتى')} ${formatDateTime(offer.expires_at, lang)}`
              : ''}
          </p>
          <p className="break-words text-ink-muted">
            {t(offer.distance_label_ar || '')}
            {offer.eta ? ` ${t(offer.eta.eta_label_ar)}` : ''}
          </p>
          {offer.offer_basis === 'counter' ? (
            <p className="font-bold">
              {t('سعر مضاد')} — {t('جولة')} {offer.counter_round}
              {t(' من 3 — اقبله أو ارفضه أو زوّد سعرك، ورفضه لا يقفل الطلب')}
            </p>
          ) : null}
          {offer.offer_basis === 'patient_price' ? (
            <p className="font-bold">{t('المقدم قبل سعرك كما هو')}</p>
          ) : null}
          {offer.note ? <p>{offer.note}</p> : null}
          {offer.price_change_reason
            ? <p>{t('سبب السعر')}: {offer.price_change_reason}</p> : null}
          {!providerMode && offer.status === 'pending' ? (
            <label className="mt-1 flex min-h-11 items-center gap-2">
              <input type="checkbox"
                checked={compare.includes(offer.id)}
                onChange={(e) => setCompare((prev) => (
                  e.target.checked
                    ? [...prev, offer.id].slice(-3)
                    : prev.filter((x) => x !== offer.id)))} />
              {t('قارن (حتى 3 عروض)')}
            </label>
          ) : null}
          {open && offer.status === 'pending' && !providerMode ? (
            <div className="mt-2 flex flex-wrap gap-2">
              <button type="button" disabled={busy}
                onClick={() => {
                  if (window.confirm(
                    `${t('اقبل العرض')} ${money(offer.price_egp)} — ${t(order.cancellation?.policy_label_ar || '')}`)) {
                    act(`/orders/home_care/${order.id}/offers/${offer.id}/accept`)
                  }
                }}
                className="min-h-11 rounded-lg bg-brand px-4 font-bold text-brand-contrast">
                {t('اقبل العرض')}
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
                {t('ارفض العرض')}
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
          {t('لم يصل عرض بعد — هنبلغك أول ما يوصل عرض، والسعر النهائي بعرض تقبله أنت.')}
        </p>
      )}
      {compared.length > 1 ? (
        <div className="mt-3 overflow-x-auto">
          <h4 className="font-bold">{t('مقارنة العروض')}</h4>
          <table className="w-full text-start text-sm">
            <thead><tr>
              <th className="p-2">{t('المقدم')}</th>
              <th className="p-2">{t('السعر')}</th>
              <th className="p-2">{t('المدة')}</th>
              <th className="p-2">{t('التقييم')}</th>
              <th className="p-2">{t('ملاحظات')}</th>
            </tr></thead>
            <tbody>
              {compared.map((offer) => (
                <tr key={offer.id} className="border-t border-line">
                  <td className="p-2">{offer.provider?.name || '—'}</td>
                  <td className="p-2">{money(offer.price_egp)}</td>
                  <td className="p-2">{offer.duration_minutes || '—'}</td>
                  <td className="p-2">
                    {offer.provider?.rating_summary?.count
                      ? offer.provider.rating_summary.average
                      : t('لا تقييمات بعد')}
                  </td>
                  <td className="p-2">{offer.note || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      {providerMode && open && order.access_level === 'preview' ? (
        <div className="mt-3 space-y-2 rounded-lg border border-line p-3">
          <p className="font-bold">{t('أرسل العرض')}</p>
          <p>
            {t(order.price?.patient_price_label_ar || '')}
            {order.price?.patient_price_note
              ? ` — ${order.price.patient_price_note}` : ''}
          </p>
          <p className="text-ink-muted">
            {t(order.price?.estimated_label || '')}
          </p>
          {order.price?.area_price_range ? (
            <p className="text-ink-muted">
              {order.price.area_price_range.available
                ? `${t(order.price.area_price_range.message)}: ${money(order.price.area_price_range.min_egp)} — ${money(order.price.area_price_range.max_egp)}`
                : t(order.price.area_price_range.message)}
            </p>
          ) : null}
          <div className="flex flex-wrap gap-2">
            <input type="number" min="1" value={price}
              onChange={(e) => setPrice(e.target.value)}
              placeholder={t('سعر عرضك بالجنيه')}
              aria-label={t('سعر عرضك بالجنيه')}
              className="min-h-11 rounded-lg border border-line bg-surface px-3" />
            <input type="number" min="1" value={duration}
              onChange={(e) => setDuration(e.target.value)}
              placeholder={t('المدة بالدقائق')}
              aria-label={t('المدة بالدقائق')}
              className="min-h-11 rounded-lg border border-line bg-surface px-3" />
            <input type="datetime-local" value={proposed}
              onChange={(e) => setProposed(e.target.value)}
              aria-label={t('موعد مقترح')}
              className="min-h-11 rounded-lg border border-line bg-surface px-3" />
          </div>
          <input value={reason} onChange={(e) => setReason(e.target.value)}
            placeholder={t('سبب السعر المختلف عن سعر المريض/التقديري (إلزامي عند الاختلاف)')}
            aria-label={t('سبب تعديل السعر')}
            className="min-h-11 w-full rounded-lg border border-line bg-surface px-3" />
          <input value={note} onChange={(e) => setNote(e.target.value)}
            placeholder={t('ملاحظة للمريض (اختياري)')}
            aria-label={t('ملاحظة للمريض')}
            className="min-h-11 w-full rounded-lg border border-line bg-surface px-3" />
          <div className="flex flex-wrap gap-2">
            {order.price?.patient_price_amount ? (
              <>
                <button type="button" disabled={busy || !duration}
                  onClick={() => act(
                    `/orders/home_care/${order.id}/offers`, {
                      accept_patient_price: true,
                      duration_minutes: Number(duration),
                      proposed_datetime: proposed || null,
                      note: note || null,
                    })}
                  className="min-h-11 rounded-lg bg-brand px-4 font-bold text-brand-contrast disabled:opacity-50">
                  {t('اقبل سعر المريض')}
                  {` — ${money(order.price.patient_price_amount)}`}
                </button>
                <button type="button"
                  disabled={busy || !price || !duration || !reason}
                  onClick={() => act(
                    `/orders/home_care/${order.id}/offers`, {
                      counter: true,
                      price_egp: Number(price),
                      duration_minutes: Number(duration),
                      proposed_datetime: proposed || null,
                      price_change_reason: reason,
                      note: note || null,
                    })}
                  className="min-h-11 rounded-lg border border-line px-4 font-bold disabled:opacity-50">
                  {t('اقترح سعر تاني')}
                </button>
              </>
            ) : (
              <button type="button" disabled={busy || !price || !duration}
                onClick={() => act(`/orders/home_care/${order.id}/offers`, {
                  price_egp: Number(price),
                  duration_minutes: Number(duration),
                  proposed_datetime: proposed || null,
                  price_change_reason: reason || null,
                  note: note || null,
                })}
                className="min-h-11 rounded-lg bg-brand px-4 font-bold text-brand-contrast disabled:opacity-50">
                {t('أرسل العرض')}
              </button>
            )}
          </div>
          <div className="space-y-2 border-t border-line pt-3">
            <label className="block text-sm font-bold">
              {t('سبب الاعتذار (إلزامي من القائمة)')}
              <select value={declineReason}
                onChange={(e) => setDeclineReason(e.target.value)}
                aria-label={t('سبب الاعتذار')}
                className="mt-1 min-h-11 w-full rounded-lg border border-line bg-surface px-3">
                <option value="">{t('اختر سبب الاعتذار…')}</option>
                <option value="unavailable_time">
                  {t('غير متاح في هذا الموعد')}</option>
                <option value="outside_area">
                  {t('خارج منطقة تغطيتي')}</option>
                <option value="price_not_suitable">
                  {t('السعر غير مناسب لي')}</option>
                <option value="service_not_suitable">
                  {t('الخدمة لا تناسب تخصصي')}</option>
                <option value="personal_emergency">
                  {t('ظرف شخصي طارئ')}</option>
                <option value="other">{t('سبب آخر')}</option>
              </select>
            </label>
            {declineReason === 'other' ? (
              <input value={declineNote}
                onChange={(e) => setDeclineNote(e.target.value)}
                placeholder={t('اكتب سبب الاعتذار')}
                aria-label={t('اكتب سبب الاعتذار')}
                className="min-h-11 w-full rounded-lg border border-line bg-surface px-3" />
            ) : null}
            <button type="button"
              disabled={busy || !declineReason
                || (declineReason === 'other' && !declineNote.trim())}
              onClick={() => act(
                `/orders/home_care/${order.id}/decline`, {
                  reason_code: declineReason,
                  note: declineNote || null,
                })}
              className="min-h-11 rounded-lg border border-line px-4 font-bold disabled:opacity-50">
              {t('مش هقدر أخدم الطلب ده')}
            </button>
            <p className="text-ink-muted">
              {t('اعتذارك يرفض عرضك أنت فقط — الطلب يفضل مفتوحًا لباقي مقدمي الخدمة.')}
            </p>
          </div>
        </div>
      ) : null}

      {providerMode && ['accepted', 'scheduled'].includes(order.status) ? (
        <button type="button" disabled={busy}
          onClick={() => act(`/orders/home_care/${order.id}/arrive`)}
          className="mt-3 min-h-11 rounded-lg bg-brand px-5 font-bold text-brand-contrast">
          {t('وصلت')}
        </button>
      ) : null}
      {providerMode && order.status === 'in_progress' ? (
        <div className="mt-3 space-y-2 rounded-lg border border-line p-3">
          <p className="font-bold">{t('تقرير الزيارة')}</p>
          <textarea value={reportDone} rows={3}
            onChange={(e) => setReportDone(e.target.value)}
            placeholder={t('ما تم تنفيذه')}
            aria-label={t('ما تم تنفيذه')}
            className="w-full rounded-lg border border-line bg-surface px-3 py-2" />
          <input value={reportVitals}
            onChange={(e) => setReportVitals(e.target.value)}
            placeholder={t('علامات حيوية إن لزمت')}
            aria-label={t('علامات حيوية')}
            className="min-h-11 w-full rounded-lg border border-line bg-surface px-3" />
          <input value={reportFollow}
            onChange={(e) => setReportFollow(e.target.value)}
            placeholder={t('توصية متابعة')}
            aria-label={t('توصية متابعة')}
            className="min-h-11 w-full rounded-lg border border-line bg-surface px-3" />
          <button type="button" disabled={busy || !reportDone.trim()}
            onClick={() => act(
              `/orders/home_care/${order.id}/visit-report`, {
                done: reportDone, vitals: reportVitals || null,
                followup: reportFollow || null,
              })}
            className="min-h-11 rounded-lg bg-brand px-4 font-bold text-brand-contrast disabled:opacity-50">
            {t('خلّصت الخدمة')}
          </button>
        </div>
      ) : null}
      {order.visit_report ? (
        <div className="mt-3 rounded-lg border border-line p-3">
          <p className="font-bold">{t('تقرير الزيارة')}</p>
          <p>{order.visit_report.done}</p>
          {order.visit_report.vitals
            ? <p>{t('علامات حيوية')}: {order.visit_report.vitals}</p> : null}
          {order.visit_report.followup
            ? <p>{t('متابعة')}: {order.visit_report.followup}</p> : null}
          {!providerMode && order.status === 'ready' ? (
            <button type="button" disabled={busy}
              onClick={() => act(
                `/orders/home_care/${order.id}/confirm-completion`)}
              className="mt-2 min-h-11 rounded-lg bg-brand px-4 font-bold text-brand-contrast">
              {t('أكّد اكتمال الزيارة')}
            </button>
          ) : null}
        </div>
      ) : null}
      {!providerMode
        && !['completed', 'cancelled', 'rejected', 'expired']
          .includes(order.status) ? (
          <button type="button" disabled={busy} onClick={cancelOrder}
            className="mt-3 min-h-11 rounded-lg border border-line px-4 font-bold">
            {t('ألغِ الطلب')}
            {quote?.fee_egp ? ` — ${money(quote.fee_egp)}` : ''}
          </button>
        ) : null}
    </div>
  )
}
