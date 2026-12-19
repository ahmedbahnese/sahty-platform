import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Heart } from 'lucide-react'
import { useAuth } from '../contexts/AuthContext'
import { useLanguage } from '../contexts/LanguageContext'
import { useNotifications } from '../contexts/NotificationContext'
import { readAuthCallback, updateSupabasePassword } from '../lib/supabaseAuth'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

// صفحة استقبال العودة من Supabase Auth بعد الدخول بجوجل أو ميكروسوفت
// أو الضغط على رابط تأكيد البريد. تستبدل الرمز بجلسة صحتي ثم تنتقل
// إلى لوحة التحكم. وعند العودة من رابط استرجاع كلمة المرور
// (type=recovery) تعرض نموذج تعيين كلمة مرور جديدة بدل الدخول.
export default function AuthCallbackPage() {
  const { t } = useLanguage()
  const { loginWithSupabase } = useAuth()
  const notifications = useNotifications()
  const navigate = useNavigate()
  const [error, setError] = useState('')
  const [recoveryToken, setRecoveryToken] = useState(null)
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [saving, setSaving] = useState(false)
  const [passwordSaved, setPasswordSaved] = useState(false)
  const started = useRef(false)

  useEffect(() => {
    if (started.current) return
    started.current = true

    const { accessToken, type, error: callbackError } = readAuthCallback()
    if (!accessToken) {
      setError(
        callbackError
          ? 'لم يكتمل تسجيل الدخول، حاول مرة أخرى من صفحة تسجيل الدخول'
          : 'رابط الدخول غير صالح أو منتهي الصلاحية، سجّل الدخول مرة أخرى'
      )
      return
    }

    if (type === 'recovery') {
      setRecoveryToken(accessToken)
      return
    }

    loginWithSupabase(accessToken).then((result) => {
      if (result.success) {
        notifications.success(
          result.isNew
            ? t('تم إنشاء حسابك في صحتي، أهلًا بك.')
            : t('تم تسجيل الدخول بنجاح. جارٍ فتح لوحة التحكم.'),
          t('تم تسجيل الدخول')
        )
        const returnTo = sessionStorage.getItem('sahty_return_to')
        sessionStorage.removeItem('sahty_return_to')
        navigate(returnTo && !returnTo.startsWith('/login') ? returnTo : '/dashboard', { replace: true })
      } else {
        setError(result.message || 'تعذر إتمام تسجيل الدخول، حاول مرة أخرى')
      }
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const handleSetPassword = async (event) => {
    event.preventDefault()
    setError('')
    if (password.length < 6) {
      setError('كلمة المرور قصيرة، اختر 6 أحرف على الأقل')
      return
    }
    if (password !== confirmPassword) {
      setError('كلمتا المرور غير متطابقتين')
      return
    }
    setSaving(true)
    try {
      const result = await updateSupabasePassword(recoveryToken, password)
      if (result.success) {
        setPasswordSaved(true)
      } else {
        setError(result.message)
      }
    } catch {
      setError('تعذر تعيين كلمة المرور، حاول مرة أخرى')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-blue-50 to-indigo-100 flex items-center justify-center py-12 px-4 sm:px-6 lg:px-8">
      <div className="max-w-md w-full">
        <div className="bg-white rounded-2xl shadow-xl p-8 text-center">
          <div className="flex justify-center mb-4">
            <div className="bg-blue-100 p-3 rounded-full">
              <Heart className="h-8 w-8 text-blue-600" />
            </div>
          </div>
          {passwordSaved ? (
            <>
              <h2 className="text-2xl font-bold text-gray-900">{t('تم تعيين كلمة المرور')}</h2>
              <p className="mt-3 text-gray-600">
                {t('يمكنك الآن تسجيل الدخول ببريدك وكلمة المرور الجديدة.')}
              </p>
              <Link
                to="/login"
                className="mt-6 inline-block font-medium text-blue-600 hover:text-blue-500"
              >
                {t('الذهاب إلى صفحة تسجيل الدخول')}
              </Link>
            </>
          ) : recoveryToken ? (
            <>
              <h2 className="text-2xl font-bold text-gray-900">{t('تعيين كلمة مرور جديدة')}</h2>
              <form onSubmit={handleSetPassword} className="mt-6 space-y-4 text-right">
                <div>
                  <Label htmlFor="new-password">{t('كلمة المرور الجديدة')}</Label>
                  <Input
                    id="new-password"
                    type="password"
                    required
                    value={password}
                    onChange={(event) => setPassword(event.target.value)}
                    className="mt-1"
                  />
                </div>
                <div>
                  <Label htmlFor="confirm-password">{t('تأكيد كلمة المرور')}</Label>
                  <Input
                    id="confirm-password"
                    type="password"
                    required
                    value={confirmPassword}
                    onChange={(event) => setConfirmPassword(event.target.value)}
                    className="mt-1"
                  />
                </div>
                {error && (
                  <p className="text-sm text-red-600" role="alert">{t(error)}</p>
                )}
                <Button type="submit" className="w-full" disabled={saving}>
                  {saving ? t('جارٍ الحفظ...') : t('حفظ كلمة المرور')}
                </Button>
              </form>
            </>
          ) : error ? (
            <>
              <h2 className="text-2xl font-bold text-gray-900">{t('لم يتم تسجيل الدخول')}</h2>
              <p className="mt-3 text-gray-600" role="alert">{t(error)}</p>
              <Link
                to="/login"
                className="mt-6 inline-block font-medium text-blue-600 hover:text-blue-500"
              >
                {t('العودة إلى صفحة تسجيل الدخول')}
              </Link>
            </>
          ) : (
            <>
              <h2 className="text-2xl font-bold text-gray-900">{t('جارٍ تسجيل الدخول…')}</h2>
              <p className="mt-3 text-gray-600">{t('لحظات ونفتح لك لوحة التحكم')}</p>
            </>
          )}
        </div>
      </div>
    </div>
  )
}
