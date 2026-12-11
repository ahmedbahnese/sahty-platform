import { useLanguage } from '../contexts/LanguageContext'

// قسم في لوحة المريض: عنوان + شبكة بطاقات خدمات.
// كل بطاقة داخل القسم ترث التخطيط نفسه ليبقى المركز هادئاً وغير مزدحم.
export default function PatientHubSection({ title, subtitle, children }) {
  const { t } = useLanguage()
  return (
    <section>
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-lg font-bold text-gray-900">{t(title)}</h2>
        {subtitle && <p className="text-sm text-gray-500">{t(subtitle)}</p>}
      </div>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">{children}</div>
    </section>
  )
}
