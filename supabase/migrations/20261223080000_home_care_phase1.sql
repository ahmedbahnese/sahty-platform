-- home_care مرحلة 1: فئة رابعة فوق OrderFlow على
-- nursing_service_requests القائم. إضافات آمنة قابلة للتراجع،
-- لا جدول orders، لا حذف/استبدال بيانات/جداول/وظائف.
-- التطبيق ينشئ نفس البنية ذاتيًا (checkfirst) لأن الإقلاع لا
-- يشغّل migrations؛ هذه الهجرة توثيق وتطبيق يدوي اختياري في
-- Supabase الحالي نفسه.
-- RLS: تفعيل بلا سياسات عامة (لا anon/authenticated مباشرة؛
-- الخادم يفحص الملكية/التغطية/الإسناد لكل طلب).
-- ملحوظة صدق: لم يُتحقق من RLS مستقلًا داخل Supabase.
-- FK حذف حساب: SET NULL للتدقيق بلا بيانات طبية — لا RESTRICT
-- يعطّل purge (pending→purging→purged).

CREATE TABLE IF NOT EXISTS order_offers (
  id SERIAL PRIMARY KEY,
  kind VARCHAR(20) NOT NULL DEFAULT 'home_care',
  order_id INTEGER NOT NULL,
  provider_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
  provider_service_id INTEGER,
  price_egp FLOAT NOT NULL,
  duration_minutes INTEGER,
  proposed_datetime TIMESTAMP,
  note TEXT,
  status VARCHAR(20) NOT NULL DEFAULT 'pending',
  expires_at TIMESTAMP,
  decided_at TIMESTAMP,
  decision_reason TEXT,
  created_at TIMESTAMP, updated_at TIMESTAMP,
  CONSTRAINT uq_order_offer_provider
    UNIQUE (kind, order_id, provider_user_id)
);
CREATE TABLE IF NOT EXISTS data_access_log (
  id SERIAL PRIMARY KEY,
  kind VARCHAR(20) NOT NULL DEFAULT 'home_care',
  order_id INTEGER NOT NULL,
  viewer_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
  viewer_role VARCHAR(40),
  access_level VARCHAR(20) NOT NULL,
  fields_json TEXT,
  context VARCHAR(60),
  created_at TIMESTAMP
);

-- أعمدة home_care/OrderFlow على nursing_service_requests (إضافة فقط)
ALTER TABLE nursing_service_requests
  ADD COLUMN IF NOT EXISTS flow_status VARCHAR(30);
ALTER TABLE nursing_service_requests
  ADD COLUMN IF NOT EXISTS price_state VARCHAR(30) DEFAULT 'estimated';
ALTER TABLE nursing_service_requests
  ADD COLUMN IF NOT EXISTS price_breakdown_json TEXT;
ALTER TABLE nursing_service_requests
  ADD COLUMN IF NOT EXISTS total_egp FLOAT;
ALTER TABLE nursing_service_requests
  ADD COLUMN IF NOT EXISTS appointment_state VARCHAR(20) DEFAULT 'none';
ALTER TABLE nursing_service_requests
  ADD COLUMN IF NOT EXISTS proposed_datetime TIMESTAMP;
ALTER TABLE nursing_service_requests
  ADD COLUMN IF NOT EXISTS address_snapshot_json TEXT;
ALTER TABLE nursing_service_requests
  ADD COLUMN IF NOT EXISTS manual_review BOOLEAN DEFAULT FALSE;
ALTER TABLE nursing_service_requests
  ADD COLUMN IF NOT EXISTS expires_at TIMESTAMP;
ALTER TABLE nursing_service_requests
  ADD COLUMN IF NOT EXISTS idempotency_key VARCHAR(120);
ALTER TABLE nursing_service_requests
  ADD COLUMN IF NOT EXISTS submitted_at TIMESTAMP;
ALTER TABLE nursing_service_requests
  ADD COLUMN IF NOT EXISTS dispatch_mode VARCHAR(20);
ALTER TABLE nursing_service_requests
  ADD COLUMN IF NOT EXISTS area_label VARCHAR(200);
ALTER TABLE nursing_service_requests
  ADD COLUMN IF NOT EXISTS service_category VARCHAR(60);
ALTER TABLE nursing_service_requests
  ADD COLUMN IF NOT EXISTS accepted_offer_id INTEGER;

CREATE INDEX IF NOT EXISTS ix_order_offers_order
  ON order_offers (kind, order_id, status);
CREATE INDEX IF NOT EXISTS ix_data_access_log_order
  ON data_access_log (kind, order_id, created_at);
CREATE INDEX IF NOT EXISTS ix_nursing_requests_dispatch
  ON nursing_service_requests (dispatch_mode, flow_status);

ALTER TABLE order_offers ENABLE ROW LEVEL SECURITY;
ALTER TABLE data_access_log ENABLE ROW LEVEL SECURITY;
