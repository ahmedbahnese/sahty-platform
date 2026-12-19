import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../contexts/AuthContext'
import { useLanguage } from '../contexts/LanguageContext'
import { ArrowRight, LockKeyhole, Phone, Save, UserRound, LogOut, Stethoscope, Clock3 } from 'lucide-react'

const authHeaders = () => ({
  'Content-Type': 'application/json',
  Authorization: `Bearer ${localStorage.getItem('token')}`,
})

export default function AccountSettingsPage() {
  const { t } = useLanguage()
  const { user, logout, switchRole } = useAuth()
  const navigate = useNavigate()
  const [phone, setPhone] = useState(user?.profile?.phone || '')
  const [personal, setPersonal] = useState({ first_name: user?.profile?.first_name || '', last_name: user?.profile?.last_name || '', date_of_birth: user?.profile?.date_of_birth || '', address: user?.profile?.address || '', email: user?.email || user?.profile?.email || '', gender: user?.profile?.gender || '', blood_type: user?.profile?.blood_type || '', height: user?.profile?.height || '', weight: user?.profile?.weight || '', emergency_contact_name: user?.profile?.emergency_contact_name || '', emergency_contact_phone: user?.profile?.emergency_contact_phone || '', insurance_provider: user?.profile?.insurance_provider || '', insurance_number: user?.profile?.insurance_number || '' })
  const [myPhoto, setMyPhoto] = useState(user?.profile?.profile_image_url || null)
  const [photoNote, setPhotoNote] = useState(null)

  const uploadMyPhoto = async event => {
    const image = event.target.files?.[0]
    if (!image) return
    const formData = new FormData()
    formData.append('image', image)
    setPhotoNote(t('جارٍ الرفع...'))
    try {
      const response = await fetch('/api/auth/profile-image', { method: 'POST', headers: { Authorization: `Bearer ${localStorage.getItem('token')}` }, body: formData })
      const data = await response.json()
      if (!response.ok) throw new Error(data.message || 'تعذر رفع الصورة')
      setMyPhoto(data.profile_image_url)
      setPhotoNote(null)
      setMessage({ ok: true, text: 'تم تحديث الصورة الشخصية' })
    } catch (error) { setPhotoNote(null); setMessage({ ok: false, text: error.message }) }
  }
  const [passwords, setPasswords] = useState({ current_password: '', new_password: '', confirmation: '' })
  const [share, setShare] = useState(null)
  const [message, setMessage] = useState(null)
  const [busy, setBusy] = useState(false)
  const [doctorProfile, setDoctorProfile] = useState({ clinic_name: user?.profile?.clinic_name || '', clinic_address: user?.profile?.clinic_address || '', specialization: user?.profile?.specialization || '', consultation_duration: user?.profile?.consultation_duration || 30 })
  const [clinicLocations, setClinicLocations] = useState(user?.profile?.clinic_locations || [])
  const [profileImage, setProfileImage] = useState(null)
  const [availability, setAvailability] = useState([])

  const savePersonal = async event => {
    event.preventDefault()
    setBusy(true)
    try {
      const response = await fetch('/api/auth/profile', { method: 'PUT', headers: authHeaders(), body: JSON.stringify({ ...personal, phone }) })
      const data = await response.json()
      setMessage({ ok: response.ok, text: data.message || (response.ok ? 'تم تحديث البيانات الشخصية' : 'تعذر تحديث البيانات') })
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
      if (response.ok) setPasswords({ current_password: '', new_password: '', confirmation: '' })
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

  return (
    <div className="min-h-screen bg-gray-50 py-8">
      <div className="mx-auto max-w-3xl px-4">
        <button onClick={() => navigate(-1)} className="mb-5 flex items-center gap-2 text-sm text-gray-500 hover:text-blue-600">
          <ArrowRight className="h-4 w-4" /> {t('العودة')}
        </button>
        <div className="mb-6 flex items-center gap-3">
          <div className="rounded-2xl bg-blue-600 p-3 text-white"><UserRound className="h-6 w-6" /></div>
          <div>
            <h1 className="text-2xl font-bold text-gray-900">{t('إعدادات الحساب')}</h1>
            <p className="text-sm text-gray-500">{t('تعديل رقم الهاتف وتأمين حسابك')}</p>
          </div>
        </div>
        {message && <div className={`mb-5 rounded-xl border p-3 text-sm ${message.ok ? 'border-emerald-200 bg-emerald-50 text-emerald-700' : 'border-red-200 bg-red-50 text-red-700'}`}>{t(message.text)}</div>}
        {user?.user_type === 'doctor' && <div className="mb-5 grid gap-5 md:grid-cols-2">
          <form onSubmit={saveDoctorProfile} className="rounded-2xl border border-blue-100 bg-blue-50/50 p-5 shadow-sm md:col-span-2">
            <h2 className="mb-4 flex items-center gap-2 font-bold text-gray-800"><Stethoscope className="h-5 w-5 text-blue-600" /> {t('الملف المهني للطبيب')}</h2>
            <div className="grid gap-3 md:grid-cols-4"><label className="text-sm text-gray-600">{t('التخصص')}<input value={doctorProfile.specialization} onChange={e => setDoctorProfile(p => ({ ...p, specialization: e.target.value }))} className="mt-1 w-full rounded-xl border border-gray-200 px-3 py-2.5" /></label><label className="text-sm text-gray-600">{t('اسم العيادة')}<input value={doctorProfile.clinic_name} onChange={e => setDoctorProfile(p => ({ ...p, clinic_name: e.target.value }))} className="mt-1 w-full rounded-xl border border-gray-200 px-3 py-2.5" /></label><label className="text-sm text-gray-600 md:col-span-2">{t('عنوان العيادة')}<input value={doctorProfile.clinic_address} onChange={e => setDoctorProfile(p => ({ ...p, clinic_address: e.target.value }))} className="mt-1 w-full rounded-xl border border-gray-200 px-3 py-2.5" /></label></div>
            <div className="mt-4"><p className="mb-2 text-sm font-semibold text-gray-700">{t('عيادات إضافية')}</p>{clinicLocations.map((clinic, index) => <div key={index} className="mb-2 flex gap-2"><input value={clinic.name || ''} onChange={e => setClinicLocations(list => list.map((item, i) => i === index ? { ...item, name: e.target.value } : item))} placeholder={t('اسم العيادة')} className="w-1/3 rounded-xl border border-gray-200 px-3 py-2" /><input value={clinic.address || ''} onChange={e => setClinicLocations(list => list.map((item, i) => i === index ? { ...item, address: e.target.value } : item))} placeholder={t('العنوان ومواعيد التواجد')} className="flex-1 rounded-xl border border-gray-200 px-3 py-2" /><button type="button" onClick={() => setClinicLocations(list => list.filter((_, i) => i !== index))} className="rounded-xl px-3 text-red-600">{t('حذف')}</button></div>)}<button type="button" onClick={() => setClinicLocations(list => [...list, { name: '', address: '', phone: '' }])} className="rounded-xl border border-blue-200 px-3 py-2 text-sm text-blue-700">{t('+ إضافة عيادة')}</button></div>
            <label className="mt-4 block text-sm font-semibold text-gray-700">{t('صورة الطبيب')}<input type="file" accept=".jpg,.jpeg,.png,.webp" onChange={uploadDoctorImage} className="mt-2 block w-full text-sm" />{profileImage === 'uploading' && <span className="text-xs text-blue-600">{t('جارٍ الرفع...')}</span>}{profileImage && profileImage !== 'uploading' && <img src={profileImage} alt={t('صورة الطبيب')} className="mt-2 h-16 w-16 rounded-full object-cover" />}</label>
            <button disabled={busy} className="mt-4 flex items-center gap-2 rounded-xl bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white"><Save className="h-4 w-4" /> {t('حفظ الملف المهني')}</button>
          </form>
          <div className="rounded-2xl border border-slate-100 bg-white p-5 shadow-sm md:col-span-2"><h2 className="mb-3 flex items-center gap-2 font-bold text-gray-800"><Clock3 className="h-5 w-5 text-blue-600" /> {t('ساعات العمل')}</h2><p className="text-sm text-gray-500">{t('إدارة جدول التواجد متاحة عبر API الطبيب، وسيتم توسيعها في واجهة الجدول الأسبوعي التالية.')}</p>{availability.length > 0 && <div className="mt-3 flex flex-wrap gap-2">{availability.map(slot => <span key={slot.id} className="rounded-full bg-blue-50 px-3 py-1 text-xs text-blue-700">{slot.day_of_week}: {slot.start_time} - {slot.end_time}</span>)}</div>}</div>
        </div>}
        {user?.active_roles?.length > 1 && <div className="mb-5 rounded-2xl border border-indigo-100 bg-indigo-50 p-5"><h2 className="mb-3 font-bold text-indigo-950">{t('التبديل بين الأدوار')}</h2><div className="flex flex-wrap gap-2">{user.active_roles.map(role => <button key={role} onClick={async () => { const result = await switchRole(role); if (result.success) window.location.reload() }} className={`rounded-xl px-3 py-2 text-sm font-semibold ${user.user_type === role ? 'bg-indigo-600 text-white' : 'bg-white text-indigo-700'}`}>{t({ patient: 'مستخدم/مريض', doctor: 'طبيب', nurse: 'تمريض', pharmacy: 'صيدلية', lab: 'معمل', radiology_center: 'مركز أشعة', hospital: 'مستشفى' }[role] || role)}</button>)}</div></div>}
        <div className="grid gap-5 md:grid-cols-2">
          <form onSubmit={savePersonal} className="rounded-2xl border border-gray-100 bg-white p-5 shadow-sm md:col-span-2">
            <h2 className="mb-4 flex items-center gap-2 font-bold text-gray-800"><UserRound className="h-5 w-5 text-blue-600" /> {t('البيانات الشخصية')}</h2>
            <div className="grid gap-3 md:grid-cols-2">
              <label className="text-sm text-gray-600">{t('الاسم الأول')}<input value={personal.first_name} onChange={e => setPersonal(p => ({ ...p, first_name: e.target.value }))} className="mt-1 w-full rounded-xl border border-gray-200 px-3 py-2.5" required /></label>
              <label className="text-sm text-gray-600">{t('اسم العائلة')}<input value={personal.last_name} onChange={e => setPersonal(p => ({ ...p, last_name: e.target.value }))} className="mt-1 w-full rounded-xl border border-gray-200 px-3 py-2.5" required /></label>
              <label className="text-sm text-gray-600">{t('تاريخ الميلاد / السن')}<input type="date" value={personal.date_of_birth || ''} onChange={e => setPersonal(p => ({ ...p, date_of_birth: e.target.value }))} className="mt-1 w-full rounded-xl border border-gray-200 px-3 py-2.5" /></label>
              <label className="text-sm text-gray-600">{t('البريد الإلكتروني')}<input type="email" value={personal.email} onChange={e => setPersonal(p => ({ ...p, email: e.target.value }))} className="mt-1 w-full rounded-xl border border-gray-200 px-3 py-2.5" required /></label>
              <div className="md:col-span-2 flex items-center gap-4">
                {myPhoto ? <img src={myPhoto} alt={t('الصورة الشخصية')} className="h-20 w-20 rounded-full object-cover border" /> : <div className="flex h-20 w-20 items-center justify-center rounded-full bg-blue-100 text-2xl font-bold text-blue-700">{(personal.first_name || 'U').charAt(0).toUpperCase()}</div>}
                <label className="text-sm text-gray-600">{t('الصورة الشخصية')}
                  <input type="file" accept=".jpg,.jpeg,.png,.webp" onChange={uploadMyPhoto} className="mt-1 block w-full text-sm" />
                  <span className="mt-1 block text-xs text-gray-400">{t('هتتضغط تلقائياً لأصغر حجم مع الحفاظ على وضوحها')}</span>
                  {photoNote && <span className="mt-1 block text-xs text-emerald-600">{photoNote}</span>}
                </label>
              </div>
              <label className="text-sm text-gray-600">{t('النوع')}<select value={personal.gender} onChange={e => setPersonal(p => ({ ...p, gender: e.target.value }))} className="mt-1 w-full rounded-xl border border-gray-200 px-3 py-2.5"><option value="">{t('غير محدد')}</option><option value="male">{t('ذكر')}</option><option value="female">{t('أنثى')}</option></select></label>
              <label className="text-sm text-gray-600">{t('فصيلة الدم')}<select value={personal.blood_type} onChange={e => setPersonal(p => ({ ...p, blood_type: e.target.value }))} className="mt-1 w-full rounded-xl border border-gray-200 px-3 py-2.5"><option value="">{t('غير محدد')}</option>{['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-'].map(b => <option key={b} value={b}>{b}</option>)}</select></label>
              <label className="text-sm text-gray-600">{t('الطول (سم)')}<input type="number" value={personal.height} onChange={e => setPersonal(p => ({ ...p, height: e.target.value }))} className="mt-1 w-full rounded-xl border border-gray-200 px-3 py-2.5" /></label>
              <label className="text-sm text-gray-600">{t('الوزن (كجم)')}<input type="number" value={personal.weight} onChange={e => setPersonal(p => ({ ...p, weight: e.target.value }))} className="mt-1 w-full rounded-xl border border-gray-200 px-3 py-2.5" /></label>
              <label className="text-sm text-gray-600">{t('اسم جهة اتصال الطوارئ')}<input value={personal.emergency_contact_name} onChange={e => setPersonal(p => ({ ...p, emergency_contact_name: e.target.value }))} className="mt-1 w-full rounded-xl border border-gray-200 px-3 py-2.5" /></label>
              <label className="text-sm text-gray-600">{t('رقم جهة اتصال الطوارئ')}<input type="tel" value={personal.emergency_contact_phone} onChange={e => setPersonal(p => ({ ...p, emergency_contact_phone: e.target.value }))} className="mt-1 w-full rounded-xl border border-gray-200 px-3 py-2.5" /></label>
              <label className="text-sm text-gray-600">{t('شركة التأمين')}<input value={personal.insurance_provider} onChange={e => setPersonal(p => ({ ...p, insurance_provider: e.target.value }))} className="mt-1 w-full rounded-xl border border-gray-200 px-3 py-2.5" /></label>
              <label className="text-sm text-gray-600">{t('رقم التأمين')}<input value={personal.insurance_number} onChange={e => setPersonal(p => ({ ...p, insurance_number: e.target.value }))} className="mt-1 w-full rounded-xl border border-gray-200 px-3 py-2.5" /></label>
              <label className="text-sm text-gray-600 md:col-span-2">{t('العنوان')}<input value={personal.address} onChange={e => setPersonal(p => ({ ...p, address: e.target.value }))} className="mt-1 w-full rounded-xl border border-gray-200 px-3 py-2.5" /></label>
            </div>
            <button disabled={busy} className="mt-5 flex items-center gap-2 rounded-xl bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white"><Save className="h-4 w-4" /> {t('حفظ البيانات الشخصية')}</button>
          </form>
          <form onSubmit={savePhone} className="rounded-2xl border border-gray-100 bg-white p-5 shadow-sm">
            <h2 className="mb-4 flex items-center gap-2 font-bold text-gray-800"><Phone className="h-5 w-5 text-blue-600" /> {t('رقم الهاتف')}</h2>
            <label className="text-sm text-gray-600">{t('رقم الهاتف')}
              <input type="tel" value={phone} onChange={e => setPhone(e.target.value)} className="mt-1 w-full rounded-xl border border-gray-200 px-3 py-2.5 outline-none focus:border-blue-500" required />
            </label>
            <button disabled={busy} className="mt-5 flex items-center gap-2 rounded-xl bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60"><Save className="h-4 w-4" /> {t('حفظ الرقم')}</button>
          </form>
          <form onSubmit={changePassword} className="rounded-2xl border border-gray-100 bg-white p-5 shadow-sm">
            <h2 className="mb-4 flex items-center gap-2 font-bold text-gray-800"><LockKeyhole className="h-5 w-5 text-blue-600" /> {t('تغيير كلمة المرور')}</h2>
            {[
              ['current_password', 'كلمة المرور الحالية'],
              ['new_password', 'كلمة المرور الجديدة'],
              ['confirmation', 'تأكيد كلمة المرور الجديدة'],
            ].map(([key, label]) => <label key={key} className="mb-3 block text-sm text-gray-600">{t(label)}
              <input type="password" value={passwords[key]} onChange={e => setPasswords(p => ({ ...p, [key]: e.target.value }))} className="mt-1 w-full rounded-xl border border-gray-200 px-3 py-2.5 outline-none focus:border-blue-500" required />
            </label>)}
            <button disabled={busy} className="mt-1 flex items-center gap-2 rounded-xl bg-slate-800 px-4 py-2.5 text-sm font-semibold text-white hover:bg-slate-900 disabled:opacity-60"><LockKeyhole className="h-4 w-4" /> {t('تغيير كلمة المرور')}</button>
          </form>
        </div>
        {share && (
          <div className="mt-5 rounded-2xl border border-amber-200 bg-amber-50 p-5">
            <h2 className="flex items-center gap-2 font-bold text-amber-900">
              <img src="/icons/icon.svg" alt="" className="h-7 w-7 rounded-lg" />
              {t('رمز QR كارت الطوارئ')}
            </h2>
            <p className="mt-1 text-sm leading-relaxed text-amber-800">
              {share.enabled
                ? t('من يمسح QR كارت الطوارئ يرى ملخص ملفك الطبي للقراءة فقط من غير تسجيل دخول (الاسم وفصيلة الدم والحساسية والأمراض والأدوية وجهة اتصال الطوارئ). التجديد أو الإلغاء يبطل الكارت المطبوع القديم فورًا.')
                : t('مشاركة الملف ملغاة: أي QR مطبوع لا يفتح ملفك حاليًا.')}
            </p>
            <div className="mt-3 flex flex-wrap gap-2">
              {share.enabled ? (
                <>
                  <button type="button" disabled={busy} onClick={() => changeShare('rotate', 'تجديد الرمز يبطل الكارت المطبوع الحالي فورًا وستحتاج طباعة كارت جديد. متأكد؟')}
                    className="rounded-xl border border-amber-300 bg-white px-4 py-2.5 text-sm font-semibold text-amber-900 hover:bg-amber-100 disabled:opacity-60">{t('تجديد رمز QR')}</button>
                  <button type="button" disabled={busy} onClick={() => changeShare('revoke', 'إلغاء المشاركة يبطل أي QR مطبوع فورًا ولن يفتح ملفك. متأكد؟')}
                    className="rounded-xl border border-red-300 bg-white px-4 py-2.5 text-sm font-semibold text-red-700 hover:bg-red-50 disabled:opacity-60">{t('إلغاء مشاركة الملف')}</button>
                </>
              ) : (
                <button type="button" disabled={busy} onClick={() => changeShare('enable')}
                  className="rounded-xl border border-emerald-300 bg-white px-4 py-2.5 text-sm font-semibold text-emerald-700 hover:bg-emerald-50 disabled:opacity-60">{t('تفعيل مشاركة الملف برمز جديد')}</button>
              )}
            </div>
          </div>
        )}
        <div className="mt-5 rounded-2xl border border-red-100 bg-red-50 p-5">
          <button type="button" onClick={async () => { await logout(); navigate('/login', { replace: true }) }} className="flex items-center gap-2 rounded-xl bg-red-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-red-700"><LogOut className="h-4 w-4" /> {t('تسجيل الخروج')}</button>
          <div className="mt-5 border-t border-red-100 pt-4">
            <h2 className="font-bold text-red-800">{t('حذف الحساب نهائيًا')}</h2>
            <p className="mt-1 text-sm text-red-700">{t('هيتمسح حسابك وبياناتك الشخصية ومش هتقدر ترجع له. اكتب كلمة المرور للتأكيد.')}</p>
            <form className="mt-3 flex flex-wrap gap-2" onSubmit={async (event) => {
              event.preventDefault()
              const password = new FormData(event.currentTarget).get('delete_password')
              if (!window.confirm(t('متأكد؟ حذف الحساب نهائي ومفيش رجوع.'))) return
              setBusy(true)
              try {
                const response = await fetch('/api/auth/account', { method: 'DELETE', headers: authHeaders(), body: JSON.stringify({ password }) })
                const data = await response.json()
                if (!response.ok) { setMessage({ ok: false, text: data.message || 'تعذر حذف الحساب' }); return }
                await logout(); navigate('/', { replace: true })
              } catch { setMessage({ ok: false, text: 'تعذر الاتصال بالخادم' }) } finally { setBusy(false) }
            }}>
              <input type="password" name="delete_password" required placeholder={t('كلمة المرور')} aria-label={t('كلمة المرور')}
                className="rounded-xl border border-red-200 bg-white px-3 py-2.5 text-sm outline-none focus:border-red-400" />
              <button disabled={busy} className="rounded-xl bg-red-700 px-4 py-2.5 text-sm font-semibold text-white hover:bg-red-800 disabled:opacity-60">{t('حذف حسابي نهائيًا')}</button>
            </form>
          </div>
        </div>
      </div>
    </div>
  )
}