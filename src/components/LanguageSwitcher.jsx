import { useLanguage } from '../contexts/LanguageContext'

// أعلام مرسومة SVG مضمّنة (لا إيموجي — إيموجي الأعلام لا يظهر على ويندوز)
function EgyptFlag() {
  return (
    <svg viewBox="0 0 24 16" className="h-4 w-6 shrink-0 rounded-[3px] ring-1 ring-black/10" aria-hidden="true">
      <rect width="24" height="5.34" fill="#CE1126" />
      <rect y="5.34" width="24" height="5.33" fill="#FFFFFF" />
      <rect y="10.67" width="24" height="5.33" fill="#000000" />
      {/* نسر مبسّط في المنتصف */}
      <path d="M12 6.2l1.1 1.6h-2.2zM10.4 9.6h3.2l-.5-1.4h-2.2z" fill="#C09300" />
    </svg>
  )
}

function UsaFlag() {
  const stripes = Array.from({ length: 7 }, (_, i) => i * (16 / 7))
  const stars = []
  for (let row = 0; row < 4; row += 1) {
    for (let col = 0; col < 5; col += 1) {
      stars.push(
        <circle key={`${row}-${col}`} cx={1.2 + col * 2} cy={1.1 + row * 1.9} r="0.55" fill="#FFFFFF" />,
      )
    }
  }
  return (
    <svg viewBox="0 0 24 16" className="h-4 w-6 shrink-0 rounded-[3px] ring-1 ring-black/10" aria-hidden="true">
      <rect width="24" height="16" fill="#FFFFFF" />
      {stripes.map((y) => (
        <rect key={y} y={y} width="24" height={16 / 13} fill="#B22234" />
      ))}
      <rect width="10.5" height={16 * 7 / 13} fill="#3C3B6E" />
      {stars}
    </svg>
  )
}

// مبدّل اللغة: علم مصر للعربي وعلم أمريكا للإنجليزي
export default function LanguageSwitcher({ compact = false }) {
  const { lang, setLang, t } = useLanguage()
  const base =
    'flex items-center gap-1.5 rounded-lg px-2 py-1.5 text-xs font-bold transition'
  return (
    <div
      className="flex items-center gap-0.5 rounded-xl border border-slate-200 bg-slate-50 p-0.5 dark:border-slate-700 dark:bg-slate-800"
      role="group"
      aria-label={t('اللغة / Language')}
    >
      <button
        type="button"
        onClick={() => setLang('ar')}
        aria-pressed={lang === 'ar'}
        title={t('العربية')}
        className={`${base} ${lang === 'ar' ? 'bg-white text-slate-900 shadow-sm dark:bg-slate-900 dark:text-white' : 'text-slate-500 hover:text-slate-800 dark:text-slate-400'}`}
      >
        <EgyptFlag />
        {!compact && <span>{t('عربي')}</span>}
      </button>
      <button
        type="button"
        onClick={() => setLang('en')}
        aria-pressed={lang === 'en'}
        title="English"
        className={`${base} ${lang === 'en' ? 'bg-white text-slate-900 shadow-sm dark:bg-slate-900 dark:text-white' : 'text-slate-500 hover:text-slate-800 dark:text-slate-400'}`}
      >
        <UsaFlag />
        {!compact && <span>EN</span>}
      </button>
    </div>
  )
}
