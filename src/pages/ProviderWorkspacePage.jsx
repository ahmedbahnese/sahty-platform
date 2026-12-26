import { INBOX_STATUS_LABELS as STATUS_LABELS, statusLabel } from '../lib/statusLabels'
import { useCallback, useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import {
  Building2, CalendarClock, CalendarDays, ClipboardList, Flag, Heart,
  History, Inbox, Plus, Save, ShieldCheck, Star, Stethoscope, Trash2,
  Users, Video,
} from 'lucide-react'
import { useAuth } from '../contexts/AuthContext'
import { useLanguage } from '../contexts/LanguageContext'
import FacilityLocationField from '../components/FacilityLocationField'
import HomeCareCoverage from '../components/HomeCareCoverage'
import ProviderDocumentsPanel from '../components/ProviderDocumentsPanel'
import { formatDate, formatDateTime } from '../lib/dateFormat'

// الأساس المشترك لمقدّمي الخدمات (مرحلة 1): ملف مهني، خدمات،
// أيام/ساعات عمل وإغلاقات، وصندوق طلبات موحّد — لكل الأدوار.
// الألوان من متغيرات CSS فقط (فاتح/داكن)، والتواريخ ميلادية.

const DAYS = ['الاثنين', 'الثلاثاء', 'الأربعاء', 'الخميس', 'الجمعة', 'السبت', 'الأحد']
const PLACES = [
  ['clinic', 'في العيادة'], ['facility', 'في المنشأة'],
  ['home', 'في المنزل'], ['online', 'عن بُعد'],
  ['delivery', 'توصيل'], ['pickup', 'استلام من المكان'],
  ['other', 'موقع آخر'],
]
// مرحلة 2 — التمريض: تصنيفات الخدمة وأماكنها (منزلية أو موقع آخر)
const NURSING_CATEGORIES = [
  ['home_care_stay', 'رعاية / إقامة منزلية'],
  ['home_visit', 'زيارة تمريضية'],
  ['care_task', 'مهمة رعاية'],
  ['other', 'خدمة تمريض أخرى'],
]
const NURSING_PLACES = [
  ['home', 'منزلية (في منزل المريض)'], ['other', 'موقع آخر'],
  ['online', 'عن بُعد'],
]
// مرحلة 3 — الطبيب: أنواع الخدمة الثلاثة وأماكنها
const DOCTOR_CATEGORIES = [
  ['clinic_visit', 'حجز عيادة'],
  ['video_consultation', 'استشارة عن بعد'],
  ['home_visit', 'زيارة منزلية'],
  ['other', 'خدمة أخرى'],
]
const DOCTOR_PLACES = [
  ['clinic', 'في العيادة'], ['online', 'عن بُعد (فيديو)'],
  ['home', 'في منزل المريض'], ['other', 'موقع آخر'],
]
const DOCTOR_TEMPLATES = [
  ['حجز عيادة', 'clinic_visit', 'clinic'],
  ['استشارة عن بعد', 'video_consultation', 'online'],
  ['زيارة منزلية', 'home_visit', 'home'],
]
const NURSING_TEMPLATES = [
  ['رعاية منزلية — إقامة', 'home_care_stay'],
  ['زيارة تمريض منزلية', 'home_visit'],
  ['متابعة وقياسات حيوية', 'care_task'],
  ['غيار على جرح', 'care_task'],
  ['إعطاء حقن / محاليل بوصفة طبية', 'care_task'],
  ['رعاية كبار السن', 'home_care_stay'],
]
// مرحلة 5 — المعمل: فئات التحاليل والمزارع بأنواعها
const LAB_CATEGORIES = [
  ['hematology', 'أمراض دم'], ['chemistry', 'كيمياء حيوية'],
  ['hormones', 'هرمونات'], ['immunology', 'مناعة'],
  ['microbiology_cultures', 'مزارع وميكروبيولوجي'],
  ['urine_stool', 'بول وبراز'], ['pathology', 'باثولوجي'],
  ['other', 'تحليل آخر'],
]
const LAB_PLACES = [
  ['facility', 'سحب بالمعمل'], ['home', 'سحب منزلي'],
  ['other', 'موقع آخر'],
]
// مرحلة 6 — الصيدلية: فئات المنتجات والمخزون والتوصيل
const PHARMACY_CATEGORIES = [
  ['medicines', 'أدوية'], ['personal_care', 'عناية شخصية'],
  ['baby', 'أطفال'], ['supplies', 'مستلزمات'], ['other', 'أخرى'],
]
const PHARMACY_PLACES = [
  ['pickup', 'استلام من الصيدلية'], ['delivery', 'توصيل'],
  ['other', 'موقع آخر'],
]
// مرحلة 7 — الأشعة: فئات الفحوص والأشعة المنزلية
const RADIOLOGY_CATEGORIES = [
  ['xray', 'أشعة سينية'], ['ct', 'مقطعية'], ['mri', 'رنين مغناطيسي'],
  ['ultrasound', 'موجات فوق صوتية'], ['mammography', 'ماموجرام'],
  ['pet', 'مسح ذري'], ['dental', 'أشعة أسنان'], ['other', 'فحص آخر'],
]
const RADIOLOGY_PLACES = [
  ['facility', 'بالمركز'], ['home', 'أشعة منزلية'], ['other', 'موقع آخر'],
]
const BLOOD_CATEGORIES = [
  ['whole_blood', 'دم كامل'], ['red_cells', 'كريات دم حمراء'],
  ['plasma', 'بلازما'], ['platelets', 'صفائح دموية'],
  ['cryoprecipitate', 'كرايوبريسيبيتيت'], ['other', 'مكون آخر'],
]
const TRANSITION_LABELS = {
  under_review: 'بدء المراجعة', accepted: 'قبول', rejected: 'رفض',
  completed: 'إتمام', cancelled: 'إلغاء',
}
const LAB_TRANSITION_LABELS = { under_review: 'تم سحب العينة' }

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
const ghostBtn = {
  background: 'var(--surface-2)', color: 'var(--text)',
  border: '1px solid var(--border)',
}

function Field({ label, children }) {
  const { t } = useLanguage()
  return (
    <label className="block min-w-0">
      <span className="mb-1 block text-sm font-semibold">{t(label)}</span>
      {children}
    </label>
  )
}

export default function ProviderWorkspacePage() {
  const { user, token } = useAuth()
  const { t, lang } = useLanguage()
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') || 'profile'
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [entityName, setEntityName] = useState(null)

  const api = useCallback(async (path, options = {}) => {
    const res = await fetch(path, {
      ...options,
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`,
        ...(options.headers || {}),
      },
    })
    const data = await res.json().catch(() => ({}))
    if (!res.ok) throw new Error(data.message || t('تعذر تنفيذ الطلب'))
    return data
  }, [token, t])

  // بانر الجهة باسمها هي (صيدلية/معمل/…) لا اسم الشخص
  useEffect(() => {
    api('/api/provider/profile')
      .then((d) => setEntityName(
        d.profile?.entity_display_name || ''))
      .catch(() => setEntityName(''))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api])

  const notify = (text) => { setMessage(text); setError('') }
  const fail = (err) => { setError(err.message); setMessage('') }

  const isNurse = user?.user_type === 'nurse'
  const isDoctor = user?.user_type === 'doctor'
  const isHospital = user?.user_type === 'hospital'
  const isLab = user?.user_type === 'lab'
  const isPharmacy = user?.user_type === 'pharmacy'
  const isRadiology = user?.user_type === 'radiology_center'
  const isBlood = user?.user_type === 'blood_bank'
  const tabs = isDoctor ? [
    ['profile', 'بروفايل الطبيب', Stethoscope],
    ['clinics', 'عياداتي', Building2],
    ['services', 'خدماتي وأسعارها', ClipboardList],
    ['hours', 'أيام وساعات العمل', CalendarClock],
    ['schedule', 'جدول المواعيد', CalendarDays],
    ['inbox', 'صندوق الطلبات', Inbox],
    ['patients', 'مرضاي', Users],
    ['reviews', 'تقييمات الخدمة', Star],
  ] : isHospital ? [
    ['profile', 'بروفايل المستشفى', Building2],
    ['requests', 'استقبال الطلبات', Inbox],
    ['services', 'خدمات المستشفى', ClipboardList],
    ['hours', 'ساعات العمل', CalendarClock],
    ['staff', 'المستخدمون والصلاحيات', Users],
    ['hospital-settings', 'إعدادات الإسعاف والطوارئ', ShieldCheck],
    ['inbox', 'صندوق الطلبات', Inbox],
  ] : isLab ? [
    ['profile', 'بروفايل المعمل', Building2],
    ['services', 'أنواع التحاليل والمزارع', ClipboardList],
    ['hours', 'ساعات العمل', CalendarClock],
    ['inbox', 'صندوق طلبات التحاليل', Inbox],
    ['reviews', 'تقييمات الخدمة', Star],
  ] : isPharmacy ? [
    ['profile', 'بروفايل الصيدلية', Building2],
    ['services', 'المخزون والمنتجات', ClipboardList],
    ['hours', 'ساعات العمل', CalendarClock],
    ['inbox', 'صندوق طلبات الأدوية', Inbox],
    ['reviews', 'تقييمات الخدمة', Star],
  ] : isRadiology ? [
    ['profile', 'بروفايل مركز الأشعة', Building2],
    ['services', 'أنواع الأشعة', ClipboardList],
    ['hours', 'ساعات العمل', CalendarClock],
    ['inbox', 'صندوق طلبات الأشعة', Inbox],
    ['reviews', 'تقييمات الخدمة', Star],
  ] : isBlood ? [
    ['profile', 'بروفايل المخزون والفصائل', Building2],
    ['blood-inventory', 'المخزون والفصائل', ClipboardList],
    ['blood-requests', 'طلبات الدم', Inbox],
    ['blood-donors', 'طلبات المتبرعين', Users],
    ['services', 'أنواع الدم وأسعارها', ClipboardList],
    ['hours', 'ساعات العمل', CalendarClock],
  ] : isNurse ? [
    ['profile', 'بروفايل التمريض', Heart],
    ['services', 'خدمات التمريض وأسعارها', ClipboardList],
    ['hours', 'أيام وساعات العمل', CalendarClock],
    ['inbox', 'صندوق الطلبات والحجوزات', Inbox],
    ['reviews', 'تقييمات الخدمة', Star],
  ] : [
    ['profile', 'الملف المهني', Building2],
    ['services', 'الخدمات', ClipboardList],
    ['hours', 'أوقات العمل والإغلاقات', CalendarClock],
    ['inbox', 'صندوق الطلبات', Inbox],
  ]

  return (
    <div className="mx-auto w-full max-w-6xl min-w-0 px-3 py-5 sm:px-6" style={{ color: 'var(--text)' }}>
      <h1 className="text-2xl font-black">
        {isDoctor ? t('لوحة الطبيب')
          : isHospital ? t('لوحة المستشفى')
            : isLab ? t('لوحة المعمل')
              : isPharmacy ? t('لوحة الصيدلية')
                : isRadiology ? t('لوحة مركز الأشعة')
                  : isBlood ? t('المخزون والفصائل')
            : isNurse ? t('لوحة التمريض') : t('مساحة مقدّم الخدمة')}
        {entityName ? ` — ${entityName}`
          : entityName === '' && (isPharmacy || isLab || isRadiology
            || isHospital || isBlood)
            ? ` — ${t('استكمل اسم الجهة')}` : ''}
      </h1>
      <p className="mt-1 text-sm" style={muted}>
        {isDoctor
          ? t('بروفايلك وعياداتك وخدماتك وأسعارك وجدولك وطلبات مرضاك ومرضاك المرتبطون بك في مكان واحد.')
          : isHospital
            ? t('بروفايل المستشفى واستقبال طلبات الأقسام ومستخدموها وصلاحياتهم في مكان واحد — بلا ملف طبي عام.')
            : isLab
              ? t('بروفايل معملك وأنواع التحاليل والمزارع بأسعارك ومتطلباتها والسحب المنزلي وطلباتك في مكان واحد — بلا ملف طبي عام.')
              : isPharmacy
                ? t('بروفايل صيدليتك ومخزونك بفئاته وأسعاره وتوصيلك وطلبات الأدوية في مكان واحد — بلا ملف طبي عام ولا صرف آلي.')
                : isRadiology
                  ? t('بروفايل مركزك وأنواع الأشعة بأسعارك وتحضيرها والأشعة المنزلية وطلباتك في مكان واحد — بلا ملف طبي عام.')
                  : isBlood
                    ? t('مخزون وحدات الدم بفصائلها وتوافقها وطلبات الدم والمتبرعين في مكان واحد — لوحة خاصة لا دليل عام.')
                    : isNurse
                      ? t('بروفايلك وخدماتك وأسعارك وأوقات عملك وطلبات المرضى وتقييماتهم في مكان واحد.')
            : t('ملفك المهني وخدماتك وأوقات عملك وطلبات جهتك في مكان واحد.')}
      </p>

      <div className="mt-4 flex gap-2 overflow-x-auto pb-1" role="tablist">
        {tabs.map(([key, label, Icon]) => (
          <button key={key} type="button" role="tab" aria-selected={tab === key}
            onClick={() => setParams({ tab: key })}
            className="flex shrink-0 items-center gap-1.5 rounded-xl px-3.5 py-2.5 text-sm font-bold"
            style={tab === key ? primaryBtn : ghostBtn}>
            <Icon className="h-4 w-4" /> {t(label)}
          </button>
        ))}
      </div>

      {message && (
        <p role="status" className="mt-3 rounded-xl px-4 py-2.5 text-sm font-semibold"
          style={{ background: 'var(--success-surface)', color: 'var(--success)' }}>
          {t(message)}
        </p>
      )}
      {error && (
        <p role="alert" className="mt-3 rounded-xl px-4 py-2.5 text-sm font-semibold"
          style={{ background: 'var(--danger-surface)', color: 'var(--danger)' }}>
          {error}
        </p>
      )}

      <div className="mt-4 min-w-0">
        {tab === 'profile' && (
          <ProfileTab api={api} token={token} notify={notify} fail={fail} user={user} />
        )}
        {tab === 'services' && (
          <ServicesTab api={api} notify={notify} fail={fail} user={user} />
        )}
        {tab === 'reviews' && (isNurse || isDoctor || isLab || isPharmacy || isRadiology) && (
          <ReviewsTab api={api} notify={notify} fail={fail} lang={lang} />
        )}
        {tab === 'hours' && (
          <HoursTab api={api} notify={notify} fail={fail} lang={lang} />
        )}
        {tab === 'inbox' && (
          <InboxTab api={api} notify={notify} fail={fail} lang={lang} user={user} />
        )}
        {tab === 'clinics' && isDoctor && (
          <ClinicsTab api={api} notify={notify} fail={fail} />
        )}
        {tab === 'schedule' && isDoctor && (
          <ScheduleTab api={api} fail={fail} lang={lang} />
        )}
        {tab === 'requests' && isHospital && (
          <HospitalRequestsTab api={api} notify={notify} fail={fail} lang={lang} />
        )}
        {tab === 'staff' && isHospital && (
          <HospitalStaffTab api={api} notify={notify} fail={fail} />
        )}
        {tab === 'hospital-settings' && isHospital && (
          <HospitalSettingsTab api={api} notify={notify} fail={fail} />
        )}
        {tab === 'blood-inventory' && isBlood && (
          <BloodInventoryTab api={api} notify={notify} fail={fail} lang={lang} />
        )}
        {tab === 'blood-requests' && isBlood && (
          <BloodRequestsTab api={api} notify={notify} fail={fail} lang={lang} />
        )}
        {tab === 'blood-donors' && isBlood && (
          <BloodDonorsTab api={api} notify={notify} fail={fail} lang={lang} />
        )}
        {tab === 'patients' && isDoctor && (
          <PatientsTab api={api} fail={fail} lang={lang} />
        )}
      </div>
    </div>
  )
}

function ProfileTab({ api, token, notify, fail, user }) {
  const { t } = useLanguage()
  const [form, setForm] = useState(null)
  const [phones, setPhones] = useState('')
  const [location, setLocation] = useState({ latitude: null, longitude: null, accuracy_m: null })
  const [saving, setSaving] = useState(false)
  const isNurse = user?.user_type === 'nurse'
  const isDoctor = user?.user_type === 'doctor'
  const [areas, setAreas] = useState('')
  const [contact, setContact] = useState({ whatsapp: '', email: '' })
  const [details, setDetails] = useState({
    experience_years: '', languages: '', gender: '',
    qualifications: '', sub_specializations: '', memberships: '',
  })

  useEffect(() => {
    api('/api/provider/profile').then((data) => {
      setForm(data.profile)
      setPhones((data.profile.phones || []).join('، '))
      setLocation({
        latitude: data.profile.latitude, longitude: data.profile.longitude,
        accuracy_m: data.profile.location_accuracy_m,
      })
      setAreas((data.profile.service_areas || []).join('، '))
      setContact({
        whatsapp: data.profile.contact_methods?.whatsapp || '',
        email: data.profile.contact_methods?.email || '',
      })
      setDetails({
        experience_years:
          data.profile.professional_details?.experience_years ?? '',
        languages: data.profile.professional_details?.languages || '',
        gender: data.profile.professional_details?.gender || '',
        qualifications:
          data.profile.professional_details?.qualifications || '',
        sub_specializations:
          data.profile.professional_details?.sub_specializations || '',
        memberships: data.profile.professional_details?.memberships || '',
      })
    }).catch(fail)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api])

  if (!form) return <p className="text-sm" style={muted}>{t('جارٍ التحميل…')}</p>
  const set = (key) => (e) => setForm((f) => ({ ...f, [key]: e.target.value }))

  const save = async () => {
    setSaving(true)
    try {
      const data = await api('/api/provider/profile', {
        method: 'PUT',
        body: JSON.stringify({
          display_name: form.display_name, description: form.description,
          specialty: form.specialty, address: form.address, city: form.city,
          phones: phones.split(/[،,]/).map((p) => p.trim()).filter(Boolean),
          service_areas: areas.split(/[،,]/).map((a) => a.trim()).filter(Boolean),
          contact_methods: contact,
          professional_details: details,
          latitude: location.latitude, longitude: location.longitude,
          location_accuracy_m: location.accuracy_m,
        }),
      })
      setForm(data.profile)
      notify('تم حفظ الملف المهني')
    } catch (err) { fail(err) } finally { setSaving(false) }
  }

  // إيقاف/استئناف الاستقبال من بوابة الخادم الواحدة — الرد يحمل
  // الحالة الفعلية بنفس سبب الشارة فيتحدث الزر والشارة معًا.
  const toggleAccepting = async () => {
    const next = form.visibility?.reason_code === 'accepting_stopped'
    setSaving(true)
    try {
      const data = await api('/api/provider/status/accepting', {
        method: 'PUT',
        body: JSON.stringify({ accepting_orders: next }),
      })
      setForm((f) => ({ ...f, visibility: data.effective_status,
        effective_status: data.effective_status,
        approved: data.effective_status.approved }))
      notify(data.message)
    } catch (err) { fail(err) } finally { setSaving(false) }
  }

  const uploadImage = async (file) => {
    if (!file) return
    const body = new FormData()
    body.append('image', file)
    try {
      const res = await fetch('/api/provider/profile-image', {
        method: 'POST', headers: { Authorization: `Bearer ${token}` }, body,
      })
      const data = await res.json().catch(() => ({}))
      if (!res.ok) throw new Error(data.message || t('تعذر رفع الصورة'))
      setForm(data.profile)
      notify('تم حفظ الصورة/الشعار')
    } catch (err) { fail(err) }
  }

  return (
    <>
    <section className="rounded-2xl p-4 shadow-sm sm:p-6" style={card}>
      <div className="flex flex-wrap items-center gap-4">
        {form.image_url
          ? <img src={form.image_url} alt="" className="h-20 w-20 rounded-2xl object-cover" />
          : (
            <span className="flex h-20 w-20 items-center justify-center rounded-2xl text-2xl font-black"
              style={{ background: 'var(--surface-2)', color: 'var(--brand)' }}>
              {(form.display_name || 'ص').charAt(0)}
            </span>
          )}
        <div className="min-w-0">
          <p className="text-lg font-black">
            {form.entity_display_name || form.display_name
              || t('استكمل اسم الجهة')}
          </p>
          {form.missing_fields?.length > 0 && (
            <p className="mt-1 text-sm font-semibold"
              style={{ color: 'var(--warning)' }}>
              {t('ناقص — استكمله')}: {form.missing_fields
                .map((f) => t(f.label_ar)).join('، ')}
            </p>
          )}
          {form.location_label_ar && (
            <p className="mt-1 text-sm" style={muted}>
              {t(form.location_label_ar)}
              {form.location_state === 'precise' && form.map_url && (
                <> · <a href={form.map_url} target="_blank"
                  rel="noreferrer" className="font-bold"
                  style={{ color: 'var(--brand)' }}>
                  {t('الموقع على الخريطة')}</a></>
              )}
            </p>
          )}
          <p className="text-sm" style={muted}>
            {t(form.role_label)}
            {' · '}
            {form.approved ? t('حساب معتمد') : t('بانتظار الاعتماد')}
          </p>
          {form.visibility && (
            <p className="mt-1.5">
              <span className="inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-black"
                style={form.visibility.visible
                  ? { background: 'var(--success-surface)', color: 'var(--success)' }
                  : { background: 'var(--warning-surface)', color: 'var(--warning)' }}>
                {form.visibility.visible ? t('ظاهر للمرضى') : t('مش ظاهر للمرضى')}
                {' — '}{t(form.visibility.reason_ar)}
              </span>
              {form.visibility.approved && (
                <button type="button" disabled={saving}
                  onClick={toggleAccepting}
                  className="ms-2 rounded-full px-3 py-1 text-xs font-black"
                  style={ghostBtn}>
                  {form.visibility.reason_code === 'accepting_stopped'
                    ? t('استئناف استقبال الطلبات')
                    : t('إيقاف استقبال الطلبات')}
                </button>
              )}
            </p>
          )}
          {isDoctor && form.verification && (
            <p className="mt-1.5 flex flex-wrap items-center gap-1.5 text-sm font-semibold">
              <ShieldCheck className="h-4 w-4"
                style={{ color: form.verification.is_verified
                  ? 'var(--success)' : 'var(--text-muted)' }} />
              {form.verification.is_verified
                ? t('بياناتك موثقة من إدارة المنصة')
                : t('بياناتك بانتظار التوثيق من إدارة المنصة')}
              {form.verification.total_reviews > 0
                ? ` · ${t('تقييمك')} ${form.verification.rating} ${t('من 5')} (${form.verification.total_reviews})`
                : ` · ${t('لا تقييمات بعد')}`}
            </p>
          )}
          <label className="mt-2 inline-block cursor-pointer rounded-xl px-3 py-2 text-sm font-bold" style={ghostBtn}>
            {t('رفع صورة/شعار')}
            <input type="file" accept="image/jpeg,image/png,image/webp" className="hidden"
              onChange={(e) => uploadImage(e.target.files?.[0])} />
          </label>
        </div>
      </div>

      <div className="mt-5 grid gap-4 sm:grid-cols-2">
        <Field label="الاسم المعروض للمرضى">
          <input value={form.display_name || ''} onChange={set('display_name')}
            className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
        </Field>
        <Field label={isNurse ? 'المؤهل التمريضي' : 'التخصص أو نوع المنشأة'}>
          <input value={form.specialty || ''} onChange={set('specialty')}
            className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
        </Field>
        <div className="sm:col-span-2">
          <Field label="وصف مختصر">
            <textarea value={form.description || ''} onChange={set('description')} rows={3}
              className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
          </Field>
        </div>
        <Field label="العنوان">
          <input value={form.address || ''} onChange={set('address')}
            className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
        </Field>
        <Field label="المدينة">
          <input value={form.city || ''} onChange={set('city')}
            className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
        </Field>
        <div className="sm:col-span-2">
          <Field label="أرقام التواصل (افصل بينها بفاصلة)">
            <input value={phones} onChange={(e) => setPhones(e.target.value)} dir="ltr"
              className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
          </Field>
        </div>
        {isNurse && (
          <>
            <div className="sm:col-span-2">
              <Field label="مناطق خدمة نصية للعرض فقط (التغطية الهندسية بالأسفل هي اللي تستقبل الطلبات)">
                <input value={areas} onChange={(e) => setAreas(e.target.value)}
                  placeholder={t('مثال: مدينة نصر، مصر الجديدة')}
                  className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
              </Field>
            </div>
            <Field label="واتساب للتواصل">
              <input value={contact.whatsapp} dir="ltr"
                onChange={(e) => setContact({ ...contact, whatsapp: e.target.value })}
                className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
            </Field>
            <Field label="بريد التواصل">
              <input value={contact.email} dir="ltr" type="email"
                onChange={(e) => setContact({ ...contact, email: e.target.value })}
                className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
            </Field>
            <Field label="سنوات الخبرة">
              <input value={details.experience_years} type="number" min="0" max="70"
                onChange={(e) => setDetails(
                  { ...details, experience_years: e.target.value })}
                className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
            </Field>
            <Field label="ممرض / ممرضة">
              <select value={details.gender}
                onChange={(e) => setDetails({ ...details, gender: e.target.value })}
                className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle}>
                <option value="">{t('غير محدد')}</option>
                <option value="ممرض">{t('ممرض')}</option>
                <option value="ممرضة">{t('ممرضة')}</option>
              </select>
            </Field>
            <Field label="اللغات">
              <input value={details.languages}
                onChange={(e) => setDetails({ ...details, languages: e.target.value })}
                className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
            </Field>
          </>
        )}
        {isDoctor && (
          <>
            <Field label="تخصصات فرعية">
              <input value={details.sub_specializations}
                onChange={(e) => setDetails(
                  { ...details, sub_specializations: e.target.value })}
                placeholder={t('مثال: جهاز هضمي وكبد')}
                className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
            </Field>
            <Field label="سنوات الخبرة">
              <input value={details.experience_years} type="number" min="0" max="70"
                onChange={(e) => setDetails(
                  { ...details, experience_years: e.target.value })}
                className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
            </Field>
            <div className="sm:col-span-2">
              <Field label="المؤهلات العلمية">
                <textarea rows={2} value={details.qualifications}
                  onChange={(e) => setDetails(
                    { ...details, qualifications: e.target.value })}
                  placeholder={t('مثال: ماجستير باطنة — جامعة القاهرة')}
                  className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
              </Field>
            </div>
            <Field label="عضويات مهنية">
              <input value={details.memberships}
                onChange={(e) => setDetails(
                  { ...details, memberships: e.target.value })}
                className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
            </Field>
            <Field label="اللغات">
              <input value={details.languages}
                onChange={(e) => setDetails({ ...details, languages: e.target.value })}
                className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
            </Field>
          </>
        )}
      </div>

      <div className="mt-4">
        <FacilityLocationField value={location} onChange={setLocation} />
      </div>

      <button type="button" onClick={save} disabled={saving}
        className="mt-5 flex items-center gap-2 rounded-xl px-5 py-2.5 text-sm font-bold disabled:opacity-60"
        style={primaryBtn}>
        <Save className="h-4 w-4" /> {saving ? t('جارٍ الحفظ…') : t('حفظ الملف المهني')}
      </button>
    </section>
    {isNurse && (
      <HomeCareCoverage api={api} notify={notify} fail={fail} />
    )}
    <ProviderDocumentsPanel providerType={form.role || user?.user_type} />
    </>
  )
}

const EMPTY_SERVICE = {
  name: '', category: '', description: '', price: '', requirements: '',
  duration_minutes: '', delivery_places: [], is_active: false,
}

function formatDuration(minutes, t) {
  if (!minutes) return ''
  if (minutes % (24 * 60) === 0) return `${minutes / (24 * 60)} ${t('يوم')}`
  if (minutes % 60 === 0) return `${minutes / 60} ${t('ساعة')}`
  return `${minutes} ${t('دقيقة')}`
}

function ServicesTab({ api, notify, fail, user }) {
  const { t } = useLanguage()
  const [services, setServices] = useState(null)
  const [form, setForm] = useState(EMPTY_SERVICE)
  const [editingId, setEditingId] = useState(null)
  const isNurse = user?.user_type === 'nurse'
  const isDoctor = user?.user_type === 'doctor'
  const isLab = user?.user_type === 'lab'
  const isPharmacy = user?.user_type === 'pharmacy'
  const isRadiology = user?.user_type === 'radiology_center'
  const isBlood = user?.user_type === 'blood_bank'
  const [categoryFilter, setCategoryFilter] = useState('')
  const [details, setDetails] = useState({})
  const [durationValue, setDurationValue] = useState('')
  const [durationUnit, setDurationUnit] = useState('minutes')

  const load = useCallback(() => {
    api('/api/provider/services')
      .then((data) => setServices(data.services)).catch(fail)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api])
  useEffect(load, [load])

  const save = async () => {
    const unitMinutes = { minutes: 1, hours: 60, days: 24 * 60 }[durationUnit]
    const payload = {
      ...form,
      ...((isLab || isPharmacy || isRadiology || isBlood) ? { details } : {}),
      price: form.price === '' ? null : Number(form.price),
      duration_minutes: durationValue === ''
        ? null : Number(durationValue) * unitMinutes,
    }
    try {
      if (editingId) {
        await api(`/api/provider/services/${editingId}`, {
          method: 'PUT', body: JSON.stringify(payload),
        })
        notify('تم حفظ الخدمة')
      } else {
        await api('/api/provider/services', {
          method: 'POST', body: JSON.stringify(payload),
        })
        notify('تمت إضافة الخدمة')
      }
      setForm(EMPTY_SERVICE); setEditingId(null); setDetails({})
      setDurationValue(''); setDurationUnit('minutes'); load()
    } catch (err) { fail(err) }
  }

  const toggle = async (service) => {
    try {
      await api(`/api/provider/services/${service.id}`, {
        method: 'PUT', body: JSON.stringify({ is_active: !service.is_active }),
      })
      notify(service.is_active ? 'أُوقفت الخدمة عن الظهور للمرضى' : 'فُعّلت الخدمة وتظهر الآن للمرضى')
      load()
    } catch (err) { fail(err) }
  }

  const remove = async (service) => {
    try {
      await api(`/api/provider/services/${service.id}`, { method: 'DELETE' })
      notify('تم حذف الخدمة'); load()
    } catch (err) { fail(err) }
  }

  const edit = (service) => {
    setEditingId(service.id)
    setDetails(service.details || {})
    setForm({
      name: service.name, category: service.category || '',
      description: service.description || '',
      price: service.price ?? '', requirements: service.requirements || '',
      duration_minutes: service.duration_minutes ?? '',
      delivery_places: service.delivery_places || [],
      is_active: service.is_active,
    })
    const mins = service.duration_minutes
    if (mins && mins % (24 * 60) === 0) {
      setDurationValue(String(mins / (24 * 60))); setDurationUnit('days')
    } else if (mins && mins % 60 === 0) {
      setDurationValue(String(mins / 60)); setDurationUnit('hours')
    } else {
      setDurationValue(mins ? String(mins) : ''); setDurationUnit('minutes')
    }
  }

  if (!services) return <p className="text-sm" style={muted}>{t('جارٍ التحميل…')}</p>

  return (
    <div className="grid min-w-0 gap-4">
      <section className="rounded-2xl p-4 shadow-sm sm:p-6" style={card}>
        <h2 className="font-black">{editingId ? t('تعديل خدمة') : t('إضافة خدمة')}</h2>
        <p className="mt-1 text-sm" style={muted}>
          {t('لا تظهر الخدمة للمرضى إلا بعد تفعيلك لها. اترك السعر فارغًا ليظهر «السعر يحدد عند الطلب».')}
        </p>
        {isDoctor && !editingId && (
          <div className="mt-3 flex flex-wrap gap-2">
            {DOCTOR_TEMPLATES.map(([name, category, place]) => (
              <button key={name} type="button" style={ghostBtn}
                onClick={() => setForm({
                  ...EMPTY_SERVICE, name, category,
                  delivery_places: [place],
                })}
                className="rounded-full px-3 py-1.5 text-sm font-semibold">
                {t(name)}
              </button>
            ))}
          </div>
        )}
        {isNurse && !editingId && (
          <div className="mt-3 flex flex-wrap gap-2">
            {NURSING_TEMPLATES.map(([name, category]) => (
              <button key={name} type="button" style={ghostBtn}
                onClick={() => setForm({
                  ...EMPTY_SERVICE, name, category,
                  delivery_places: ['home'],
                })}
                className="rounded-full px-3 py-1.5 text-sm font-semibold">
                {t(name)}
              </button>
            ))}
          </div>
        )}
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <Field label="اسم الخدمة">
            <input value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })}
              className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
          </Field>
          {(isNurse || isDoctor || isLab || isPharmacy || isRadiology || isBlood) && (
            <Field label={isDoctor ? 'نوع الخدمة' : isLab ? 'فئة التحليل'
              : isPharmacy ? 'فئة المنتج' : isRadiology ? 'فئة الأشعة'
                : isBlood ? 'نوع الدم / المكون' : 'تصنيف الخدمة'}>
              <select value={form.category}
                onChange={(e) => setForm({ ...form, category: e.target.value })}
                className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle}>
                <option value="">{t('اختر التصنيف')}</option>
                {(isDoctor ? DOCTOR_CATEGORIES
                  : isLab ? LAB_CATEGORIES
                    : isPharmacy ? PHARMACY_CATEGORIES
                      : isRadiology ? RADIOLOGY_CATEGORIES
                        : isBlood ? BLOOD_CATEGORIES : NURSING_CATEGORIES)
                  .map(([key, label]) => (
                    <option key={key} value={key}>{t(label)}</option>
                  ))}
              </select>
            </Field>
          )}
          <Field label="السعر بالجنيه (اختياري)">
            <input type="number" min="0" step="any" value={form.price}
              placeholder={t('السعر يحدد عند الطلب')}
              onChange={(e) => setForm({ ...form, price: e.target.value })}
              className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
          </Field>
          <Field label="المدة (اختياري)">
            <span className="flex gap-2">
              <input type="number" min="1" value={durationValue}
                onChange={(e) => setDurationValue(e.target.value)}
                className="w-full min-w-0 rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
              <select value={durationUnit} aria-label={t('وحدة المدة')}
                onChange={(e) => setDurationUnit(e.target.value)}
                className="shrink-0 rounded-xl px-2 py-2.5 text-sm" style={inputStyle}>
                <option value="minutes">{t('دقيقة')}</option>
                <option value="hours">{t('ساعة')}</option>
                <option value="days">{t('يوم')}</option>
              </select>
            </span>
          </Field>
          <Field label="متطلبات الخدمة">
            <input value={form.requirements}
              onChange={(e) => setForm({ ...form, requirements: e.target.value })}
              className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
          </Field>
          <div className="sm:col-span-2">
            <Field label="وصف الخدمة">
              <textarea rows={2} value={form.description}
                onChange={(e) => setForm({ ...form, description: e.target.value })}
                className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
            </Field>
          </div>
        </div>
        {isLab && (
          <div className="mt-4 grid gap-4 sm:grid-cols-2">
            <Field label="نوع العينة">
              <input value={details.sample_type || ''}
                onChange={(e) => setDetails({ ...details, sample_type: e.target.value })}
                placeholder={t('مثال: دم / بول / مسحة')}
                className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
            </Field>
            {form.category === 'microbiology_cultures' && (
              <Field label="نوع المزرعة">
                <input value={details.culture_type || ''}
                  onChange={(e) => setDetails({ ...details, culture_type: e.target.value })}
                  placeholder={t('مثال: مزرعة بول وحساسية')}
                  className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
              </Field>
            )}
            <Field label="ساعات الصيام المطلوبة">
              <input type="number" min="0" value={details.fasting_hours ?? ''}
                onChange={(e) => setDetails({ ...details, fasting_hours: e.target.value })}
                className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
            </Field>
            <Field label="مدة ظهور النتيجة">
              <input value={details.result_duration || ''}
                onChange={(e) => setDetails({ ...details, result_duration: e.target.value })}
                placeholder={t('مثال: نفس اليوم / 3 أيام للمزارع')}
                className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
            </Field>
            <Field label="قيود قبل التحليل">
              <input value={details.restrictions || ''}
                onChange={(e) => setDetails({ ...details, restrictions: e.target.value })}
                className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
            </Field>
            <label className="flex items-center gap-2 text-sm font-semibold">
              <input type="checkbox" checked={Boolean(details.home_collection)}
                onChange={(e) => setDetails({ ...details, home_collection: e.target.checked })} />
              {t('متاح سحب منزلي لهذا التحليل')}
            </label>
            {details.home_collection && (
              <>
                <Field label="رسوم الزيارة المنزلية (منفصلة عن سعر الفحص)">
                  <input type="number" min="0" step="any" value={details.home_fee ?? ''}
                    onChange={(e) => setDetails({ ...details, home_fee: e.target.value })}
                    className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
                </Field>
                <Field label="مناطق السحب المنزلي (افصل بفاصلة)">
                  <input value={Array.isArray(details.service_areas)
                    ? details.service_areas.join('، ') : (details.service_areas || '')}
                    onChange={(e) => setDetails({ ...details, service_areas: e.target.value })}
                    className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
                </Field>
              </>
            )}
          </div>
        )}
        {isPharmacy && (
          <div className="mt-4 grid gap-4 sm:grid-cols-2">
            <Field label="كمية المخزون الحالية">
              <input type="number" min="0" value={details.stock_quantity ?? ''}
                onChange={(e) => setDetails({ ...details, stock_quantity: e.target.value })}
                className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
            </Field>
            <Field label="وحدة المخزون">
              <input value={details.stock_unit || ''}
                onChange={(e) => setDetails({ ...details, stock_unit: e.target.value })}
                placeholder={t('مثال: علبة / شريط / قطعة')}
                className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
            </Field>
            <label className="flex items-center gap-2 text-sm font-semibold">
              <input type="checkbox" checked={Boolean(details.requires_prescription)}
                onChange={(e) => setDetails({ ...details, requires_prescription: e.target.checked })} />
              {t('يتطلب مراجعة وصفة قبل الصرف')}
            </label>
            <label className="flex items-center gap-2 text-sm font-semibold">
              <input type="checkbox" checked={Boolean(details.delivery_enabled)}
                onChange={(e) => setDetails({ ...details, delivery_enabled: e.target.checked })} />
              {t('خدمة التوصيل متاحة لهذا المنتج')}
            </label>
            {details.delivery_enabled && (
              <>
                <Field label="مناطق التوصيل (افصل بفاصلة)">
                  <input value={Array.isArray(details.delivery_zones)
                    ? details.delivery_zones.join('، ') : (details.delivery_zones || '')}
                    onChange={(e) => setDetails({ ...details, delivery_zones: e.target.value })}
                    className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
                </Field>
                <Field label="رسوم التوصيل">
                  <input type="number" min="0" step="any" value={details.delivery_fee ?? ''}
                    onChange={(e) => setDetails({ ...details, delivery_fee: e.target.value })}
                    className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
                </Field>
                <Field label="أوقات التوصيل (افصل بفاصلة)">
                  <input value={Array.isArray(details.delivery_times)
                    ? details.delivery_times.join('، ') : (details.delivery_times || '')}
                    onChange={(e) => setDetails({ ...details, delivery_times: e.target.value })}
                    placeholder={t('مثال: 10ص-10م')}
                    className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
                </Field>
              </>
            )}
            <p className="text-sm sm:col-span-2" style={muted}>
              {t('حدّث كمية المخزون باستمرار: المخزون الصفري أو غير المحدَّث منذ أكثر من 7 أيام لا يظهر للمرضى كمتوفر.')}
            </p>
          </div>
        )}
        {isRadiology && (
          <div className="mt-4 grid gap-4 sm:grid-cols-2">
            <Field label="التحضير المعتمد للفحص">
              <input value={details.preparation || ''}
                onChange={(e) => setDetails({ ...details, preparation: e.target.value })}
                placeholder={t('مثال: صيام 6 ساعات')}
                className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
            </Field>
            <Field label="مدة ظهور التقرير">
              <input value={details.result_duration || ''}
                onChange={(e) => setDetails({ ...details, result_duration: e.target.value })}
                className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
            </Field>
            <Field label="قيود / موانع">
              <input value={details.restrictions || ''}
                onChange={(e) => setDetails({ ...details, restrictions: e.target.value })}
                className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
            </Field>
            <label className="flex items-center gap-2 text-sm font-semibold">
              <input type="checkbox" checked={Boolean(details.contrast)}
                onChange={(e) => setDetails({ ...details, contrast: e.target.checked })} />
              {t('يستخدم صبغة')}
            </label>
            <label className="flex items-center gap-2 text-sm font-semibold">
              <input type="checkbox" checked={Boolean(details.home_service)}
                onChange={(e) => setDetails({ ...details, home_service: e.target.checked })} />
              {t('متاحة أشعة منزلية لهذا الفحص')}
            </label>
            {details.home_service && (
              <>
                <Field label="رسوم الزيارة المنزلية (منفصلة عن سعر الفحص)">
                  <input type="number" min="0" step="any" value={details.home_fee ?? ''}
                    onChange={(e) => setDetails({ ...details, home_fee: e.target.value })}
                    className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
                </Field>
                <Field label="مناطق الأشعة المنزلية (افصل بفاصلة)">
                  <input value={Array.isArray(details.service_areas)
                    ? details.service_areas.join('، ') : (details.service_areas || '')}
                    onChange={(e) => setDetails({ ...details, service_areas: e.target.value })}
                    className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
                </Field>
              </>
            )}
          </div>
        )}
        {isBlood && (
          <div className="mt-4 grid gap-4 sm:grid-cols-2">
            <Field label="الفصيلة">
              <select value={details.blood_type || ''}
                onChange={(e) => setDetails({ ...details, blood_type: e.target.value })}
                className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle}>
                <option value="">{t('اختر الفصيلة')}</option>
                {BLOOD_TYPES.map((type) => (
                  <option key={type} value={type}>{type}</option>
                ))}
              </select>
            </Field>
            <Field label="اشتراطات الحصول عليها">
              <input value={details.conditions || ''}
                onChange={(e) => setDetails({ ...details, conditions: e.target.value })}
                placeholder={t('مثال: طلب رسمي مختوم من المستشفى')}
                className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
            </Field>
          </div>
        )}
        <p className="mt-4 text-sm font-semibold">{t('أماكن التقديم')}</p>
        <div className="mt-2 flex flex-wrap gap-2">
          {(isDoctor ? DOCTOR_PLACES : isNurse ? NURSING_PLACES
            : isLab ? LAB_PLACES : isPharmacy ? PHARMACY_PLACES
              : isRadiology ? RADIOLOGY_PLACES : PLACES).map(([key, label]) => {
            const active = form.delivery_places.includes(key)
            return (
              <button key={key} type="button" aria-pressed={active}
                onClick={() => setForm({
                  ...form,
                  delivery_places: active
                    ? form.delivery_places.filter((p) => p !== key)
                    : [...form.delivery_places, key],
                })}
                className="rounded-full px-3 py-1.5 text-sm font-semibold"
                style={active ? primaryBtn : ghostBtn}>
                {t(label)}
              </button>
            )
          })}
        </div>
        <label className="mt-4 flex items-center gap-2 text-sm font-semibold">
          <input type="checkbox" checked={form.is_active}
            onChange={(e) => setForm({ ...form, is_active: e.target.checked })} />
          {t('مفعّلة وتظهر للمرضى')}
        </label>
        <div className="mt-4 flex flex-wrap gap-2">
          <button type="button" onClick={save}
            className="flex items-center gap-2 rounded-xl px-5 py-2.5 text-sm font-bold"
            style={primaryBtn}>
            {editingId ? <Save className="h-4 w-4" /> : <Plus className="h-4 w-4" />}
            {editingId ? t('حفظ الخدمة') : t('إضافة الخدمة')}
          </button>
          {editingId && (
            <button type="button" style={ghostBtn}
              onClick={() => { setEditingId(null); setForm(EMPTY_SERVICE) }}
              className="rounded-xl px-4 py-2.5 text-sm font-bold">
              {t('إلغاء التعديل')}
            </button>
          )}
        </div>
      </section>

      {isPharmacy && services.length > 0 && (
        <div className="flex flex-wrap gap-2">
          <button type="button" onClick={() => setCategoryFilter('')}
            className="rounded-full px-3 py-1.5 text-sm font-bold"
            style={!categoryFilter ? primaryBtn : ghostBtn}>{t('كل الفئات')}</button>
          {PHARMACY_CATEGORIES.map(([key, label]) => (
            <button key={key} type="button" onClick={() => setCategoryFilter(key)}
              className="rounded-full px-3 py-1.5 text-sm font-bold"
              style={categoryFilter === key ? primaryBtn : ghostBtn}>
              {t(label)} ({services.filter((x) => x.category === key).length})
            </button>
          ))}
        </div>
      )}
      {services.length === 0 && (
        <section className="rounded-2xl p-6 text-center shadow-sm" style={card}>
          <p className="font-bold">{t('لا خدمات بعد')}</p>
          <p className="mt-1 text-sm" style={muted}>
            {t('أضف أول خدمة من النموذج بالأعلى، وفعّلها عندما تكون جاهزة للمرضى.')}
          </p>
        </section>
      )}
      {services.filter((service) => !isPharmacy || !categoryFilter
        || service.category === categoryFilter).map((service) => (
        <section key={service.id} className="rounded-2xl p-4 shadow-sm sm:p-5" style={card}>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <p className="font-black">{service.name}</p>
              <p className="mt-1 text-sm" style={muted}>
                {service.price != null
                  ? `${service.price} ${t('جنيه')}` : t('السعر يحدد عند الطلب')}
                {service.category
                  ? ` · ${t([...DOCTOR_CATEGORIES, ...NURSING_CATEGORIES, ...LAB_CATEGORIES, ...PHARMACY_CATEGORIES, ...RADIOLOGY_CATEGORIES, ...BLOOD_CATEGORIES].find(
                    ([k]) => k === service.category)?.[1] || service.category)}`
                  : ''}
                {service.duration_minutes
                  ? ` · ${formatDuration(service.duration_minutes, t)}` : ''}
                {service.delivery_places?.length
                  ? ` · ${service.delivery_places.map(
                    (p) => t(PLACES.find(([k]) => k === p)?.[1] || p)).join('، ')}`
                  : ''}
              </p>
              {service.description && <p className="mt-1 text-sm">{service.description}</p>}
              {service.requirements && (
                <p className="mt-1 text-sm" style={muted}>
                  {t('المتطلبات')}: {service.requirements}
                </p>
              )}
              {service.details && Object.keys(service.details).length > 0 && (
                <p className="mt-1 text-sm" style={muted}>
                  {[
                    service.details.culture_type,
                    service.details.sample_type
                      ? `${t('العينة')}: ${service.details.sample_type}` : '',
                    service.details.fasting_hours
                      ? `${t('صيام')} ${service.details.fasting_hours} ${t('ساعة')}` : '',
                    service.details.result_duration
                      ? `${t('النتيجة')}: ${service.details.result_duration}` : '',
                    service.details.home_collection
                      ? `${t('سحب منزلي')}${service.details.home_fee != null
                        ? ` (${t('رسوم زيارة')} ${service.details.home_fee} ${t('جنيه')})` : ''}` : '',
                    service.details.preparation
                      ? `${t('التحضير')}: ${service.details.preparation}` : '',
                    service.details.home_service
                      ? `${t('أشعة منزلية')}${service.details.home_fee != null
                        ? ` (${t('رسوم زيارة')} ${service.details.home_fee} ${t('جنيه')})` : ''}` : '',
                    service.details.stock_quantity != null
                      ? `${t('المخزون')}: ${service.details.stock_quantity} ${service.details.stock_unit || ''}` : '',
                    service.details.requires_prescription
                      ? t('يتطلب مراجعة وصفة') : '',
                    service.details.delivery_enabled
                      ? `${t('توصيل متاح')}${service.details.delivery_fee != null
                        ? ` (${service.details.delivery_fee} ${t('جنيه')})` : ''}`
                      : '',
                  ].filter(Boolean).join(' · ')}
                </p>
              )}
            </div>
            <span className="rounded-full px-3 py-1 text-xs font-bold"
              style={service.is_active
                ? { background: 'var(--success-surface)', color: 'var(--success)' }
                : { background: 'var(--surface-2)', color: 'var(--text-muted)' }}>
              {service.is_active ? t('مفعّلة للمرضى') : t('غير مفعّلة')}
            </span>
          </div>
          <div className="mt-3 flex flex-wrap gap-2">
            <button type="button" onClick={() => toggle(service)} style={ghostBtn}
              className="rounded-xl px-3.5 py-2 text-sm font-bold">
              {service.is_active ? t('إيقاف الظهور') : t('تفعيل للمرضى')}
            </button>
            <button type="button" onClick={() => edit(service)} style={ghostBtn}
              className="rounded-xl px-3.5 py-2 text-sm font-bold">{t('تعديل')}</button>
            <button type="button" onClick={() => remove(service)}
              className="flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-sm font-bold"
              style={{ background: 'var(--danger-surface)', color: 'var(--danger)' }}>
              <Trash2 className="h-4 w-4" /> {t('حذف')}
            </button>
          </div>
        </section>
      ))}
    </div>
  )
}

function HoursTab({ api, notify, fail, lang }) {
  const { t } = useLanguage()
  const [rows, setRows] = useState(null)
  const [closures, setClosures] = useState([])
  const [closureForm, setClosureForm] = useState(
    { start_date: '', end_date: '', reason: '' })

  const load = useCallback(() => {
    api('/api/provider/working-hours').then((data) => {
      const byDay = {}
      ;(data.working_hours || []).forEach((r) => { byDay[r.day_of_week] = r })
      setRows(DAYS.map((_, day) => ({
        day_of_week: day,
        start_time: byDay[day]?.start_time || '09:00',
        end_time: byDay[day]?.end_time || '17:00',
        is_open: byDay[day] ? !!byDay[day].is_open : false,
      })))
      setClosures(data.closures || [])
    }).catch(fail)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api])
  useEffect(load, [load])

  if (!rows) return <p className="text-sm" style={muted}>{t('جارٍ التحميل…')}</p>

  const saveHours = async () => {
    try {
      await api('/api/provider/working-hours', {
        method: 'PUT', body: JSON.stringify({ working_hours: rows }),
      })
      notify('تم حفظ أيام وساعات العمل — الحجز خارجها مرفوض من الخادم')
    } catch (err) { fail(err) }
  }

  const addClosure = async () => {
    try {
      await api('/api/provider/closures', {
        method: 'POST', body: JSON.stringify(closureForm),
      })
      setClosureForm({ start_date: '', end_date: '', reason: '' })
      notify('تمت إضافة فترة الإغلاق'); load()
    } catch (err) { fail(err) }
  }

  const removeClosure = async (id) => {
    try {
      await api(`/api/provider/closures/${id}`, { method: 'DELETE' })
      notify('تم حذف فترة الإغلاق'); load()
    } catch (err) { fail(err) }
  }

  return (
    <div className="grid min-w-0 gap-4">
      <section className="rounded-2xl p-4 shadow-sm sm:p-6" style={card}>
        <h2 className="font-black">{t('أيام وساعات العمل')}</h2>
        <p className="mt-1 text-sm" style={muted}>
          {t('الحجز خارج هذه الأوقات يُرفض من الخادم. إن لم تحدد ساعات بعد، لن يُمنع الحجز بسبب الساعات.')}
        </p>
        <div className="mt-4 grid gap-2">
          {rows.map((row, i) => (
            <div key={row.day_of_week}
              className="flex flex-wrap items-center gap-3 rounded-xl px-3 py-2.5"
              style={{ background: 'var(--surface-2)' }}>
              <label className="flex w-28 items-center gap-2 text-sm font-bold">
                <input type="checkbox" checked={row.is_open}
                  onChange={(e) => setRows(rows.map((r, j) => (
                    j === i ? { ...r, is_open: e.target.checked } : r)))} />
                {t(DAYS[row.day_of_week])}
              </label>
              <input type="time" value={row.start_time} disabled={!row.is_open}
                aria-label={t('وقت الفتح')}
                onChange={(e) => setRows(rows.map((r, j) => (
                  j === i ? { ...r, start_time: e.target.value } : r)))}
                className="rounded-lg px-2 py-1.5 text-sm disabled:opacity-40"
                style={inputStyle} />
              <span className="text-sm" style={muted}>{t('إلى')}</span>
              <input type="time" value={row.end_time} disabled={!row.is_open}
                aria-label={t('وقت الإغلاق')}
                onChange={(e) => setRows(rows.map((r, j) => (
                  j === i ? { ...r, end_time: e.target.value } : r)))}
                className="rounded-lg px-2 py-1.5 text-sm disabled:opacity-40"
                style={inputStyle} />
            </div>
          ))}
        </div>
        <button type="button" onClick={saveHours} style={primaryBtn}
          className="mt-4 flex items-center gap-2 rounded-xl px-5 py-2.5 text-sm font-bold">
          <Save className="h-4 w-4" /> {t('حفظ أوقات العمل')}
        </button>
      </section>

      <section className="rounded-2xl p-4 shadow-sm sm:p-6" style={card}>
        <h2 className="font-black">{t('فترات الإغلاق والإجازات')}</h2>
        <p className="mt-1 text-sm" style={muted}>
          {t('أي حجز داخل فترة إغلاق يُرفض من الخادم. التواريخ ميلادية.')}
        </p>
        <div className="mt-4 grid gap-4 sm:grid-cols-3">
          <Field label="من تاريخ">
            <input type="date" value={closureForm.start_date}
              onChange={(e) => setClosureForm(
                { ...closureForm, start_date: e.target.value })}
              className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
          </Field>
          <Field label="إلى تاريخ">
            <input type="date" value={closureForm.end_date}
              onChange={(e) => setClosureForm(
                { ...closureForm, end_date: e.target.value })}
              className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
          </Field>
          <Field label="السبب (اختياري)">
            <input value={closureForm.reason}
              onChange={(e) => setClosureForm(
                { ...closureForm, reason: e.target.value })}
              className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
          </Field>
        </div>
        <button type="button" onClick={addClosure} style={primaryBtn}
          className="mt-4 flex items-center gap-2 rounded-xl px-5 py-2.5 text-sm font-bold">
          <Plus className="h-4 w-4" /> {t('إضافة فترة إغلاق')}
        </button>
        {closures.length > 0 && (
          <ul className="mt-4 grid gap-2">
            {closures.map((closure) => (
              <li key={closure.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-xl px-3 py-2.5 text-sm"
                style={{ background: 'var(--surface-2)' }}>
                <span>
                  {formatDate(closure.start_date, lang)} — {formatDate(closure.end_date, lang)}
                  {closure.reason ? ` · ${closure.reason}` : ''}
                </span>
                <button type="button" onClick={() => removeClosure(closure.id)}
                  className="flex items-center gap-1 rounded-lg px-2.5 py-1.5 font-bold"
                  style={{ background: 'var(--danger-surface)', color: 'var(--danger)' }}>
                  <Trash2 className="h-3.5 w-3.5" /> {t('حذف')}
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}

function InboxTab({ api, notify, fail, lang, user }) {
  const { t } = useLanguage()
  const [data, setData] = useState(null)
  const [filter, setFilter] = useState('')
  const [homeOnly, setHomeOnly] = useState(false)
  const [scheduleAt, setScheduleAt] = useState({})
  const [history, setHistory] = useState({})
  const [note, setNote] = useState('')
  const isLab = user?.user_type === 'lab'
  const isRadiology = user?.user_type === 'radiology_center'

  const load = useCallback(() => {
    api('/api/provider/inbox').then(setData).catch(fail)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api])
  useEffect(load, [load])

  if (!data) return <p className="text-sm" style={muted}>{t('جارٍ التحميل…')}</p>
  const items = data.items.filter((i) =>
    (!filter || i.unified_status === filter)
    && (!homeOnly || i.home_collection || i.home_service))

  const transition = async (item, toStatus) => {
    try {
      await api(
        `/api/provider/inbox/${item.entity_type}/${item.entity_id}/transition`,
        { method: 'POST', body: JSON.stringify({ to_status: toStatus, note }) })
      setNote('')
      notify('تم تحديث حالة الطلب'); load()
    } catch (err) { fail(err) }
  }

  const showHistory = async (item) => {
    const key = `${item.entity_type}-${item.entity_id}`
    if (history[key]) {
      setHistory((h) => ({ ...h, [key]: null }))
      return
    }
    try {
      const result = await api(
        `/api/provider/inbox/${item.entity_type}/${item.entity_id}/history`)
      setHistory((h) => ({ ...h, [key]: result.history }))
    } catch (err) { fail(err) }
  }

  return (
    <div className="grid min-w-0 gap-4">
      <section className="rounded-2xl p-4 shadow-sm sm:p-5" style={card}>
        <h2 className="font-black">{t('طلبات جهتك فقط')}</h2>
        <p className="mt-1 text-sm" style={muted}>
          {t('كل طلبات دورك في مكان واحد بحالات موحدة، وبيانات كل مهمة فقط. الإجراءات التفصيلية (نتائج/تقارير/توصيل) من صفحة الطلب الأصلية.')}
        </p>
        <div className="mt-3 flex flex-wrap gap-2">
          <button type="button" onClick={() => setFilter('')}
            className="rounded-full px-3 py-1.5 text-sm font-bold"
            style={!filter ? primaryBtn : ghostBtn}>
            {t('الكل')} ({data.items.length})
          </button>
          {Object.entries(STATUS_LABELS).map(([key, label]) => (
            <button key={key} type="button" onClick={() => setFilter(key)}
              className="rounded-full px-3 py-1.5 text-sm font-bold"
              style={filter === key ? primaryBtn : ghostBtn}>
              {t(label)} ({data.counts[key] || 0})
            </button>
          ))}
        </div>
        {(isLab || isRadiology) && (
          <label className="mt-3 flex items-center gap-2 text-sm font-semibold">
            <input type="checkbox" checked={homeOnly}
              onChange={(e) => setHomeOnly(e.target.checked)} />
            {t(isLab ? 'سحب منزلي فقط' : 'أشعة منزلية فقط')}
          </label>
        )}
        <input value={note} onChange={(e) => setNote(e.target.value)}
          placeholder={t('سبب الرفض إلزامي ويصل للمريض حرفيًا — أو ملاحظة لتغيير الحالة')}
          className="mt-3 w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
      </section>

      {items.length === 0 && (
        <section className="rounded-2xl p-6 text-center shadow-sm" style={card}>
          <p className="font-bold">{t('لا طلبات في هذا التصنيف')}</p>
        </section>
      )}
      {items.map((item) => {
        const key = `${item.entity_type}-${item.entity_id}`
        return (
          <section key={key} className="rounded-2xl p-4 shadow-sm sm:p-5" style={card}>
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="font-black">
                  {t(item.entity_label)} #{item.entity_id} — {item.title}
                </p>
                <p className="mt-1 text-sm" style={muted}>
                  {item.patient_name ? `${item.patient_name} · ` : ''}
                  {item.subtitle ? `${item.subtitle} · ` : ''}
                  {item.scheduled_at
                    ? `${t('الموعد')}: ${formatDateTime(item.scheduled_at, lang)} · ` : ''}
                  {t('وصل')}: {formatDateTime(item.created_at, lang)}
                </p>
              </div>
              <span className="rounded-full px-3 py-1 text-xs font-bold"
                style={{ background: 'var(--info-surface)', color: 'var(--info)' }}>
                {t(item.status_label_ar || statusLabel(STATUS_LABELS, item.unified_status))}
              </span>
            </div>
            {item.inbox_card && (
              <div className="mt-2 grid gap-1 text-sm">
                <p>{item.inbox_card.patient_name}
                  {' · '}{item.inbox_card.area_label}
                  {' · '}{item.inbox_card.scheduled_at
                    ? `${t('الموعد')}: ${formatDateTime(
                      item.inbox_card.scheduled_at, lang)}`
                    : `${t('الموعد')}: ${t('غير محدد')}`}</p>
                <p>{item.inbox_card.description}</p>
                <p className="font-semibold">
                  {t(item.inbox_card.patient_price_label_ar)}
                  {' · '}{t(item.inbox_card.service_type)}
                </p>
              </div>
            )}
            {(item.home_collection || item.home_service) && (
              <p className="mt-1 text-sm font-semibold" style={{ color: 'var(--brand)' }}>
                {t(item.home_collection ? 'سحب منزلي' : 'أشعة منزلية')}
                {item.collection_address ? ` — ${item.collection_address}` : ''}
              </p>
            )}
            {((isLab && item.entity_type === 'lab_request')
              || (isRadiology && item.entity_type === 'radiology_request'))
              && ['new', 'accepted'].includes(item.unified_status) && (
              <div className="mt-3 flex flex-wrap items-center gap-2">
                <input type="datetime-local" value={scheduleAt[key] || ''}
                  aria-label={t(isLab ? 'ميعاد السحب' : 'ميعاد الأشعة')}
                  onChange={(e) => setScheduleAt({ ...scheduleAt, [key]: e.target.value })}
                  className="rounded-xl px-3 py-2 text-sm" style={inputStyle} />
                <button type="button" style={ghostBtn}
                  className="rounded-xl px-3.5 py-2 text-sm font-bold"
                  onClick={async () => {
                    try {
                      await api(isLab
                        ? `/api/provider/lab/requests/${item.entity_id}/schedule`
                        : `/api/provider/radiology/requests/${item.entity_id}/schedule`, {
                        method: 'POST',
                        body: JSON.stringify({
                          scheduled_datetime: scheduleAt[key],
                          ...(isLab
                            ? { home_collection: Boolean(item.home_collection) }
                            : { home_service: Boolean(item.home_service) }),
                        }),
                      })
                      notify(isLab ? 'تم تحديد ميعاد السحب' : 'تم تحديد ميعاد الأشعة')
                      load()
                    } catch (err) { fail(err) }
                  }}>
                  {t(isLab ? 'تحديد ميعاد السحب' : 'تحديد ميعاد الأشعة')}
                </button>
              </div>
            )}
            <div className="mt-3 flex flex-wrap gap-2">
              {item.allowed_transitions.map((target) => (
                <button key={target} type="button" style={primaryBtn}
                  disabled={target === 'rejected' && !note.trim()}
                  onClick={() => transition(item, target)}
                  className="rounded-xl px-3.5 py-2 text-sm font-bold disabled:opacity-50">
                  {t((isLab && LAB_TRANSITION_LABELS[target])
                    || TRANSITION_LABELS[target] || target)}
                </button>
              ))}
              <Link to={item.detail_path} style={ghostBtn}
                className="rounded-xl px-3.5 py-2 text-sm font-bold">
                {t('فتح صفحة الطلب')}
              </Link>
              <button type="button" onClick={() => showHistory(item)} style={ghostBtn}
                className="flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-sm font-bold">
                <History className="h-4 w-4" /> {t('سجل الحالة')}
              </button>
            </div>
            {history[key] && (
              <ul className="mt-3 grid gap-1.5 text-sm">
                {history[key].length === 0 && (
                  <li style={muted}>{t('لا تغييرات مسجلة بعد')}</li>
                )}
                {history[key].map((row, index) => (
                  <li key={index} className="rounded-lg px-3 py-2"
                    style={{ background: 'var(--surface-2)' }}>
                    {t(row.status_label_ar || statusLabel(STATUS_LABELS, row.unified_status))}
                    {' · '}{row.actor_label_ar || row.changed_by_name || t('غير مسجل')}
                    {' · '}{formatDateTime(row.created_at, lang)}
                    {row.note ? ` · ${row.note}` : ''}
                  </li>
                ))}
              </ul>
            )}
          </section>
        )
      })}
    </div>
  )
}

// ── تقييمات خدمة التمريض (مرحلة 2) ───────────────────────────────────
// الاسم الأول وحرف من الأخير فقط — لا بيانات مريض حساسة. الرد أو
// الإبلاغ عن تقييم مخالف (يختفي من العام حتى مراجعة الإدارة).
function ReviewsTab({ api, notify, fail, lang }) {
  const { t } = useLanguage()
  const [data, setData] = useState(null)
  const [replies, setReplies] = useState({})
  const [reportReasons, setReportReasons] = useState({})
  const [reportingId, setReportingId] = useState(null)

  const load = useCallback(() => {
    api('/api/provider/reviews').then(setData).catch(fail)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api])
  useEffect(load, [load])

  if (!data) return <p className="text-sm" style={muted}>{t('جارٍ التحميل…')}</p>

  const sendReply = async (review) => {
    try {
      await api(`/api/provider/reviews/${review.id}/reply`, {
        method: 'POST', body: JSON.stringify({ reply: replies[review.id] }),
      })
      notify('تم نشر الرد'); load()
    } catch (err) { fail(err) }
  }

  const sendReport = async (review) => {
    try {
      await api(`/api/provider/reviews/${review.id}/report`, {
        method: 'POST',
        body: JSON.stringify({ reason: reportReasons[review.id] }),
      })
      setReportingId(null)
      notify('تم الإبلاغ — اختفى التقييم من العرض العام حتى تراجعه الإدارة')
      load()
    } catch (err) { fail(err) }
  }

  const summary = data.rating_summary
  return (
    <div className="grid min-w-0 gap-4">
      <section className="rounded-2xl p-4 shadow-sm sm:p-5" style={card}>
        <h2 className="font-black">{t('تقييمات خدمتك')}</h2>
        <p className="mt-1 text-sm" style={muted}>
          {summary.count
            ? `${t('متوسط التقييم')} ${summary.average} ${t('من 5')} · ${summary.count} ${t('تقييم')}`
            : t('لا تقييمات بعد')}
        </p>
        <p className="mt-1 text-sm" style={muted}>
          {t('يظهر اسم المريض الأول فقط حفاظًا على الخصوصية، ولا تظهر أي بيانات حساسة.')}
        </p>
      </section>

      {data.reviews.length === 0 && (
        <section className="rounded-2xl p-6 text-center shadow-sm" style={card}>
          <p className="font-bold">{t('لا تقييمات بعد')}</p>
          <p className="mt-1 text-sm" style={muted}>
            {t('بعد إتمام زيارة يستطيع المريض تقييم الخدمة، وسيظهر تقييمه هنا.')}
          </p>
        </section>
      )}

      {data.reviews.map((review) => (
        <section key={review.id} className="rounded-2xl p-4 shadow-sm sm:p-5" style={card}>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <p className="font-black">
                {review.reviewer_name}
                {review.service_name ? ` · ${review.service_name}` : ''}
              </p>
              <p className="mt-1 text-sm" style={muted}>
                {formatDate(review.created_at, lang)}
              </p>
            </div>
            <span className="flex items-center gap-1 rounded-full px-3 py-1 text-xs font-bold"
              style={{ background: 'var(--warning-surface)', color: 'var(--text)' }}>
              <Star className="h-3.5 w-3.5" /> {review.rating} / 5
            </span>
          </div>
          {review.comment && <p className="mt-2 text-sm">{review.comment}</p>}
          {review.status === 'reported' && (
            <p className="mt-2 rounded-xl px-3 py-2 text-sm font-semibold"
              style={{ background: 'var(--danger-surface)', color: 'var(--danger)' }}>
              {t('مُبلَّغ عنه وبانتظار مراجعة الإدارة — غير ظاهر للمرضى الآن.')}
            </p>
          )}
          {review.status === 'hidden' && (
            <p className="mt-2 rounded-xl px-3 py-2 text-sm font-semibold"
              style={{ background: 'var(--surface-2)', color: 'var(--text-muted)' }}>
              {t('أخفته الإدارة بعد المراجعة.')}
            </p>
          )}
          {review.reply ? (
            <p className="mt-3 rounded-xl px-3 py-2.5 text-sm"
              style={{ background: 'var(--surface-2)' }}>
              <span className="font-bold">{t('ردك')}: </span>{review.reply}
            </p>
          ) : (
            <div className="mt-3 flex flex-wrap gap-2">
              <input value={replies[review.id] || ''}
                onChange={(e) => setReplies(
                  { ...replies, [review.id]: e.target.value })}
                placeholder={t('اكتب ردًا على التقييم')}
                className="min-w-0 flex-1 rounded-xl px-3 py-2.5 text-sm"
                style={inputStyle} />
              <button type="button" onClick={() => sendReply(review)}
                style={primaryBtn}
                className="rounded-xl px-4 py-2.5 text-sm font-bold">
                {t('نشر الرد')}
              </button>
            </div>
          )}
          {review.status === 'visible' && (
            reportingId === review.id ? (
              <div className="mt-3 flex flex-wrap gap-2">
                <input value={reportReasons[review.id] || ''}
                  onChange={(e) => setReportReasons(
                    { ...reportReasons, [review.id]: e.target.value })}
                  placeholder={t('سبب الإبلاغ (مثال: ألفاظ مخالفة)')}
                  className="min-w-0 flex-1 rounded-xl px-3 py-2.5 text-sm"
                  style={inputStyle} />
                <button type="button" onClick={() => sendReport(review)}
                  className="rounded-xl px-4 py-2.5 text-sm font-bold"
                  style={{ background: 'var(--danger-surface)', color: 'var(--danger)' }}>
                  {t('تأكيد الإبلاغ')}
                </button>
                <button type="button" onClick={() => setReportingId(null)}
                  style={ghostBtn}
                  className="rounded-xl px-4 py-2.5 text-sm font-bold">
                  {t('إلغاء')}
                </button>
              </div>
            ) : (
              <button type="button" onClick={() => setReportingId(review.id)}
                className="mt-3 flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-sm font-bold"
                style={{ background: 'var(--danger-surface)', color: 'var(--danger)' }}>
                <Flag className="h-4 w-4" /> {t('إبلاغ عن تقييم مخالف')}
              </button>
            )
          )}
        </section>
      ))}
    </div>
  )
}

// ── عيادات الطبيب المتعددة (مرحلة 3) ─────────────────────────────────
// كل عيادة: موقع وتواصل وأيام وساعات وخدمات متاحة فيها. الحجز في
// عيادة خارج أيامها/ساعاتها يُرفض من الخادم.
const EMPTY_CLINIC = {
  name: '', address: '', city: '', phones: '', latitude: null,
  longitude: null, service_ids: [], is_active: true,
  working_hours: DAYS.map((_, day) => ({
    day_of_week: day, start_time: '09:00', end_time: '17:00',
    is_open: false,
  })),
}

function ClinicsTab({ api, notify, fail }) {
  const { t } = useLanguage()
  const [data, setData] = useState(null)
  const [form, setForm] = useState(EMPTY_CLINIC)
  const [editingId, setEditingId] = useState(null)
  const [location, setLocation] = useState(
    { latitude: null, longitude: null, accuracy_m: null })

  const load = useCallback(() => {
    api('/api/provider/clinics').then(setData).catch(fail)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api])
  useEffect(load, [load])

  if (!data) return <p className="text-sm" style={muted}>{t('جارٍ التحميل…')}</p>

  const reset = () => {
    setForm(EMPTY_CLINIC); setEditingId(null)
    setLocation({ latitude: null, longitude: null, accuracy_m: null })
  }
  const edit = (clinic) => {
    const byDay = {}
    ;(clinic.working_hours || []).forEach((r) => { byDay[r.day_of_week] = r })
    setEditingId(clinic.id)
    setForm({
      name: clinic.name, address: clinic.address, city: clinic.city,
      phones: (clinic.phones || []).join('، '),
      service_ids: clinic.service_ids || [],
      is_active: clinic.is_active,
      working_hours: DAYS.map((_, day) => ({
        day_of_week: day,
        start_time: byDay[day]?.start_time || '09:00',
        end_time: byDay[day]?.end_time || '17:00',
        is_open: byDay[day] ? !!byDay[day].is_open : false,
      })),
    })
    setLocation({
      latitude: clinic.latitude, longitude: clinic.longitude,
      accuracy_m: null,
    })
  }
  const save = async () => {
    const payload = {
      ...form,
      phones: form.phones.split(/[،,]/).map((p) => p.trim()).filter(Boolean),
      latitude: location.latitude, longitude: location.longitude,
    }
    try {
      if (editingId) {
        await api(`/api/provider/clinics/${editingId}`, {
          method: 'PUT', body: JSON.stringify(payload),
        })
        notify('تم حفظ العيادة')
      } else {
        await api('/api/provider/clinics', {
          method: 'POST', body: JSON.stringify(payload),
        })
        notify('تمت إضافة العيادة')
      }
      reset(); load()
    } catch (err) { fail(err) }
  }
  const remove = async (clinic) => {
    try {
      await api(`/api/provider/clinics/${clinic.id}`, { method: 'DELETE' })
      notify('تم حذف العيادة'); reset(); load()
    } catch (err) { fail(err) }
  }
  const setHour = (index, patch) => setForm({
    ...form,
    working_hours: form.working_hours.map(
      (row, i) => (i === index ? { ...row, ...patch } : row)),
  })

  return (
    <div className="grid min-w-0 gap-4">
      <section className="rounded-2xl p-4 shadow-sm sm:p-6" style={card}>
        <h2 className="font-black">
          {editingId ? t('تعديل عيادة') : t('إضافة عيادة')}
        </h2>
        <p className="mt-1 text-sm" style={muted}>
          {t('عياداتك بموقع كل عيادة وتواصلها وأيامها وساعاتها وخدماتها. الحجز خارج أيام/ساعات العيادة يُرفض من الخادم، والعيادة غير المفعّلة لا تظهر للمرضى.')}
        </p>
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <Field label="اسم العيادة">
            <input value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })}
              className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
          </Field>
          <Field label="المدينة">
            <input value={form.city}
              onChange={(e) => setForm({ ...form, city: e.target.value })}
              className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
          </Field>
          <div className="sm:col-span-2">
            <Field label="عنوان العيادة">
              <input value={form.address}
                onChange={(e) => setForm({ ...form, address: e.target.value })}
                className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
            </Field>
          </div>
          <div className="sm:col-span-2">
            <Field label="أرقام تواصل العيادة (افصل بينها بفاصلة)">
              <input value={form.phones} dir="ltr"
                onChange={(e) => setForm({ ...form, phones: e.target.value })}
                className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
            </Field>
          </div>
        </div>
        <div className="mt-4">
          <FacilityLocationField value={location} onChange={setLocation} />
        </div>
        <p className="mt-4 text-sm font-semibold">{t('أيام وساعات هذه العيادة')}</p>
        <div className="mt-2 grid gap-2">
          {form.working_hours.map((row, i) => (
            <div key={row.day_of_week}
              className="flex flex-wrap items-center gap-3 rounded-xl px-3 py-2.5"
              style={{ background: 'var(--surface-2)' }}>
              <label className="flex w-28 items-center gap-2 text-sm font-bold">
                <input type="checkbox" checked={row.is_open}
                  onChange={(e) => setHour(i, { is_open: e.target.checked })} />
                {t(DAYS[row.day_of_week])}
              </label>
              <input type="time" value={row.start_time} disabled={!row.is_open}
                aria-label={t('وقت الفتح')}
                onChange={(e) => setHour(i, { start_time: e.target.value })}
                className="rounded-lg px-2 py-1.5 text-sm disabled:opacity-40"
                style={inputStyle} />
              <span className="text-sm" style={muted}>{t('إلى')}</span>
              <input type="time" value={row.end_time} disabled={!row.is_open}
                aria-label={t('وقت الإغلاق')}
                onChange={(e) => setHour(i, { end_time: e.target.value })}
                className="rounded-lg px-2 py-1.5 text-sm disabled:opacity-40"
                style={inputStyle} />
            </div>
          ))}
        </div>
        <p className="mt-4 text-sm font-semibold">
          {t('الخدمات المتاحة في هذه العيادة')}
        </p>
        {data.services.length === 0 ? (
          <p className="mt-1 text-sm" style={muted}>
            {t('لا خدمات بعد — أضف خدماتك من تبويب «خدماتي وأسعارها» أولًا.')}
          </p>
        ) : (
          <div className="mt-2 flex flex-wrap gap-2">
            {data.services.map((service) => {
              const active = form.service_ids.includes(service.id)
              return (
                <button key={service.id} type="button" aria-pressed={active}
                  onClick={() => setForm({
                    ...form,
                    service_ids: active
                      ? form.service_ids.filter((id) => id !== service.id)
                      : [...form.service_ids, service.id],
                  })}
                  className="rounded-full px-3 py-1.5 text-sm font-semibold"
                  style={active ? primaryBtn : ghostBtn}>
                  {service.name}
                  {service.is_active ? '' : ` (${t('غير مفعّلة')})`}
                </button>
              )
            })}
          </div>
        )}
        <label className="mt-4 flex items-center gap-2 text-sm font-semibold">
          <input type="checkbox" checked={form.is_active}
            onChange={(e) => setForm({ ...form, is_active: e.target.checked })} />
          {t('عيادة مفعّلة وتظهر للمرضى')}
        </label>
        <div className="mt-4 flex flex-wrap gap-2">
          <button type="button" onClick={save} style={primaryBtn}
            className="flex items-center gap-2 rounded-xl px-5 py-2.5 text-sm font-bold">
            {editingId ? <Save className="h-4 w-4" /> : <Plus className="h-4 w-4" />}
            {editingId ? t('حفظ العيادة') : t('إضافة العيادة')}
          </button>
          {editingId && (
            <button type="button" onClick={reset} style={ghostBtn}
              className="rounded-xl px-4 py-2.5 text-sm font-bold">
              {t('إلغاء التعديل')}
            </button>
          )}
        </div>
      </section>

      {data.clinics.length === 0 && (
        <section className="rounded-2xl p-6 text-center shadow-sm" style={card}>
          <p className="font-bold">{t('لا عيادات بعد')}</p>
          <p className="mt-1 text-sm" style={muted}>
            {t('أضف أول عيادة من النموذج بالأعلى بموقعها وساعاتها.')}
          </p>
        </section>
      )}
      {data.clinics.map((clinic) => (
        <section key={clinic.id} className="rounded-2xl p-4 shadow-sm sm:p-5" style={card}>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <p className="font-black">{clinic.name}</p>
              <p className="mt-1 text-sm" style={muted}>
                {[clinic.address, clinic.city].filter(Boolean).join(' — ')}
                {clinic.phones?.length
                  ? ` · ${clinic.phones.join('، ')}` : ''}
              </p>
              <p className="mt-1 text-sm" style={muted}>
                {(clinic.working_hours || []).filter((r) => r.is_open)
                  .map((r) => `${t(DAYS[r.day_of_week])} ${r.start_time}–${r.end_time}`)
                  .join(' · ') || t('لا أيام عمل محددة لهذه العيادة بعد')}
              </p>
              {clinic.service_ids?.length > 0 && (
                <p className="mt-1 text-sm" style={muted}>
                  {t('خدماتها')}: {data.services
                    .filter((s) => clinic.service_ids.includes(s.id))
                    .map((s) => s.name).join('، ')}
                </p>
              )}
            </div>
            <span className="rounded-full px-3 py-1 text-xs font-bold"
              style={clinic.is_active
                ? { background: 'var(--success-surface)', color: 'var(--success)' }
                : { background: 'var(--surface-2)', color: 'var(--text-muted)' }}>
              {clinic.is_active ? t('مفعّلة للمرضى') : t('غير مفعّلة')}
            </span>
          </div>
          <div className="mt-3 flex flex-wrap gap-2">
            <button type="button" onClick={() => edit(clinic)} style={ghostBtn}
              className="rounded-xl px-3.5 py-2 text-sm font-bold">{t('تعديل')}</button>
            <button type="button" onClick={() => remove(clinic)}
              className="flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-sm font-bold"
              style={{ background: 'var(--danger-surface)', color: 'var(--danger)' }}>
              <Trash2 className="h-4 w-4" /> {t('حذف')}
            </button>
          </div>
        </section>
      ))}
    </div>
  )
}

// ── جدول مواعيد الطبيب (مرحلة 3) ─────────────────────────────────────
// القادمة من صندوق الطلبات الموحّد مجمعة بالتاريخ الميلادي.
function ScheduleTab({ api, fail, lang }) {
  const { t } = useLanguage()
  const [data, setData] = useState(null)
  useEffect(() => {
    api('/api/provider/inbox').then(setData).catch(fail)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api])
  if (!data) return <p className="text-sm" style={muted}>{t('جارٍ التحميل…')}</p>

  const now = new Date()
  const upcoming = data.items
    .filter((item) => item.scheduled_at
      && ['new', 'under_review', 'accepted'].includes(item.unified_status)
      && new Date(item.scheduled_at) >= new Date(now.toDateString()))
    .sort((a, b) => a.scheduled_at.localeCompare(b.scheduled_at))
  const byDate = {}
  upcoming.forEach((item) => {
    const key = item.scheduled_at.slice(0, 10)
    byDate[key] = [...(byDate[key] || []), item]
  })

  return (
    <div className="grid min-w-0 gap-4">
      <section className="rounded-2xl p-4 shadow-sm sm:p-5" style={card}>
        <h2 className="font-black">{t('جدول مواعيدك القادمة')}</h2>
        <p className="mt-1 text-sm" style={muted}>
          {t('كشوفات العيادة واستشارات الفيديو والزيارات المنزلية القادمة. القبول والرفض والإتمام من صندوق الطلبات، وجلسة الفيديو تفتح قبل موعدها بـ15 دقيقة من صفحة الاستشارة.')}
        </p>
      </section>
      {upcoming.length === 0 && (
        <section className="rounded-2xl p-6 text-center shadow-sm" style={card}>
          <p className="font-bold">{t('لا مواعيد قادمة')}</p>
        </section>
      )}
      {Object.entries(byDate).map(([dateKey, items]) => (
        <section key={dateKey} className="rounded-2xl p-4 shadow-sm sm:p-5" style={card}>
          <h3 className="font-black">{formatDate(dateKey, lang)}</h3>
          <ul className="mt-3 grid gap-2">
            {items.map((item) => (
              <li key={`${item.entity_type}-${item.entity_id}`}
                className="flex flex-wrap items-center justify-between gap-2 rounded-xl px-3 py-2.5 text-sm"
                style={{ background: 'var(--surface-2)' }}>
                <span className="min-w-0">
                  <span className="font-bold">{item.title}</span>
                  {item.patient_name ? ` · ${item.patient_name}` : ''}
                  {' · '}{formatDateTime(item.scheduled_at, lang)}
                </span>
                <span className="flex items-center gap-2">
                  <span className="rounded-full px-2.5 py-1 text-xs font-bold"
                    style={{ background: 'var(--info-surface)', color: 'var(--info)' }}>
                    {t(item.status_label_ar || statusLabel(STATUS_LABELS, item.unified_status))}
                  </span>
                  <Link to={item.detail_path} style={ghostBtn}
                    className="rounded-lg px-2.5 py-1.5 text-xs font-bold">
                    {t('فتح')}
                  </Link>
                </span>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  )
}

// ── مرضى الطبيب المرتبطون به (مرحلة 3) ───────────────────────────────
// عبر موعد أو علاقة علاجية مصرحة فقط — لا تصفح لكل المرضى.
function PatientsTab({ api, fail, lang }) {
  const { t } = useLanguage()
  const [patients, setPatients] = useState(null)
  useEffect(() => {
    api('/api/doctors/me/patients')
      .then((data) => setPatients(data.patients || [])).catch(fail)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api])
  if (!patients) return <p className="text-sm" style={muted}>{t('جارٍ التحميل…')}</p>

  return (
    <div className="grid min-w-0 gap-4">
      <section className="rounded-2xl p-4 shadow-sm sm:p-5" style={card}>
        <h2 className="font-black">{t('مرضاي المرتبطون بي')}</h2>
        <p className="mt-1 text-sm" style={muted}>
          {t('يظهر هنا فقط من لديهم موعد معك أو استشارة مقبولة/مكتملة معك — لا بحث ولا تصفح لكل مرضى المنصة، ولا بيانات حساسة كالرقم القومي أو العنوان.')}
        </p>
        <Link to="/doctor/patients" style={primaryBtn}
          className="mt-3 inline-flex items-center gap-2 rounded-xl px-4 py-2.5 text-sm font-bold">
          <Users className="h-4 w-4" /> {t('فتح إدارة المرضى والملفات المصرح بها')}
        </Link>
      </section>
      {patients.length === 0 && (
        <section className="rounded-2xl p-6 text-center shadow-sm" style={card}>
          <p className="font-bold">{t('لا مرضى مرتبطون بك بعد')}</p>
          <p className="mt-1 text-sm" style={muted}>
            {t('سيظهر المريض هنا بعد أول موعد أو استشارة مقبولة معك.')}
          </p>
        </section>
      )}
      {patients.map((patient) => (
        <section key={patient.id} className="rounded-2xl p-4 shadow-sm sm:p-5" style={card}>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <p className="font-black">{patient.full_name}</p>
              <p className="mt-1 text-sm" style={muted}>
                {patient.medical_number}
                {patient.age_years != null
                  ? ` · ${patient.age_years} ${t('سنة')}` : ''}
                {patient.phone ? ` · ${patient.phone}` : ''}
                {patient.relation?.includes('consultation')
                  ? ` · ${t('استشارة فيديو')}` : ''}
                {patient.relation?.includes('appointment')
                  ? ` · ${t('موعد عيادة/زيارة')}` : ''}
              </p>
              <p className="mt-1 text-sm" style={muted}>
                {patient.next_appointment_date
                  ? `${t('الموعد القادم')}: ${formatDateTime(patient.next_appointment_date, lang)}`
                  : patient.last_exam_date
                    ? `${t('آخر موعد معك')}: ${formatDate(patient.last_exam_date, lang)}`
                    : ''}
              </p>
            </div>
            <Link to="/doctor/patients" style={ghostBtn}
              className="rounded-xl px-3.5 py-2 text-sm font-bold">
              {t('الملف المصرح به')}
            </Link>
          </div>
        </section>
      ))}
    </div>
  )
}

// ── مرحلة 4: المستشفى ───────────────────────────────────────────────
const HOSPITAL_REQUEST_TYPES = [
  ['ambulance', 'إسعاف'], ['emergency', 'طوارئ'], ['lab', 'تحاليل'],
  ['radiology', 'أشعة'], ['pharmacy', 'صيدلية / صرف'],
]
const HOSPITAL_PERMISSIONS = [
  ['manager', 'مدير — التحكم الرئيسي'],
  ['reception', 'ريسبشن — جميع الطلبات'],
  ['lab', 'معمل'], ['pharmacy', 'صيدلية'], ['radiology', 'أشعة'],
]
const PRIORITY_LABELS = {
  critical: 'حرجة', urgent: 'عاجلة', routine: 'عادية',
}

function HospitalRequestsTab({ api, notify, fail, lang }) {
  const { t } = useLanguage()
  const [data, setData] = useState(null)
  const [typeFilter, setTypeFilter] = useState('')
  const [deptFilter, setDeptFilter] = useState('')
  const [departments, setDepartments] = useState([])
  const [deptForm, setDeptForm] = useState({ department_type: 'lab', name: '' })
  const [itemForm, setItemForm] = useState({ department_id: '', catalog_item_id: '', price_egp: '' })
  const [notes, setNotes] = useState({})
  const load = useCallback(() => {
    const qs = new URLSearchParams()
    if (typeFilter) qs.set('type', typeFilter)
    if (deptFilter) qs.set('department_id', deptFilter)
    api(`/api/provider/hospital/requests${qs.toString() ? `?${qs}` : ''}`)
      .then(setData).catch(fail)
    api('/api/provider/hospital/departments')
      .then((d) => setDepartments(d.departments || [])).catch(() => {})
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api, typeFilter, deptFilter])
  useEffect(load, [load])

  const act = async (row, action) => {
    try {
      await api(`/api/provider/hospital/requests/${row.id}/transition`, {
        method: 'POST',
        body: JSON.stringify({ action, note: notes[row.id] || '' }),
      })
      notify('تم تحديث الطلب'); load()
    } catch (err) { fail(err) }
  }
  if (!data) return <p className="text-sm" style={muted}>{t('جارٍ التحميل…')}</p>
  const actionsFor = (status) => ({
    new: [['under_review', 'بدء المراجعة'], ['accepted', 'قبول'],
      ['escalated', 'تصعيد'], ['rejected', 'رفض بسبب']],
    escalated: [['accepted', 'قبول'], ['rejected', 'رفض بسبب']],
    under_review: [['accepted', 'قبول'], ['escalated', 'تصعيد'],
      ['rejected', 'رفض بسبب']],
    accepted: [['completed', 'إتمام'], ['escalated', 'تصعيد']],
  }[status] || [])
  return (
    <div className="grid min-w-0 gap-4">
      <section className="rounded-2xl p-4 shadow-sm sm:p-5" style={card}>
        <h2 className="font-black">{t('استقبال الطلبات')}</h2>
        <p className="mt-1 text-sm" style={muted}>
          {t('طلبات منفصلة حسب القسم وبحد أدنى من البيانات. طلب الإسعاف/الطوارئ هنا ليس بديلًا عن الطوارئ الرسمية 123.')}
        </p>
        <div className="mt-3 flex flex-wrap gap-2">
          <button type="button" onClick={() => setTypeFilter('')}
            className="rounded-full px-3 py-1.5 text-sm font-bold"
            style={!typeFilter ? primaryBtn : ghostBtn}>{t('الكل')}</button>
          {HOSPITAL_REQUEST_TYPES.map(([key, label]) => (
            <button key={key} type="button" onClick={() => setTypeFilter(key)}
              className="rounded-full px-3 py-1.5 text-sm font-bold"
              style={typeFilter === key ? primaryBtn : ghostBtn}>
              {t(label)} ({data.counts?.[key] || 0})
            </button>
          ))}
        </div>
      </section>
      <section className="rounded-2xl p-4 shadow-sm sm:p-5" style={card}>
        <h3 className="font-black">{t('أقسام المستشفى')}</h3>
        <p className="mt-1 text-sm" style={muted}>{t('كل قسم له قائمته وصندوقه واستقباله المستقل، والطلب يصل لقسمه فقط.')}</p>
        <div className="mt-3 flex flex-wrap gap-2">
          <button type="button" onClick={() => setDeptFilter('')} className="rounded-full px-3 py-1.5 text-sm font-bold" style={!deptFilter ? primaryBtn : ghostBtn}>{t('كل الأقسام')}</button>
          <button type="button" onClick={() => setDeptFilter('unclassified')} className="rounded-full px-3 py-1.5 text-sm font-bold" style={deptFilter === 'unclassified' ? primaryBtn : ghostBtn}>{t('غير مصنف')}</button>
          {departments.map((d) => (
            <span key={d.id} className="inline-flex items-center gap-1">
              <button type="button" onClick={() => setDeptFilter(String(d.id))} className="rounded-full px-3 py-1.5 text-sm font-bold" style={deptFilter === String(d.id) ? primaryBtn : ghostBtn}>
                {d.name} · {t(d.accepting_orders ? 'يستقبل' : 'موقوف الاستقبال')} ({d.items?.length || 0})
              </button>
              <button type="button" aria-label={t('تبديل استقبال القسم')} onClick={async () => { try { await api(`/api/provider/hospital/departments/${d.id}`, { method: 'PUT', body: JSON.stringify({ accepting_orders: !d.accepting_orders }) }); notify('تم حفظ القسم'); load() } catch (err) { fail(err) } }} className="rounded-full px-2 py-1.5 text-xs font-bold" style={ghostBtn}>{t(d.accepting_orders ? 'إيقاف' : 'تشغيل')}</button>
            </span>
          ))}
        </div>
        <div className="mt-3 grid gap-2 sm:grid-cols-3">
          <select value={deptForm.department_type} onChange={(e) => setDeptForm({ ...deptForm, department_type: e.target.value })} className="rounded-xl px-3 py-2.5 text-sm" style={inputStyle}>
            <option value="lab">{t('معمل')}</option><option value="radiology">{t('أشعة')}</option><option value="pharmacy">{t('صيدلية')}</option><option value="other">{t('قسم آخر')}</option>
          </select>
          <input value={deptForm.name} onChange={(e) => setDeptForm({ ...deptForm, name: e.target.value })} placeholder={t('اسم القسم')} className="rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
          <button type="button" onClick={async () => { try { await api('/api/provider/hospital/departments', { method: 'POST', body: JSON.stringify(deptForm) }); setDeptForm({ ...deptForm, name: '' }); notify('تم إنشاء القسم'); load() } catch (err) { fail(err) } }} className="rounded-xl px-3.5 py-2 text-sm font-bold" style={primaryBtn}>{t('إضافة قسم')}</button>
        </div>
        <div className="mt-2 grid gap-2 sm:grid-cols-4">
          <select value={itemForm.department_id} onChange={(e) => setItemForm({ ...itemForm, department_id: e.target.value })} className="rounded-xl px-3 py-2.5 text-sm" style={inputStyle}>
            <option value="">{t('اختر القسم')}</option>
            {departments.filter((d) => d.department_type !== 'other').map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </select>
          <input value={itemForm.catalog_item_id} onChange={(e) => setItemForm({ ...itemForm, catalog_item_id: e.target.value })} placeholder={t('رقم العنصر في القاموس')} inputMode="numeric" className="rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
          <input value={itemForm.price_egp} onChange={(e) => setItemForm({ ...itemForm, price_egp: e.target.value })} placeholder={t('سعر القسم (اختياري)')} inputMode="decimal" className="rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
          <button type="button" onClick={async () => { try { await api(`/api/provider/hospital/departments/${itemForm.department_id}/items`, { method: 'POST', body: JSON.stringify({ catalog_item_id: Number(itemForm.catalog_item_id), price_egp: itemForm.price_egp }) }); notify('تم حفظ عنصر القسم'); load() } catch (err) { fail(err) } }} className="rounded-xl px-3.5 py-2 text-sm font-bold" style={ghostBtn}>{t('إضافة عنصر للقسم')}</button>
        </div>
        {departments.map((d) => d.items?.length > 0 && (
          <p key={`items-${d.id}`} className="mt-2 text-sm" style={muted}>{d.name}: {d.items.map((i) => `${i.name_snapshot} (${i.price_label})`).join('، ')}</p>
        ))}
      </section>
      {data.requests.length === 0 && (
        <section className="rounded-2xl p-6 text-center shadow-sm" style={card}>
          <p className="font-bold">{t('لا طلبات في هذا القسم بعد')}</p>
        </section>
      )}
      {data.requests.map((row) => (
        <section key={row.id} className="rounded-2xl p-4 shadow-sm sm:p-5" style={card}>
          <div className="flex flex-wrap items-start justify-between gap-2">
            <p className="font-black">
              {t(HOSPITAL_REQUEST_TYPES.find(([k]) => k === row.request_type)?.[1] || row.request_type)}
              {' '}#{row.id} — {row.patient_name}
            </p>
            <span className="rounded-full px-3 py-1 text-xs font-bold" style={ghostBtn}>
              {t(row.status_label_ar || statusLabel(STATUS_LABELS, row.unified_status))}
              {row.escalation_level ? ` · ${t('تصعيد')} ${row.escalation_level}` : ''}
            </span>
          </div>
          <p className="mt-1 text-sm" style={muted}>
            {t('الأولوية')}: {t(PRIORITY_LABELS[row.priority] || row.priority)}
            {' · '}<span dir="ltr">{row.contact_phone}</span>
            {' · '}{formatDateTime(row.created_at, lang)}
          </p>
          <p className="mt-1 text-sm" style={muted}>{t('القسم')}: {departments.find((d) => d.id === row.department_id)?.name || t(row.department_label_ar || 'غير مصنف')}</p>
          {row.items_snapshot?.length > 0 && <p className="mt-1 text-sm">{row.items_snapshot.map((i) => `${i.name_snapshot} × ${i.quantity} (${i.price_label})`).join('، ')}</p>}
          {row.description && <p className="mt-1 text-sm">{row.description}</p>}
          {row.location_note && (
            <p className="mt-1 text-sm" style={muted}>{t('المكان')}: {row.location_note}</p>
          )}
          {row.rejection_reason && (
            <p className="mt-1 text-sm" style={{ color: 'var(--danger)' }}>
              {t('سبب الرفض')}: {row.rejection_reason}
            </p>
          )}
          {actionsFor(row.status).length > 0 && (
            <>
              <input value={notes[row.id] || ''}
                onChange={(e) => setNotes({ ...notes, [row.id]: e.target.value })}
                placeholder={t('سبب الرفض / ملحوظة (سبب الرفض مطلوب عند الرفض)')}
                className="mt-3 w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
              <div className="mt-2 flex flex-wrap gap-2">
                {actionsFor(row.status).map(([action, label]) => (
                  <button key={action} type="button" onClick={() => act(row, action)}
                    className="rounded-xl px-3.5 py-2 text-sm font-bold"
                    style={action === 'accepted' ? primaryBtn : ghostBtn}>
                    {t(label)}
                  </button>
                ))}
              </div>
            </>
          )}
        </section>
      ))}
    </div>
  )
}

function HospitalStaffTab({ api, notify, fail }) {
  const { t } = useLanguage()
  const [staff, setStaff] = useState(null)
  const [form, setForm] = useState({
    email: '', display_name: '', permission: 'reception', temp_password: '',
  })
  const [tempPassword, setTempPassword] = useState('')
  const [audit, setAudit] = useState([])
  const load = useCallback(() => {
    api('/api/provider/hospital/staff').then((d) => setStaff(d.staff)).catch(fail)
    api('/api/provider/hospital/audit').then((d) => setAudit(d.audit)).catch(() => {})
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api])
  useEffect(load, [load])

  const add = async () => {
    try {
      const data = await api('/api/provider/hospital/staff', {
        method: 'POST', body: JSON.stringify(form),
      })
      setTempPassword(data.temp_password || '')
      notify('تمت إضافة المستخدم — سيُجبر على تغيير كلمة السر أول دخول')
      setForm({ email: '', display_name: '', permission: 'reception', temp_password: '' })
      load()
    } catch (err) { fail(err) }
  }
  const update = async (row, payload) => {
    try {
      const data = await api(`/api/provider/hospital/staff/${row.id}`, {
        method: 'PUT', body: JSON.stringify(payload),
      })
      if (data.temp_password) setTempPassword(data.temp_password)
      notify('تم حفظ المستخدم'); load()
    } catch (err) { fail(err) }
  }
  const disable = async (row) => {
    try {
      await api(`/api/provider/hospital/staff/${row.id}`, { method: 'DELETE' })
      notify('تم تعطيل المستخدم'); load()
    } catch (err) { fail(err) }
  }
  if (!staff) return <p className="text-sm" style={muted}>{t('جارٍ التحميل…')}</p>
  return (
    <div className="grid min-w-0 gap-4">
      <section className="rounded-2xl p-4 shadow-sm sm:p-6" style={card}>
        <h2 className="font-black">{t('مستخدمو المستشفى وصلاحياتهم')}</h2>
        <p className="mt-1 text-sm" style={muted}>
          {t('كل مستخدم يدخل بحسابه وكلمة سر مؤقتة ويُجبر على تغييرها أول دخول، ولا يرى إلا قسمه: المدير للتحكم الرئيسي، والريسبشن لجميع الطلبات، وكل قسم لطلباته فقط.')}
        </p>
        {tempPassword && (
          <p role="status" className="mt-3 rounded-xl px-4 py-2.5 text-sm font-bold"
            style={{ background: 'var(--success-surface)', color: 'var(--success)' }}>
            {t('كلمة السر المؤقتة (تظهر مرة واحدة — سلّمها للمستخدم):')}{' '}
            <span dir="ltr">{tempPassword}</span>
          </p>
        )}
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <Field label="اسم المستخدم">
            <input value={form.display_name}
              onChange={(e) => setForm({ ...form, display_name: e.target.value })}
              className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
          </Field>
          <Field label="البريد الإلكتروني للدخول">
            <input value={form.email} type="email" dir="ltr"
              onChange={(e) => setForm({ ...form, email: e.target.value })}
              className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
          </Field>
          <Field label="الصلاحية">
            <select value={form.permission}
              onChange={(e) => setForm({ ...form, permission: e.target.value })}
              className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle}>
              {HOSPITAL_PERMISSIONS.map(([key, label]) => (
                <option key={key} value={key}>{t(label)}</option>
              ))}
            </select>
          </Field>
          <Field label="كلمة سر مؤقتة (اختياري — تُولَّد إن تُركت فارغة)">
            <input value={form.temp_password} dir="ltr"
              onChange={(e) => setForm({ ...form, temp_password: e.target.value })}
              className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
          </Field>
        </div>
        <button type="button" onClick={add}
          className="mt-4 flex items-center gap-2 rounded-xl px-5 py-2.5 text-sm font-bold"
          style={primaryBtn}>
          <Plus className="h-4 w-4" /> {t('إضافة مستخدم')}
        </button>
      </section>
      {staff.map((row) => (
        <section key={row.id} className="rounded-2xl p-4 shadow-sm sm:p-5" style={card}>
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="min-w-0">
              <p className="font-black">{row.display_name || row.username}</p>
              <p className="text-sm" style={muted}>
                <span dir="ltr">{row.email}</span>
                {row.must_change_password ? ` · ${t('بانتظار تغيير كلمة السر الأولى')}` : ''}
              </p>
            </div>
            <span className="rounded-full px-3 py-1 text-xs font-bold"
              style={row.is_active
                ? { background: 'var(--success-surface)', color: 'var(--success)' }
                : { background: 'var(--surface-2)', color: 'var(--text-muted)' }}>
              {row.is_active ? t('مفعّل') : t('معطّل')}
            </span>
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <select value={row.permission} aria-label={t('الصلاحية')}
              onChange={(e) => update(row, { permission: e.target.value })}
              className="rounded-xl px-3 py-2 text-sm" style={inputStyle}>
              {HOSPITAL_PERMISSIONS.map(([key, label]) => (
                <option key={key} value={key}>{t(label)}</option>
              ))}
            </select>
            <button type="button" style={ghostBtn}
              onClick={() => update(row, { reset_password: true })}
              className="rounded-xl px-3.5 py-2 text-sm font-bold">
              {t('كلمة سر مؤقتة جديدة')}
            </button>
            {row.is_active ? (
              <button type="button" onClick={() => disable(row)}
                className="rounded-xl px-3.5 py-2 text-sm font-bold"
                style={{ background: 'var(--danger-surface)', color: 'var(--danger)' }}>
                {t('تعطيل')}
              </button>
            ) : (
              <button type="button" style={ghostBtn}
                onClick={() => update(row, { is_active: true })}
                className="rounded-xl px-3.5 py-2 text-sm font-bold">{t('تفعيل')}</button>
            )}
          </div>
        </section>
      ))}
      {audit.length > 0 && (
        <section className="rounded-2xl p-4 shadow-sm sm:p-5" style={card}>
          <h3 className="flex items-center gap-2 font-black">
            <History className="h-4 w-4" /> {t('سجل التدقيق')}
          </h3>
          <ul className="mt-2 grid gap-1.5 text-sm" style={muted}>
            {audit.slice(0, 30).map((row) => (
              <li key={row.id} className="min-w-0 break-words">
                {formatDateTime(row.created_at)} — {row.actor_name} — {row.action}
                {row.detail ? ` — ${row.detail}` : ''}
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}

function HospitalSettingsTab({ api, notify, fail }) {
  const { t } = useLanguage()
  const [form, setForm] = useState(null)
  useEffect(() => {
    api('/api/provider/hospital/settings')
      .then((d) => setForm(d.settings)).catch(fail)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api])
  if (!form) return <p className="text-sm" style={muted}>{t('جارٍ التحميل…')}</p>
  const save = async () => {
    try {
      const data = await api('/api/provider/hospital/settings', {
        method: 'PUT', body: JSON.stringify(form),
      })
      setForm(data.settings); notify('تم حفظ إعدادات المستشفى')
    } catch (err) { fail(err) }
  }
  const toggleLevel = (level) => setForm({
    ...form,
    priority_levels: form.priority_levels.includes(level)
      ? form.priority_levels.filter((l) => l !== level)
      : [...form.priority_levels, level],
  })
  return (
    <section className="rounded-2xl p-4 shadow-sm sm:p-6" style={card}>
      <h2 className="font-black">{t('إعدادات الإسعاف والطوارئ')}</h2>
      <p className="mt-1 text-sm" style={muted}>
        {t('اضبط مستويات الأولوية ومسار الإشعار قبل تفعيل الاستقبال. هذا الاستقبال داخل المنصة وليس بديلًا عن الطوارئ الرسمية 123.')}
      </p>
      <p className="mt-4 text-sm font-semibold">{t('مستويات الأولوية المستقبَلة')}</p>
      <div className="mt-2 flex flex-wrap gap-2">
        {Object.entries(PRIORITY_LABELS).map(([key, label]) => {
          const active = form.priority_levels.includes(key)
          return (
            <button key={key} type="button" aria-pressed={active}
              onClick={() => toggleLevel(key)}
              className="rounded-full px-3 py-1.5 text-sm font-semibold"
              style={active ? primaryBtn : ghostBtn}>{t(label)}</button>
          )
        })}
      </div>
      <div className="mt-4 grid gap-4 sm:grid-cols-2">
        <Field label="مسار الإشعار عند وصول طلب">
          <select value={form.notification_path}
            onChange={(e) => setForm({ ...form, notification_path: e.target.value })}
            className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle}>
            <option value="">{t('اختر مسار الإشعار')}</option>
            <option value="reception">{t('الريسبشن')}</option>
            <option value="manager">{t('المدير')}</option>
            <option value="both">{t('الريسبشن والمدير')}</option>
          </select>
        </Field>
        <Field label="التصعيد بعد (دقيقة بلا قبول)">
          <input type="number" min="1" value={form.escalation_minutes ?? ''}
            onChange={(e) => setForm({ ...form, escalation_minutes: e.target.value })}
            className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
        </Field>
        <div className="sm:col-span-2">
          <Field label="ملحوظة مسار الإشعار الداخلية">
            <input value={form.notification_note}
              onChange={(e) => setForm({ ...form, notification_note: e.target.value })}
              className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
          </Field>
        </div>
      </div>
      <label className="mt-4 flex items-center gap-2 text-sm font-semibold">
        <input type="checkbox" checked={form.ambulance_enabled}
          onChange={(e) => setForm({ ...form, ambulance_enabled: e.target.checked })} />
        {t('تفعيل استقبال طلبات الإسعاف')}
      </label>
      <label className="mt-2 flex items-center gap-2 text-sm font-semibold">
        <input type="checkbox" checked={form.emergency_enabled}
          onChange={(e) => setForm({ ...form, emergency_enabled: e.target.checked })} />
        {t('تفعيل استقبال طلبات الطوارئ')}
      </label>
      <button type="button" onClick={save}
        className="mt-5 flex items-center gap-2 rounded-xl px-5 py-2.5 text-sm font-bold"
        style={primaryBtn}>
        <Save className="h-4 w-4" /> {t('حفظ الإعدادات')}
      </button>
    </section>
  )
}

// ── مرحلة 8: المخزون والفصائل ───────────────────────────────────────
const BLOOD_TYPES = ['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-']
const BLOOD_COMPONENTS = [
  ['whole_blood', 'دم كامل'], ['red_cells', 'كريات دم حمراء'],
  ['plasma', 'بلازما'], ['platelets', 'صفائح دموية'],
  ['cryoprecipitate', 'كرايوبريسيبيتيت'], ['other', 'مكون آخر'],
]
const BLOOD_UNIT_STATUSES = {
  available: 'متاح', reserved: 'محجوز', dispensed: 'مصروف',
  rejected: 'مرفوض', expired: 'منتهي', under_testing: 'تحت الفحص',
}

function BloodInventoryTab({ api, notify, fail, lang }) {
  const { t } = useLanguage()
  const [data, setData] = useState(null)
  const [statusFilter, setStatusFilter] = useState('')
  const [form, setForm] = useState({
    bag_number: '', blood_type: 'O+', component: 'whole_blood',
    donation_date: '', expiry_date: '', storage_location: '',
    status: 'under_testing',
  })
  const load = useCallback(() => {
    api('/api/provider/blood/units').then(setData).catch(fail)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api])
  useEffect(load, [load])
  if (!data) return <p className="text-sm" style={muted}>{t('جارٍ التحميل…')}</p>

  const add = async () => {
    try {
      await api('/api/provider/blood/units', {
        method: 'POST', body: JSON.stringify(form),
      })
      notify('تمت إضافة الوحدة')
      setForm({ ...form, bag_number: '' }); load()
    } catch (err) { fail(err) }
  }
  const act = async (unit, payload) => {
    try {
      await api(`/api/provider/blood/units/${unit.id}`, {
        method: 'PUT', body: JSON.stringify(payload),
      })
      notify('تم تحديث الوحدة'); load()
    } catch (err) { fail(err) }
  }
  const units = data.units.filter(
    (u) => !statusFilter || u.status === statusFilter)
  return (
    <div className="grid min-w-0 gap-4">
      {(data.alerts.expiring_soon.length > 0
        || data.alerts.low_stock.length > 0) && (
        <section className="rounded-2xl p-4 shadow-sm" style={card}>
          <h3 className="font-black" style={{ color: 'var(--danger)' }}>
            {t('تنبيهات المخزون')}
          </h3>
          {data.alerts.expiring_soon.map((u) => (
            <p key={u.id} className="mt-1 text-sm">
              {t('قرب انتهاء')}: {u.bag_number} — {u.blood_type} —{' '}
              {formatDate(u.expiry_date, lang)}
            </p>
          ))}
          {data.alerts.low_stock.map((row, i) => (
            <p key={i} className="mt-1 text-sm">
              {t('انخفاض مخزون')}: {row.blood_type} —{' '}
              {t(BLOOD_COMPONENTS.find(([k]) => k === row.component)?.[1] || row.component)}
              {' '}({row.available})
            </p>
          ))}
        </section>
      )}
      <section className="rounded-2xl p-4 shadow-sm sm:p-6" style={card}>
        <h2 className="font-black">{t('إضافة وحدة دم')}</h2>
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <Field label="رقم الكيس (فريد)">
            <input value={form.bag_number} dir="ltr"
              onChange={(e) => setForm({ ...form, bag_number: e.target.value })}
              className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
          </Field>
          <Field label="الفصيلة">
            <select value={form.blood_type}
              onChange={(e) => setForm({ ...form, blood_type: e.target.value })}
              className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle}>
              {BLOOD_TYPES.map((type) => (
                <option key={type} value={type}>{type}</option>
              ))}
            </select>
          </Field>
          <Field label="المكون">
            <select value={form.component}
              onChange={(e) => setForm({ ...form, component: e.target.value })}
              className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle}>
              {BLOOD_COMPONENTS.map(([key, label]) => (
                <option key={key} value={key}>{t(label)}</option>
              ))}
            </select>
          </Field>
          <Field label="مكان التخزين">
            <input value={form.storage_location}
              onChange={(e) => setForm({ ...form, storage_location: e.target.value })}
              className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
          </Field>
          <Field label="تاريخ التبرع">
            <input type="date" value={form.donation_date}
              onChange={(e) => setForm({ ...form, donation_date: e.target.value })}
              className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
          </Field>
          <Field label="تاريخ انتهاء الصلاحية">
            <input type="date" value={form.expiry_date}
              onChange={(e) => setForm({ ...form, expiry_date: e.target.value })}
              className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
          </Field>
          <Field label="الحالة عند الإضافة">
            <select value={form.status}
              onChange={(e) => setForm({ ...form, status: e.target.value })}
              className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle}>
              <option value="under_testing">{t('تحت الفحص')}</option>
              <option value="available">{t('متاح')}</option>
            </select>
          </Field>
        </div>
        <button type="button" onClick={add}
          className="mt-4 flex items-center gap-2 rounded-xl px-5 py-2.5 text-sm font-bold"
          style={primaryBtn}>
          <Plus className="h-4 w-4" /> {t('إضافة الوحدة')}
        </button>
      </section>
      <div className="flex flex-wrap gap-2">
        <button type="button" onClick={() => setStatusFilter('')}
          className="rounded-full px-3 py-1.5 text-sm font-bold"
          style={!statusFilter ? primaryBtn : ghostBtn}>{t('الكل')}</button>
        {Object.entries(BLOOD_UNIT_STATUSES).map(([key, label]) => (
          <button key={key} type="button" onClick={() => setStatusFilter(key)}
            className="rounded-full px-3 py-1.5 text-sm font-bold"
            style={statusFilter === key ? primaryBtn : ghostBtn}>
            {t(label)} ({data.units.filter((u) => u.status === key).length})
          </button>
        ))}
      </div>
      {units.map((unit) => (
        <section key={unit.id} className="rounded-2xl p-4 shadow-sm sm:p-5" style={card}>
          <div className="flex flex-wrap items-start justify-between gap-2">
            <p className="font-black">
              <span dir="ltr">{unit.bag_number}</span> — {unit.blood_type} —{' '}
              {t(BLOOD_COMPONENTS.find(([k]) => k === unit.component)?.[1] || unit.component)}
            </p>
            <span className="rounded-full px-3 py-1 text-xs font-bold" style={ghostBtn}>
              {t(BLOOD_UNIT_STATUSES[unit.status] || unit.status)}
            </span>
          </div>
          <p className="mt-1 text-sm" style={muted}>
            {t('تبرع')}: {unit.donation_date ? formatDate(unit.donation_date, lang) : '—'}
            {' · '}{t('انتهاء')}: {formatDate(unit.expiry_date, lang)}
            {unit.storage_location ? ` · ${unit.storage_location}` : ''}
            {unit.screening_result
              ? ` · ${t('الفحص')}: ${unit.screening_result === 'passed' ? t('ناجح') : t('راسب')}` : ''}
          </p>
          <div className="mt-3 flex flex-wrap gap-2">
            {unit.status === 'under_testing' && (
              <>
                <button type="button" style={primaryBtn}
                  onClick={() => act(unit, { action: 'screen', screening_result: 'passed' })}
                  className="rounded-xl px-3.5 py-2 text-sm font-bold">{t('فحص ناجح — إتاحة')}</button>
                <button type="button" style={ghostBtn}
                  onClick={() => act(unit, { action: 'screen', screening_result: 'failed' })}
                  className="rounded-xl px-3.5 py-2 text-sm font-bold">{t('فحص راسب — رفض')}</button>
              </>
            )}
            {unit.status === 'reserved' && (
              <button type="button" style={ghostBtn}
                onClick={() => act(unit, { action: 'release' })}
                className="rounded-xl px-3.5 py-2 text-sm font-bold">{t('فك الحجز')}</button>
            )}
            {!['dispensed', 'rejected'].includes(unit.status) && (
              <button type="button"
                onClick={() => act(unit, { action: 'reject' })}
                className="rounded-xl px-3.5 py-2 text-sm font-bold"
                style={{ background: 'var(--danger-surface)', color: 'var(--danger)' }}>
                {t('رفض الوحدة')}
              </button>
            )}
          </div>
        </section>
      ))}
    </div>
  )
}

function BloodRequestsTab({ api, notify, fail, lang }) {
  const { t } = useLanguage()
  const [data, setData] = useState(null)
  const [units, setUnits] = useState([])
  const [choice, setChoice] = useState({})
  const load = useCallback(() => {
    api('/api/provider/blood/requests').then(setData).catch(fail)
    api('/api/provider/blood/units')
      .then((d) => setUnits(d.units.filter((u) => u.status === 'available')))
      .catch(() => {})
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api])
  useEffect(load, [load])
  if (!data) return <p className="text-sm" style={muted}>{t('جارٍ التحميل…')}</p>

  const compatibility = async (row, result) => {
    const c = choice[row.id] || {}
    try {
      await api(`/api/provider/blood/requests/${row.id}/compatibility`, {
        method: 'POST',
        body: JSON.stringify({
          blood_unit_id: Number(c.unit_id), result, protocol: c.protocol || '',
        }),
      })
      notify('تم تسجيل فحص التوافق'); load()
    } catch (err) { fail(err) }
  }
  const decision = async (row, action) => {
    const c = choice[row.id] || {}
    try {
      await api(`/api/provider/blood/requests/${row.id}/decision`, {
        method: 'POST',
        body: JSON.stringify({
          action, blood_unit_id: Number(c.unit_id), note: c.note || '',
        }),
      })
      notify(action === 'accept' ? 'تم قبول الطلب وحجز الوحدة' : 'تم تسجيل الرفض')
      load()
    } catch (err) { fail(err) }
  }
  const dispense = async (row) => {
    const c = choice[row.id] || {}
    try {
      await api(`/api/provider/blood/units/${c.unit_id}`, {
        method: 'PUT',
        body: JSON.stringify({ action: 'dispense', blood_request_id: row.id }),
      })
      notify('تم صرف الوحدة'); load()
    } catch (err) { fail(err) }
  }
  return (
    <div className="grid min-w-0 gap-4">
      <section className="rounded-2xl p-4 shadow-sm sm:p-5" style={card}>
        <h2 className="font-black">{t('طلبات الدم المُرسَلة للمراكز')}</h2>
        <p className="mt-1 text-sm" style={muted}>
          {t('تحقق ومراجعة ثم فحص توافق مسجل ببروتوكول معتمد قبل القبول — تشابه الفصيلة وحده لا يكفي، ولا صرف لوحدة منتهية أو محجوزة لطلب آخر.')}
        </p>
      </section>
      {data.requests.length === 0 && (
        <section className="rounded-2xl p-6 text-center shadow-sm" style={card}>
          <p className="font-bold">{t('لا طلبات دم مُرسَلة بعد')}</p>
        </section>
      )}
      {data.requests.map((row) => {
        const c = choice[row.id] || {}
        const set = (patch) => setChoice({ ...choice, [row.id]: { ...c, ...patch } })
        return (
          <section key={row.id} className="rounded-2xl p-4 shadow-sm sm:p-5" style={card}>
            <p className="font-black">
              #{row.id} — {row.blood_type} — {row.units_needed} {t('وحدة')} — {row.hospital_name}
            </p>
            <p className="mt-1 text-sm" style={muted}>
              {t('الحاجة قبل')}: {row.needed_by_date ? formatDateTime(row.needed_by_date, lang) : '—'}
              {row.city ? ` · ${row.city}` : ''}
            </p>
            {row.compatibility_checks.map((check) => (
              <p key={check.id} className="mt-1 text-sm">
                {t('توافق')}: {check.result === 'compatible' ? t('متوافق') : t('غير متوافق')}
                {' · '}{check.performed_by_name}
                {' · '}{formatDateTime(check.performed_at, lang)}
                {' · '}{check.protocol}
              </p>
            ))}
            <div className="mt-3 grid gap-3 sm:grid-cols-2">
              <Field label="وحدة من مخزونك">
                <select value={c.unit_id || ''}
                  onChange={(e) => set({ unit_id: e.target.value })}
                  className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle}>
                  <option value="">{t('اختر الوحدة')}</option>
                  {units.map((u) => (
                    <option key={u.id} value={u.id}>
                      {u.bag_number} — {u.blood_type} — {u.component}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="بروتوكول فحص التوافق المعتمد">
                <input value={c.protocol || ''}
                  onChange={(e) => set({ protocol: e.target.value })}
                  className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
              </Field>
              <Field label="سبب الرفض (عند الرفض)">
                <input value={c.note || ''}
                  onChange={(e) => set({ note: e.target.value })}
                  className="w-full rounded-xl px-3 py-2.5 text-sm" style={inputStyle} />
              </Field>
            </div>
            <div className="mt-3 flex flex-wrap gap-2">
              <button type="button" style={ghostBtn}
                onClick={() => compatibility(row, 'compatible')}
                className="rounded-xl px-3.5 py-2 text-sm font-bold">{t('تسجيل توافق')}</button>
              <button type="button" style={ghostBtn}
                onClick={() => compatibility(row, 'incompatible')}
                className="rounded-xl px-3.5 py-2 text-sm font-bold">{t('تسجيل عدم توافق')}</button>
              <button type="button" style={primaryBtn}
                onClick={() => decision(row, 'accept')}
                className="rounded-xl px-3.5 py-2 text-sm font-bold">{t('قبول وحجز الوحدة')}</button>
              <button type="button" style={ghostBtn}
                onClick={() => dispense(row)}
                className="rounded-xl px-3.5 py-2 text-sm font-bold">{t('صرف الوحدة')}</button>
              <button type="button"
                onClick={() => decision(row, 'reject')}
                className="rounded-xl px-3.5 py-2 text-sm font-bold"
                style={{ background: 'var(--danger-surface)', color: 'var(--danger)' }}>
                {t('رفض بسبب')}
              </button>
            </div>
          </section>
        )
      })}
    </div>
  )
}

function BloodDonorsTab({ api, notify, fail, lang }) {
  const { t } = useLanguage()
  const [offers, setOffers] = useState(null)
  const load = useCallback(() => {
    api('/api/provider/blood/donation-offers')
      .then((d) => setOffers(d.offers)).catch(fail)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api])
  useEffect(load, [load])
  if (!offers) return <p className="text-sm" style={muted}>{t('جارٍ التحميل…')}</p>
  const act = async (offer, action) => {
    try {
      await api(`/api/provider/blood/donation-offers/${offer.id}/transition`, {
        method: 'POST', body: JSON.stringify({ action }),
      })
      notify('تم تحديث طلب التبرع'); load()
    } catch (err) { fail(err) }
  }
  return (
    <div className="grid min-w-0 gap-4">
      <section className="rounded-2xl p-4 shadow-sm sm:p-5" style={card}>
        <h2 className="font-black">{t('صندوق طلبات المتبرعين')}</h2>
        <p className="mt-1 text-sm" style={muted}>
          {t('المتبرعون الأقرب أولًا (مسافة مستقيمة عند توفر الموقع). بيانات الاتصال لا تظهر إلا بموافقة المتبرع أو بعد ربطه بطلب مقبول.')}
        </p>
      </section>
      {offers.length === 0 && (
        <section className="rounded-2xl p-6 text-center shadow-sm" style={card}>
          <p className="font-bold">{t('لا طلبات تبرع بعد')}</p>
        </section>
      )}
      {offers.map((offer) => (
        <section key={offer.id} className="rounded-2xl p-4 shadow-sm sm:p-5" style={card}>
          <p className="font-black">
            {offer.donor_name || offer.donor_first_name} — {offer.blood_type}
            {offer.city ? ` — ${offer.city}` : ''}
            {offer.distance_km != null ? ` — ${offer.distance_km} ${t('كم')}` : ''}
          </p>
          <p className="mt-1 text-sm" style={muted}>
            {offer.available_date
              ? `${t('متاح من')} ${formatDate(offer.available_date, lang)} · ` : ''}
            {offer.contact_phone
              ? <span dir="ltr">{offer.contact_phone}</span>
              : t('بيانات الاتصال محجوبة بلا موافقة المتبرع')}
          </p>
          <div className="mt-3 flex flex-wrap gap-2">
            {[['contacted', 'تم التواصل'], ['scheduled', 'تحديد موعد تبرع'],
              ['completed', 'اكتمل التبرع'], ['declined', 'اعتذار']].map(([action, label]) => (
              <button key={action} type="button" style={ghostBtn}
                onClick={() => act(offer, action)}
                className="rounded-xl px-3.5 py-2 text-sm font-bold">{t(label)}</button>
            ))}
          </div>
        </section>
      ))}
    </div>
  )
}
