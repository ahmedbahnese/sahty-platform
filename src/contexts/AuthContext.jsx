import { createContext, useContext, useState, useEffect, useRef } from 'react'
import { translateText } from './LanguageContext'
import { fetchWithTimeout } from '../lib/fetchWithTimeout'
import { applyAccountThemePreference } from '../lib/theme'
import { getCurrentTermsVersion, rememberTermsVersion } from '../lib/terms'

const AuthContext = createContext()

export function useAuth() {
  const context = useContext(AuthContext)
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider')
  }
  return context
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  useEffect(() => { if (user?.theme_preference) applyAccountThemePreference(user.theme_preference) }, [user?.theme_preference])
  const [loading, setLoading] = useState(true)
  const [token, setToken] = useState(() => localStorage.getItem('token'))
  // نستخدم ref للـ token حتى يمكن استخدامه داخل fetchUserProfile بدون closures قديمة
  const tokenRef = useRef(token)

  const API_BASE = '/api'

  useEffect(() => {
    tokenRef.current = token
  }, [token])

  // يعمل مرة واحدة عند التحميل الأولي فقط لاستعادة الجلسة
  useEffect(() => {
    const storedToken = localStorage.getItem('token')
    if (storedToken) {
      fetchUserProfile(storedToken)
    } else {
      setLoading(false)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const fetchUserProfile = async (tokenToUse, isRetry = false) => {
    const activeToken = tokenToUse || tokenRef.current
    if (!activeToken) {
      setLoading(false)
      return
    }
    try {
      const response = await fetchWithTimeout(`${API_BASE}/auth/profile`, {
        headers: {
          'Authorization': `Bearer ${activeToken}`,
          'Content-Type': 'application/json'
        }
      })

      if (response.ok) {
        const data = await response.json()
        setUser(data.user)
        _rememberPreview(data.user)
      } else if (response.status === 401) {
        // Token منتهي الصلاحية أو غير صالح — تسجيل خروج صامت
        _clearSession()
      }
      // أي خطأ آخر (500، network error) → نبقي المستخدم مسجلاً دخوله
    } catch {
      // خطأ شبكة/مهلة أو الخادم غير متاح — لا نسجّل خروج المستخدم،
      // ونعيد المحاولة مرة في الخلفية حتى تعود الجلسة بلا تحديث يدوي.
      console.warn('تعذّر التحقق من الجلسة — الخادم غير متاح مؤقتاً')
      if (!isRetry) setTimeout(() => fetchUserProfile(activeToken, true), 5000)
    } finally {
      setLoading(false)
    }
  }

  const _clearSession = () => {
    setUser(null)
    setToken(null)
    tokenRef.current = null
    localStorage.removeItem('token')
    // الخروج يصفّر وضع تبديل الدور على الجهاز أيضًا — الدخول التالي يبدأ
    // دائمًا بالدور الحقيقي.
    localStorage.removeItem('sahty-role-switch')
  }

  // حفظ اختيار الدور على الجهاز (الجلسة نفسها تحمل الدور من الخادم،
  // وهذا مرآة محلية فقط تُمسح عند الرجوع لمدير أو الخروج).
  const _rememberPreview = (nextUser) => {
    if (nextUser?.is_role_switched && nextUser?.switched_role) {
      localStorage.setItem('sahty-role-switch', nextUser.switched_role)
    } else {
      localStorage.removeItem('sahty-role-switch')
    }
  }

  const login = async (identifier, password) => {
    try {
      const response = await fetch(`${API_BASE}/auth/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ identifier, password })
      })
      const data = await response.json()

      if (response.ok) {
        tokenRef.current = data.token
        setToken(data.token)
        setUser(data.user)
        _rememberPreview(data.user)
        localStorage.setItem('token', data.token)
        return { success: true, user: data.user }
      } else {
        return {
          success: false,
          message: data.message,
          pending_review: data.pending_review || false,
          provider_status: data.provider_status || 'pending',
        }
      }
    } catch {
      return { success: false, message: translateText('خطأ في الاتصال بالخادم') }
    }
  }

  // استبدال رمز Supabase Auth (جوجل/ميكروسوفت/بريد) بجلسة صحتي المعتادة.
  // الخادم يتحقق من الرمز ويربطه بحساب المريض أو ينشئه، ويرفض الحسابات
  // المهنية والإدارية — تلك تدخل بكلمة المرور فقط.
  const loginWithSupabase = async (accessToken, termsVersion) => {
    try {
      const response = await fetch(`${API_BASE}/auth/supabase`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          access_token: accessToken,
          ...(termsVersion ? { terms_version: termsVersion } : {}),
        })
      })
      const data = await response.json()
      if (response.ok) {
        tokenRef.current = data.token
        setToken(data.token)
        setUser(data.user)
        _rememberPreview(data.user)
        localStorage.setItem('token', data.token)
        return { success: true, user: data.user, isNew: Boolean(data.is_new) }
      }
      return {
        success: false,
        message: data.message,
        code: data.code,
        termsRequired: Boolean(data.terms_required),
        termsVersion: data.terms_version || data.terms?.version,
      }
    } catch {
      return { success: false, message: translateText('خطأ في الاتصال بالخادم') }
    }
  }

  // موافقة صريحة على نسخة الشروط الحالية (قدامى/رفع نسخة).
  const acceptTerms = async (termsVersion, source = 'legacy_prompt') => {
    try {
      const version = termsVersion || await getCurrentTermsVersion()
      const response = await fetch(`${API_BASE}/auth/terms/accept`, {
        method: 'POST',
        headers: {
          'Authorization': `Bearer ${tokenRef.current}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ terms_version: version, source }),
      })
      const data = await response.json().catch(() => ({}))
      if (!response.ok) {
        return { success: false, message: data.message, code: data.code }
      }
      rememberTermsVersion(data.terms?.version || version)
      if (data.user) {
        setUser(data.user)
        _rememberPreview(data.user)
      } else {
        await fetchUserProfile()
      }
      return { success: true, message: data.message }
    } catch {
      return { success: false, message: translateText('خطأ في الاتصال بالخادم') }
    }
  }

  const register = async (userData) => {
    try {
      // تسجيل مهني يصل FormData بالمستندات الإلزامية؛ المريض JSON.
      const isForm = typeof FormData !== 'undefined' && userData instanceof FormData
      const response = await fetch(`${API_BASE}/auth/register`, {
        method: 'POST',
        headers: isForm ? {} : { 'Content-Type': 'application/json' },
        body: isForm ? userData : JSON.stringify(userData)
      })
      const data = await response.json()

      if (response.ok) {
        if (data.token && data.user) {
          tokenRef.current = data.token
          setToken(data.token)
          setUser(data.user)
          _rememberPreview(data.user)
          localStorage.setItem('token', data.token)
        }
        return { success: true, message: data.message, needsConfirmation: Boolean(data.needs_confirmation) }
      } else {
        return { success: false, message: data.message }
      }
    } catch {
      return { success: false, message: translateText('خطأ في الاتصال بالخادم') }
    }
  }

  const switchRole = async (role) => {
    try {
      const response = await fetch(`${API_BASE}/auth/switch-role`, {
        method: 'POST',
        headers: {
          'Authorization': `Bearer ${tokenRef.current}`,
          'Content-Type': 'application/json'
        },
        body: JSON.stringify({ role })
      })
      const data = await response.json()
      if (!response.ok) return { success: false, message: data.message }
      tokenRef.current = data.token
      setToken(data.token)
      setUser(data.user)
      _rememberPreview(data.user)
      localStorage.setItem('token', data.token)
      return { success: true, user: data.user }
    } catch {
      return { success: false, message: translateText('خطأ في الاتصال بالخادم') }
    }
  }

  const applyRole = async (role, details = {}) => {
    try {
      // details قد تكون FormData بالمستندات الإلزامية (طبيب/ممرض).
      const isForm = typeof FormData !== 'undefined' && details instanceof FormData
      if (isForm && !details.get('role')) details.append('role', role)
      // نسخة الشروط الحالية تُرسل فعليًا مع طلب الدور (Phase 3).
      let termsVersion = user?.terms?.version
      if (!termsVersion) {
        try { termsVersion = await getCurrentTermsVersion() } catch { termsVersion = null }
      }
      if (isForm) {
        if (termsVersion && !details.get('terms_version')) {
          details.append('terms_version', termsVersion)
        }
      } else if (termsVersion && !details.terms_version) {
        details = { ...details, terms_version: termsVersion }
      }
      const response = await fetch(`${API_BASE}/auth/apply-role`, {
        method: 'POST',
        headers: isForm
          ? { 'Authorization': `Bearer ${tokenRef.current}` }
          : {
            'Authorization': `Bearer ${tokenRef.current}`,
            'Content-Type': 'application/json',
          },
        body: isForm ? details : JSON.stringify({ role, ...details }),
      })
      const data = await response.json()
      return response.ok
        ? { success: true, message: data.message, request: data.request }
        : { success: false, message: data.message }
    } catch {
      return { success: false, message: translateText('خطأ في الاتصال بالخادم') }
    }
  }

  const logout = async () => {
    const currentToken = tokenRef.current
    _clearSession()
    try {
      if (currentToken) {
        await fetch(`${API_BASE}/auth/logout`, {
          method: 'POST',
          headers: {
            'Authorization': `Bearer ${currentToken}`,
            'Content-Type': 'application/json'
          }
        })
      }
    } catch {
      // تجاهل أخطاء الشبكة عند تسجيل الخروج
    }
  }

  const changePassword = async (currentPassword, newPassword) => {
    try {
      const response = await fetch(`${API_BASE}/auth/change-password`, {
        method: 'POST',
        headers: {
          'Authorization': `Bearer ${tokenRef.current}`,
          'Content-Type': 'application/json'
        },
        body: JSON.stringify({ current_password: currentPassword, new_password: newPassword })
      })
      const data = await response.json()
      return response.ok
        ? { success: true, message: data.message }
        : { success: false, message: data.message }
    } catch {
      return { success: false, message: translateText('خطأ في الاتصال بالخادم') }
    }
  }

  const value = {
    user,
    token,
    loading,
    login,
    loginWithSupabase,
    acceptTerms,
    register,
    switchRole,
    applyRole,
    logout,
    changePassword,
    refreshUser: () => fetchUserProfile(),
    isAuthenticated: !!user,
    isOwner: user?.is_owner || false,
    isAdmin: user?.user_type === 'admin' || user?.user_type === 'super_admin',
    // مدير المنصة الحقيقي حتى أثناء حساب دور آخر (المبدّل والرجوع له فقط)
    isRealAdmin: ['admin', 'super_admin'].includes(user?.real_role || user?.user_type),
    isRoleSwitched: Boolean(user?.is_role_switched),
    switchedRole: user?.switched_role || null,
    switchableRoles: user?.switchable_roles || user?.active_roles || [],
    isDoctor: user?.user_type === 'doctor',
    isPatient: user?.user_type === 'patient',
    isProvider: ['pharmacy', 'lab', 'radiology_center', 'hospital', 'nurse'].includes(user?.user_type),
    roleLabel: {
      patient: translateText('مستخدم'),
      doctor: translateText('طبيب'),
      pharmacy: translateText('صيدلية'),
      lab: translateText('معمل'),
      radiology_center: translateText('مركز أشعة'),
      hospital: translateText('مستشفى'),
      nurse: translateText('ممرض'),
      blood_bank: translateText('بنك دم'),
      admin: translateText('مدير'),
      super_admin: translateText('مدير النظام'),
    }[user?.user_type] || translateText('حساب')
  }

  return (
    <AuthContext.Provider value={value}>
      {children}
    </AuthContext.Provider>
  )
}
