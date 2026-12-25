import { Link } from 'react-router-dom'
import { ChevronLeft, Stethoscope } from 'lucide-react'

// الجزء الأول: أعلى الرئيسية — اسم «صحتي» ضخم متصل الحروف على خلفية
// داكنة سادة من لون العلامة، وكارت طبيب حقيقي (أول طبيب من نفس بيانات
// قسم «أطباء على المنصة») يغطي جزءًا من الاسم، وأربع حقائق حقيقية في
// الأركان، وشريط أخير رفيع فيه زر واحد «ابدأ الآن».
// إن لم تصل بيانات طبيب بعد لا يُعرض أي كارت وهمي؛ يبقى الاسم والزر فقط.
// الحركة الوحيدة: zoom بطيء جدًا للكارت مع التمرير (CSS في App.css)
// ويُوقف تمامًا مع prefers-reduced-motion. لا carousel ولا فيديو ولا
// حركة دخول، ولا صور أو خطوط جديدة.
const CORNER_FACTS = [
  'مساعد ذكي بالكتابة أو الصوت أو صورة',
  'تذكير بمواعيد الأدوية',
  'ملفك الطبي في مكان واحد',
  'في الخطر اتصل بـ 123',
]

export default function HomeHero({ doctor, isAuthenticated, siteName, valueLine, t }) {
  const doctorName = doctor
    ? doctor.full_name || doctor.name || [doctor.first_name, doctor.last_name].filter(Boolean).join(' ') || t('طبيب معتمد')
    : null
  const doctorImage = doctor ? doctor.profile_image || doctor.photo_url || doctor.image_url : null

  return (
    <section className="sahty-home-hero">
      <ul className="sahty-home-hero__facts" aria-label={t('ماذا يقدم صحتي؟')}>
        {CORNER_FACTS.map((fact) => (
          <li key={fact} className="sahty-home-hero__fact">{t(fact)}</li>
        ))}
      </ul>

      <div className="sahty-home-hero__center">
        <h1 className="sahty-home-hero__word">{t(siteName || 'صحتي')}</h1>

        {doctor && (
          <Link to={`/doctors/${doctor.id}`} className="sahty-home-hero__card">
            <span className="sahty-home-hero__card-media">
              {doctorImage ? (
                <img
                  src={doctorImage}
                  alt={doctorName}
                  width="64"
                  height="64"
                  loading="lazy"
                  decoding="async"
                />
              ) : (
                <Stethoscope aria-hidden="true" />
              )}
            </span>
            <span className="sahty-home-hero__card-body">
              <span className="sahty-home-hero__card-name">{doctorName}</span>
              <span className="sahty-home-hero__card-spec">{doctor.specialization || t('طب عام')}</span>
              <span className="sahty-home-hero__card-meta">
                <span aria-hidden="true">★</span>
                <span>{doctor.total_reviews > 0 && doctor.rating ? doctor.rating : t('لا تقييمات بعد')}</span>
                <span className="sahty-home-hero__card-state">
                  {doctor.bookable ? t('متاح للحجز') : t('تواصل مع العيادة')}
                </span>
              </span>
            </span>
            <ChevronLeft className="sahty-home-hero__card-chevron" aria-hidden="true" />
          </Link>
        )}

        {valueLine && <p className="sahty-home-hero__value">{t(valueLine)}</p>}
      </div>

      <div className="sahty-home-hero__bar">
        <Link to={isAuthenticated ? '/dashboard' : '/doctors'} className="sahty-home-hero__cta">
          {t('ابدأ الآن')}
        </Link>
      </div>
    </section>
  )
}
