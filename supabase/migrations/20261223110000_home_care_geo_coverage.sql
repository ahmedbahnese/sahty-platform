-- home_care تغطية هندسية: provider_coverage بمحافظة/مدينة من
-- قائمة مغلقة موحدة (27 محافظة) + نطاق اختياري 1–30كم بمركز
-- داخل نفس المحافظة، ومحافظة/مدينة على طلب التمريض القائم.
-- إضافات آمنة قابلة للتراجع فقط، بلا حذف/دمج/استبدال وبلا
-- تغيير معمل/أشعة/صيدلية وبلا دفع إلكتروني. التطبيق ينشئ نفس
-- الجدول/الأعمدة ذاتيًا (checkfirst) لأن الإقلاع لا يشغّل
-- migrations؛ هذه الهجرة توثيق وتطبيق يدوي اختياري في Supabase
-- الحالي نفسه. RLS بلا سياسات عامة + فحص خادمي — لم يُتحقق منه
-- مستقلًا داخل Supabase.
-- FK provider_user_id ON DELETE SET NULL حتى لا يعطّل حذف حساب
-- pending/purging/purged؛ إخفاء الهوية يعطّل التغطية ويفرّغ
-- المركز والنطاق. service_areas النصية تبقى للعرض/التوافق فقط.

CREATE TABLE IF NOT EXISTS provider_coverage (
  id SERIAL PRIMARY KEY,
  provider_user_id INTEGER REFERENCES users (id) ON DELETE SET NULL,
  role VARCHAR(40) NOT NULL DEFAULT 'nurse',
  governorate VARCHAR(100) NOT NULL,
  city VARCHAR(150) NOT NULL,
  center_lat FLOAT,
  center_lng FLOAT,
  radius_km FLOAT,
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMP,
  updated_at TIMESTAMP,
  CONSTRAINT uq_provider_coverage_area
    UNIQUE (provider_user_id, role, governorate, city),
  CONSTRAINT ck_provider_coverage_radius
    CHECK (radius_km IS NULL OR (radius_km >= 1 AND radius_km <= 30)),
  CONSTRAINT ck_provider_coverage_radius_center
    CHECK (radius_km IS NULL
           OR (center_lat IS NOT NULL AND center_lng IS NOT NULL))
);

CREATE INDEX IF NOT EXISTS ix_provider_coverage_provider
  ON provider_coverage (provider_user_id, role, is_active);
CREATE INDEX IF NOT EXISTS ix_provider_coverage_area
  ON provider_coverage (governorate, city, is_active);

ALTER TABLE provider_coverage ENABLE ROW LEVEL SECURITY;

ALTER TABLE nursing_service_requests
  ADD COLUMN IF NOT EXISTS governorate VARCHAR(100);
ALTER TABLE nursing_service_requests
  ADD COLUMN IF NOT EXISTS city VARCHAR(150);

CREATE INDEX IF NOT EXISTS ix_nursing_requests_geo
  ON nursing_service_requests (governorate, city, dispatch_mode);
