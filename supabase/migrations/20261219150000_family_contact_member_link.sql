-- ربط جهة طوارئ العائلة بفرد صحة الأسرة.
-- التطبيق يضيف العمود ذاتيًا عند أول طلب (self-heal)؛ هذا الملف توثيق/بديل يدوي.
ALTER TABLE family_contacts ADD COLUMN IF NOT EXISTS family_member_id INTEGER REFERENCES family_members(id);
