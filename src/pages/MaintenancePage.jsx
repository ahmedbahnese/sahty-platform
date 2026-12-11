// MaintenancePage — push18 (Part B)
// صفحة الصيانة: تُعرض للزوار وغير المديرين عندما يفعّل المدير وضع الصيانة.
// لا وظيفة أخرى هنا عمداً — المديرون يتجاوزون البوابة أصلاً ولا يحتاجون رابطاً للعودة إلى /admin.

import { Heart, Wrench } from 'lucide-react'
import { useSettings, DEFAULT_SETTINGS } from '../contexts/SettingsContext'
import { useLanguage } from '../contexts/LanguageContext'

export default function MaintenancePage() {
  const { t } = useLanguage()
  const { settings } = useSettings()
  const siteName = settings.site_name || DEFAULT_SETTINGS.site_name
  const message = settings.maintenance_message || DEFAULT_SETTINGS.maintenance_message

  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-slate-50 px-4 py-10">
      <div className="w-full max-w-lg rounded-3xl border border-slate-200 bg-white p-8 text-center shadow-sm sm:p-10">
        <div className="mx-auto mb-5 flex h-16 w-16 items-center justify-center rounded-2xl bg-amber-50 text-amber-600">
          <Wrench className="h-8 w-8" />
        </div>
        <div className="mb-2 flex items-center justify-center gap-2">
          <Heart className="h-6 w-6 text-blue-600" />
          <span className="text-xl font-bold text-gray-900">{t(siteName)}</span>
        </div>
        <h1 className="text-2xl font-extrabold text-gray-900">{t('الموقع تحت الصيانة')}</h1>
        <p className="mt-3 text-base leading-8 text-gray-600">{t(message)}</p>
      </div>
    </div>
  )
}
