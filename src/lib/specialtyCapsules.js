// كبسولات تخصصات صغيرة: أول 7 كما في صورة أحمد، و«المزيد»
// يظهر الباقي. التخصص المختار لا يختفي لو كان بعد السبعة.
export const SPECIALTY_CAPSULE_LIMIT = 7

export function visibleSpecialties(items, expanded, selected = '') {
  const list = [...new Set((items || []).map(v => String(v || '').trim()).filter(Boolean))]
  if (expanded || list.length <= SPECIALTY_CAPSULE_LIMIT) return list
  const first = list.slice(0, SPECIALTY_CAPSULE_LIMIT)
  if (selected && list.includes(selected) && !first.includes(selected)) {
    return [...first.slice(0, SPECIALTY_CAPSULE_LIMIT - 1), selected]
  }
  return first
}
