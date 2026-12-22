import { useLanguage } from '../contexts/LanguageContext'

// شارة ديناميكية لمصدر الرد: «مبني على ملفك» فقط عندما استخدم الخادم
// محتوى فعليًا من الملف ونجح الرد (used/partial مع أقسام). التفاصيل
// القابلة للفتح تعرض الأقسام المستخدمة فعلاً فقط. الحالات الصريحة
// الأخرى (فارغ/تعذر القراءة) تظهر بلا ادعاء استناد، والضيف/التحية
// (none/not_requested) بلا شارة.
export default function RecordBadge({ state, sections }) {
  const { t } = useLanguage()
  const used = Array.isArray(sections) ? sections : []
  if ((state === 'used' || state === 'partial') && used.length > 0) {
    return (
      <details className="mt-1.5 text-xs" data-record-state={state}>
        <summary className="cursor-pointer font-semibold text-emerald-700 dark:text-emerald-300">
          {state === 'used'
            ? t('✓ مبني على ملفك الطبي')
            : t('✓ مبني جزئيًا على ملفك الطبي')}
          <span className="ms-1 font-normal opacity-80">{t('(الأقسام المستخدمة)')}</span>
        </summary>
        <ul className="mt-1 list-disc space-y-0.5 ps-5 text-gray-600 dark:text-gray-300">
          {used.map(section => (
            <li key={section.key}>
              {t(section.label)}
              {section.count ? ` (${section.count})` : ''}
            </li>
          ))}
        </ul>
        {state === 'partial' && (
          <p className="mt-1 text-gray-500 dark:text-gray-400">
            {t('بعض الأقسام ذات الصلة فارغة أو لم تُعرض كلها، فباقي الرد معلومات عامة.')}
          </p>
        )}
      </details>
    )
  }
  if (state === 'empty') {
    return (
      <p className="mt-1.5 text-xs text-gray-500 dark:text-gray-400" data-record-state="empty">
        {t('لا بيانات مسجلة ذات صلة في ملفك — هذا رد عام.')}
      </p>
    )
  }
  if (state === 'unavailable') {
    return (
      <p className="mt-1.5 text-xs text-amber-700 dark:text-amber-300" data-record-state="unavailable">
        {t('تعذرت قراءة ملفك الطبي — هذا رد عام لا يستند إلى ملفك.')}
      </p>
    )
  }
  return null
}
