-- OrderFlow: إضافات آمنة قابلة للتراجع فوق lab_requests و
-- radiology_requests وpharmacy_orders. لا جدول orders، لا حذف،
-- لا استبدال بيانات/جداول/وظائف. التطبيق ينشئ نفس البنية ذاتيًا
-- (checkfirst) لأن الإقلاع لا يشغّل migrations؛ هذه الهجرة توثيق
-- وتطبيق يدوي اختياري في Supabase الحالي نفسه.
-- RLS: تفعيل بلا سياسات عامة (لا anon/authenticated مباشرة؛
-- الخادم مالك الجداول يفحص الملكية/الإسناد لكل طلب).
-- ملحوظة صدق: لم يُتحقق من RLS مستقلًا داخل Supabase.

CREATE TABLE IF NOT EXISTS order_drafts (
  id SERIAL PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  kind VARCHAR(20) NOT NULL,
  step VARCHAR(40) DEFAULT 'items',
  payload_json TEXT DEFAULT '{}',
  created_at TIMESTAMP, updated_at TIMESTAMP,
  CONSTRAINT uq_order_draft_user_kind UNIQUE (user_id, kind)
);
CREATE TABLE IF NOT EXISTS order_price_history (
  id SERIAL PRIMARY KEY,
  kind VARCHAR(20) NOT NULL, order_id INTEGER NOT NULL,
  old_total_egp FLOAT, new_total_egp FLOAT,
  old_breakdown_json TEXT, new_breakdown_json TEXT,
  reason TEXT, price_state VARCHAR(30) NOT NULL DEFAULT 'estimated',
  changed_by_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
  approved_by_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
  approved_at TIMESTAMP, created_at TIMESTAMP
);
CREATE TABLE IF NOT EXISTS order_notification_jobs (
  id SERIAL PRIMARY KEY,
  kind VARCHAR(20) NOT NULL, order_id INTEGER NOT NULL,
  event_type VARCHAR(60) NOT NULL,
  recipient_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
  channel VARCHAR(20) NOT NULL,
  title VARCHAR(200) NOT NULL, message TEXT NOT NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'queued',
  attempts_count INTEGER DEFAULT 0, next_attempt_at TIMESTAMP,
  dedupe_key VARCHAR(200) NOT NULL,
  created_at TIMESTAMP, updated_at TIMESTAMP,
  CONSTRAINT uq_order_notif_job_dedupe UNIQUE (dedupe_key)
);
CREATE TABLE IF NOT EXISTS order_notification_attempts (
  id SERIAL PRIMARY KEY,
  job_id INTEGER NOT NULL
    REFERENCES order_notification_jobs(id) ON DELETE CASCADE,
  channel VARCHAR(20) NOT NULL, result VARCHAR(20) NOT NULL,
  provider_message_id VARCHAR(200), error TEXT,
  created_at TIMESTAMP
);
CREATE TABLE IF NOT EXISTS order_idempotency_keys (
  id SERIAL PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  key VARCHAR(120) NOT NULL, kind VARCHAR(20) NOT NULL,
  order_id INTEGER, created_at TIMESTAMP,
  CONSTRAINT uq_order_idempotency_user_key UNIQUE (user_id, key)
);
CREATE TABLE IF NOT EXISTS user_saved_locations (
  id SERIAL PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  latitude FLOAT, longitude FLOAT, accuracy_m FLOAT,
  address TEXT, address_details TEXT, place_name VARCHAR(200),
  consent_at TIMESTAMP, created_at TIMESTAMP, updated_at TIMESTAMP,
  CONSTRAINT uq_user_saved_location UNIQUE (user_id)
);

-- أعمدة OrderFlow على الجداول القائمة (إضافة فقط)
DO $$
DECLARE t TEXT;
BEGIN
  FOREACH t IN ARRAY ARRAY['lab_requests','radiology_requests',
                           'pharmacy_orders'] LOOP
    EXECUTE format('ALTER TABLE %I ADD COLUMN IF NOT EXISTS flow_status VARCHAR(30)', t);
    EXECUTE format('ALTER TABLE %I ADD COLUMN IF NOT EXISTS price_state VARCHAR(30) DEFAULT ''estimated''', t);
    EXECUTE format('ALTER TABLE %I ADD COLUMN IF NOT EXISTS price_breakdown_json TEXT', t);
    EXECUTE format('ALTER TABLE %I ADD COLUMN IF NOT EXISTS service_fee_egp FLOAT', t);
    EXECUTE format('ALTER TABLE %I ADD COLUMN IF NOT EXISTS delivery_fee_egp FLOAT', t);
    EXECUTE format('ALTER TABLE %I ADD COLUMN IF NOT EXISTS total_egp FLOAT', t);
    EXECUTE format('ALTER TABLE %I ADD COLUMN IF NOT EXISTS appointment_state VARCHAR(20) DEFAULT ''none''', t);
    EXECUTE format('ALTER TABLE %I ADD COLUMN IF NOT EXISTS proposed_datetime TIMESTAMP', t);
    EXECUTE format('ALTER TABLE %I ADD COLUMN IF NOT EXISTS address_snapshot_json TEXT', t);
    EXECUTE format('ALTER TABLE %I ADD COLUMN IF NOT EXISTS manual_review BOOLEAN DEFAULT FALSE', t);
    EXECUTE format('ALTER TABLE %I ADD COLUMN IF NOT EXISTS expires_at TIMESTAMP', t);
    EXECUTE format('ALTER TABLE %I ADD COLUMN IF NOT EXISTS idempotency_key VARCHAR(120)', t);
    EXECUTE format('ALTER TABLE %I ADD COLUMN IF NOT EXISTS submitted_at TIMESTAMP', t);
  END LOOP;
END $$;
ALTER TABLE lab_requests
  ADD COLUMN IF NOT EXISTS provider_registration_id INTEGER;
ALTER TABLE radiology_requests
  ADD COLUMN IF NOT EXISTS provider_registration_id INTEGER;
ALTER TABLE provider_request_events
  ADD COLUMN IF NOT EXISTS unified_from_status VARCHAR(30);
ALTER TABLE provider_request_events
  ADD COLUMN IF NOT EXISTS reason TEXT;
ALTER TABLE provider_request_events
  ADD COLUMN IF NOT EXISTS metadata_json TEXT;

CREATE INDEX IF NOT EXISTS ix_lab_requests_provider_reg
  ON lab_requests (provider_registration_id);
CREATE INDEX IF NOT EXISTS ix_radiology_requests_provider_reg
  ON radiology_requests (provider_registration_id);
CREATE INDEX IF NOT EXISTS ix_order_price_history_order
  ON order_price_history (kind, order_id);
CREATE INDEX IF NOT EXISTS ix_order_notif_jobs_due
  ON order_notification_jobs (status, next_attempt_at);

ALTER TABLE order_drafts ENABLE ROW LEVEL SECURITY;
ALTER TABLE order_price_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE order_notification_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE order_notification_attempts ENABLE ROW LEVEL SECURITY;
ALTER TABLE order_idempotency_keys ENABLE ROW LEVEL SECURITY;
ALTER TABLE user_saved_locations ENABLE ROW LEVEL SECURITY;
