import test from 'node:test'
import assert from 'node:assert/strict'
import {
  addGroup, defaultLayout, hideItem, moveGroupBy, moveItem, moveItemBy,
  removeGroup, renameGroup, sanitizeLayout, showItem, toggleGroup,
} from '../src/lib/sidebarCustomization.js'

const KEYS = ['dashboard', 'directory', 'doctors', 'appointments', 'medical-record', 'settings']
const allItems = (layout) => layout.groups.flatMap(g => g.items)

test('default layout groups items under main headings, nothing lost', () => {
  const layout = defaultLayout(KEYS)
  assert.deepEqual([...allItems(layout)].sort(), [...KEYS].sort())
  assert.ok(layout.groups.length >= 3)
  assert.equal(layout.hidden.length, 0)
})

test('sanitize drops forbidden/duplicate keys and appends new allowed ones', () => {
  const saved = {
    groups: [{ id: 'main', title: 'قائمتي', collapsed: true, items: ['doctors', 'admin-only', 'doctors', 'dashboard'] }],
    hidden: ['settings', 'not-a-key'],
  }
  const layout = sanitizeLayout(saved, KEYS)
  assert.ok(!allItems(layout).includes('admin-only'))
  assert.equal(allItems(layout).filter(k => k === 'doctors').length, 1)
  assert.deepEqual(layout.hidden, ['settings'])
  // عناصر مسموحة جديدة غير محفوظة لا تختفي
  for (const key of KEYS) assert.ok(allItems(layout).includes(key) || layout.hidden.includes(key))
  assert.equal(layout.groups[0].collapsed, true)
})

test('sanitize survives garbage', () => {
  for (const raw of [null, 42, {}, { groups: 'x' }, { groups: [null, { id: 1 }] }]) {
    const layout = sanitizeLayout(raw, KEYS)
    assert.deepEqual([...allItems(layout)].sort(), [...KEYS].sort())
  }
})

test('move item across groups and by buttons across group edges', () => {
  let layout = defaultLayout(KEYS)
  layout = moveItem(layout, 'doctors', 'care', 0)
  assert.equal(layout.groups.find(g => g.id === 'care').items[0], 'doctors')
  const before = allItems(layout)
  layout = moveItemBy(layout, 'doctors', -1) // حافة مجموعة: يعبر للسابقة
  assert.deepEqual([...allItems(layout)].sort(), [...before].sort())
  assert.notEqual(layout.groups.find(g => g.id === 'care').items[0], 'doctors')
})

test('hide removes from menu only; show adds it back', () => {
  let layout = hideItem(defaultLayout(KEYS), 'doctors')
  assert.ok(!allItems(layout).includes('doctors'))
  assert.deepEqual(layout.hidden, ['doctors'])
  layout = showItem(layout, 'doctors')
  assert.ok(allItems(layout).includes('doctors'))
  assert.equal(layout.hidden.length, 0)
})

test('add/rename/collapse/reorder groups; deleting a group keeps its items', () => {
  let layout = addGroup(defaultLayout(KEYS), 'مهماتي')
  const custom = layout.groups[layout.groups.length - 1]
  layout = moveItem(layout, 'appointments', custom.id, 0)
  layout = renameGroup(layout, custom.id, 'يومي')
  layout = toggleGroup(layout, custom.id)
  assert.equal(layout.groups.find(g => g.id === custom.id).title, 'يومي')
  assert.equal(layout.groups.find(g => g.id === custom.id).collapsed, true)
  layout = moveGroupBy(layout, custom.id, -1)
  layout = removeGroup(layout, custom.id)
  assert.ok(allItems(layout).includes('appointments'))
  assert.deepEqual([...allItems(layout)].sort(), [...KEYS].sort())
  // آخر مجموعة لا تُحذف
  const single = { groups: [{ id: 'main', title: 'x', collapsed: false, items: KEYS }], hidden: [] }
  assert.equal(removeGroup(single, 'main'), single)
})
