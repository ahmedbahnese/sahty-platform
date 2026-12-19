export const SCROLL_POSITIONS_STORAGE_KEY = 'sahty-scroll-positions-v1'
export const MAX_SAVED_SCROLL_POSITIONS = 50

function isFiniteNonNegative(value) {
  return Number.isFinite(value) && value >= 0
}

export function normalizeScrollPosition(position) {
  if (!position || typeof position !== 'object') return null
  const x = Number(position.x)
  const y = Number(position.y)
  if (!isFiniteNonNegative(x) || !isFiniteNonNegative(y)) return null
  return { x, y }
}

export function parseScrollPositions(raw) {
  if (!raw) return new Map()

  try {
    const parsed = JSON.parse(raw)
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return new Map()

    const entries = Object.entries(parsed)
      .map(([key, position]) => [key, normalizeScrollPosition(position)])
      .filter(([key, position]) => key && key !== 'default' && position)
      .slice(-MAX_SAVED_SCROLL_POSITIONS)

    return new Map(entries)
  } catch {
    return new Map()
  }
}

export function serializeScrollPositions(positions) {
  const entries = [...positions.entries()]
    .filter(([key, position]) => key && key !== 'default' && normalizeScrollPosition(position))
    .slice(-MAX_SAVED_SCROLL_POSITIONS)
    .map(([key, position]) => [key, normalizeScrollPosition(position)])

  return JSON.stringify(Object.fromEntries(entries))
}

export function rememberScrollPosition(positions, key, position) {
  const normalized = normalizeScrollPosition(position)
  if (!key || !normalized) return positions

  // Re-insert so the most recently visited history entries survive pruning.
  positions.delete(key)
  positions.set(key, normalized)

  while (positions.size > MAX_SAVED_SCROLL_POSITIONS) {
    positions.delete(positions.keys().next().value)
  }

  return positions
}

/**
 * Decide what a route change should do to the page scroll position.
 *
 * - A fresh navigation to another pathname starts at the top.
 * - Back/forward (POP) restores the exact position saved for that history
 *   entry, including when that entry contains a hash.
 * - A hash navigation goes to its element.
 * - Search-only changes (tabs/filters in the same page) do not jump.
 * - Clicking a link to the exact current page starts that page again at top.
 */
export function getScrollAction(previous, location, navigationType, positions) {
  const savedPosition = normalizeScrollPosition(positions?.get(location.key))

  if (navigationType === 'POP') {
    if (savedPosition) return { type: 'restore', position: savedPosition }
    if (location.hash) return { type: 'anchor' }
    // The first render is also reported as POP. Leave a direct load alone;
    // a later POP to an unknown entry should not retain the previous page's
    // position.
    return previous ? { type: 'top' } : { type: 'none' }
  }

  if (!previous) {
    if (location.hash) return { type: 'anchor' }
    if (savedPosition) return { type: 'restore', position: savedPosition }
    return { type: 'none' }
  }

  if (previous.pathname !== location.pathname) {
    return location.hash ? { type: 'anchor' } : { type: 'top' }
  }

  if (location.hash && previous.hash !== location.hash) {
    return { type: 'anchor' }
  }

  if (previous.search !== location.search) {
    return { type: 'none' }
  }

  if (previous.hash && !location.hash) {
    return { type: 'top' }
  }

  if (
    navigationType === 'PUSH'
    && previous.pathname === location.pathname
    && previous.search === location.search
    && previous.hash === location.hash
  ) {
    return location.hash ? { type: 'anchor' } : { type: 'top' }
  }

  return { type: 'none' }
}
