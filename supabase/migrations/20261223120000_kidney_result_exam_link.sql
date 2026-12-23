-- ربط نتيجة وظائف الكلى بالفحص المحدد داخل طلب الأشعة.
-- إضافة آمنة قابلة للتراجع فقط؛ الرفع/المراجعة/valid_until
-- والضغط lossless وB2 الخاص والروابط المؤقتة والaudit قائمة
-- في منظومة المستندات الطبية. التطبيق يضيف العمود ذاتيًا
-- (checkfirst)؛ هذه الهجرة توثيق وتطبيق يدوي اختياري في
-- Supabase الحالي نفسه. RLS قائم بلا سياسات عامة — لم يُتحقق
-- منه مستقلًا داخل Supabase.

ALTER TABLE kidney_function_results
  ADD COLUMN IF NOT EXISTS exam_id INTEGER;

CREATE INDEX IF NOT EXISTS ix_kidney_results_exam
  ON kidney_function_results (exam_id, request_id);
