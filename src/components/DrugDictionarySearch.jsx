import { useCallback, useState } from 'react'
import { AlertTriangle, Pill } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'
import DictionaryAutocomplete from './orders/DictionaryAutocomplete'
import { referenceDose, routeLabel } from '../lib/dictionaryOrders'

// قاموس أدوية مصر CC0 بالمكوّن المشترك: سطران وشارات، سعر مرجعي،
// جرعة مقترحة OTC فقط، وبدائل بنفس المادة عند الاختيار.
export function drugBadges(drug, t, patientContext = {}) {
  const dose = referenceDose(drug, patientContext)
  return [
    drug.strength ? `${t('التركيز')}: ${drug.strength}` : '',
    drug.dosage_form ? t(drug.dosage_form) : '',
    routeLabel(drug.route) ? t(routeLabel(drug.route)) : '',
    dose.suggested ? dose.dose : t('الجرعة حسب الوصفة'),
    drug.reference_price_egp != null
      ? `${t('السعر المرجعي')}: ${drug.reference_price_egp} ${t('جنيه')}`
      : t('السعر يحدد عند الطلب'),
    drug.sensitive
      ? { label: t('دواء حساس للتبديل'), tone: 'warning' } : '',
  ].filter(Boolean)
}

export default function DrugDictionarySearch({ onFreeText, onChoose }) {
  const { t } = useLanguage()
  const [selected, setSelected] = useState(null)
  const [alternatives, setAlternatives] = useState([])

  const fetchItems = useCallback(async (query, signal) => {
    const res = await fetch(
      `/api/drugs/search?q=${encodeURIComponent(query)}`, { signal })
    if (!res.ok) throw new Error('drug search failed')
    const data = await res.json()
    return data.drugs || []
  }, [])

  const choose = async (drug) => {
    setSelected(drug); setAlternatives([])
    onChoose?.(drug)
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
    <div className="min-w-0">
      <p className="font-bold text-ink">
        {drug.name_ar || drug.name_en}{' '}
        <span dir="ltr" className="text-ink-muted">{drug.name_en}</span>
      </p>
      <p className="mt-1 flex flex-wrap gap-1 text-xs text-ink-muted">
        {drugBadges(drug, t).map((badge, i) => (
          <span key={i} className={`rounded-full px-2 py-0.5 font-bold ${
            badge.tone === 'warning'
              ? 'bg-warning-surface text-warning' : 'bg-surface-2'}`}>
            {typeof badge === 'string' ? badge : badge.label}
          </span>
        ))}
      </p>
      <p className="mt-1 text-xs text-ink-muted">
        {t('المادة الفعالة')}:{' '}
        <span dir="ltr">{drug.active_ingredient || '—'}</span>
        {drug.manufacturer
          ? <> · {t('الشركة')}: <span dir="ltr">{drug.manufacturer}</span></>
          : null}
      </p>
      {(drug.pharmacy_offers || []).map((offer, i) => (
        <p key={i} className="text-xs font-bold text-brand">
          {offer.pharmacy_name}{offer.city ? ` (${offer.city})` : ''}:{' '}
          {offer.price_egp != null
            ? `${offer.price_egp} ${t('جنيه')}`
            : t('السعر يحدد عند الطلب')}
          {offer.stock_quantity != null
            ? ` · ${t('المتوفر')}: ${offer.stock_quantity}` : ''}
        </p>
      ))}
      {drug.sensitive && (
        <p className="mt-1 flex items-start gap-1 text-xs font-bold text-warning">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          {t(drug.message)}
        </p>
      )}
    </div>
  )

  return (
    <section className="mb-5 rounded-2xl border border-line bg-surface-2 p-4">
      <h3 className="mb-3 flex items-center gap-2 font-black text-ink">
        <Pill className="h-5 w-5 text-brand" /> {t('قاموس أدوية مصر')}
      </h3>
      <DictionaryAutocomplete
        label="ابحث عن دواء"
        placeholder="ابحث بالعربي أو الإنجليزية أو المادة الفعالة"
        fetchItems={fetchItems}
        getPrimary={(drug) => drug.name_ar || drug.name_en}
        getSecondary={(drug) => drug.name_en}
        getBadges={(drug) => drugBadges(drug, t)}
        selected={selected}
        selectedTitle="الدواء المختار"
        onChangeSelected={() => { setSelected(null); setAlternatives([]) }}
        onSelect={choose}
        onFreeText={(text) => onFreeText?.(text)}
        freeTextLabel="دواء مش في القايمة — كتابة حرة"
        renderSelected={(drug) => (
          <div className="mt-2">
            {drugLine(drug)}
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
              {alternatives.map((alt) => (
                <div key={alt.id}
                  className="rounded-xl border border-line px-3 py-2">
                  {drugLine(alt)}
                </div>
              ))}
            </div>
          </div>
        )} />
    </section>
  )
}
