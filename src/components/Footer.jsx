import { Link } from 'react-router-dom'
import { Phone, Mail, MapPin, Facebook, Siren } from 'lucide-react'
import { useSettings, DEFAULT_SETTINGS } from '../contexts/SettingsContext'
import { useLanguage } from '../contexts/LanguageContext'
import { useAuth } from '../contexts/AuthContext'
import { normalizeFacebookUrl } from '../lib/socialLinks'

// فوتر سطر واحد (مواصفة الواجهة بند 10): روابط قانونية + رقم الطوارئ +
// بيانات التواصل مرة واحدة. حُذف تكرار «خدماتنا» والروابط السريعة لأن كل
// وجهة موصولة من مكان آخر: الرئيسية/الأطباء/الخدمات/الطوارئ من الهيدر
// والبوتوم ناف، الدليل من السايدبار وزر صفحة الخدمات وبطاقة الداشبورد،
// بنك الدم من الرئيسية والخدمات والسايدبار، طلب الأدوية من السايدبار
// وبطاقة الداشبورد (مقيّد بالدور أصلًا). لا لوجو هنا — اسم الموقع نصًا فقط
// حتى لا يتكرر لوجو الهيدر. كل الألوان من متغيرات CSS.
export default function Footer() {
  const { settings, cms } = useSettings()
  const cmsFooter = cms?.footer
  const { t } = useLanguage()
  const { user } = useAuth()
  const siteName = cms?.identity?.site_name || settings.site_name || DEFAULT_SETTINGS.site_name
  const facebookUrl = normalizeFacebookUrl(cmsFooter?.social_facebook ?? settings.social_facebook)
  const contactEmail = cmsFooter?.contact_email || settings.contact_email || DEFAULT_SETTINGS.contact_email
  const contactPhone = cmsFooter?.contact_phone ?? settings.contact_phone
  // سطر المطوّر بصيغة «النص | نص الرابط» — نفصل نص الرابط عن بقية السطر.
  const developerParts = (cmsFooter?.developer || settings.footer_developer || DEFAULT_SETTINGS.footer_developer).split('|').map((s) => s.trim())
  const developerName = developerParts[0] || DEFAULT_SETTINGS.footer_developer
  const developerLinkText = developerParts[1] || 'تواصل مع المطور'
  const linkClass = 'inline-flex min-h-11 items-center gap-1.5 whitespace-nowrap px-1 transition-colors hover:opacity-80'
  return (
    <footer
      className="border-t pb-[calc(5rem+env(safe-area-inset-bottom))] lg:pb-0"
      style={{ background: 'var(--surface)', borderColor: 'var(--border)', color: 'var(--text-muted)' }}
    >
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-center gap-x-3 gap-y-1.5 px-4 py-3 text-[13px] sm:px-6 lg:px-8">
        <span className="font-bold" style={{ color: 'var(--text)' }}>{t(siteName)}</span>
        <span>{t(cmsFooter?.copyright || settings.footer_copyright || DEFAULT_SETTINGS.footer_copyright)}</span>
        {(cmsFooter?.legal_links?.filter((l) => l.visible) || [
          { label: 'سياسة الخصوصية', link: '/privacy' },
          { label: 'الشروط والأحكام', link: '/terms' },
        ]).map((l) => (
          <Link key={l.link + l.label} to={l.link} className={linkClass}>{t(l.label)}</Link>
        ))}
        {(cmsFooter?.links || []).filter((l) => l.visible
          && !(user?.user_type === 'nurse'
            && ['/doctors', '/medical-record', '/directory', '/hospitals'].includes(l.link))
          && !(user?.user_type === 'doctor'
            && ['/doctors', '/medical-record'].includes(l.link)))
          .map((l) => (
          <Link key={l.link + l.label} to={l.link} className={linkClass}>{t(l.label)}</Link>
        ))}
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
          {t(cmsFooter?.address || settings.footer_address || DEFAULT_SETTINGS.footer_address)}
        </span>
        {[['X', cmsFooter?.social_x], ['Instagram', cmsFooter?.social_instagram],
          ['YouTube', cmsFooter?.social_youtube], ['WhatsApp', cmsFooter?.social_whatsapp]]
          .filter(([, url]) => url).map(([label, url]) => (
            <a key={label} href={url} target="_blank" rel="noopener noreferrer" className={`${linkClass} font-bold`} aria-label={label}>{label}</a>
          ))}
        <a href={facebookUrl} target="_blank" rel="noopener noreferrer" className={`${linkClass} min-w-11 justify-center`} aria-label={t('صفحة صحتي على فيسبوك')}>
          <Facebook className="h-4 w-4" />
        </a>
        <span className="whitespace-nowrap text-xs">
          {t(developerName)} |{' '}
          <a href={`mailto:${contactEmail}`} className="inline-flex min-h-11 items-center px-1 transition-colors hover:opacity-80" style={{ color: 'var(--brand)' }}>
            {t(developerLinkText)}
          </a>
        </span>
      </div>
    </footer>
  )
}
