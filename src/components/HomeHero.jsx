import { Link } from 'react-router-dom'
import { Bot, Building2, FileText, FlaskConical, MapPin, Pill, Scan, Stethoscope } from 'lucide-react'

// المقدمة تشرح استخدامات صحتي في أول 5 ثوانٍ: الاسم كبير، سطر واحد
// واضح، الدليل الطبي لأقرب منشأة، وأزرار خدمات حقيقية مباشرة.
// لا كارت طبيب، ولا تكرار لنفس الخدمات أسفل الصفحة.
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
        <div className="sahty-home-hero__panel">
          <p className="sahty-home-hero__value">
            {t('احجز طبيب، اطلب تحليل وأشعة ودواء، وتابع ملفك الطبي ومساعدك الذكي')}
          </p>
          <Link to="/directory" className="sahty-home-hero__directory">
            <span className="sahty-home-hero__directory-icon">
              <Building2 aria-hidden="true" />
            </span>
            <span className="sahty-home-hero__directory-text">
              <strong>{t('الدليل الطبي')}</strong>
              <small>{t('يوصّلك لأقرب مستشفى أو معمل أو مركز أشعة أو صيدلية ليك')}</small>
            </span>
            <MapPin aria-hidden="true" className="sahty-home-hero__directory-pin" />
          </Link>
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
      </div>
      <div className="sahty-home-hero__bar">
        <Link to={isAuthenticated ? '/dashboard' : '/doctors'} className="sahty-home-hero__cta">
          {t('ابدأ الآن')}
        </Link>
      </div>
    </section>
  )
}
