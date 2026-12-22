import { useState } from 'react'
import { Pill, Search, ExternalLink, AlertTriangle } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'
import DrugDictionarySearch from './DrugDictionarySearch'

// الأدوية وبدائلها وتفاعل الأدوية وتوزيع الأدوية ونصائح حولها:
// بحث في نشرة FDA DailyMed/openFDA القائمة — بدائل بنفس المادة
// الفعالة كمعلومة لا كقرار استبدال، وتفاعلات وتوزيع/حفظ ونصائح
// للمريض من النشرة، بلا جرعات مخترعة ومع تنبيه الصيدلي/الطبيب.
const SECTIONS = [
  ['boxed_warning', 'تحذير مؤطر'],
  ['indications', 'الاستخدامات المذكورة في النشرة'],
  ['contraindications', 'موانع الاستعمال'],
  ['warnings', 'التحذيرات والاحتياطات'],
  ['drug_interactions', 'تفاعل الأدوية'],
  ['adverse_reactions', 'الآثار الجانبية المذكورة'],
  ['pregnancy', 'الحمل'],
  ['distribution', 'توزيع الدواء وحفظه'],
  ['patient_tips', 'نصائح حول الدواء'],
]

export default function DrugInfoPanel() {
  const { t } = useLanguage()
  const [name, setName] = useState('')
  const [info, setInfo] = useState(null)
  const [loading, setLoading] = useState(false)
  const [egypt, setEgypt] = useState(null)

  const search = async () => {
    const query = name.trim()
    if (!query) return
    setLoading(true); setInfo(null); setEgypt(null)
    // بحث أدوية مصر بالاسم التجاري عربي/إنجليزي أو المادة الفعالة
    try {
      const token0 = localStorage.getItem('token')
      const r0 = await fetch(`/api/ai/egypt-drugs?name=${encodeURIComponent(query)}`, {
        headers: token0 ? { Authorization: `Bearer ${token0}` } : {},
      })
      const d0 = await r0.json().catch(() => null)
      if (r0.ok && d0?.success) setEgypt(d0)
    } catch { /* بحث مصر اختياري لا يوقف نشرة FDA */ }
    try {
      const token = localStorage.getItem('token')
      const response = await fetch(`/api/ai/drug-info?name=${encodeURIComponent(query)}`, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      })
      const data = await response.json().catch(() => ({}))
      if (!response.ok) {
        setInfo({ success: false, error: data.message || data.error || t('تعذر جلب معلومات الدواء حالياً.') })
      } else {
        setInfo(data)
      }
    } catch {
      setInfo({ success: false, error: t('حدث خطأ في الاتصال — تأكد من الإنترنت وحاول مرة أخرى.') })
    } finally { setLoading(false) }
  }

  return (
    <div className="mx-auto w-full max-w-7xl px-4 py-6 sm:px-6 lg:px-8">
      <div className="rounded-3xl border p-5 shadow-sm"
        style={{ background: 'var(--surface)', borderColor: 'var(--border)', color: 'var(--text)' }}>
        <h2 className="flex items-center gap-2 text-lg font-black">
          <Pill className="h-6 w-6" style={{ color: 'var(--brand)' }} />
          {t('الأدوية وبدائلها وتفاعل الأدوية وتوزيع الأدوية ونصائح حولها')}
        </h2>
        <p className="mt-2 text-sm" style={{ color: 'var(--text-muted)' }}>
          {t('اكتب اسم الدواء بالعربي أو الإنجليزية: هنبحث عنه في أدوية مصر وبدائله بنفس المادة الفعالة، ونشرح نشرته بعربي مصري بسيط — بلا جرعات موصوفة، والبديل معلومة لا قرار استبدال: راجع الصيدلي أو الطبيب قبل أي تغيير.')}
        </p>
        <div className="mt-4">
          <DrugDictionarySearch onFreeText={(value) => setName(value)} />
        </div>
        <div className="mt-4 flex gap-2">
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && search()}
            placeholder={t('مثال: بنادول أو metformin أو المادة الفعالة')}
            className="min-w-0 flex-1 rounded-xl border px-4 py-3 text-sm"
            style={{ borderColor: 'var(--border)', background: 'var(--surface-2)', color: 'var(--text)' }}
            aria-label={t('اسم الدواء')}
          />
          <button type="button" onClick={search} disabled={loading || !name.trim()}
            className="flex shrink-0 items-center gap-2 rounded-xl px-5 py-3 text-sm font-bold disabled:opacity-50"
            style={{ background: 'var(--brand)', color: 'var(--brand-contrast)' }}>
            <Search className="h-4 w-4" />
            {loading ? t('جاري البحث...') : t('بحث')}
          </button>
        </div>

        {egypt?.found && (
          <div className="mt-5 space-y-4">
            <div className="rounded-2xl border p-4" style={{ borderColor: 'var(--border)', background: 'var(--surface-2)' }}>
              <h4 className="font-black">{t('في مصر: أدوية مطابقة لبحثك')}</h4>
              <div className="mt-2 space-y-2">
                {egypt.matches.map((m, i) => (
                  <div key={i} className="rounded-xl border px-3 py-2 text-sm" style={{ borderColor: 'var(--border)', background: 'var(--surface)' }}>
                    <p className="font-bold">{m.name_ar || m.name_en} <span dir="ltr" style={{ color: 'var(--text-muted)' }}>{m.name_en}</span></p>
                    <p className="text-xs" style={{ color: 'var(--text-muted)' }}>
                      {t('المادة الفعالة')}: <span dir="ltr">{m.scientific || '—'}</span>
                      {m.manufacturer ? <> · {t('الشركة')}: <span dir="ltr">{m.manufacturer}</span></> : null}
                      {m.route ? <> · {t('طريقة الاستخدام')}: <span dir="ltr">{m.route}</span></> : null}
                    </p>
                  </div>
                ))}
              </div>
              {egypt.same_scientific?.length > 0 && (
                <>
                  <h5 className="mt-4 font-black">{t('أدوية بنفس المادة الفعالة في مصر (مثائل محتملة)')}</h5>
                  <div className="mt-2 flex flex-wrap gap-2">
                    {egypt.same_scientific.map((m, i) => (
                      <button key={i} type="button" onClick={() => setName(m.name_en)}
                        className="rounded-full border px-3 py-1.5 text-sm font-bold transition active:scale-95"
                        style={{ borderColor: 'var(--border)', background: 'var(--surface)', color: 'var(--brand)' }}>
                        {m.name_ar || m.name_en}
                      </button>
                    ))}
                  </div>
                </>
              )}
              <p className="mt-3 text-xs leading-5" style={{ color: 'var(--text-muted)' }}>
                {t(egypt.source?.note)} {t('المصدر')}: {egypt.source?.name} —{' '}
                <a className="font-bold underline" style={{ color: 'var(--brand)' }} href={egypt.source?.eda_registered_url} target="_blank" rel="noreferrer">{t('تحقق من التسجيل في هيئة الدواء')}</a>
                {' · '}
                <a className="font-bold underline" style={{ color: 'var(--brand)' }} href={egypt.source?.eda_similars_url} target="_blank" rel="noreferrer">{t('مثيل وبديل — هيئة الدواء')}</a>
              </p>
            </div>
          </div>
        )}

        {info && (
          info.success === false ? (
            <p className="mt-4 text-sm font-semibold" role="alert" style={{ color: 'var(--danger, #dc2626)' }}>{t(info.error)}</p>
          ) : info.found === false ? (
            <div className="mt-4 rounded-2xl border p-4 text-sm" style={{ borderColor: 'var(--border)', background: 'var(--surface-2)' }}>
              <p>{t(info.message)}</p>
              <p className="mt-2 text-xs" style={{ color: 'var(--text-muted)' }}>
                {t('المصدر')}: {info.source?.name} —{' '}
                <a className="font-bold underline" style={{ color: 'var(--brand)' }} href={info.source?.url} target="_blank" rel="noreferrer">
                  {t('فتح المصدر')} <ExternalLink className="inline h-3 w-3" />
                </a>
              </p>
            </div>
          ) : (
            <div className="mt-5 space-y-4">
              <div>
                <h3 className="text-xl font-black" dir="ltr">
                  {info.brand_name || info.generic_name}
                  {info.generic_name && info.brand_name ? ` (${info.generic_name})` : ''}
                </h3>
                {info.manufacturer && <p className="text-xs" dir="ltr" style={{ color: 'var(--text-muted)' }}>{info.manufacturer}</p>}
                {(info.dosage_forms?.length > 0 || info.routes?.length > 0 || info.pharm_classes?.length > 0) && (
                  <p className="mt-1 text-sm" dir="ltr" style={{ color: 'var(--text-muted)' }}>
                    {[...(info.dosage_forms || []), ...(info.routes || []), ...(info.pharm_classes || [])].join(' · ')}
                  </p>
                )}
              </div>

              <div className="rounded-2xl border p-4" style={{ borderColor: 'var(--border)', background: 'var(--surface-2)' }}>
                <h4 className="font-black">{t('بدائل بنفس المادة الفعالة')}</h4>
                {info.alternatives?.length ? (
                  <div className="mt-2 flex flex-wrap gap-2" dir="ltr">
                    {info.alternatives.map((brand) => (
                      <button key={brand} type="button"
                        onClick={() => { setName(brand) }}
                        className="rounded-full border px-3 py-1.5 text-sm font-bold transition active:scale-95"
                        style={{ borderColor: 'var(--border)', background: 'var(--surface)', color: 'var(--brand)' }}>
                        {brand}
                      </button>
                    ))}
                  </div>
                ) : (
                  <p className="mt-1 text-sm" style={{ color: 'var(--text-muted)' }}>
                    {t('لا بدائل تجارية أخرى ظاهرة في نشرات openFDA لنفس المادة الفعالة — اسأل الصيدلي عن المتاح في مصر.')}
                  </p>
                )}
                <p className="mt-2 flex items-start gap-1.5 text-xs font-semibold" style={{ color: 'var(--warning, #b45309)' }}>
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                  {t('البديل بنفس المادة الفعالة لا يعني الاستبدال من نفسك — التركيز والشكل والحالة تختلف، فراجع الصيدلي أو الطبيب قبل أي تغيير أو إيقاف.')}
                </p>
              </div>

              {info.egyptian_explanation && (
                <section className="rounded-2xl border p-4" style={{ borderColor: 'var(--brand)', background: 'var(--surface-2)' }}>
                  <h4 className="font-black">{t('الشرح بالعربي المصري البسيط')}</h4>
                  <p className="mt-1 whitespace-pre-wrap text-sm leading-7">{info.egyptian_explanation}</p>
                </section>
              )}
              <details>
                <summary className="cursor-pointer text-sm font-bold" style={{ color: 'var(--brand)' }}>{t('نص النشرة الأصلي بالإنجليزية (لمن يريد التفاصيل)')}</summary>
                <div className="mt-3 space-y-4">
              {SECTIONS.filter(([key]) => info.sections?.[key]).map(([key, label]) => (
                <section key={key} className="rounded-2xl border p-4" style={{ borderColor: 'var(--border)' }}>
                  <h4 className="font-black">{t(label)}</h4>
                  <p className="mt-1 whitespace-pre-wrap text-sm leading-6" dir="ltr" style={{ color: 'var(--text-muted)' }}>
                    {info.sections[key].text}
                  </p>
                  {info.sections[key].truncated && (
                    <p className="mt-1 text-xs" style={{ color: 'var(--text-muted)' }}>{t('نص مختصر — النص الكامل في رابط المصدر.')}</p>
                  )}
                </section>
              ))}
                </div>
              </details>

              <p className="text-sm font-semibold" style={{ color: 'var(--warning, #b45309)' }}>{t(info.disclaimer)}</p>
              <p className="text-xs" style={{ color: 'var(--text-muted)' }}>
                {t('المصدر')}: {info.source?.name} —{' '}
                <a className="font-bold underline" style={{ color: 'var(--brand)' }} href={info.source?.url} target="_blank" rel="noreferrer">
                  {t('نشرة الدواء الكاملة')} <ExternalLink className="inline h-3 w-3" />
                </a>
              </p>
            </div>
          )
        )}
      </div>
    </div>
  )
}
