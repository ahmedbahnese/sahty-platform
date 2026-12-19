import { Link } from 'react-router-dom'
import { Heart, Phone, Mail, MapPin, Facebook } from 'lucide-react'
import { useSettings, DEFAULT_SETTINGS } from '../contexts/SettingsContext'
import { useLanguage } from '../contexts/LanguageContext'

export default function Footer() {
  const { settings } = useSettings()
  const { t } = useLanguage()
  const siteName = settings.site_name || DEFAULT_SETTINGS.site_name
  const facebookUrl = settings.social_facebook || DEFAULT_SETTINGS.social_facebook
  // سطر المطوّر بصيغة «النص | نص الرابط» — نفصل نص الرابط عن بقية السطر.
  const developerParts = (settings.footer_developer || DEFAULT_SETTINGS.footer_developer).split('|').map((s) => s.trim())
  const developerName = developerParts[0] || DEFAULT_SETTINGS.footer_developer
  const developerLinkText = developerParts[1] || 'تواصل مع المطور'
  return (
    <footer className="bg-gray-900 pb-[calc(5rem+env(safe-area-inset-bottom))] text-white lg:pb-0">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-12">
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-8">
          {/* معلومات الشركة */}
          <div className="space-y-4">
            <div className="flex items-center space-x-2 rtl:space-x-reverse">
              <Heart className="h-8 w-8 text-blue-400" />
              <span className="text-xl font-bold">{t(siteName)}</span>
            </div>
            <p className="text-gray-300 text-sm leading-relaxed">
              {t(settings.footer_about || DEFAULT_SETTINGS.footer_about)}
            </p>
            <div className="flex space-x-4 rtl:space-x-reverse">
              {facebookUrl && (
                <a
                  href={facebookUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="text-gray-400 hover:text-blue-400 transition-colors"
                  aria-label="Facebook"
                >
                  <Facebook className="h-5 w-5" />
                </a>
              )}
              <a
                href="mailto:saheaty@gmail.com"
                className="text-gray-400 hover:text-blue-400 transition-colors"
                aria-label="saheaty@gmail.com"
              >
                <Mail className="h-5 w-5" />
              </a>
            </div>
          </div>

          {/* روابط سريعة */}
          <div className="space-y-4">
            <h3 className="text-lg font-semibold">{t('روابط سريعة')}</h3>
            <ul className="space-y-2">
              <li>
                <Link to="/" className="text-gray-300 hover:text-white transition-colors">
                  {t('الرئيسية')}
                </Link>
              </li>
              <li>
                <Link to="/doctors" className="text-gray-300 hover:text-white transition-colors">
                  {t('الأطباء')}
                </Link>
              </li>
              <li>
                <Link to="/hospitals" className="text-gray-300 hover:text-white transition-colors">
                  {t('الدليل الطبي')}
                </Link>
              </li>
              <li>
                <Link to="/services" className="text-gray-300 hover:text-white transition-colors">
                  {t('الخدمات')}
                </Link>
              </li>
              <li>
                <Link to="/blood-bank" className="text-gray-300 hover:text-white transition-colors">
                  {t('بنك الدم')}
                </Link>
              </li>
              <li>
                <Link to="/emergency" className="text-gray-300 hover:text-white transition-colors">
                  {t('الطوارئ')}
                </Link>
              </li>
              <li>
                <Link to="/medication-orders" className="text-gray-300 hover:text-white transition-colors">
                  {t('طلب الأدوية')}
                </Link>
              </li>
            </ul>
          </div>

          {/* الخدمات */}
          <div className="space-y-4">
            <h3 className="text-lg font-semibold">{t('خدماتنا')}</h3>
            <ul className="space-y-2 text-gray-300">
              <li>{t('حجز المواعيد الطبية')}</li>
              <li>{t('الاستشارات الطبية عن بُعد')}</li>
              <li>{t('إدارة الأدوية والتذكيرات')}</li>
              <li>{t('بنك الدم الرقمي')}</li>
              <li>{t('خدمات الطوارئ')}</li>
              <li>{t('المتابعة المنزلية')}</li>
            </ul>
          </div>

          {/* معلومات الاتصال */}
          <div className="space-y-4">
            <h3 className="text-lg font-semibold">{t('تواصل معنا')}</h3>
            <div className="space-y-3">
              <div className="flex items-center space-x-3 rtl:space-x-reverse">
                <Phone className="h-5 w-5 text-blue-400" />
                <span className="text-gray-300">{settings.contact_phone || DEFAULT_SETTINGS.contact_phone}</span>
              </div>
              <div className="flex items-center space-x-3 rtl:space-x-reverse">
                <Mail className="h-5 w-5 text-blue-400" />
                <a href="mailto:saheaty@gmail.com" className="text-gray-300 hover:text-white" dir="ltr">saheaty@gmail.com</a>
              </div>
              <div className="flex items-center space-x-3 rtl:space-x-reverse">
                <MapPin className="h-5 w-5 text-blue-400" />
                <span className="text-gray-300">{t(settings.footer_address || DEFAULT_SETTINGS.footer_address)}</span>
              </div>
            </div>
          </div>
        </div>

        {/* خط الفصل */}
        <div className="border-t border-gray-800 mt-8 pt-8">
          <div className="flex flex-col md:flex-row justify-between items-center">
            <div className="text-gray-400 text-sm">
              {t(settings.footer_copyright || DEFAULT_SETTINGS.footer_copyright)}
            </div>
            <div className="flex space-x-6 rtl:space-x-reverse mt-4 md:mt-0">
              <Link to="/privacy" className="text-gray-400 hover:text-white text-sm transition-colors">
                {t('سياسة الخصوصية')}
              </Link>
              <Link to="/terms" className="text-gray-400 hover:text-white text-sm transition-colors">
                {t('شروط الاستخدام')}
              </Link>
            </div>
          </div>
          
          {/* معلومات المطور */}
          <div className="text-center mt-4 pt-4 border-t border-gray-800">
            <p className="text-gray-500 text-xs">
              {t(developerName)} | 
              <a 
                href="mailto:saheaty@gmail.com" 
                className="text-blue-400 hover:text-blue-300 mr-1"
              >
                {t(developerLinkText)}
              </a>
            </p>
          </div>
        </div>
      </div>
    </footer>
  )
}

