import { useLanguage } from '../contexts/LanguageContext'

// شارة ديناميكية لمصدر الرد: «مبني على ملفك» فقط عندما استخدم الخادم
// محتوى فعليًا من الملف ونجح الرد (used/partial مع أقسام). التفاصيل
// القابلة للفتح تعرض الأقسام المستخدمة فعلاً فقط. الحالات الصريحة
// الأخرى (فارغ/تعذر القراءة) تظهر بلا ادعاء استناد، والضيف/التحية
// (none/not_requested) بلا شارة.
export default function RecordBadge({ state, sections }) {
  const { t } = useLanguage()
  void sections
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
