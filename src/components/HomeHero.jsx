import { Link } from 'react-router-dom'
import { Bot, Building2, FileText, FlaskConical, House, MapPin, Pill, QrCode, Scan, Stethoscope, Users } from 'lucide-react'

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

export default function HomeHero({ siteName, t }) {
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
          <div className="sahty-home-hero__highlights">
            <Link to="/family-health" className="sahty-home-hero__directory sahty-home-hero__highlight">
              <span className="sahty-home-hero__directory-icon">
                <Users aria-hidden="true" />
              </span>
              <span className="sahty-home-hero__directory-text">
                <strong>{t('أفراد أسرتك')}</strong>
                <small>{t('ضيف أفراد أسرتك ولكل فرد ملفه الطبي')}</small>
              </span>
            </Link>
            <Link to="/emergency" className="sahty-home-hero__directory sahty-home-hero__highlight">
              <span className="sahty-home-hero__directory-icon">
                <QrCode aria-hidden="true" />
              </span>
              <span className="sahty-home-hero__directory-text">
                <strong>{t('كارت الطوارئ')}</strong>
                <small>{t('كارت الطوارئ يفتح ملفك الطبي وقت الحاجة')}</small>
              </span>
            </Link>
          </div>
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
          <Link to="/orders/new/home_care" className="sahty-home-hero__directory">
            <span className="sahty-home-hero__directory-icon">
              <House aria-hidden="true" />
            </span>
            <span className="sahty-home-hero__directory-text">
              <strong>{t('الزيارات المنزلية')}</strong>
              <small>{t('اطلب تمريضًا خاصًا أو خدمة رعاية في البيت')}</small>
            </span>
            <MapPin aria-hidden="true" className="sahty-home-hero__directory-pin" />
          </Link>
        </div>
      </div>
    </section>
  )
}
