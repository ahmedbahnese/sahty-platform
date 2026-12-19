-- Website CMS: وثيقة محتوى مسودة/منشور + نسخ للتراجع.
-- التطبيق ينشئ الجدولين ذاتيًا (checkfirst)؛ هذا الملف توثيقي/يدوي.
CREATE TABLE IF NOT EXISTS site_cms_document (
    id SERIAL PRIMARY KEY,
    draft_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    published_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    version INTEGER NOT NULL DEFAULT 0,
    draft_updated_by VARCHAR(160),
    draft_updated_at TIMESTAMP,
    published_by VARCHAR(160),
    published_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT now()
);
CREATE TABLE IF NOT EXISTS site_cms_versions (
    id SERIAL PRIMARY KEY,
    version INTEGER NOT NULL,
    document_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    published_by VARCHAR(160),
    note VARCHAR(200) DEFAULT '',
    created_at TIMESTAMP DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_site_cms_versions_version ON site_cms_versions (version);
ALTER TABLE site_cms_document ENABLE ROW LEVEL SECURITY;
ALTER TABLE site_cms_versions ENABLE ROW LEVEL SECURITY;
