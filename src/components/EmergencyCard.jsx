import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  AlertTriangle, Bell, Droplets, MapPin, MessageCircle, Phone, ShieldCheck, Smartphone,
} from 'lucide-react'
import { useAuth } from '../contexts/AuthContext'

const BLOOD_TYPES = ['', 'A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-']

// قراءة موقع جديدة لحظة الإنذار بدقة عالية: ننتظر أفضل قراءة متاحة
// حتى 6 ثوانٍ (أو دقة ≤ 20 مترًا) بدون تعطيل الإرسال، ولا نستخدم
// موقعًا مخزنًا قديمًا أبدًا.
function freshLocation() {
  return new Promise((resolve) => {
    if (!navigator.geolocation) return resolve(null)
    let best = null
    let done = false
    const finish = () => {
      if (done) return
      done = true
      navigator.geolocation.clearWatch(watchId)
      resolve(best)
    }
    const watchId = navigator.geolocation.watchPosition(
      (pos) => {
        const reading = {
          lat: pos.coords.latitude,
          lng: pos.coords.longitude,
          accuracy: pos.coords.accuracy,
          at: new Date(pos.timestamp).toLocaleString('ar-EG'),
        }
        if (!best || reading.accuracy < best.accuracy) best = reading
        if (best.accuracy <= 20) finish()
      },
      () => finish(),
      { enableHighAccuracy: true, maximumAge: 0, timeout: 8000 },
    )
    setTimeout(finish, 6000)
  })
}

function waPhone(phone) {
  let digits = String(phone || '').replace(/\D/g, '')
  if (digits.startsWith('0020')) digits = digits.slice(2)
  if (digits.startsWith('0')) digits = '20' + digits.slice(1)
  return digits
}

// بطاقة طوارئ المستخدم + زر إنذار يصل جهة الاتصال داخل صحتي تلقائيًا
// (إشعار فوري + داخل الحساب إن كانت مشتركة)، وواتساب/SMS بضغطة منه.
export default function EmergencyCard() {
  const { token, isAuthenticated } = useAuth()
  const [card, setCard] = useState(null)
  const [editing, setEditing] = useState(false)
  const [form, setForm] = useState({ blood_type: '', emergency_contact_name: '', emergency_contact_phone: '' })
  const [message, setMessage] = useState('')
  const [confirming, setConfirming] = useState(false)
  const [sending, setSending] = useState(false)
  const [result, setResult] = useState(null)
  const [lastLocation, setLastLocation] = useState(null)

  const headers = { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' }

  const load = useCallback(async () => {
    if (!isAuthenticated) return
    const res = await fetch('/api/emergency/card', { headers })
    if (res.ok) {
      const data = await res.json()
      setCard(data.card)
      setForm({
        blood_type: data.card.blood_type || '',
        emergency_contact_name: data.card.emergency_contact_name || '',
        emergency_contact_phone: data.card.emergency_contact_phone || '',
      })
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isAuthenticated, token])

  useEffect(() => { load() }, [load])

  if (!isAuthenticated) {
    return (
      <div className="rounded-2xl border border-red-100 bg-white p-5 text-center shadow-sm">
        <ShieldCheck className="mx-auto h-8 w-8 text-red-500" />
        <h3 className="mt-2 text-lg font-bold text-gray-900">بطاقة الطوارئ</h3>
        <p className="mt-1 text-sm text-gray-600">
          سجّل دخولك لتظهر بطاقة طوارئك (فصيلة الدم، الحساسية، الأدوية، جهة اتصال الطوارئ)
          وتقدر تبعت إنذارًا فوريًا لجهة اتصالك.
        </p>
        <Link to="/login" className="mt-4 inline-block rounded-xl bg-red-600 px-5 py-2.5 text-sm font-bold text-white hover:bg-red-700">
          تسجيل الدخول
        </Link>
      </div>
    )
  }

  if (!card) return null

  const save = async () => {
    const res = await fetch('/api/emergency/card', {
      method: 'PUT', headers, body: JSON.stringify(form),
    })
    const data = await res.json().catch(() => ({}))
    if (res.ok) {
      setCard(data.card)
      setEditing(false)
      setMessage('تم حفظ بطاقة الطوارئ')
    } else {
      setMessage(data.message || 'تعذر الحفظ')
    }
  }

  const summaryText = (loc) => {
    const lines = [
      '🆘 أحتاج مساعدة طارئة الآن.',
      loc
        ? `موقعي: https://www.google.com/maps?q=${loc.lat},${loc.lng} (دقة ±${Math.round(loc.accuracy)} متر${loc.accuracy > 100 ? ' — موقع تقريبي' : ''}، ${loc.at})`
        : 'موقعي غير متاح حاليًا.',
      `فصيلة الدم: ${card.blood_type || 'غير مسجلة'}`,
      `الحساسية: ${card.allergies?.join('، ') || 'لا يوجد مسجل'}`,
      `الأمراض المزمنة: ${card.chronic_diseases?.join('، ') || 'لا يوجد مسجل'}`,
      `الأدوية الحالية: ${card.medications?.join('، ') || 'لا يوجد مسجل'}`,
    ]
    return lines.join('\n')
  }

  const launchAlarm = async () => {
    setSending(true)
    setResult(null)
    const loc = await freshLocation()
    setLastLocation(loc)
    try {
      const res = await fetch('/api/emergency/sos', {
        method: 'POST',
        headers,
        body: JSON.stringify({
          latitude: loc?.lat,
          longitude: loc?.lng,
          accuracy_m: loc?.accuracy,
          located_at: loc?.at,
          location_text: loc ? `${loc.lat.toFixed(5)}, ${loc.lng.toFixed(5)}` : '',
          emergency_type: 'SOS',
          severity: 'critical',
          description: 'إنذار طوارئ من بطاقة الطوارئ',
        }),
      })
      const data = await res.json().catch(() => ({}))
      if (res.ok) {
        setResult(data)
      } else {
        setMessage(data.message || 'تعذر إرسال الإنذار')
      }
    } catch {
      setMessage('تعذر إرسال الإنذار — اتصل بالإسعاف 123')
    } finally {
      setSending(false)
      setConfirming(false)
    }
  }

  const contactPhone = card.emergency_contact_phone
  const alarmText = encodeURIComponent(summaryText(lastLocation))

  return (
    <div className="space-y-4">
      {/* البطاقة */}
      <div className="overflow-hidden rounded-2xl border-2 border-red-200 bg-white shadow-sm">
        <div className="flex items-center justify-between bg-red-600 px-5 py-3 text-white">
          <h3 className="flex items-center gap-2 text-lg font-black">
            <ShieldCheck className="h-6 w-6" /> بطاقة الطوارئ
          </h3>
          <button type="button" onClick={() => setEditing(v => !v)}
            className="rounded-lg bg-white/20 px-3 py-1.5 text-xs font-bold hover:bg-white/30">
            {editing ? 'إغلاق' : 'تعديل'}
          </button>
        </div>
        <div className="space-y-3 p-5 text-base">
          <p className="text-2xl font-black text-gray-900">{card.name}</p>
          <div className="grid gap-3 sm:grid-cols-2">
            <p className="flex items-center gap-2">
              <Droplets className="h-5 w-5 text-red-500" />
              فصيلة الدم: <b className="text-xl">{card.blood_type || 'غير مسجلة'}</b>
            </p>
            <p>الحساسية: <b>{card.allergies?.join('، ') || 'لا يوجد مسجل'}</b></p>
            <p>الأمراض المزمنة: <b>{card.chronic_diseases?.join('، ') || 'لا يوجد مسجل'}</b></p>
            <p>الأدوية الحالية: <b>{card.medications?.join('، ') || 'لا يوجد مسجل'}</b></p>
            <p className="sm:col-span-2">
              جهة اتصال الطوارئ:{' '}
              <b>{card.emergency_contact_name || 'غير مسجلة'}</b>
              {contactPhone && (
                <a href={`tel:${contactPhone}`} dir="ltr" className="mr-2 font-bold text-blue-700 hover:underline">
                  {contactPhone}
                </a>
              )}
            </p>
          </div>
          <p className="text-xs text-gray-500">
            الحساسية والأمراض والأدوية تأتي من ملفك الطبي — عدّلها من صفحة الملف الطبي.
          </p>
          {message && <p className="text-sm font-semibold text-emerald-700">{message}</p>}

          {editing && (
            <div className="space-y-3 border-t border-gray-100 pt-4">
              <label className="block text-sm font-semibold text-gray-800">
                فصيلة الدم
                <select value={form.blood_type}
                  onChange={e => setForm(f => ({ ...f, blood_type: e.target.value }))}
                  className="mt-1 w-full rounded-xl border border-gray-200 px-3 py-2.5">
                  {BLOOD_TYPES.map(bt => (
                    <option key={bt} value={bt}>{bt || 'غير مسجلة'}</option>
                  ))}
                </select>
              </label>
              <label className="block text-sm font-semibold text-gray-800">
                اسم جهة اتصال الطوارئ
                <input value={form.emergency_contact_name}
                  onChange={e => setForm(f => ({ ...f, emergency_contact_name: e.target.value }))}
                  className="mt-1 w-full rounded-xl border border-gray-200 px-3 py-2.5" />
              </label>
              <label className="block text-sm font-semibold text-gray-800">
                رقم جهة اتصال الطوارئ
                <input value={form.emergency_contact_phone} dir="ltr"
                  onChange={e => setForm(f => ({ ...f, emergency_contact_phone: e.target.value }))}
                  placeholder="01xxxxxxxxx"
                  className="mt-1 w-full rounded-xl border border-gray-200 px-3 py-2.5 text-left" />
              </label>
              <button type="button" onClick={save}
                className="rounded-xl bg-red-600 px-5 py-2.5 text-sm font-bold text-white hover:bg-red-700">
                حفظ البطاقة
              </button>
            </div>
          )}
        </div>
      </div>

      {/* الإنذار */}
      <div className="rounded-2xl border border-red-100 bg-white p-5 shadow-sm">
        <h3 className="flex items-center gap-2 text-lg font-black text-red-700">
          <AlertTriangle className="h-6 w-6" /> إنذار طوارئ
        </h3>
        {!contactPhone ? (
          <p className="mt-2 text-sm leading-relaxed text-gray-700">
            أضف جهة اتصال طوارئ في البطاقة أولًا (زر «تعديل» بالأعلى) حتى يصلها الإنذار.
            للطوارئ الفورية اتصل بالإسعاف{' '}
            <a href="tel:123" className="font-black text-red-700">123</a>.
          </p>
        ) : confirming ? (
          <div className="mt-3 rounded-xl bg-red-50 p-4">
            <p className="text-sm font-bold leading-relaxed text-red-900">
              سيُرسل إنذار طوارئ الآن إلى {card.emergency_contact_name || 'جهة اتصالك'}،
              ومعه موقعك الحالي الدقيق لحظة الإرسال وملخص بطاقة الطوارئ.
              إن كانت مشتركة في صحتي سيصلها إشعار فوري وتنبيه داخل حسابها تلقائيًا.
            </p>
            <div className="mt-3 flex gap-2">
              <button type="button" onClick={launchAlarm} disabled={sending}
                className="flex-1 rounded-xl bg-red-600 px-4 py-3 text-sm font-black text-white hover:bg-red-700 disabled:opacity-60">
                {sending ? 'جارٍ تحديد الموقع والإرسال…' : 'تأكيد إرسال الإنذار'}
              </button>
              <button type="button" onClick={() => setConfirming(false)} disabled={sending}
                className="rounded-xl border border-gray-200 px-4 py-3 text-sm font-bold text-gray-600 hover:bg-gray-50">
                إلغاء
              </button>
            </div>
          </div>
        ) : (
          <>
            <button type="button" onClick={() => setConfirming(true)}
              className="mt-3 flex w-full items-center justify-center gap-2 rounded-2xl bg-red-600 px-4 py-4 text-lg font-black text-white shadow-lg hover:bg-red-700 active:scale-[0.99]">
              <Bell className="h-6 w-6" /> أرسل إنذار طوارئ
            </button>
            <p className="mt-2 flex items-start gap-1.5 text-xs leading-relaxed text-gray-500">
              <MapPin className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              عند التأكيد يُجلب موقعك الحالي بدقة عالية لحظة الإرسال ويُرسل لجهة اتصالك فقط.
            </p>
          </>
        )}

        {result && (
          <div className="mt-4 rounded-xl bg-emerald-50 p-4 text-sm leading-relaxed text-emerald-900">
            <p className="font-black">تم إطلاق الإنذار</p>
            <p>
              {result.recipient_in_app
                ? `وصل داخل صحتي إلى ${result.notified} جهة اتصال مشتركة${result.push_sent ? `، وإشعار فوري إلى ${result.push_sent} جهاز` : ''}.`
                : 'جهة اتصالك غير مشتركة في صحتي بعد — أرسل لها الرسالة الجاهزة بضغطة واحدة:'}
            </p>
            <p className="mt-1 text-xs">
              {lastLocation
                ? `الموقع المرسل بدقة ±${Math.round(lastLocation.accuracy)} متر (${lastLocation.at})${lastLocation.accuracy > 100 ? ' — موقع تقريبي' : ''}`
                : 'الموقع لم يكن متاحًا، فأُرسل الإنذار بدون موقع.'}
            </p>
          </div>
        )}

        {contactPhone && (
          <div className="mt-4 grid gap-2 sm:grid-cols-3">
            <a href={`https://wa.me/${waPhone(contactPhone)}?text=${alarmText}`}
              target="_blank" rel="noopener noreferrer"
              className="flex items-center justify-center gap-2 rounded-xl bg-emerald-600 px-3 py-3 text-sm font-bold text-white hover:bg-emerald-700">
              <MessageCircle className="h-5 w-5" /> واتساب بضغطة
            </a>
            <a href={`sms:${contactPhone}?&body=${alarmText}`}
              className="flex items-center justify-center gap-2 rounded-xl border border-gray-200 px-3 py-3 text-sm font-bold text-gray-700 hover:bg-gray-50">
              <Smartphone className="h-5 w-5" /> رسالة SMS
            </a>
            <a href="tel:123"
              className="flex items-center justify-center gap-2 rounded-xl bg-red-700 px-3 py-3 text-sm font-black text-white hover:bg-red-800">
              <Phone className="h-5 w-5" /> إسعاف 123
            </a>
          </div>
        )}
      </div>

      {/* شاشة القفل */}
      <div className="rounded-2xl border border-gray-100 bg-white p-5 shadow-sm">
        <h3 className="text-lg font-bold text-gray-900">بطاقتك على شاشة قفل موبايلك</h3>
        <p className="mt-1 text-sm leading-relaxed text-gray-600">
          الموقع نفسه لا يمكن أن يظهر على شاشة القفل — هذه إعدادات الموبايل نفسه.
          فعّلها مرة واحدة لتصل فرق الإسعاف لبياناتك حتى وموبايلك مقفل:
        </p>
        <div className="mt-3 grid gap-3 sm:grid-cols-2 text-sm leading-relaxed text-gray-700">
          <div className="rounded-xl bg-gray-50 p-4">
            <p className="font-bold text-gray-900">آيفون — الهوية الطبية Medical ID</p>
            <ol className="mt-2 list-decimal space-y-1 pr-5">
              <li>افتح تطبيق «صحتي» Health في الآيفون.</li>
              <li>اضغط صورتك أعلى الشاشة ثم «الهوية الطبية».</li>
              <li>املأ فصيلة الدم والحساسية والأدوية وجهة اتصال الطوارئ.</li>
              <li>فعّل «إظهار عند القفل» Show When Locked ثم احفظ.</li>
            </ol>
          </div>
          <div className="rounded-xl bg-gray-50 p-4">
            <p className="font-bold text-gray-900">أندرويد — معلومات الطوارئ</p>
            <ol className="mt-2 list-decimal space-y-1 pr-5">
              <li>افتح «الإعدادات» ثم «الأمان وحالات الطوارئ» (أو ابحث عن «معلومات الطوارئ»).</li>
              <li>املأ المعلومات الطبية وجهات اتصال الطوارئ.</li>
              <li>فعّل إظهارها على شاشة القفل إن وُجد الخيار في جهازك.</li>
              <li>ثبّت تطبيق صحتي وافتحه من الأيقونة لتصلك الإشعارات.</li>
            </ol>
          </div>
        </div>
      </div>
    </div>
  )
}
