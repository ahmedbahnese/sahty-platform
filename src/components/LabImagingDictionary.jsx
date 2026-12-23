import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { AlertTriangle, FlaskConical, ScanLine } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'
import DictionaryAutocomplete from './orders/DictionaryAutocomplete'
import {
  bodyPartLabel, imagingPreparation, labCategoryLabel, labPreparation,
  modalityLabel, sampleLabel,
} from '../lib/dictionaryOrders'

// أسئلة عنصر واحد من exam_questions الحالي — exam_id=0 هو احتياطي
// الكتابة الحرة (صبغة بلا فحص قاموس / أدوية حالية للتحليل الحر).
// gender/age يصفّيان الأسئلة المشروطة (حمل/تخدير) عند معرفتهما.
export async function getQuestionsForExam(kind, examId, {
  gender = '', age = null, contrast = null, signal = undefined,
} = {}) {
  const params = new URLSearchParams({
    kind, exam_id: String(examId ?? 0),
  })
  if (gender) params.set('gender', gender)
  if (age != null && age !== '') params.set('age', String(age))
  if (contrast != null) params.set('contrast', contrast ? '1' : '0')
  const res = await fetch(`/api/exam-questions?${params}`, { signal })
  if (!res.ok) return []
  const data = await res.json().catch(() => ({}))
  return data.questions || []
}

export const answerKey = (examId, questionId) =>
  `${examId ?? 0}:${questionId}`

// payload الإجابات: القديم {questionId: answer} يبقى كما هو،
// والجديد يربط كل إجابة بعنصرها (exam_id + اسم العنصر).
export const answersPayload = (answers, items = []) => {
  const nameByExam = new Map((items || []).map((item) => [
    String(item.examId ?? item.exam_id ?? item.test_id ?? 0),
    item.name_ar || item.name || '',
  ]))
  return Object.entries(answers || {})
    .filter(([, value]) => value !== '' && value != null)
    .map(([key, answer]) => {
      const [examId, questionId] = String(key).includes(':')
        ? String(key).split(':') : [null, key]
      return {
        question_id: Number(questionId),
        answer: String(answer),
        ...(examId != null ? {
          exam_id: Number(examId),
          item_id: Number(examId) || null,
          item_name: nameByExam.get(String(examId)) || '',
        } : {}),
      }
    })
}

// بحث قاموس تحاليل/أشعة بالمكوّن المشترك — توافق مع الاستدعاءات
// القديمة (onChoose/onFreeText) وكارت مختار بزر تغيير.
export function DictionarySearch({ kind, onChoose, onFreeText }) {
  const { t } = useLanguage()
  const [selected, setSelected] = useState(null)
  const isLab = kind === 'lab'

  const fetchItems = useCallback(async (query, signal) => {
    const path = isLab ? '/api/lab-tests/search' : '/api/imaging/search'
    const res = await fetch(
      `${path}?q=${encodeURIComponent(query)}`, { signal })
    if (!res.ok) throw new Error('dictionary search failed')
    const data = await res.json()
    return isLab ? (data.tests || []) : (data.exams || [])
  }, [isLab])

  const badges = (row) => (isLab
    ? [t(labCategoryLabel(row.category)),
      `${t('العينة')}: ${t(sampleLabel(row.sample_type))}`,
      labPreparation(row).text]
    : [t(modalityLabel(row.modality)),
      t(bodyPartLabel(row.body_part)),
      { label: row.uses_contrast ? t('بصبغة') : t('بدون صبغة'),
        tone: row.uses_contrast ? 'warning' : 'brand' },
      t(imagingPreparation(row).text)])

  return (
    <section className="mb-4 rounded-2xl border border-line bg-surface-2 p-4">
      <h3 className="mb-3 flex items-center gap-2 font-black text-ink">
        {isLab
          ? <FlaskConical className="h-5 w-5 text-brand" />
          : <ScanLine className="h-5 w-5 text-brand" />}
        {isLab ? t('قاموس التحاليل') : t('قاموس الأشعة')}
      </h3>
      <DictionaryAutocomplete
        label={isLab ? 'ابحث عن تحليل' : 'ابحث عن فحص أشعة'}
        placeholder={isLab
          ? 'ابحث عن تحليل بالعربي أو الإنجليزية'
          : 'ابحث عن فحص أشعة بالعربي أو الإنجليزية'}
        fetchItems={fetchItems}
        getBadges={badges}
        selected={selected}
        selectedTitle={isLab ? 'التحليل المختار' : 'الفحص المختار'}
        onChangeSelected={() => setSelected(null)}
        onSelect={(row) => { setSelected(row); onChoose?.(row) }}
        onFreeText={(text) => onFreeText?.(text)}
        renderSelected={(row) => (
          <div className="mt-2 min-w-0">
            <p className="font-bold text-ink">
              {row.name_ar}{' '}
              <span dir="ltr" className="text-ink-muted">{row.name_en}</span>
            </p>
            <p className="mt-1 flex flex-wrap gap-1 text-xs text-ink-muted">
              {badges(row).map((badge, i) => (
                <span key={i}
                  className="rounded-full bg-surface-2 px-2 py-0.5 font-bold">
                  {typeof badge === 'string' ? badge : badge.label}
                </span>
              ))}
            </p>
            {(row.provider_offers || []).map((offer, i) => (
              <p key={i} className="mt-1 text-xs font-bold text-brand">
                {offer.provider_name}
                {offer.city ? ` (${offer.city})` : ''}:{' '}
                {offer.price_egp != null
                  ? `${offer.price_egp} ${t('جنيه')}`
                  : t('السعر يحدد عند الطلب')}
              </p>
            ))}
            <p className="mt-2 text-xs text-ink-muted">
              {t('السعر المعتمد هو سعر الجهة عند تأكيد الطلب')}
            </p>
          </div>
        )} />
    </section>
  )
}

// أسئلة ما قبل الفحص لعنصر أو أكثر: المطلوبة تمنع الإرسال بلا
// إجابة، وإجابة الخطر تحذير أصفر مع بقاء الإرسال متاحًا.
export function ExamQuestionsForm({
  kind, examId = null, items = null, answers, setAnswers,
  patientContext = {}, onQuestionsLoaded = null,
}) {
  const { t } = useLanguage()
  const [byItem, setByItem] = useState({})
  const loadedRef = useRef('')
  const effectiveItems = useMemo(() => {
    if (items?.length) return items
    if (examId) return [{ examId, name: '' }]
    return []
  }, [items, examId])
  const itemsKey = effectiveItems.map((item) =>
    `${item.examId ?? 0}:${item.usesContrast ? 1 : 0}`).join(',')
  const { gender = '', age = null } = patientContext || {}

  useEffect(() => {
    if (!effectiveItems.length) {
      setByItem({}); onQuestionsLoaded?.({})
      return undefined
    }
    const signature = `${kind}|${itemsKey}|${gender}|${age ?? ''}`
    if (loadedRef.current === signature) return undefined
    loadedRef.current = signature
    let alive = true
    Promise.all(effectiveItems.map(async (item) => {
      const questions = await getQuestionsForExam(
        kind, item.examId ?? 0,
        { gender, age, contrast: item.usesContrast ?? null })
        .catch(() => [])
      return [String(item.examId ?? 0), questions]
    })).then((entries) => {
      if (!alive) return
      const map = Object.fromEntries(entries)
      setByItem(map)
      onQuestionsLoaded?.(map)
    })
    return () => { alive = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [kind, itemsKey, gender, age])

  const groups = effectiveItems
    .map((item) => ({
      item, questions: byItem[String(item.examId ?? 0)] || [],
    }))
    .filter((group) => group.questions.length)
  if (!groups.length) return null

  const valueOf = (examIdValue, question) => (
    answers[answerKey(examIdValue, question.id)]
    ?? answers[question.id] ?? '')
  const set = (examIdValue, question, value) => setAnswers((prev) => ({
    ...prev, [answerKey(examIdValue, question.id)]: value,
  }))
  const riskGroups = groups.flatMap(({ item, questions }) =>
    questions.filter((q) => {
      const value = String(valueOf(item.examId ?? 0, q)).trim()
      const risk = q.risk_answer || 'نعم'
      return value && (value === risk
        || (risk === 'نعم' && value.toLowerCase() === 'yes'))
        && (q.blocks_booking || q.warning_ar)
    }).map((q) => ({ item, question: q })))

  return (
    <section className="mb-4 rounded-2xl border border-line bg-surface-2 p-4">
      <h3 className="font-black text-ink">{t('أسئلة ما قبل الفحص')}</h3>
      {groups.map(({ item, questions }) => (
        <div key={String(item.examId ?? 0)} className="mt-3">
          {item.name && (
            <h4 className="mb-2 text-sm font-black text-brand">
              {item.name}
            </h4>
          )}
          <div className="grid gap-3">
            {questions.map((q) => {
              const value = valueOf(item.examId ?? 0, q)
              return (
                <div key={q.id} className="min-w-0">
                  <label className="mb-1 block text-sm font-medium text-ink">
                    {q.question_ar}{q.required ? ' *' : ''}
                  </label>
                  {q.answer_type === 'choice' && q.options?.length ? (
                    <div className="flex flex-wrap gap-2"
                      role="group" aria-label={q.question_ar}>
                      {q.options.map((option) => (
                        <button key={option} type="button"
                          onClick={() => set(item.examId ?? 0, q, option)}
                          aria-pressed={value === option}
                          className={`min-h-11 rounded-full border px-3 py-1 text-sm ${
                            value === option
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
                      value={value}
                      onChange={(e) => set(
                        item.examId ?? 0, q, e.target.value)}
                      aria-label={q.question_ar}
                      className="min-h-11 w-full min-w-0 rounded-xl border border-line bg-surface px-3 py-2 text-sm text-ink outline-none focus:border-brand" />
                  )}
                </div>
              )
            })}
          </div>
        </div>
      ))}
      {riskGroups.length > 0 && (
        <div role="alert"
          className="mt-3 rounded-xl border border-line bg-warning-surface p-3 text-sm font-bold text-warning">
          {riskGroups.map(({ item, question }) => (
            <p key={`${item.examId}-${question.id}`}
              className="flex items-start gap-1.5">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>
                {item.name ? `${item.name}: ` : ''}
                {question.warning_ar
                  || t('إجابتك تحتاج مراجعة الجهة قبل تأكيد الموعد — يمكنك إرسال الطلب وستتواصل الجهة معك')}
              </span>
            </p>
          ))}
          <p className="mt-1">
            {t('يمكنك إرسال الطلب الآن — التأكيد النهائي بعد مراجعة الجهة')}
          </p>
        </div>
      )}
    </section>
  )
}

// أول سؤال مطلوب بلا إجابة (لمنع الإرسال برسالة واضحة).
export function firstMissingQuestion(items, questionsByItem, answers) {
  for (const item of items || []) {
    const examId = item.examId ?? item.exam_id ?? item.test_id ?? 0
    for (const q of questionsByItem?.[String(examId)] || []) {
      if (!q.required) continue
      const value = answers[answerKey(examId, q.id)] ?? answers[q.id]
      if (!String(value || '').trim()) {
        return { item, question: q }
      }
    }
  }
  return null
}

// إجابات محفوظة في تفاصيل الطلب عند المريض والجهة مع اسم العنصر.
export function ExamAnswersView({ answers }) {
  const { t } = useLanguage()
  if (!answers?.length) return null
  return (
    <div className="mb-3 rounded-xl border border-line bg-surface-2 p-3">
      <h4 className="mb-1.5 text-xs font-semibold text-ink">
        {t('إجابات أسئلة ما قبل الفحص')}
      </h4>
      <ul className="grid gap-1 text-xs text-ink">
        {answers.map((answer) => (
          <li key={answer.id} className="min-w-0">
            {answer.item_name_snapshot && (
              <b>{answer.item_name_snapshot}: </b>
            )}
            {answer.question_text_snapshot} — <b>{answer.answer}</b>
            {answer.review_status === 'needs_review' && (
              <span className="ms-1 rounded-full bg-warning-surface px-2 py-0.5 font-bold text-warning">
                {t('يحتاج مراجعة الجهة')}
              </span>
            )}
          </li>
        ))}
      </ul>
    </div>
  )
}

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
            className="mt-2 min-h-11 rounded-lg border border-line bg-surface px-3 py-1 text-xs font-bold text-brand">
            {t('فتح ملف التعليمات')}
          </button>
        )}
      </div>
    )
  }
  return null
}
