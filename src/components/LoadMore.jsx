import { Loader2 } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'

// زر «تحميل المزيد» الواسع + شريط تقدّم «بيظهر X من Y».
// الزر رابط حقيقي href="?page=N": بدون JS يفتح نفس الصفحة بعدد
// الصفحات المطلوب (بقدر ما تسمح SPA)، ومع JS يضيف في مكانه بدون
// تحريك العناصر الموجودة. يختفي الزر لما تخلص النتائج، والفوتر
// العام يظهر بعده مباشرة (لا تمرير لا نهائي).
export default function LoadMore({
  shown,
  total,
  hasMore,
  loadingMore,
  moreError,
  href,
  onLoadMore,
  announcement,
}) {
  const { t } = useLanguage()
  if (!total) return null
  const percent = Math.min(100, Math.round((shown / total) * 100))
  return (
    <div className="mt-8">
      <p className="mb-2 text-center text-sm text-gray-500">
        {t('بيظهر {shown} من {total}', { shown, total })}
      </p>
      <div
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={total}
        aria-valuenow={shown}
        aria-label={t('بيظهر {shown} من {total}', { shown, total })}
        className="mx-auto mb-4 h-2 w-full max-w-md overflow-hidden rounded-full bg-gray-200"
        dir="rtl"
      >
        <div
          className="h-full rounded-full transition-[width] duration-300"
          style={{ width: `${percent}%`, background: 'var(--brand)' }}
        />
      </div>
      {moreError && (
        <p role="alert" className="mb-3 text-center text-sm font-medium text-red-600">
          {t('مش قادرين نحمّل المزيد. جرّب تاني')}
        </p>
      )}
      {hasMore && (
        <a
          href={href}
          onClick={onLoadMore}
          aria-disabled={loadingMore || undefined}
          className={`flex min-h-12 w-full items-center justify-center gap-2 rounded-2xl border border-gray-200 bg-white px-6 py-3 text-base font-bold text-gray-800 shadow-sm transition hover:border-blue-300 hover:bg-blue-50 ${loadingMore ? 'pointer-events-none opacity-60' : ''}`}
        >
          {loadingMore && <Loader2 className="h-5 w-5 animate-spin" aria-hidden="true" />}
          {loadingMore ? t('جارٍ التحميل...') : t('تحميل المزيد')}
        </a>
      )}
      <span aria-live="polite" className="sr-only">
        {announcement
          ? t('اتضاف {added} — بيظهر {shown} من {total}', announcement)
          : ''}
      </span>
    </div>
  )
}
