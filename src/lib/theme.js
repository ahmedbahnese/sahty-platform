// تفضيل المظهر: فاتح / داكن / حسب النظام (الافتراضي: حسب النظام).
// يُحفظ الاختيار اليدوي في localStorage بنفس المفتاح التاريخي
// 'sahty-theme' حتى تبقى اختيارات المستخدمين الحاليين (light/dark)
// كما هي، وقيمة 'system' تعني متابعة إعداد الجهاز لحظيًا.
// يُحفظ أيضًا مع الحساب عبر PUT /api/auth/theme عند تسجيل الدخول،
// ويُطبَّق من الحساب عند تحميل المستخدم؛ المحلي يضمن ما قبل أول رسم.
import { useCallback, useEffect, useState } from 'react'

export const THEME_STORAGE_KEY = 'sahty-theme'
export const THEME_PREFERENCES = ['light', 'dark', 'system']
export const DEFAULT_THEME_PREFERENCE = 'system'
export const THEME_CHANGE_EVENT = 'sahty-theme-change'

const META_THEME_COLOR = { light: '#f5f9fc', dark: '#121417' }

export function normalizeThemePreference(value) {
  return THEME_PREFERENCES.includes(value) ? value : DEFAULT_THEME_PREFERENCE
}

export function getStoredThemePreference() {
  try {
    return normalizeThemePreference(localStorage.getItem(THEME_STORAGE_KEY))
  } catch {
    return DEFAULT_THEME_PREFERENCE
  }
}

export function systemPrefersDark() {
  try {
    return window.matchMedia('(prefers-color-scheme: dark)').matches
  } catch {
    return false
  }
}

export function resolveTheme(preference) {
  const pref = normalizeThemePreference(preference)
  if (pref === 'system') return systemPrefersDark() ? 'dark' : 'light'
  return pref
}

// يطبّق التفضيل على <html>: كلاس .dark للمظهر المحلول، وسمات بيانات
// للتفضيل/المحلول، ولون شريط المتصفح. الحدث detail هو المظهر المحلول
// ('dark'/'light') توافقًا مع المستمعين القدامى.
export function applyThemePreference(preference, { persist = false } = {}) {
  const pref = normalizeThemePreference(preference)
  const resolved = resolveTheme(pref)
  if (typeof document !== 'undefined') {
    const root = document.documentElement
    root.classList.toggle('dark', resolved === 'dark')
    root.dataset.themePreference = pref
    root.dataset.theme = resolved
    root.style.colorScheme = resolved
    const meta = document.querySelector('meta[name="theme-color"]')
    if (meta) meta.setAttribute('content', META_THEME_COLOR[resolved])
  }
  if (persist) {
    try { localStorage.setItem(THEME_STORAGE_KEY, pref) } catch { /* وضع خاص */ }
  }
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new CustomEvent(THEME_CHANGE_EVENT, { detail: resolved }))
  }
  return resolved
}

export function setThemePreference(preference) {
  const resolved = applyThemePreference(preference, { persist: true })
  // حفظ مع الحساب إن وُجدت جلسة — فشل الشبكة لا يكسر التبديل المحلي.
  try {
    const token = localStorage.getItem('token')
    if (token) {
      fetch('/api/auth/theme', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
        body: JSON.stringify({ theme_preference: normalizeThemePreference(preference) }),
      }).catch(() => {})
    }
  } catch { /* ignore */ }
  return resolved
}

// تطبيق تفضيل الحساب بعد تحميل المستخدم (إن اختلف عن المحلي).
export function applyAccountThemePreference(preference) {
  if (!THEME_PREFERENCES.includes(preference)) return
  if (getStoredThemePreference() === preference) return
  applyThemePreference(preference, { persist: true })
}

// خطاف مشترك للهيدر وإعدادات الحساب: حالة واحدة من نفس المصدر،
// تتزامن مع تغيير النظام (عند اختيار system) ومع أي تبويب/مكوّن آخر.
export function useThemePreference() {
  const [preference, setPreferenceState] = useState(getStoredThemePreference)
  const [resolved, setResolved] = useState(() => resolveTheme(getStoredThemePreference()))

  const setPreference = useCallback((next) => {
    const pref = normalizeThemePreference(next)
    setPreferenceState(pref)
    setResolved(setThemePreference(pref))
  }, [])

  useEffect(() => {
    const sync = () => {
      const pref = getStoredThemePreference()
      setPreferenceState(pref)
      setResolved(resolveTheme(pref))
    }
    const media = window.matchMedia('(prefers-color-scheme: dark)')
    const onSystemChange = () => {
      if (getStoredThemePreference() === 'system') {
        setResolved(applyThemePreference('system'))
      }
    }
    const onStorage = (event) => {
      if (event.key === THEME_STORAGE_KEY) {
        sync()
        applyThemePreference(getStoredThemePreference())
      }
    }
    window.addEventListener(THEME_CHANGE_EVENT, sync)
    window.addEventListener('storage', onStorage)
    if (media.addEventListener) media.addEventListener('change', onSystemChange)
    else if (media.addListener) media.addListener(onSystemChange)
    return () => {
      window.removeEventListener(THEME_CHANGE_EVENT, sync)
      window.removeEventListener('storage', onStorage)
      if (media.removeEventListener) media.removeEventListener('change', onSystemChange)
      else if (media.removeListener) media.removeListener(onSystemChange)
    }
  }, [])

  return { preference, resolved, darkMode: resolved === 'dark', setPreference }
}
