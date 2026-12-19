import test from 'node:test'
import assert from 'node:assert/strict'
import {
  MAX_SAVED_SCROLL_POSITIONS,
  getScrollAction,
  parseScrollPositions,
  rememberScrollPosition,
  serializeScrollPositions,
} from '../src/lib/scrollRestoration.js'

const location = (pathname, overrides = {}) => ({
  pathname,
  search: '',
  hash: '',
  key: `${pathname}-key`,
  ...overrides,
})

test('a fresh navigation to another page starts at the top', () => {
  assert.deepEqual(
    getScrollAction(location('/doctors'), location('/directory'), 'PUSH', new Map()),
    { type: 'top' },
  )
  assert.deepEqual(
    getScrollAction(location('/doctors'), location('/directory'), 'REPLACE', new Map()),
    { type: 'top' },
  )
})

test('back and forward restore the saved position for that history entry', () => {
  const positions = new Map([['/doctors-key', { x: 0, y: 1840 }]])
  assert.deepEqual(
    getScrollAction(location('/directory'), location('/doctors'), 'POP', positions),
    { type: 'restore', position: { x: 0, y: 1840 } },
  )
})

test('a saved POP position wins over jumping to the hash element again', () => {
  const target = location('/directory', { hash: '#results' })
  const positions = new Map([[target.key, { x: 0, y: 920 }]])
  assert.deepEqual(
    getScrollAction(location('/doctors'), target, 'POP', positions),
    { type: 'restore', position: { x: 0, y: 920 } },
  )
})

test('hash navigation goes to its element on the same or another page', () => {
  assert.deepEqual(
    getScrollAction(
      location('/directory'),
      location('/directory', { hash: '#results' }),
      'PUSH',
      new Map(),
    ),
    { type: 'anchor' },
  )
  assert.deepEqual(
    getScrollAction(
      location('/doctors'),
      location('/directory', { hash: '#results' }),
      'PUSH',
      new Map(),
    ),
    { type: 'anchor' },
  )
})

test('search-only tab and filter changes do not jump', () => {
  assert.deepEqual(
    getScrollAction(
      location('/medication-orders', { search: '?status=all' }),
      location('/medication-orders', { search: '?status=ready', key: 'ready-key' }),
      'PUSH',
      new Map(),
    ),
    { type: 'none' },
  )
  assert.deepEqual(
    getScrollAction(
      location('/medication-orders', { search: '?status=all' }),
      location('/medication-orders', { search: '?status=ready', key: 'ready-key' }),
      'REPLACE',
      new Map(),
    ),
    { type: 'none' },
  )
})

test('clicking the exact current page again starts it at the top', () => {
  assert.deepEqual(
    getScrollAction(location('/directory'), location('/directory', { key: 'again' }), 'PUSH', new Map()),
    { type: 'top' },
  )
})

test('saved positions are validated, pruned, and round-tripped without the default key', () => {
  const positions = new Map()
  rememberScrollPosition(positions, 'default', { x: 0, y: 10 })
  for (let index = 0; index < MAX_SAVED_SCROLL_POSITIONS + 5; index += 1) {
    rememberScrollPosition(positions, `key-${index}`, { x: 0, y: index })
  }
  rememberScrollPosition(positions, 'invalid', { x: 0, y: -1 })

  assert.equal(positions.size, MAX_SAVED_SCROLL_POSITIONS)
  assert.equal(positions.has('key-0'), false)

  const restored = parseScrollPositions(serializeScrollPositions(positions))
  assert.equal(restored.has('default'), false)
  assert.deepEqual(restored.get(`key-${MAX_SAVED_SCROLL_POSITIONS + 4}`), {
    x: 0,
    y: MAX_SAVED_SCROLL_POSITIONS + 4,
  })
  assert.deepEqual(parseScrollPositions('{not-json'), new Map())
  assert.deepEqual(
    parseScrollPositions(JSON.stringify({ good: { x: 0, y: 42 }, bad: { x: 'no', y: 1 } })),
    new Map([['good', { x: 0, y: 42 }]]),
  )
})
