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
import ProviderDocumentsField, {
  appendProviderDocuments, providerDocumentError,
} from '../components/ProviderDocumentsField'

// صفحة استقبال العودة من Supabase Auth بعد الدخول بجوجل أو ميكروسوفت
// أو الضغط على رابط تأكيد البريد. تستبدل الرمز بجلسة صحتي ثم تنتقل
// إلى لوحة التحكم. وعند العودة من رابط استرجاع كلمة المرور
// (type=recovery) تعرض نموذج تعيين كلمة مرور جديدة بدل الدخول.
//
// المرحلة 6 — «كمّل حسابك»: أول مرة (is_new من رد الدخول القائم) أو غياب
// الهاتف في بيانات الجلسة القائمة (profile.phone) تظهر شاشة إكمال قبل
// لوحة التحكم: هاتف + موافقة + اختيار نوع (افتراضي مريض من 7). الهاتف
// يُحفظ بـPUT /api/auth/profile القائم. اختيار نوع مهني لا يفعّل حسابًا
// مهنيًا فورًا ولا يربط حسابًا مميزًا عبر OAuth (الخادم يرفض ذلك أصلًا):
// طبيب/تمريض يوجَّه لطلب الاعتماد القائم POST /api/auth/apply-role ويبقى
// مريضًا حتى الاعتماد، وباقي الأنواع المؤسسية تُسجَّل بطلب اعتماد منفصل
// من صفحة إنشاء حساب. المستخدم المكتمل يعدي مباشرة، ويمكن التخطي حتى
// لا يُحبس مستخدم حالي ناقص الهاتف.
const ACCOUNT_TYPES = [
  { value: 'patient', label: 'مريض / مستخدم' },
  { value: 'doctor', label: 'طبيب' },
  { value: 'pharmacy', label: 'صيدلية' },
  { value: 'lab', label: 'معمل تحاليل' },
  { value: 'radiology_center', label: 'مركز أشعة' },
  { value: 'hospital', label: 'مستشفى / مركز طبي' },
  { value: 'nurse', label: 'ممرض / ممرضة' },
]
const APPLY_ROLE_TYPES = new Set(['doctor', 'nurse'])

export default function AuthCallbackPage() {
  const { t } = useLanguage()
  const { loginWithSupabase, applyRole, acceptTerms, logout } = useAuth()
  const notifications = useNotifications()
  const navigate = useNavigate()
  const [error, setError] = useState('')
  const [recoveryToken, setRecoveryToken] = useState(null)
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [saving, setSaving] = useState(false)
  const [passwordSaved, setPasswordSaved] = useState(false)
  const [needsCompletion, setNeedsCompletion] = useState(false)
  const [completionDone, setCompletionDone] = useState('')
  const [completion, setCompletion] = useState({
    phone: '', accountType: 'patient', specialization: '', qualification: '', consent: false,
  })
  const [documentFiles, setDocumentFiles] = useState({})
  // موافقة الشروط (Phase 3): جديد جوجل يوافق قبل إنشاء الحساب،
  // وقديم بلا موافقة يوافق قبل الإكمال/لوحة التحكم — بلا تخطي.
  const [needsTerms, setNeedsTerms] = useState(false)
  const [termsConsent, setTermsConsent] = useState(false)
  const [termsVersion, setTermsVersion] = useState('')
  const [pendingAccessToken, setPendingAccessToken] = useState(null)
  const [pendingResult, setPendingResult] = useState(null)
  const started = useRef(false)

  const goToDashboard = () => {
    const returnTo = sessionStorage.getItem('sahty_return_to')
    sessionStorage.removeItem('sahty_return_to')
    navigate(returnTo && !returnTo.startsWith('/login') ? returnTo : '/dashboard', { replace: true })
  }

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
        if (result.user?.terms_required) {
          // قديم بلا موافقة النسخة الحالية: موافقة صريحة أولًا.
          setPendingResult(result)
          setTermsVersion(result.user?.terms?.version || '')
          setNeedsTerms(true)
          return
        }
        notifications.success(
          result.isNew
            ? t('تم إنشاء حسابك في صحتي، أهلًا بك.')
            : t('تم تسجيل الدخول بنجاح. جارٍ فتح لوحة التحكم.'),
          t('تم تسجيل الدخول')
        )
        const hasPhone = Boolean(String(result.user?.profile?.phone || '').trim())
        if (result.isNew || !hasPhone) {
          setNeedsCompletion(true)
          return
        }
        goToDashboard()
      } else if (result.code === 'TERMS_REQUIRED' || result.termsRequired) {
        // حساب جديد: لم يُنشأ حساب بعد — موافقة صريحة ثم إعادة
        // الإرسال بنفس رمز الدخول ونسخة الشروط الحالية.
        setPendingAccessToken(accessToken)
        setTermsVersion(result.termsVersion || '')
        setNeedsTerms(true)
      } else {
        setError(result.message || 'تعذر إتمام تسجيل الدخول، حاول مرة أخرى')
      }
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const handleSetPassword = async (event) => {
    event.preventDefault()
    setError('')
    if (password.length < 8) {
      setError('كلمة المرور قصيرة، اختر 8 أحرف على الأقل')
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

  const afterTermsAccepted = (result) => {
    notifications.success(
      result.isNew
        ? t('تم إنشاء حسابك في صحتي، أهلًا بك.')
        : t('تم تسجيل الدخول بنجاح. جارٍ فتح لوحة التحكم.'),
      t('تم تسجيل الدخول')
    )
    const hasPhone = Boolean(String(result.user?.profile?.phone || '').trim())
    if (result.isNew || !hasPhone) {
      setNeedsCompletion(true)
      return
    }
    goToDashboard()
  }

  const handleAcceptTerms = async (event) => {
    event.preventDefault()
    setError('')
    if (!termsConsent) {
      setError('وافق على شروط الاستخدام وسياسة الخصوصية أولًا')
      return
    }
    setSaving(true)
    try {
      if (pendingAccessToken) {
        const result = await loginWithSupabase(pendingAccessToken, termsVersion)
        if (!result.success) {
          setError(result.message || 'تعذر إتمام تسجيل الدخول، حاول مرة أخرى')
          return
        }
        setPendingAccessToken(null)
        setNeedsTerms(false)
        afterTermsAccepted(result)
        return
      }
      const result = await acceptTerms(termsVersion, 'google')
      if (!result.success) {
        setError(result.message || 'تعذر تسجيل موافقتك الآن، حاول مرة أخرى')
        return
      }
      setNeedsTerms(false)
      afterTermsAccepted(pendingResult || { isNew: false, user: {} })
    } catch {
      setError('تعذر تسجيل موافقتك الآن، حاول مرة أخرى')
    } finally {
      setSaving(false)
    }
  }

  const handleCompleteAccount = async (event) => {
    event.preventDefault()
    setError('')
    const phone = completion.phone.replace(/[\s-]/g, '')
    if (!/^\+?\d{8,15}$/.test(phone)) {
      setError('رقم الهاتف غير صالح — اكتبه أرقاماً (8 إلى 15 رقماً)')
      return
    }
    if (!completion.consent) {
      setError('وافق على شروط الاستخدام وسياسة الخصوصية أولًا')
      return
    }
    if (APPLY_ROLE_TYPES.has(completion.accountType)) {
      const docError = providerDocumentError(documentFiles)
      if (docError) { setError(docError); return }
    }
    setSaving(true)
    try {
      // الموافقة مسجلة خادميًا (تكرارها لا ينشئ سجلًا ثانيًا) قبل
      // أي حفظ — بوابة الشروط تمنع حفظ الملف قبلها.
      const accepted = await acceptTerms(undefined, 'google')
      if (!accepted.success) {
        setError(accepted.message || 'وافق على شروط الاستخدام وسياسة الخصوصية أولًا')
        return
      }
      const response = await fetch('/api/auth/profile', {
        method: 'PUT',
        headers: {
          Authorization: `Bearer ${localStorage.getItem('token')}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ phone }),
      })
      const data = await response.json().catch(() => ({}))
      if (!response.ok) {
        setError(data.message || 'تعذر حفظ رقم الهاتف، حاول مرة أخرى')
        return
      }
      if (completion.accountType === 'patient') {
        goToDashboard()
        return
      }
      if (APPLY_ROLE_TYPES.has(completion.accountType)) {
        const body = new FormData()
        body.append('specialization', completion.specialization.trim())
        body.append('qualification', completion.qualification.trim())
        appendProviderDocuments(body, documentFiles)
        const result = await applyRole(completion.accountType, body)
        if (!result.success) {
          setError(result.message || 'حُفظ هاتفك، لكن تعذر إرسال طلب الاعتماد الآن')
          return
        }
        setCompletionDone('تم إرسال طلب الاعتماد للمراجعة. حسابك الحالي مريض ويظل متاحًا حتى يتم الاعتماد، ولن يتفعل الحساب المهني قبل ذلك.')
        return
      }
      // صيدلية/معمل/أشعة/مستشفى: لا مسار تقديم من حساب مريض قائم،
      // والتسجيل المهني لهذه الأنواع طلب اعتماد منفصل من صفحة إنشاء حساب.
      setCompletionDone('حُفظ هاتفك وحسابك الحالي مريض. تسجيل هذا النوع المهني يتم بطلب اعتماد منفصل من صفحة «إنشاء حساب جديد» (بعد تسجيل الخروج) ويراجَع قبل التفعيل — لن يتغير حسابك الحالي تلقائيًا.')
    } catch {
      setError('تعذر إكمال الحساب الآن، حاول مرة أخرى')
    } finally {
      setSaving(false)
    }
  }

  const isProfessionalChoice = completion.accountType !== 'patient'

  return (
    <div className="min-h-screen bg-page flex items-center justify-center py-12 px-4 sm:px-6 lg:px-8">
      <div className="max-w-md w-full">
        <div className="bg-surface rounded-2xl shadow-xl p-8 text-center">
          <div className="flex justify-center mb-4">
            <div className="bg-info-surface p-3 rounded-full">
              <Heart className="h-8 w-8 text-brand" />
            </div>
          </div>
          {passwordSaved ? (
            <>
              <h2 className="text-2xl font-bold text-ink">{t('تم تعيين كلمة المرور')}</h2>
              <p className="mt-3 text-ink-muted">
                {t('يمكنك الآن تسجيل الدخول ببريدك وكلمة المرور الجديدة.')}
              </p>
              <Link
                to="/login"
                className="mt-6 inline-block font-medium text-brand hover:opacity-80"
              >
                {t('الذهاب إلى صفحة تسجيل الدخول')}
              </Link>
            </>
          ) : recoveryToken ? (
            <>
              <h2 className="text-2xl font-bold text-ink">{t('تعيين كلمة مرور جديدة')}</h2>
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
                  <p className="text-sm text-danger" role="alert">{t(error)}</p>
                )}
                <Button type="submit" className="w-full bg-brand text-brand-contrast hover:bg-brand hover:opacity-90" disabled={saving}>
                  {saving ? t('جارٍ الحفظ...') : t('حفظ كلمة المرور')}
                </Button>
              </form>
            </>
          ) : needsTerms ? (
            <>
              <h2 className="text-2xl font-bold text-ink">{t('موافقة على شروط الاستخدام')}</h2>
              <p className="mt-2 text-sm leading-7 text-ink-muted">
                {t('عشان نكمل إنشاء حسابك أو دخولك، راجع شروط الاستخدام وسياسة الخصوصية الحالية ووافق عليها صراحة.')}
              </p>
              {termsVersion && (
                <p className="mt-2 text-sm font-bold text-ink">
                  {t('نسخة الشروط الحالية:')} <span dir="ltr">{termsVersion}</span>
                </p>
              )}
              <p className="mt-3 flex flex-wrap justify-center gap-x-4 gap-y-1 text-sm font-semibold">
                <a href="/terms" target="_blank" rel="noreferrer" className="text-brand hover:underline">
                  {t('قراءة شروط الاستخدام')}
                </a>
                <a href="/privacy" target="_blank" rel="noreferrer" className="text-brand hover:underline">
                  {t('قراءة سياسة الخصوصية')}
                </a>
              </p>
              <form onSubmit={handleAcceptTerms} className="mt-6 space-y-4 text-right">
                <label className="flex items-start gap-2 text-sm text-ink">
                  <input
                    type="checkbox"
                    required
                    checked={termsConsent}
                    onChange={(event) => setTermsConsent(event.target.checked)}
                    className="mt-1 h-4 w-4 rounded border-line accent-[var(--brand)]"
                  />
                  <span>{t('أوافق على شروط الاستخدام وسياسة الخصوصية')}</span>
                </label>
                {error && (
                  <p className="text-sm text-danger" role="alert">{t(error)}</p>
                )}
                <Button type="submit" className="w-full bg-brand text-brand-contrast hover:bg-brand hover:opacity-90" disabled={saving}>
                  {saving ? t('جارٍ تسجيل الموافقة...') : t('موافقة ومتابعة')}
                </Button>
                {!pendingAccessToken && (
                  <Button type="button" variant="outline" onClick={logout}
                    className="w-full border-line bg-surface text-ink hover:bg-surface-2">
                    {t('تسجيل الخروج')}
                  </Button>
                )}
              </form>
            </>
          ) : needsCompletion ? (
            completionDone ? (
              <>
                <h2 className="text-2xl font-bold text-ink">{t('كمّل حسابك')}</h2>
                <p className="mt-3 rounded-xl bg-success-surface p-3 text-sm text-success" role="status">{t(completionDone)}</p>
                <Button type="button" onClick={goToDashboard}
                  className="mt-6 w-full bg-brand text-brand-contrast hover:bg-brand hover:opacity-90">
                  {t('المتابعة إلى لوحة التحكم')}
                </Button>
              </>
            ) : (
              <>
                <h2 className="text-2xl font-bold text-ink">{t('كمّل حسابك')}</h2>
                <p className="mt-2 text-sm text-ink-muted">{t('خطوة أخيرة قبل لوحة التحكم: رقم هاتفك ونوع حسابك.')}</p>
                <form onSubmit={handleCompleteAccount} className="mt-6 space-y-4 text-right">
                  <div>
                    <Label htmlFor="complete-phone">{t('رقم الهاتف *')}</Label>
                    <Input
                      id="complete-phone"
                      type="tel"
                      required
                      value={completion.phone}
                      onChange={(event) => setCompletion({ ...completion, phone: event.target.value })}
                      placeholder="01xxxxxxxxx"
                      className="mt-1"
                    />
                  </div>
                  <div>
                    <Label htmlFor="complete-type">{t('نوع الحساب')}</Label>
                    <select
                      id="complete-type"
                      value={completion.accountType}
                      onChange={(event) => setCompletion({ ...completion, accountType: event.target.value })}
                      className="mt-1 block w-full rounded-md border border-line bg-surface px-3 py-2 text-sm text-ink"
                    >
                      {ACCOUNT_TYPES.map((type) => (
                        <option key={type.value} value={type.value}>{t(type.label)}</option>
                      ))}
                    </select>
                  </div>
                  {isProfessionalChoice && (
                    <p className="rounded-xl bg-warning-surface p-3 text-sm text-warning" role="note">
                      {t('اختيار نوع مهني لا يفعّل حسابًا مهنيًا فورًا: سيُرسَل طلب اعتماد للمراجعة، ويبقى حسابك مريضًا حتى يتم الاعتماد.')}
                    </p>
                  )}
                  {APPLY_ROLE_TYPES.has(completion.accountType) && (
                    <>
                      {completion.accountType === 'doctor' ? (
                        <div>
                          <Label htmlFor="complete-specialization">{t('التخصص')}</Label>
                          <Input
                            id="complete-specialization"
                            value={completion.specialization}
                            onChange={(event) => setCompletion({ ...completion, specialization: event.target.value })}
                            className="mt-1"
                          />
                        </div>
                      ) : (
                        <div>
                          <Label htmlFor="complete-qualification">{t('المؤهل التمريضي')}</Label>
                          <Input
                            id="complete-qualification"
                            value={completion.qualification}
                            onChange={(event) => setCompletion({ ...completion, qualification: event.target.value })}
                            className="mt-1"
                          />
                        </div>
                      )}
                      <ProviderDocumentsField files={documentFiles} onChange={setDocumentFiles} />
                    </>
                  )}
                  <label className="flex items-center gap-2 text-sm text-ink">
                    <input
                      type="checkbox"
                      required
                      checked={completion.consent}
                      onChange={(event) => setCompletion({ ...completion, consent: event.target.checked })}
                      className="h-4 w-4 rounded border-line accent-[var(--brand)]"
                    />
                    {t('أوافق على شروط الاستخدام وسياسة الخصوصية')}
                  </label>
                  {error && (
                    <p className="text-sm text-danger" role="alert">{t(error)}</p>
                  )}
                  <Button type="submit" className="w-full bg-brand text-brand-contrast hover:bg-brand hover:opacity-90" disabled={saving}>
                    {saving ? t('جارٍ الحفظ...') : t('حفظ ومتابعة')}
                  </Button>
                  <p className="text-center text-sm">
                    <button type="button" onClick={goToDashboard} className="font-medium text-ink-muted hover:text-ink">
                      {t('تخطي الآن')}
                    </button>
                  </p>
                </form>
              </>
            )
          ) : error ? (
            <>
              <h2 className="text-2xl font-bold text-ink">{t('لم يتم تسجيل الدخول')}</h2>
              <p className="mt-3 text-ink-muted" role="alert">{t(error)}</p>
              <Link
                to="/login"
                className="mt-6 inline-block font-medium text-brand hover:opacity-80"
              >
                {t('العودة إلى صفحة تسجيل الدخول')}
              </Link>
            </>
          ) : (
            <>
              <h2 className="text-2xl font-bold text-ink">{t('جارٍ تسجيل الدخول…')}</h2>
              <p className="mt-3 text-ink-muted">{t('لحظات ونفتح لك لوحة التحكم')}</p>
            </>
          )}
        </div>
      </div>
    </div>
  )
}
