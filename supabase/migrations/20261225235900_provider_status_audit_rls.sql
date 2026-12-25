-- Phase 2 (2026-12-25): مصدر حقيقة حالة المقدّم + تدقيق دائم.
--
-- لا جدول جديد: قرارات الاعتماد وفتح/تحميل/رفع مستندات الاعتماد
-- وتغييرات الظهور/الاستقبال تُدقَّق في provider_audit_logs القائم
-- (من/متى/ماذا/نتيجة في detail JSON — بلا محتوى طبي وبلا اسم ملف
-- وبلا مسار تخزين). حذف audit_logs الإداري بعد 24 ساعة لا يمس
-- هذا السجل إطلاقًا، ولا يُحذف منه تاريخيًا أي صف.
--
-- التطبيق ينشئ الجدول ذاتيًا (checkfirst) ويضمن RLS عند الإقلاع
-- على Postgres؛ هذا الملف توثيق لنفس المخطط الأمني فقط، ولا يحتاج
-- تنفيذًا يدويًا في الإنتاج. إضافي وآمن للتكرار، بلا حذف بيانات.

alter table public.provider_audit_logs enable row level security;
revoke all on table public.provider_audit_logs from anon;
revoke all on table public.provider_audit_logs from authenticated;
-- لا سياسات: الوصول عبر التطبيق الخادمي فقط (لا anon/authenticated).
