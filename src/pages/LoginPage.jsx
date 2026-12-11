import { useState } from 'react'
import { useLanguage } from '../contexts/LanguageContext'
import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '../contexts/AuthContext'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Heart, Eye, EyeOff, UserRound, Lock, Stethoscope, HeartPulse, Hospital, FlaskConical, Pill, ScanLine, Droplets } from 'lucide-react'
import { useNotifications } from '../contexts/NotificationContext'
import {
  supabaseAuthConfigured,
  supabaseAzureEnabled,
  startOAuthSignIn,
  signInWithSupabaseEmail,
  signUpWithSupabaseEmail,
} from '../lib/supabaseAuth'

// شعارات جوجل وميكروسوفت الرسمية بألوانها (SVG مضمّن، بلا صور خارجية)
function GoogleIcon() {
  return (
    <svg className="h-5 w-5" viewBox="0 0 24 24" aria-hidden="true">
      <path fill="#4285F4" d="M23.5 12.3c0-.9-.1-1.5-.3-2.2H12v4.3h6.5c-.1 1.1-.8 2.7-2.4 3.8l3.7 2.9c2.3-2.1 3.7-5.1 3.7-8.8z"/>
      <path fill="#34A853" d="M12 24c3.2 0 5.9-1.1 7.9-2.9l-3.7-2.9c-1 .7-2.4 1.2-4.2 1.2-3.2 0-5.9-2.1-6.8-5L1.3 17.2C3.3 21.2 7.3 24 12 24z"/>
      <path fill="#FBBC05" d="M5.2 14.4c-.2-.7-.4-1.5-.4-2.4s.1-1.7.4-2.4L1.3 6.8C.5 8.4 0 10.1 0 12s.5 3.6 1.3 5.2l3.9-2.8z"/>
      <path fill="#EA4335" d="M12 4.7c1.8 0 3 .8 3.7 1.4l3.3-3.2C17.9 1.1 15.2 0 12 0 7.3 0 3.3 2.8 1.3 6.8l3.9 2.8c.9-2.8 3.6-4.9 6.8-4.9z"/>
    </svg>
  )
}

function MicrosoftIcon() {
  return (
    <svg className="h-5 w-5" viewBox="0 0 24 24" aria-hidden="true">
      <path fill="#F25022" d="M2 2h9.5v9.5H2z"/>
      <path fill="#7FBA00" d="M12.5 2H22v9.5h-9.5z"/>
      <path fill="#00A4EF" d="M2 12.5h9.5V22H2z"/>
      <path fill="#FFB900" d="M12.5 12.5H22V22h-9.5z"/>
    </svg>
  )
}

export default function LoginPage() {
  const { t } = useLanguage()
  const [formData, setFormData] = useState({
    identifier: '',
    password: ''
  })
  const [showPassword, setShowPassword] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  // الدخول بالبريد عبر Supabase Auth (نموذج منفصل عن نموذج صحتي العادي)
  const [showSupabaseEmail, setShowSupabaseEmail] = useState(false)
  const [supabaseEmailMode, setSupabaseEmailMode] = useState('signin')
  const [supabaseForm, setSupabaseForm] = useState({ name: '', email: '', password: '' })
  const [supabaseLoading, setSupabaseLoading] = useState(false)
  const [supabaseNotice, setSupabaseNotice] = useState('')
  
  const { login, loginWithSupabase } = useAuth()
  const notifications = useNotifications()
  const navigate = useNavigate()
  const demoAccounts = [
    { email: 'doctor@sehaty.com', label: 'الطبيب', icon: Stethoscope, className: 'border-blue-100 text-blue-700' },
    { email: 'nurse@sehaty.com', label: 'التمريض', icon: HeartPulse, className: 'border-rose-100 text-rose-700' },
    { email: 'hospital@sehaty.com', label: 'المستشفى', icon: Hospital, className: 'border-indigo-100 text-indigo-700' },
    { email: 'lab@sehaty.com', label: 'المعمل', icon: FlaskConical, className: 'border-emerald-100 text-emerald-700' },
    { email: 'pharma@sehaty.com', label: 'الصيدلية', icon: Pill, className: 'border-amber-100 text-amber-700' },
    { email: 'rad@sehaty.com', label: 'مركز الأشعة', icon: ScanLine, className: 'border-violet-100 text-violet-700' },
    { email: 'bloodbank@sehaty.com', label: 'بنك الدم', icon: Droplets, className: 'border-red-100 text-red-700' },
  ]
  const showDemoAccounts = import.meta.env.VITE_ENABLE_DEMO_ACCOUNTS === 'true'
  const demoPassword = import.meta.env.VITE_DEMO_PASSWORD || ''
  const selectDemoAccount = (email) => {
    setFormData({ identifier: email, password: demoPassword })
    setError('')
  }

  const handleChange = (e) => {
    setFormData({
      ...formData,
      [e.target.name]: e.target.value
    })
    setError('')
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    setLoading(true)
    setError('')

    try {
      const result = await login(formData.identifier, formData.password)

      if (result.success) {
        notifications.success(t('تم تسجيل الدخول بنجاح. جارٍ فتح لوحة التحكم.'), t('تم تسجيل الدخول'))
        const type = result.user?.user_type
        if (type === 'admin' || type === 'super_admin') {
          navigate('/admin')
        } else {
          navigate('/dashboard')
        }
      } else if (result.pending_review) {
        // الحساب موجود لكنه بانتظار اعتماد الإدارة أو مرفوض
        navigate('/pending', { state: { status: result.provider_status || 'pending' } })
      } else {
        setError(result.message)
        notifications.error(result.message ? t(result.message) : t('تحقق من بيانات الدخول وحاول مرة أخرى.'), t('لم يتم تسجيل الدخول'))
      }
    } catch {
      setError('حدث خطأ غير متوقع')
      notifications.error(t('تعذر الاتصال بالخادم. تحقق من الاتصال وحاول مرة أخرى.'), t('لم يتم تسجيل الدخول'))
    } finally {
      setLoading(false)
    }
  }

  const finishSupabaseSignIn = async (accessToken) => {
    const result = await loginWithSupabase(accessToken)
    if (result.success) {
      notifications.success(t('تم تسجيل الدخول بنجاح. جارٍ فتح لوحة التحكم.'), t('تم تسجيل الدخول'))
      navigate('/dashboard')
    } else {
      setError(result.message)
      notifications.error(result.message ? t(result.message) : t('تحقق من بيانات الدخول وحاول مرة أخرى.'), t('لم يتم تسجيل الدخول'))
    }
  }

  const handleSupabaseEmailSubmit = async (e) => {
    e.preventDefault()
    setSupabaseLoading(true)
    setError('')
    setSupabaseNotice('')
    try {
      if (supabaseEmailMode === 'signup') {
        const result = await signUpWithSupabaseEmail(
          supabaseForm.email.trim(),
          supabaseForm.password,
          supabaseForm.name.trim()
        )
        if (!result.success) {
          setError(result.message)
        } else if (result.needsConfirmation) {
          setSupabaseNotice('تم إنشاء الحساب. أرسلنا رسالة تأكيد إلى بريدك — افتحها واضغط رابط التأكيد وسيتم تسجيل دخولك تلقائيًا.')
          setSupabaseEmailMode('signin')
        } else {
          await finishSupabaseSignIn(result.accessToken)
        }
      } else {
        const result = await signInWithSupabaseEmail(
          supabaseForm.email.trim(),
          supabaseForm.password
        )
        if (!result.success) {
          setError(result.message)
        } else {
          await finishSupabaseSignIn(result.accessToken)
        }
      }
    } catch {
      setError('حدث خطأ غير متوقع')
      notifications.error(t('تعذر الاتصال بالخادم. تحقق من الاتصال وحاول مرة أخرى.'), t('لم يتم تسجيل الدخول'))
    } finally {
      setSupabaseLoading(false)
    }
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-blue-50 to-indigo-100 flex items-center justify-center py-12 px-4 sm:px-6 lg:px-8">
      <div className="max-w-md w-full space-y-8">
        <div className="bg-white rounded-2xl shadow-xl p-8">
          {/* الرأس */}
          <div className="text-center mb-8">
            <div className="flex justify-center mb-4">
              <div className="bg-blue-100 p-3 rounded-full">
                <Heart className="h-8 w-8 text-blue-600" />
              </div>
            </div>
            <h2 className="text-3xl font-bold text-gray-900">
              {t('تسجيل الدخول')}
            </h2>
            <p className="mt-2 text-gray-600">
              {t('أدخل اسم المستخدم أو رقم الهاتف أو البريد الإلكتروني وكلمة المرور')}
            </p>
          </div>

          <p className="sr-only" aria-live="assertive">{t(error)}</p>

          {showDemoAccounts && <section className="mb-6 rounded-2xl border border-cyan-100 bg-cyan-50/70 p-4" aria-label={t('حسابات التجربة')}>
            <div className="mb-3 flex items-center justify-between"><div><h3 className="font-bold text-cyan-950">{t('تجربة الخدمات حسب الدور')}</h3><p className="mt-1 text-xs text-cyan-700">{t('اختر دورًا لملء بيانات الدخول تلقائيًا')}</p></div><span className="rounded-full bg-white px-2 py-1 text-[10px] font-bold text-cyan-700">{t('بيئة اختبار')}</span></div>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">{demoAccounts.map(({ email, label, icon: Icon, className }) => <button key={email} type="button" onClick={() => selectDemoAccount(email)} className={`flex min-h-16 flex-col items-center justify-center gap-1 rounded-xl border bg-white px-2 py-2 text-xs font-semibold transition hover:-translate-y-0.5 hover:shadow-sm focus:outline-none focus:ring-2 focus:ring-cyan-500 ${className}`}><Icon className="h-5 w-5" aria-hidden="true"/><span>{t(label)}</span></button>)}</div>
            <p className="mt-3 text-center text-[11px] text-cyan-800">{t('كلمة مرور التجربة مضبوطة من Secret في بيئة الاختبار.')}</p>
          </section>}

          {/* النموذج */}
          <form onSubmit={handleSubmit} className="space-y-6">
            <div>
              <Label htmlFor="identifier" className="text-gray-700">
                {t('اسم المستخدم أو الهاتف أو البريد الإلكتروني')}
              </Label>
              <div className="mt-1 relative">
                <Input
                  id="identifier"
                  name="identifier"
                  type="text"
                  required
                  value={formData.identifier}
                  onChange={handleChange}
                  className="pl-10"
                  placeholder={t('أدخل اسم المستخدم أو الهاتف أو البريد')}
                />
                <UserRound className="h-5 w-5 text-gray-400 absolute left-3 top-1/2 transform -translate-y-1/2" />
              </div>
            </div>

            <div>
              <Label htmlFor="password" className="text-gray-700">
                {t('كلمة المرور')}
              </Label>
              <div className="mt-1 relative">
                <Input
                  id="password"
                  name="password"
                  type={showPassword ? 'text' : 'password'}
                  required
                  value={formData.password}
                  onChange={handleChange}
                  className="pl-10 pr-10"
                  placeholder={t('أدخل كلمة المرور')}
                />
                <Lock className="h-5 w-5 text-gray-400 absolute left-3 top-1/2 transform -translate-y-1/2" />
                <button
                  type="button"
                  onClick={() => setShowPassword(!showPassword)}
                  className="absolute right-3 top-1/2 transform -translate-y-1/2 text-gray-400 hover:text-gray-600"
                >
                  {showPassword ? <EyeOff className="h-5 w-5" /> : <Eye className="h-5 w-5" />}
                </button>
              </div>
            </div>

            <div className="flex items-center justify-between">
              <div className="flex items-center">
                <input
                  id="remember-me"
                  name="remember-me"
                  type="checkbox"
                  className="h-4 w-4 text-blue-600 focus:ring-blue-500 border-gray-300 rounded"
                />
                <label htmlFor="remember-me" className="mr-2 block text-sm text-gray-700">
                  {t('تذكرني')}
                </label>
              </div>

              <div className="text-sm">
                <Link to="/forgot-password" className="font-medium text-blue-600 hover:text-blue-500">
                  {t('نسيت كلمة المرور؟')}
                </Link>
              </div>
            </div>

            <Button
              type="submit"
              className="w-full"
              disabled={loading}
            >
              {loading ? t('جاري تسجيل الدخول...') : t('تسجيل الدخول')}
            </Button>

          </form>

          {/* الدخول عبر Supabase Auth: جوجل / ميكروسوفت / بريد إلكتروني.
              يظهر فقط عند ضبط متغيرات Supabase في بيئة النشر. */}
          {supabaseAuthConfigured && (
            <div className="mt-6">
              <div className="relative">
                <div className="absolute inset-0 flex items-center" aria-hidden="true">
                  <div className="w-full border-t border-gray-200" />
                </div>
                <div className="relative flex justify-center">
                  <span className="bg-white px-3 text-sm text-gray-500">{t('أو تابع عبر')}</span>
                </div>
              </div>

              <div className={`mt-4 grid grid-cols-1 gap-3 ${supabaseAzureEnabled ? 'sm:grid-cols-2' : ''}`}>
                <button
                  type="button"
                  onClick={() => startOAuthSignIn('google')}
                  className="flex items-center justify-center gap-2 rounded-xl border border-gray-300 bg-white px-4 py-2.5 font-semibold text-gray-700 transition hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-blue-500"
                >
                  <GoogleIcon />
                  {t('الدخول بجوجل')}
                </button>
                {supabaseAzureEnabled && (
                  <button
                    type="button"
                    onClick={() => startOAuthSignIn('azure')}
                    className="flex items-center justify-center gap-2 rounded-xl border border-gray-300 bg-white px-4 py-2.5 font-semibold text-gray-700 transition hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-blue-500"
                  >
                    <MicrosoftIcon />
                    {t('الدخول بميكروسوفت')}
                  </button>
                )}
              </div>

              {!showSupabaseEmail ? (
                <button
                  type="button"
                  onClick={() => setShowSupabaseEmail(true)}
                  className="mt-3 w-full text-center text-sm font-medium text-blue-600 hover:text-blue-500"
                >
                  {t('الدخول بالبريد الإلكتروني عبر Supabase')}
                </button>
              ) : (
                <form onSubmit={handleSupabaseEmailSubmit} className="mt-4 space-y-3 rounded-2xl border border-gray-200 bg-gray-50 p-4">
                  <p className="text-sm font-semibold text-gray-700">
                    {supabaseEmailMode === 'signup'
                      ? t('إنشاء حساب بالبريد الإلكتروني')
                      : t('الدخول بالبريد الإلكتروني')}
                  </p>
                  {supabaseEmailMode === 'signup' && (
                    <Input
                      type="text"
                      value={supabaseForm.name}
                      onChange={(e) => setSupabaseForm({ ...supabaseForm, name: e.target.value })}
                      placeholder={t('الاسم الكامل')}
                      aria-label={t('الاسم الكامل')}
                    />
                  )}
                  <Input
                    type="email"
                    required
                    value={supabaseForm.email}
                    onChange={(e) => setSupabaseForm({ ...supabaseForm, email: e.target.value })}
                    placeholder={t('البريد الإلكتروني')}
                    aria-label={t('البريد الإلكتروني')}
                  />
                  <Input
                    type="password"
                    required
                    minLength={8}
                    value={supabaseForm.password}
                    onChange={(e) => setSupabaseForm({ ...supabaseForm, password: e.target.value })}
                    placeholder={t('كلمة المرور (8 أحرف على الأقل)')}
                    aria-label={t('كلمة المرور')}
                  />
                  {supabaseNotice && (
                    <p className="rounded-xl bg-emerald-50 p-3 text-sm text-emerald-800" role="status">
                      {t(supabaseNotice)}
                    </p>
                  )}
                  <Button type="submit" className="w-full" disabled={supabaseLoading}>
                    {supabaseLoading
                      ? t('جارٍ التنفيذ…')
                      : supabaseEmailMode === 'signup'
                        ? t('إنشاء الحساب')
                        : t('تسجيل الدخول بالبريد')}
                  </Button>
                  <button
                    type="button"
                    onClick={() => {
                      setSupabaseEmailMode(supabaseEmailMode === 'signup' ? 'signin' : 'signup')
                      setError('')
                      setSupabaseNotice('')
                    }}
                    className="w-full text-center text-sm font-medium text-blue-600 hover:text-blue-500"
                  >
                    {supabaseEmailMode === 'signup'
                      ? t('لديك حساب بالفعل؟ سجّل الدخول')
                      : t('ليس لديك حساب بريد؟ أنشئ حسابًا')}
                  </button>
                </form>
              )}
            </div>
          )}

          {/* رابط التسجيل */}
          <div className="mt-6 text-center">
            <p className="text-gray-600">
              {t('ليس لديك حساب؟')}{' '}
              <Link to="/register" className="font-medium text-blue-600 hover:text-blue-500">
                {t('إنشاء حساب جديد')}
              </Link>
            </p>
          </div>
        </div>

        {/* روابط إضافية */}
        <div className="text-center">
          <Link to="/" className="text-blue-600 hover:text-blue-500 text-sm">
            {t('العودة إلى الصفحة الرئيسية')}
          </Link>
        </div>
      </div>
    </div>
  )
}

