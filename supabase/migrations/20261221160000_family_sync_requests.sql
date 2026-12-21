-- مزامنة ملف فرد الأسرة مع حساب المريض بموافقة صاحب الحساب.
-- توثيقي: التطبيق ينشئ الجدولين ذاتيًا عند أول طلب (checkfirst).
CREATE TABLE IF NOT EXISTS family_sync_requests (
    id SERIAL PRIMARY KEY,
    member_id INTEGER NOT NULL REFERENCES family_members(id),
    owner_user_id INTEGER NOT NULL REFERENCES users(id),
    target_user_id INTEGER NOT NULL REFERENCES users(id),
    target_patient_id INTEGER NOT NULL REFERENCES patients(id),
    direction VARCHAR(20) DEFAULT 'both',
    status VARCHAR(20) DEFAULT 'pending',
    qr_token_hash VARCHAR(64),
    qr_expires_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    decided_at TIMESTAMP,
    last_synced_at TIMESTAMP,
    last_result TEXT
);
CREATE INDEX IF NOT EXISTS ix_family_sync_requests_member_id
    ON family_sync_requests (member_id);
CREATE INDEX IF NOT EXISTS ix_family_sync_requests_target_user_id
    ON family_sync_requests (target_user_id);

CREATE TABLE IF NOT EXISTS family_sync_events (
    id SERIAL PRIMARY KEY,
    request_id INTEGER NOT NULL REFERENCES family_sync_requests(id),
    actor_user_id INTEGER,
    action VARCHAR(40) NOT NULL,
    detail TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_family_sync_events_request_id
    ON family_sync_events (request_id);
