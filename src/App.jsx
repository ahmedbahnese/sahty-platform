import { BrowserRouter as Router, Routes, Route, Navigate, useLocation } from 'react-router-dom'
import { lazy, Suspense, useEffect, useState } from 'react'
import { AuthProvider, useAuth } from './contexts/AuthContext'
import Navbar from './components/Navbar'
import Footer from './components/Footer'
import HomePage from './pages/HomePage'
import LoginPage from './pages/LoginPage'
import RegisterPage from './pages/RegisterPage'
import AuthCallbackPage from './pages/AuthCallbackPage'
const DashboardPage = lazy(() => import('./pages/DashboardPage'))
const DoctorsPage = lazy(() => import('./pages/DoctorsPage'))
const ServicesPage = lazy(() => import('./pages/ServicesPage'))
const BloodBankPage = lazy(() => import('./pages/BloodBankPage'))
const EmergencyPage = lazy(() => import('./pages/EmergencyPage'))
const MedicalRecordPage = lazy(() => import('./pages/MedicalRecordPage'))
const AppointmentsPage = lazy(() => import('./pages/AppointmentsPage'))
const AIAssistantPage = lazy(() => import('./pages/AIAssistantPage'))
const FamilyHealthPage = lazy(() => import('./pages/FamilyHealthPage'))
const MaternityChildPage = lazy(() => import('./pages/MaternityChildPage'))
const FitnessNutritionPage = lazy(() => import('./pages/FitnessNutritionPage'))
const AdminDashboardPage = lazy(() => import('./pages/AdminDashboardPage'))
const LabRequestsPage = lazy(() => import('./pages/LabRequestsPage'))
const RadiologyRequestsPage = lazy(() => import('./pages/RadiologyRequestsPage'))
const PharmacyServicesPage = lazy(() => import('./pages/PharmacyServicesPage'))
const HospitalsPage = lazy(() => import('./pages/HospitalsPage'))
const DoctorProfilePage = lazy(() => import('./pages/DoctorProfilePage'))
const PublicProviderPage = lazy(() => import('./pages/PublicProviderPage'))
const PendingApprovalPage = lazy(() => import('./pages/PendingApprovalPage'))
const VaccinationPage = lazy(() => import('./pages/VaccinationPage'))
const SymptomCheckerPage = lazy(() => import('./pages/SymptomCheckerPage'))
const ClinicalSummaryPage = lazy(() => import('./pages/ClinicalSummaryPage'))
const MedicalReportPage = lazy(() => import('./pages/MedicalReportPage'))
const PublicMedicalRecordPage = lazy(() => import('./pages/PublicMedicalRecordPage'))
const PharmaciesPage = lazy(() => import('./pages/PharmaciesPage'))
const LabsDirectoryPage = lazy(() => import('./pages/LabsDirectoryPage'))
const RadiologyCentersPage = lazy(() => import('./pages/RadiologyCentersPage'))
const HealthcareDirectoryPage = lazy(() => import('./pages/HealthcareDirectoryPage'))
const AccountSettingsPage = lazy(() => import('./pages/AccountSettingsPage'))
const NursingDashboardPage = lazy(() => import('./pages/NursingDashboardPage'))
const ConsultationsPage = lazy(() => import('./pages/ConsultationsPage'))
const MentalHealthPage = lazy(() => import('./pages/MentalHealthPage'))
const MentalHealthChatPage = lazy(() => import('./pages/MentalHealthChatPage'))
const PrivacyPage = lazy(() => import('./pages/PrivacyPage'))
const TermsPage = lazy(() => import('./pages/TermsPage'))
const ForgotPasswordPage = lazy(() => import('./pages/ForgotPasswordPage'))
const DoctorPatientsPage = lazy(() => import('./pages/DoctorPatientsPage'))
const ProviderWorkspacePage = lazy(() => import('./pages/ProviderWorkspacePage'))
const OrderFlowPage = lazy(() => import('./pages/orders/OrderFlowPage'))
const MyOrdersPage = lazy(() => import('./pages/orders/MyOrdersPage'))
const ProviderOrdersPage = lazy(() => import('./pages/orders/ProviderOrdersPage'))
const HomeCareOrderPage = lazy(() => import('./pages/orders/HomeCarePage'))
import ScrollToTop from './components/ScrollToTop'
import InstallPrompt from './components/InstallPrompt'
import { ActionToastHost } from './components/RecordActionButtons'
import FloatingAIChat from './components/FloatingAIChat'
import ConnectivityBanner from './components/ConnectivityBanner'
import DirectoryErrorBoundary from './components/DirectoryErrorBoundary'
import SplashScreen from './components/SplashScreen'
import TermsGate from './components/TermsGate'
import { NotificationProvider } from './contexts/NotificationContext'
import { SettingsProvider, useSettings } from './contexts/SettingsContext'
import { LanguageProvider, translateText, useLanguage } from './contexts/LanguageContext'
import MaintenancePage from './pages/MaintenancePage'
import './App.css'

const ADMIN_ROLES = ['admin', 'super_admin']
const PROFESSIONAL_ROLES = ['doctor', 'pharmacy', 'lab', 'radiology_center', 'hospital', 'nurse', 'blood_bank']

// ── Loading spinner ────────────────────────────────────────────────────────────
function Spinner() {
  const { t } = useLanguage()
  return (
    <div className="mx-auto max-w-7xl px-4 py-8" role="status" aria-label={t('جارٍ التحميل…')}>
      <p className="mb-4 text-center text-sm font-bold" style={{ color: 'var(--text-muted)' }}>{t('جارٍ التحميل…')}</p>
      <div className="sehaty-skeleton mb-4 h-14" />
      <div className="sehaty-skeleton mb-4 h-40" />
      <div className="grid gap-4 sm:grid-cols-3">
        <div className="sehaty-skeleton h-28" />
        <div className="sehaty-skeleton h-28" />
        <div className="sehaty-skeleton h-28" />
      </div>
    </div>
  )
}

// ── Redirect logged-in users away from auth pages ─────────────────────────────
function PublicRoute({ children }) {
  const { user, loading } = useAuth()
  if (loading) return <Spinner />
  if (!user) return children
  if (user.must_change_password) return <Navigate to="/account-settings#password" replace />
  return <Navigate to={getDashboardPath(user)} replace />
}

// ── Require login ──────────────────────────────────────────────────────────────
function ProtectedRoute({ children }) {
  const { user, loading } = useAuth()
  const location = useLocation()
  if (loading) return <Spinner />
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname + location.search, message: 'سجّل دخولك أولًا للمتابعة، وهنرجعك لنفس الصفحة.' }} />
  if (user.must_change_password && location.pathname !== '/account-settings') return <Navigate to="/account-settings#password" replace />
  return children
}

// ── Require specific roles — redirect others to their own dashboard ────────────
function RoleRoute({ children, roles }) {
  const { user, loading } = useAuth()
  const location = useLocation()
  if (loading) return <Spinner />
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname + location.search, message: 'سجّل دخولك أولًا للمتابعة، وهنرجعك لنفس الصفحة.' }} />
  if (user.must_change_password) return <Navigate to="/account-settings#password" replace />
  if (!roles.includes(user.user_type)) return <Navigate to={getDashboardPath(user)} replace />
  return children
}

// ── Determine the home dashboard path for a given user ────────────────────────
function getDashboardPath(user) {
  if (!user) return '/login'
  if (ADMIN_ROLES.includes(user.user_type)) return '/admin'
  return '/dashboard'
}


// ── حساب في انتظار الحذف: لا داشبورد ولا خدمات، استعادة فقط ──
function DeletionPendingPage({ user }) {
  const { t, lang } = useLanguage()
  const { logout } = useAuth()
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const purgeAfter = user.deletion_pending?.purge_after
  const restore = async (event) => {
    event.preventDefault()
    if (!window.confirm(t('استعادة حسابك وإلغاء طلب الحذف؟'))) return
    setBusy(true); setError('')
    try {
      const res = await fetch('/api/auth/account/restore', {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${localStorage.getItem('token')}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(user.has_local_password === false ? { confirm_word: 'استعادة', confirm: true } : { password, confirm: true }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.message || t('تعذرت الاستعادة'))
      window.location.href = '/dashboard'
    } catch (err) { setError(err.message) } finally { setBusy(false) }
  }
  return (
    <main className="mx-auto flex min-h-screen max-w-lg items-center px-4">
      <section className="w-full rounded-3xl border border-line bg-surface p-6 shadow-sm">
        <h1 className="text-2xl font-black text-ink">{t('حسابك في انتظار الحذف')}</h1>
        <p className="mt-3 leading-7 text-ink-muted">
          {t('توقفت لوحة التحكم والخدمات فور تسجيل طلب الحذف. يمكنك استعادة حسابك وكل بياناتك كما كانت خلال مهلة 30 يومًا، وبعدها لا يمكن الاستعادة ويُحذف الحساب وملفاته عند تنفيذ خطوة الحذف النهائي (غير المفعّلة إنتاجيًا بعد).')}
        </p>
        {purgeAfter && (
          <p className="mt-2 font-bold text-ink">
            {t('انتهاء مهلة الاستعادة:')}{' '}
            {new Date(purgeAfter).toLocaleDateString(lang === 'en' ? 'en-GB' : 'ar-EG')}
          </p>
        )}
        <form onSubmit={restore} className="mt-5 grid gap-3">
          {user.has_local_password !== false && (
          <label className="text-sm font-bold text-ink">
            {t('كلمة المرور للتحقق')}
            <input type="password" required value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="mt-1 w-full rounded-xl border border-line bg-surface px-3 py-2.5 text-ink outline-none focus:border-brand" />
          </label>
          )}
          {error && <p role="alert" className="text-sm font-bold text-red-600">{error}</p>}
          <button type="submit" disabled={busy}
            className="rounded-xl bg-brand px-4 py-3 font-black text-brand-contrast disabled:opacity-50">
            {busy ? t('جارٍ الاستعادة...') : t('استعادة حسابي')}
          </button>
          <button type="button" onClick={logout}
            className="rounded-xl border border-line px-4 py-2.5 font-bold text-ink">
            {t('تسجيل الخروج')}
          </button>
        </form>
      </section>
    </main>
  )
}

function AppContent() {
  const { t } = useLanguage()
  const [splash, setSplash] = useState(() => { try { return sessionStorage.getItem('sahty-splash-seen') !== '1' } catch { return true } })
  const { isAuthenticated, user, loading: authLoading } = useAuth()
  const { settings, cms, cmsPreview, loading: settingsLoading } = useSettings()
  const location = useLocation()

  // SEO من CMS لكل صفحة عامة + منع فهرسة الحسابات والسجلات إجباريًا.
  useEffect(() => {
    const PRIVATE = ['/dashboard','/admin','/medical-record','/clinical-summary','/account-settings','/appointments','/consultations','/prescriptions','/medications','/medication-orders','/lab-requests','/radiology','/family-health','/vaccinations','/mental-health/chat','/doctor/','/provider','/public-record','/auth/','/login','/register','/forgot-password','/pending','/nursing','/orders','/provider/orders']
    // مطابقة بحد مسار: /provider لا يحجب /providers العامة،
    // و/radiology لا يحجب /radiology-centers العامة.
    const isPrivate = PRIVATE.some((prefix) => location.pathname === prefix
      || location.pathname.startsWith(prefix.endsWith('/') ? prefix : `${prefix}/`))
    const page = (cms?.seo?.pages || []).find((item) => item.path === location.pathname)
    const setMeta = (selector, attr, value) => {
      let el = document.head.querySelector(selector)
      if (!value) { el?.remove(); return }
      if (!el) { el = document.createElement('meta'); document.head.appendChild(el) }
      const [name, val] = selector.match(/\[(\w+)="([^"]+)"\]/).slice(1)
      el.setAttribute(name, val); el.setAttribute(attr, value)
    }
    const isHome = location.pathname === '/'
    if (page?.title) document.title = t(page.title)
    else if (isHome) document.title = t('صحتي - منصة طبية شاملة للرعاية الصحية')
    setMeta('meta[name="description"]', 'content', page?.description
      ? t(page.description)
      : isHome
        ? t('صحتي - منصة طبية شاملة للرعاية الصحية: ابحث عن الأطباء والمستشفيات والصيدليات ومعامل التحاليل ومراكز الأشعة في القاهرة والإسكندرية والبحيرة')
        : '')
    setMeta('meta[name="robots"]', 'content', isPrivate || page?.index === false ? 'noindex,nofollow' : 'index,follow')
    const ogTitle = page?.title
      ? t(page.title)
      : isHome ? t('صحتي - منصة طبية شاملة للرعاية الصحية') : ''
    const ogDescription = page?.description
      ? t(page.description)
      : isHome
        ? t('ابحث عن الأطباء والمستشفيات والصيدليات ومعامل التحاليل ومراكز الأشعة، واحفظ ملفك الطبي، واستخدم المساعد الذكي وفحص الأعراض')
        : ''
    const ogImage = page?.og_image
      || (isHome ? `${window.location.origin}/og-image.png` : '')
    const ogUrl = page?.canonical
      ? (page.canonical.startsWith('http') ? page.canonical : window.location.origin + page.canonical)
      : isHome ? `${window.location.origin}/` : ''
    setMeta('meta[property="og:title"]', 'content', ogTitle)
    setMeta('meta[property="og:description"]', 'content', ogDescription)
    setMeta('meta[property="og:image"]', 'content', ogImage)
    setMeta('meta[property="og:url"]', 'content', ogUrl)
    setMeta('meta[property="og:image:secure_url"]', 'content',
      ogImage && ogImage.startsWith('https://') ? ogImage : '')
    setMeta('meta[property="og:image:alt"]', 'content', ogImage ? ogTitle : '')
    // أبعاد/نوع الصورة الافتراضية فقط؛ صورة CMS مخصصة أبعادها غير معروفة
    setMeta('meta[property="og:image:type"]', 'content', !page?.og_image && isHome ? 'image/png' : '')
    setMeta('meta[property="og:image:width"]', 'content', !page?.og_image && isHome ? '1200' : '')
    setMeta('meta[property="og:image:height"]', 'content', !page?.og_image && isHome ? '630' : '')
    setMeta('meta[name="twitter:card"]', 'content', ogImage ? 'summary_large_image' : 'summary')
    setMeta('meta[name="twitter:title"]', 'content', ogTitle)
    setMeta('meta[name="twitter:description"]', 'content', ogDescription)
    setMeta('meta[name="twitter:image"]', 'content', ogImage)
    setMeta('meta[name="twitter:image:alt"]', 'content', ogImage ? ogTitle : '')
    setMeta('meta[name="twitter:url"]', 'content', ogUrl)
    let canonical = document.head.querySelector('link[rel="canonical"]')
    const canonicalPath = page?.canonical || (isHome ? '/' : '')
    if (canonicalPath) {
      if (!canonical) { canonical = document.createElement('link'); canonical.rel = 'canonical'; document.head.appendChild(canonical) }
      canonical.href = canonicalPath.startsWith('http') ? canonicalPath : window.location.origin + canonicalPath
    } else canonical?.remove()
  }, [cms, location.pathname, t])

  if (splash) return <SplashScreen onDone={() => { try { sessionStorage.setItem('sahty-splash-seen', '1') } catch { /* ignore */ } setSplash(false) }} />

  // بوابة الصيانة (push18): الزوار وغير المديرين يرون صفحة الصيانة فقط.
  // fail-open: لا تُفعَّل أثناء تحميل الإعدادات أو المصادقة أو فشلهما،
  // والمديرون يتجاوزونها. انتظار المصادقة يمنع وميض صفحة الصيانة للمدير
  // أثناء تحميل ملفه الشخصي.
  // مدير المنصة يتجاوز الصيانة حتى أثناء معاينة دور آخر بحسابه
  const isAdminUser = user && ADMIN_ROLES.includes(user.real_role || user.user_type)
  if (!settingsLoading && !authLoading && settings.maintenance_mode && !isAdminUser) {
    return <MaintenancePage />
  }
  if (!authLoading && user?.deletion_pending) {
    return <DeletionPendingPage user={user} />
  }

  // بوابة الشروط (Phase 3): قدامى بلا موافقة النسخة الحالية يرون
  // شاشة الموافقة قبل الاستخدام الكامل. قراءة الشروط/الخصوصية
  // وصفحة رد جوجل (فيها موافقتها الخاصة) مستثناة من الحجب.
  if (!authLoading && user?.terms_required
      && !['/terms', '/privacy', '/auth/callback'].includes(location.pathname)) {
    return <TermsGate user={user} />
  }

  return (
    <div className="min-h-screen min-w-0 bg-slate-50">
      {cmsPreview && (
        <div className="px-4 py-2 text-center text-sm font-bold" role="status"
          style={{ background: 'var(--warning-surface)', color: 'var(--text)' }}>
          {t('معاينة مسودة — لا يراها الزوار')}
        </div>
      )}
      {(cms?.announcements?.length ? cms.announcements : (settings.announcement_enabled && settings.announcement_text
        ? [{ id: 'legacy', text: settings.announcement_text, level: 'warning', audience: 'all' }] : []))
        .filter((ann) => ann.audience === 'all'
          || (ann.audience === 'guests' && !isAuthenticated)
          || (ann.audience === 'patients' && user?.user_type === 'patient')
          || (ann.audience === 'providers' && user && !['patient', 'admin', 'super_admin'].includes(user.user_type)))
        .map((ann) => (
          <div key={ann.id} className="px-3 py-1.5 text-center text-[13px] font-bold leading-snug sm:px-4 sm:py-2 sm:text-sm" role="status"
            style={ann.level === 'urgent'
              ? { background: 'var(--danger-surface)', color: 'var(--danger)', borderBottom: '1px solid var(--border)' }
              : ann.level === 'warning'
                ? { background: 'var(--warning-surface)', color: 'var(--warning)', borderBottom: '1px solid var(--border)' }
                : { background: 'var(--info-surface)', color: 'var(--info)', borderBottom: '1px solid var(--border)' }}>
            {ann.link ? <a href={ann.link} className="underline underline-offset-2">{t(ann.text)}</a> : t(ann.text)}
          </div>
        ))}
      <ConnectivityBanner />
      <Navbar />
      <InstallPrompt />
      <ActionToastHost />
      <main className="min-w-0 pb-[calc(5.5rem+env(safe-area-inset-bottom))] lg:pb-0">
        <Suspense fallback={<Spinner />}>
          <Routes>
          {/* ── العامة ── */}
          <Route path="/" element={<HomePage />} />
          <Route path="/doctors" element={<DoctorsPage />} />
          <Route path="/doctors/:id" element={<DoctorProfilePage />} />
          <Route path="/providers/:role/:userId" element={<PublicProviderPage />} />
          <Route path="/services" element={<ServicesPage />} />
          <Route path="/blood-bank" element={<BloodBankPage />} />
          <Route path="/emergency" element={<EmergencyPage />} />
          <Route path="/hospitals" element={<DirectoryErrorBoundary><HealthcareDirectoryPage /></DirectoryErrorBoundary>} />
          <Route path="/directory" element={<DirectoryErrorBoundary><HealthcareDirectoryPage /></DirectoryErrorBoundary>} />
          <Route path="/ai-assistant" element={<AIAssistantPage />} />
          <Route path="/mental-health" element={<MentalHealthPage />} />
          <Route path="/mental-health/chat" element={<ProtectedRoute><MentalHealthChatPage /></ProtectedRoute>} />
          <Route path="/consultations" element={<ProtectedRoute><ConsultationsPage /></ProtectedRoute>} />
          <Route path="/consultations/:id" element={<ProtectedRoute><ConsultationsPage /></ProtectedRoute>} />
          <Route path="/doctor/patients" element={<RoleRoute roles={['doctor']}><DoctorPatientsPage /></RoleRoute>} />
          <Route path="/pharmacies" element={<DirectoryErrorBoundary><PharmaciesPage /></DirectoryErrorBoundary>} />
          <Route path="/labs-directory" element={<DirectoryErrorBoundary><LabsDirectoryPage /></DirectoryErrorBoundary>} />
          <Route path="/radiology-centers" element={<DirectoryErrorBoundary><RadiologyCentersPage /></DirectoryErrorBoundary>} />
          <Route path="/privacy" element={<PrivacyPage />} />
          <Route path="/terms" element={<TermsPage />} />
          <Route path="/forgot-password" element={<ForgotPasswordPage />} />
          <Route path="/public-record/:token" element={<PublicMedicalRecordPage />} />

          {/* ── المصادقة (عامة فقط) ── */}
          <Route path="/login" element={<PublicRoute><LoginPage /></PublicRoute>} />
          <Route path="/register" element={<PublicRoute><RegisterPage /></PublicRoute>} />
          <Route path="/auth/callback" element={<AuthCallbackPage />} />

          {/* ── صفحة انتظار الاعتماد (عامة — المهنيون لا يحصلون على token حتى الاعتماد) ── */}
          <Route path="/pending" element={<PendingApprovalPage />} />

          {/* ── لوحة المريض والمزودين ── */}
          <Route
            path="/dashboard"
            element={
              <RoleRoute roles={['patient', ...PROFESSIONAL_ROLES]}>
                <DashboardPage />
              </RoleRoute>
            }
          />

          {/* ── مساحة مقدّم الخدمة: ملف/خدمات/ساعات/صندوق طلبات ── */}
          <Route
            path="/provider"
            element={
              <RoleRoute roles={PROFESSIONAL_ROLES}>
                <ProviderWorkspacePage />
              </RoleRoute>
            }
          />

          {/* ── لوحة الإدارة (مدير ومدير النظام فقط) ── */}
          <Route
            path="/admin"
            element={
              <RoleRoute roles={ADMIN_ROLES}>
                <AdminDashboardPage />
              </RoleRoute>
            }
          />

          {/* ── صفحات المريض ── */}
          <Route path="/medical-record" element={<RoleRoute roles={['patient']}><MedicalRecordPage /></RoleRoute>} />
          <Route path="/clinical-summary" element={<Navigate to="/medical-record?report=1" replace />} />
          <Route path="/medical-record/report" element={<Navigate to="/medical-record?report=1" replace />} />
          <Route path="/family-health" element={<RoleRoute roles={['patient']}><FamilyHealthPage /></RoleRoute>} />
          <Route path="/maternity-child" element={<MaternityChildPage />} />
          <Route path="/fitness-nutrition" element={<FitnessNutritionPage />} />
          <Route path="/account-settings" element={<ProtectedRoute><AccountSettingsPage /></ProtectedRoute>} />
          <Route path="/vaccinations" element={<RoleRoute roles={['patient']}><VaccinationPage /></RoleRoute>} />
          <Route path="/symptom-checker" element={<SymptomCheckerPage />} />
          <Route path="/nursing" element={<RoleRoute roles={['patient', 'doctor', 'nurse']}><NursingDashboardPage /></RoleRoute>} />
          <Route path="/medication-orders" element={<RoleRoute roles={['patient', 'pharmacy']}><PharmacyServicesPage /></RoleRoute>} />
          {/* ── منظومة الطلبات الموحدة OrderFlow ── */}
          <Route path="/orders" element={<RoleRoute roles={['patient']}><MyOrdersPage /></RoleRoute>} />
          <Route path="/orders/new/home_care" element={<RoleRoute roles={['patient']}><HomeCareOrderPage /></RoleRoute>} />
          <Route path="/orders/new/:kind" element={<RoleRoute roles={['patient']}><OrderFlowPage /></RoleRoute>} />
          <Route path="/orders/:kind/:id" element={<RoleRoute roles={['patient', 'nurse', 'lab', 'radiology_center', 'pharmacy', 'admin', 'super_admin']}><MyOrdersPage /></RoleRoute>} />
          <Route path="/provider/orders" element={<RoleRoute roles={['doctor', 'nurse', 'lab', 'radiology_center', 'pharmacy', 'hospital', 'admin', 'super_admin']}><ProviderOrdersPage /></RoleRoute>} />
          {/* الرابط القديم يفتح قسم تذكير ومتابعة الأدوية داخل الصيدلية والأدوية */}
          <Route path="/medications" element={<RoleRoute roles={['patient', 'doctor', 'pharmacy']}><PharmacyServicesPage /></RoleRoute>} />

          {/* ── صفحات مشتركة (مرضى + مزودو الخدمة) ── */}
          <Route
            path="/appointments"
            element={
              <RoleRoute roles={['patient', 'doctor']}>
                <AppointmentsPage />
              </RoleRoute>
            }
          />
          <Route
            path="/prescriptions"
            element={
              <RoleRoute roles={['patient', 'doctor', 'pharmacy']}>
                <PharmacyServicesPage />
              </RoleRoute>
            }
          />
          <Route
            path="/lab-requests"
            element={
              <RoleRoute roles={['patient', 'doctor', 'lab', 'hospital']}>
                <LabRequestsPage />
              </RoleRoute>
            }
          />
          <Route
            path="/radiology"
            element={
              <RoleRoute roles={['patient', 'doctor', 'radiology_center', 'hospital']}>
                <RadiologyRequestsPage />
              </RoleRoute>
            }
          />
          <Route
            path="/nursing"
            element={
              <RoleRoute roles={['patient', 'nurse']}>
                <NursingDashboardPage />
              </RoleRoute>
            }
          />

          {/* ── توجيه افتراضي ── */}
          <Route path="*" element={(
          <div className="min-h-[60vh] flex items-center justify-center px-4 py-16">
            <div className="text-center">
              <p className="text-6xl font-black text-blue-700">404</p>
              <p className="mt-3 text-gray-600">{t('الصفحة اللي بتدور عليها مش موجودة أو اتنقلت.')}</p>
              <a href="/" className="mt-5 inline-block rounded-xl bg-blue-600 px-5 py-2.5 font-bold text-white hover:bg-blue-700">{t('العودة للصفحة الرئيسية')}</a>
            </div>
          </div>
        )} />
          </Routes>
        </Suspense>
      </main>
      <Footer />
      <FloatingAIChat />
    </div>
  )
}

export default function App() {
  if (import.meta.env.VITE_SAHTY_STATIC_PREVIEW === 'true') {
    let previewLang = 'ar'
    try { previewLang = localStorage.getItem('sahty-lang') === 'en' ? 'en' : 'ar' } catch { /* ignore */ }
    return (
      <main dir={previewLang === 'en' ? 'ltr' : 'rtl'} lang={previewLang} className="min-h-screen bg-gradient-to-br from-sky-50 via-white to-teal-50 px-5 py-10 text-slate-800 sm:px-8">
        <section className="mx-auto flex min-h-[80vh] max-w-4xl flex-col justify-center">
          <div className="mb-8 flex items-center gap-3">
            <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-sky-700 text-xl font-bold text-white">{translateText('ص')}</div>
            <div>
              <p className="text-2xl font-bold text-sky-950">{translateText('صحتي')}</p>
              <p className="text-sm text-slate-500">{translateText('منصة الرعاية الصحية')}</p>
            </div>
          </div>

          <div className="rounded-3xl border border-amber-300 bg-amber-50 p-5 text-amber-950 shadow-sm sm:p-7" role="status">
            <p className="mb-2 font-bold">{translateText('نسخة معاينة للواجهة فقط')}</p>
            <p className="leading-7">{translateText('هذه المعاينة لا تتصل بخادم التطبيق أو قاعدة البيانات. تسجيل الدخول والبحث والسجلات والطلبات والملفات والخدمات الطبية غير مفعّلة هنا.')}</p>
            <p className="mt-3 font-semibold">{translateText('لا تُدخل معلومات شخصية أو صحية، ولا تعتمد على هذه الصفحة للرعاية أو الطوارئ.')}</p>
          </div>

          <h1 className="mt-10 text-3xl font-extrabold leading-tight text-slate-950 sm:text-5xl">{translateText('رعاية صحية مترابطة، في مكان واحد.')}</h1>
          <p className="mt-4 max-w-2xl text-lg leading-8 text-slate-600">{translateText('تستعرض هذه الصفحة فكرة المنصة وتجربة الواجهة. تفعيل الوظائف يتطلب إعداد الخادم وقاعدة البيانات والتخزين ومراجعة ضوابط الخصوصية قبل الإطلاق.')}</p>

          <div className="mt-8 grid gap-4 sm:grid-cols-2">
            {[
              ['الخدمات والمواعيد', 'عرض تصميمي فقط؛ لا توجد حجوزات أو بيانات حية.'],
              ['السجلات الصحية', 'غير متاحة حتى ربط قاعدة البيانات والتخزين الآمن.'],
              ['الدليل الصحي', 'لا يجري البحث عن أطباء أو مراكز في هذه المعاينة.'],
              ['المساعدة الذكية', 'غير متصلة؛ لا تقدّم تشخيصًا أو نصيحة طبية.'],
            ].map(([title, detail]) => (
              <article key={title} className="rounded-2xl border border-slate-200 bg-white/90 p-5 shadow-sm">
                <h2 className="font-bold text-slate-900">{translateText(title)}</h2>
                <p className="mt-2 text-sm leading-6 text-slate-600">{translateText(detail)}</p>
              </article>
            ))}
          </div>

          <p className="mt-8 text-sm text-slate-500">{translateText('للطوارئ اتصل بخدمات الطوارئ المحلية. هذه الصفحة ليست خدمة طبية.')}</p>
        </section>
      </main>
    )
  }

  return (
    <Router>
      <ScrollToTop />
      <LanguageProvider>
      <NotificationProvider>
        <AuthProvider>
          <SettingsProvider>
            <AppContent />
          </SettingsProvider>
        </AuthProvider>
      </NotificationProvider>
      </LanguageProvider>
    </Router>
  )
}

