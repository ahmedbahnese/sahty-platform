import { useState, useEffect, useCallback, useMemo, useRef } from 'react'
import { useLanguage } from '../contexts/LanguageContext'
import { useAuth } from '../contexts/AuthContext'
import {
  AlertTriangle, Ambulance, Phone, MapPin, Navigation, Heart,
  Zap, Shield, QrCode, Users, Plus, Trash2, CheckCircle,
  Clock, Activity, Bell, X, ChevronDown, ChevronUp
} from 'lucide-react'
import EmergencyCard from '../components/EmergencyCard'
import { printEmergencyCard } from '../lib/printDocument'
import { accuracyQuality, formatDistance, getAccuratePosition, reverseGeocodePlace } from '../lib/location'

const API = '/api'

/* ──────────────── helpers ──────────────── */
const SEVERITY_CFG = {
  critical: { label: 'حرج — يهدد الحياة',       color: 'text-red-700',    bg: 'bg-red-100'    },
  urgent:   { label: 'عاجل — تدخل سريع',         color: 'text-orange-700', bg: 'bg-orange-100' },
  moderate: { label: 'متوسط — رعاية طبية',        color: 'text-yellow-700', bg: 'bg-yellow-100' },
  minor:    { label: 'بسيط — غير عاجل',           color: 'text-green-700',  bg: 'bg-green-100'  },
}
const EMERGENCY_TYPES = [
  'نوبة قلبية','صعوبة في التنفس','نزيف شديد','فقدان الوعي',
  'حادث سير','كسور','حروق','تسمم','سكتة دماغية','ألم شديد','أخرى',
]
const RELATIONSHIPS = ['أب','أم','زوج/زوجة','ابن/ابنة','أخ/أخت','صديق','أخرى']

/* ──────────────── component ──────────────── */
export default function EmergencyPage() {
  const { t, lang } = useLanguage()
  const { token, isAuthenticated } = useAuth()
  const [tab, setTab]     = useState('sos')
  const [toast, setToast] = useState(null)
  const [busy, setBusy]   = useState(false)

  /* location */
  const [coords, setCoords]           = useState(null)
  const [locStatus, setLocStatus]     = useState('')
  const [locLoading, setLocLoading]   = useState(false)
  const [placeName, setPlaceName]     = useState('')

  /* SOS */
  const [sosActive, setSosActive]     = useState(false)
  const [sosResult, setSosResult]     = useState(null)
  const [sosMessage, setSosMessage]   = useState('')
  const [sosLocInfo, setSosLocInfo]   = useState(null)
  const [sosCountdown, setSosCountdown] = useState(0)
  const sosTimer = useRef(null)

  /* ambulance form */
  const [ambForm, setAmbForm] = useState({
    caller_name:'', caller_phone:'', location_text:'',
    emergency_type:'', severity:'urgent', description:'',
  })
  const [ambResult, setAmbResult]   = useState(null)
  const [nearHospitals, setNearHospitals] = useState(null)
  const [manualGov, setManualGov] = useState('')

  /* QR */
  const [qrData, setQrData]         = useState(null)
  const [shareAccessLog, setShareAccessLog] = useState([])
  const [qrLoading, setQrLoading]   = useState(false)
  const [qrEditing, setQrEditing]   = useState(false)
  const [qrEditForm, setQrEditForm] = useState({ blood_type:'', phone:'', ec_name:'', ec_phone:'' })

  /* family */
  const [contacts, setContacts]     = useState([])
  const [familyMembers, setFamilyMembers] = useState([])
  const [familyGroups, setFamilyGroups]   = useState([])
  const [contactForm, setContactForm] = useState({ name:'', phone:'', relationship:'أب', is_primary:false, save_as_family_member:false, group_id:'', new_group_name:'' })
  const [showContactForm, setShowContactForm] = useState(false)

  /* alerts history */
  const [alerts, setAlerts]         = useState([])
  const [editingAlertId, setEditingAlertId] = useState(null)
  const [editingAlert, setEditingAlert] = useState(null)

  const hdr = useMemo(() => ({ Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' }), [token])

  const showToast = (msg, type='success') => {
    setToast({ msg, type })
    setTimeout(() => setToast(null), 3500)
  }

  /* ── Geolocation ── */
  const loadHospitals = useCallback(async (params) => {
    try {
      const res = await fetch(`/api/facilities?${new URLSearchParams({ type: 'hospital', per_page: '5', ...params })}`)
      const data = res.ok ? await res.json() : null
      setNearHospitals((data?.facilities || []).map(h => ({
        ...h,
        name: h.name || h.name_ar || h.name_en || '',
        address: h.address || h.full_address || '',
        phone: h.phone || h.phone_numbers || '',
      })))
    } catch { setNearHospitals([]) }
  }, [])
  const getLocation = useCallback(async () => {
    setLocLoading(true)
    setLocStatus(t('جاري تحديد موقعك بدقة… فعّل GPS وانتظر ثواني.'))
    try {
      // قراءات متكررة واختيار الأدق (مهلة أقصر لطبيعة الطوارئ).
      const best = await getAccuratePosition({ maxWaitMs: 8000, targetAccuracy: 30 })
      setCoords({ lat: best.lat, lng: best.lng, accuracy: best.accuracy })
      setPlaceName('')
      reverseGeocodePlace(best.lat, best.lng, lang).then(name => {
        if (!name) return
        setPlaceName(name)
        setAmbForm(f => ({ ...f, location_text: name }))
        setLocStatus(prev => `${t('موقعك: {place}', { place: name })} — ${prev}`)
      })
      setAmbForm(f => ({ ...f, location_text: `${best.lat.toFixed(5)}, ${best.lng.toFixed(5)}` }))
      setLocStatus(accuracyQuality(best.accuracy) === 'weak'
        ? t('تم تحديد موقع تقريبي بدقة ±{accuracy} متر — الترتيب تقريبي. فعّل GPS واخرج لمكان مفتوح ثم حدّث الموقع، أو اختر محافظتك يدويًا.', { accuracy: Math.round(best.accuracy) })
        : t('تم تحديد موقعك بدقة ±{accuracy} متر. دي أقرب المستشفيات الحقيقية مرتبة بالمسافة الفعلية.', { accuracy: Math.round(best.accuracy) }))
      loadHospitals({ nearest: '1', lat: best.lat, lng: best.lng })
    } catch (err) {
      setLocStatus(err?.code === 'denied'
        ? t('رفضت إذن الموقع. فعّله من إعدادات المتصفح، أو اختر محافظتك يدويًا بالأسفل.')
        : t('تعذر تحديد موقعك بدقة. فعّل GPS وحاول تاني، أو اختر محافظتك يدويًا بالأسفل.'))
    } finally {
      setLocLoading(false)
    }
  }, [t, lang, loadHospitals])

  /* ── SOS countdown ── */
  const startSosCountdown = () => {
    if (sosCountdown > 0) { cancelSos(); return }
    setSosCountdown(5)
    sosTimer.current = setInterval(() => {
      setSosCountdown(prev => {
        if (prev <= 1) { clearInterval(sosTimer.current); sendSos(); return 0 }
        return prev - 1
      })
    }, 1000)
  }
  const cancelSos = () => {
    clearInterval(sosTimer.current)
    setSosCountdown(0)
  }
  const sendSos = async () => {
    setBusy(true)
    try {
      // قراءة GPS لحظية عالية الدقة لحظة الإرسال، لا موقع قديم محفوظ.
      // لو تعذرت، نرسل بآخر قراءة متاحة مع تصريح إنها قديمة، أو بلا موقع.
      let loc = null
      let quality = 'unavailable'
      try {
        const best = await getAccuratePosition({ maxWaitMs: 8000, targetAccuracy: 30 })
        loc = { lat: best.lat, lng: best.lng, accuracy: best.accuracy, at: best.at }
        quality = best.accuracy > 100 ? 'approx' : 'fresh'
        setCoords({ lat: best.lat, lng: best.lng, accuracy: best.accuracy })
        reverseGeocodePlace(best.lat, best.lng, lang).then(name => { if (name) setPlaceName(name) })
      } catch {
        if (coords) {
          loc = { lat: coords.lat, lng: coords.lng, accuracy: coords.accuracy, at: null }
          quality = 'stale'
        }
      }
      setSosLocInfo(loc ? { ...loc, quality } : { quality })
      const body = {
        latitude:      loc?.lat,
        longitude:     loc?.lng,
        accuracy_m:    loc?.accuracy,
        located_at:    loc?.at ? new Date(loc.at).toLocaleString(lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn') : '',
        location_quality: quality,
        location_text: loc ? (placeName || `${loc.lat.toFixed(5)}, ${loc.lng.toFixed(5)}`) : '',
        emergency_type:'SOS',
        severity:      'critical',
        description:   'طلب استغاثة طارئة',
        message:       sosMessage.trim(),
      }
      const res  = await fetch(`${API}/emergency/sos`, { method:'POST', headers: hdr, body: JSON.stringify(body) })
      const data = await res.json()
      if (res.ok) { setSosActive(true); setSosResult(data); loadAlerts() }
      else showToast(data.message || t('حدث خطأ'), 'error')
    } finally { setBusy(false) }
  }

  /* ── Ambulance ── */
  const submitAmbulance = async e => {
    e.preventDefault()
    setBusy(true)
    try {
      const body = { ...ambForm, latitude: coords?.lat, longitude: coords?.lng }
      const res  = await fetch(`${API}/emergency/ambulance`, { method:'POST', headers: hdr, body: JSON.stringify(body) })
      const data = await res.json()
      if (res.ok) { setAmbResult(data); showToast(t('تم تسجيل طلبك في صحتي فقط — اتصل بالإسعاف 123 فورًا')); loadAlerts() }
      else showToast(data.message || t('حدث خطأ'), 'error')
    } finally { setBusy(false) }
  }

  /* ── QR ── */
  const loadQR = useCallback(async () => {
    if (!isAuthenticated) return
    setQrLoading(true)
    try {
      const res = await fetch(`${API}/emergency/qr`, { headers: hdr })
      if (res.ok) setQrData(await res.json())
      const logRes = await fetch(`${API}/emergency/share-token/access-log`, { headers: hdr })
      if (logRes.ok) setShareAccessLog((await logRes.json()).access_log || [])
    } finally { setQrLoading(false) }
    }, [isAuthenticated, hdr])
  /* ── Family contacts ── */
  const loadContacts = useCallback(async () => {
    if (!isAuthenticated) return
    const res = await fetch(`${API}/emergency/family-contacts`, { headers: hdr })
    if (res.ok) setContacts(await res.json())
    }, [isAuthenticated, hdr])
  const loadFamilyMembers = useCallback(async () => {
    if (!isAuthenticated) return
    const res = await fetch(`${API}/emergency/family-members`, { headers: hdr })
    if (res.ok) {
      const data = await res.json()
      setFamilyMembers(data.members || [])
      setFamilyGroups(data.groups || [])
    }
    }, [isAuthenticated, hdr])

  const addMemberContact = async member => {
    setBusy(true)
    try {
      const res  = await fetch(`${API}/emergency/family-contacts`, { method:'POST', headers: hdr, body: JSON.stringify({ family_member_id: member.id }) })
      const data = await res.json()
      if (res.ok) { showToast(data.duplicate ? t('الفرد مضاف بالفعل في جهات الطوارئ') : t('تمت إضافته لجهات الطوارئ')); loadContacts(); loadFamilyMembers() }
      else showToast(data.message || t('حدث خطأ'), 'error')
    } finally { setBusy(false) }
  }

  const addContact = async e => {
    e.preventDefault()
    setBusy(true)
    try {
      const res  = await fetch(`${API}/emergency/family-contacts`, { method:'POST', headers: hdr, body: JSON.stringify(contactForm) })
      const data = await res.json()
      if (res.ok) { showToast(data.duplicate ? t('رقم الهاتف مضاف بالفعل في جهات الطوارئ') : t('تم الإضافة')); setShowContactForm(false); setContactForm({ name:'', phone:'', relationship:'أب', is_primary:false, save_as_family_member:false, group_id:'', new_group_name:'' }); loadContacts(); loadFamilyMembers() }
      else showToast(data.message || t('حدث خطأ'), 'error')
    } finally { setBusy(false) }
  }

  const deleteContact = async id => {
    if (!confirm(t('حذف جهة الاتصال؟'))) return
    const res = await fetch(`${API}/emergency/family-contacts/${id}`, { method:'DELETE', headers: hdr })
    if (res.ok) { showToast(t('تم الحذف')); loadContacts() }
  }

  const notifyFamily = async alertId => {
    setBusy(true)
    try {
      const res  = await fetch(`${API}/emergency/notify-family/${alertId}`, { method:'POST', headers: hdr })
      const data = await res.json()
      if (res.ok) { showToast(data.message); loadAlerts() }
      else showToast(data.message || t('حدث خطأ'), 'error')
    } finally { setBusy(false) }
  }

  const beginAlertEdit = alert => {
    setEditingAlertId(alert.id)
    setEditingAlert({
      emergency_type: alert.emergency_type || '',
      severity: alert.severity || 'urgent',
      description: alert.description || '',
      location_text: alert.location_text || '',
      caller_name: alert.caller_name || '',
      caller_phone: alert.caller_phone || '',
      latitude: alert.latitude ?? '',
      longitude: alert.longitude ?? '',
    })
  }

  const saveAlertEdit = async event => {
    event.preventDefault()
    if (!editingAlertId || !editingAlert) return
    setBusy(true)
    try {
      const res = await fetch(`${API}/emergency/alerts/${editingAlertId}`, {
        method: 'PUT',
        headers: hdr,
        body: JSON.stringify(editingAlert),
      })
      const data = await res.json()
      if (res.ok) {
        showToast(t('تم حفظ بيانات الطوارئ'))
        setEditingAlertId(null)
        setEditingAlert(null)
        loadAlerts()
      } else showToast(data.message || t('تعذر حفظ البيانات'), 'error')
    } finally { setBusy(false) }
  }

  const setAlertLocation = async () => {
    try {
      const best = await getAccuratePosition({ maxWaitMs: 8000, targetAccuracy: 30 })
      setEditingAlert(form => ({
        ...form,
        latitude: best.lat,
        longitude: best.lng,
        location_text: `${best.lat.toFixed(5)}, ${best.lng.toFixed(5)}`,
      }))
      const place = await reverseGeocodePlace(best.lat, best.lng, lang)
      if (place) {
        setPlaceName(place)
        setEditingAlert(form => (form ? { ...form, location_text: place } : form))
      }
      showToast(place
        ? `${t('موقعك: {place}', { place })} — ${t('تم تحديث موقع التنبيه بدقة ±{accuracy} متر', { accuracy: Math.round(best.accuracy) })}`
        : `${t('تم تحديد موقعك')} — ${t('تم تحديث موقع التنبيه بدقة ±{accuracy} متر', { accuracy: Math.round(best.accuracy) })}`)
    } catch {
      showToast(t('تعذر تحديد الموقع. تحقق من إذن الموقع وفعّل GPS.'), 'error')
    }
  }

  /* ── Alerts ── */
  const loadAlerts = useCallback(async () => {
    if (!isAuthenticated) return
    const res = await fetch(`${API}/emergency/alerts`, { headers: hdr })
    if (res.ok) setAlerts(await res.json())
    }, [isAuthenticated, hdr])
  const resolveAlert = async id => {
    const res = await fetch(`${API}/emergency/alerts/${id}/resolve`, { method:'PUT', headers: hdr })
    if (res.ok) { showToast(t('تم إغلاق التنبيه')); loadAlerts() }
  }
  // حذف إشعار من السجل بعد غلقه فقط (النشط يُغلق أولًا).
  const deleteAlert = async id => {
    if (!window.confirm(t('حذف هذا الإشعار من السجل؟'))) return
    const res = await fetch(`${API}/emergency/alerts/${id}`, { method:'DELETE', headers: hdr })
    if (res.ok) { setAlerts(list => list.filter(a => a.id !== id)); showToast(t('تم حذف الإشعار من السجل')) }
    else showToast(t('تعذر حذف الإشعار — أغلقه أولًا ثم حاول مرة أخرى'), 'error')
  }

  useEffect(() => { loadContacts(); loadAlerts(); loadFamilyMembers() }, [loadContacts, loadAlerts, loadFamilyMembers])

  // While on the Emergency page, offer the standalone emergency app manifest,
  // so installing from here adds "طوارئ صحتي" as its own home-screen app.
  useEffect(() => {
    const link = document.querySelector('link[rel="manifest"]')
    const previous = link ? link.getAttribute('href') : null
    if (link) link.setAttribute('href', '/manifest-emergency.webmanifest')
    return () => { if (link && previous) link.setAttribute('href', previous) }
  }, [])

  useEffect(() => { if (tab === 'qr') loadQR() }, [tab, loadQR])
  useEffect(() => () => clearInterval(sosTimer.current), [])

  /* ──────────────── render helpers ──────────────── */
  const TabBtn = ({ id, label, icon: Icon, badge }) => (
    <button onClick={() => setTab(id)}
      className={`flex-1 flex flex-col items-center gap-1 py-3 text-xs font-medium rounded-xl transition-all
        ${tab === id ? 'bg-red-600 text-white shadow-md shadow-red-200' : 'text-gray-500 hover:bg-gray-100'}`}>
      <Icon size={18} />
      {label}
      {badge > 0 && <span className="absolute -top-1 -right-1 bg-red-500 text-white text-[10px] rounded-full w-4 h-4 flex items-center justify-center">{badge}</span>}
    </button>
  )

  /* ──────────────── main render ──────────────── */
  return (
    <div dir={lang === 'en' ? 'ltr' : 'rtl'} className="min-h-screen bg-red-50/30">
      {/* Toast */}
      {toast && (
        <div className={`fixed top-4 left-1/2 -translate-x-1/2 z-50 px-6 py-3 rounded-xl shadow-lg text-white text-sm font-medium
          ${toast.type==='error' ? 'bg-red-500' : 'bg-green-500'}`}>{t(toast.msg)}</div>
      )}

      {/* ── Hero رأس الصفحة ── */}
      <div className="bg-gradient-to-br from-red-600 via-red-700 to-red-800 text-white pt-10 pb-6 px-4">
        <div className="max-w-2xl mx-auto text-center">
          <div className="w-16 h-16 bg-white/20 rounded-full flex items-center justify-center mx-auto mb-3">
            <AlertTriangle size={30} />
          </div>
          <h1 className="text-2xl font-bold mb-1">{t('خدمات الطوارئ الطبية')}</h1>
          <p className="text-red-100 text-sm">{t('متاح 24/7 للحالات الطارئة')}</p>

          {/* أرقام سريعة */}
          <div className="flex justify-center gap-3 mt-5">
            {[
              { num:'123', label:'إسعاف', Icon: Ambulance },
              { num:'122', label:'شرطة', Icon: Shield },
              { num:'180', label:'إطفاء', Icon: Zap },
            ].map(({ num, label, Icon }) => (
              <a key={num} href={`tel:${num}`}
                className="flex flex-col items-center bg-white/15 hover:bg-white/25 border border-white/25 rounded-xl px-4 py-2.5 transition-colors">
                <Icon size={18} className="mb-0.5" />
                <span className="text-lg font-bold leading-none">{num}</span>
                <span className="text-[10px] opacity-80">{t(label)}</span>
              </a>
            ))}
          </div>
        </div>
      </div>

      {/* ── تبويبات ── */}
      <div className="max-w-2xl mx-auto px-4 pt-5">
        <div className="flex gap-2 bg-white rounded-2xl p-1.5 shadow-sm border border-gray-100 mb-5 relative">
          <TabBtn id="sos"      label="SOS"      icon={AlertTriangle} />
          <TabBtn id="ambulance"label={t('إسعاف')}    icon={Ambulance}    />
          <TabBtn id="qr"       label={t('QR طوارئ')} icon={QrCode}       />
          <TabBtn id="family"   label={t('العائلة')}  icon={Users}        />
          <TabBtn id="history"  label={t('السجل')}    icon={Clock}  badge={alerts.filter(a=>a.status==='active').length} />
        </div>

        {/* ════════════ SOS ════════════ */}
        {tab === 'sos' && (
          <div className="space-y-4 pb-10">
            <EmergencyCard />
            {!isAuthenticated && (
              <div className="bg-yellow-50 border border-yellow-200 rounded-xl p-4 text-sm text-yellow-800 text-center">{t('سجّل دخولك لتفعيل SOS وإشعار العائلة')} </div>
            )}

            {/* SOS Button */}
            <div className="bg-white rounded-2xl shadow-sm border border-gray-100 p-6 text-center">
              {!sosActive ? (
                <>
                  <p className="text-gray-500 text-sm mb-3">{t('اضغط مطوّلاً لتفعيل نداء الاستغاثة')}</p>
                  <div className="mb-5 text-right">
                    <label className="block text-xs font-medium text-gray-600 mb-1">{t('رسالة مع الإنذار (اختياري)')}</label>
                    <textarea rows={2} maxLength={500} value={sosMessage} onChange={e => setSosMessage(e.target.value)}
                      placeholder={t('مثال: أنا في البيت ومحتاج مساعدة بسرعة')}
                      className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-red-400" />
                    <p className="text-[11px] text-gray-400 mt-1">{t('عند الإرسال يُجلب موقعك الحالي بدقة عالية لحظة الإرسال ويصل مع رسالتك لجهات الطوارئ.')}</p>
                  </div>
                  <button
                    onClick={startSosCountdown}
                    disabled={busy || !isAuthenticated}
                    className={`relative w-40 h-40 rounded-full mx-auto flex flex-col items-center justify-center font-black text-white text-2xl shadow-2xl transition-all select-none
                      ${sosCountdown > 0
                        ? 'bg-orange-500 scale-95 animate-pulse'
                        : 'bg-red-600 hover:bg-red-700 active:scale-95 hover:shadow-red-300'
                      } disabled:opacity-50`}>
                    {sosCountdown > 0 ? (
                      <>
                        <span className="text-5xl font-black">{sosCountdown}</span>
                        <span className="text-xs font-normal mt-1 opacity-80">{t('اضغط للإلغاء')}</span>
                      </>
                    ) : (
                      <>
                        <AlertTriangle size={36} />
                        <span className="text-lg mt-1">SOS</span>
                      </>
                    )}
                  </button>
                  {sosCountdown > 0 && (
                    <p className="text-orange-600 text-sm mt-4 font-medium animate-pulse">
                      {t('سيُرسل النداء خلال {count} ثوانٍ...', { count: sosCountdown })}
                    </p>
                  )}
                </>
              ) : (
                <div className="space-y-3">
                  <div className="w-16 h-16 bg-green-100 rounded-full flex items-center justify-center mx-auto">
                    <CheckCircle size={32} className="text-green-600" />
                  </div>
                  <p className="text-green-700 font-bold text-lg">{t('تم إرسال SOS!')}</p>
                  {sosResult && (
                    <div className="bg-gray-50 rounded-xl p-3 text-sm text-right space-y-1">
                      <p className="text-gray-600">{t('رقم التنبيه:')} <span className="font-bold">#{sosResult.alert?.id}</span></p>
                      <p className="text-gray-600">{t('جهات أسرية مُشعَرة:')} <span className="font-bold">{sosResult.notified} / {sosResult.contacts_count}</span></p>
                      {sosLocInfo?.lat ? (
                        <p className="text-gray-600">{placeName ? `${t('موقعك: {place}', { place: placeName })} — ` : `${t('تم تحديد موقعك')} — `}{t('الموقع المرسل بدقة ±{accuracy} متر', { accuracy: Math.round(sosLocInfo.accuracy || 0) })}
                          {sosLocInfo.quality === 'approx' && t(' — موقع تقريبي')}
                          {sosLocInfo.quality === 'stale' && t(' — آخر موقع متاح، قد لا يكون الحالي')}</p>
                      ) : (
                        <p className="text-amber-700">{t('الموقع لم يكن متاحًا، فأُرسل الإنذار بدون موقع. فعّل GPS وإذن الموقع.')}</p>
                      )}
                      {sosResult.contact_phones?.length > 0 && sosResult.share_text && (
                        <div className="flex flex-wrap gap-2 pt-2">
                          {sosResult.contact_phones.map(phone => (
                            <span key={phone} className="flex gap-1">
                              <a href={`https://wa.me/${String(phone).replace(/\D/g, '').replace(/^0/, '20')}?text=${encodeURIComponent(sosResult.share_text)}`}
                                target="_blank" rel="noopener noreferrer"
                                className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-bold text-white hover:bg-emerald-700">{t('واتساب')} {phone}</a>
                              <a href={`sms:${phone}?&body=${encodeURIComponent(sosResult.share_text)}`}
                                className="rounded-lg border border-gray-200 px-3 py-1.5 text-xs font-bold text-gray-700 hover:bg-gray-50">{t('رسالة SMS')}</a>
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  )}
                  <button onClick={() => { setSosActive(false); setSosResult(null) }}
                    className="text-sm text-red-600 hover:underline">{t('إلغاء التنبيه')}</button>
                </div>
              )}
            </div>

            {/* تحديد الموقع */}
            <div className="bg-white rounded-2xl shadow-sm border border-gray-100 p-4">
              <h3 className="font-semibold text-gray-800 mb-3 flex items-center gap-2"><MapPin size={16} className="text-red-500" /> {t('تحديد الموقع')}</h3>
              <button onClick={getLocation} disabled={locLoading}
                className="w-full flex items-center justify-center gap-2 border border-red-200 bg-red-50 hover:bg-red-100 text-red-700 rounded-xl py-2.5 text-sm font-medium transition-colors disabled:opacity-60">
                <Navigation size={15} />
                {locLoading ? t('جاري التحديد...') : coords ? t('تحديث الموقع') : t('تحديد موقعي الآن')}
              </button>
              {locStatus && <p className="text-xs text-gray-500 mt-2 text-center">{t(locStatus)}</p>}
              {coords && (
                <div className="mt-3 flex items-center justify-between bg-green-50 rounded-lg px-3 py-2">
                  <span className="min-w-0 text-xs font-semibold text-green-800">
                    {placeName ? t('موقعك: {place}', { place: placeName }) : t('تم تحديد موقعك')}
                    <span className="block font-mono font-normal">{coords.lat.toFixed(5)}, {coords.lng.toFixed(5)} · ±{Math.round(coords.accuracy || 0)} {t('متر')}</span>
                  </span>
                  <a href={`https://maps.google.com/?q=${coords.lat},${coords.lng}`} target="_blank" rel="noopener noreferrer"
                    className="text-xs text-blue-600 hover:underline flex items-center gap-1">
                    <Navigation size={11} /> {t('خرائط')} </a>
                </div>
              )}
            </div>

            {/* إسعافات أولية */}
            <div className="bg-white rounded-2xl shadow-sm border border-gray-100 p-4">
              <h3 className="font-semibold text-gray-800 mb-3 flex items-center gap-2"><Heart size={16} className="text-red-500" /> {t('إسعافات أولية سريعة')}</h3>
              <div className="grid grid-cols-1 gap-2.5">
                {[
                  { title:'نزيف شديد', color:'bg-red-50 border-red-100', tc:'text-red-800',
                    steps:['اضغط مباشرة على الجرح','ارفع العضو المصاب','لا تزيل الضمادة المشبعة','اطلب مساعدة فوراً'] },
                  { title:'توقف التنفس', color:'bg-blue-50 border-blue-100', tc:'text-blue-800',
                    steps:['تحقق من الاستجابة','افتح مجرى الهواء','ابدأ الإنعاش (30 ضغطة + 2 نفخة)','استمر حتى وصول الإسعاف'] },
                  { title:'فقدان الوعي', color:'bg-purple-50 border-purple-100', tc:'text-purple-800',
                    steps:['تحقق من التنفس','ضع في وضع الإفاقة الجانبي','لا تترك المريض وحده','اتصل بالإسعاف فوراً'] },
                ].map(item => (
                  <div key={item.title} className={`${item.color} border rounded-xl p-3`}>
                    <p className={`font-semibold text-sm ${item.tc} mb-1.5`}>{t(item.title)}</p>
                    <ul className="space-y-0.5">
                      {item.steps.map((s,i) => (
                        <li key={i} className={`text-xs ${item.tc} opacity-80 flex items-start gap-1.5`}>
                          <span className="font-bold mt-px">{i+1}.</span>{t(s)}
                        </li>
                      ))}
                    </ul>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}

        {/* ════════════ إسعاف ════════════ */}
        {tab === 'ambulance' && (
          <div className="pb-10">
            <div className="bg-white rounded-2xl shadow-sm border border-gray-100 p-5">
              <h2 className="font-bold text-gray-800 mb-4 flex items-center gap-2">
                <Ambulance size={18} className="text-red-500" /> {t('طلب إسعاف')} </h2>

              {ambResult ? (
                <div className="text-center space-y-4 py-4">
                  <div className="w-16 h-16 bg-red-100 rounded-full flex items-center justify-center mx-auto">
                    <AlertTriangle size={30} className="text-red-600" />
                  </div>
                  <p className="text-red-700 font-bold">{t('تم تسجيل طلبك في صحتي فقط، ولم يُرسَل إلى أي جهة إسعاف.')}</p>
                  <a href="tel:123" className="flex items-center justify-center gap-2 w-full rounded-xl bg-red-600 px-4 py-3 text-base font-extrabold text-white hover:bg-red-700">
                    <Phone size={18} /> {t('اتصل بالإسعاف 123 فورًا')}
                  </a>
                  <div className="bg-gray-50 rounded-xl p-3 text-sm text-right space-y-1">
                    <p>{t('رقم المرجع:')} <span className="font-mono font-bold text-red-600">{ambResult.ref_number}</span></p>
                    <p className="text-gray-500 text-xs">{t('احتفظ بهذا الرقم للمتابعة')}</p>
                  </div>
                  <button onClick={() => setAmbResult(null)} className="text-sm text-blue-600 hover:underline">{t('طلب جديد')}</button>
                </div>
              ) : (
                <form onSubmit={submitAmbulance} className="space-y-4">
                  <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-sm font-bold text-red-800">
                    {t('هذا النموذج يسجّل طلبك في صحتي فقط ولا يصل إلى أي جهة إسعاف. في الطوارئ اتصل بالإسعاف على 123 فورًا.')}
                    <a href="tel:123" className="mt-2 flex items-center justify-center gap-2 rounded-lg bg-red-600 px-4 py-2.5 font-extrabold text-white hover:bg-red-700">
                      <Phone size={16} /> {t('اتصل بالإسعاف 123 فورًا')}
                    </a>
                  </div>
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label className="block text-xs font-medium text-gray-600 mb-1">{t('الاسم *')}</label>
                      <input required className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-red-400"
                        value={ambForm.caller_name} onChange={e => setAmbForm(f=>({...f,caller_name:e.target.value}))} placeholder={t('اسمك الكامل')} />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-gray-600 mb-1">{t('الهاتف *')}</label>
                      <input required type="tel" className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-red-400"
                        value={ambForm.caller_phone} onChange={e => setAmbForm(f=>({...f,caller_phone:e.target.value}))} placeholder="01xxxxxxxxx" />
                    </div>
                  </div>

                  <div>
                    <label className="block text-xs font-medium text-gray-600 mb-1">{t('الموقع *')}</label>
                    <div className="flex gap-2">
                      <input required className="flex-1 border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-red-400"
                        value={ambForm.location_text} onChange={e => setAmbForm(f=>({...f,location_text:e.target.value}))} placeholder={t('العنوان التفصيلي')} />
                      <button type="button" onClick={getLocation} disabled={locLoading}
                        className="border border-red-200 bg-red-50 text-red-600 rounded-lg px-3 py-2 text-xs hover:bg-red-100 disabled:opacity-60">
                        {locLoading ? '...' : <><Navigation size={14}/></>}
                      </button>
                    </div>
                    {coords && <p className="text-xs font-semibold text-green-700 mt-1">{placeName ? t('موقعك: {place}', { place: placeName }) : t('تم تحديد موقعك')} · ±{Math.round(coords.accuracy || 0)} {t('متر')}</p>}
                  </div>

                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label className="block text-xs font-medium text-gray-600 mb-1">{t('نوع الطارئ *')}</label>
                      <select required className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-red-400"
                        value={ambForm.emergency_type} onChange={e => setAmbForm(f=>({...f,emergency_type:e.target.value}))}>
                        <option value="">{t('اختر...')}</option>
                        {EMERGENCY_TYPES.map(type => <option key={type} value={type}>{t(type)}</option>)}
                      </select>
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-gray-600 mb-1">{t('الخطورة *')}</label>
                      <select required className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-red-400"
                        value={ambForm.severity} onChange={e => setAmbForm(f=>({...f,severity:e.target.value}))}>
                        {Object.entries(SEVERITY_CFG).map(([v,c]) => <option key={v} value={v}>{t(c.label)}</option>)}
                      </select>
                    </div>
                  </div>

                  <div>
                    <label className="block text-xs font-medium text-gray-600 mb-1">{t('وصف الحالة')}</label>
                    <textarea rows={2} className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-red-400"
                      value={ambForm.description} onChange={e => setAmbForm(f=>({...f,description:e.target.value}))} placeholder={t('وصف مختصر للحالة...')} />
                  </div>

                  <button type="submit" disabled={busy}
                    className="w-full bg-red-600 hover:bg-red-700 text-white rounded-xl py-3 font-bold text-sm flex items-center justify-center gap-2 disabled:opacity-60">
                    <Ambulance size={16} />
                    {busy ? t('جاري التسجيل...') : t('تسجيل الطلب في صحتي')}
                  </button>
                </form>
              )}
            </div>

            {/* مستشفيات قريبة — بيانات حقيقية من الدليل الطبي فقط */}
            <div className="bg-white rounded-2xl shadow-sm border border-gray-100 p-5 mt-4">
              <h3 className="font-semibold text-gray-800 mb-3 flex items-center gap-2"><MapPin size={16} className="text-blue-500" /> {t('مستشفيات قريبة')}</h3>
              <div className="text-center py-2">
                <button onClick={getLocation} disabled={locLoading}
                  className="flex items-center gap-2 mx-auto bg-blue-600 hover:bg-blue-700 text-white px-4 py-2 rounded-lg text-sm">
                  <Navigation size={14}/> {locLoading ? t('جاري...') : t('تحديد موقعي')}
                </button>
                {locStatus && <p className="text-gray-600 text-sm mt-3" role="status">{locStatus}</p>}
                <div className="flex flex-wrap items-center justify-center gap-2 mt-3">
                  <select value={manualGov} onChange={e => setManualGov(e.target.value)} aria-label={t('اختر محافظتك يدويًا')}
                    className="border border-gray-200 rounded-lg px-3 py-2 text-sm">
                    <option value="">{t('أو اختر محافظتك يدويًا')}</option>
                    {['القاهرة','الجيزة','الإسكندرية','البحيرة','الغربية','الدقهلية','الشرقية','القليوبية','المنوفية','كفر الشيخ','دمياط','بورسعيد','الإسماعيلية','السويس','الفيوم','بني سويف','المنيا','أسيوط','سوهاج','قنا','الأقصر','أسوان','البحر الأحمر','مطروح','شمال سيناء','جنوب سيناء','الوادي الجديد'].map(g => <option key={g} value={g}>{g}</option>)}
                  </select>
                  <button disabled={!manualGov} onClick={() => { setPlaceName(manualGov); loadHospitals({ governorate: manualGov }) }}
                    className="bg-gray-800 hover:bg-gray-900 disabled:opacity-50 text-white px-4 py-2 rounded-lg text-sm">{t('عرض مستشفيات المحافظة')}</button>
                </div>
                {placeName && <p className="mt-2 text-center text-sm font-semibold text-ink">{t('الموقع المحدد: {place}', { place: placeName })}</p>}
              </div>
              {nearHospitals !== null && (
                nearHospitals.length === 0 ? (
                  <p className="text-center text-gray-500 text-sm py-3">{t('لا توجد مستشفيات مسجلة قريبة في الدليل حاليًا. في الطوارئ اتصل بـ 123.')}</p>
                ) : (
                  <div className="space-y-3 mt-3">
                    {nearHospitals.map(h => (
                      <div key={h.id} className="border border-gray-100 rounded-xl p-3">
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <p className="font-semibold text-sm text-gray-800 break-words">{h.name}</p>
                            <p className="text-xs text-gray-500 mt-0.5 break-words">{[h.city, h.governorate, h.address].filter(Boolean).join(' — ')}</p>
                          </div>
                          {h.distance_km != null
                            ? <p className="text-blue-600 text-sm font-medium shrink-0">{formatDistance(h.distance_km, t)}</p>
                            : coords && <p className="text-amber-600 text-xs font-medium shrink-0">{t('المسافة غير محددة — العنوان فقط')}</p>}
                        </div>
                        <div className="flex gap-2 mt-2">
                          {h.phone && <a href={`tel:${h.phone}`} className="flex-1 flex items-center justify-center gap-1 bg-red-600 hover:bg-red-700 text-white rounded-lg py-1.5 text-xs"><Phone size={12}/> {t('اتصال')}</a>}
                          <a href={`https://www.google.com/maps/search/?api=1&query=${encodeURIComponent([h.name, h.city, h.governorate].filter(Boolean).join(' '))}`} target="_blank" rel="noopener noreferrer"
                            className="flex-1 flex items-center justify-center gap-1 border border-gray-200 hover:bg-gray-50 text-gray-600 rounded-lg py-1.5 text-xs"><Navigation size={12}/> {t('الاتجاهات')}</a>
                        </div>
                      </div>
                    ))}
                  </div>
                )
              )}
            </div>
          </div>
        )}

        {/* ════════════ QR ════════════ */}
        {tab === 'qr' && (
          <div className="pb-10">
            <div className="bg-white rounded-2xl shadow-sm border border-gray-100 p-5">
              <div className="flex items-center justify-between mb-1">
                <h2 className="font-bold text-gray-800 flex items-center gap-2"><QrCode size={18} className="text-red-500" /> {t('بطاقة الطوارئ الذكية')}</h2>
                {qrData && !qrEditing && (
                  <div className="flex gap-2">
                    <button onClick={() => { setQrEditForm({ blood_type: qrData.card.blood_type||'', phone: qrData.card.phone||'', ec_name: qrData.card.ec_name||'', ec_phone: qrData.card.ec_phone||'' }); setQrEditing(true) }}
                      className="text-xs bg-blue-50 text-blue-600 border border-blue-200 px-3 py-1.5 rounded-lg hover:bg-blue-100 font-medium">{t('تعديل')} </button>
                    <button onClick={() => qrData && printEmergencyCard({ t, lang, card: qrData.card, qrBase64: qrData.qr_base64 })}
                      className="text-xs bg-gray-50 text-gray-700 border border-gray-200 px-3 py-1.5 rounded-lg hover:bg-gray-100 font-medium flex items-center gap-1">{t('🖨 طباعة PDF')} </button>
                  </div>
                )}
              </div>
              <p className="text-xs text-gray-500 mb-4">{t('مسح QR يفتح ملخص ملفك الطبي للقراءة فقط من غير تسجيل دخول — أي شخص يمسح الكارت سيرى هذه البيانات، وتقدر تلغي الرمز أو تجدده في أي وقت فيبطل الكارت القديم فورًا')}</p>

              {!isAuthenticated ? (
                <p className="text-center text-gray-500 text-sm py-8">{t('سجّل دخولك لعرض بطاقتك')}</p>
              ) : qrLoading ? (
                <div className="flex justify-center py-10"><div className="animate-spin rounded-full h-10 w-10 border-b-2 border-red-600"/></div>
              ) : qrData ? (
                <div className="space-y-4">
                  {/* Edit form */}
                  {qrEditing && (
                    <form className="bg-blue-50 rounded-xl p-4 space-y-3 border border-blue-200"
                      onSubmit={async e => {
                        e.preventDefault()
                        setBusy(true)
                        try {
                          const res = await fetch(`${API}/auth/profile`, {
                            method: 'PUT',
                            headers: hdr,
                            body: JSON.stringify({
                              blood_type: qrEditForm.blood_type,
                              phone: qrEditForm.phone,
                              emergency_contact_name: qrEditForm.ec_name,
                              emergency_contact_phone: qrEditForm.ec_phone,
                            })
                          })
                          if (res.ok) { showToast(t('تم تحديث البطاقة')); setQrEditing(false); loadQR() }
                          else { const d = await res.json(); showToast(d.message || t('حدث خطأ'), 'error') }
                        } finally { setBusy(false) }
                      }}>
                      <h3 className="text-sm font-semibold text-blue-800 mb-2">{t('تعديل بيانات الطوارئ')}</h3>
                      <div className="grid grid-cols-2 gap-3">
                        <div>
                          <label className="block text-xs text-gray-600 mb-1">{t('فصيلة الدم')}</label>
                          <select value={qrEditForm.blood_type} onChange={e => setQrEditForm(f => ({...f, blood_type: e.target.value}))}
                            className="w-full border border-gray-200 bg-white rounded-lg px-3 py-2 text-sm focus:ring-red-400 focus:outline-none">
                            <option value="">—</option>
                            {['A+','A-','B+','B-','AB+','AB-','O+','O-'].map(bt => <option key={bt} value={bt}>{bt}</option>)}
                          </select>
                        </div>
                        <div>
                          <label className="block text-xs text-gray-600 mb-1">{t('رقم الهاتف')}</label>
                          <input value={qrEditForm.phone} onChange={e => setQrEditForm(f => ({...f, phone: e.target.value}))}
                            className="w-full border border-gray-200 bg-white rounded-lg px-3 py-2 text-sm focus:ring-red-400 focus:outline-none"
                            placeholder="01xxxxxxxxx" dir="ltr" />
                        </div>
                        <div>
                          <label className="block text-xs text-gray-600 mb-1">{t('اسم جهة الاتصال الطارئة')}</label>
                          <input value={qrEditForm.ec_name} onChange={e => setQrEditForm(f => ({...f, ec_name: e.target.value}))}
                            className="w-full border border-gray-200 bg-white rounded-lg px-3 py-2 text-sm focus:ring-red-400 focus:outline-none"
                            placeholder={t('الاسم')} />
                        </div>
                        <div>
                          <label className="block text-xs text-gray-600 mb-1">{t('هاتف الاتصال الطارئ')}</label>
                          <input value={qrEditForm.ec_phone} onChange={e => setQrEditForm(f => ({...f, ec_phone: e.target.value}))}
                            className="w-full border border-gray-200 bg-white rounded-lg px-3 py-2 text-sm focus:ring-red-400 focus:outline-none"
                            placeholder="01xxxxxxxxx" dir="ltr" />
                        </div>
                      </div>
                      <p className="text-xs text-blue-600">{t('لتعديل الحساسية والأدوية، اذهب إلى الملف الطبي.')}</p>
                      <div className="flex gap-2 pt-1">
                        <button type="submit" disabled={busy}
                          className="flex-1 bg-red-600 text-white text-sm py-2 rounded-lg hover:bg-red-700 font-medium">
                          {busy ? t('جاري الحفظ...') : t('حفظ التغييرات')}
                        </button>
                        <button type="button" onClick={() => setQrEditing(false)}
                          className="flex-1 border border-gray-200 text-gray-700 text-sm py-2 rounded-lg hover:bg-gray-50">{t('إلغاء')} </button>
                      </div>
                    </form>
                  )}

                  {/* Printable card */}
                  <div id="emergency-print-card">
                    {/* QR Image */}
                    <div className="flex flex-col items-center bg-gray-50 rounded-2xl p-5">
                      <div className="mb-3 flex items-center gap-2">
                        <img src="/icons/icon.svg" alt={t('شعار صحتي')} className="h-10 w-10 rounded-xl" />
                        <span className="text-xl font-black text-gray-900">{t('صحتي')}</span>
                      </div>
                      <img src={`data:image/png;base64,${qrData.qr_base64}`} alt={t('QR طوارئ')}
                        className="w-48 h-48 rounded-xl shadow-sm" />
                      <p className="text-xs text-gray-400 mt-2">{qrData.share?.enabled
                        ? t('امسح بأي هاتف لفتح ملخص الملف الطبي في حالة الطوارئ')
                        : t('المشاركة ملغاة — QR يعرض البيانات الأساسية فقط')}</p>
                    </div>

                    {/* بيانات البطاقة */}
                    <div className="border border-red-100 rounded-xl overflow-hidden mt-4">
                      <div className="bg-red-600 text-white px-4 py-2.5 flex items-center gap-2">
                        <img src="/icons/icon.svg" alt="" className="h-6 w-6 rounded-md bg-white" />
                        <span className="font-semibold text-sm">{t('صحتي')} — {t('بيانات الطوارئ — صحتك في أمان')}</span>
                      </div>
                      <div className="p-3 space-y-2 text-sm">
                        {[
                          ['الاسم',           qrData.card.name],
                          ['فصيلة الدم',      qrData.card.blood_type],
                          ['تاريخ الميلاد',   qrData.card.dob],
                          ['الهاتف',          qrData.card.phone],
                          ['الحساسية',        qrData.card.allergies?.join(', ') || t('لا يوجد')],
                          ['الأمراض المزمنة', qrData.card.chronic_diseases?.join(', ') || t('لا يوجد')],
                          ['الأدوية الحالية', qrData.card.medications?.join(', ') || t('لا يوجد')],
                          ['اتصال الطوارئ',   `${qrData.card.ec_name || '—'} — ${qrData.card.ec_phone || '—'}`],
                        ].map(([label, val]) => (
                          <div key={label} className="flex justify-between items-start border-b border-gray-50 pb-1.5 last:border-0 last:pb-0">
                            <span className="text-gray-500 text-xs">{t(label)}</span>
                            <span className="font-medium text-gray-800 text-xs text-left max-w-[55%]">{val}</span>
                          </div>
                        ))}
                      </div>
                    </div>
                  </div>


                  {/* التحكم في رمز المشاركة */}
                  <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs leading-relaxed text-amber-900">
                    <p>{qrData.share?.enabled
                      ? t('من يمسح QR الكارت يرى: الاسم وفصيلة الدم والحساسية والأمراض المزمنة والأدوية وجهة اتصال الطوارئ وملخص الملف — للقراءة فقط ومن غير رقم قومي.')
                      : qrData.share?.expired
                        ? t('انتهت صلاحية رمز QR: الكارت المطبوع لا يفتح ملفك حاليًا. مدّد الصلاحية ليعود نفس الكارت للعمل، أو جدّد الرمز واطبع كارتًا جديدًا.')
                        : t('مشاركة الملف ملغاة حاليًا: أي QR مطبوع قديم لا يفتح ملفك، والبيانات الأساسية على الكارت نفسه فقط.')}</p>
                    {qrData.share?.expires_at && !qrData.share?.revoked && (
                      <p className="mt-1 font-semibold">{t('صلاحية رمز QR حتى')}: {qrData.share.expires_at.slice(0, 10)}</p>
                    )}
                    <div className="mt-2 flex flex-wrap gap-2">
                      {(qrData.share?.enabled || qrData.share?.expired) ? (
                        <>
                          <button disabled={busy} onClick={async () => {
                            setBusy(true)
                            try {
                              const res = await fetch(`${API}/emergency/share-token/renew`, { method: 'POST', headers: hdr })
                              const d = await res.json().catch(() => ({}))
                              showToast(d.message || t('حدث خطأ'), res.ok ? 'success' : 'error')
                              if (res.ok) loadQR()
                            } finally { setBusy(false) }
                          }} className="rounded-lg border border-emerald-300 bg-white px-3 py-1.5 font-semibold text-emerald-700 hover:bg-emerald-50 disabled:opacity-60">{t('تمديد الصلاحية (نفس الكارت)')}</button>
                          <button disabled={busy} onClick={async () => {
                            if (!window.confirm(t('تجديد الرمز يبطل الكارت المطبوع الحالي فورًا وستحتاج طباعة كارت جديد. متأكد؟'))) return
                            setBusy(true)
                            try {
                              const res = await fetch(`${API}/emergency/share-token/rotate`, { method: 'POST', headers: hdr })
                              const d = await res.json().catch(() => ({}))
                              showToast(d.message || t('حدث خطأ'), res.ok ? 'success' : 'error')
                              if (res.ok) loadQR()
                            } finally { setBusy(false) }
                          }} className="rounded-lg border border-amber-300 bg-white px-3 py-1.5 font-semibold hover:bg-amber-100 disabled:opacity-60">{t('تجديد رمز QR')}</button>
                          <button disabled={busy} onClick={async () => {
                            if (!window.confirm(t('إلغاء المشاركة يبطل أي QR مطبوع فورًا ولن يفتح ملفك. متأكد؟'))) return
                            setBusy(true)
                            try {
                              const res = await fetch(`${API}/emergency/share-token/revoke`, { method: 'POST', headers: hdr })
                              const d = await res.json().catch(() => ({}))
                              showToast(d.message || t('حدث خطأ'), res.ok ? 'success' : 'error')
                              if (res.ok) loadQR()
                            } finally { setBusy(false) }
                          }} className="rounded-lg border border-red-300 bg-white px-3 py-1.5 font-semibold text-red-700 hover:bg-red-50 disabled:opacity-60">{t('إلغاء مشاركة الملف')}</button>
                        </>
                      ) : (
                        <button disabled={busy} onClick={async () => {
                          setBusy(true)
                          try {
                            const res = await fetch(`${API}/emergency/share-token/enable`, { method: 'POST', headers: hdr })
                            const d = await res.json().catch(() => ({}))
                            showToast(d.message || t('حدث خطأ'), res.ok ? 'success' : 'error')
                            if (res.ok) loadQR()
                          } finally { setBusy(false) }
                        }} className="rounded-lg border border-emerald-300 bg-white px-3 py-1.5 font-semibold text-emerald-700 hover:bg-emerald-50 disabled:opacity-60">{t('تفعيل مشاركة الملف برمز جديد')}</button>
                      )}
                    </div>
                    {shareAccessLog.length > 0 && (
                      <div className="mt-3 border-t border-amber-200 pt-2">
                        <p className="font-semibold">{t('سجل وصول QR (وقت ونوع الحدث فقط)')}</p>
                        <ul className="mt-1 space-y-0.5">
                          {shareAccessLog.slice(0, 10).map((entry, i) => (
                            <li key={i} className="flex justify-between gap-2">
                              <span>{t(entry.event_type === 'viewed' ? 'تم فتح الملف بالكارت' : entry.event_type === 'denied_expired' ? 'محاولة بكارت منتهي الصلاحية' : 'محاولة بكارت ملغى')}</span>
                              <span dir="ltr">{entry.created_at ? entry.created_at.slice(0, 16).replace('T', ' ') : ''}</span>
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}
                  </div>

                  <div className="flex gap-2">
                    <button onClick={loadQR} className="flex-1 text-sm text-blue-600 border border-blue-200 rounded-lg py-2 hover:bg-blue-50">{t('تحديث البيانات')}</button>
                    <button onClick={() => qrData && printEmergencyCard({ t, lang, card: qrData.card, qrBase64: qrData.qr_base64 })} className="flex-1 text-sm text-gray-700 border border-gray-200 rounded-lg py-2 hover:bg-gray-50">{t('🖨 طباعة / PDF')}</button>
                  </div>
                </div>
              ) : (
                <div className="text-center py-8">
                  <p className="text-gray-500 text-sm mb-3">{t('لا يوجد ملف مريض مرتبط')}</p>
                  <p className="text-xs text-gray-400">{t('أكمل ملفك الطبي أولاً لتوليد بطاقة الطوارئ')}</p>
                </div>
              )}
            </div>
          </div>
        )}

        {/* ════════════ العائلة ════════════ */}
        {tab === 'family' && (
          <div className="pb-10 space-y-4">
            {/* أفراد صحة الأسرة: إضافة لجهات الطوارئ بضغطة من غير إعادة إدخال */}
            <div className="bg-white rounded-2xl shadow-sm border border-gray-100 p-5">
              <h2 className="font-bold text-gray-800 mb-1 flex items-center gap-2"><Users size={18} className="text-green-600"/> {t('أفراد صحة الأسرة')}</h2>
              <p className="text-xs text-gray-500 mb-3">{t('اختر من أفراد أسرك المسجلين لإضافتهم لجهات الطوارئ ببياناتهم كما هي.')}</p>
              {familyMembers.length === 0 ? (
                <p className="text-sm text-gray-400 text-center py-4">{t('لا يوجد أفراد مسجلون في صحة الأسرة بعد — أضف فردًا يدويًا بالأسفل أو من صفحة صحة الأسرة.')}</p>
              ) : (
                <div className="space-y-2.5">
                  {familyMembers.map(m => (
                    <div key={m.id} className="flex items-center justify-between bg-gray-50 rounded-xl px-3 py-2.5">
                      <div>
                        <p className="text-sm font-semibold text-gray-800">{m.full_name}</p>
                        <p className="text-xs text-gray-500">{m.group_name} · {t(m.relationship)}{m.phone ? ` · ${m.phone}` : ` · ${t('بدون هاتف')}`}</p>
                      </div>
                      {m.already_contact ? (
                        <span className="text-xs font-bold text-green-700 bg-green-100 px-2.5 py-1.5 rounded-lg">{t('مضاف للطوارئ ✓')}</span>
                      ) : (
                        <button onClick={() => addMemberContact(m)} disabled={busy || !m.phone}
                          title={!m.phone ? t('أضف رقم هاتف للفرد في صحة الأسرة أولًا') : ''}
                          className="text-xs font-bold bg-red-600 hover:bg-red-700 text-white px-3 py-1.5 rounded-lg disabled:opacity-50">
                          {t('إضافة للطوارئ')}
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="bg-white rounded-2xl shadow-sm border border-gray-100 p-5">
              <div className="flex items-center justify-between mb-4">
                <h2 className="font-bold text-gray-800 flex items-center gap-2"><Users size={18} className="text-red-500"/> {t('جهات الاتصال الأسرية')}</h2>
                {!showContactForm && contacts.length < 5 && (
                  <button onClick={() => setShowContactForm(true)}
                    className="flex items-center gap-1 bg-red-600 hover:bg-red-700 text-white px-3 py-1.5 rounded-lg text-xs font-medium">
                    <Plus size={13}/> {t('إضافة')} </button>
                )}
              </div>

              {/* نموذج الإضافة */}
              {showContactForm && (
                <form onSubmit={addContact} className="bg-red-50 rounded-xl p-4 mb-4 space-y-3">
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label className="block text-xs font-medium text-gray-600 mb-1">{t('الاسم *')}</label>
                      <input required className="w-full border border-gray-200 bg-white rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-red-400"
                        value={contactForm.name} onChange={e => setContactForm(f=>({...f,name:e.target.value}))} placeholder={t('الاسم الكامل')} />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-gray-600 mb-1">{t('الهاتف *')}</label>
                      <input required type="tel" className="w-full border border-gray-200 bg-white rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-red-400"
                        value={contactForm.phone} onChange={e => setContactForm(f=>({...f,phone:e.target.value}))} placeholder="01xxxxxxxxx" />
                    </div>
                  </div>
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label className="block text-xs font-medium text-gray-600 mb-1">{t('صلة القرابة')}</label>
                      <select className="w-full border border-gray-200 bg-white rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-red-400"
                        value={contactForm.relationship} onChange={e => setContactForm(f=>({...f,relationship:e.target.value}))}>
                        {RELATIONSHIPS.map(r => <option key={r} value={r}>{t(r)}</option>)}
                      </select>
                    </div>
                    <div className="flex items-end pb-1">
                      <label className="flex items-center gap-2 text-sm text-gray-600 cursor-pointer">
                        <input type="checkbox" className="accent-red-600" checked={contactForm.is_primary}
                          onChange={e => setContactForm(f=>({...f,is_primary:e.target.checked}))} />{t('جهة أساسية')} </label>
                    </div>
                  </div>
                  <label className="flex items-center gap-2 text-sm text-gray-700 cursor-pointer">
                    <input type="checkbox" className="accent-green-600" checked={contactForm.save_as_family_member}
                      onChange={e => setContactForm(f=>({...f,save_as_family_member:e.target.checked}))} />
                    {t('إضافته أيضًا كفرد من الأسرة في صحة الأسرة')}
                  </label>
                  {contactForm.save_as_family_member && (
                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <label className="block text-xs font-medium text-gray-600 mb-1">{t('اختر أسرة')}</label>
                        <select className="w-full border border-gray-200 bg-white rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-red-400"
                          value={contactForm.group_id} onChange={e => setContactForm(f=>({...f,group_id:e.target.value,new_group_name:''}))}>
                          <option value="">{t('اختر الأسرة')}</option>
                          {familyGroups.map(g => <option key={g.id} value={g.id}>{g.name}</option>)}
                        </select>
                      </div>
                      <div>
                        <label className="block text-xs font-medium text-gray-600 mb-1">{t('أو إنشاء أسرة جديدة')}</label>
                        <input className="w-full border border-gray-200 bg-white rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-red-400"
                          value={contactForm.new_group_name} onChange={e => setContactForm(f=>({...f,new_group_name:e.target.value,group_id:''}))}
                          placeholder={t('اسم الأسرة الجديدة')} />
                      </div>
                    </div>
                  )}
                  <div className="flex gap-2 justify-end">
                    <button type="button" onClick={() => setShowContactForm(false)} className="text-sm text-gray-500 px-3 py-1.5">{t('إلغاء')}</button>
                    <button type="submit" disabled={busy} className="bg-red-600 hover:bg-red-700 text-white px-4 py-1.5 rounded-lg text-sm disabled:opacity-60">
                      {busy ? '...' : t('حفظ')}
                    </button>
                  </div>
                </form>
              )}

              {/* القائمة */}
              {contacts.length === 0 ? (
                <div className="text-center py-8 text-gray-400">
                  <Users size={32} className="mx-auto mb-2 opacity-40"/>
                  <p className="text-sm">{t('لا توجد جهات مضافة')}</p>
                  <p className="text-xs mt-1">{t('أضف أفراد عائلتك لإشعارهم عند حالات الطوارئ')}</p>
                </div>
              ) : (
                <div className="space-y-2.5">
                  {contacts.map(c => (
                    <div key={c.id} className="flex items-center justify-between bg-gray-50 rounded-xl px-3 py-2.5">
                      <div className="flex items-center gap-3">
                        <div className="w-9 h-9 bg-red-100 text-red-600 rounded-full flex items-center justify-center font-bold text-sm">
                          {c.name[0]}
                        </div>
                        <div>
                          <p className="text-sm font-semibold text-gray-800 flex items-center gap-1.5">
                            {c.name}
                            {c.is_primary && <span className="text-[10px] bg-red-100 text-red-600 px-1.5 py-0.5 rounded-full">{t('أساسي')}</span>}
                          </p>
                          <p className="text-xs text-gray-500">{c.phone} · {t(c.relationship)}</p>
                        </div>
                      </div>
                      <div className="flex items-center gap-1">
                        <a href={`tel:${c.phone}`} className="p-1.5 text-green-600 hover:bg-green-50 rounded-lg">
                          <Phone size={14}/>
                        </a>
                        <button onClick={() => deleteContact(c.id)} className="p-1.5 text-red-400 hover:bg-red-50 rounded-lg">
                          <Trash2 size={14}/>
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {contacts.length > 0 && (
              <div className="bg-amber-50 border border-amber-200 rounded-xl p-4 text-sm text-amber-800">
                <p className="font-semibold mb-1 flex items-center gap-1.5"><Bell size={14}/> {t('ملاحظة')}</p>
                <p className="text-xs">{t('يُرسل الإشعار التلقائي عند SOS للجهات المسجلة في التطبيق بنفس رقم الهاتف المدخل.')}</p>
              </div>
            )}
          </div>
        )}

        {/* ════════════ السجل ════════════ */}
        {tab === 'history' && (
          <div className="pb-10">
            <div className="bg-white rounded-2xl shadow-sm border border-gray-100 p-5">
              <h2 className="font-bold text-gray-800 mb-4 flex items-center gap-2"><Clock size={18} className="text-red-500"/> {t('سجل تنبيهات الطوارئ')}</h2>

              {alerts.length === 0 ? (
                <div className="text-center py-8 text-gray-400">
                  <Activity size={32} className="mx-auto mb-2 opacity-40"/>
                  <p className="text-sm">{t('لا توجد تنبيهات مسجلة')}</p>
                </div>
              ) : (
                <div className="space-y-3">
                  {alerts.map(a => {
                    const sev = SEVERITY_CFG[a.severity] || SEVERITY_CFG.urgent
                    const typeLabel = { sos:'SOS', ambulance_request:'طلب إسعاف', family_notify:'إشعار عائلة' }[a.alert_type] || a.alert_type
                    return (
                      <div key={a.id} className={`rounded-xl border p-3 ${a.status==='active' ? 'border-red-200 bg-red-50' : 'border-gray-100 bg-gray-50'}`}>
                        <div className="flex items-start justify-between">
                          <div>
                            <div className="flex items-center gap-2 flex-wrap">
                              <span className={`text-xs font-bold px-2 py-0.5 rounded-full ${sev.bg} ${sev.color}`}>{t(sev.label)}</span>
                              <span className="text-xs bg-gray-200 text-gray-700 px-2 py-0.5 rounded-full">{t(typeLabel)}</span>
                              {a.status === 'active' && <span className="text-xs bg-red-200 text-red-700 px-2 py-0.5 rounded-full animate-pulse">{t('نشط')}</span>}
                              {a.status === 'resolved' && <span className="text-xs bg-green-100 text-green-700 px-2 py-0.5 rounded-full">{t('مُغلق')}</span>}
                            </div>
                            <p className="text-sm font-semibold text-gray-800 mt-1">{t(a.emergency_type)}</p>
                            {a.location_text && <p className="text-xs text-gray-500 flex items-center gap-1 mt-0.5"><MapPin size={10}/>{a.location_text}</p>}
                            <p className="text-xs text-gray-400 mt-1">{new Date(a.created_at).toLocaleString(lang === 'en' ? 'en-GB-u-ca-gregory-nu-latn' : 'ar-EG-u-ca-gregory-nu-latn')}</p>
                          </div>
                          <div className="flex flex-col gap-1.5">
                            {a.status === 'active' && (
                              <>
                                <button onClick={() => notifyFamily(a.id)} disabled={busy}
                                  className="flex items-center gap-1 text-xs bg-blue-600 hover:bg-blue-700 text-white px-2.5 py-1.5 rounded-lg disabled:opacity-60">
                                  <Bell size={11}/> {t('إشعار')} </button>
                                <button onClick={() => resolveAlert(a.id)}
                                  className="flex items-center gap-1 text-xs border border-gray-200 hover:bg-gray-100 text-gray-600 px-2.5 py-1.5 rounded-lg">
                                  <CheckCircle size={11}/> {t('إغلاق')} </button>
                                <button onClick={() => beginAlertEdit(a)}
                                  className="flex items-center gap-1 rounded-lg border border-blue-200 px-2.5 py-1.5 text-xs text-blue-700 hover:bg-blue-50">
                                  <Activity size={11}/> {t('تعديل البيانات')} </button>
                              </>
                            )}
                            {a.status === 'resolved' && (
                              <button type="button" onClick={() => deleteAlert(a.id)} disabled={busy}
                                aria-label={t('حذف الإشعار')} title={t('حذف الإشعار')}
                                className="flex items-center gap-1 rounded-lg border border-red-200 px-2.5 py-1.5 text-xs font-semibold text-red-600 hover:bg-red-50 disabled:opacity-60">
                                <Trash2 size={12}/> {t('حذف')} </button>
                            )}
                          </div>
                        </div>
                        {editingAlertId === a.id && editingAlert && (
                          <form onSubmit={saveAlertEdit} className="mt-3 space-y-3 rounded-xl border border-blue-100 bg-blue-50/60 p-3">
                            <div className="grid gap-3 sm:grid-cols-2">
                              <label className="text-xs font-medium text-gray-700">{t('نوع الطوارئ')} <select value={editingAlert.emergency_type} onChange={e => setEditingAlert(f => ({ ...f, emergency_type: e.target.value }))} className="mt-1 w-full rounded-lg border border-gray-200 bg-white px-2.5 py-2 text-sm">
                                  {EMERGENCY_TYPES.map(type => <option key={type} value={type}>{t(type)}</option>)}
                                </select>
                              </label>
                              <label className="text-xs font-medium text-gray-700">{t('درجة الخطورة')} <select value={editingAlert.severity} onChange={e => setEditingAlert(f => ({ ...f, severity: e.target.value }))} className="mt-1 w-full rounded-lg border border-gray-200 bg-white px-2.5 py-2 text-sm">
                                  {Object.entries(SEVERITY_CFG).map(([value, config]) => <option key={value} value={value}>{t(config.label)}</option>)}
                                </select>
                              </label>
                              <label className="text-xs font-medium text-gray-700 sm:col-span-2">{t('العنوان أو موقع الحالة')} <input value={editingAlert.location_text} onChange={e => setEditingAlert(f => ({ ...f, location_text: e.target.value }))} placeholder={t('العنوان التفصيلي أو وصف الموقع')} className="mt-1 w-full rounded-lg border border-gray-200 bg-white px-2.5 py-2 text-sm" />
                              </label>
                              <label className="text-xs font-medium text-gray-700 sm:col-span-2">{t('الملاحظات ووصف الحالة')} <textarea value={editingAlert.description} onChange={e => setEditingAlert(f => ({ ...f, description: e.target.value }))} rows={2} placeholder={t('أضف أي ملاحظات مهمة للمستجيب')} className="mt-1 w-full rounded-lg border border-gray-200 bg-white px-2.5 py-2 text-sm" />
                              </label>
                              <label className="text-xs font-medium text-gray-700">{t('اسم المتصل')} <input value={editingAlert.caller_name} onChange={e => setEditingAlert(f => ({ ...f, caller_name: e.target.value }))} className="mt-1 w-full rounded-lg border border-gray-200 bg-white px-2.5 py-2 text-sm" />
                              </label>
                              <label className="text-xs font-medium text-gray-700">{t('هاتف المتصل')} <input value={editingAlert.caller_phone} onChange={e => setEditingAlert(f => ({ ...f, caller_phone: e.target.value }))} className="mt-1 w-full rounded-lg border border-gray-200 bg-white px-2.5 py-2 text-sm" />
                              </label>
                            </div>
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <button type="button" onClick={setAlertLocation} className="flex items-center gap-1 rounded-lg border border-blue-200 bg-white px-3 py-2 text-xs font-semibold text-blue-700 hover:bg-blue-100">
                                <Navigation size={12}/> {t('استخدام موقعي الحالي')} </button>
                              <div className="flex gap-2">
                                <button type="button" onClick={() => { setEditingAlertId(null); setEditingAlert(null) }} className="rounded-lg px-3 py-2 text-xs text-gray-600 hover:bg-white">{t('إلغاء')}</button>
                                <button type="submit" disabled={busy} className="rounded-lg bg-blue-600 px-3 py-2 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-60">{t('حفظ التعديل')}</button>
                              </div>
                            </div>
                          </form>
                        )}
                        {a.family_notified && (
                          <p className="text-xs text-green-600 mt-2 flex items-center gap-1">
                            <CheckCircle size={11}/> {t('تم إشعار العائلة')} </p>
                        )}
                      </div>
                    )
                  })}
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
