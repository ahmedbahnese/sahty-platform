import { Globe } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'

// مبدّل اللغة برمز لغة (كرة أرضية) — بدون أعلام دول
// compact (هيدر الموبايل): نفس الزرين بحجم أصغر حتى يسع الهيدر 390px
export default function LanguageSwitcher({ compact = false }) {
  const { lang, setLang, t } = useLanguage()
  const base = compact
    ? 'flex h-7 items-center rounded-lg px-1.5 text-[11px] font-bold transition'
    : 'flex items-center gap-1.5 rounded-lg px-2 py-1.5 text-xs font-bold transition'
  const active = 'shadow-sm'
  return (
    <div className="flex shrink-0 items-center gap-0.5 rounded-xl p-0.5"
      style={{ border: '1px solid var(--border)', background: 'var(--surface-2)' }}
      role="group" aria-label={t('اللغة / Language')}>
      <Globe className={compact ? 'mx-0.5 h-4 w-4' : 'mx-1 h-4 w-4'} style={{ color: 'var(--text-muted)' }} aria-hidden="true" />
      <button type="button" onClick={() => setLang('ar')} aria-pressed={lang === 'ar'} title={t('العربية')}
        className={`${base} ${lang === 'ar' ? active : ''}`}
        style={lang === 'ar'
          ? { background: 'var(--surface)', color: 'var(--text)' }
          : { color: 'var(--text-muted)' }}>
        <span>{compact ? 'ع' : t('عربي')}</span>
      </button>
      <button type="button" onClick={() => setLang('en')} aria-pressed={lang === 'en'} title="English"
        className={`${base} ${lang === 'en' ? active : ''}`}
        style={lang === 'en'
          ? { background: 'var(--surface)', color: 'var(--text)' }
          : { color: 'var(--text-muted)' }}>
        <span>EN</span>
      </button>
    </div>
  )
}
