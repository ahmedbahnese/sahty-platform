import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { useNavigationType } from 'react-router-dom'

// «تحميل المزيد» + استرجاع القائمة (Part 3).
//
// - القائمة تبدأ بصفحة واحدة (18 عنصرًا) وزر واسع «تحميل المزيد» رابط
//   حقيقي href="?page=N"؛ الضغط عليه يضيف الصفحة التالية في مكانها
//   (append) بدون تحريك العناصر الموجودة وبدون تكرار، ويحدّث العنوان
//   بـ history.replaceState فلا تزيد خطوة في زر الرجوع.
// - فتح/تحديث ?page=N يعرض الصفحات حتى N.
// - حالة القائمة (الرابط + الفلاتر/الترتيب + عدد المحمّل + العنصر
//   المضغوط + موضعه على الشاشة) تتحفظ في sessionStorage، وعند الرجوع
//   (زر المتصفح/السحب/رجوع داخل التطبيق = POP) ترجع نفس العناصر
//   ونفس موضع العنصر المضغوط من الشاشة.
// - الدخول من القائمة الرئيسية (PUSH) يبدأ من الأول ومن فوق، وتغيير
//   فلتر/ترتيب يرجع لأول القائمة. لا توجد معالجات unload فلا نكسر
//   bfcache؛ عند الرجوع من bfcache المتصفح نفسه يرجع الصفحة كما هي.

export const LIST_PER_PAGE = 18
const SNAPSHOT_PREFIX = 'sahty-list-restore-v1:'
const MAX_INITIAL_PAGE = 100

export function parsePageParam(search) {
  const raw = new URLSearchParams(search || '').get('page')
  const page = Number.parseInt(raw, 10)
  if (!Number.isFinite(page) || page < 1) return 1
  return Math.min(page, MAX_INITIAL_PAGE)
}

// رابط الصفحة التالية مع الحفاظ على باقي باراميترات الرابط الحالية.
export function buildPageHref(pathname, search, page) {
  const params = new URLSearchParams(search || '')
  if (page > 1) params.set('page', String(page))
  else params.delete('page')
  const query = params.toString()
  return query ? `${pathname}?${query}` : pathname
}

// إضافة بدون تكرار وبدون تغيير ترتيب الموجود.
export function mergeUnique(existing, incoming, idOf = item => item?.id) {
  const seen = new Set(existing.map(idOf))
  const added = []
  for (const item of incoming || []) {
    const id = idOf(item)
    if (id === undefined || id === null || seen.has(id)) continue
    seen.add(id)
    added.push(item)
  }
  return { items: added.length ? [...existing, ...added] : existing, added }
}

export function parseListSnapshot(raw) {
  if (!raw) return null
  try {
    const parsed = JSON.parse(raw)
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return null
    if (typeof parsed.pathname !== 'string' || !parsed.pathname) return null
    if (!parsed.filters || typeof parsed.filters !== 'object') return null
    const loadedPage = Number.parseInt(parsed.loadedPage, 10)
    return {
      ...parsed,
      loadedPage: Number.isFinite(loadedPage) && loadedPage > 0 ? loadedPage : 1,
      loadedCount: Number.isFinite(parsed.loadedCount) ? parsed.loadedCount : 0,
      scrollY: Number.isFinite(parsed.scrollY) ? parsed.scrollY : 0,
      offset: Number.isFinite(parsed.offset) ? parsed.offset : null,
      clickedId: parsed.clickedId ?? null,
    }
  } catch {
    return null
  }
}

function readSnapshot(listKey) {
  try {
    return parseListSnapshot(window.sessionStorage.getItem(SNAPSHOT_PREFIX + listKey))
  } catch {
    return null
  }
}

function writeSnapshot(listKey, snapshot) {
  try {
    window.sessionStorage.setItem(SNAPSHOT_PREFIX + listKey, JSON.stringify(snapshot))
  } catch {
    // التخزين غير متاح: القائمة تعمل، فقط بدون استرجاع.
  }
}

function clearSnapshot(listKey) {
  try {
    window.sessionStorage.removeItem(SNAPSHOT_PREFIX + listKey)
  } catch { /* ignore */ }
}

/**
 * لقطة الاسترجاع إن كان هذا الدخول رجوعًا (POP: زر رجوع/سحب/تحديث/
 * فتح مباشر) والرابط الحالي هو نفسه رابط اللقطة. الدخول من القائمة
 * (PUSH/REPLACE) ليس استرجاعًا: يبدأ من الأول.
 * تُستدعى قبل useState الفلاتر في الصفحة لتهيئتها من اللقطة.
 */
export function getListRestore(listKey, navigationType) {
  if (typeof window === 'undefined') return null
  if (navigationType && navigationType !== 'POP') return null
  const snapshot = readSnapshot(listKey)
  if (!snapshot) return null
  const { pathname, search } = window.location
  if (snapshot.pathname !== pathname) return null
  if (snapshot.url !== pathname + search) return null
  return snapshot
}

function replaceUrl(href) {
  try {
    // replaceState: تحديث ?page=N بدون خطوة رجوع إضافية وبدون
    // إعادة تشغيل الراوتر/التمرير.
    window.history.replaceState(window.history.state, '', href)
  } catch { /* ignore */ }
}

/**
 * @param listKey   مفتاح ثابت للقائمة (مثال 'doctors')
 * @param filterKey نص يلخّص الفلاتر + الترتيب الحاليين؛ تغييره = قائمة جديدة
 * @param filters   كائن الفلاتر/الترتيب للحفظ في اللقطة
 * @param fetchPage (page) => Promise<{items, total}> بنفس الفلاتر الحالية
 * @param syncUrlParams باراميترات تُزامَن في الرابط عند تغيير الفلاتر
 *                      (مثال {specialization}) حتى يعمل التحديث/المشاركة
 */
export function useLoadMoreList({
  listKey,
  perPage = LIST_PER_PAGE,
  filterKey,
  filters,
  fetchPage,
  syncUrlParams,
  restore,
}) {
  const navigationType = useNavigationType()
  const [items, setItems] = useState([])
  const [total, setTotal] = useState(0)
  const [loadedPage, setLoadedPage] = useState(0)
  const [loadingInitial, setLoadingInitial] = useState(true)
  const [loadingMore, setLoadingMore] = useState(false)
  const [initialError, setInitialError] = useState(false)
  const [moreError, setMoreError] = useState(false)
  const [announcement, setAnnouncement] = useState(null)

  const fetchPageRef = useRef(fetchPage)
  fetchPageRef.current = fetchPage
  const filtersRef = useRef(filters)
  filtersRef.current = filters
  const filterKeyRef = useRef(filterKey)
  filterKeyRef.current = filterKey
  const syncUrlParamsRef = useRef(syncUrlParams)
  syncUrlParamsRef.current = syncUrlParams
  const stateRef = useRef({ items: [], total: 0, loadedPage: 0 })
  stateRef.current = { items, total, loadedPage }
  const clickedRef = useRef(
    restore ? { id: restore.clickedId, offset: restore.offset } : { id: null, offset: null },
  )
  const requestSeqRef = useRef(0)
  const firstFilterKeyRef = useRef(filterKey)
  const pendingFocusIdRef = useRef(null)
  const pendingRestoreRef = useRef(restore || null)
  const listRef = useRef(null)

  const saveSnapshot = useCallback((overrides = {}) => {
    const { items: currentItems, loadedPage: currentPage } = stateRef.current
    writeSnapshot(listKey, {
      url: window.location.pathname + window.location.search,
      pathname: window.location.pathname,
      filters: filtersRef.current,
      filterKey: filterKeyRef.current,
      loadedPage: currentPage || 1,
      loadedCount: currentItems.length,
      clickedId: clickedRef.current.id,
      offset: clickedRef.current.offset,
      scrollY: window.scrollY,
      savedAt: Date.now(),
      ...overrides,
    })
  }, [listKey])

  // تحميل الصفحات 1..targetPage (صفحة 1 أولًا لمعرفة الإجمالي، ثم الباقي).
  const loadUpTo = useCallback(async (targetPage, seq) => {
    const first = await fetchPageRef.current(1)
    if (seq !== requestSeqRef.current) return null
    const totalCount = Number(first?.total) || 0
    const pages = Math.max(1, Math.ceil(totalCount / perPage))
    const lastPage = Math.min(targetPage, pages)
    let merged = mergeUnique([], first?.items || []).items
    if (lastPage > 1) {
      const rest = await Promise.all(
        Array.from({ length: lastPage - 1 }, (_, i) => fetchPageRef.current(i + 2)),
      )
      if (seq !== requestSeqRef.current) return null
      for (const chunk of rest) merged = mergeUnique(merged, chunk?.items || []).items
    }
    return { items: merged, total: totalCount, loadedPage: lastPage }
  }, [perPage])

  // التحميل الأولي / عند تغيير الفلاتر.
  useEffect(() => {
    const seq = ++requestSeqRef.current
    const isFirst = firstFilterKeyRef.current === filterKey
      && stateRef.current.loadedPage === 0
    let targetPage = 1
    if (isFirst) {
      targetPage = Math.max(
        parsePageParam(window.location.search),
        restore?.loadedPage || 1,
      )
      if (navigationType !== 'POP') clearSnapshot(listKey)
    } else {
      // فلتر/ترتيب جديد: قائمة جديدة من الصفحة 1، الرابط بدون page،
      // والرجوع لأعلى القائمة فقط إن كان المستخدم تحتها (حتى لا يقفز
      // وهو يكتب في البحث فوقها).
      clickedRef.current = { id: null, offset: null }
      pendingRestoreRef.current = null
      const params = new URLSearchParams(window.location.search)
      params.delete('page')
      for (const [key, value] of Object.entries(syncUrlParamsRef.current || {})) {
        if (value) params.set(key, value)
        else params.delete(key)
      }
      const query = params.toString()
      replaceUrl(query ? `${window.location.pathname}?${query}` : window.location.pathname)
      const listTop = listRef.current
        ? listRef.current.getBoundingClientRect().top + window.scrollY
        : 0
      if (window.scrollY > listTop) window.scrollTo({ top: listTop, behavior: 'auto' })
    }
    setLoadingInitial(true)
    setInitialError(false)
    setMoreError(false)
    setAnnouncement(null)
    loadUpTo(targetPage, seq)
      .then(result => {
        if (!result || seq !== requestSeqRef.current) return
        stateRef.current = result
        setItems(result.items)
        setTotal(result.total)
        setLoadedPage(result.loadedPage)
        setLoadingInitial(false)
        saveSnapshot({
          loadedPage: result.loadedPage,
          loadedCount: result.items.length,
        })
      })
      .catch(() => {
        if (seq !== requestSeqRef.current) return
        setItems([])
        setTotal(0)
        setLoadedPage(0)
        setLoadingInitial(false)
        setInitialError(true)
      })
    // filterKey وحده هو مفتاح إعادة التحميل؛ fetchPage/filters عبر refs.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filterKey])

  const retryInitial = useCallback(() => {
    // إعادة المحاولة بنفس عدد الصفحات المطلوب من الرابط/اللقطة.
    const seq = ++requestSeqRef.current
    const targetPage = Math.max(
      parsePageParam(window.location.search),
      pendingRestoreRef.current?.loadedPage || 1,
    )
    setLoadingInitial(true)
    setInitialError(false)
    loadUpTo(targetPage, seq)
      .then(result => {
        if (!result || seq !== requestSeqRef.current) return
        stateRef.current = result
        setItems(result.items)
        setTotal(result.total)
        setLoadedPage(result.loadedPage)
        setLoadingInitial(false)
        saveSnapshot({ loadedPage: result.loadedPage, loadedCount: result.items.length })
      })
      .catch(() => {
        if (seq !== requestSeqRef.current) return
        setLoadingInitial(false)
        setInitialError(true)
      })
  }, [loadUpTo, saveSnapshot])

  const hasMore = loadedPage > 0 && loadedPage < Math.ceil(total / perPage)

  const loadMore = useCallback(async event => {
    // الرابط حقيقي (يعمل بدون JS بقدر ما تسمح SPA)؛ مع JS نضيف في مكاننا.
    event?.preventDefault()
    if (loadingMore || loadingInitial) return
    const seq = requestSeqRef.current
    setLoadingMore(true)
    setMoreError(false)
    try {
      let { items: current, total: currentTotal, loadedPage: currentPage } = stateRef.current
      let addedTotal = []
      // لو صفحة كاملة مكررة (ترتيب غير ثابت من الخادم) نكمل للتالية
      // بدل زر لا يضيف شيئًا.
      while (currentPage < Math.ceil(currentTotal / perPage)) {
        const next = await fetchPageRef.current(currentPage + 1)
        if (seq !== requestSeqRef.current) return
        currentTotal = Number(next?.total) || currentTotal
        currentPage += 1
        const merged = mergeUnique(current, next?.items || [])
        current = merged.items
        addedTotal = [...addedTotal, ...merged.added]
        if (merged.added.length) break
      }
      stateRef.current = { items: current, total: currentTotal, loadedPage: currentPage }
      setItems(current)
      setTotal(currentTotal)
      setLoadedPage(currentPage)
      replaceUrl(buildPageHref(
        window.location.pathname, window.location.search, currentPage,
      ))
      if (addedTotal.length) {
        pendingFocusIdRef.current = addedTotal[0].id
        setAnnouncement({
          added: addedTotal.length,
          shown: current.length,
          total: currentTotal,
        })
      }
      saveSnapshot({ loadedPage: currentPage, loadedCount: current.length })
    } catch {
      if (seq !== requestSeqRef.current) return
      // العناصر الموجودة تفضل كما هي والزر يفضل للمحاولة تاني.
      setMoreError(true)
    } finally {
      if (seq === requestSeqRef.current) setLoadingMore(false)
    }
  }, [loadingMore, loadingInitial, perPage, saveSnapshot])

  // التركيز على أول عنصر جديد بعد الإضافة (بدون قفز بالشاشة).
  useEffect(() => {
    const id = pendingFocusIdRef.current
    if (id === null || id === undefined) return
    pendingFocusIdRef.current = null
    const el = document.querySelector(`[data-list-item-id="${CSS.escape(String(id))}"]`)
    if (!el) return
    if (!el.hasAttribute('tabindex')) el.setAttribute('tabindex', '-1')
    el.focus({ preventScroll: true })
  }, [items])

  // استرجاع موضع العنصر المضغوط بنفس إزاحته من الشاشة، قبل الرسم
  // حتى لا يحصل قفز/وميض.
  useLayoutEffect(() => {
    const snapshot = pendingRestoreRef.current
    if (!snapshot || loadingInitial || !items.length) return
    pendingRestoreRef.current = null
    let top = snapshot.scrollY
    if (snapshot.clickedId !== null && snapshot.clickedId !== undefined) {
      const el = document.querySelector(
        `[data-list-item-id="${CSS.escape(String(snapshot.clickedId))}"]`,
      )
      if (el && snapshot.offset !== null) {
        top = el.getBoundingClientRect().top + window.scrollY - snapshot.offset
      }
    }
    window.scrollTo({ top: Math.max(0, top), behavior: 'auto' })
  }, [items, loadingInitial])

  // حفظ اللقطة عند مغادرة الصفحة (تنقّل داخل التطبيق) — لا unload،
  // فلا نكسر bfcache.
  useEffect(() => () => {
    if (stateRef.current.loadedPage > 0) saveSnapshot()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // الضغط على أي عنصر: حفظ هويته وإزاحته من الشاشة قبل المغادرة.
  const handleItemClickCapture = useCallback(event => {
    const el = event.target.closest?.('[data-list-item-id]')
    if (!el) return
    clickedRef.current = {
      id: el.getAttribute('data-list-item-id'),
      offset: el.getBoundingClientRect().top,
    }
    saveSnapshot({
      clickedId: clickedRef.current.id,
      offset: clickedRef.current.offset,
      scrollY: window.scrollY,
    })
  }, [saveSnapshot])

  const nextHref = buildPageHref(
    typeof window !== 'undefined' ? window.location.pathname : '',
    typeof window !== 'undefined' ? window.location.search : '',
    loadedPage + 1,
  )

  return {
    items,
    total,
    loadedPage,
    loadingInitial,
    loadingMore,
    initialError,
    moreError,
    hasMore,
    announcement,
    loadMore,
    retryInitial,
    nextHref,
    listRef,
    handleItemClickCapture,
    // أثناء تحميل الاسترجاع نحجز ارتفاعًا قريبًا من الأصلي حتى لا
    // يقفز الفوتر/الشاشة قبل وصول العناصر.
    restoreMinHeight: restore && loadingInitial
      ? Math.max(0, restore.scrollY + (typeof window !== 'undefined' ? window.innerHeight : 0))
      : undefined,
  }
}
