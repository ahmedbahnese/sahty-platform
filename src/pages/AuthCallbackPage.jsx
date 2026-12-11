import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Heart } from 'lucide-react'
import { useAuth } from '../contexts/AuthContext'
import { useNotifications } from '../contexts/NotificationContext'
import { readAuthCallback } from '../lib/supabaseAuth'

// صفحة استقبال العودة من Supabase Auth بعد الدخول بجوجل أو ميكروسوفت
// أو الضغط على رابط تأكيد البريد. تستبدل الرمز بجلسة صحتي ثم تنتقل
// إلى لوحة التحكم.
export default function AuthCallbackPage() {
  const { loginWithSupabase } = useAuth()
  const notifications = useNotifications()
  const navigate = useNavigate()
  const [error, setError] = useState('')
  const started = useRef(false)

  useEffect(() => {
    if (started.current) return
    started.current = true

    const { accessToken, error: callbackError } = readAuthCallback()
    if (!accessToken) {
      setError(
        callbackError
          ? 'لم يكتمل تسجيل الدخول، حاول مرة أخرى من صفحة تسجيل الدخول'
          : 'رابط الدخول غير صالح أو منتهي الصلاحية، سجّل الدخول مرة أخرى'
      )
      return
    }

    loginWithSupabase(accessToken).then((result) => {
      if (result.success) {
        notifications.success(
          result.isNew
            ? 'تم إنشاء حسابك في صحتي، أهلًا بك.'
            : 'تم تسجيل الدخول بنجاح. جارٍ فتح لوحة التحكم.',
          'تم تسجيل الدخول'
        )
        navigate('/dashboard', { replace: true })
      } else {
        setError(result.message || 'تعذر إتمام تسجيل الدخول، حاول مرة أخرى')
      }
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  return (
    <div className="min-h-screen bg-gradient-to-br from-blue-50 to-indigo-100 flex items-center justify-center py-12 px-4 sm:px-6 lg:px-8">
      <div className="max-w-md w-full">
        <div className="bg-white rounded-2xl shadow-xl p-8 text-center">
          <div className="flex justify-center mb-4">
            <div className="bg-blue-100 p-3 rounded-full">
              <Heart className="h-8 w-8 text-blue-600" />
            </div>
          </div>
          {error ? (
            <>
              <h2 className="text-2xl font-bold text-gray-900">لم يتم تسجيل الدخول</h2>
              <p className="mt-3 text-gray-600" role="alert">{error}</p>
              <Link
                to="/login"
                className="mt-6 inline-block font-medium text-blue-600 hover:text-blue-500"
              >
                العودة إلى صفحة تسجيل الدخول
              </Link>
            </>
          ) : (
            <>
              <h2 className="text-2xl font-bold text-gray-900">جارٍ تسجيل الدخول…</h2>
              <p className="mt-3 text-gray-600">لحظات ونفتح لك لوحة التحكم</p>
            </>
          )}
        </div>
      </div>
    </div>
  )
}
