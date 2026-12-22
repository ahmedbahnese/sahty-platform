-- قاموس التحاليل والأشعة وأسعار الجهات وأسئلة ما قبل الفحص.
-- توثيقي: التطبيق ينشئ الجداول ذاتيًا عند أول طلب (checkfirst).
-- جدول lab_tests القائم نتائج مرضى، فجدول القاموس lab_test_catalog.
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE IF NOT EXISTS lab_test_catalog (
    id SERIAL PRIMARY KEY,
    code VARCHAR(80) UNIQUE NOT NULL,
    name_ar VARCHAR(200) NOT NULL,
    name_en VARCHAR(200) NOT NULL,
    sample_type VARCHAR(60),
    category VARCHAR(60),
    preparation TEXT,
    preparation_source VARCHAR(300),
    preparation_reviewed_at TIMESTAMP,
    turnaround_hours FLOAT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS imaging_exams (
    id SERIAL PRIMARY KEY,
    code VARCHAR(80) UNIQUE NOT NULL,
    name_ar VARCHAR(200) NOT NULL,
    name_en VARCHAR(200) NOT NULL,
    modality VARCHAR(40),
    body_part VARCHAR(100),
    preparation TEXT,
    preparation_source VARCHAR(300),
    preparation_reviewed_at TIMESTAMP,
    duration_minutes INTEGER,
    uses_contrast BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS lab_test_prices (
    id SERIAL PRIMARY KEY,
    lab_id INTEGER NOT NULL REFERENCES provider_registrations(id),
    lab_user_id INTEGER NOT NULL REFERENCES users(id),
    test_id INTEGER NOT NULL REFERENCES lab_test_catalog(id),
    price_egp FLOAT,
    in_stock BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (lab_id, test_id)
);
CREATE TABLE IF NOT EXISTS imaging_prices (
    id SERIAL PRIMARY KEY,
    center_id INTEGER NOT NULL REFERENCES provider_registrations(id),
    center_user_id INTEGER NOT NULL REFERENCES users(id),
    exam_id INTEGER NOT NULL REFERENCES imaging_exams(id),
    price_egp FLOAT,
    available BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (center_id, exam_id)
);
CREATE TABLE IF NOT EXISTS exam_questions (
    id BIGSERIAL PRIMARY KEY,
    exam_kind VARCHAR(10) NOT NULL CHECK (exam_kind IN ('imaging', 'lab')),
    exam_id BIGINT NOT NULL,
    question_ar TEXT NOT NULL,
    answer_type VARCHAR(20) NOT NULL DEFAULT 'boolean',
    options JSONB,
    required BOOLEAN DEFAULT FALSE,
    blocks_booking BOOLEAN DEFAULT FALSE,
    sort_order INTEGER DEFAULT 0,
    source TEXT,
    reviewed_at TIMESTAMP,
    protocol_ref VARCHAR(200),
    protocol_version VARCHAR(80),
    provider_user_id INTEGER REFERENCES users(id),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS exam_answers (
    id SERIAL PRIMARY KEY,
    request_kind VARCHAR(20) NOT NULL,
    request_id INTEGER NOT NULL,
    patient_id INTEGER NOT NULL REFERENCES patients(id),
    question_id BIGINT NOT NULL REFERENCES exam_questions(id),
    answer TEXT,
    question_text_snapshot TEXT NOT NULL,
    protocol_ref VARCHAR(200),
    protocol_version VARCHAR(80),
    review_status VARCHAR(20) DEFAULT 'pending',
    review_result TEXT,
    reviewed_by INTEGER REFERENCES users(id),
    reviewed_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS request_instructions (
    id SERIAL PRIMARY KEY,
    request_kind VARCHAR(20) NOT NULL,
    request_id INTEGER NOT NULL,
    center_user_id INTEGER NOT NULL REFERENCES users(id),
    center_name VARCHAR(200),
    text TEXT,
    document_id VARCHAR(36),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS kidney_function_results (
    id SERIAL PRIMARY KEY,
    request_kind VARCHAR(20) NOT NULL,
    request_id INTEGER NOT NULL,
    patient_id INTEGER NOT NULL REFERENCES patients(id),
    document_id VARCHAR(36),
    test_date DATE,
    valid_until TIMESTAMP,
    status VARCHAR(20) DEFAULT 'pending',
    rejection_reason TEXT,
    protocol_ref VARCHAR(200),
    protocol_version VARCHAR(80),
    reviewed_by INTEGER REFERENCES users(id),
    reviewed_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

ALTER TABLE lab_requests ADD COLUMN IF NOT EXISTS catalog_test_id INTEGER;
ALTER TABLE lab_requests ADD COLUMN IF NOT EXISTS confirmed_price_egp FLOAT;
ALTER TABLE lab_requests ADD COLUMN IF NOT EXISTS availability_note TEXT;
ALTER TABLE lab_requests ADD COLUMN IF NOT EXISTS review_state VARCHAR(30) DEFAULT 'none';
ALTER TABLE radiology_requests ADD COLUMN IF NOT EXISTS exam_id INTEGER;
ALTER TABLE radiology_requests ADD COLUMN IF NOT EXISTS confirmed_price_egp FLOAT;
ALTER TABLE radiology_requests ADD COLUMN IF NOT EXISTS availability_note TEXT;
ALTER TABLE radiology_requests ADD COLUMN IF NOT EXISTS review_state VARCHAR(30) DEFAULT 'none';

CREATE INDEX IF NOT EXISTS ix_lab_catalog_name_ar_trgm
    ON lab_test_catalog USING gin (name_ar gin_trgm_ops);
CREATE INDEX IF NOT EXISTS ix_lab_catalog_name_en_trgm
    ON lab_test_catalog USING gin (name_en gin_trgm_ops);
CREATE INDEX IF NOT EXISTS ix_imaging_name_ar_trgm
    ON imaging_exams USING gin (name_ar gin_trgm_ops);
CREATE INDEX IF NOT EXISTS ix_imaging_name_en_trgm
    ON imaging_exams USING gin (name_en gin_trgm_ops);

-- RLS مفعّل بلا سياسات عامة: لا وصول مباشر من أدوار Supabase
-- العامة، والخادم يتحقق من الصلاحية لكل طلب.
ALTER TABLE lab_test_catalog ENABLE ROW LEVEL SECURITY;
ALTER TABLE imaging_exams ENABLE ROW LEVEL SECURITY;
ALTER TABLE lab_test_prices ENABLE ROW LEVEL SECURITY;
ALTER TABLE imaging_prices ENABLE ROW LEVEL SECURITY;
ALTER TABLE exam_questions ENABLE ROW LEVEL SECURITY;
ALTER TABLE exam_answers ENABLE ROW LEVEL SECURITY;
ALTER TABLE request_instructions ENABLE ROW LEVEL SECURITY;
ALTER TABLE kidney_function_results ENABLE ROW LEVEL SECURITY;
