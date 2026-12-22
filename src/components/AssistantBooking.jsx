import { useState } from 'react'
import { Link } from 'react-router-dom'
import { CalendarCheck, MapPin, Phone, Stethoscope, X } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'

// حجز الأطباء داخل المساعد + شريحة التخصص المقترح.
// كل البيانات من أدوات backend الحقيقية (/api/ai/booking/*):
// أطباء فعليون، رسوم مسجلة فقط، مواعيد حقيقية، ولا إنشاء/إلغاء
// قبل تأكيد صريح من المريض (الخادم يرفض بلا confirmed=true).

const authHeaders = () => {
  const token = localStorage.getItem('token')
  return token ? { Authorization: `Bearer ${token}` } : {}
}

async function callBooking(path, options = {}) {
  const res = await fetch(path, {
    ...options,
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok || data.success === false) {
    throw new Error(data.error || data.message || 'تعذر تنفيذ الطلب')
  }
  return data
}

function formatWhen(iso, lang) {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return date.toLocaleString(
    lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn',
    { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
}

export function SuggestedSpecialtyChip({ suggestion, onSearch, onRemove }) {
  const { t } = useLanguage()
  if (!suggestion?.specialty) return null
  return (
    <span className="mt-2 inline-flex max-w-full items-center gap-1 rounded-full border border-blue-300 bg-blue-50 py-1 pe-1 ps-3 text-xs font-bold text-blue-800">
      <Stethoscope className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      <button type="button" onClick={() => onSearch(suggestion.specialty)}
        title={t('ابحث عن أطباء هذا التخصص')}
        aria-label={t('ابحث عن أطباء {specialty}', { specialty: t(suggestion.specialty) })}
        className="min-h-8 text-start hover:underline">
        {t('التخصص المقترح: {specialty} — ابحث واحجز', { specialty: t(suggestion.specialty) })}
      </button>
      <button type="button" onClick={onRemove}
        title={t('إزالة الاقتراح')} aria-label={t('إزالة اقتراح التخصص')}
        className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-blue-700 hover:bg-blue-100">
        <X className="h-3.5 w-3.5" aria-hidden="true" />
      </button>
    </span>
  )
}

function DoctorCard({ doctor, slots, onSlots, onBooked }) {
  const { t, lang } = useLanguage()
  const [slot, setSlot] = useState('')
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState('')
  const loggedIn = !!localStorage.getItem('token')

  const loadSlots = async () => {
    setBusy(true); setNote('')
    try {
      const data = await callBooking(`/api/ai/booking/doctors/${doctor.id}/availability?days=14`)
      onSlots(doctor.id, (data.slots || []).slice(0, 12))
      if (!data.slots?.length) setNote(t('لا مواعيد متاحة لهذا الطبيب خلال أسبوعين.'))
    } catch (err) {
      setNote(t(err.message))
    } finally { setBusy(false) }
  }

  const confirmBooking = async () => {
    if (!slot) return
    const feeText = doctor.consultation_fee != null
      ? t('الرسوم المسجلة: {fee} جنيه', { fee: doctor.consultation_fee })
      : t('الرسوم غير مسجلة')
    if (!window.confirm(t('تأكيد حجز موعد مع {name} في {date}؟ {fee}. لن يُنشأ الحجز إلا بتأكيدك.',
      { name: doctor.name, date: formatWhen(slot, lang), fee: feeText }))) return
    setBusy(true); setNote('')
    try {
      const data = await callBooking('/api/ai/booking/appointments', {
        method: 'POST',
        body: JSON.stringify({
          doctor_id: doctor.id, appointment_date: slot,
          appointment_type: 'in_person', confirmed: true,
        }),
      })
      onBooked(data)
    } catch (err) {
      setNote(t(err.message))
    } finally { setBusy(false) }
  }

  return (
    <li className="rounded-xl border border-line bg-surface p-3 text-start">
      <p className="text-sm font-bold text-ink">{doctor.name}</p>
      <p className="mt-0.5 text-xs text-ink-muted">{t(doctor.specialization)}</p>
      {(doctor.clinic_name || doctor.clinic_address) && (
        <p className="mt-1 flex items-start gap-1 text-xs text-ink-muted">
          <MapPin className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          <span>{[doctor.clinic_name, doctor.clinic_address].filter(Boolean).join(' — ')}</span>
        </p>
      )}
      {doctor.consultation_fee != null && (
        <p className="mt-1 text-xs font-bold text-ink">
          {t('رسوم الكشف المسجلة: {fee} جنيه', { fee: doctor.consultation_fee })}
        </p>
      )}
      {doctor.bookable ? (
        <div className="mt-2">
          {!slots && (
            <button type="button" onClick={loadSlots} disabled={busy}
              title={t('عرض المواعيد المتاحة الحقيقية')}
              className="min-h-10 rounded-lg bg-blue-600 px-3 py-2 text-xs font-bold text-white hover:bg-blue-700 disabled:opacity-50">
              {busy ? t('جارٍ جلب المواعيد…') : t('عرض المواعيد المتاحة')}
            </button>
          )}
          {slots && slots.length > 0 && (
            <>
              <div className="flex flex-wrap gap-1.5" role="group" aria-label={t('المواعيد المتاحة')}>
                {slots.map(s => (
                  <button key={s.datetime} type="button" onClick={() => setSlot(s.datetime)}
                    aria-pressed={slot === s.datetime}
                    title={formatWhen(s.datetime, lang)}
                    className={`min-h-10 rounded-lg border px-2.5 py-1.5 text-xs font-bold ${slot === s.datetime
                      ? 'border-blue-600 bg-blue-600 text-white'
                      : 'border-line bg-surface text-ink hover:border-blue-400'}`}>
                    {formatWhen(s.datetime, lang)}
                  </button>
                ))}
              </div>
              {loggedIn ? (
                <button type="button" onClick={confirmBooking} disabled={!slot || busy}
                  title={t('تأكيد الحجز بعد مراجعة الطبيب والموعد والرسوم')}
                  className="mt-2 inline-flex min-h-10 items-center gap-1 rounded-lg bg-emerald-600 px-3 py-2 text-xs font-bold text-white hover:bg-emerald-700 disabled:opacity-50">
                  <CalendarCheck className="h-4 w-4" aria-hidden="true" />
                  {busy ? t('جارٍ الحجز…') : t('تأكيد الحجز')}
                </button>
              ) : (
                <Link to="/login" className="mt-2 inline-block min-h-10 rounded-lg bg-blue-600 px-3 py-2 text-xs font-bold text-white">
                  {t('سجّل دخولك لإتمام الحجز')}
                </Link>
              )}
            </>
          )}
        </div>
      ) : (
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <span className="text-xs font-bold text-amber-700">
            {t('الحجز الإلكتروني غير متاح حاليًا — تواصل مع العيادة')}
          </span>
          {doctor.phone && (
            <a href={`tel:${doctor.phone}`} title={t('الاتصال بالعيادة')}
              className="inline-flex min-h-10 items-center gap-1 rounded-lg border border-line px-3 py-2 text-xs font-bold text-ink hover:border-blue-400">
              <Phone className="h-3.5 w-3.5" aria-hidden="true" />
              <span dir="ltr">{doctor.phone}</span>
            </a>
          )}
          <Link to={`/doctors/${doctor.id}`} title={t('فتح صفحة الطبيب')}
            className="inline-flex min-h-10 items-center rounded-lg border border-line px-3 py-2 text-xs font-bold text-ink hover:border-blue-400">
            {t('صفحة الطبيب')}
          </Link>
        </div>
      )}
      {note && <p className="mt-2 text-xs font-bold text-rose-600" role="alert">{note}</p>}
    </li>
  )
}

function AppointmentCard({ appointment, onCancelled }) {
  const { t, lang } = useLanguage()
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState('')
  const cancellable = ['scheduled', 'confirmed'].includes(appointment.status)

  const cancel = async () => {
    if (!window.confirm(t('تأكيد إلغاء الحجز #{id}؟ لن يُلغى شيء إلا بتأكيدك.', { id: appointment.id }))) return
    setBusy(true); setNote('')
    try {
      const data = await callBooking(`/api/ai/booking/appointments/${appointment.id}/cancel`, {
        method: 'POST', body: JSON.stringify({ confirmed: true }),
      })
      onCancelled(data)
    } catch (err) {
      setNote(t(err.message))
    } finally { setBusy(false) }
  }

  return (
    <li className="rounded-xl border border-line bg-surface p-3 text-start">
      <p className="text-sm font-bold text-ink">
        {t('حجز #{id}', { id: appointment.id })} — {appointment.doctor?.name || ''}
      </p>
      <p className="mt-0.5 text-xs text-ink-muted">
        {formatWhen(appointment.appointment_date, lang)} — {t(appointment.status_label)}
        {appointment.fee != null && ` — ${t('الرسوم المسجلة: {fee} جنيه', { fee: appointment.fee })}`}
      </p>
      {cancellable && (
        <button type="button" onClick={cancel} disabled={busy}
          title={t('إلغاء هذا الحجز بعد التأكيد')}
          className="mt-2 min-h-10 rounded-lg border border-rose-300 px-3 py-2 text-xs font-bold text-rose-700 hover:bg-rose-50 disabled:opacity-50">
          {busy ? t('جارٍ الإلغاء…') : t('إلغاء الحجز')}
        </button>
      )}
      {note && <p className="mt-2 text-xs font-bold text-rose-600" role="alert">{note}</p>}
    </li>
  )
}

// booking: حمولة الخادم {kind, doctors|appointments|appointment, ...}
// onUpdate(patch): تحديث رسالة المساعد نفسها فورًا بلا Refresh.
export default function AssistantBooking({ booking, onUpdate }) {
  if (!booking) return null

  const booked = (data) => {
    onUpdate({
      booking: { kind: 'status', appointment: data.appointment },
      content: data.message,
    })
  }
  const cancelled = (data) => {
    onUpdate({
      booking: { kind: 'status', appointment: data.appointment },
      content: data.message,
    })
  }

  return (
    <div className="mt-2">
      {booking.kind === 'search' && (
        <ul className="space-y-2">
          {(booking.doctors || []).map(doctor => (
            <DoctorCard key={doctor.id} doctor={doctor}
              slots={booking.slots_by_doctor?.[String(doctor.id)]}
              onSlots={(id, slots) => onUpdate({
                booking: { ...booking, slots_by_doctor: { ...(booking.slots_by_doctor || {}), [String(id)]: slots } },
              })}
              onBooked={booked} />
          ))}
        </ul>
      )}
      {(booking.kind === 'my_appointments' || booking.kind === 'cancel_confirm') && (
        <ul className="space-y-2">
          {(booking.appointments || (booking.appointment ? [booking.appointment] : [])).map(appt => (
            <AppointmentCard key={appt.id} appointment={appt} onCancelled={cancelled} />
          ))}
        </ul>
      )}
      {booking.kind === 'status' && booking.appointment && (
        <ul className="space-y-2">
          <AppointmentCard appointment={booking.appointment} onCancelled={cancelled} />
        </ul>
      )}
    </div>
  )
}

// بحث الشريحة من خارج المكوّن: يحدّث الرسالة نفسها بنتائج الأداة.
export async function searchSpecialtyIntoMessage(specialty, onUpdate, t) {
  const data = await callBooking('/api/ai/booking/search', {
    method: 'POST', body: JSON.stringify({ specialty }),
  })
  const first = (data.doctors || []).find(d => d.bookable)
  let slotsByDoctor = {}
  if (first) {
    const avail = await callBooking(`/api/ai/booking/doctors/${first.id}/availability?days=14`)
    slotsByDoctor = { [String(first.id)]: (avail.slots || []).slice(0, 12) }
  }
  onUpdate({
    booking: { kind: 'search', ...data, slots_by_doctor: slotsByDoctor },
    content: data.bookable_count
      ? t('أطباء {specialty} القابلون للحجز الإلكتروني — اختر الطبيب والموعد ثم أكّد الحجز.', { specialty: t(specialty) })
      : (data.message || t('لا يوجد طبيب قابل للحجز الإلكتروني حاليًا — تواصل مع العيادة أو تصفح الدليل.')),
  })
}
