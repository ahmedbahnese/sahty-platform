import { useState } from 'react'
import { useLanguage } from '../contexts/LanguageContext'
import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '../contexts/AuthContext'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Building2, Heart, Lock, Mail, Phone, UserRound,
  Stethoscope, FlaskConical, Radio, Hospital, Pill,
  BadgeCheck,
  ChevronRight, ChevronLeft,
} from 'lucide-react'
import { useNotifications } from '../contexts/NotificationContext'
import FacilityLocationField from '../components/FacilityLocationField'
import { isInEgypt } from '../lib/location'

const ROLES = [
  {
    value: 'patient',
    label: 'مريض / مستخدم',
    desc: 'للأفراد الراغبين في إدارة ملفاتهم الصحية',
    icon: UserRound,
    color: 'blue',
  },
  {
    value: 'doctor',
    label: 'طبيب',
    desc: 'للأطباء المرخصين لتقديم الاستشارات وإدارة المرضى',
    icon: Stethoscope,
    color: 'indigo',
  },
  {
    value: 'pharmacy',
    label: 'صيدلية',
    desc: 'لصيدليات الادوية وتنفيذ الوصفات الطبية',
    icon: Pill,
    color: 'emerald',
  },
  {
    value: 'lab',
    label: 'معمل تحاليل',
    desc: 'لمعامل الفحوصات والتحاليل الطبية',
    icon: FlaskConical,
    color: 'amber',
  },
  {
    value: 'radiology_center',
    label: 'مركز أشعة',
    desc: 'لمراكز الأشعة والتصوير الطبي',
    icon: Radio,
    color: 'purple',
  },
  {
    value: 'hospital',
    label: 'مستشفى / مركز طبي',
    desc: 'للمستشفيات والمراكز الطبية المتكاملة',
    icon: Hospital,
    color: 'rose',
  },
  {
    value: 'nurse',
    label: 'ممرض / ممرضة',
    desc: 'لتقديم خدمات التمريض والرعاية المنزلية بعد الاعتماد',
    icon: BadgeCheck,
    color: 'teal',
  },
]

const ICON_COLORS = {
  blue: 'bg-blue-100 text-blue-600',
  indigo: 'bg-indigo-100 text-indigo-600',
  emerald: 'bg-emerald-100 text-emerald-600',
  amber: 'bg-amber-100 text-amber-600',
  purple: 'bg-purple-100 text-purple-600',
  rose: 'bg-rose-100 text-rose-600',
  teal: 'bg-teal-100 text-teal-600',
}
const BORDER_SELECTED = {
  blue: 'border-blue-500 bg-blue-50',
  indigo: 'border-indigo-500 bg-indigo-50',
  emerald: 'border-emerald-500 bg-emerald-50',
  amber: 'border-amber-500 bg-amber-50',
  purple: 'border-purple-500 bg-purple-50',
  rose: 'border-rose-500 bg-rose-50',
  teal: 'border-teal-500 bg-teal-50',
}

// ── حقول مشتركة لجميع الأنواع ────────────────────────────────────────────────
function CommonAuthFields({ data, onChange }) {
  const { t } = useLanguage()
  return (
    <div className="grid gap-4 md:grid-cols-2">
      <div>
        <Label htmlFor="email">{t('البريد الإلكتروني *')}</Label>
        <div className="relative mt-1">
          <Input id="email" name="email" type="email" required
            value={data.email} onChange={onChange} placeholder="name@example.com" />
          <Mail className="absolute left-3 top-2.5 h-4 w-4 text-gray-400" />
        </div>
      </div>
      <div>
        <Label htmlFor="phone">{t('رقم الهاتف *')}</Label>
        <div className="relative mt-1">
          <Input id="phone" name="phone" required
            value={data.phone} onChange={onChange} placeholder="01xxxxxxxxx" />
          <Phone className="absolute left-3 top-2.5 h-4 w-4 text-gray-400" />
        </div>
      </div>
      <div>
        <Label htmlFor="password">{t('كلمة المرور *')}</Label>
        <div className="relative mt-1">
          <Input id="password" name="password" type="password" required
            value={data.password} onChange={onChange} placeholder={t('8 أحرف على الأقل')} />
          <Lock className="absolute left-3 top-2.5 h-4 w-4 text-gray-400" />
        </div>
      </div>
      <div>
        <Label htmlFor="confirmPassword">{t('تأكيد كلمة المرور *')}</Label>
        <div className="relative mt-1">
          <Input id="confirmPassword" name="confirmPassword" type="password" required
            value={data.confirmPassword} onChange={onChange} placeholder={t('أعد كتابة كلمة المرور')} />
          <Lock className="absolute left-3 top-2.5 h-4 w-4 text-gray-400" />
        </div>
      </div>
    </div>
  )
}

// ── نموذج المريض ─────────────────────────────────────────────────────────────
function PatientForm({ data, onChange }) {
  const { t } = useLanguage()
  return (
    <div className="space-y-5">
      <div className="grid gap-4 md:grid-cols-2">
        <div>
          <Label htmlFor="first_name">{t('الاسم الأول *')}</Label>
          <Input id="first_name" name="first_name" required className="mt-1"
            value={data.first_name} onChange={onChange} placeholder={t('الاسم الأول')} />
        </div>
        <div>
          <Label htmlFor="last_name">{t('الاسم الأخير *')}</Label>
          <Input id="last_name" name="last_name" required className="mt-1"
            value={data.last_name} onChange={onChange} placeholder={t('الاسم الأخير')} />
        </div>
      </div>
      <CommonAuthFields data={data} onChange={onChange} />
      <div className="grid gap-4 rounded-xl bg-gray-50 p-4 md:grid-cols-3">
        <div>
          <Label htmlFor="date_of_birth">{t('تاريخ الميلاد')}</Label>
          <Input id="date_of_birth" name="date_of_birth" type="date" className="mt-1"
            value={data.date_of_birth} onChange={onChange} />
        </div>
        <div>
          <Label htmlFor="gender">{t('النوع')}</Label>
          <select id="gender" name="gender" value={data.gender} onChange={onChange}
            className="mt-1 block w-full rounded-md border border-gray-300 bg-white px-3 py-2 text-sm">
            <option value="">{t('اختر')}</option>
            <option value="male">{t('ذكر')}</option>
            <option value="female">{t('أنثى')}</option>
          </select>
        </div>
        <div>
          <Label htmlFor="national_id">{t('الرقم القومي')}</Label>
          <Input id="national_id" name="national_id" className="mt-1"
            value={data.national_id} onChange={onChange} placeholder={t('14 رقماً')} />
        </div>
      </div>
    </div>
  )
}

// ── نموذج الطبيب ─────────────────────────────────────────────────────────────
function DoctorForm({ data, onChange }) {
  const { t } = useLanguage()
  return (
    <div className="space-y-5">
      <div className="grid gap-4 md:grid-cols-2">
        <div>
          <Label htmlFor="first_name">{t('الاسم الأول *')}</Label>
          <Input id="first_name" name="first_name" required className="mt-1"
            value={data.first_name} onChange={onChange} placeholder={t('الاسم الأول')} />
        </div>
        <div>
          <Label htmlFor="last_name">{t('الاسم الأخير *')}</Label>
          <Input id="last_name" name="last_name" required className="mt-1"
            value={data.last_name} onChange={onChange} placeholder={t('الاسم الأخير')} />
        </div>
      </div>
      <CommonAuthFields data={data} onChange={onChange} />
      <div className="rounded-xl border border-indigo-100 bg-indigo-50/50 p-5 space-y-4">
        <h3 className="flex items-center gap-2 font-semibold text-indigo-900">
          <Stethoscope className="h-4 w-4" /> {t('بيانات الترخيص المهني')}
        </h3>
        <div className="grid gap-4 md:grid-cols-2">
          <div>
            <Label htmlFor="doc_national_id">{t('رقم الهوية الوطنية *')}</Label>
            <Input id="doc_national_id" name="doc_national_id" required className="mt-1"
              value={data.doc_national_id} onChange={onChange} placeholder={t('رقم الهوية')} />
          </div>
          <div>
            <Label htmlFor="license_number">{t('رقم ترخيص مزاولة المهنة *')}</Label>
            <Input id="license_number" name="license_number" required className="mt-1"
              value={data.license_number} onChange={onChange} placeholder={t('رقم الترخيص')} />
          </div>
          <div>
            <Label htmlFor="syndicate_number">{t('رقم السجل النقابي *')}</Label>
            <Input id="syndicate_number" name="syndicate_number" required className="mt-1"
              value={data.syndicate_number} onChange={onChange} placeholder={t('رقم النقابة')} />
          </div>
          <div>
            <Label htmlFor="specialization">{t('التخصص *')}</Label>
            <Input id="specialization" name="specialization" required className="mt-1"
              value={data.specialization} onChange={onChange} placeholder={t('مثال: طب الأطفال')} />
          </div>
          <div>
            <Label htmlFor="city">{t('المحافظة *')}</Label>
            <Input id="city" name="city" required className="mt-1"
              value={data.city} onChange={onChange} placeholder={t('القاهرة، الجيزة...')} />
          </div>
          <div>
            <Label htmlFor="address">{t('عنوان العيادة *')}</Label>
            <Input id="address" name="address" required className="mt-1"
              value={data.address} onChange={onChange} placeholder={t('الشارع والمنطقة')} />
          </div>
        </div>
      </div>
    </div>
  )
}

// ── نموذج الصيدلية ───────────────────────────────────────────────────────────
function PharmacyForm({ data, onChange }) {
  const { t } = useLanguage()
  return (
    <div className="space-y-5">
      <div className="grid gap-4 md:grid-cols-2">
        <div>
          <Label htmlFor="first_name">{t('اسم الصيدلاني المسؤول *')}</Label>
          <Input id="first_name" name="first_name" required className="mt-1"
            value={data.first_name} onChange={onChange} placeholder={t('الاسم الأول')} />
        </div>
        <div>
          <Label htmlFor="last_name">{t('الاسم الأخير *')}</Label>
          <Input id="last_name" name="last_name" required className="mt-1"
            value={data.last_name} onChange={onChange} placeholder={t('الاسم الأخير')} />
        </div>
      </div>
      <CommonAuthFields data={data} onChange={onChange} />
      <div className="rounded-xl border border-emerald-100 bg-emerald-50/50 p-5 space-y-4">
        <h3 className="flex items-center gap-2 font-semibold text-emerald-900">
          <Pill className="h-4 w-4" /> {t('بيانات الصيدلية')}
        </h3>
        <div className="grid gap-4 md:grid-cols-2">
          <div className="md:col-span-2">
            <Label htmlFor="legal_name">{t('اسم الصيدلية *')}</Label>
            <Input id="legal_name" name="legal_name" required className="mt-1"
              value={data.legal_name} onChange={onChange} placeholder={t('الاسم الرسمي للصيدلية')} />
          </div>
          <div>
            <Label htmlFor="license_number">{t('رقم الترخيص *')}</Label>
            <Input id="license_number" name="license_number" required className="mt-1"
              value={data.license_number} onChange={onChange} placeholder={t('رقم ترخيص الصيدلية')} />
          </div>
          <div>
            <Label htmlFor="city">{t('المحافظة / المدينة *')}</Label>
            <Input id="city" name="city" required className="mt-1"
              value={data.city} onChange={onChange} placeholder={t('المدينة')} />
          </div>
          <div className="md:col-span-2">
            <Label htmlFor="address">{t('عنوان الصيدلية *')}</Label>
            <Input id="address" name="address" required className="mt-1"
              value={data.address} onChange={onChange} placeholder={t('الشارع والمنطقة والمبنى')} />
          </div>
        </div>
      </div>
    </div>
  )
}

// ── نموذج المعمل ─────────────────────────────────────────────────────────────
function LabForm({ data, onChange }) {
  const { t } = useLanguage()
  return (
    <div className="space-y-5">
      <div className="grid gap-4 md:grid-cols-2">
        <div>
          <Label htmlFor="first_name">{t('اسم المسؤول / المدير *')}</Label>
          <Input id="first_name" name="first_name" required className="mt-1"
            value={data.first_name} onChange={onChange} placeholder={t('الاسم الأول')} />
        </div>
        <div>
          <Label htmlFor="last_name">{t('الاسم الأخير *')}</Label>
          <Input id="last_name" name="last_name" required className="mt-1"
            value={data.last_name} onChange={onChange} placeholder={t('الاسم الأخير')} />
        </div>
      </div>
      <CommonAuthFields data={data} onChange={onChange} />
      <div className="rounded-xl border border-amber-100 bg-amber-50/50 p-5 space-y-4">
        <h3 className="flex items-center gap-2 font-semibold text-amber-900">
          <FlaskConical className="h-4 w-4" /> {t('بيانات المعمل')}
        </h3>
        <div className="grid gap-4 md:grid-cols-2">
          <div className="md:col-span-2">
            <Label htmlFor="legal_name">{t('اسم المعمل *')}</Label>
            <Input id="legal_name" name="legal_name" required className="mt-1"
              value={data.legal_name} onChange={onChange} placeholder={t('الاسم الرسمي للمعمل')} />
          </div>
          <div>
            <Label htmlFor="license_number">{t('رقم الترخيص *')}</Label>
            <Input id="license_number" name="license_number" required className="mt-1"
              value={data.license_number} onChange={onChange} placeholder={t('رقم ترخيص المعمل')} />
          </div>
          <div>
            <Label htmlFor="city">{t('المحافظة / المدينة *')}</Label>
            <Input id="city" name="city" required className="mt-1"
              value={data.city} onChange={onChange} placeholder={t('المدينة')} />
          </div>
          <div className="md:col-span-2">
            <Label htmlFor="address">{t('العنوان *')}</Label>
            <Input id="address" name="address" required className="mt-1"
              value={data.address} onChange={onChange} placeholder={t('الشارع والمنطقة')} />
          </div>
        </div>
      </div>
    </div>
  )
}

// ── نموذج مركز الأشعة ────────────────────────────────────────────────────────
function RadiologyForm({ data, onChange }) {
  const { t } = useLanguage()
  return (
    <div className="space-y-5">
      <div className="grid gap-4 md:grid-cols-2">
        <div>
          <Label htmlFor="first_name">{t('اسم المسؤول *')}</Label>
          <Input id="first_name" name="first_name" required className="mt-1"
            value={data.first_name} onChange={onChange} placeholder={t('الاسم الأول')} />
        </div>
        <div>
          <Label htmlFor="last_name">{t('الاسم الأخير *')}</Label>
          <Input id="last_name" name="last_name" required className="mt-1"
            value={data.last_name} onChange={onChange} placeholder={t('الاسم الأخير')} />
        </div>
      </div>
      <CommonAuthFields data={data} onChange={onChange} />
      <div className="rounded-xl border border-purple-100 bg-purple-50/50 p-5 space-y-4">
        <h3 className="flex items-center gap-2 font-semibold text-purple-900">
          <Radio className="h-4 w-4" /> {t('بيانات مركز الأشعة')}
        </h3>
        <div className="grid gap-4 md:grid-cols-2">
          <div className="md:col-span-2">
            <Label htmlFor="legal_name">{t('اسم المركز *')}</Label>
            <Input id="legal_name" name="legal_name" required className="mt-1"
              value={data.legal_name} onChange={onChange} placeholder={t('الاسم الرسمي لمركز الأشعة')} />
          </div>
          <div>
            <Label htmlFor="license_number">{t('رقم الترخيص *')}</Label>
            <Input id="license_number" name="license_number" required className="mt-1"
              value={data.license_number} onChange={onChange} placeholder={t('رقم الترخيص')} />
          </div>
          <div>
            <Label htmlFor="city">{t('المحافظة / المدينة *')}</Label>
            <Input id="city" name="city" required className="mt-1"
              value={data.city} onChange={onChange} placeholder={t('المدينة')} />
          </div>
          <div className="md:col-span-2">
            <Label htmlFor="address">{t('العنوان *')}</Label>
            <Input id="address" name="address" required className="mt-1"
              value={data.address} onChange={onChange} placeholder={t('الشارع والمنطقة')} />
          </div>
        </div>
      </div>
    </div>
  )
}

// ── نموذج المستشفى ───────────────────────────────────────────────────────────
function HospitalForm({ data, onChange }) {
  const { t } = useLanguage()
  return (
    <div className="space-y-5">
      <div className="grid gap-4 md:grid-cols-2">
        <div>
          <Label htmlFor="first_name">{t('اسم المدير المسؤول *')}</Label>
          <Input id="first_name" name="first_name" required className="mt-1"
            value={data.first_name} onChange={onChange} placeholder={t('الاسم الأول')} />
        </div>
        <div>
          <Label htmlFor="last_name">{t('الاسم الأخير *')}</Label>
          <Input id="last_name" name="last_name" required className="mt-1"
            value={data.last_name} onChange={onChange} placeholder={t('الاسم الأخير')} />
        </div>
      </div>
      <CommonAuthFields data={data} onChange={onChange} />
      <div className="rounded-xl border border-rose-100 bg-rose-50/50 p-5 space-y-4">
        <h3 className="flex items-center gap-2 font-semibold text-rose-900">
          <Hospital className="h-4 w-4" /> {t('بيانات المستشفى')}
        </h3>
        <div className="grid gap-4 md:grid-cols-2">
          <div className="md:col-span-2">
            <Label htmlFor="legal_name">{t('اسم المستشفى / المركز الطبي *')}</Label>
            <Input id="legal_name" name="legal_name" required className="mt-1"
              value={data.legal_name} onChange={onChange} placeholder={t('الاسم الرسمي')} />
          </div>
          <div>
            <Label htmlFor="license_number">{t('رقم الترخيص *')}</Label>
            <Input id="license_number" name="license_number" required className="mt-1"
              value={data.license_number} onChange={onChange} placeholder={t('رقم الترخيص الصادر من الوزارة')} />
          </div>
          <div>
            <Label htmlFor="city">{t('المحافظة / المدينة *')}</Label>
            <Input id="city" name="city" required className="mt-1"
              value={data.city} onChange={onChange} placeholder={t('المدينة')} />
          </div>
          <div className="md:col-span-2">
            <Label htmlFor="address">{t('العنوان *')}</Label>
            <Input id="address" name="address" required className="mt-1"
              value={data.address} onChange={onChange} placeholder={t('الشارع والمنطقة')} />
          </div>
        </div>
      </div>
    </div>
  )
}

function NurseForm({ data, onChange }) {
  const { t } = useLanguage()
  return (
    <div className="space-y-5">
      <div className="grid gap-4 md:grid-cols-2">
        <div><Label htmlFor="first_name">{t('الاسم الأول *')}</Label><Input id="first_name" name="first_name" required className="mt-1" value={data.first_name} onChange={onChange} /></div>
        <div><Label htmlFor="last_name">{t('الاسم الأخير *')}</Label><Input id="last_name" name="last_name" required className="mt-1" value={data.last_name} onChange={onChange} /></div>
      </div>
      <CommonAuthFields data={data} onChange={onChange} />
      <div className="rounded-xl border border-teal-100 bg-teal-50/50 p-5 space-y-4">
        <h3 className="flex items-center gap-2 font-semibold text-teal-900"><BadgeCheck className="h-4 w-4" /> {t('بيانات اعتماد التمريض')}</h3>
        <div className="grid gap-4 md:grid-cols-2">
          <div><Label htmlFor="qualification">{t('المؤهل التمريضي *')}</Label><Input id="qualification" name="qualification" required className="mt-1" value={data.qualification} onChange={onChange} placeholder={t('بكالوريوس تمريض / دبلوم')} /></div>
          <div><Label htmlFor="license_number">{t('رقم ترخيص التمريض *')}</Label><Input id="license_number" name="license_number" required className="mt-1" value={data.license_number} onChange={onChange} /></div>
          <div><Label htmlFor="doc_national_id">{t('وثيقة الهوية *')}</Label><Input id="doc_national_id" name="doc_national_id" required className="mt-1" value={data.doc_national_id} onChange={onChange} /></div>
          <div><Label htmlFor="city">{t('المحافظة / المدينة')}</Label><Input id="city" name="city" className="mt-1" value={data.city} onChange={onChange} /></div>
        </div>
      </div>
    </div>
  )
}

const FORMS = {
  patient: PatientForm,
  doctor: DoctorForm,
  pharmacy: PharmacyForm,
  lab: LabForm,
  radiology_center: RadiologyForm,
  hospital: HospitalForm,
  nurse: NurseForm,
}

const PROFESSIONAL_TYPES = new Set(['doctor', 'pharmacy', 'lab', 'radiology_center', 'hospital', 'nurse'])

export default function RegisterPage() {
  const { t } = useLanguage()
  const [step, setStep] = useState(1) // 1 = اختر نوع الحساب, 2 = ملء البيانات
  const [selectedRole, setSelectedRole] = useState(null)
  const [formData, setFormData] = useState({
    first_name: '', last_name: '', email: '', phone: '',
    password: '', confirmPassword: '',
    // patient
    date_of_birth: '', gender: '', national_id: '',
    // doctor
    doc_national_id: '', license_number: '', syndicate_number: '',
    specialization: '', city: '', address: '',
    // institutions
    legal_name: '',
    qualification: '',
  })
  const [facilityLocation, setFacilityLocation] = useState({ latitude: null, longitude: null, accuracy_m: null })
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [success] = useState('')

  const { register } = useAuth()
  const notifications = useNotifications()
  const navigate = useNavigate()

  const handleChange = (e) => {
    setFormData(prev => ({ ...prev, [e.target.name]: e.target.value }))
    setError('')
  }

  const handleRoleSelect = (role) => {
    setSelectedRole(role)
    setStep(2)
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError('')
    if (formData.password.length < 8) {
      const message = t('كلمة المرور يجب أن تكون 8 أحرف على الأقل')
      setError(message)
      notifications.error(t(message), t('تعذر إنشاء الحساب'))
      return
    }
    if (formData.password !== formData.confirmPassword) {
      const message = t('كلمات المرور غير متطابقة')
      setError(message)
      notifications.error(t(message), t('تعذر إنشاء الحساب'))
      return
    }

    setLoading(true)

    // Build payload — map role-specific fields to what the backend expects
    const payload = {
      user_type: selectedRole,
      first_name: formData.first_name,
      last_name: formData.last_name,
      email: formData.email,
      phone: formData.phone,
      password: formData.password,
    }

    if (selectedRole === 'patient') {
      payload.date_of_birth = formData.date_of_birth || undefined
      payload.gender = formData.gender || undefined
      payload.national_id = formData.national_id || undefined
    }

    if (selectedRole === 'doctor') {
      payload.legal_name = `${formData.first_name} ${formData.last_name}`
      payload.license_number = formData.license_number
      payload.specialization = formData.specialization
      payload.city = formData.city
      payload.address = formData.address
      // extra doctor fields stored in details
      payload.national_id_doc = formData.doc_national_id
      payload.syndicate_number = formData.syndicate_number
    }

    if (['pharmacy', 'lab', 'radiology_center', 'hospital'].includes(selectedRole)) {
      payload.legal_name = formData.legal_name
      payload.license_number = formData.license_number
      payload.city = formData.city
      payload.address = formData.address
      const { latitude, longitude, accuracy_m } = facilityLocation
      if (latitude != null || longitude != null) {
        if (!isInEgypt(Number(latitude), Number(longitude))) {
          setError(t('إحداثيات موقع المنشأة غير صالحة أو خارج مصر — حدّد موقعك الحالي داخل المنشأة أو اتركها فارغة لتحديدها لاحقًا من اللوحة.'))
          setLoading(false)
          return
        }
        payload.latitude = Number(latitude)
        payload.longitude = Number(longitude)
        if (accuracy_m != null) payload.location_accuracy_m = accuracy_m
      }
    }
    if (selectedRole === 'nurse') {
      payload.qualification = formData.qualification
      payload.license_number = formData.license_number
      payload.national_id_doc = formData.doc_national_id
      payload.city = formData.city
    }

    const result = await register(payload)
    setLoading(false)

    if (!result.success) {
      const message = result.message || t('راجع البيانات المطلوبة وحاول مرة أخرى.')
      setError(message)
      notifications.error(t(message), t('تعذر إنشاء الحساب'))
      return
    }

    if (result.needsConfirmation) {
      notifications.success(t(result.message), t('أكّد بريدك الإلكتروني'))
      navigate('/login')
      return
    }
    notifications.success(
      PROFESSIONAL_TYPES.has(selectedRole)
        ? t('تم إرسال طلبك للمراجعة، وسيظهر الحساب بعد اعتماد الإدارة الطبية.')
        : t('تم إنشاء حسابك بنجاح. جارٍ فتح لوحة التحكم.'),
      PROFESSIONAL_TYPES.has(selectedRole) ? t('تم إرسال طلب الاعتماد') : t('تم إنشاء الحساب'),
    )
    if (PROFESSIONAL_TYPES.has(selectedRole)) {
      navigate('/pending')
    } else {
      navigate('/dashboard')
    }
  }

  const roleInfo = ROLES.find(r => r.value === selectedRole)
  const FormComponent = selectedRole ? FORMS[selectedRole] : null

  // ── الخطوة 1: اختيار نوع الحساب ─────────────────────────────────────────
  if (step === 1) {
    return (
      <div className="min-h-screen bg-gradient-to-br from-blue-50 to-indigo-100 px-4 py-12">
        <div className="mx-auto max-w-4xl">
          <div className="mb-10 text-center">
            <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-full bg-blue-100">
              <Heart className="h-8 w-8 text-blue-600" />
            </div>
            <h1 className="text-3xl font-bold text-gray-900">{t('إنشاء حساب جديد')}</h1>
            <p className="mt-2 text-gray-600">{t('اختر نوع حسابك للبدء')}</p>
          </div>

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {ROLES.map((role) => {
              const Icon = role.icon
              return (
                <button
                  key={role.value}
                  onClick={() => handleRoleSelect(role.value)}
                  className="group rounded-2xl border-2 border-gray-200 bg-white p-6 text-right shadow-sm transition-all hover:border-blue-400 hover:shadow-md focus:outline-none focus:ring-2 focus:ring-blue-500"
                >
                  <div className={`mb-4 flex h-12 w-12 items-center justify-center rounded-xl ${ICON_COLORS[role.color]}`}>
                    <Icon className="h-6 w-6" />
                  </div>
                  <h3 className="font-bold text-gray-900">{t(role.label)}</h3>
                  <p className="mt-1 text-sm text-gray-500">{t(role.desc)}</p>
                  <div className="mt-4 flex items-center text-sm font-semibold text-blue-600">
                    <span>{t('ابدأ التسجيل')}</span>
                    <ChevronLeft className="mr-1 h-4 w-4 transition-transform group-hover:-translate-x-1" />
                  </div>
                </button>
              )
            })}
          </div>

          <p className="mt-8 text-center text-gray-600">
            {t('لديك حساب بالفعل؟')}{' '}
            <Link to="/login" className="font-semibold text-blue-600 hover:underline">{t('تسجيل الدخول')}</Link>
          </p>
        </div>
      </div>
    )
  }

  // ── الخطوة 2: ملء بيانات التسجيل ────────────────────────────────────────
  return (
    <div className="min-h-screen bg-gradient-to-br from-blue-50 to-indigo-100 px-4 py-12">
      <div className="mx-auto max-w-3xl rounded-2xl bg-white p-8 shadow-xl">
        {/* رأس الصفحة */}
        <div className="mb-8 flex items-center gap-4">
          <button onClick={() => setStep(1)}
            className="flex items-center gap-1 text-sm text-gray-500 hover:text-gray-700">
            <ChevronRight className="h-4 w-4" /> {t('تغيير نوع الحساب')}
          </button>
          <div className="flex items-center gap-2">
            {roleInfo && (
              <>
                <div className={`flex h-8 w-8 items-center justify-center rounded-lg ${ICON_COLORS[roleInfo.color]}`}>
                  <roleInfo.icon className="h-4 w-4" />
                </div>
                <span className="font-semibold text-gray-900">{t(roleInfo.label)}</span>
              </>
            )}
          </div>
        </div>

        <h1 className="mb-2 text-2xl font-bold text-gray-900">
          {selectedRole === 'patient' ? t('بيانات التسجيل') : t('طلب اعتماد حساب مهني')}
        </h1>
        {PROFESSIONAL_TYPES.has(selectedRole) && (
          <p className="mb-6 rounded-lg bg-amber-50 px-4 py-3 text-sm text-amber-800 border border-amber-200">
            {t('⏳ سيتم مراجعة بياناتك من الإدارة الطبية قبل تفعيل الحساب. لا يمكن تسجيل الدخول حتى يتم الاعتماد.')}
          </p>
        )}

        <p className="sr-only" aria-live="assertive">{t(error || success)}</p>

        <form onSubmit={handleSubmit} className="space-y-6">
          {FormComponent && <FormComponent data={formData} onChange={handleChange} />}

          {['pharmacy', 'lab', 'radiology_center', 'hospital'].includes(selectedRole) && (
            <FacilityLocationField value={facilityLocation} onChange={setFacilityLocation} />
          )}

          <label className="flex items-center gap-2 text-sm text-gray-700">
            <input type="checkbox" required className="h-4 w-4 rounded border-gray-300 text-blue-600" />
            {t('أوافق على شروط الاستخدام وسياسة الخصوصية')}
          </label>

          <Button type="submit" className="w-full" disabled={loading}>
            {loading
              ? t('جاري إرسال الطلب...')
              : selectedRole === 'patient' ? t('إنشاء الحساب') : t('إرسال طلب الاعتماد')
            }
          </Button>
        </form>

        <p className="mt-6 text-center text-gray-600">
          {t('لديك حساب بالفعل؟')}{' '}
          <Link to="/login" className="font-semibold text-blue-600 hover:underline">{t('تسجيل الدخول')}</Link>
        </p>
      </div>
    </div>
  )
}
