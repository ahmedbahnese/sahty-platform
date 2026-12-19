import { useEffect, useRef, useState } from 'react'
import { useLanguage } from '../contexts/LanguageContext'
import {
  MIN_DOB, MAX_AGE, todayIso, calcAge, validateDob, validateAge,
  approxBirthYear, approxDobFromAge, formatDobDisplay,
} from '../lib/dateFormat'

// خانة سن / تاريخ ميلاد متزامنة: اكتب السن يدويًا أو اختر تاريخ الميلاد
// من التقويم فيُحسب السن تلقائيًا. التقويم ميلادي دائمًا.
// mode='dob': value/onChange على date_of_birth (YYYY-MM-DD) كما هو في الباك-إند.
// mode='age': value/onChange على السن نفسه (لخانات سن فقط كبنك الدم).
export default function AgeDobField({
  value, onChange, mode = 'dob', id, required = false,
  minAge = 0, maxAge = MAX_AGE, inputClassName = '',
}) {
  const { t } = useLanguage()
  const [ageText, setAgeText] = useState('')
  const [dobText, setDobText] = useState('')
  const [approx, setApprox] = useState(false)
  const [error, setError] = useState('')
  const lastEmitted = useRef(undefined)
  const emit = (v) => { lastEmitted.current = v; onChange(v) }

  // مزامنة من القيمة الخارجية (تحميل ملف/فرد قائم أو إعادة ضبط النموذج)
  useEffect(() => {
    if (value === lastEmitted.current) return // قيمة منّا إحنا — ما نمسحش حالة التقريبي
    if (mode === 'age') {
      setAgeText(value === '' || value === null || value === undefined ? '' : String(value))
      return
    }
    setDobText(value || '')
    const age = value ? calcAge(value) : null
    setAgeText(age === null ? '' : String(age))
    setApprox(false)
  }, [value, mode])

  const handleDob = (next) => {
    setDobText(next)
    setApprox(false)
    const err = validateDob(next)
    setError(err || '')
    if (err) return
    const age = next ? calcAge(next) : null
    setAgeText(age === null ? '' : String(age))
    if (mode === 'age') emit(age === null ? '' : String(age))
    else emit(next)
  }

  const handleAge = (next) => {
    setAgeText(next)
    if (next === '') {
      setError('')
      setApprox(false)
      setDobText('')
      emit('')
      return
    }
    const err = validateAge(next) ||
      (Number(next) < minAge || Number(next) > maxAge
        ? 'اكتب سنًا صحيحًا بين {min} و{max}' : null)
    if (err) {
      setError(err)
      return
    }
    setError('')
    if (mode === 'age') {
      emit(next)
      return
    }
    // سن وحده: تاريخ تقريبي أول السنة، مُعلَّم كتقريبي في الواجهة
    const approxDob = approxDobFromAge(next)
    setDobText(approxDob)
    setApprox(true)
    emit(approxDob)
  }

  const baseInput =
    'block w-full rounded-md border border-line bg-surface px-3 py-2 text-sm text-ink ' +
    'focus:outline-none focus:ring-2 focus:ring-brand ' + inputClassName
  const approxYear = approx && ageText !== '' ? approxBirthYear(ageText) : null

  return (
    <div>
      <div className="grid grid-cols-[5.5rem_1fr] gap-2">
        <div>
          <label htmlFor={id ? `${id}-age` : undefined} className="mb-1 block text-xs text-ink-muted">
            {t('السن')}
          </label>
          <input
            id={id ? `${id}-age` : undefined}
            type="number" inputMode="numeric" min={minAge} max={maxAge}
            required={required && mode === 'age'}
            value={ageText} onChange={(e) => handleAge(e.target.value)}
            placeholder="30" className={baseInput}
            aria-invalid={Boolean(error)}
          />
        </div>
        <div>
          <label htmlFor={id} className="mb-1 block text-xs text-ink-muted">
            {t('تاريخ الميلاد (ميلادي)')}
          </label>
          <input
            id={id} name={mode === 'dob' ? 'date_of_birth' : undefined}
            type="date" lang="ar-EG-u-ca-gregory" dir="ltr"
            min={MIN_DOB} max={todayIso()}
            required={required && mode === 'dob'}
            value={dobText} onChange={(e) => handleDob(e.target.value)}
            className={baseInput} aria-invalid={Boolean(error)}
          />
        </div>
      </div>
      {error ? (
        <p className="mt-1 text-xs" style={{ color: 'var(--danger)' }} role="alert">
          {t(error, { min: minAge, max: maxAge })}
        </p>
      ) : approxYear ? (
        <p className="mt-1 text-xs text-ink-muted">
          {t('سنة الميلاد تقريبًا {year} — اختر التاريخ من التقويم لو تعرفه بالضبط', { year: approxYear })}
        </p>
      ) : dobText ? (
        <p className="mt-1 text-xs text-ink-muted" dir="ltr">{formatDobDisplay(dobText)}</p>
      ) : null}
    </div>
  )
}
