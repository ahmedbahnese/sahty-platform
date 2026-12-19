-- دفعة 2 — MASTER ORDER صحتي AI
-- توثيق للمخطط: التطبيق ينشئ الجداول ذاتياً عند أول استخدام
-- (CREATE TABLE IF NOT EXISTS بنمط checkfirst في ai_knowledge)،
-- فتنفيذ هذا الملف اختياري وآمن للتكرار.

-- قرار الطبيب على مخرجات مساعد الطبيب (pending/accepted/edited/rejected).
CREATE TABLE IF NOT EXISTS public.ai_review_records (
    id SERIAL PRIMARY KEY,
    doctor_id INTEGER NOT NULL REFERENCES public.doctors(id),
    patient_id INTEGER NOT NULL REFERENCES public.patients(id),
    decision VARCHAR(20) NOT NULL DEFAULT 'pending',
    symptoms TEXT,
    ai_summary TEXT,
    ai_output_json TEXT,
    edited_text TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    decided_at TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_ai_review_records_doctor_id
    ON public.ai_review_records (doctor_id);
CREATE INDEX IF NOT EXISTS ix_ai_review_records_patient_id
    ON public.ai_review_records (patient_id);
CREATE INDEX IF NOT EXISTS ix_ai_review_records_decision
    ON public.ai_review_records (decision);
CREATE INDEX IF NOT EXISTS ix_ai_review_records_created_at
    ON public.ai_review_records (created_at);

-- محادثات محفوظة باختيار صريح من مستخدم مسجل فقط
-- (الافتراضي لا حفظ؛ لا ضيف ولا صحة نفسية).
CREATE TABLE IF NOT EXISTS public.ai_conversations (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES public.users(id),
    title VARCHAR(120),
    kind VARCHAR(20) NOT NULL DEFAULT 'chat',
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    updated_at TIMESTAMP NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_ai_conversations_user_id
    ON public.ai_conversations (user_id);
CREATE INDEX IF NOT EXISTS ix_ai_conversations_updated_at
    ON public.ai_conversations (updated_at);

CREATE TABLE IF NOT EXISTS public.ai_messages (
    id SERIAL PRIMARY KEY,
    conversation_id INTEGER NOT NULL
        REFERENCES public.ai_conversations(id) ON DELETE CASCADE,
    role VARCHAR(20) NOT NULL,
    content TEXT NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_ai_messages_conversation_id
    ON public.ai_messages (conversation_id);

-- مصادر معرفة موثقة: روابط وتراخيص فقط، بلا محتوى منسوخ.
-- RAG الكامل (embeddings/vector) متطلب متبقي لبنية مجانية موثوقة.
CREATE TABLE IF NOT EXISTS public.medical_knowledge_sources (
    id SERIAL PRIMARY KEY,
    name VARCHAR(160) NOT NULL,
    url VARCHAR(500) NOT NULL UNIQUE,
    license TEXT NOT NULL,
    description TEXT,
    reviewed_at DATE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP NOT NULL DEFAULT now()
);

INSERT INTO public.medical_knowledge_sources
    (name, url, license, description, reviewed_at, is_active)
VALUES
    ('MedlinePlus — المكتبة الوطنية الأمريكية للطب (NLM)',
     'https://medlineplus.gov/',
     'أعمال الحكومة الأمريكية غير محمية بحقوق نشر ويمكن إعادة نشرها مع النسب إلى MedlinePlus؛ لكن بعض المحتوى المرخّص من جهات أخرى (مثل الموسوعة الطبية ومعلومات الأدوية) محمي — يُربط إليه ولا يُنسخ.',
     'معلومات صحية مبسطة للمرضى عن الحالات والفحوصات.',
     DATE '2026-12-19', TRUE),
    ('DailyMed — نشرات الأدوية الرسمية (NLM/FDA)',
     'https://dailymed.nlm.nih.gov/dailymed/',
     'بيانات حكومية أمريكية من المكتبة الوطنية للطب؛ يُنسب المصدر بوضوح ولا يُوحى باعتماد NLM أو FDA للمنصة.',
     'نشرات الأدوية كما قُدّمت إلى FDA (SPL): تحذيرات وموانع وتفاعلات.',
     DATE '2026-12-19', TRUE),
    ('منظمة الصحة العالمية WHO — الموارد وصحائف الوقائع',
     'https://www.who.int/resources',
     'محتوى WHO بشروط المنظمة وترخيص كل مادة على حدة (بيانات data.who.int غالباً CC BY 4.0 مع النسب) — يُراجع ترخيص المادة قبل أي نسخ؛ هنا روابط فقط من غير نسخ.',
     'صحائف وقائع وإرشادات صحة عامة من منظمة الصحة العالمية.',
     DATE '2026-12-19', TRUE)
ON CONFLICT (url) DO NOTHING;
