import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Heart, Mail } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { supabaseAuthConfigured, requestPasswordReset } from '../lib/supabaseAuth'
import { useLanguage } from '../contexts/LanguageContext'

// استرجاع كلمة المرور للحسابات المسجّلة بالبريد عبر Supabase Auth:
// نرسل رابطًا إلى البريد، والضغط عليه يعود إلى /auth/callback حيث
// يُعيَّن كلمة مرور جديدة. الحسابات القديمة (اسم مستخدم/هاتف وكلمة
// مرور) لا بريد مؤكد لها، فتتواصل مع الدعم.
export default function ForgotPasswordPage() {
  const { t } = useLanguage()
  const [email, setEmail] = useState('')
  const [loading, setLoading] = useState(false)
  const [sent, setSent] = useState(false)
  const [error, setError] = useState('')

  const handleSubmit = async (event) => {
    event.preventDefault()
    setError('')
    setLoading(true)
    try {
      const result = await requestPasswordReset(email.trim())
      if (result.success) {
        setSent(true)
      } else {
        setError('تعذر إرسال رابط الاسترجاع الآن، حاول مرة أخرى بعد قليل')
      }
    } catch {
      setError('تعذر إرسال رابط الاسترجاع الآن، حاول مرة أخرى بعد قليل')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-blue-50 to-indigo-100 flex items-center justify-center py-12 px-4 sm:px-6 lg:px-8">
      <div className="max-w-md w-full">
        <div className="bg-white rounded-2xl shadow-xl p-8">
          <div className="flex justify-center mb-4">
            <div className="bg-blue-100 p-3 rounded-full">
              <Heart className="h-8 w-8 text-blue-600" />
            </div>
          </div>
          <h2 className="text-2xl font-bold text-gray-900 text-center">{t('نسيت كلمة المرور؟')}</h2>

          {sent ? (
            <div className="mt-4 text-center">
              <p className="text-gray-700 leading-7">
                {t('إذا كان هذا البريد مسجّلًا لدينا، ستصلك رسالة فيها رابط لتعيين كلمة مرور جديدة. افتح الرسالة واضغط الرابط، وقد تصل خلال دقائق — تحقق أيضًا من مجلد الرسائل غير المرغوبة.')}
              </p>
              <Link
                to="/login"
                className="mt-6 inline-block font-medium text-blue-600 hover:text-blue-500"
              >
                {t('العودة إلى صفحة تسجيل الدخول')}
              </Link>
            </div>
          ) : (
            <>
              <p className="mt-3 text-gray-600 text-center leading-7">
                {t('أدخل البريد الإلكتروني الذي سجّلت به وسنرسل إليك رابطًا لتعيين كلمة مرور جديدة.')}
              </p>
              {supabaseAuthConfigured ? (
                <form onSubmit={handleSubmit} className="mt-6 space-y-4">
                  <div>
                    <Label htmlFor="reset-email">{t('البريد الإلكتروني')}</Label>
                    <Input
                      id="reset-email"
                      type="email"
                      required
                      dir="ltr"
                      value={email}
                      onChange={(event) => setEmail(event.target.value)}
                      placeholder="name@example.com"
                      className="mt-1"
                    />
                  </div>
                  {error && (
                    <p className="text-sm text-red-600" role="alert">{t(error)}</p>
                  )}
                  <Button type="submit" className="w-full" disabled={loading}>
                    {loading ? t('جارٍ الإرسال...') : t('إرسال رابط الاسترجاع')}
                  </Button>
                </form>
              ) : (
                <p className="mt-6 text-center text-gray-600 leading-7">
                  {t('استرجاع كلمة المرور بالبريد غير متاح حاليًا.')}
                </p>
              )}
              <div className="mt-6 border-t border-gray-100 pt-4 text-center">
                <p className="text-sm text-gray-600 leading-7">
                  {t('حسابك قديم باسم مستخدم أو رقم هاتف؟ راسلنا على')}{' '}
                  <a
                    href="mailto:saheaty@gmail.com"
                    className="inline-flex items-center gap-1 font-medium text-blue-600 hover:text-blue-500"
                    dir="ltr"
                  >
                    <Mail className="h-4 w-4" />
                    saheaty@gmail.com
                  </a>{' '}
                  {t('وسنساعدك في استعادة حسابك.')}
                </p>
                <Link
                  to="/login"
                  className="mt-3 inline-block font-medium text-blue-600 hover:text-blue-500"
                >
                  {t('العودة إلى صفحة تسجيل الدخول')}
                </Link>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  )
}
