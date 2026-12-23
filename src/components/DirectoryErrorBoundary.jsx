import { Component } from 'react'
import { RotateCcw, TriangleAlert } from 'lucide-react'
import { translateText } from '../contexts/LanguageContext'

/**
 * حدّ خطأ لصفحات الدليل: أي انهيار عرض (مثلًا رد API بشكل غير متوقع)
 * يعرض رسالة عربية وزر إعادة محاولة بدل شاشة بيضاء، وباقي الموقع
 * (الشريط العلوي والتذييل) يبقى يعمل.
 */
export default class DirectoryErrorBoundary extends Component {
  constructor(props) {
    super(props)
    this.state = { failed: false, attempt: 0 }
  }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  componentDidCatch(error) {
    // لا نعرض تفاصيل الخطأ للمريض؛ نسجّلها في وحدة التحكم للتشخيص فقط.
    console.error('Directory page failed to render', error)
  }

  retry = () => {
    this.setState(state => ({ failed: false, attempt: state.attempt + 1 }))
  }

  render() {
    if (!this.state.failed) {
      // مفتاح المحاولة يجبر إعادة تركيب الصفحة عند إعادة المحاولة
      // فتُعاد طلبات الشبكة بدل إعادة عرض الحالة المنهارة نفسها.
      return <div key={this.state.attempt}>{this.props.children}</div>
    }
    const t = translateText
    return (
      <div className="flex min-h-[50vh] items-center justify-center px-4 py-16"
        style={{ background: 'var(--surface-2)' }}>
        <div role="alert" className="w-full max-w-md rounded-3xl border p-8 text-center shadow-sm"
          style={{ background: 'var(--surface)', borderColor: 'var(--border)', color: 'var(--text)' }}>
          <TriangleAlert className="mx-auto mb-4 h-12 w-12" style={{ color: 'var(--brand)' }} aria-hidden="true" />
          <h1 className="mb-2 text-xl font-bold">{t('تعذر عرض الدليل الطبي')}</h1>
          <p className="mb-6 text-sm" style={{ color: 'var(--text-muted)' }}>
            {t('حدث خطأ غير متوقع أثناء تحميل بيانات الدليل. بياناتك محفوظة، ويمكنك إعادة المحاولة الآن.')}
          </p>
          <button type="button" onClick={this.retry}
            className="inline-flex min-h-11 items-center gap-2 rounded-xl px-5 py-2.5 font-semibold"
            style={{ background: 'var(--brand)', color: 'var(--brand-contrast)' }}>
            <RotateCcw className="h-4 w-4" aria-hidden="true" />
            {t('إعادة المحاولة')}
          </button>
        </div>
      </div>
    )
  }
}
