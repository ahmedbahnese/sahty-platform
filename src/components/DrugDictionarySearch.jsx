import { useEffect, useRef, useState } from 'react'
import { AlertTriangle, Pill, Search } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'

// قاموس أدوية مصر CC0: بحث debounce 300ms عربي/إنجليزي، اختيار يعرض
// بيانات وسعرًا مرجعيًا وبدائل بنفس المادة، وأسعار صيدليات عند توفرها.
export default function DrugDictionarySearch({ onFreeText }) {
  const { t } = useLanguage()
  const [query, setQuery] = useState('')
  const [results, setResults] = useState([])
  const [selected, setSelected] = useState(null)
  const [alternatives, setAlternatives] = useState([])
  const [loading, setLoading] = useState(false)
  const timer = useRef(null)

  useEffect(() => {
    clearTimeout(timer.current)
    if (query.trim().length < 2) { setResults([]); return undefined }
    timer.current = setTimeout(async () => {
      setLoading(true)
      try {
        const res = await fetch(
          `/api/drugs/search?q=${encodeURIComponent(query.trim())}`)
        const data = await res.json()
        setResults(data.drugs || [])
      } catch { setResults([]) } finally { setLoading(false) }
    }, 300)
    return () => clearTimeout(timer.current)
  }, [query])

  const choose = async (drug) => {
    setSelected(drug)
    setAlternatives([])
    try {
      const res = await fetch(`/api/drugs/${drug.id}/alternatives`)
      const data = await res.json()
      if (res.ok) {
        setSelected(data.drug)
        setAlternatives(data.alternatives || [])
      }
    } catch { /* بيانات البحث تبقى ظاهرة */ }
  }

  const drugLine = (drug) => (
    <>
      <p className="font-bold text-ink">
        {drug.name_ar || drug.name_en}{' '}
        <span dir="ltr" className="text-ink-muted">{drug.name_en}</span>
      </p>
      <p className="text-xs text-ink-muted">
        {t('المادة الفعالة')}: <span dir="ltr">{drug.active_ingredient || '—'}</span>
        {drug.strength ? <> · {t('التركيز')}: <span dir="ltr">{drug.strength}</span></> : null}
        {drug.dosage_form ? <> · {t('الشكل')}: {t(drug.dosage_form)}</> : null}
        {drug.manufacturer ? <> · {t('الشركة')}: <span dir="ltr">{drug.manufacturer}</span></> : null}
      </p>
      <p className="text-xs text-ink-muted">
        {drug.reference_price_egp != null
          ? `${t('السعر المرجعي')}: ${drug.reference_price_egp} ${t('جنيه')} — ${t('سعر الصيدلية هو المعتمد')}`
          : t('السعر يحدد عند الطلب')}
      </p>
      {drug.pharmacy_offers?.map((offer, i) => (
        <p key={i} className="text-xs font-bold text-brand">
          {offer.pharmacy_name}{offer.city ? ` (${offer.city})` : ''}:{' '}
          {offer.price_egp != null ? `${offer.price_egp} ${t('جنيه')}` : t('السعر يحدد عند الطلب')}
          {offer.stock_quantity != null
            ? ` · ${t('المتوفر')}: ${offer.stock_quantity}` : ''}
        </p>
      ))}
      {drug.sensitive && (
        <p className="mt-1 flex items-start gap-1 text-xs font-bold text-amber-700">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          {t(drug.message)}
        </p>
      )}
    </>
  )

  return (
    <section className="mb-5 rounded-2xl border border-line bg-surface-2 p-4">
      <h3 className="flex items-center gap-2 font-black text-ink">
        <Pill className="h-5 w-5 text-brand" /> {t('قاموس أدوية مصر')}
      </h3>
      <div className="relative mt-3">
        <Search className="pointer-events-none absolute start-3 top-3.5 h-4 w-4 text-ink-muted" />
        <input value={query} onChange={(e) => setQuery(e.target.value)}
          placeholder={t('ابحث بالعربي أو الإنجليزية أو المادة الفعالة')}
          aria-label={t('بحث قاموس الأدوية')}
          className="w-full rounded-xl border border-line bg-surface py-3 pe-4 ps-10 text-sm text-ink outline-none focus:border-brand" />
      </div>
      {loading && <p className="mt-2 text-sm text-ink-muted">{t('جاري البحث...')}</p>}
      <div className="mt-3 grid gap-2">
        {results.map((drug) => (
          <button key={drug.id} type="button" onClick={() => choose(drug)}
            className="rounded-xl border border-line bg-surface px-3 py-2 text-start">
            {drugLine(drug)}
          </button>
        ))}
        {query.trim().length >= 2 && !loading && results.length === 0 && (
          <p className="text-sm text-ink-muted">{t('لا نتائج في القاموس لهذا البحث')}</p>
        )}
      </div>
      <button type="button"
        onClick={() => onFreeText?.(query)}
        className="mt-3 rounded-xl border border-line bg-surface px-4 py-2 text-sm font-bold text-brand">
        {t('دواء مش في القايمة — كتابة حرة')}
      </button>
      {selected && (
        <div className="mt-4 rounded-2xl border border-brand bg-surface p-4">
          <h4 className="font-black text-ink">{t('الدواء المختار')}</h4>
          <div className="mt-2">{drugLine(selected)}</div>
          <h5 className="mt-4 font-black text-ink">
            {t('بدائل بنفس المادة الفعالة')}
          </h5>
          <p className="text-xs text-ink-muted">
            {t('بدائل بنفس المادة الفعالة لا تعني اعتماد الاستبدال — راجع الصيدلي أو الطبيب.')}
          </p>
          <div className="mt-2 grid gap-2">
            {alternatives.length === 0 && (
              <p className="text-sm text-ink-muted">
                {t('لا بدائل بنفس التركيبة الكاملة في القاموس')}
              </p>
            )}
            {alternatives.map((drug) => (
              <div key={drug.id}
                className="rounded-xl border border-line px-3 py-2">
                {drugLine(drug)}
              </div>
            ))}
          </div>
        </div>
      )}
    </section>
  )
}
