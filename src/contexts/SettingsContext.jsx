// SettingsContext — push18 (Part B, frontend)
// يجلب إعدادات الموقع العامة مرة واحدة عند بدء التشغيل ويطبّقها على الواجهة.
// FAIL-OPEN: عند فشل الجلب تبقى القيم الافتراضية أدناه ويستمر التطبيق بالعمل.
// مصدر القيم الافتراضية: عقد الإعدادات المشترك (push18) — نفس القائمة التي
// يستخدمها الـ backend، فيجب أن تتطابق المفاتيح والقيم حرفياً.

// تفضيل المظهر (src/lib/theme.js): 'light' | 'dark' | 'system' في
// localStorage بنفس المفتاح التاريخي، والافتراضي عند غيابه 'system'
// (يُطبَّق قبل أول رسم من index.html). إعدادات الموقع هنا لا تفرض
// مظهرًا على المستخدم ولا تكتب تفضيله.
import { OFFICIAL_FACEBOOK_URL, normalizeFacebookUrl } from '../lib/socialLinks'

export { THEME_STORAGE_KEY } from '../lib/theme'

export const DEFAULT_SETTINGS = {
  site_name: 'صحتي',
  site_description: 'منصة طبية شاملة للرعاية الصحية',
  contact_email: 'saheaty@gmail.com',
  contact_phone: '01063299450',
  support_email: null,
  support_phone: null,
  theme_primary: 'oklch(0.55 0.18 245)',
  // براند الداكن أفتح وأقل تشبعًا، ونصه فوقه حبر داكن (--brand-contrast)
  theme_primary_dark: '#8fb0f5',
  default_theme: 'system',
  hero_badge: 'صحتي — رعايتك الصحية في مكان واحد',
  hero_title_line1: 'صحتك كلها',
  hero_title_line2: 'في مكان واحد',
  hero_subtitle: 'ابحث عن طبيب أو خدمة طبية، تابع ملفك وأدويتك، واسأل المساعد الذكي — من مكان واحد وبدون تعقيد.',
  announcement_enabled: false,
  announcement_text: '',
  seo_title: 'صحتي',
  seo_description: 'صحتي - منصة طبية شاملة للرعاية الصحية',
  footer_about: 'منصة طبية شاملة تهدف إلى تقديم أفضل الخدمات الصحية والطبية للمرضى والأطباء في جميع أنحاء مصر والوطن العربي.',
  footer_address: 'الإسكندرية، مصر',
  footer_copyright: '© 2026 صحتي. جميع الحقوق محفوظة.',
  footer_developer: 'تم التطوير بواسطة: أحمد حامد أحمد بهنسي | تواصل مع المطور',
  social_facebook: OFFICIAL_FACEBOOK_URL,
  maintenance_mode: false,
  maintenance_message: 'الموقع تحت الصيانة حالياً. نعود إليكم قريباً.',
}

// المفاتيح المعروفة فقط هي التي تُقبل من الخادم — أي مفتاح آخر يُتجاهل.
export const SETTINGS_KEYS = Object.keys(DEFAULT_SETTINGS)

export function sanitizeSettings(settings) {
  const clean = { ...settings }
  // القيمة الداكنة القديمة كانت near-white (زر كريمي في الداكن) — أي قيمة
  // محفوظة من الافتراضي القديم تُستبدل بلون البراند؛ تخصيص إداري حقيقي يبقى.
  if (['oklch(0.922 0 0)', 'oklch(0.55 0.18 245)'].includes(clean.theme_primary_dark)) clean.theme_primary_dark = DEFAULT_SETTINGS.theme_primary_dark
  if (!['light', 'dark', 'system'].includes(clean.default_theme)) clean.default_theme = 'system'
  if (!clean.contact_email || /yahoo/i.test(clean.contact_email)) clean.contact_email = 'saheaty@gmail.com'
  clean.social_facebook = normalizeFacebookUrl(clean.social_facebook)
  return clean
}

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { translateText } from './LanguageContext'
import { fetchWithTimeout } from '../lib/fetchWithTimeout'
import { applyThemePreference, getStoredThemePreference } from '../lib/theme'

const SettingsContext = createContext(null)

export function useSettings() {
  const context = useContext(SettingsContext)
  if (!context) {
    throw new Error('useSettings must be used within a SettingsProvider')
  }
  return context
}

// دمج آمن: قيم الخادم فقط للمفاتيح المعروفة، وnull/undefined تعني "استخدم الافتراضي".
function mergeSettings(serverSettings) {
  if (!serverSettings || typeof serverSettings !== 'object') return sanitizeSettings({ ...DEFAULT_SETTINGS })
  const merged = { ...DEFAULT_SETTINGS }
  for (const key of SETTINGS_KEYS) {
    const value = serverSettings[key]
    if (value !== undefined && value !== null) merged[key] = value
  }
  return sanitizeSettings(merged)
}

// تطبيق لون البراند حسب المظهر الحالي (.dark موجود أم لا).
// يعيد التطبيق عند كل تغيير لكلاس .dark (عبر MutationObserver أدناه) وعند
// كل تحميل للإعدادات. --brand و--primary و--sidebar-primary قيمة واحدة
// حتى يتبع اللوجو والأزرار تخصيص الإدارة في الوضعين (زر الداكن بلون
// البراند لا كريمي — المرحلة 1 من مواصفة الواجهة).
function applyTheme(settings) {
  if (typeof document === 'undefined') return
  const isDark = document.documentElement.classList.contains('dark')
  const primary = isDark ? settings.theme_primary_dark : settings.theme_primary
  document.documentElement.style.setProperty('--brand', primary)
  document.documentElement.style.setProperty('--primary', primary)
  document.documentElement.style.setProperty('--sidebar-primary', primary)
}

// تطبيق عنوان الصفحة والوصف التعريفي عند التشغيل.
// ملاحظة SEO: هذا التحديث يعمل لمتصفح المستخدم وعلامة التبويب فقط —
// زواحف واتساب/فيسبوك تقرأ index.html الثابت ولا تنفّذ جافاسكربت، لذا لن
// تتغير معاينات الروابط بهذا التحديث وحده (يلزم تغيير index.html نفسه).
function applySeo(settings) {
  if (typeof document === 'undefined') return
  if (settings.seo_title) document.title = translateText(settings.seo_title)
  let meta = document.querySelector('meta[name="description"]')
  if (!meta) {
    meta = document.createElement('meta')
    meta.setAttribute('name', 'description')
    document.head.appendChild(meta)
  }
  if (settings.seo_description) meta.setAttribute('content', translateText(settings.seo_description))
}

// لا فرض لمظهر الإدارة على الزائر: الافتراضي «حسب النظام» ويُطبَّق
// قبل أول رسم، وأي اختيار يدوي محفوظ يُحترم دائمًا. حقل default_theme
// باقٍ في عقد الإعدادات للتوافق ولا يغيّر تفضيل المستخدم.

function applyAll(settings) {
  applyTheme(settings)
  applySeo(settings)
}

export function SettingsProvider({ children }) {
  const [cms, setCms] = useState(null)
  const [cmsPreview, setCmsPreview] = useState(false)
  const [settings, setSettings] = useState(DEFAULT_SETTINGS)
  const [loading, setLoading] = useState(true)
  const startedRef = useRef(false)
  const settingsRef = useRef(DEFAULT_SETTINGS)

  const applyCurrentTheme = useCallback(() => {
    applyTheme(settingsRef.current)
  }, [])

  const fetchSettings = useCallback(async () => {
    try {
      const response = await fetchWithTimeout('/api/public/settings')
      if (!response.ok) return null
      const data = await response.json()
      // شكل الرد المتوقع: { settings: {...} } — ونقبل أيضاً جسماً مسطّحاً أو { data: {...} }.
      const raw = data?.settings || data?.data || data
      return mergeSettings(raw)
    } catch {
      // فشل الشبكة/الخادم: fail-open — نبقي الافتراضيات.
      return null
    }
  }, [])

  const fetchCms = useCallback(async () => {
    try {
      const preview = new URLSearchParams(window.location.search).get('cms_preview') === '1'
      const token = localStorage.getItem('token')
      const response = preview && token
        ? await fetchWithTimeout('/api/admin/cms/preview', { headers: { Authorization: `Bearer ${token}` } })
        : await fetchWithTimeout('/api/public/cms')
      if (!response.ok) return null
      const data = await response.json()
      if (data?.cms) { setCms(data.cms); setCmsPreview(Boolean(data.preview)) }
      return data?.cms || null
    } catch { return null }
  }, [])

  const refresh = useCallback(async () => {
    const next = await fetchSettings()
    if (next) {
      settingsRef.current = next
      setSettings(next)
      applyAll(next)
    }
    return next
  }, [fetchSettings])

  useEffect(() => {
    settingsRef.current = settings
  }, [settings])

  useEffect(() => {
    const ident = cms?.identity
    if (!ident) return
    if (ident.favicon_url) {
      let link = document.querySelector("link[rel='icon']")
      if (!link) { link = document.createElement('link'); link.rel = 'icon'; document.head.appendChild(link) }
      link.href = ident.favicon_url
    }
    const isDark = document.documentElement.classList.contains('dark')
    const darkPrimary = ['oklch(0.922 0 0)', 'oklch(0.55 0.18 245)'].includes(ident.theme_primary_dark)
      ? DEFAULT_SETTINGS.theme_primary_dark : ident.theme_primary_dark
    const primary = isDark ? darkPrimary : ident.theme_primary
    if (primary) {
      document.documentElement.style.setProperty('--brand', primary)
      document.documentElement.style.setProperty('--primary', primary)
    }
  }, [cms])

  useEffect(() => {
    if (startedRef.current) return
    startedRef.current = true
    let cancelled = false
    const preview = new URLSearchParams(window.location.search).get('cms_preview') === '1'
    if (preview) fetchCms()
    const bootstrap = preview ? fetchSettings() : fetchWithTimeout('/api/public/bootstrap')
      .then(async (response) => {
        if (!response.ok) return fetchSettings()
        const data = await response.json()
        if (data?.cms) { setCms(data.cms); setCmsPreview(false) }
        return mergeSettings(data?.settings)
      })
      .catch(() => fetchSettings())
    bootstrap.then((next) => {
      if (cancelled) return
      if (next) {
        settingsRef.current = next
        setSettings(next)
        applyAll(next)
      } else {
        // فشل الجلب: نطبّق الافتراضيات على أي حال (العنوان + اللون).
        applyAll(DEFAULT_SETTINGS)
      }
      setLoading(false)
    })
    // إعادة تطبيق --primary كلما تغيّر كلاس .dark (تبديل المستخدم من Navbar).
    const observer = new MutationObserver((mutations) => {
      for (const mutation of mutations) {
        if (mutation.type === 'attributes' && mutation.attributeName === 'class') {
          applyCurrentTheme()
          break
        }
      }
    })
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ['class'] })
    // مزامنة المظهر المحفوظ/النظام عند بدء التشغيل ومتابعة تغيير
    // إعداد الجهاز ما دام التفضيل «حسب النظام» (حتى بلا Navbar).
    applyThemePreference(getStoredThemePreference())
    const media = window.matchMedia('(prefers-color-scheme: dark)')
    const onSystemChange = () => {
      if (getStoredThemePreference() === 'system') applyThemePreference('system')
    }
    if (media.addEventListener) media.addEventListener('change', onSystemChange)
    else if (media.addListener) media.addListener(onSystemChange)
    return () => {
      cancelled = true
      observer.disconnect()
      if (media.removeEventListener) media.removeEventListener('change', onSystemChange)
      else if (media.removeListener) media.removeListener(onSystemChange)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const value = useMemo(
    () => ({ settings, cms, cmsPreview, loading, refresh }),
    [settings, cms, cmsPreview, loading, refresh]
  )

  return <SettingsContext.Provider value={value}>{children}</SettingsContext.Provider>
}
