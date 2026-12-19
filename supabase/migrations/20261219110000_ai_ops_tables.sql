-- رصد تشغيل الذكاء الاصطناعي (دفعة 1 — MASTER ORDER صحتي AI)
-- توثيق للمخطط: التطبيق ينشئ الجدولين ذاتياً عند أول تسجيل
-- (CREATE TABLE IF NOT EXISTS بنمط checkfirst في ai_orchestrator)،
-- فتنفيذ هذا الملف اختياري وآمن للتكرار.
-- لا نصوص مستخدم ولا PHI في أي من الجدولين.

CREATE TABLE IF NOT EXISTS public.ai_model_runs (
    id SERIAL PRIMARY KEY,
    task VARCHAR(60) NOT NULL,
    provider VARCHAR(40),
    model VARCHAR(120),
    success BOOLEAN NOT NULL DEFAULT FALSE,
    latency_ms INTEGER,
    prompt_tokens INTEGER,
    completion_tokens INTEGER,
    total_tokens INTEGER,
    error_code VARCHAR(60),
    created_at TIMESTAMP NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_ai_model_runs_task ON public.ai_model_runs (task);
CREATE INDEX IF NOT EXISTS ix_ai_model_runs_provider ON public.ai_model_runs (provider);
CREATE INDEX IF NOT EXISTS ix_ai_model_runs_model ON public.ai_model_runs (model);
CREATE INDEX IF NOT EXISTS ix_ai_model_runs_created_at ON public.ai_model_runs (created_at);

-- نوع الحدث فقط (emergency | crisis | dosage_refusal) — بلا نص مستخدم.
CREATE TABLE IF NOT EXISTS public.ai_safety_events (
    id SERIAL PRIMARY KEY,
    event_type VARCHAR(40) NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_ai_safety_events_event_type ON public.ai_safety_events (event_type);
CREATE INDEX IF NOT EXISTS ix_ai_safety_events_created_at ON public.ai_safety_events (created_at);
