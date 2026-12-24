import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ChevronDown, ChevronUp } from 'lucide-react'
import SpecialtyIcon from './SpecialtyIcon'
import { SPECIALTY_CAPSULE_LIMIT, visibleSpecialties } from '../lib/specialtyCapsules'

/**
 * تخصصات كبسولات صغيرة أيقونة واسم كما في صورة أحمد، أول 7
 * وزر «المزيد» يظهر الباقي و«عرض أقل» يطوي. تستعمل في الأطباء
 * (اختيار فلتر) والرئيسية (رابط لصفحة الأطباء بالتخصص).
 */
export default function SpecialtyCapsules({
  items, selected = '', onSelect = null, linkFor = null, t,
}) {
  const [expanded, setExpanded] = useState(false)
  const list = [...new Set((items || []).filter(Boolean))]
  const visible = visibleSpecialties(list, expanded, selected)
  const hiddenCount = list.length - SPECIALTY_CAPSULE_LIMIT

  const capsuleClass = active => [
    'inline-flex min-h-11 items-center gap-2 rounded-full px-4 py-2',
    'text-sm font-extrabold transition hover:-translate-y-0.5',
    active ? 'ring-2 ring-[var(--brand)]' : '',
  ].join(' ')
  const capsuleStyle = {
    background: 'var(--tone-blue-surface)',
    color: 'var(--brand)',
  }

  return (
    <div className="flex flex-wrap items-center gap-2.5">
      {visible.map(name => {
        const content = (
          <>
            <SpecialtyIcon name={name} className="h-5 w-5 shrink-0" />
            <span>{t(name)}</span>
          </>
        )
        return linkFor ? (
          <Link key={name} to={linkFor(name)} title={t(name)}
            className={capsuleClass(selected === name)} style={capsuleStyle}>
            {content}
          </Link>
        ) : (
          <button key={name} type="button" title={t(name)}
            aria-pressed={selected === name}
            onClick={() => onSelect?.(selected === name ? '' : name)}
            className={capsuleClass(selected === name)} style={capsuleStyle}>
            {content}
          </button>
        )
      })}
      {hiddenCount > 0 && (
        <button type="button" aria-expanded={expanded}
          onClick={() => setExpanded(v => !v)}
          className="inline-flex min-h-11 items-center gap-1.5 rounded-full border px-4 py-2 text-sm font-extrabold transition hover:-translate-y-0.5"
          style={{
            borderColor: 'var(--brand)',
            background: 'var(--surface)',
            color: 'var(--brand)',
          }}>
          {expanded ? t('عرض أقل') : t('المزيد ({count})', { count: hiddenCount })}
          {expanded
            ? <ChevronUp className="h-4 w-4" aria-hidden="true" />
            : <ChevronDown className="h-4 w-4" aria-hidden="true" />}
        </button>
      )}
    </div>
  )
}
