import { useEffect, useLayoutEffect, useRef } from 'react'
import { useLocation, useNavigationType } from 'react-router-dom'
import {
  SCROLL_POSITIONS_STORAGE_KEY,
  getScrollAction,
  parseScrollPositions,
  rememberScrollPosition,
  serializeScrollPositions,
} from '../lib/scrollRestoration'

const RETRY_WINDOW_MS = 3000

function loadSavedPositions() {
  try {
    return parseScrollPositions(window.sessionStorage.getItem(SCROLL_POSITIONS_STORAGE_KEY))
  } catch {
    return new Map()
  }
}

function currentWindowPosition() {
  return { x: window.scrollX, y: window.scrollY }
}

function resetInternalPageScrollers() {
  // The window is Saheaty's page scroller. A few full-page layouts also have a
  // scrollable <main>; reset those without touching drawers, chats, menus, or
  // other local panels above the current page.
  document.querySelectorAll('main').forEach(element => {
    element.scrollTop = 0
    element.scrollLeft = 0
  })
}

function scrollWindowTo(position) {
  window.scrollTo({ left: position.x, top: position.y, behavior: 'auto' })
}

function findHashTarget(hash) {
  if (!hash || hash === '#') return null

  let id = hash.slice(1)
  try {
    id = decodeURIComponent(id)
  } catch {
    // Keep the raw id; getElementById below will simply miss if it is invalid.
  }
  return document.getElementById(id)
}

/**
 * Route-level scroll management.
 *
 * Opening another page starts at its top. Browser back/forward restores the
 * position saved for that exact history entry. Hash links go to their target,
 * while search-only tab/filter changes and drawers over the same page leave
 * the underlying page exactly where the user left it.
 */
export default function ScrollToTop() {
  const location = useLocation()
  const navigationType = useNavigationType()
  const positionsRef = useRef(null)
  const activeKeyRef = useRef(null)
  const previousLocationRef = useRef(null)
  const persistTimerRef = useRef(null)

  if (positionsRef.current === null) {
    positionsRef.current = loadSavedPositions()
  }

  useLayoutEffect(() => {
    if (!('scrollRestoration' in window.history)) return undefined
    const previousRestoration = window.history.scrollRestoration
    window.history.scrollRestoration = 'manual'
    return () => {
      window.history.scrollRestoration = previousRestoration
    }
  }, [])

  useEffect(() => {
    const persist = () => {
      persistTimerRef.current = null
      try {
        window.sessionStorage.setItem(
          SCROLL_POSITIONS_STORAGE_KEY,
          serializeScrollPositions(positionsRef.current),
        )
      } catch {
        // Scroll restoration still works in memory if storage is unavailable.
      }
    }

    const schedulePersist = () => {
      if (persistTimerRef.current !== null) return
      persistTimerRef.current = window.setTimeout(persist, 250)
    }

    const saveCurrentPosition = () => {
      if (!activeKeyRef.current) return
      rememberScrollPosition(
        positionsRef.current,
        activeKeyRef.current,
        currentWindowPosition(),
      )
      schedulePersist()
    }

    const persistImmediately = () => {
      saveCurrentPosition()
      if (persistTimerRef.current !== null) {
        window.clearTimeout(persistTimerRef.current)
      }
      persist()
    }

    window.addEventListener('scroll', saveCurrentPosition, { passive: true })
    window.addEventListener('pagehide', persistImmediately)
    return () => {
      window.removeEventListener('scroll', saveCurrentPosition)
      window.removeEventListener('pagehide', persistImmediately)
      if (persistTimerRef.current !== null) {
        window.clearTimeout(persistTimerRef.current)
        persistTimerRef.current = null
      }
    }
  }, [])

  useLayoutEffect(() => {
    const previous = previousLocationRef.current
    const action = getScrollAction(
      previous,
      location,
      navigationType,
      positionsRef.current,
    )

    // Switch the active history entry before any programmatic scrolling so
    // the scroll listener records the new page, not the page being left.
    activeKeyRef.current = location.key
    previousLocationRef.current = {
      pathname: location.pathname,
      search: location.search,
      hash: location.hash,
      key: location.key,
    }

    if (action.type === 'none') {
      rememberScrollPosition(
        positionsRef.current,
        location.key,
        currentWindowPosition(),
      )
      return undefined
    }

    if (action.type === 'top') {
      resetInternalPageScrollers()
      scrollWindowTo({ x: 0, y: 0 })
      rememberScrollPosition(positionsRef.current, location.key, { x: 0, y: 0 })
      return undefined
    }

    let cancelled = false
    let observer = null
    let timeoutId = null
    let frameId = null

    const cleanupRetry = () => {
      cancelled = true
      observer?.disconnect()
      if (timeoutId !== null) window.clearTimeout(timeoutId)
      if (frameId !== null) window.cancelAnimationFrame(frameId)
      window.removeEventListener('wheel', cleanupRetry)
      window.removeEventListener('touchstart', cleanupRetry)
      window.removeEventListener('keydown', cleanupRetry)
    }

    const finishAtTop = () => {
      resetInternalPageScrollers()
      scrollWindowTo({ x: 0, y: 0 })
      rememberScrollPosition(positionsRef.current, location.key, { x: 0, y: 0 })
    }

    const attempt = () => {
      if (cancelled) return true

      if (action.type === 'anchor') {
        const target = findHashTarget(location.hash)
        if (!target) return false
        target.scrollIntoView({ behavior: 'auto', block: 'start' })
        rememberScrollPosition(
          positionsRef.current,
          location.key,
          currentWindowPosition(),
        )
        return true
      }

      const maxY = Math.max(
        0,
        document.documentElement.scrollHeight - window.innerHeight,
      )
      if (action.position.y > maxY + 1) return false

      resetInternalPageScrollers()
      scrollWindowTo(action.position)
      rememberScrollPosition(positionsRef.current, location.key, action.position)
      return true
    }

    const scheduleAttempt = () => {
      if (cancelled || frameId !== null) return
      frameId = window.requestAnimationFrame(() => {
        frameId = null
        if (attempt()) cleanupRetry()
      })
    }

    if (!attempt()) {
      // Lazy routes and the splash screen can render after the route change.
      // Keep trying briefly, but stop immediately if the user takes over.
      observer = new MutationObserver(scheduleAttempt)
      observer.observe(document.documentElement, { childList: true, subtree: true })
      window.addEventListener('wheel', cleanupRetry, { passive: true })
      window.addEventListener('touchstart', cleanupRetry, { passive: true })
      window.addEventListener('keydown', cleanupRetry)
      timeoutId = window.setTimeout(() => {
        if (cancelled) return
        if (!attempt()) {
          if (action.type === 'restore') {
            resetInternalPageScrollers()
            scrollWindowTo(action.position)
            rememberScrollPosition(
              positionsRef.current,
              location.key,
              currentWindowPosition(),
            )
          } else if (!previous || previous.pathname !== location.pathname) {
            finishAtTop()
          }
        }
        cleanupRetry()
      }, RETRY_WINDOW_MS)
    }

    return cleanupRetry
  }, [location, navigationType])

  return null
}
