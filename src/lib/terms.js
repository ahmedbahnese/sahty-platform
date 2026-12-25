// نسخة الشروط الحالية من الخادم — مصدر الحقيقة الواحد (Phase 3).
// الواجهة لا تخترع نسخة: تجلبها من /api/auth/terms/current وترسلها
// فعليًا مع التسجيل/الموافقة، والخادم يرفض أي نسخة غير حالية بـ422.
let cachedVersion = null

export async function fetchCurrentTerms() {
  const response = await fetch('/api/auth/terms/current')
  const data = await response.json().catch(() => ({}))
  if (!response.ok || !data.terms?.version) {
    throw new Error(data.message || 'تعذر جلب نسخة الشروط الحالية')
  }
  cachedVersion = data.terms.version
  return data.terms
}

export async function getCurrentTermsVersion() {
  if (cachedVersion) return cachedVersion
  const terms = await fetchCurrentTerms()
  return terms.version
}

export function rememberTermsVersion(version) {
  if (version) cachedVersion = version
}
