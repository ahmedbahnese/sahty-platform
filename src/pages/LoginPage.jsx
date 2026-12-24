import { useState } from 'react'
import { useLanguage } from '../contexts/LanguageContext'
import { Link, useLocation, useNavigate } from 'react-router-dom'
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
  const [notice, setNotice] = useState('')
  
  const { login, loginWithSupabase } = useAuth()
  const notifications = useNotifications()
  const navigate = useNavigate()
  const location = useLocation()
  const returnTo = location.state?.from || sessionStorage.getItem('sahty_return_to') || ''
  const goAfterLogin = (user) => {
    sessionStorage.removeItem('sahty_return_to')
    if (returnTo && !returnTo.startsWith('/login')) navigate(returnTo, { replace: true })
    else navigate(user?.user_type === 'admin' || user?.user_type === 'super_admin' ? '/admin' : '/dashboard', { replace: true })
  }
  const demoAccounts = [
    { email: 'doctor@sehaty.com', label: 'الطبيب', icon: Stethoscope, className: 'border-line text-[var(--tone-blue)]' },
    { email: 'nurse@sehaty.com', label: 'التمريض', icon: HeartPulse, className: 'border-line text-[var(--tone-rose)]' },
    { email: 'hospital@sehaty.com', label: 'المستشفى', icon: Hospital, className: 'border-line text-[var(--tone-indigo)]' },
    { email: 'lab@sehaty.com', label: 'المعمل', icon: FlaskConical, className: 'border-line text-[var(--tone-emerald)]' },
    { email: 'pharma@sehaty.com', label: 'الصيدلية', icon: Pill, className: 'border-line text-[var(--tone-amber)]' },
    { email: 'rad@sehaty.com', label: 'مركز الأشعة', icon: ScanLine, className: 'border-line text-[var(--tone-violet)]' },
    { email: 'bloodbank@sehaty.com', label: 'بنك الدم', icon: Droplets, className: 'border-line text-[var(--tone-red)]' },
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
    setNotice('')
    try {
      const result = await login(formData.identifier, formData.password)
      if (result.success) {
        notifications.success(t('تم تسجيل الدخول بنجاح.'), t('تم تسجيل الدخول'))
        goAfterLogin(result.user)
        return
      }
      if (result.pending_review) {
        navigate('/pending', { state: { status: result.provider_status || 'pending' } })
        return
      }
      // Same single form: an email account created through email sign-up
      // signs in through the email service behind the scenes.
      if (supabaseAuthConfigured && formData.identifier.includes('@')) {
        const emailResult = await signInWithSupabaseEmail(formData.identifier.trim(), formData.password)
        if (emailResult.success) {
          const exchanged = await loginWithSupabase(emailResult.accessToken)
          if (exchanged.success) {
            notifications.success(t('تم تسجيل الدخول بنجاح.'), t('تم تسجيل الدخول'))
            goAfterLogin(exchanged.user)
            return
          }
          setError(exchanged.message || result.message)
          return
        }
      }
      setError(result.message || 'بيانات الدخول غير صحيحة')
    } catch {
      setError('تعذر الاتصال بالخادم. تحقق من الاتصال وحاول مرة أخرى.')
    } finally {
      setLoading(false)
    }
  }

  const resendConfirmation = async () => {
    if (!formData.identifier.includes('@')) { setError('اكتب بريدك الإلكتروني أولًا عشان نبعت رسالة التأكيد'); return }
    try {
      const res = await fetch('/api/auth/resend-confirmation', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: formData.identifier.trim() }),
      })
      const data = await res.json()
      setNotice(data.message || 'لو البريد مسجل ولسه ما اتأكدش، هتوصلك رسالة تأكيد جديدة.')
    } catch { setError('تعذر إرسال رسالة التأكيد الآن') }
  }

  return (
    <div className="min-h-screen bg-page flex items-center justify-center py-12 px-4 sm:px-6 lg:px-8">
      <div className="max-w-md w-full space-y-8">
        <div className="bg-surface rounded-2xl shadow-xl p-8">
          {/* الرأس */}
          <div className="text-center mb-8">
            <div className="flex justify-center mb-4">
              <div className="bg-info-surface p-3 rounded-full">
                <Heart className="h-8 w-8 text-brand" aria-hidden="true" />
              </div>
            </div>
            <h1 className="text-3xl font-bold text-ink">
              {t('تسجيل الدخول')}
            </h1>
            <p className="mt-2 text-ink-muted">
              {t('ادخل بحسابك للمتابعة')}
            </p>
          </div>

          {location.state?.message && <p className="mb-4 rounded-xl bg-info-surface p-3 text-sm text-info" role="status">{t(location.state.message)}</p>}
          {error && <p className="mb-4 rounded-xl bg-danger-surface p-3 text-sm text-danger" role="alert">{t(error)}</p>}
          {notice && <p className="mb-4 rounded-xl bg-success-surface p-3 text-sm text-success" role="status">{t(notice)}</p>}

          {showDemoAccounts && <section className="mb-6 rounded-2xl border border-line bg-info-surface p-4" aria-label={t('حسابات التجربة')}>
            <div className="mb-3 flex items-center justify-between"><div><h3 className="font-bold text-ink">{t('تجربة الخدمات حسب الدور')}</h3><p className="mt-1 text-xs text-info">{t('اختر دورًا لملء بيانات الدخول تلقائيًا')}</p></div><span className="rounded-full bg-surface px-2 py-1 text-[10px] font-bold text-info">{t('بيئة اختبار')}</span></div>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">{demoAccounts.map(({ email, label, icon: Icon, className }) => <button key={email} type="button" onClick={() => selectDemoAccount(email)} className={`flex min-h-16 flex-col items-center justify-center gap-1 rounded-xl border bg-surface px-2 py-2 text-xs font-semibold transition hover:-translate-y-0.5 hover:shadow-sm focus:outline-none focus:ring-2 focus:ring-brand ${className}`}><Icon className="h-5 w-5" aria-hidden="true"/><span>{t(label)}</span></button>)}</div>
            <p className="mt-3 text-center text-[11px] text-info">{t('كلمة مرور التجربة مضبوطة من Secret في بيئة الاختبار.')}</p>
          </section>}

          {/* النموذج */}
          <form onSubmit={handleSubmit} className="space-y-6">
            <div>
              <Label htmlFor="identifier" className="text-ink">
                {t('اسم المستخدم أو الهاتف أو البريد الإلكتروني')}
              </Label>
              <div className="mt-1 relative">
                <Input
                  id="identifier"
                  name="identifier"
                  type="text"
                  autoComplete="username"
                  required
                  value={formData.identifier}
                  onChange={handleChange}
                  className="pl-10"
                  placeholder={t('أدخل اسم المستخدم أو الهاتف أو البريد')}
                />
                <UserRound aria-hidden="true" className="h-5 w-5 text-ink-muted absolute left-3 top-1/2 transform -translate-y-1/2" />
              </div>
            </div>

            <div>
              <Label htmlFor="password" className="text-ink">
                {t('كلمة المرور')}
              </Label>
              <div className="mt-1 relative">
                <Input
                  id="password"
                  name="password"
                  autoComplete="current-password"
                  type={showPassword ? 'text' : 'password'}
                  required
                  value={formData.password}
                  onChange={handleChange}
                  className="pl-10 pr-12"
                  placeholder={t('أدخل كلمة المرور')}
                />
                <Lock aria-hidden="true" className="h-5 w-5 text-ink-muted absolute left-3 top-1/2 transform -translate-y-1/2" />
                <button
                  type="button"
                  onClick={() => setShowPassword(!showPassword)}
                  aria-label={showPassword ? t('إخفاء كلمة المرور') : t('إظهار كلمة المرور')}
                  aria-pressed={showPassword}
                  className="absolute right-0 top-1/2 flex h-11 w-11 -translate-y-1/2 items-center justify-center rounded-xl text-ink-muted hover:text-ink"
                >
                  {showPassword ? <EyeOff className="h-5 w-5" aria-hidden="true" /> : <Eye className="h-5 w-5" aria-hidden="true" />}
                </button>
              </div>
            </div>

            <div className="flex items-center justify-between">
              <div className="flex min-h-11 items-center">
                <input
                  id="remember-me"
                  name="remember-me"
                  type="checkbox"
                  className="h-5 w-5 shrink-0 text-brand focus:ring-brand border-line rounded"
                />
                <label htmlFor="remember-me" className="mr-2 flex min-h-11 cursor-pointer items-center px-1 text-sm text-ink">
                  {t('تذكرني')}
                </label>
              </div>

              <div className="text-sm">
                <Link to="/forgot-password" className="inline-flex min-h-11 items-center px-1 font-medium text-brand hover:opacity-80">
                  {t('نسيت كلمة المرور؟')}
                </Link>
              </div>
            </div>

            <Button
              type="submit"
              className="min-h-11 w-full bg-brand text-brand-contrast hover:bg-brand hover:opacity-90"
              disabled={loading}
            >
              {loading ? t('جاري تسجيل الدخول...') : t('تسجيل الدخول')}
            </Button>

            {/* إعادة إرسال التأكيد: سطر مستقل تحت زر الدخول (المرحلة 6) */}
            <p className="text-center text-sm">
              <button type="button" onClick={resendConfirmation} className="inline-flex min-h-11 items-center px-2 font-medium text-brand hover:opacity-80">
                {t('إعادة إرسال رسالة تأكيد البريد')}
              </button>
            </p>

          </form>

          {/* الدخول عبر Supabase Auth: جوجل / ميكروسوفت / بريد إلكتروني.
              يظهر فقط عند ضبط متغيرات Supabase في بيئة النشر. */}
          {supabaseAuthConfigured && (
            <div className="mt-6">
              <div className="relative">
                <div className="absolute inset-0 flex items-center" aria-hidden="true">
                  <div className="w-full border-t border-line" />
                </div>
                <div className="relative flex justify-center">
                  <span className="bg-surface px-3 text-sm text-ink-muted">{t('أو تابع عبر')}</span>
                </div>
              </div>

              <div className={`mt-4 grid grid-cols-1 gap-3 ${supabaseAzureEnabled ? 'sm:grid-cols-2' : ''}`}>
                <button
                  type="button"
                  onClick={() => { if (returnTo) sessionStorage.setItem('sahty_return_to', returnTo); startOAuthSignIn('google') }}
                  className="flex min-h-11 items-center justify-center gap-2 rounded-xl border border-line bg-surface px-4 py-2.5 font-semibold text-ink transition hover:bg-surface-2 focus:outline-none focus:ring-2 focus:ring-brand"
                >
                  <GoogleIcon />
                  {t('الدخول بجوجل')}
                </button>
                {supabaseAzureEnabled && (
                  <button
                    type="button"
                    onClick={() => { if (returnTo) sessionStorage.setItem('sahty_return_to', returnTo); startOAuthSignIn('azure') }}
                    className="flex min-h-11 items-center justify-center gap-2 rounded-xl border border-line bg-surface px-4 py-2.5 font-semibold text-ink transition hover:bg-surface-2 focus:outline-none focus:ring-2 focus:ring-brand"
                  >
                    <MicrosoftIcon />
                    {t('الدخول بميكروسوفت')}
                  </button>
                )}
              </div>

            </div>
          )}

          {/* رابط التسجيل */}
          <div className="mt-6 text-center">
            <p className="text-ink-muted">
              {t('حساب جديد؟')}{' '}
              <Link to="/register" className="inline-flex min-h-11 items-center px-1 font-medium text-brand hover:opacity-80">
                {t('إنشاء حساب جديد')}
              </Link>
            </p>
          </div>
        </div>

        {/* روابط إضافية */}
        <div className="text-center">
          <Link to="/" className="inline-flex min-h-11 items-center px-2 text-brand hover:opacity-80 text-sm">
            {t('العودة إلى الصفحة الرئيسية')}
          </Link>
        </div>
      </div>
    </div>
  )
}

