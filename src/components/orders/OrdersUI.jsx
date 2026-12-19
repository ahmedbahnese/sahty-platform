/**
 * مكوّنات صفحات الطلبات الموحدة (المرحلة 4 من مواصفة الواجهة — بند 7).
 * تُستخدم في طلبات الأدوية والتحاليل والأشعة، وDetailDrawer مصمم
 * لإعادة الاستخدام لاحقًا لتفاصيل موعد/روشتة/نتيجة تحليل/إعدادات.
 * الألوان من متغيرات المرحلة 1 فقط ولون براند واحد.
 */
import { useEffect } from 'react'
import { createPortal } from 'react-dom'
import { Plus, X } from 'lucide-react'
import { useLanguage } from '../../contexts/LanguageContext'

/**
 * لوحة تفاصيل عائمة:
 * - ديسكتوب (md+): side drawer من الشمال بعرض 480px.
 * - موبايل: bottom sheet بارتفاع 90% من الشاشة.
 * الصفحة تحتها تحافظ على موضع التمرير: القفل بـ overflow:hidden فقط
 * (لا position:fixed على الجسم) فيبقى scrollY كما هو عند الفتح والإغلاق.
 */
export function DetailDrawer({ open, onClose, title, subtitle, children }) {
  const { t } = useLanguage()

  useEffect(() => {
    if (!open) return undefined
    const root = document.documentElement
    const prevOverflow = root.style.overflow
    root.style.overflow = 'hidden'
    const onKey = (e) => { if (e.key === 'Escape') onClose() }
    document.addEventListener('keydown', onKey)
    return () => {
      root.style.overflow = prevOverflow
      document.removeEventListener('keydown', onKey)
    }
  }, [open, onClose])

  if (!open) return null

  // Portal إلى body: أي سلف بـ transform/filter في التخطيط يكسر
  // position:fixed فيجعل اللوحة تتبع الصفحة بدل الشاشة.
  return createPortal(
    <div className="fixed inset-0 z-[60]" role="dialog" aria-modal="true" aria-label={title}>
      <div
        className="absolute inset-0 bg-black/40 animate-in fade-in-0 duration-200"
        onClick={onClose}
      />
      <div
        className="absolute inset-x-0 bottom-0 flex h-[90dvh] flex-col rounded-t-3xl bg-surface shadow-2xl
          animate-in slide-in-from-bottom duration-300
          md:inset-x-auto md:left-0 md:top-0 md:h-full md:w-[480px] md:max-w-[92vw]
          md:rounded-none md:rounded-r-3xl md:slide-in-from-left"
      >
        {/* مقبض السحب — موبايل فقط */}
        <div className="flex justify-center pt-2.5 md:hidden" aria-hidden="true">
          <span className="h-1.5 w-12 rounded-full bg-surface-2" />
        </div>
        <div className="flex items-start justify-between gap-3 border-b border-line px-4 py-3 md:px-5 md:py-4">
          <div className="min-w-0">
            <h2 className="truncate text-base font-bold text-ink">{title}</h2>
            {subtitle ? <p className="mt-0.5 text-xs text-ink-muted">{subtitle}</p> : null}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label={t('إغلاق')}
            className="shrink-0 rounded-lg p-1.5 text-ink-muted transition-colors hover:bg-surface-2 hover:text-ink"
          >
            <X size={18} />
          </button>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 py-4 md:px-5">
          {children}
        </div>
      </div>
    </div>,
    document.body,
  )
}

/**
 * ترويسة موحدة لصفحات الطلبات: عنوان + وصف قصير + زر «طلب جديد»
 * في نفس المكان دائمًا. على الموبايل يتحول الزر إلى FAB عائم أسفل
 * اليمين (المساعد العائم أسفل الشمال) فوق شريط التنقل السفلي
 * بنفس إزاحة --sehaty-fab-bottom، فلا يغطي التنقل ولا المحتوى
 * (الصفحات تضيف حشوة سفلية للموبايل).
 */
export function OrdersHeader({ icon: Icon, title, description, actionLabel, onAction, showAction = true }) {
  return (
    <>
      <div className="mb-6 flex items-center justify-between gap-3">
        <div className="flex min-w-0 items-center gap-3">
          <div className="shrink-0 rounded-xl bg-brand p-2.5 text-brand-contrast"><Icon size={22} /></div>
          <div className="min-w-0">
            <h1 className="text-lg font-bold leading-snug text-ink sm:text-xl">{title}</h1>
            <p className="text-sm text-ink-muted">{description}</p>
          </div>
        </div>
        {showAction && (
          <button
            type="button"
            onClick={onAction}
            className="hidden shrink-0 items-center gap-2 rounded-lg bg-brand px-4 py-2 text-sm font-medium text-brand-contrast transition-opacity hover:opacity-90 md:inline-flex"
          >
            <Plus size={16} /> {actionLabel}
          </button>
        )}
      </div>
      {showAction && createPortal(
        <button
          type="button"
          onClick={onAction}
          className="fixed right-4 z-40 inline-flex h-14 items-center gap-2 rounded-full bg-brand px-5 text-sm font-bold text-brand-contrast shadow-lg transition-opacity hover:opacity-90 md:hidden"
          style={{ bottom: 'calc(88px + env(safe-area-inset-bottom, 0px))' }}
        >
          <Plus size={18} /> {actionLabel}
        </button>,
        document.body,
      )}
    </>
  )
}

/**
 * شريط فلترة الحالات الموحد: شيبس بلون براند واحد، تمرير أفقي على
 * الموبايل مع تلاشي (fade) عند الطرفين — لا شيب مقطوع ولا لفّ لأسطر.
 * items: [{ key, label, count }] — التسميات مترجمة من الصفحة.
 */
export function StatusFilterBar({ items, value, onChange }) {
  return (
    <div className="relative mb-6">
      <div
        className="flex gap-1 overflow-x-auto rounded-xl border border-line bg-surface p-1
          [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
        role="tablist"
      >
        {items.map((item) => {
          const active = value === item.key
          return (
            <button
              key={item.key}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => onChange(item.key)}
              className={`flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg px-4 py-2 text-sm font-medium transition-colors
                ${active ? 'bg-brand text-brand-contrast' : 'text-ink-muted hover:bg-surface-2 hover:text-ink'}`}
            >
              {item.label}
              <span
                className={`rounded-full px-1.5 py-0.5 text-xs
                  ${active ? 'bg-white/20 text-brand-contrast' : 'bg-surface-2 text-ink-muted'}`}
              >
                {item.count}
              </span>
            </button>
          )
        })}
      </div>
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-y-0 left-0 w-8 rounded-l-xl bg-gradient-to-r from-[var(--surface)] to-transparent md:hidden"
      />
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-y-0 right-0 w-8 rounded-r-xl bg-gradient-to-l from-[var(--surface)] to-transparent md:hidden"
      />
    </div>
  )
}

/** كارت الحالة الفاضية الموحد: أيقونة + نص قصير + زر الإجراء. */
export function OrdersEmptyState({ icon: Icon, text, actionLabel, onAction, showAction = true }) {
  return (
    <div className="rounded-2xl border border-line bg-surface px-4 py-14 text-center">
      <Icon size={40} className="mx-auto mb-3 text-ink-muted opacity-50" />
      <p className="text-sm text-ink-muted">{text}</p>
      {showAction && (
        <button
          type="button"
          onClick={onAction}
          className="mt-4 inline-flex items-center gap-2 rounded-lg bg-brand px-4 py-2 text-sm font-medium text-brand-contrast transition-opacity hover:opacity-90"
        >
          <Plus size={16} /> {actionLabel}
        </button>
      )}
    </div>
  )
}

/** تنبيه موحد فوق اللوحات العائمة (z أعلى من DetailDrawer والـmodals). */
export function OrdersToast({ toast }) {
  const { t } = useLanguage()
  if (!toast) return null
  return createPortal(
    <div
      className={`fixed left-1/2 top-4 z-[80] -translate-x-1/2 rounded-xl px-6 py-3 text-sm font-medium text-white shadow-lg
        ${toast.type === 'error' ? 'bg-red-500' : 'bg-green-500'}`}
    >
      {t(toast.msg)}
    </div>,
    document.body,
  )
}
