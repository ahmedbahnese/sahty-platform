import {
  forwardRef, useCallback, useEffect, useId, useImperativeHandle,
  useRef, useState,
} from 'react'
import { AlertTriangle, Check, Search, X } from 'lucide-react'
import { useLanguage } from '../../contexts/LanguageContext'

// DictionaryAutocomplete مشترك لقاموس الطلبات (دواء/تحاليل/أشعة):
// حرفان على الأقل، debounce 250ms، AbortController وآخر بحث فقط
// يظهر، 8 نتائج كحد أقصى في سطرين وشارات، قائمة fixed على الموبايل،
// كيبورد/ماوس/aria كاملة، تحميل/لا نتائج/خطأ، كتابة حرة دائمًا،
// وكارت مختار بزر «تغيير». الألوان من متغيرات الثيم فقط.
const DictionaryAutocomplete = forwardRef(function DictionaryAutocomplete({
  label,
  placeholder,
  fetchItems,
  getKey = (item) => item.id,
  getPrimary = (item) => item.name_ar || item.name || '',
  getSecondary = (item) => item.name_en || '',
  getBadges = () => [],
  onSelect,
  onFreeText,
  freeTextLabel = 'مش موجود — كتابة حرة',
  selected = null,
  selectedTitle = 'المختار',
  renderSelected = null,
  onChangeSelected = null,
  autoFocus = false,
}, ref) {
  const { t } = useLanguage()
  const [query, setQuery] = useState('')
  const [results, setResults] = useState([])
  const [open, setOpen] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(false)
  const [searched, setSearched] = useState(false)
  const [highlight, setHighlight] = useState(-1)
  const [mobileTop, setMobileTop] = useState(null)
  const inputRef = useRef(null)
  const wrapRef = useRef(null)
  const abortRef = useRef(null)
  const seqRef = useRef(0)
  const listId = useId().replace(/:/g, '')
  const inputId = `${listId}-input`

  const focusInput = useCallback(() => {
    wrapRef.current?.scrollIntoView(
      { behavior: 'smooth', block: 'center' })
    // التركيز بعد بدء التمرير حتى لا يقفز الموبايل مرتين
    setTimeout(() => inputRef.current?.focus(), 60)
  }, [])
  useImperativeHandle(ref, () => ({
    focus: focusInput,
    clear: () => { setQuery(''); setResults([]); setOpen(false) },
  }), [focusInput])

  useEffect(() => {
    if (autoFocus) inputRef.current?.focus()
  }, [autoFocus])

  // بحث: debounce 250ms وإلغاء السابق؛ رد قديم لا يطغى على الأحدث
  useEffect(() => {
    const text = query.trim()
    abortRef.current?.abort()
    if (text.length < 2) {
      setResults([]); setLoading(false); setError(false)
      setSearched(false); setHighlight(-1)
      return undefined
    }
    setLoading(true); setError(false)
    const seq = ++seqRef.current
    const timer = setTimeout(async () => {
      const controller = new AbortController()
      abortRef.current = controller
      try {
        const items = await fetchItems(text, controller.signal)
        if (seq !== seqRef.current || controller.signal.aborted) return
        setResults((items || []).slice(0, 8))
        setSearched(true); setHighlight(-1); setOpen(true)
      } catch (err) {
        if (seq !== seqRef.current || err?.name === 'AbortError') return
        setResults([]); setError(true); setSearched(true); setOpen(true)
      } finally {
        if (seq === seqRef.current) setLoading(false)
      }
    }, 250)
    return () => { clearTimeout(timer); abortRef.current?.abort() }
  }, [query, fetchItems])

  // موبايل: القائمة fixed تحت الحقل مباشرة حتى لا تنقصّ داخل درج
  const measure = useCallback(() => {
    if (typeof window === 'undefined' || window.innerWidth >= 640) {
      setMobileTop(null); return
    }
    const rect = inputRef.current?.getBoundingClientRect()
    if (rect) setMobileTop(Math.round(rect.bottom + 4))
  }, [])
  useEffect(() => {
    if (!open) return undefined
    measure()
    window.addEventListener('resize', measure)
    window.addEventListener('scroll', measure, true)
    return () => {
      window.removeEventListener('resize', measure)
      window.removeEventListener('scroll', measure, true)
    }
  }, [open, measure])

  // إغلاق عند الضغط خارج المكوّن
  useEffect(() => {
    if (!open) return undefined
    const onPointer = (event) => {
      if (!wrapRef.current?.contains(event.target)) setOpen(false)
    }
    document.addEventListener('pointerdown', onPointer)
    return () => document.removeEventListener('pointerdown', onPointer)
  }, [open])

  const choose = (item) => {
    setOpen(false); setQuery(''); setResults([]); setHighlight(-1)
    onSelect?.(item)
  }
  const chooseFree = () => {
    const text = query.trim()
    setOpen(false); setQuery(''); setResults([])
    onFreeText?.(text)
  }

  const onKeyDown = (event) => {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault()
      if (!open) { setOpen(true); return }
      const delta = event.key === 'ArrowDown' ? 1 : -1
      setHighlight((prev) => {
        if (!results.length) return -1
        return (prev + delta + results.length) % results.length
      })
    } else if (event.key === 'Enter') {
      if (open && highlight >= 0 && results[highlight]) {
        event.preventDefault()
        choose(results[highlight])
      }
    } else if (event.key === 'Escape') {
      setOpen(false); setHighlight(-1)
    } else if (event.key === 'Home' && open && results.length) {
      event.preventDefault(); setHighlight(0)
    } else if (event.key === 'End' && open && results.length) {
      event.preventDefault(); setHighlight(results.length - 1)
    }
  }

  if (selected) {
    return (
      <div ref={wrapRef}
        className="rounded-2xl border border-brand bg-surface p-4">
        <div className="flex items-start justify-between gap-3">
          <h4 className="flex items-center gap-1.5 font-black text-ink">
            <Check className="h-5 w-5 shrink-0 text-brand" />
            {t(selectedTitle)}
          </h4>
          <button type="button"
            onClick={() => { onChangeSelected?.(); focusInput() }}
            className="min-h-11 shrink-0 rounded-lg border border-line bg-surface-2 px-3 text-sm font-bold text-brand">
            {t('تغيير')}
          </button>
        </div>
        {renderSelected
          ? renderSelected(selected)
          : (
            <p className="mt-2 font-bold text-ink">
              {getPrimary(selected)}{' '}
              <span dir="ltr" className="text-ink-muted">
                {getSecondary(selected)}
              </span>
            </p>
          )}
      </div>
    )
  }

  const showDropdown = open && query.trim().length >= 1
  const dropdownStyle = mobileTop != null
    ? { position: 'fixed', top: mobileTop, insetInline: 12, zIndex: 80 }
    : undefined

  return (
    <div ref={wrapRef} className="relative min-w-0">
      <label htmlFor={inputId}
        className="mb-1 block text-sm font-bold text-ink">
        {t(label)}
      </label>
      <div className="relative">
        <Search aria-hidden="true"
          className="pointer-events-none absolute start-3 top-3.5 h-4 w-4 text-ink-muted" />
        <input id={inputId} ref={inputRef} value={query}
          onChange={(e) => { setQuery(e.target.value); setOpen(true) }}
          onFocus={() => { if (query.trim()) setOpen(true); measure() }}
          onKeyDown={onKeyDown}
          placeholder={t(placeholder)}
          role="combobox" aria-expanded={showDropdown}
          aria-controls={`${listId}-listbox`}
          aria-activedescendant={highlight >= 0
            ? `${listId}-option-${highlight}` : undefined}
          aria-autocomplete="list"
          autoComplete="off"
          className="min-h-11 w-full min-w-0 rounded-xl border border-line bg-surface py-3 pe-10 ps-10 text-sm text-ink outline-none focus:border-brand" />
        {query && (
          <button type="button" aria-label={t('مسح البحث')}
            onClick={() => { setQuery(''); inputRef.current?.focus() }}
            className="absolute end-1 top-1 flex h-9 w-9 items-center justify-center rounded-lg text-ink-muted">
            <X className="h-4 w-4" />
          </button>
        )}
      </div>
      <p aria-live="polite" className="sr-only">
        {loading ? t('جاري البحث...')
          : searched && !results.length && !error
            ? t('لا نتائج في القاموس لهذا البحث')
            : results.length
              ? t('{count} نتيجة', { count: results.length }) : ''}
      </p>
      {showDropdown && (
        <div style={dropdownStyle}
          className="absolute inset-x-0 top-full z-40 mt-1 max-h-[55vh] overflow-y-auto overflow-x-hidden rounded-2xl border border-line bg-surface shadow-lg">
          {loading && (
            <p className="px-3 py-3 text-sm text-ink-muted">
              {t('جاري البحث...')}
            </p>
          )}
          {!loading && error && (
            <p role="alert"
              className="flex items-start gap-1.5 bg-warning-surface px-3 py-3 text-sm font-bold text-warning">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
              {t('تعذر البحث في القاموس الآن — يمكنك الكتابة حرة وإكمال الطلب')}
            </p>
          )}
          {!loading && !error && searched && results.length === 0
            && query.trim().length >= 2 && (
            <p className="px-3 py-3 text-sm text-ink-muted">
              {t('لا نتائج في القاموس لهذا البحث')}
            </p>
          )}
          {query.trim().length < 2 && (
            <p className="px-3 py-3 text-sm text-ink-muted">
              {t('اكتب حرفين على الأقل للبحث في القاموس')}
            </p>
          )}
          <ul id={`${listId}-listbox`} role="listbox"
            aria-label={t(label)} className="grid">
            {results.map((item, index) => (
              <li key={getKey(item)} id={`${listId}-option-${index}`}
                role="option" aria-selected={index === highlight}>
                <button type="button" tabIndex={-1}
                  onMouseEnter={() => setHighlight(index)}
                  onMouseDown={(e) => e.preventDefault()}
                  onClick={() => choose(item)}
                  className={`block min-h-11 w-full min-w-0 px-3 py-2 text-start ${
                    index === highlight ? 'bg-surface-2' : 'bg-surface'}`}>
                  <span className="block truncate font-bold text-ink">
                    {getPrimary(item)}{' '}
                    {getSecondary(item) && (
                      <span dir="ltr" className="font-normal text-ink-muted">
                        {getSecondary(item)}
                      </span>
                    )}
                  </span>
                  <span className="mt-0.5 flex flex-wrap items-center gap-1 text-xs text-ink-muted">
                    {(getBadges(item) || []).filter(Boolean).map(
                      (badge, i) => (
                        <span key={i}
                          className={`rounded-full px-2 py-0.5 font-bold ${
                            badge.tone === 'warning'
                              ? 'bg-warning-surface text-warning'
                              : badge.tone === 'brand'
                                ? 'bg-surface-2 text-brand'
                                : 'bg-surface-2 text-ink-muted'}`}>
                          {typeof badge === 'string' ? badge : badge.label}
                        </span>
                      ))}
                  </span>
                </button>
              </li>
            ))}
          </ul>
          <button type="button"
            onMouseDown={(e) => e.preventDefault()}
            onClick={chooseFree}
            className="min-h-11 w-full border-t border-line bg-surface px-3 py-2 text-start text-sm font-bold text-brand">
            {t(freeTextLabel)}
            {query.trim() ? `: «${query.trim()}»` : ''}
          </button>
        </div>
      )}
      {!showDropdown && (
        <button type="button" onClick={chooseFree}
          className="mt-2 min-h-11 rounded-xl border border-line bg-surface px-4 py-2 text-sm font-bold text-brand">
          {t(freeTextLabel)}
        </button>
      )}
    </div>
  )
})

export default DictionaryAutocomplete
