-- رمز مشاركة كارت الطوارئ: QR يفتح ملخص الملف الطبي للقراءة فقط.
-- التطبيق ينشئ الجدول ذاتيًا عند أول استخدام (checkfirst)؛ هذا الملف توثيق/بديل يدوي.
-- لا يُحفظ الرمز نفسه أبدًا — تجزئته SHA-256 فقط مع رقم نسخة للإلغاء/التجديد.
CREATE TABLE IF NOT EXISTS emergency_share_tokens (
    id SERIAL PRIMARY KEY,
    patient_id INTEGER NOT NULL UNIQUE REFERENCES patients(id),
    token_hash VARCHAR(64) NOT NULL UNIQUE,
    version INTEGER NOT NULL DEFAULT 1,
    revoked_at TIMESTAMP,
    rotated_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_emergency_share_tokens_patient_id
    ON emergency_share_tokens (patient_id);
CREATE INDEX IF NOT EXISTS ix_emergency_share_tokens_token_hash
    ON emergency_share_tokens (token_hash);
