-- home_care مرحلة 2: رفع سعر مريض بحدود، إلغاء متدرج بسياسة
-- محفوظة، دفعات منطقة، وصول وتقرير زيارة، طلب تغيير.
-- إضافات آمنة قابلة للتراجع فقط على جداول قائمة، لا حذف/استبدال.
-- التطبيق ينشئ نفس الأعمدة ذاتيًا (checkfirst) لأن الإقلاع لا
-- يشغّل migrations؛ هذه الهجرة توثيق وتطبيق يدوي اختياري في
-- Supabase الحالي نفسه. RLS قائم من مرحلة 1 بلا سياسات عامة —
-- لم يُتحقق منه مستقلًا داخل Supabase.
-- FK: لا مفاتيح جديدة، فلا شيء يعطّل purge حذف الحساب
-- (pending→purging→purged)؛ إخفاء الهوية يفرّغ تقرير/تغيير/
-- مستلمي توزيع طلبات المريض.

ALTER TABLE order_offers
  ADD COLUMN IF NOT EXISTS version INTEGER DEFAULT 1;
ALTER TABLE order_offers
  ADD COLUMN IF NOT EXISTS price_change_reason TEXT;

ALTER TABLE nursing_service_requests
  ADD COLUMN IF NOT EXISTS patient_price_egp FLOAT;
ALTER TABLE nursing_service_requests
  ADD COLUMN IF NOT EXISTS price_raise_count INTEGER DEFAULT 0;
ALTER TABLE nursing_service_requests
  ADD COLUMN IF NOT EXISTS last_price_raise_at TIMESTAMP;
ALTER TABLE nursing_service_requests
  ADD COLUMN IF NOT EXISTS cancellation_policy_json TEXT;
ALTER TABLE nursing_service_requests
  ADD COLUMN IF NOT EXISTS cancellation_fee_egp FLOAT;
ALTER TABLE nursing_service_requests
  ADD COLUMN IF NOT EXISTS cancellation_fee_percent INTEGER;
ALTER TABLE nursing_service_requests
  ADD COLUMN IF NOT EXISTS cancelled_by_role VARCHAR(20);
ALTER TABLE nursing_service_requests
  ADD COLUMN IF NOT EXISTS dispatch_batch INTEGER DEFAULT 0;
ALTER TABLE nursing_service_requests
  ADD COLUMN IF NOT EXISTS dispatch_status VARCHAR(30);
ALTER TABLE nursing_service_requests
  ADD COLUMN IF NOT EXISTS dispatch_next_at TIMESTAMP;
ALTER TABLE nursing_service_requests
  ADD COLUMN IF NOT EXISTS dispatch_recipients_json TEXT;
ALTER TABLE nursing_service_requests
  ADD COLUMN IF NOT EXISTS arrived_at TIMESTAMP;
ALTER TABLE nursing_service_requests
  ADD COLUMN IF NOT EXISTS visit_report_json TEXT;
ALTER TABLE nursing_service_requests
  ADD COLUMN IF NOT EXISTS change_request_json TEXT;

CREATE INDEX IF NOT EXISTS ix_nursing_requests_dispatch_next
  ON nursing_service_requests (dispatch_status, dispatch_next_at);
