import { Link } from 'react-router-dom'
import { useLanguage } from '../contexts/LanguageContext'

// بطاقة خدمة واحدة في لوحة المريض: أيقونة + عنوان + وصف قصير، نقرة واحدة
// تفتح الصفحة الحقيقية للخدمة. بلا أسعار، بلا عدّادات حصة.
const TONES = {
  blue: 'bg-blue-600',
  teal: 'bg-teal-600',
  purple: 'bg-purple-600',
  red: 'bg-rose-600',
  green: 'bg-emerald-600',
  amber: 'bg-amber-500',
  indigo: 'bg-indigo-600',
  cyan: 'bg-cyan-600',
}

export default function PatientHubCard({ label, desc, icon: Icon, color = 'blue', to }) {
  const { t } = useLanguage()
  return (
    <Link
      to={to}
      className="group rounded-2xl border border-gray-100 bg-white p-5 shadow-sm transition-all hover:shadow-md hover:border-blue-200"
    >
      <div className={`mb-3 flex h-11 w-11 items-center justify-center rounded-xl ${TONES[color] || TONES.blue} transition-transform group-hover:scale-110`}>
        <Icon className="h-5 w-5 text-white" />
      </div>
      <h3 className="font-bold text-gray-900">{t(label)}</h3>
      {desc && <p className="mt-1 text-sm text-gray-500">{t(desc)}</p>}
    </Link>
  )
}
