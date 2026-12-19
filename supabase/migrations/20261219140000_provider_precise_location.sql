-- الموقع الدقيق للمنشأة (صيدلية/معمل/أشعة/مستشفى) الذي تحدده بنفسها،
-- لترتيبها للمرضى بالمسافة الفعلية لا بالمدينة فقط.
-- التطبيق يضيف الأعمدة ذاتيًا عند غيابها (ensure_provider_location_columns)،
-- وهذا الملف توثيق/تطبيق يدوي مكافئ.
alter table public.provider_registrations
  add column if not exists latitude double precision,
  add column if not exists longitude double precision,
  add column if not exists location_accuracy_m double precision,
  add column if not exists location_updated_at timestamp;
