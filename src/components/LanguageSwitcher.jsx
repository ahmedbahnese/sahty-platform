import { Globe } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'

// مبدّل اللغة برمز لغة (كرة أرضية) — بدون أعلام دول
export default function LanguageSwitcher({ compact = false }) {
  const { lang, setLang, t } = useLanguage()
  const base = 'flex items-center gap-1.5 rounded-lg px-2 py-1.5 text-xs font-bold transition'
  return (
    <div className="flex items-center gap-0.5 rounded-xl border border-slate-200 bg-slate-50 p-0.5 dark:border-slate-700 dark:bg-slate-800"
      role="group" aria-label={t('اللغة / Language')}>
      <Globe className="h-4 w-4 mx-1 text-slate-500" aria-hidden="true" />
      <button type="button" onClick={() => setLang('ar')} aria-pressed={lang === 'ar'} title={t('العربية')}
        className={`${base} ${lang === 'ar' ? 'bg-white text-slate-900 shadow-sm dark:bg-slate-900 dark:text-white' : 'text-slate-500 hover:text-slate-800 dark:text-slate-400'}`}>
        <span>{compact ? 'ع' : t('عربي')}</span>
      </button>
      <button type="button" onClick={() => setLang('en')} aria-pressed={lang === 'en'} title="English"
        className={`${base} ${lang === 'en' ? 'bg-white text-slate-900 shadow-sm dark:bg-slate-900 dark:text-white' : 'text-slate-500 hover:text-slate-800 dark:text-slate-400'}`}>
        <span>EN</span>
      </button>
    </div>
  )
}
