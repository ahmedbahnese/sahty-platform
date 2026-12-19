-- استرجاع طلبات الأدوية: أعمدة حالة الاسترجاع على pharmacy_orders.
-- التطبيق يضيفها ذاتيًا عند أول طلب (self-heal)؛ هذا الملف توثيق/بديل يدوي.
ALTER TABLE pharmacy_orders ADD COLUMN IF NOT EXISTS return_status VARCHAR(30) DEFAULT 'none';
ALTER TABLE pharmacy_orders ADD COLUMN IF NOT EXISTS return_reason TEXT;
ALTER TABLE pharmacy_orders ADD COLUMN IF NOT EXISTS return_requested_at TIMESTAMP;
ALTER TABLE pharmacy_orders ADD COLUMN IF NOT EXISTS return_decision_note TEXT;
ALTER TABLE pharmacy_orders ADD COLUMN IF NOT EXISTS return_decided_at TIMESTAMP;
ALTER TABLE pharmacy_orders ADD COLUMN IF NOT EXISTS return_completed_at TIMESTAMP;
