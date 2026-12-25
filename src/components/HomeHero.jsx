import { Link } from 'react-router-dom'
import { Bot, FileText, FlaskConical, Pill, Scan, Stethoscope } from 'lucide-react'

// المقدمة تشرح استخدامات صحتي في أول 5 ثوانٍ: الاسم كبير، سطر واحد
// واضح، وأزرار خدمات حقيقية مباشرة. لا كارت طبيب في المقدمة.
const SERVICES = [
  { icon: Stethoscope, label: 'احجز طبيب', link: '/doctors' },
  { icon: FlaskConical, label: 'اطلب تحليل', link: '/orders/new/lab' },
  { icon: Scan, label: 'اطلب أشعة', link: '/orders/new/radiology' },
  { icon: Pill, label: 'اطلب دواء', link: '/orders/new/pharmacy' },
  { icon: FileText, label: 'ملفك الطبي', link: '/medical-record' },
  { icon: Bot, label: 'مساعدك الذكي', link: '/ai-assistant' },
]

export default function HomeHero({ isAuthenticated, siteName, t }) {
  return (
    <section className="sahty-home-hero">
      <div className="sahty-home-hero__center">
        <h1 className="sahty-home-hero__word">{t(siteName || 'صحتي')}</h1>
        <p className="sahty-home-hero__value">
          {t('احجز طبيب، اطلب تحليل وأشعة ودواء، وتابع ملفك الطبي ومساعدك الذكي')}
        </p>
        <nav className="sahty-home-hero__services" aria-label={t('خدمات صحتي')}>
          {SERVICES.map((service) => {
            const Icon = service.icon
            return (
              <Link key={service.link} to={service.link} className="sahty-home-hero__service">
                <Icon aria-hidden="true" />
                <span>{t(service.label)}</span>
              </Link>
            )
          })}
        </nav>
      </div>
      <div className="sahty-home-hero__bar">
        <Link to={isAuthenticated ? '/dashboard' : '/doctors'} className="sahty-home-hero__cta">
          {t('ابدأ الآن')}
        </Link>
      </div>
    </section>
  )
}
