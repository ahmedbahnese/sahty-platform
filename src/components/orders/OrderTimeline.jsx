import { useLanguage } from '../../contexts/LanguageContext'
import { formatDateTime } from '../../lib/orderFlow'

/** خط زمني موحد: حالة سابقة/جديدة/من/وقت/سبب من سجل الأحداث. */
export default function OrderTimeline({ timeline = [] }) {
  const { t, lang } = useLanguage()
  if (!timeline.length) {
    return <p className="text-sm text-ink-muted">{t('لا أحداث مسجلة بعد.')}</p>
  }
  return (
    <ol className="space-y-3" aria-label={t('سجل حالة الطلب')}>
      {timeline.map((event, index) => (
        <li key={index} className="flex gap-3">
          <span aria-hidden="true" className="mt-1.5 h-2.5 w-2.5 shrink-0 rounded-full bg-brand" />
          <div className="min-w-0 text-sm">
            <p className="font-bold text-ink">
              {t(event.to_status_label_ar || 'حالة غير معروفة')}
              {event.from_status ? (
                <span className="font-normal text-ink-muted">
                  {' '}({t('من')}: {t(event.from_status_label_ar || 'حالة غير معروفة')})
                </span>
              ) : null}
            </p>
            <p className="text-ink-muted">
              {formatDateTime(event.created_at, lang)}
              {event.actor_label_ar ? ` — ${event.actor_label_ar}` : event.actor_name ? ` — ${event.actor_name}` : ''}
            </p>
            {event.reason ? <p className="text-ink-muted">{event.reason}</p> : null}
          </div>
        </li>
      ))}
    </ol>
  )
}
