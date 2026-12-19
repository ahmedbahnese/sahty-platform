import { Link } from 'react-router-dom'
import { Baby, Syringe, Stethoscope, Users, HeartPulse } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'

const CARDS = [
  {
    to: '/doctors?specialization=' + encodeURIComponent('طب النساء والتوليد'),
    icon: Stethoscope,
    title: 'أطباء النساء والتوليد ومتابعة الحمل',
    desc: 'ابحث عن طبيب نساء وتوليد واحجز موعد متابعة الحمل أو الكشف.',
  },
  {
    to: '/doctors?specialization=' + encodeURIComponent('طب الأطفال'),
    icon: Baby,
    title: 'أطباء الأطفال',
    desc: 'ابحث عن طبيب أطفال واحجز موعدًا لطفلك.',
  },
  {
    to: '/vaccinations?schedule=child',
    icon: Syringe,
    title: 'جدول تطعيمات الأطفال',
    desc: 'التطعيمات الإجبارية والإضافية للأطفال من الولادة حتى 18 سنة، مع تسجيل ما تم أخذه.',
  },
  {
    to: '/family-health',
    icon: Users,
    title: 'ملفات أفراد الأسرة',
    desc: 'أنشئ ملفًا طبيًا لكل فرد من أسرتك وتابع سجلاته وتقاريره من صحة الأسرة.',
  },
]

export default function MaternityChildPage() {
  const { t } = useLanguage()
  return (
    <div className="mx-auto w-full max-w-5xl px-4 py-8" style={{ color: 'var(--text)' }}>
      <div className="mb-8 flex items-center gap-3">
        <span className="flex h-12 w-12 items-center justify-center rounded-2xl"
          style={{ background: 'var(--info-surface, var(--surface-2))', color: 'var(--brand)' }}>
          <HeartPulse className="h-6 w-6" />
        </span>
        <div>
          <h1 className="text-2xl font-bold sm:text-3xl">{t('رعاية الأمومة والطفولة')}</h1>
          <p className="mt-1 text-sm" style={{ color: 'var(--text-muted)' }}>
            {t('متابعة الحمل ورعاية الأطفال والتطعيمات من مكان واحد')}
          </p>
        </div>
      </div>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        {CARDS.map(({ to, icon: Icon, title, desc }) => (
          <Link key={to} to={to}
            className="group rounded-3xl border p-5 shadow-sm transition hover:shadow-md active:scale-[0.99]"
            style={{ background: 'var(--surface)', borderColor: 'var(--border)', color: 'var(--text)' }}>
            <span className="mb-3 flex h-11 w-11 items-center justify-center rounded-2xl"
              style={{ background: 'var(--surface-2)', color: 'var(--brand)' }}>
              <Icon className="h-5 w-5" />
            </span>
            <h2 className="text-base font-bold group-hover:underline">{t(title)}</h2>
            <p className="mt-1 text-sm leading-relaxed" style={{ color: 'var(--text-muted)' }}>{t(desc)}</p>
          </Link>
        ))}
      </div>
    </div>
  )
}
