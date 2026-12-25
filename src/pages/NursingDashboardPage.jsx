import { NURSING_STATUS_LABELS as STATUS_LABELS, statusLabel } from '../lib/statusLabels'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import {
  CalendarClock, CheckCircle2, ClipboardList, Clock3, Heart, Inbox,
  Loader2, MapPin, Star, XCircle,
} from 'lucide-react'
import { useAuth } from '../contexts/AuthContext'
import { useLanguage } from '../contexts/LanguageContext'
import { formatDateTime } from '../lib/dateFormat'
import ProviderDocumentsField, {
  appendProviderDocuments, providerDocumentError,
} from '../components/ProviderDocumentsField'
import ProviderDocumentsPanel from '../components/ProviderDocumentsPanel'

// صفحة التمريض (مرحلة 2): المريض يطلب خدمة عامة أو يختار ممرضًا
// وخدمة مفعّلة بسعرها المعلن، ويقيّم بعد الاكتمال. الممرض يدير
// طلباته من هنا ومن صندوق الطلبات الموحد في لوحة التمريض.
// الألوان من متغيرات CSS فقط، والتواريخ ميلادية.

const GENERIC_SERVICES = [
  'تمريض منزلي — إقامة', 'زيارة تمريض منزلية', 'إجراء تمريضي',
  'متابعة مريض', 'خدمة تمريض أخرى',
]

const card = {
  background: 'var(--surface)', border: '1px solid var(--border)',
  color: 'var(--text)',
}
const inputStyle = {
  background: 'var(--surface)', border: '1px solid var(--border)',
  color: 'var(--text)',
}
const muted = { color: 'var(--text-muted)' }
const primaryBtn = {
  background: 'var(--brand)', color: 'var(--brand-contrast)',
}

export default function NursingDashboardPage() {
  const { t, lang } = useLanguage()
  const { user, token } = useAuth()
  const isNurse = user?.user_type === 'nurse'
  const isDoctor = user?.user_type === 'doctor'
  const [requests, setRequests] = useState([])
  const [nurses, setNurses] = useState([])
  const [loading, setLoading] = useState(true)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [searchParams] = useSearchParams()
  const [form, setForm] = useState({
    service_type: searchParams.get('type') || 'زيارة تمريض منزلية',
    nurse_id: '', provider_service_id: '',
    address: '', description: '', scheduled_at: '', patient_id: '',
  })
  const [roleForm, setRoleForm] = useState({
    full_name: '', qualification: '',
  })
  const [roleDocumentFiles, setRoleDocumentFiles] = useState({})
  const [reviewForms, setReviewForms] = useState({})
  const [rejectReasons, setRejectReasons] = useState({})
  const headers = useMemo(() => ({
    Authorization: `Bearer ${token}`, 'Content-Type': 'application/json',
  }), [token])

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const response = await fetch('/api/nursing/requests', { headers })
      const data = await response.json()
      if (!response.ok) throw new Error(data.message)
      setRequests(data.requests || [])
    } catch (err) {
      setError(err.message || t('تعذر تحميل طلبات التمريض'))
    } finally { setLoading(false) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [headers])

  useEffect(() => { load() }, [load])
  useEffect(() => {
    if (isNurse) return
    fetch('/api/nursing/nurses')
      .then((r) => r.json())
      .then((data) => setNurses(data.nurses || []))
      .catch(() => setNurses([]))
  }, [isNurse])

  const selectedNurse = nurses.find(
    (n) => String(n.user_id) === String(form.nurse_id))
  const selectedService = selectedNurse?.services.find(
    (s) => String(s.id) === String(form.provider_service_id))

  const post = async (path, body) => {
    const response = await fetch(path, {
      method: 'POST', headers, body: JSON.stringify(body),
    })
    const data = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(data.message || t('تعذر تنفيذ الطلب'))
    return data
  }

  const createRequest = async (event) => {
    event.preventDefault(); setMessage(''); setError('')
    try {
      const body = { ...form }
      if (!body.nurse_id) {
        delete body.nurse_id; delete body.provider_service_id
      } else if (!body.provider_service_id) {
        delete body.provider_service_id
      }
      await post('/api/nursing/requests', body)
      setForm({
        service_type: 'زيارة تمريض منزلية', nurse_id: '',
        provider_service_id: '', address: '', description: '',
        scheduled_at: '', patient_id: '',
      })
      setMessage(t('تم إرسال طلب التمريض بنجاح')); load()
    } catch (err) { setError(err.message) }
  }

  const updateRequest = async (id, action, body = {}) => {
    setMessage(''); setError('')
    try {
      await post(`/api/nursing/requests/${id}/${action}`, body)
      setMessage(t('تم تحديث الطلب')); load()
    } catch (err) { setError(err.message) }
  }

  const submitReview = async (item) => {
    const review = reviewForms[item.id] || {}
    setMessage(''); setError('')
    try {
      await post(`/api/nursing/requests/${item.id}/review`, {
        rating: Number(review.rating || 5), comment: review.comment || '',
      })
      setMessage(t('شكرًا، تم نشر تقييمك')); load()
    } catch (err) { setError(err.message) }
  }

  const requestNurseRole = async (event) => {
    event.preventDefault(); setMessage(''); setError('')
    const docError = providerDocumentError(roleDocumentFiles)
    if (docError) { setError(t(docError)); return }
    try {
      const body = new FormData()
      for (const [key, value] of Object.entries(roleForm)) body.append(key, value)
      appendProviderDocuments(body, roleDocumentFiles)
      const response = await fetch('/api/nursing/role-request', {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` },
        body,
      })
      const data = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(data.message || t('تعذر تنفيذ الطلب'))
      setMessage(t(data.message || 'تم إرسال طلب الدور'))
    } catch (err) { setError(err.message) }
  }

  return (
    <div className="mx-auto w-full max-w-6xl min-w-0 px-3 py-5 sm:px-6"
      style={{ color: 'var(--text)' }}>
      <header className="mb-5 flex items-center gap-3">
        <span className="rounded-2xl p-3" style={primaryBtn}>
          <Heart className="h-6 w-6" />
        </span>
        <div className="min-w-0">
          <h1 className="text-2xl font-black">{t('الزيارات المنزلية')}</h1>
          <p className="text-sm" style={muted}>
            {isNurse
              ? t('إدارة الطلبات والزيارات المسندة إليك')
              : isDoctor
                ? t('اطلب زيارة منزلية للمريض أو خدمة تمريضية')
                : t('اطلب رعاية تمريضية منزلية آمنة')}
          </p>
        </div>
      </header>

      {message && (
        <p role="status" className="mb-4 rounded-xl px-4 py-2.5 text-sm font-semibold"
          style={{ background: 'var(--success-surface)', color: 'var(--success)' }}>
          {message}
        </p>
      )}
      {error && (
        <p role="alert" className="mb-4 rounded-xl px-4 py-2.5 text-sm font-semibold"
          style={{ background: 'var(--danger-surface)', color: 'var(--danger)' }}>
          {error}
        </p>
      )}

      {isNurse && (
        <nav className="mb-5 grid grid-cols-2 gap-2 sm:grid-cols-4"
          aria-label={t('لوحة التمريض')}>
          {[
            ['/provider?tab=profile', 'بروفايل التمريض', Heart],
            ['/provider?tab=services', 'خدمات التمريض وأسعارها', ClipboardList],
            ['/provider?tab=hours', 'أيام وساعات العمل', CalendarClock],
            ['/provider?tab=inbox', 'صندوق الطلبات والحجوزات', Inbox],
            ['/provider?tab=reviews', 'تقييمات الخدمة', Star],
          ].map(([path, label, Icon]) => (
            <Link key={path} to={path} style={card}
              className="flex items-center gap-2 rounded-2xl px-3.5 py-3 text-sm font-bold shadow-sm">
              <Icon className="h-4 w-4 shrink-0" /> {t(label)}
            </Link>
          ))}
        </nav>
      )}

      {!isNurse && (
        <>
          <form onSubmit={createRequest}
            className="mb-5 rounded-2xl p-4 shadow-sm sm:p-6" style={card}>
            <h2 className="mb-4 text-lg font-black">{t('طلب زيارة أو خدمة')}</h2>
            <div className="grid gap-3 md:grid-cols-2">
              {isDoctor && (
                <input required value={form.patient_id}
                  onChange={(e) => setForm({ ...form, patient_id: e.target.value })}
                  placeholder={t('رقم المريض *')}
                  className="rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
              )}
              <label className="block min-w-0">
                <span className="mb-1 block text-sm font-semibold">
                  {t('اختر ممرضًا (اختياري)')}
                </span>
                <select value={form.nurse_id}
                  onChange={(e) => setForm({
                    ...form, nurse_id: e.target.value,
                    provider_service_id: '',
                  })}
                  className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle}>
                  <option value="">{t('طلب عام — أي ممرض متاح')}</option>
                  {nurses.map((nurse) => (
                    <option key={nurse.user_id} value={nurse.user_id}>
                      {nurse.display_name}
                      {nurse.qualification ? ` — ${nurse.qualification}` : ''}
                      {nurse.rating_summary?.count
                        ? ` · ${nurse.rating_summary.average}/5` : ''}
                    </option>
                  ))}
                </select>
              </label>
              {selectedNurse ? (
                <label className="block min-w-0">
                  <span className="mb-1 block text-sm font-semibold">
                    {t('خدمة الممرض')}
                  </span>
                  <select value={form.provider_service_id}
                    onChange={(e) => setForm(
                      { ...form, provider_service_id: e.target.value })}
                    className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle}>
                    <option value="">{t('خدمة أخرى — حددها في التفاصيل')}</option>
                    {selectedNurse.services.map((service) => (
                      <option key={service.id} value={service.id}>
                        {service.name} — {service.price != null
                          ? `${service.price} ${t('جنيه')}`
                          : t('السعر يحدد عند الطلب')}
                      </option>
                    ))}
                  </select>
                </label>
              ) : (
                <label className="block min-w-0">
                  <span className="mb-1 block text-sm font-semibold">
                    {t('نوع الخدمة')}
                  </span>
                  <select value={form.service_type}
                    onChange={(e) => setForm(
                      { ...form, service_type: e.target.value })}
                    className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle}>
                    {isDoctor && (
                      <option value="زيارة طبيب منزلية">
                        {t('زيارة طبيب منزلية')}
                      </option>
                    )}
                    {GENERIC_SERVICES.map((name) => (
                      <option key={name} value={name}>{t(name)}</option>
                    ))}
                  </select>
                </label>
              )}
              <input required value={form.address}
                onChange={(e) => setForm({ ...form, address: e.target.value })}
                placeholder={t('عنوان الزيارة *')}
                className="rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
              <input type="datetime-local" value={form.scheduled_at}
                onChange={(e) => setForm(
                  { ...form, scheduled_at: e.target.value })}
                aria-label={t('موعد الزيارة')}
                className="rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
              <textarea value={form.description}
                onChange={(e) => setForm(
                  { ...form, description: e.target.value })}
                placeholder={t('تفاصيل أو احتياجات خاصة')}
                className="rounded-xl px-3 py-2.5 text-sm md:col-span-2"
                style={inputStyle} />
            </div>
            {selectedNurse && (
              <div className="mt-3 rounded-xl px-3.5 py-3 text-sm"
                style={{ background: 'var(--surface-2)' }}>
                <p className="font-bold">{selectedNurse.display_name}</p>
                {selectedNurse.service_areas?.length > 0 && (
                  <p style={muted}>
                    {t('مناطق الخدمة')}: {selectedNurse.service_areas.join('، ')}
                  </p>
                )}
                {selectedService?.requirements && (
                  <p style={muted}>
                    {t('المتطلبات')}: {selectedService.requirements}
                  </p>
                )}
                <p style={muted}>
                  {selectedNurse.rating_summary?.count
                    ? `${t('متوسط التقييم')} ${selectedNurse.rating_summary.average} ${t('من 5')}`
                    : t('لا تقييمات بعد')}
                </p>
              </div>
            )}
            <button style={primaryBtn}
              className="mt-4 rounded-xl px-5 py-2.5 text-sm font-bold">
              {t('إرسال الطلب')}
            </button>
          </form>

          {!isDoctor && (
            <form onSubmit={requestNurseRole}
              className="mb-5 rounded-2xl p-4 shadow-sm sm:p-6" style={card}>
              <h2 className="mb-1 text-lg font-black">
                {t('هل تريد تقديم خدمات التمريض؟')}
              </h2>
              <p className="mb-4 text-sm" style={muted}>
                {t('أرسل مؤهلاتك من حسابك الحالي، وسيبقى دور المريض فعالًا حتى الاعتماد.')}
              </p>
              <div className="grid gap-3 md:grid-cols-2">
                <input required value={roleForm.full_name}
                  onChange={(e) => setRoleForm(
                    { ...roleForm, full_name: e.target.value })}
                  placeholder={t('الاسم الكامل *')}
                  className="rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
                <input required value={roleForm.qualification}
                  onChange={(e) => setRoleForm(
                    { ...roleForm, qualification: e.target.value })}
                  placeholder={t('المؤهل التمريضي *')}
                  className="rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
              </div>
              <div className="mt-3">
                <ProviderDocumentsField files={roleDocumentFiles} onChange={setRoleDocumentFiles} />
              </div>
              <div className="mt-3">
                <ProviderDocumentsPanel providerType="nurse" />
              </div>
              <button style={primaryBtn}
                className="mt-4 rounded-xl px-5 py-2.5 text-sm font-bold">
                {t('إرسال طلب اعتماد الممرض')}
              </button>
            </form>
          )}
        </>
      )}

      <section className="rounded-2xl p-4 shadow-sm sm:p-6" style={card}>
        <h2 className="mb-4 text-lg font-black">
          {isNurse ? t('طلبات المرضى') : t('طلباتي التمريضية')}
        </h2>
        {loading ? (
          <div className="flex justify-center py-10">
            <Loader2 className="animate-spin" style={{ color: 'var(--brand)' }} />
          </div>
        ) : requests.length === 0 ? (
          <div className="py-12 text-center" style={muted}>
            <Clock3 className="mx-auto mb-2 h-9 w-9 opacity-40" />
            <p>{t('لا توجد طلبات حتى الآن')}</p>
          </div>
        ) : (
          <div className="grid gap-3">
            {requests.map((item) => (
              <div key={item.id} className="rounded-xl p-4"
                style={{ border: '1px solid var(--border)' }}>
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0">
                    <h3 className="font-black">{t(item.service_type)}</h3>
                    {item.inbox_card && (
                      <p className="mt-1 text-sm" style={muted}>
                        {item.inbox_card.patient_name}
                        {' · '}<MapPin className="ml-1 inline h-4 w-4" />
                        {item.inbox_card.area_label}
                      </p>
                    )}
                    {item.address && (
                      <p className="mt-1 text-sm" style={muted}>
                        <MapPin className="ml-1 inline h-4 w-4" />{item.address}
                      </p>
                    )}
                    <p className="mt-1 text-sm" style={muted}>
                      {item.scheduled_at
                        ? `${t('الموعد')}: ${formatDateTime(item.scheduled_at, lang)} · `
                        : `${t('الموعد')}: ${t('غير محدد')} · `}
                      {t(item.patient_price_label_ar
                        || item.price_label || 'السعر يحدد عند الطلب')}
                    </p>
                    {(item.inbox_card?.description
                      || item.description) && (
                      <p className="mt-1 text-sm">
                        {item.inbox_card?.description
                          || item.description}
                      </p>
                    )}
                    {item.rejection_reason && (
                      <p className="mt-1 text-sm font-semibold">
                        {t('سبب الرفض')}: {item.rejection_reason}
                      </p>
                    )}
                    <Link to={item.detail_url
                      || `/orders/home_care/${item.id}`}
                      className="mt-2 inline-block text-sm font-bold"
                      style={{ color: 'var(--brand)' }}>
                      {t('فتح صفحة الطلب')} #{item.id}
                    </Link>
                  </div>
                  <span className="rounded-full px-3 py-1 text-xs font-bold"
                    style={{
                      background: 'var(--info-surface)', color: 'var(--info)',
                    }}>
                    {t(item.status_label_ar || statusLabel(STATUS_LABELS, item.status))}
                  </span>
                </div>

                {isNurse && ['PENDING', 'UNDER_REVIEW'].includes(item.status) && (
                  <div className="mt-3 flex flex-wrap gap-2">
                    <button onClick={() => updateRequest(item.id, 'accept')}
                      style={primaryBtn}
                      className="rounded-xl px-3.5 py-2 text-sm font-bold">
                      <CheckCircle2 className="ml-1 inline h-4 w-4" />{t('قبول')}
                    </button>
                    <input value={rejectReasons[item.id] || ''}
                      onChange={(e) => setRejectReasons({
                        ...rejectReasons, [item.id]: e.target.value,
                      })}
                      placeholder={t('سبب الرفض — يصل للمريض كما كتبته')}
                      aria-label={t('سبب الرفض')}
                      className="min-w-0 flex-1 rounded-xl px-3 py-2 text-sm"
                      style={inputStyle} />
                    <button
                      disabled={!(rejectReasons[item.id] || '').trim()}
                      onClick={() => updateRequest(
                        item.id, 'reject',
                        { reason: rejectReasons[item.id].trim() })}
                      className="rounded-xl px-3.5 py-2 text-sm font-bold disabled:opacity-50"
                      style={{
                        background: 'var(--danger-surface)',
                        color: 'var(--danger)',
                      }}>
                      <XCircle className="ml-1 inline h-4 w-4" />{t('رفض')}
                    </button>
                  </div>
                )}
                {isNurse && !item.dispatch_mode
                  && item.nurse_id === user?.id
                  && ['ACCEPTED', 'SCHEDULED', 'IN_PROGRESS'].includes(item.status) && (
                  <button
                    onClick={() => updateRequest(
                      item.id, 'complete',
                      { visit_notes: 'تم تنفيذ الزيارة وتوثيقها' })}
                    style={primaryBtn}
                    className="mt-3 rounded-xl px-3.5 py-2 text-sm font-bold">
                    {t('تسجيل الزيارة كمكتملة')}
                  </button>
                )}

                {!isNurse && item.status === 'COMPLETED' && !item.has_review && (
                  <div className="mt-3 rounded-xl px-3.5 py-3"
                    style={{ background: 'var(--surface-2)' }}>
                    <p className="mb-2 text-sm font-bold">
                      {t('قيّم خدمة التمريض')}
                    </p>
                    <div className="flex flex-wrap gap-2">
                      <select
                        value={reviewForms[item.id]?.rating || '5'}
                        aria-label={t('التقييم من 5')}
                        onChange={(e) => setReviewForms({
                          ...reviewForms,
                          [item.id]: {
                            ...reviewForms[item.id], rating: e.target.value,
                          },
                        })}
                        className="rounded-xl px-3 py-2.5 text-sm" style={inputStyle}>
                        {[5, 4, 3, 2, 1].map((n) => (
                          <option key={n} value={n}>{n} / 5</option>
                        ))}
                      </select>
                      <input
                        value={reviewForms[item.id]?.comment || ''}
                        onChange={(e) => setReviewForms({
                          ...reviewForms,
                          [item.id]: {
                            ...reviewForms[item.id], comment: e.target.value,
                          },
                        })}
                        placeholder={t('تعليقك (اختياري) — سيظهر باسمك الأول فقط')}
                        className="min-w-0 flex-1 rounded-xl px-3 py-2.5 text-sm"
                        style={inputStyle} />
                      <button onClick={() => submitReview(item)} style={primaryBtn}
                        className="flex items-center gap-1.5 rounded-xl px-4 py-2.5 text-sm font-bold">
                        <Star className="h-4 w-4" /> {t('نشر التقييم')}
                      </button>
                    </div>
                  </div>
                )}
                {!isNurse && item.status === 'COMPLETED' && item.has_review && (
                  <p className="mt-3 text-sm font-semibold" style={muted}>
                    {t('قيّمت هذه الخدمة — شكرًا لك.')}
                  </p>
                )}
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  )
}
