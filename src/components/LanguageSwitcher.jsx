import { useState, useEffect, useRef } from 'react'
import { Globe, Check } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'

// مبدّل اللغة: أيقونة كرة أرضية واحدة تفتح قائمة عائمة لاختيار اللغة
// (بدل عرض «ع / EN» بجوار بعض في الهيدر). الألوان من توكينز الثيم فقط،
// فتشتغل في الفاتح والداكن، ونفس الأيقونة في هيدر الموبايل والديسكتوب.
const OPTIONS = [
  { code: 'ar', label: 'العربية' },
  { code: 'en', label: 'English' },
]

export default function LanguageSwitcher() {
  const { lang, setLang, t } = useLanguage()
  const [open, setOpen] = useState(false)
  const wrapperRef = useRef(null)
  const buttonRef = useRef(null)

  // قفل بالضغط بره وبـEscape (الموبايل والديسكتوب)
  useEffect(() => {
    if (!open) return
    const handler = (e) => {
      if (wrapperRef.current && !wrapperRef.current.contains(e.target)) {
        setOpen(false)
      }
    }
    const onKey = (e) => {
      if (e.key === 'Escape') {
        setOpen(false)
        buttonRef.current?.focus()
      }
    }
    document.addEventListener('mousedown', handler)
    document.addEventListener('touchstart', handler)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', handler)
      document.removeEventListener('touchstart', handler)
      document.removeEventListener('keydown', onKey)
    }
  }, [open ])

  const choose = (code) => {
    setLang(code)
    setOpen(false)
    buttonRef.current?.focus()
  }

  return (
    <div ref={wrapperRef} className="relative shrink-0">
      <button
        ref={buttonRef}
        type="button"
        onClick={() => setOpen(value => !value)}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={t('اللغة / Language')}
        title={t('اللغة / Language')}
        className="flex h-11 w-11 items-center justify-center rounded-xl transition-colors hover:bg-(--surface-2)"
        style={{ color: 'var(--text-muted)' }}
      >
        <Globe className="h-5 w-5" aria-hidden="true" />
      </button>

      {open && (
        <div
          role="menu"
          aria-label={t('اللغة / Language')}
          className="absolute z-50 overflow-hidden rounded-xl py-1 shadow-lg"
          style={{
            top: 'calc(100% + 8px)',
            insetInlineEnd: 0,
            width: '11rem',
            maxWidth: 'calc(100vw - 32px)',
            background: 'var(--surface)',
            border: '1px solid var(--border)',
          }}
        >
          {OPTIONS.map(option => {
            const current = lang === option.code
            return (
              <button
                key={option.code}
                type="button"
                role="menuitemradio"
                aria-checked={current}
                onClick={() => choose(option.code)}
                className="flex min-h-11 w-full items-center justify-between gap-2 px-3 py-2.5 text-sm font-bold transition-colors hover:bg-(--surface-2)"
                style={current
                  ? { background: 'var(--surface-2)', color: 'var(--text)' }
                  : { color: 'var(--text-muted)' }}
              >
                <span>{option.label}</span>
                {current && <Check className="h-4 w-4 shrink-0" style={{ color: 'var(--brand)' }} aria-hidden="true" />}
              </button>
            )
          })}
        </div>
      )}
    </div>
  )
}
