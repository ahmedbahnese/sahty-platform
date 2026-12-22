import { useEffect, useRef, useState } from 'react'
import { AlertTriangle, FlaskConical, ScanLine, Search } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'

// قاموس تحاليل/أشعة: بحث debounce 300ms عربي/إنجليزي، اختيار يعرض
// العينة/التصنيف أو التقنية/العضو والتحضير والمدة عند توفرها فقط،
// وأسعار الجهات المعتمدة، وزر كتابة حرة بلا إجبار على اختيار.
export function DictionarySearch({ kind, onChoose, onFreeText }) {
  const { t } = useLanguage()
  const [query, setQuery] = useState('')
  const [results, setResults] = useState([])
  const [selected, setSelected] = useState(null)
  const [loading, setLoading] = useState(false)
  const timer = useRef(null)
  const isLab = kind === 'lab'

  useEffect(() => {
    clearTimeout(timer.current)
    if (query.trim().length < 2) { setResults([]); return undefined }
    timer.current = setTimeout(async () => {
      setLoading(true)
      try {
        const path = isLab ? '/api/lab-tests/search' : '/api/imaging/search'
        const res = await fetch(`${path}?q=${encodeURIComponent(query.trim())}`)
        const data = await res.json()
        setResults(isLab ? (data.tests || []) : (data.exams || []))
      } catch { setResults([]) } finally { setLoading(false) }
    }, 300)
    return () => clearTimeout(timer.current)
  }, [query, isLab])

  const line = (row) => (
    <>
      <p className="font-bold text-ink">
        {row.name_ar}{' '}
        <span dir="ltr" className="text-ink-muted">{row.name_en}</span>
      </p>
      <p className="text-xs text-ink-muted">
        {isLab
          ? <>{t('العينة')}: {t(row.sample_type || '—')} · {t('التصنيف')}: {t(row.category || '—')}
            {row.turnaround_hours != null
              ? <> · {t('مدة النتيجة')}: {row.turnaround_hours} {t('ساعة')}</> : null}</>
          : <>{t('نوع الفحص')}: {t(row.modality || '—')} · {t('العضو')}: {t(row.body_part || '—')}
            {row.uses_contrast ? <> · {t('بصبغة')}</> : null}
            {row.duration_minutes != null
              ? <> · {t('المدة')}: {row.duration_minutes} {t('دقيقة')}</> : null}</>}
      </p>
      {row.preparation && (
        <p className="mt-1 text-xs text-amber-700">
          {t('تعليمات مبدئية — التعليمات النهائية بتيجي من المركز')}: {row.preparation}
        </p>
      )}
      {row.provider_offers?.map((offer, i) => (
        <p key={i} className="text-xs font-bold text-brand">
          {offer.provider_name}{offer.city ? ` (${offer.city})` : ''}:{' '}
          {offer.price_egp != null
            ? `${offer.price_egp} ${t('جنيه')}` : t('السعر يحدد عند الطلب')}
        </p>
      ))}
    </>
  )

  return (
    <section className="mb-4 rounded-2xl border border-line bg-surface-2 p-4">
      <h3 className="flex items-center gap-2 font-black text-ink">
        {isLab
          ? <FlaskConical className="h-5 w-5 text-brand" />
          : <ScanLine className="h-5 w-5 text-brand" />}
        {isLab ? t('قاموس التحاليل') : t('قاموس الأشعة')}
      </h3>
      <div className="relative mt-3">
        <Search className="pointer-events-none absolute start-3 top-3.5 h-4 w-4 text-ink-muted" />
        <input value={query} onChange={(e) => setQuery(e.target.value)}
          placeholder={isLab
            ? t('ابحث عن تحليل بالعربي أو الإنجليزية')
            : t('ابحث عن فحص أشعة بالعربي أو الإنجليزية')}
          aria-label={isLab ? t('بحث قاموس التحاليل') : t('بحث قاموس الأشعة')}
          className="w-full rounded-xl border border-line bg-surface py-3 pe-4 ps-10 text-sm text-ink outline-none focus:border-brand" />
      </div>
      {loading && <p className="mt-2 text-sm text-ink-muted">{t('جاري البحث...')}</p>}
      <div className="mt-3 grid gap-2">
        {results.map((row) => (
          <button key={row.id} type="button"
            onClick={() => { setSelected(row); onChoose?.(row) }}
            className="rounded-xl border border-line bg-surface px-3 py-2 text-start">
            {line(row)}
          </button>
        ))}
        {query.trim().length >= 2 && !loading && results.length === 0 && (
          <p className="text-sm text-ink-muted">{t('لا نتائج في القاموس لهذا البحث')}</p>
        )}
      </div>
      <button type="button" onClick={() => onFreeText?.(query)}
        className="mt-3 rounded-xl border border-line bg-surface px-4 py-2 text-sm font-bold text-brand">
        {t('مش موجود في القائمة — كتابة حرة')}
      </button>
      {selected && (
        <div className="mt-4 rounded-2xl border border-brand bg-surface p-4">
          <h4 className="font-black text-ink">
            {isLab ? t('التحليل المختار') : t('الفحص المختار')}
          </h4>
          <div className="mt-2">{line(selected)}</div>
          <p className="mt-2 text-xs text-ink-muted">
            {t('السعر المعتمد هو سعر الجهة عند تأكيد الطلب')}
          </p>
        </div>
      )}
    </section>
  )
}

// أسئلة ما قبل الفحص بعد اختيار الفحص وقبل إرسال الطلب؛ المطلوبة
// تمنع الإرسال بدون إجابة، وإجابة تحتاج مراجعة تظهر رسالتها.
export function ExamQuestionsForm({ kind, examId, answers, setAnswers }) {
  const { t } = useLanguage()
  const [questions, setQuestions] = useState([])

  useEffect(() => {
    if (!examId) { setQuestions([]); return undefined }
    let alive = true
    fetch(`/api/exam-questions?kind=${kind}&exam_id=${examId}`)
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => { if (alive) setQuestions(data?.questions || []) })
      .catch(() => { if (alive) setQuestions([]) })
    return () => { alive = false }
  }, [kind, examId])

  if (!examId || questions.length === 0) return null
  const needsReview = questions.some(
    (q) => q.blocks_booking && answers[q.id] === 'نعم')
  const set = (id, value) => setAnswers((prev) => ({ ...prev, [id]: value }))

  return (
    <section className="mb-4 rounded-2xl border border-line bg-surface-2 p-4">
      <h3 className="font-black text-ink">{t('أسئلة ما قبل الفحص')}</h3>
      <div className="mt-3 grid gap-3">
        {questions.map((q) => (
          <div key={q.id}>
            <label className="mb-1 block text-sm font-medium text-ink">
              {q.question_ar}{q.required ? ' *' : ''}
            </label>
            {q.answer_type === 'choice' && q.options?.length ? (
              <div className="flex flex-wrap gap-2">
                {q.options.map((option) => (
                  <button key={option} type="button"
                    onClick={() => set(q.id, option)}
                    aria-pressed={answers[q.id] === option}
                    className={`rounded-full border px-3 py-1 text-sm ${
                      answers[q.id] === option
                        ? 'border-brand bg-brand text-brand-contrast'
                        : 'border-line bg-surface text-ink'}`}>
                    {t(option)}
                  </button>
                ))}
              </div>
            ) : (
              <input
                type={q.answer_type === 'number' ? 'number' : 'text'}
                required={q.required}
                value={answers[q.id] || ''}
                onChange={(e) => set(q.id, e.target.value)}
                className="w-full rounded-xl border border-line bg-surface px-3 py-2 text-sm text-ink outline-none focus:border-brand" />
            )}
          </div>
        ))}
      </div>
      {needsReview && (
        <p className="mt-3 flex items-start gap-1 text-sm font-bold text-amber-700">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          {t('إجابتك تحتاج مراجعة المركز قبل تأكيد الموعد — لن يصدر تأكيد تلقائي')}
        </p>
      )}
    </section>
  )
}

export const answersPayload = (answers) => Object.entries(answers || {})
  .filter(([, value]) => value !== '' && value != null)
  .map(([questionId, answer]) => ({
    question_id: Number(questionId), answer: String(answer),
  }))

// تعليمات المركز النهائية وحدها بعد إرسالها؛ قبلها المبدئية بلافتتها.
export function RequestInstructionsView({ request, token }) {
  const { t } = useLanguage()
  const final = request?.final_instruction
  const openDocument = async (documentId) => {
    const res = await fetch(
      `/api/medical-documents/${documentId}/access?action=preview`,
      { headers: { Authorization: `Bearer ${token}` } })
    const data = await res.json().catch(() => ({}))
    if (res.ok && data.url) window.open(data.url, '_blank', 'noopener')
  }
  if (final) {
    return (
      <div className="mb-3 rounded-xl border border-line bg-success-surface p-3">
        <h4 className="mb-1.5 text-xs font-semibold text-success">
          {t('تعليمات المركز النهائية')}
          {final.center_name ? ` — ${final.center_name}` : ''}
        </h4>
        {final.text && <p className="whitespace-pre-line text-xs text-success">{final.text}</p>}
        {final.document_id && (
          <button type="button" onClick={() => openDocument(final.document_id)}
            className="mt-2 rounded-lg border border-line bg-surface px-3 py-1 text-xs font-bold text-brand">
            {t('فتح ملف التعليمات')}
          </button>
        )}
      </div>
    )
  }
  return null
}
