import { Link } from 'react-router-dom'
import { Phone, Mail, MapPin, Facebook, Siren } from 'lucide-react'
import { useSettings, DEFAULT_SETTINGS } from '../contexts/SettingsContext'
import { useLanguage } from '../contexts/LanguageContext'

// فوتر سطر واحد (مواصفة الواجهة بند 10): روابط قانونية + رقم الطوارئ +
// بيانات التواصل مرة واحدة. حُذف تكرار «خدماتنا» والروابط السريعة لأن كل
// وجهة موصولة من مكان آخر: الرئيسية/الأطباء/الخدمات/الطوارئ من الهيدر
// والبوتوم ناف، الدليل من السايدبار وزر صفحة الخدمات وبطاقة الداشبورد،
// بنك الدم من الرئيسية والخدمات والسايدبار، طلب الأدوية من السايدبار
// وبطاقة الداشبورد (مقيّد بالدور أصلًا). لا لوجو هنا — اسم الموقع نصًا فقط
// حتى لا يتكرر لوجو الهيدر. كل الألوان من متغيرات CSS.
export default function Footer() {
  const { settings } = useSettings()
  const { t } = useLanguage()
  const siteName = settings.site_name || DEFAULT_SETTINGS.site_name
  const facebookUrl = settings.social_facebook || DEFAULT_SETTINGS.social_facebook
  const contactEmail = settings.contact_email || DEFAULT_SETTINGS.contact_email
  const contactPhone = settings.contact_phone || DEFAULT_SETTINGS.contact_phone
  // سطر المطوّر بصيغة «النص | نص الرابط» — نفصل نص الرابط عن بقية السطر.
  const developerParts = (settings.footer_developer || DEFAULT_SETTINGS.footer_developer).split('|').map((s) => s.trim())
  const developerName = developerParts[0] || DEFAULT_SETTINGS.footer_developer
  const developerLinkText = developerParts[1] || 'تواصل مع المطور'
  const linkClass = 'inline-flex items-center gap-1.5 whitespace-nowrap transition-colors hover:opacity-80'
  return (
    <footer
      className="border-t pb-[calc(5rem+env(safe-area-inset-bottom))] lg:pb-0"
      style={{ background: 'var(--surface)', borderColor: 'var(--border)', color: 'var(--text-muted)' }}
    >
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-center gap-x-3 gap-y-1.5 px-4 py-3 text-[13px] sm:px-6 lg:px-8">
        <span className="font-bold" style={{ color: 'var(--text)' }}>{t(siteName)}</span>
        <span>{t(settings.footer_copyright || DEFAULT_SETTINGS.footer_copyright)}</span>
        <Link to="/privacy" className={linkClass}>{t('سياسة الخصوصية')}</Link>
        <Link to="/terms" className={linkClass}>{t('شروط الاستخدام')}</Link>
        <a href="tel:123" className={`${linkClass} font-bold`} style={{ color: 'var(--danger)' }}>
          <Siren className="h-4 w-4" />
          {t('الطوارئ')} <span dir="ltr">123</span>
        </a>
        <a href={`mailto:${contactEmail}`} className={linkClass} dir="ltr">
          <Mail className="h-4 w-4" />
          {contactEmail}
        </a>
        {contactPhone && (
          <a href={`tel:${contactPhone}`} className={linkClass} dir="ltr">
            <Phone className="h-4 w-4" />
            {contactPhone}
          </a>
        )}
        <span className={linkClass}>
          <MapPin className="h-4 w-4" />
          {t(settings.footer_address || DEFAULT_SETTINGS.footer_address)}
        </span>
        {facebookUrl && (
          <a href={facebookUrl} target="_blank" rel="noopener noreferrer" className={linkClass} aria-label="Facebook">
            <Facebook className="h-4 w-4" />
          </a>
        )}
        <span className="whitespace-nowrap text-xs">
          {t(developerName)} |{' '}
          <a href={`mailto:${contactEmail}`} className="transition-colors hover:opacity-80" style={{ color: 'var(--brand)' }}>
            {t(developerLinkText)}
          </a>
        </span>
      </div>
    </footer>
  )
}
