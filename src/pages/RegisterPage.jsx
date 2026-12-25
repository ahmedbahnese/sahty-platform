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
import ProviderDocumentsField, {
  appendProviderDocuments, providerDocumentError,
} from '../components/ProviderDocumentsField'
import AgeDobField from '../components/AgeDobField'
import { isInEgypt } from '../lib/location'
import { getCurrentTermsVersion } from '../lib/terms'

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
  blue: 'bg-[var(--tone-blue-surface)] text-[var(--tone-blue)]',
  indigo: 'bg-[var(--tone-indigo-surface)] text-[var(--tone-indigo)]',
  emerald: 'bg-[var(--tone-emerald-surface)] text-[var(--tone-emerald)]',
  amber: 'bg-[var(--tone-amber-surface)] text-[var(--tone-amber)]',
  purple: 'bg-[var(--tone-purple-surface)] text-[var(--tone-purple)]',
  rose: 'bg-[var(--tone-rose-surface)] text-[var(--tone-rose)]',
  teal: 'bg-[var(--tone-teal-surface)] text-[var(--tone-teal)]',
}
const BORDER_SELECTED = {
  blue: 'border-[var(--tone-blue)] bg-[var(--tone-blue-surface)]',
  indigo: 'border-[var(--tone-indigo)] bg-[var(--tone-indigo-surface)]',
  emerald: 'border-[var(--tone-emerald)] bg-[var(--tone-emerald-surface)]',
  amber: 'border-[var(--tone-amber)] bg-[var(--tone-amber-surface)]',
  purple: 'border-[var(--tone-purple)] bg-[var(--tone-purple-surface)]',
  rose: 'border-[var(--tone-rose)] bg-[var(--tone-rose-surface)]',
  teal: 'border-[var(--tone-teal)] bg-[var(--tone-teal-surface)]',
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
          <Mail className="absolute left-3 top-2.5 h-4 w-4 text-ink-muted" />
        </div>
      </div>
      <div>
        <Label htmlFor="phone">{t('رقم الهاتف *')}</Label>
        <div className="relative mt-1">
          <Input id="phone" name="phone" required
            value={data.phone} onChange={onChange} placeholder="01xxxxxxxxx" />
          <Phone className="absolute left-3 top-2.5 h-4 w-4 text-ink-muted" />
        </div>
      </div>
      <div>
        <Label htmlFor="password">{t('كلمة المرور *')}</Label>
        <div className="relative mt-1">
          <Input id="password" name="password" type="password" required
            value={data.password} onChange={onChange} placeholder={t('8 أحرف على الأقل')} />
          <Lock className="absolute left-3 top-2.5 h-4 w-4 text-ink-muted" />
        </div>
      </div>
      <div>
        <Label htmlFor="confirmPassword">{t('تأكيد كلمة المرور *')}</Label>
        <div className="relative mt-1">
          <Input id="confirmPassword" name="confirmPassword" type="password" required
            value={data.confirmPassword} onChange={onChange} placeholder={t('أعد كتابة كلمة المرور')} />
          <Lock className="absolute left-3 top-2.5 h-4 w-4 text-ink-muted" />
        </div>
      </div>
    </div>
  )
}

// ── نموذج المريض: خطوتان (المرحلة 6) — نفس الحقول القائمة ──────────────────
// الخطوة 1: بيانات أساسية. الخطوة 2: الهاتف + كلمة المرور (+ الموافقة في الأب).
function PatientBasicFields({ data, onChange }) {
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
      <div>
        <Label htmlFor="email">{t('البريد الإلكتروني *')}</Label>
        <div className="relative mt-1">
          <Input id="email" name="email" type="email" required
            value={data.email} onChange={onChange} placeholder="name@example.com" />
          <Mail className="absolute left-3 top-2.5 h-4 w-4 text-ink-muted" />
        </div>
      </div>
      <div className="grid gap-4 rounded-xl bg-surface-2 p-4 md:grid-cols-3">
        <div>
          <Label htmlFor="date_of_birth">{t('السن / تاريخ الميلاد')}</Label>
          <div className="mt-1">
            <AgeDobField id="date_of_birth" value={data.date_of_birth}
              onChange={(v) => onChange({ target: { name: 'date_of_birth', value: v } })} />
          </div>
          <p className="mt-1 text-xs text-gray-500">{t('اختياري ومنفصل عن تاريخ التسجيل — لو تركته فارغًا لن يظهر عمر، وتقدر تكتبه لاحقًا من ملفك.')}</p>
        </div>
        <div>
          <Label htmlFor="gender">{t('النوع')}</Label>
          <select id="gender" name="gender" value={data.gender} onChange={onChange}
            className="mt-1 block w-full rounded-md border border-line bg-surface px-3 py-2 text-sm text-ink">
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

function PatientAccountFields({ data, onChange }) {
  const { t } = useLanguage()
  return (
    <div className="grid gap-4 md:grid-cols-2">
      <div className="md:col-span-2">
        <Label htmlFor="phone">{t('رقم الهاتف *')}</Label>
        <div className="relative mt-1">
          <Input id="phone" name="phone" required
            value={data.phone} onChange={onChange} placeholder="01xxxxxxxxx" />
          <Phone className="absolute left-3 top-2.5 h-4 w-4 text-ink-muted" />
        </div>
      </div>
      <div>
        <Label htmlFor="password">{t('كلمة المرور *')}</Label>
        <div className="relative mt-1">
          <Input id="password" name="password" type="password" required
            value={data.password} onChange={onChange} placeholder={t('8 أحرف على الأقل')} />
          <Lock className="absolute left-3 top-2.5 h-4 w-4 text-ink-muted" />
        </div>
      </div>
      <div>
        <Label htmlFor="confirmPassword">{t('تأكيد كلمة المرور *')}</Label>
        <div className="relative mt-1">
          <Input id="confirmPassword" name="confirmPassword" type="password" required
            value={data.confirmPassword} onChange={onChange} placeholder={t('أعد كتابة كلمة المرور')} />
          <Lock className="absolute left-3 top-2.5 h-4 w-4 text-ink-muted" />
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
      <div className="rounded-xl border border-line bg-surface-2 p-5 space-y-4">
        <h3 className="flex items-center gap-2 font-semibold text-ink">
          <Stethoscope className="h-4 w-4" /> {t('بيانات الترخيص المهني')}
        </h3>
        <div className="grid gap-4 md:grid-cols-2">
          <div>
            <Label htmlFor="doc_national_id">{t('رقم الهوية الوطنية *')}</Label>
            <Input id="doc_national_id" name="doc_national_id" required className="mt-1"
              value={data.doc_national_id} onChange={onChange} placeholder={t('رقم الهوية')} />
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
      <div className="rounded-xl border border-line bg-surface-2 p-5 space-y-4">
        <h3 className="flex items-center gap-2 font-semibold text-ink">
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
      <div className="rounded-xl border border-line bg-surface-2 p-5 space-y-4">
        <h3 className="flex items-center gap-2 font-semibold text-ink">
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
      <div className="rounded-xl border border-line bg-surface-2 p-5 space-y-4">
        <h3 className="flex items-center gap-2 font-semibold text-ink">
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
      <div className="rounded-xl border border-line bg-surface-2 p-5 space-y-4">
        <h3 className="flex items-center gap-2 font-semibold text-ink">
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
      <div className="rounded-xl border border-line bg-surface-2 p-5 space-y-4">
        <h3 className="flex items-center gap-2 font-semibold text-ink"><BadgeCheck className="h-4 w-4" /> {t('بيانات اعتماد التمريض')}</h3>
        <div className="grid gap-4 md:grid-cols-2">
          <div><Label htmlFor="qualification">{t('المؤهل التمريضي *')}</Label><Input id="qualification" name="qualification" required className="mt-1" value={data.qualification} onChange={onChange} placeholder={t('بكالوريوس تمريض / دبلوم')} /></div>
          <div><Label htmlFor="doc_national_id">{t('وثيقة الهوية *')}</Label><Input id="doc_national_id" name="doc_national_id" required className="mt-1" value={data.doc_national_id} onChange={onChange} /></div>
          <div><Label htmlFor="city">{t('المحافظة / المدينة')}</Label><Input id="city" name="city" className="mt-1" value={data.city} onChange={onChange} /></div>
        </div>
      </div>
    </div>
  )
}

const FORMS = {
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
  const [patientStep, setPatientStep] = useState(1) // تسجيل المريض: 1 أساسية، 2 هاتف+كلمة مرور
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
  const [documentFiles, setDocumentFiles] = useState({})
  const [loading, setLoading] = useState(false)
  const [termsConsent, setTermsConsent] = useState(false)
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
    setPatientStep(1)
    setStep(2)
  }

  // تحقق خطوة المريض الأولى قبل الانتقال للثانية (نفس الحقول القائمة)
  const goPatientStep2 = () => {
    if (!formData.first_name.trim() || !formData.last_name.trim()) {
      setError(t('اكتب الاسم الأول والاسم الأخير أولًا'))
      return
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(formData.email.trim())) {
      setError(t('اكتب بريدًا إلكترونيًا صحيحًا أولًا'))
      return
    }
    setError('')
    setPatientStep(2)
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    if (selectedRole === 'patient' && patientStep === 1) { goPatientStep2(); return }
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

    if (!termsConsent) {
      const message = t('وافق على شروط الاستخدام وسياسة الخصوصية أولًا')
      setError(message)
      notifications.error(t(message), t('تعذر إنشاء الحساب'))
      return
    }

    if (PROFESSIONAL_TYPES.has(selectedRole)) {
      const docError = providerDocumentError(documentFiles)
      if (docError) {
        setError(t(docError))
        notifications.error(t(docError), t('مستندات الاعتماد مطلوبة'))
        return
      }
    }

    setLoading(true)

    // نسخة الشروط الحالية من الخادم تُرسل فعليًا مع التسجيل؛
    // فشل جلبها يوقف الإرسال ومدخلاتك كما هي.
    let termsVersion
    try {
      termsVersion = await getCurrentTermsVersion()
    } catch {
      const message = t('تعذر جلب نسخة الشروط الحالية — راجع اتصالك وحاول مرة أخرى، بياناتك محفوظة كما هي.')
      setError(message)
      notifications.error(t(message), t('تعذر إنشاء الحساب'))
      setLoading(false)
      return
    }

    // Build payload — map role-specific fields to what the backend expects
    const payload = {
      terms_version: termsVersion,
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
      payload.national_id_doc = formData.doc_national_id
      payload.city = formData.city
    }

    let submitPayload = payload
    if (PROFESSIONAL_TYPES.has(selectedRole)) {
      submitPayload = new FormData()
      for (const [key, value] of Object.entries(payload)) {
        if (value !== undefined && value !== null) {
          submitPayload.append(key, value)
        }
      }
      appendProviderDocuments(submitPayload, documentFiles)
    }
    const result = await register(submitPayload)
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
      navigate('/pending', { state: { providerType: selectedRole } })
    } else {
      navigate('/dashboard')
    }
  }

  const roleInfo = ROLES.find(r => r.value === selectedRole)
  const FormComponent = selectedRole ? FORMS[selectedRole] : null

  // ── الخطوة 1: اختيار نوع الحساب ─────────────────────────────────────────
  if (step === 1) {
    return (
      <div className="min-h-screen bg-page px-4 py-12">
        <div className="mx-auto max-w-4xl">
          <div className="mb-10 text-center">
            <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-full bg-info-surface">
              <Heart className="h-8 w-8 text-brand" />
            </div>
            <h1 className="text-3xl font-bold text-ink">{t('إنشاء حساب جديد')}</h1>
            <p className="mt-2 text-ink-muted">{t('اختر نوع حسابك للبدء')}</p>
          </div>

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {ROLES.map((role) => {
              const Icon = role.icon
              return (
                <button
                  key={role.value}
                  onClick={() => handleRoleSelect(role.value)}
                  className="group rounded-2xl border-2 border-line bg-surface p-6 text-right shadow-sm transition-all hover:border-brand hover:shadow-md focus:outline-none focus:ring-2 focus:ring-brand"
                >
                  <div className={`mb-4 flex h-12 w-12 items-center justify-center rounded-xl ${ICON_COLORS[role.color]}`}>
                    <Icon className="h-6 w-6" />
                  </div>
                  <h3 className="font-bold text-ink">{t(role.label)}</h3>
                  <p className="mt-1 text-sm text-ink-muted">{t(role.desc)}</p>
                  <div className="mt-4 flex items-center text-sm font-semibold text-brand">
                    <span>{t('ابدأ التسجيل')}</span>
                    <ChevronLeft className="mr-1 h-4 w-4 transition-transform group-hover:-translate-x-1" />
                  </div>
                </button>
              )
            })}
          </div>

          <p className="mt-8 text-center text-ink-muted">
            {t('لديك حساب بالفعل؟')}{' '}
            <Link to="/login" className="font-semibold text-brand hover:underline">{t('تسجيل الدخول')}</Link>
          </p>
        </div>
      </div>
    )
  }

  // ── الخطوة 2: ملء بيانات التسجيل ────────────────────────────────────────
  return (
    <div className="min-h-screen bg-page px-4 py-12">
      <div className="mx-auto max-w-3xl rounded-2xl bg-surface p-8 shadow-xl">
        {/* رأس الصفحة */}
        <div className="mb-8 flex items-center gap-4">
          <button onClick={() => setStep(1)}
            className="flex items-center gap-1 text-sm text-ink-muted hover:text-ink">
            <ChevronRight className="h-4 w-4" /> {t('تغيير نوع الحساب')}
          </button>
          <div className="flex items-center gap-2">
            {roleInfo && (
              <>
                <div className={`flex h-8 w-8 items-center justify-center rounded-lg ${ICON_COLORS[roleInfo.color]}`}>
                  <roleInfo.icon className="h-4 w-4" />
                </div>
                <span className="font-semibold text-ink">{t(roleInfo.label)}</span>
              </>
            )}
          </div>
        </div>

        <h1 className="mb-2 text-2xl font-bold text-ink">
          {selectedRole === 'patient' ? t('بيانات التسجيل') : t('طلب اعتماد حساب مهني')}
        </h1>
        {PROFESSIONAL_TYPES.has(selectedRole) && (
          <p className="mb-6 rounded-lg bg-warning-surface px-4 py-3 text-sm text-warning border border-line">
            {t('⏳ سيتم مراجعة بياناتك من الإدارة الطبية قبل تفعيل الحساب. لا يمكن تسجيل الدخول حتى يتم الاعتماد.')}
          </p>
        )}

        <p className="sr-only" aria-live="assertive">{t(error || success)}</p>

        {selectedRole === 'patient' && (
          <div className="mb-6">
            <div className="mb-2 flex items-center justify-between text-sm font-semibold">
              <span className={patientStep === 1 ? 'text-brand' : 'text-ink-muted'}>{t('1) بيانات أساسية')}</span>
              <span className={patientStep === 2 ? 'text-brand' : 'text-ink-muted'}>{t('2) الهاتف وكلمة المرور')}</span>
            </div>
            <div className="h-2 overflow-hidden rounded-full bg-surface-2" role="progressbar"
              aria-valuemin={1} aria-valuemax={2} aria-valuenow={patientStep}
              aria-label={t('تقدم التسجيل')}>
              <div className="h-full rounded-full bg-brand transition-all" style={{ width: patientStep === 1 ? '50%' : '100%' }} />
            </div>
          </div>
        )}
        {error && selectedRole === 'patient' && (
          <p className="mb-4 rounded-xl bg-danger-surface p-3 text-sm text-danger" role="alert">{t(error)}</p>
        )}

        <form onSubmit={handleSubmit} className="space-y-6">
          {selectedRole === 'patient'
            ? (patientStep === 1
              ? <PatientBasicFields data={formData} onChange={handleChange} />
              : <PatientAccountFields data={formData} onChange={handleChange} />)
            : (FormComponent && <FormComponent data={formData} onChange={handleChange} />)}

          {['pharmacy', 'lab', 'radiology_center', 'hospital'].includes(selectedRole) && (
            <FacilityLocationField value={facilityLocation} onChange={setFacilityLocation} />
          )}

          {PROFESSIONAL_TYPES.has(selectedRole) && (
            <ProviderDocumentsField files={documentFiles} onChange={setDocumentFiles} />
          )}

          {(selectedRole !== 'patient' || patientStep === 2) && (
            <div className="grid gap-1">
              <label className="flex items-center gap-2 text-sm text-ink">
                <input
                  type="checkbox"
                  required
                  checked={termsConsent}
                  onChange={(e) => setTermsConsent(e.target.checked)}
                  className="h-4 w-4 rounded border-line accent-[var(--brand)]"
                />
                {t('أوافق على شروط الاستخدام وسياسة الخصوصية')}
              </label>
              <p className="flex flex-wrap gap-x-4 gap-y-1 ps-6 text-xs font-semibold">
                <a href="/terms" target="_blank" rel="noreferrer" className="text-brand hover:underline">
                  {t('قراءة شروط الاستخدام')}
                </a>
                <a href="/privacy" target="_blank" rel="noreferrer" className="text-brand hover:underline">
                  {t('قراءة سياسة الخصوصية')}
                </a>
              </p>
            </div>
          )}

          {selectedRole === 'patient' && patientStep === 1 ? (
            <Button type="button" onClick={goPatientStep2}
              className="w-full bg-brand text-brand-contrast hover:bg-brand hover:opacity-90">
              {t('التالي')}
            </Button>
          ) : (
            <div className="flex gap-3">
              {selectedRole === 'patient' && (
                <Button type="button" variant="outline" onClick={() => setPatientStep(1)}
                  className="border-line bg-surface text-ink hover:bg-surface-2">
                  {t('رجوع')}
                </Button>
              )}
              <Button type="submit" className="flex-1 bg-brand text-brand-contrast hover:bg-brand hover:opacity-90" disabled={loading}>
                {loading
                  ? t('جاري إرسال الطلب...')
                  : selectedRole === 'patient' ? t('إنشاء الحساب') : t('إرسال طلب الاعتماد')
                }
              </Button>
            </div>
          )}
        </form>

        <p className="mt-6 text-center text-ink-muted">
          {t('لديك حساب بالفعل؟')}{' '}
          <Link to="/login" className="font-semibold text-brand hover:underline">{t('تسجيل الدخول')}</Link>
        </p>
      </div>
    </div>
  )
}
