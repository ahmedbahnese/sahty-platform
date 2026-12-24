import { Fragment } from 'react'
import { formatTime12h, groupByDate } from '../lib/vitalSigns'
import { formatReadingValue } from '../lib/vitalSigns'

/**
 * جدول قراءات واحد بتناسق كتابة واحد — نفس شكل جدول العلامات
 * الحيوية الحالي بالضبط (خط وأحجام ومحاذاة وحدود)، ويستعمل
 * لغازات الدم أيضًا في الملف والأسرة والتقرير وQR والطباعة.
 * التاريخ مرة واحدة rowspan لكل يوم، والوقت 12 ساعة AM/PM.
 * columns: [{ key, label, unit?, align?: 'start'|'center', mono?, small? }]
 */
export default function ReadingTable({
  items, columns, t, fmtDate, renderActions, actionsLabel = 'إجراء',
}) {
  const groups = groupByDate(items)
  return (
    <div className="overflow-x-auto print:overflow-visible">
      <table className="w-full min-w-max border-collapse text-sm print:min-w-0 print:text-xs">
        <thead>
          <tr style={{ background: 'var(--surface-2)', color: 'var(--text)' }}>
            <th className="whitespace-nowrap px-3 py-2.5 text-start font-semibold">{t('التاريخ')}</th>
            <th className="whitespace-nowrap px-3 py-2.5 text-start font-semibold">{t('الوقت')}</th>
            {columns.map(f => (
              <th key={f.key}
                className={`whitespace-nowrap px-3 py-2.5 font-semibold ${f.align === 'start' ? 'text-start' : 'text-center'}`}>
                {f.shortLabel || t(f.label)}{f.unit && !f.shortLabel ? <span className="font-normal" style={{ color: 'var(--text-muted)' }}> ({f.unit})</span> : null}
              </th>
            ))}
            <th className="whitespace-nowrap px-3 py-2.5 text-start font-semibold">{t('ملاحظات')}</th>
            {renderActions && <th className="print:hidden whitespace-nowrap px-3 py-2.5 text-center font-semibold">{t(actionsLabel)}</th>}
          </tr>
        </thead>
        <tbody>
          {groups.map(g => (
            <Fragment key={g.date}>
              {g.readings.map((r, i) => (
                <tr key={r.id ?? `${g.date}-${i}`} style={{ borderBottom: '1px solid var(--border)' }}>
                  {i === 0 && (
                    <td rowSpan={g.readings.length}
                      className="whitespace-nowrap px-3 py-2.5 align-top text-base font-extrabold"
                      style={{
                        color: 'var(--text)', background: 'var(--surface-2)',
                        borderTop: '3px solid var(--brand)',
                      }}>
                      {fmtDate ? (fmtDate(g.date) || g.date) : g.date}
                    </td>
                  )}
                  <td className="whitespace-nowrap px-3 py-2.5">
                    <span className="font-bold" dir="ltr" style={{ color: 'var(--text)' }}>{formatTime12h(r.reading_time)}</span>
                  </td>
                  {columns.map(f => (
                    <td key={f.key}
                      className={`whitespace-nowrap px-3 py-2.5 ${f.align === 'start' ? 'text-start' : 'text-center'} ${f.mono === false ? '' : 'font-mono'} ${f.small ? 'text-xs' : ''} font-medium`}
                      style={{ color: f.small ? 'var(--text-muted)' : 'var(--text)' }}>
                      {formatReadingValue(f, r[f.key])}
                    </td>
                  ))}
                  <td className="whitespace-nowrap px-3 py-2.5 text-xs" style={{ color: 'var(--text-muted)' }}>{r.notes || '—'}</td>
                  {renderActions && <td className="print:hidden whitespace-nowrap px-3 py-2.5">{renderActions(r)}</td>}
                </tr>
              ))}
            </Fragment>
          ))}
        </tbody>
      </table>
    </div>
  )
}
