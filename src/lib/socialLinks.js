// صفحة صحتي الرسمية على فيسبوك — رابط واحد ثابت للموقع والتطبيق المثبت.
export const OFFICIAL_FACEBOOK_URL = 'https://www.facebook.com/61578753684661'

// قيمة فارغة أو رابط مشاركة قديم (/share/) لا تخفي الأيقونة ولا تفتح
// وجهة خاطئة: ترجع دائمًا للصفحة الرسمية. أي رابط فيسبوك حقيقي آخر
// يضعه المدير في الإعدادات/CMS يبقى كما هو.
export function normalizeFacebookUrl(value) {
  const url = String(value || '').trim()
  if (!url || url.includes('/share/')) return OFFICIAL_FACEBOOK_URL
  return url
}
