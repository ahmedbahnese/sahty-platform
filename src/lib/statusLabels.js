// تسميات الحالات — مصدر واحد للواجهة كلها (مرحلة 4).
// القيم الداخلية إنجليزية في DB، والعرض عربي واحد في كل سطح؛
// حالة مجهولة = «حالة غير معروفة» أبدًا كود إنجليزي خام.
export const UNKNOWN_STATUS_AR = 'حالة غير معروفة'
export function statusLabel(labels, code) {
  return labels?.[code] || UNKNOWN_STATUS_AR
}

export const APPROVAL_STATUS_LABELS = {
  pending: 'قيد المراجعة',
  approved: 'معتمد',
  rejected: 'مرفوض',
  more_information: 'مطلوب استكمال / إعادة رفع',
}

// حالات OrderFlow الموحدة — نفس كلمات الخادم حرفيًا
export const ORDER_STATUS_LABELS = {
  draft: 'مسودة', submitted: 'تم الإرسال',
  under_review: 'قيد المراجعة', needs_action: 'يحتاج إجراء منك',
  accepted: 'قبلته الجهة', scheduled: 'الموعد مؤكد',
  in_progress: 'قيد التنفيذ', ready: 'جاهز للاستلام',
  completed: 'مكتمل', rejected: 'مرفوض',
  cancelled: 'ملغي', expired: 'منتهي',
}

// حالات صندوق المزود الموحدة
export const INBOX_STATUS_LABELS = {
  new: 'جديد', under_review: 'قيد المراجعة', accepted: 'مقبول',
  rejected: 'مرفوض', completed: 'مكتمل', cancelled: 'ملغي',
}

// حالات طلب التمريض الأصلية
export const NURSING_STATUS_LABELS = {
  PENDING: 'جديد', UNDER_REVIEW: 'قيد المراجعة', ACCEPTED: 'مقبول',
  REJECTED: 'مرفوض', SCHEDULED: 'الموعد مؤكد',
  IN_PROGRESS: 'قيد التنفيذ', COMPLETED: 'مكتمل', CANCELLED: 'ملغي',
}

export const CONSULTATION_STATUS_LABELS = {
  requested: 'بانتظار التأكيد', accepted: 'مؤكدة',
  declined: 'معتذر عنها', completed: 'مكتملة', cancelled: 'ملغاة',
}

export const VACCINATION_STATUS_LABELS = {
  taken: 'مُؤخذ', recommended: 'موصى به', upcoming: 'قادم',
  overdue: 'متأخر',
}

export const CONDITION_STATUS_LABELS = {
  active: 'نشط', chronic: 'مزمن', resolved: 'شُفي',
  normal: 'طبيعي', abnormal: 'غير طبيعي', critical: 'حرج',
}
