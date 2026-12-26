import { Component } from 'react'

// حد خطأ عام: أي خطأ عرض أو فشل تحميل جزء (chunk) بعد تحديث الموقع
// يظهر رسالة عربية وزر إعادة بدل شاشة بيضاء معلقة. إعادة المحاولة
// تمسح كاش الواجهة فقط (shell/public-data) — لا تمس تسجيل الدخول
// ولا أي بيانات محفوظة على الجهاز.
export async function clearShellCaches() {
  try {
    if ('caches' in window) {
      const keys = await caches.keys()
      await Promise.all(
        keys.filter(key => key.startsWith('sahty-')).map(key => caches.delete(key)),
      )
    }
  } catch { /* الكاش غير متاح — إعادة التحميل وحدها قد تكفي */ }
  try {
    const registration = await navigator.serviceWorker?.getRegistration()
    await registration?.update()
  } catch { /* ignore */ }
}

export default class AppErrorBoundary extends Component {
  state = { failed: false, busy: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  componentDidCatch() {
    // لا نطبع بيانات المستخدم؛ الخطأ نفسه يكفي في وحدة تحكم المتصفح.
  }

  retry = async () => {
    this.setState({ busy: true })
    await clearShellCaches()
    window.location.reload()
  }

  render() {
    if (!this.state.failed) return this.props.children
    const en = (() => { try { return localStorage.getItem('sahty-lang') === 'en' } catch { return false } })()
    return (
      <main
        dir={en ? 'ltr' : 'rtl'}
        style={{
          minHeight: '100dvh', display: 'flex', alignItems: 'center', justifyContent: 'center',
          padding: '1rem', background: 'var(--bg, #f5f9fc)', color: 'var(--text, #0f2444)',
          fontFamily: 'system-ui, sans-serif', textAlign: 'center',
        }}
      >
        <section style={{ maxWidth: '26rem' }}>
          <h1 style={{ fontSize: '1.5rem', fontWeight: 900, marginBottom: '0.75rem' }}>
            {en ? 'Saheaty could not finish loading' : 'صحتي لم يكمل التحميل'}
          </h1>
          <p style={{ lineHeight: 1.9, marginBottom: '1.25rem' }}>
            {en
              ? 'This can happen on a weak connection or right after an update. Your account and data are safe — try again.'
              : 'ده ممكن يحصل مع ضعف الاتصال أو بعد تحديث الموقع مباشرة. حسابك وبياناتك في أمان — جرّب تاني.'}
          </p>
          <button
            type="button"
            onClick={this.retry}
            disabled={this.state.busy}
            style={{
              minHeight: '3rem', padding: '0.75rem 2rem', borderRadius: '0.9rem', border: 0,
              background: 'var(--brand, #2563eb)', color: 'var(--brand-contrast, #fff)',
              fontWeight: 900, fontSize: '1rem', cursor: 'pointer', opacity: this.state.busy ? 0.6 : 1,
            }}
          >
            {this.state.busy
              ? (en ? 'Reloading…' : 'جارٍ إعادة التحميل…')
              : (en ? 'Try again' : 'إعادة المحاولة')}
          </button>
        </section>
      </main>
    )
  }
}
