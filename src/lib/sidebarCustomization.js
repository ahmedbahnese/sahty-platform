// تخصيص القائمة الجانبية لكل مستخدم ودور: ترتيب ومجموعات (عنوان رئيسي
// تحته عناوين فرعية) وإخفاء/إضافة — بلا حذف أي وظيفة أو صفحة؛ العنصر
// المخفي يبقى متاحًا للإضافة، وحذف مجموعة ينقل عناصرها لمجموعة أخرى.
// التخطيط المحفوظ يُنقّى دائمًا ضد عناصر الدور الحالية: أي عنصر لا
// تسمح به صلاحيات الدور لا يظهر أبدًا حتى لو كان محفوظًا من قبل.

export const DEFAULT_GROUPS = [
  { id: 'main', title: 'الرئيسية' },
  { id: 'care', title: 'صحتي وخدماتي' },
  { id: 'work', title: 'عملي وإدارتي' },
  { id: 'account', title: 'الحساب' },
]

const GROUP_BY_KEY = {
  home: 'main', dashboard: 'main', directory: 'main', doctors: 'main', services: 'main',
  appointments: 'care', 'medical-record': 'care', prescriptions: 'care', medications: 'care',
  'lab-requests': 'care', radiology: 'care', 'family-health': 'care', 'blood-bank': 'care',
  emergency: 'care', 'ai-assistant': 'care', notifications: 'care', 'symptom-checker': 'care',
  nursing: 'care', consultations: 'care', 'medication-orders': 'care',
  'doctor-patients': 'work', users: 'work', reports: 'work',
  settings: 'account', login: 'account', register: 'account',
}

export function defaultGroupForKey(key) {
  if (GROUP_BY_KEY[key]) return GROUP_BY_KEY[key]
  if (key.startsWith('provider')) return 'work'
  return 'main'
}

const clone = (layout) => JSON.parse(JSON.stringify(layout))

export function defaultLayout(allowedKeys) {
  const groups = DEFAULT_GROUPS.map(g => ({ ...g, collapsed: false, items: [] }))
  for (const key of allowedKeys) {
    const group = groups.find(g => g.id === defaultGroupForKey(key)) || groups[0]
    group.items.push(key)
  }
  return { groups: groups.filter(g => g.items.length > 0), hidden: [] }
}

// تنقية تخطيط محفوظ: إسقاط الممنوع/المكرر/التالف، وإضافة أي عنصر جديد
// مسموح به لدوره (غير مخفي) إلى مجموعته الافتراضية حتى لا يختفي بصمت.
export function sanitizeLayout(raw, allowedKeys) {
  const allowed = new Set(allowedKeys)
  if (!raw || !Array.isArray(raw.groups)) return defaultLayout(allowedKeys)
  const seen = new Set()
  const groups = []
  for (const g of raw.groups) {
    if (!g || typeof g.id !== 'string' || !g.id) continue
    if (groups.some(x => x.id === g.id)) continue
    const title = typeof g.title === 'string' && g.title.trim() ? g.title.trim().slice(0, 60) : 'مجموعة'
    const items = []
    for (const key of Array.isArray(g.items) ? g.items : []) {
      if (allowed.has(key) && !seen.has(key)) { seen.add(key); items.push(key) }
    }
    groups.push({ id: g.id.slice(0, 64), title, collapsed: Boolean(g.collapsed), items })
  }
  const hidden = []
  for (const key of Array.isArray(raw.hidden) ? raw.hidden : []) {
    if (allowed.has(key) && !seen.has(key)) { seen.add(key); hidden.push(key) }
  }
  if (groups.length === 0) groups.push({ id: 'main', title: 'الرئيسية', collapsed: false, items: [] })
  for (const key of allowedKeys) {
    if (seen.has(key)) continue
    const wanted = defaultGroupForKey(key)
    let group = groups.find(g => g.id === wanted)
    if (!group) {
      const def = DEFAULT_GROUPS.find(g => g.id === wanted) || DEFAULT_GROUPS[0]
      group = { ...def, collapsed: false, items: [] }
      groups.push(group)
    }
    group.items.push(key)
    seen.add(key)
  }
  return { groups, hidden }
}

function findItem(layout, key) {
  for (const group of layout.groups) {
    const index = group.items.indexOf(key)
    if (index !== -1) return { group, index }
  }
  return null
}

export function moveItem(layout, key, toGroupId, toIndex) {
  const next = clone(layout)
  const from = findItem(next, key)
  const target = next.groups.find(g => g.id === toGroupId)
  if (!from || !target) return layout
  from.group.items.splice(from.index, 1)
  const index = Math.max(0, Math.min(toIndex, target.items.length))
  target.items.splice(index, 0, key)
  next.hidden = next.hidden.filter(k => k !== key)
  return next
}

// أزرار النقل البديلة عن السحب: داخل المجموعة، وعند الحافة يعبر
// للمجموعة المجاورة حتى يصل العنصر لأي مكان بلا سحب.
export function moveItemBy(layout, key, direction) {
  const next = clone(layout)
  const found = findItem(next, key)
  if (!found) return layout
  const { group, index } = found
  const swap = index + direction
  if (swap >= 0 && swap < group.items.length) {
    ;[group.items[index], group.items[swap]] = [group.items[swap], group.items[index]]
    return next
  }
  const groupIndex = next.groups.indexOf(group)
  const neighbor = next.groups[groupIndex + direction]
  if (!neighbor) return layout
  group.items.splice(index, 1)
  if (direction > 0) neighbor.items.unshift(key)
  else neighbor.items.push(key)
  return next
}

export function hideItem(layout, key) {
  const next = clone(layout)
  const found = findItem(next, key)
  if (!found) return layout
  found.group.items.splice(found.index, 1)
  if (!next.hidden.includes(key)) next.hidden.push(key)
  return next
}

export function showItem(layout, key, toGroupId) {
  const next = clone(layout)
  if (findItem(next, key)) return layout
  const target = next.groups.find(g => g.id === toGroupId)
    || next.groups.find(g => g.id === defaultGroupForKey(key))
    || next.groups[0]
  if (!target) return layout
  target.items.push(key)
  next.hidden = next.hidden.filter(k => k !== key)
  return next
}

export function addGroup(layout, title) {
  const clean = typeof title === 'string' ? title.trim().slice(0, 60) : ''
  if (!clean) return layout
  const next = clone(layout)
  let id = `custom-${Date.now().toString(36)}`
  while (next.groups.some(g => g.id === id)) id += 'x'
  next.groups.push({ id, title: clean, collapsed: false, items: [] })
  return next
}

// حذف المجموعة لا يحذف عناصرها: تنتقل لأول مجموعة باقية.
export function removeGroup(layout, groupId) {
  if (layout.groups.length <= 1) return layout
  const next = clone(layout)
  const index = next.groups.findIndex(g => g.id === groupId)
  if (index === -1) return layout
  const [removed] = next.groups.splice(index, 1)
  next.groups[0].items.push(...removed.items)
  return next
}

export function renameGroup(layout, groupId, title) {
  const clean = typeof title === 'string' ? title.trim().slice(0, 60) : ''
  if (!clean) return layout
  const next = clone(layout)
  const group = next.groups.find(g => g.id === groupId)
  if (!group) return layout
  group.title = clean
  return next
}

export function toggleGroup(layout, groupId) {
  const next = clone(layout)
  const group = next.groups.find(g => g.id === groupId)
  if (!group) return layout
  group.collapsed = !group.collapsed
  return next
}

export function moveGroupBy(layout, groupId, direction) {
  const next = clone(layout)
  const index = next.groups.findIndex(g => g.id === groupId)
  const swap = index + direction
  if (index === -1 || swap < 0 || swap >= next.groups.length) return layout
  ;[next.groups[index], next.groups[swap]] = [next.groups[swap], next.groups[index]]
  return next
}

export function moveGroupTo(layout, groupId, toIndex) {
  const next = clone(layout)
  const index = next.groups.findIndex(g => g.id === groupId)
  if (index === -1) return layout
  const [group] = next.groups.splice(index, 1)
  next.groups.splice(Math.max(0, Math.min(toIndex, next.groups.length)), 0, group)
  return next
}
