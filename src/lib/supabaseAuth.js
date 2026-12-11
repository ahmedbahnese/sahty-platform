// تسجيل الدخول عبر Supabase Auth (جوجل / ميكروسوفت / بريد إلكتروني)
//
// نستخدم واجهة Supabase Auth REST مباشرة بدل مكتبة @supabase/supabase-js:
// نحتاج فقط بدء OAuth والحصول على access token ثم تسليمه لخادم صحتي
// (/api/auth/supabase) الذي يتحقق منه ويصدر جلسة التطبيق المعتادة.
// بهذا لا نضيف اعتمادًا جديدًا ولا نغيّر package-lock، ولا نحتفظ بجلسة
// Supabase بعد التبادل — رمزها يعيش ثوانٍ فقط ثم يُمحى من الرابط.
//
// المتغيرات (تُضبط في Vercel، والقيمتان علنيتان بطبيعتهما):
//   VITE_SUPABASE_URL       مثال: https://chxftftteydrkdosyyyv.supabase.co
//   VITE_SUPABASE_ANON_KEY  المفتاح العلني (anon / publishable)

const SUPABASE_URL = (import.meta.env.VITE_SUPABASE_URL || '').replace(/\/$/, '')
const SUPABASE_ANON_KEY = import.meta.env.VITE_SUPABASE_ANON_KEY || ''

export const supabaseAuthConfigured = Boolean(SUPABASE_URL && SUPABASE_ANON_KEY)

// زر ميكروسوفت يظهر فقط بعد تفعيل مزوّد Azure في Supabase وضبط هذا العلم
// على "true" في Vercel (مؤجل حاليًا؛ جوجل والبريد لا يتأثران به).
export const supabaseAzureEnabled =
  import.meta.env.VITE_SUPABASE_AZURE_ENABLED === 'true'

export const AUTH_CALLBACK_PATH = '/auth/callback'

function callbackUrl() {
  return `${window.location.origin}${AUTH_CALLBACK_PATH}`
}

// بدء الدخول بجوجل أو ميكروسوفت: تحويل كامل إلى Supabase ثم العودة إلى
// صفحة الاستقبال /auth/callback ومعها الرمز في جزء الرابط (#access_token).
// provider في Supabase: 'google' لجوجل و'azure' لميكروسوفت.
export function startOAuthSignIn(provider) {
  const params = new URLSearchParams({
    provider,
    redirect_to: callbackUrl(),
  })
  window.location.assign(`${SUPABASE_URL}/auth/v1/authorize?${params.toString()}`)
}

async function supabaseAuthRequest(path, body) {
  const response = await fetch(`${SUPABASE_URL}/auth/v1/${path}`, {
    method: 'POST',
    headers: {
      apikey: SUPABASE_ANON_KEY,
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(body),
  })
  const data = await response.json().catch(() => ({}))
  return { ok: response.ok, status: response.status, data }
}

// الدخول بالبريد وكلمة المرور عبر Supabase Auth.
// عند النجاح نعيد access_token ليُستبدل بجلسة صحتي في الخادم.
export async function signInWithSupabaseEmail(email, password) {
  const { ok, data } = await supabaseAuthRequest('token?grant_type=password', {
    email,
    password,
  })
  if (!ok || !data.access_token) {
    return {
      success: false,
      message: 'بيانات الدخول غير صحيحة، أو لم تؤكّد بريدك الإلكتروني بعد',
    }
  }
  return { success: true, accessToken: data.access_token }
}

// إنشاء حساب بريد جديد عبر Supabase Auth. مع تفعيل تأكيد البريد في لوحة
// Supabase لن تأتي جلسة فورًا: تصل رسالة تأكيد، ورابطها يعود إلى
// /auth/callback فيكمل الدخول تلقائيًا.
export async function signUpWithSupabaseEmail(email, password, fullName) {
  // رابط التأكيد في الرسالة يعود إلى صفحة الاستقبال عندنا (redirect_to)
  const { ok, data } = await supabaseAuthRequest(
    `signup?redirect_to=${encodeURIComponent(callbackUrl())}`,
    {
      email,
      password,
      data: fullName ? { full_name: fullName } : undefined,
    }
  )
  if (!ok) {
    const raw = `${data.msg || data.message || data.error_description || ''}`.toLowerCase()
    if (raw.includes('already') || raw.includes('registered') || raw.includes('exists')) {
      return { success: false, message: 'هذا البريد مسجّل بالفعل، سجّل الدخول بدلًا من إنشاء حساب' }
    }
    if (raw.includes('password')) {
      return { success: false, message: 'كلمة المرور ضعيفة، اختر كلمة مرور أطول' }
    }
    return { success: false, message: 'تعذر إنشاء الحساب، تحقق من البريد وحاول مرة أخرى' }
  }
  // إن كان تأكيد البريد معطّلًا في Supabase تأتي جلسة فورًا
  if (data.access_token) {
    return { success: true, accessToken: data.access_token, needsConfirmation: false }
  }
  return { success: true, accessToken: null, needsConfirmation: true }
}

// قراءة نتيجة العودة من Supabase في صفحة الاستقبال: الرمز أو الخطأ يأتيان
// في جزء الرابط بعد #. نمسح الجزء من شريط العنوان فورًا حتى لا يبقى الرمز
// في سجل المتصفح.
export function readAuthCallback() {
  const hash = window.location.hash.startsWith('#')
    ? window.location.hash.slice(1)
    : window.location.hash
  const params = new URLSearchParams(hash)
  const query = new URLSearchParams(window.location.search)
  const result = {
    accessToken: params.get('access_token'),
    error:
      params.get('error_description') ||
      query.get('error_description') ||
      params.get('error') ||
      query.get('error'),
  }
  if (window.location.hash || window.location.search) {
    window.history.replaceState(null, '', window.location.pathname)
  }
  return result
}
