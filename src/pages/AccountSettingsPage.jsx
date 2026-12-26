import { useEffect, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../contexts/AuthContext'
import { useLanguage } from '../contexts/LanguageContext'
import AgeDobField from '../components/AgeDobField'
import ProfilePhotoEditor from '../components/ProfilePhotoEditor'
import PrivacyDataPanel from '../components/PrivacyDataPanel'
import NotificationSoundSettings from '../components/NotificationSoundSettings'
import VoiceSettings from '../components/VoiceSettings'
import TelegramSettings from '../components/TelegramSettings'
import { ArrowRight, Check, Facebook, Globe, LockKeyhole, Moon, Monitor, Phone, Sun, Save, ShieldCheck, SlidersHorizontal, Trash2, UserRound, Bell, LogOut, Stethoscope, Clock3 } from 'lucide-react'
import { OFFICIAL_FACEBOOK_URL } from '../lib/socialLinks'
import { useThemePreference } from '../lib/theme'

const authHeaders = () => ({
  'Content-Type': 'application/json',
  Authorization: `Bearer ${localStorage.getItem('token')}`,
})

const tabFromHash = (hash) => ({
  '#personal': 'personal', '#profile': 'personal',
  '#security': 'security', '#password': 'security',
  '#preferences': 'preferences', '#settings': 'preferences',
  '#notifications': 'notifications',
  '#delete': 'delete',
  '#privacy': 'privacy',
}[hash] || 'personal')

export default function AccountSettingsPage() {
  const { lang, setLang, t } = useLanguage()
  const location = useLocation()
  const { user, logout, switchRole, isRealAdmin, isRoleSwitched, switchableRoles, refreshUser } = useAuth()
  const navigate = useNavigate()
  const [phone, setPhone] = useState(user?.profile?.phone || '')
  const [personal, setPersonal] = useState({ first_name: user?.profile?.first_name || '', last_name: user?.profile?.last_name || '', date_of_birth: user?.profile?.date_of_birth || '', address: user?.profile?.address || '', email: user?.email || user?.profile?.email || '', gender: user?.profile?.gender || '', blood_type: user?.profile?.blood_type || '', height: user?.profile?.height || '', weight: user?.profile?.weight || '', emergency_contact_name: user?.profile?.emergency_contact_name || '', emergency_contact_phone: user?.profile?.emergency_contact_phone || '', insurance_provider: user?.profile?.insurance_provider || '', insurance_number: user?.profile?.insurance_number || '' })
  const [myPhoto, setMyPhoto] = useState(user?.profile?.profile_image_url || null)

  // حفظ الصورة المقصوصة عبر آلية صورة الملف الحالية نفسها؛ الفشل يرمي
  // خطأ فيبقى المحرر مفتوحًا والصورة الحالية كما هي بلا فقد.
  const uploadMyPhoto = async image => {
    const formData = new FormData()
    formData.append('image', image)
    const response = await fetch('/api/auth/profile-image', { method: 'POST', headers: { Authorization: `Bearer ${localStorage.getItem('token')}` }, body: formData })
    const data = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(data.message || 'تعذر رفع الصورة')
    setMyPhoto(data.profile_image_url)
    setMessage({ ok: true, text: 'تم تحديث الصورة الشخصية' })
  }
  const [passwords, setPasswords] = useState({ current_password: '', new_password: '', confirmation: '' })
  const [share, setShare] = useState(null)
  const [message, setMessage] = useState(null)
  const [busy, setBusy] = useState(false)
  const [doctorProfile, setDoctorProfile] = useState({ clinic_name: user?.profile?.clinic_name || '', clinic_address: user?.profile?.clinic_address || '', specialization: user?.profile?.specialization || '', consultation_duration: user?.profile?.consultation_duration || 30 })
  const [clinicLocations, setClinicLocations] = useState(user?.profile?.clinic_locations || [])
  const [profileImage, setProfileImage] = useState(null)
  const [availability, setAvailability] = useState([])
  const [roleState, setRoleState] = useState(null)
  const [roleLicense, setRoleLicense] = useState('')
  useEffect(() => {
    if (!isRealAdmin || !isRoleSwitched) return
    let cancelled = false
    fetch(`/api/auth/role-profile/publish-state?role=${encodeURIComponent(user.user_type)}`,
      { headers: authHeaders() })
      .then((r) => r.json()).then((d) => { if (!cancelled) setRoleState(d.role_state || null) })
      .catch(() => {})
    return () => { cancelled = true }
  }, [isRealAdmin, isRoleSwitched, user?.user_type])

  const savePersonal = async event => {
    event.preventDefault()
    setBusy(true)
    try {
      const response = await fetch('/api/auth/profile', { method: 'PUT', headers: authHeaders(), body: JSON.stringify({ ...personal, phone }) })
      const data = await response.json()
      setMessage({ ok: response.ok, text: data.message || (response.ok ? 'تم تحديث البيانات الشخصية' : 'تعذر تحديث البيانات') })
      if (response.ok) refreshUser()
    } catch { setMessage({ ok: false, text: 'تعذر الاتصال بالخادم' }) } finally { setBusy(false) }
  }

  const savePhone = async event => {
    event.preventDefault()
    setBusy(true)
    setMessage(null)
    try {
      const response = await fetch('/api/auth/profile', {
        method: 'PUT',
        headers: authHeaders(),
        body: JSON.stringify({ phone }),
      })
      const data = await response.json()
      setMessage({ ok: response.ok, text: data.message || (response.ok ? 'تم الحفظ' : 'تعذر الحفظ') })
    } catch {
      setMessage({ ok: false, text: 'تعذر الاتصال بالخادم' })
    } finally { setBusy(false) }
  }

  useEffect(() => {
    if (user?.user_type !== 'doctor') return
    fetch('/api/doctors/me', { headers: authHeaders() }).then(res => res.ok ? res.json() : null).then(data => setAvailability(data?.doctor?.availability || [])).catch(() => {})
  }, [user?.user_type])

  const saveDoctorProfile = async event => {
    event.preventDefault()
    setBusy(true)
    try {
      const response = await fetch('/api/doctors/me', { method: 'PUT', headers: authHeaders(), body: JSON.stringify({ ...doctorProfile, clinic_locations: clinicLocations }) })
      const data = await response.json()
      setMessage({ ok: response.ok, text: data.message || (response.ok ? 'تم تحديث الملف المهني' : 'تعذر تحديث الملف المهني') })
    } catch { setMessage({ ok: false, text: 'تعذر الاتصال بالخادم' }) } finally { setBusy(false) }
  }

  const uploadDoctorImage = async event => {
    const image = event.target.files?.[0]
    if (!image) return
    const formData = new FormData()
    formData.append('image', image)
    setProfileImage('uploading')
    try {
      const response = await fetch('/api/doctors/me/profile-image', { method: 'POST', headers: { Authorization: `Bearer ${localStorage.getItem('token')}` }, body: formData })
      const data = await response.json()
      if (!response.ok) throw new Error(data.error || 'تعذر رفع الصورة')
      setProfileImage(data.profile_image_url)
      setMessage({ ok: true, text: 'تم تحديث صورة الطبيب' })
    } catch (error) { setMessage({ ok: false, text: error.message }); setProfileImage(null) }
  }

  const changePassword = async event => {
    event.preventDefault()
    if (passwords.new_password.length < 8) {
      setMessage({ ok: false, text: 'كلمة المرور الجديدة يجب أن تكون 8 أحرف على الأقل' })
      return
    }
    if (passwords.new_password !== passwords.confirmation) {
      setMessage({ ok: false, text: 'تأكيد كلمة المرور غير مطابق' })
      return
    }
    setBusy(true)
    setMessage(null)
    try {
      const response = await fetch('/api/auth/change-password', {
        method: 'POST',
        headers: authHeaders(),
        body: JSON.stringify({
          current_password: passwords.current_password,
          new_password: passwords.new_password,
        }),
      })
      const data = await response.json()
      setMessage({ ok: response.ok, text: data.message || 'تعذر تغيير كلمة المرور' })
      if (response.ok) {
        setPasswords({ current_password: '', new_password: '', confirmation: '' })
        if (user?.must_change_password) {
          await logout()
          navigate('/login', { replace: true })
        }
      }
    } catch {
      setMessage({ ok: false, text: 'تعذر الاتصال بالخادم' })
    } finally { setBusy(false) }
  }

  useEffect(() => {
    fetch('/api/emergency/share-token', { headers: authHeaders() })
      .then(r => r.ok ? r.json() : null)
      .then(d => { if (d?.share) setShare(d.share) })
      .catch(() => {})
  }, [])

  const changeShare = async (action, confirmText) => {
    if (confirmText && !window.confirm(t(confirmText))) return
    setBusy(true)
    try {
      const response = await fetch(`/api/emergency/share-token/${action}`, { method: 'POST', headers: authHeaders() })
      const data = await response.json().catch(() => ({}))
      setMessage({ ok: response.ok, text: data.message || 'تعذر تنفيذ الإجراء' })
      if (response.ok && data.share) setShare(data.share)
    } catch { setMessage({ ok: false, text: 'تعذر الاتصال بالخادم' }) } finally { setBusy(false) }
  }


  // تبويبات الإعدادات (المرحلة 5 — بند 8): شخصي/أمان/تفضيلات/حذف الحساب.
  // كل الأقسام القائمة موزعة عليها بلا حذف، والهاشات القديمة تفضل شغالة:
  // #password ← أمان، #settings ← تفضيلات.
  const [tab, setTab] = useState(() => tabFromHash(location.hash))
  useEffect(() => { setTab(tabFromHash(location.hash)) }, [location.hash])
  const selectTab = (next) => {
    setTab(next)
    window.history.replaceState(null, '', `#${next}`)
  }

  // theme preference: same source as header (src/lib/theme.js),
  // light/dark/system, stored locally on device (no account field).
  const { preference: themePreference, setPreference: setThemePreference } = useThemePreference()

  // حذف الحساب: تأكيد خطوتين — كتابة كلمة «حذف» ثم كلمة المرور القائمة
  // والتأكيد النهائي، بنفس API الحذف القائم (DELETE /api/auth/account).
  const [deleteWord, setDeleteWord] = useState('')
  const [deletePassword, setDeletePassword] = useState('')
  const deleteWordOk = deleteWord.trim() === 'حذف' || deleteWord.trim().toLowerCase() === 'delete'
  const submitDelete = async (event) => {
    event.preventDefault()
    if (!deleteWordOk) return
    if (!window.confirm(t('متأكد؟ ستتوقف الخدمات فورًا، ويمكنك استعادة حسابك خلال 30 يومًا، وبعدها لا يمكن الاستعادة ويُحذف الحساب وملفاته نهائيًا عند تنفيذ خطوة الحذف النهائي.'))) return
    setBusy(true)
    try {
      const response = await fetch('/api/auth/account', { method: 'DELETE', headers: authHeaders(), body: JSON.stringify(user?.has_local_password === false ? { confirm_word: deleteWord } : { password: deletePassword }) })
      const data = await response.json()
      if (!response.ok) { setMessage({ ok: false, text: data.message || 'تعذر حذف الحساب' }); return }
      window.location.href = '/dashboard' // شاشة «حسابك في انتظار الحذف» والاستعادة
    } catch { setMessage({ ok: false, text: 'تعذر الاتصال بالخادم' }) } finally { setBusy(false) }
  }

  const tabs = [
    { id: 'personal', label: 'شخصي', icon: UserRound },
    { id: 'security', label: 'الأمان', icon: ShieldCheck },
    { id: 'preferences', label: 'التفضيلات', icon: SlidersHorizontal },
    { id: 'notifications', label: 'الإشعارات', icon: Bell },
    { id: 'privacy', label: 'الخصوصية', icon: ShieldCheck },
    { id: 'delete', label: 'حذف الحساب', icon: Trash2 },
  ]
  const cardClass = 'rounded-2xl border border-line bg-surface p-5 shadow-sm'
  const labelClass = 'text-sm text-ink-muted'
  const inputClass = 'mt-1 w-full rounded-xl border border-line bg-surface px-3 py-2.5 text-ink outline-none focus:border-brand'
  const headingClass = 'mb-4 flex items-center gap-2 font-bold text-ink'
  const primaryBtn = 'flex items-center gap-2 rounded-xl bg-brand px-4 py-2.5 text-sm font-semibold text-brand-contrast disabled:opacity-60'

  return (
    <div className="min-h-screen bg-page py-8">
      <div className="mx-auto max-w-3xl px-4">
        <button onClick={() => navigate(-1)} className="mb-5 flex items-center gap-2 text-sm text-ink-muted hover:text-brand">
          <ArrowRight className="h-4 w-4" /> {t('العودة')}
        </button>
        <div className="mb-6 flex items-center gap-3">
          <div className="rounded-2xl bg-brand p-3 text-brand-contrast"><UserRound className="h-6 w-6" /></div>
          <div>
            <h1 className="text-2xl font-bold text-ink">{t('إعدادات الحساب')}</h1>
            <p className="text-sm text-ink-muted">{t('تعديل رقم الهاتف وتأمين حسابك')}</p>
          </div>
        </div>

        {/* شريط التبويبات: تمرير أفقي على الموبايل بلا خروج عن الشاشة */}
        <div role="tablist" aria-label={t('إعدادات الحساب')}
          className="mb-5 flex gap-0.5 overflow-x-auto rounded-2xl border border-line bg-surface p-1.5 shadow-sm sm:gap-1">
          {tabs.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={tab === id}
              onClick={() => selectTab(id)}
              className="flex min-w-0 flex-1 items-center justify-center gap-1 whitespace-nowrap rounded-xl px-1.5 py-2.5 text-[12.5px] font-bold transition-colors sm:gap-1.5 sm:px-3.5 sm:text-sm"
              style={tab === id
                ? { background: id === 'delete' ? 'var(--danger-solid)' : 'var(--brand)', color: id === 'delete' ? 'var(--on-danger)' : 'var(--brand-contrast)' }
                : { color: id === 'delete' ? 'var(--danger)' : 'var(--text-muted)' }}
            >
              <Icon className="h-4 w-4" />
              {t(label)}
            </button>
          ))}
        </div>

        {user?.must_change_password && (
          <div className="mb-5 rounded-xl border p-4 text-sm font-medium" style={{ borderColor: 'var(--danger)', background: 'var(--danger-surface)', color: 'var(--danger)' }}>
            {t('غيّر كلمة السر المؤقتة أولًا قبل استخدام الحساب، ثم سجّل الدخول بكلمة السر الجديدة.')}
          </div>
        )}
        {message && <div className="mb-5 rounded-xl border p-3 text-sm"
          style={message.ok
            ? { borderColor: 'var(--success)', background: 'var(--success-surface)', color: 'var(--success)' }
            : { borderColor: 'var(--danger)', background: 'var(--danger-surface)', color: 'var(--danger)' }}>{t(message.text)}</div>}

        {tab === 'personal' && (
          <div role="tabpanel" className="grid gap-5 md:grid-cols-2">
            {user?.user_type === 'doctor' && (
              <>
                <form onSubmit={saveDoctorProfile} className={`${cardClass} md:col-span-2`}>
                  <h2 className={headingClass}><Stethoscope className="h-5 w-5 text-brand" /> {t('الملف المهني للطبيب')}</h2>
                  <div className="grid gap-3 md:grid-cols-4"><label className={labelClass}>{t('التخصص')}<input value={doctorProfile.specialization} onChange={e => setDoctorProfile(p => ({ ...p, specialization: e.target.value }))} className={inputClass} /></label><label className={labelClass}>{t('اسم العيادة')}<input value={doctorProfile.clinic_name} onChange={e => setDoctorProfile(p => ({ ...p, clinic_name: e.target.value }))} className={inputClass} /></label><label className={`${labelClass} md:col-span-2`}>{t('عنوان العيادة')}<input value={doctorProfile.clinic_address} onChange={e => setDoctorProfile(p => ({ ...p, clinic_address: e.target.value }))} className={inputClass} /></label></div>
                  <div className="mt-4"><p className="mb-2 text-sm font-semibold text-ink">{t('عيادات إضافية')}</p>{clinicLocations.map((clinic, index) => <div key={index} className="mb-2 flex gap-2"><input value={clinic.name || ''} onChange={e => setClinicLocations(list => list.map((item, i) => i === index ? { ...item, name: e.target.value } : item))} placeholder={t('اسم العيادة')} className="w-1/3 rounded-xl border border-line bg-surface px-3 py-2 text-ink" /><input value={clinic.address || ''} onChange={e => setClinicLocations(list => list.map((item, i) => i === index ? { ...item, address: e.target.value } : item))} placeholder={t('العنوان ومواعيد التواجد')} className="min-w-0 flex-1 rounded-xl border border-line bg-surface px-3 py-2 text-ink" /><button type="button" onClick={() => setClinicLocations(list => list.filter((_, i) => i !== index))} className="shrink-0 rounded-xl px-3 text-danger">{t('حذف')}</button></div>)}<button type="button" onClick={() => setClinicLocations(list => [...list, { name: '', address: '', phone: '' }])} className="rounded-xl border border-line px-3 py-2 text-sm font-semibold text-brand">{t('+ إضافة عيادة')}</button></div>
                  <label className="mt-4 block text-sm font-semibold text-ink">{t('صورة الطبيب')}<input type="file" accept=".jpg,.jpeg,.png,.webp" onChange={uploadDoctorImage} className="mt-2 block w-full text-sm" />{profileImage === 'uploading' && <span className="text-xs text-brand">{t('جارٍ الرفع...')}</span>}{profileImage && profileImage !== 'uploading' && <img src={profileImage} alt={t('صورة الطبيب')} className="mt-2 h-16 w-16 rounded-full object-cover" />}</label>
                  <button disabled={busy} className={`${primaryBtn} mt-4`}><Save className="h-4 w-4" /> {t('حفظ الملف المهني')}</button>
                </form>
                <div className={`${cardClass} md:col-span-2`}><h2 className="mb-3 flex items-center gap-2 font-bold text-ink"><Clock3 className="h-5 w-5 text-brand" /> {t('ساعات العمل')}</h2><p className="text-sm text-ink-muted">{t('إدارة جدول التواجد متاحة عبر API الطبيب، وسيتم توسيعها في واجهة الجدول الأسبوعي التالية.')}</p>{availability.length > 0 && <div className="mt-3 flex flex-wrap gap-2">{availability.map(slot => <span key={slot.id} className="rounded-full bg-surface-2 px-3 py-1 text-xs text-brand">{slot.day_of_week}: {slot.start_time} - {slot.end_time}</span>)}</div>}</div>
              </>
            )}
            <form onSubmit={savePersonal} className={`${cardClass} md:col-span-2`}>
              <h2 className={headingClass}><UserRound className="h-5 w-5 text-brand" /> {t('البيانات الشخصية')}</h2>
              {/* بند 14: دائرة الصورة الشخصية بالمنتصف تحت العنوان مباشرة */}
              <div className="mb-5">
                <ProfilePhotoEditor photoUrl={myPhoto} fallbackLetter={personal.first_name} onSave={uploadMyPhoto} t={t} />
              </div>
              <div className="grid gap-3 md:grid-cols-2">
                <label className={labelClass}>{t('الاسم الأول')}<input value={personal.first_name} onChange={e => setPersonal(p => ({ ...p, first_name: e.target.value }))} className={inputClass} required /></label>
                <label className={labelClass}>{t('اسم العائلة')}<input value={personal.last_name} onChange={e => setPersonal(p => ({ ...p, last_name: e.target.value }))} className={inputClass} required /></label>
                <div className={labelClass}>{t('السن / تاريخ الميلاد')}<AgeDobField id="date_of_birth" value={personal.date_of_birth || ''} onChange={v => setPersonal(p => ({ ...p, date_of_birth: v }))} /></div>
                <label className={labelClass}>{t('البريد الإلكتروني')}<input type="email" value={personal.email} onChange={e => setPersonal(p => ({ ...p, email: e.target.value }))} className={inputClass} required /></label>
                <label className={labelClass}>{t('النوع')}<select value={personal.gender} onChange={e => setPersonal(p => ({ ...p, gender: e.target.value }))} className={inputClass}><option value="">{t('غير محدد')}</option><option value="male">{t('ذكر')}</option><option value="female">{t('أنثى')}</option></select></label>
                <label className={labelClass}>{t('فصيلة الدم')}<select value={personal.blood_type} onChange={e => setPersonal(p => ({ ...p, blood_type: e.target.value }))} className={inputClass}><option value="">{t('غير محدد')}</option>{['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-'].map(b => <option key={b} value={b}>{b}</option>)}</select></label>
                <label className={labelClass}>{t('الطول (سم)')}<input type="number" value={personal.height} onChange={e => setPersonal(p => ({ ...p, height: e.target.value }))} className={inputClass} /></label>
                <label className={labelClass}>{t('الوزن (كجم)')}<input type="number" value={personal.weight} onChange={e => setPersonal(p => ({ ...p, weight: e.target.value }))} className={inputClass} /></label>
                <label className={labelClass}>{t('اسم جهة اتصال الطوارئ')}<input value={personal.emergency_contact_name} onChange={e => setPersonal(p => ({ ...p, emergency_contact_name: e.target.value }))} className={inputClass} /></label>
                <label className={labelClass}>{t('رقم جهة اتصال الطوارئ')}<input type="tel" value={personal.emergency_contact_phone} onChange={e => setPersonal(p => ({ ...p, emergency_contact_phone: e.target.value }))} className={inputClass} /></label>
                <label className={labelClass}>{t('شركة التأمين')}<input value={personal.insurance_provider} onChange={e => setPersonal(p => ({ ...p, insurance_provider: e.target.value }))} className={inputClass} /></label>
                <label className={labelClass}>{t('رقم التأمين')}<input value={personal.insurance_number} onChange={e => setPersonal(p => ({ ...p, insurance_number: e.target.value }))} className={inputClass} /></label>
                <label className={`${labelClass} md:col-span-2`}>{t('العنوان')}<input value={personal.address} onChange={e => setPersonal(p => ({ ...p, address: e.target.value }))} className={inputClass} /></label>
              </div>
              <button disabled={busy} className={`${primaryBtn} mt-5`}><Save className="h-4 w-4" /> {t('حفظ البيانات الشخصية')}</button>
            </form>
            <form onSubmit={savePhone} className={`${cardClass} md:col-span-2`}>
              <h2 className={headingClass}><Phone className="h-5 w-5 text-brand" /> {t('رقم الهاتف')}</h2>
              <label className={labelClass}>{t('رقم الهاتف')}
                <input type="tel" value={phone} onChange={e => setPhone(e.target.value)} className={inputClass} required />
              </label>
              <button disabled={busy} className={`${primaryBtn} mt-5`}><Save className="h-4 w-4" /> {t('حفظ الرقم')}</button>
            </form>
          </div>
        )}

        {tab === 'security' && (
          <div role="tabpanel" className="grid gap-5">
            <form onSubmit={changePassword} className={cardClass}>
              <h2 className={headingClass}><LockKeyhole className="h-5 w-5 text-brand" /> {t('تغيير كلمة المرور')}</h2>
              {user?.has_local_password === false && (
                <p className="mb-3 text-sm text-ink-muted">{t('حسابك يدخل بجوجل وليس له كلمة مرور محلية بعد. عيّن كلمة مرور هنا لتتمكن أيضًا من الدخول بالبريد وكلمة المرور.')}</p>
              )}
              {[
                ...(user?.has_local_password === false ? [] : [['current_password', 'كلمة المرور الحالية']]),
                ['new_password', 'كلمة المرور الجديدة'],
                ['confirmation', 'تأكيد كلمة المرور الجديدة'],
              ].map(([key, label]) => <label key={key} className={`${labelClass} mb-3 block`}>{t(label)}
                <input type="password" value={passwords[key]} onChange={e => setPasswords(p => ({ ...p, [key]: e.target.value }))} className={inputClass} required />
              </label>)}
              <button disabled={busy} className="mt-1 flex items-center gap-2 rounded-xl px-4 py-2.5 text-sm font-semibold disabled:opacity-60"
                style={{ background: 'var(--brand-ink)', color: 'var(--brand-contrast)' }}><LockKeyhole className="h-4 w-4" /> {t('تغيير كلمة المرور')}</button>
            </form>
            {share && (
              <div className="rounded-2xl border p-5" style={{ borderColor: 'var(--warning)', background: 'var(--warning-surface)' }}>
                <h2 className="flex items-center gap-2 font-bold" style={{ color: 'var(--warning)' }}>
                  <img src="/icons/icon.svg" alt="" className="h-7 w-7 rounded-lg" />
                  {t('رمز QR كارت الطوارئ')}
                </h2>
                <p className="mt-1 text-sm leading-relaxed" style={{ color: 'var(--warning)' }}>
                  {share.enabled
                    ? t('من يمسح QR كارت الطوارئ يرى ملخص ملفك الطبي للقراءة فقط من غير تسجيل دخول (الاسم وفصيلة الدم والحساسية والأمراض والأدوية وجهة اتصال الطوارئ). التجديد أو الإلغاء يبطل الكارت المطبوع القديم فورًا.')
                    : share.expired
                      ? t('انتهت صلاحية رمز QR: الكارت المطبوع لا يفتح ملفك حاليًا. مدّد الصلاحية ليعود نفس الكارت للعمل، أو جدّد الرمز واطبع كارتًا جديدًا.')
                      : t('مشاركة الملف ملغاة: أي QR مطبوع لا يفتح ملفك حاليًا.')}
                </p>
                {share.expires_at && !share.revoked && (
                  <p className="mt-1 text-sm font-semibold" style={{ color: 'var(--warning)' }}>
                    {t('صلاحية رمز QR حتى')}: {share.expires_at.slice(0, 10)}
                  </p>
                )}
                <div className="mt-3 flex flex-wrap gap-2">
                  {(share.enabled || share.expired) ? (
                    <>
                      <button type="button" disabled={busy} onClick={() => changeShare('renew')}
                        className="rounded-xl border bg-surface px-4 py-2.5 text-sm font-semibold disabled:opacity-60"
                        style={{ borderColor: 'var(--success)', color: 'var(--success)' }}>{t('تمديد الصلاحية (نفس الكارت)')}</button>
                      <button type="button" disabled={busy} onClick={() => changeShare('rotate', 'تجديد الرمز يبطل الكارت المطبوع الحالي فورًا وستحتاج طباعة كارت جديد. متأكد؟')}
                        className="rounded-xl border bg-surface px-4 py-2.5 text-sm font-semibold disabled:opacity-60"
                        style={{ borderColor: 'var(--warning)', color: 'var(--warning)' }}>{t('تجديد رمز QR')}</button>
                      <button type="button" disabled={busy} onClick={() => changeShare('revoke', 'إلغاء المشاركة يبطل أي QR مطبوع فورًا ولن يفتح ملفك. متأكد؟')}
                        className="rounded-xl border bg-surface px-4 py-2.5 text-sm font-semibold disabled:opacity-60"
                        style={{ borderColor: 'var(--danger)', color: 'var(--danger)' }}>{t('إلغاء مشاركة الملف')}</button>
                    </>
                  ) : (
                    <button type="button" disabled={busy} onClick={() => changeShare('enable')}
                      className="rounded-xl border bg-surface px-4 py-2.5 text-sm font-semibold disabled:opacity-60"
                      style={{ borderColor: 'var(--success)', color: 'var(--success)' }}>{t('تفعيل مشاركة الملف برمز جديد')}</button>
                  )}
                </div>
              </div>
            )}
          </div>
        )}

        {tab === 'preferences' && (
          <div role="tabpanel" className="grid gap-5">
            <div className={cardClass}>
              <h2 className={headingClass}><SlidersHorizontal className="h-5 w-5 text-brand" /> {t('التفضيلات')}</h2>
              <div className="flex items-center gap-3 py-2.5 text-sm text-ink">
                <Globe className="h-4 w-4 shrink-0 text-ink-muted" />
                <span className="flex-1">{t('اللغة')}</span>
                <div className="flex gap-1" role="group" aria-label={t('اللغة')}>
                  {[{ code: 'ar', label: 'العربية' }, { code: 'en', label: 'English' }].map(option => (
                    <button key={option.code} type="button" onClick={() => setLang(option.code)} aria-pressed={lang === option.code}
                      className="flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-bold"
                      style={lang === option.code
                        ? { background: 'var(--brand)', color: 'var(--brand-contrast)' }
                        : { background: 'var(--surface-2)', color: 'var(--text-muted)' }}>
                      {option.label}
                      {lang === option.code && <Check className="h-3 w-3" aria-hidden="true" />}
                    </button>
                  ))}
                </div>
              </div>
              <div className="flex items-center gap-3 py-2.5 text-sm text-ink">
                <Moon className="h-4 w-4 shrink-0 text-ink-muted" />
                <span className="flex-1">{t('المظهر')}</span>
                <div className="flex gap-1" role="group" aria-label={t('المظهر')}>
                  {[
                    { value: 'light', label: 'فاتح', icon: Sun },
                    { value: 'dark', label: 'داكن', icon: Moon },
                    { value: 'system', label: 'حسب النظام', icon: Monitor },
                  ].map(({ value, label, icon: Icon }) => (
                    <button key={value} type="button" onClick={() => setThemePreference(value)}
                      aria-pressed={themePreference === value}
                      className="flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-bold"
                      style={themePreference === value
                        ? { background: 'var(--brand)', color: 'var(--brand-contrast)' }
                        : { background: 'var(--surface-2)', color: 'var(--text-muted)' }}>
                      <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                      {t(label)}
                      {themePreference === value && <Check className="h-3 w-3" aria-hidden="true" />}
                    </button>
                  ))}
                </div>
              </div>
              <p className="pb-1 text-xs text-ink-muted">{t('اختيار المظهر محفوظ مع حسابك وعلى هذا الجهاز.')}</p>
            </div>
            <div className={cardClass}>
              <VoiceSettings />
            </div>
            <div className={cardClass}>
              <NotificationSoundSettings />
            </div>
            <div className={cardClass}>
              <a href={OFFICIAL_FACEBOOK_URL} target="_blank" rel="noopener noreferrer"
                className="flex items-center gap-3 text-sm font-semibold text-ink">
                <Facebook className="h-5 w-5 shrink-0 text-brand" />
                <span className="flex-1">{t('صفحة صحتي على فيسبوك')}</span>
                <span className="text-xs text-ink-muted">{t('تابعنا على فيسبوك')}</span>
              </a>
            </div>
            {switchableRoles.length > 1 && (
              <div className={cardClass}>
                <h2 className="mb-3 font-bold text-ink">{t('تبديل الدور')}</h2>
                <div className="flex flex-wrap gap-2">{switchableRoles.map(role => <button key={role} aria-pressed={user.user_type === role} onClick={async () => { const result = await switchRole(role); if (result.success) navigate(['admin', 'super_admin'].includes(role) ? '/admin' : '/dashboard') }}
                  className="rounded-xl px-3 py-2 text-sm font-semibold"
                  style={user.user_type === role
                    ? { background: 'var(--brand)', color: 'var(--brand-contrast)' }
                    : { background: 'var(--surface-2)', color: 'var(--brand)' }}>{t({ patient: 'مستخدم', doctor: 'طبيب', nurse: 'تمريض', pharmacy: 'صيدلية', lab: 'معمل', radiology_center: 'مركز أشعة', hospital: 'مستشفى', blood_bank: 'بنك دم', admin: 'مدير', super_admin: 'مدير' }[role] || role)}</button>)}</div>
                {isRealAdmin && isRoleSwitched && ['doctor', 'nurse', 'pharmacy', 'lab', 'radiology_center', 'hospital', 'blood_bank'].includes(user.user_type) && (
                  <div className="mt-3 space-y-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-xs font-semibold text-ink-muted">
                        {t(roleState?.state_label_ar
                          || ((user.profile?.details?.published || user.profile?.credentials?.published || (user.user_type === 'doctor' && user.profile?.published))
                            ? 'سجل الدور منشور للعامة' : 'سجل الدور غير منشور — يعمل داخل حسابك فقط'))}
                      </span>
                      <button type="button" className="min-h-11 rounded-xl px-3 py-2 text-sm font-semibold"
                        style={{ background: 'var(--surface-2)', color: 'var(--brand)' }}
                        onClick={async () => {
                          const isPublished = roleState
                            ? roleState.published
                            : Boolean(user.profile?.details?.published || user.profile?.credentials?.published
                              || (user.user_type === 'doctor' && user.profile?.published))
                          const body = { published: !isPublished, role: user.user_type }
                          if (!isPublished && user.user_type === 'doctor') {
                            const license = roleLicense.trim()
                              || window.prompt(t('أدخل رقم الترخيص الحقيقي قبل النشر'))
                            if (!license) return
                            setRoleLicense(license)
                            body.license_number = license
                          }
                          const response = await fetch('/api/auth/role-profile/publish', {
                            method: 'PUT', headers: authHeaders(), body: JSON.stringify(body),
                          })
                          const data = await response.json().catch(() => ({}))
                          setMessage({ ok: response.ok, text: data.message || '' })
                          if (data.role_state) setRoleState(data.role_state)
                          if (response.ok) window.location.reload()
                        }}>
                        {t((roleState ? roleState.published
                          : (user.profile?.details?.published || user.profile?.credentials?.published || (user.user_type === 'doctor' && user.profile?.published)))
                          ? 'إيقاف نشر سجل الدور' : 'نشر صريح لسجل الدور للعامة')}
                      </button>
                    </div>
                    {roleState?.missing?.length > 0 && (
                      <p className="text-xs font-semibold" style={{ color: 'var(--warning, var(--brand))' }}>
                        {t('النواقص قبل النشر:')} {roleState.missing.map((m) => t(m.label_ar)).join('، ')}
                        {' — '}{t('التالي:')} {t(roleState.next_action_ar)}
                      </p>
                    )}
                  </div>
                )}
                {isRealAdmin && <p className="mt-2 text-xs text-ink-muted">{t('كل دور حساب كامل بسجله الخاص وصلاحياته. سجل المنشأة أو الطبيب لا يظهر للعامة إلا إذا نشرته بنفسك بعد ملء بياناته الحقيقية، وإدارة المنصة من دور المدير.')}</p>}
              </div>
            )}
            <div className={cardClass}>
              <button type="button" onClick={async () => { await logout(); navigate('/login', { replace: true }) }}
                className="flex items-center gap-2 rounded-xl px-4 py-2.5 text-sm font-semibold"
                style={{ background: 'var(--danger-solid)', color: 'var(--on-danger)' }}><LogOut className="h-4 w-4" /> {t('تسجيل الخروج')}</button>
            </div>
          </div>
        )}

        {tab === 'notifications' && (
          <div role="tabpanel" className="grid gap-5">
            <TelegramSettings />
            <div className={cardClass}>
              <NotificationSoundSettings />
            </div>
          </div>
        )}

        {tab === 'privacy' && (
          <div role="tabpanel"><PrivacyDataPanel /></div>
        )}
        {tab === 'delete' && (
          <div role="tabpanel">
            {/* منطقة خطر منفصلة حمراء — آخر تبويبها، تأكيد خطوتين */}
            <div className="rounded-2xl border-2 p-5" style={{ borderColor: 'var(--danger)', background: 'var(--danger-surface)' }}>
              <h2 className="flex items-center gap-2 font-bold" style={{ color: 'var(--danger)' }}>
                <Trash2 className="h-5 w-5" /> {t('منطقة الخطر')} — {t('حذف الحساب بمهلة 30 يومًا')}
              </h2>
              <p className="mt-1 text-sm leading-relaxed" style={{ color: 'var(--danger)' }}>
                {t('عند طلب الحذف تتوقف لوحة التحكم والخدمات فورًا، ويمكنك الدخول واستعادة حسابك وكل بياناتك كما كانت خلال 30 يومًا. بعد المهلة لا يمكن الاستعادة. خطوة الحذف النهائي تحذف ملفاتك وملفك الطبي وبياناتك الشخصية، وتبقى السجلات المرتبطة بطرف آخر (كموعد أو طلب) بلا بيانات تعريفية. هذه الخطوة غير مفعّلة إنتاجيًا بعد، وحتى تنفيذها يبقى حسابك موقوفًا ولا تصل إليه الخدمات. اكتب كلمة المرور للتأكيد.')}
              </p>
              <form className="mt-4 grid gap-4" onSubmit={submitDelete}>
                <label className="block text-sm font-semibold" style={{ color: 'var(--danger)' }}>
                  {t('الخطوة 1: اكتب كلمة التأكيد')}
                  <input
                    type="text"
                    value={deleteWord}
                    onChange={e => setDeleteWord(e.target.value)}
                    placeholder={t('اكتب كلمة «حذف» للتأكيد')}
                    aria-label={t('اكتب كلمة «حذف» للتأكيد')}
                    autoComplete="off"
                    className="mt-1 w-full rounded-xl border bg-surface px-3 py-2.5 text-sm text-ink outline-none"
                    style={{ borderColor: deleteWordOk ? 'var(--success)' : 'var(--danger)' }}
                  />
                </label>
                {user?.has_local_password !== false && (
                <label className="block text-sm font-semibold" style={{ color: 'var(--danger)' }}>
                  {t('الخطوة 2: كلمة المرور والتأكيد النهائي')}
                  <input
                    type="password"
                    name="delete_password"
                    required
                    value={deletePassword}
                    onChange={e => setDeletePassword(e.target.value)}
                    placeholder={t('كلمة المرور')}
                    aria-label={t('كلمة المرور')}
                    className="mt-1 w-full rounded-xl border bg-surface px-3 py-2.5 text-sm text-ink outline-none"
                    style={{ borderColor: 'var(--danger)' }}
                  />
                </label>
                )}
                <button
                  disabled={busy || !deleteWordOk || (user?.has_local_password !== false && !deletePassword)}
                  className="flex items-center justify-center gap-2 rounded-xl px-4 py-3 text-sm font-bold disabled:cursor-not-allowed disabled:opacity-50"
                  style={{ background: 'var(--danger-solid)', color: 'var(--on-danger)' }}
                >
                  <Trash2 className="h-4 w-4" /> {t('طلب حذف حسابي')}
                </button>
              </form>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
