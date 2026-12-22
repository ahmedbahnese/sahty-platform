"""منسّق مزوّدي الذكاء الاصطناعي ورصد تشغيلهم.

المصدر الوحيد لتعريف المزوّدين والموديلات (PROVIDERS) وسجلّ الموديلات
(MODEL_REGISTRY) وتسجيل كل عملية تشغيل في ai_model_runs وأحداث السلامة
في ai_safety_events. التسجيل best-effort دائماً: أي فشل فيه لا يُسقط
طلب المستخدم أبداً، ولا يُحفظ أي نص مستخدم أو رد نموذج أو PHI.

الزمن والتكلفة ونسبة الخطأ في السجلّ «غير مقاس» ما لم تُقَس فعلياً من
سطور ai_model_runs (التكلفة لا تُقاس أصلاً — المزوّدون مجانيون ولا
نخترع سعراً).
"""

import os
from datetime import datetime

UNMEASURED = 'غير مقاس'

# ──────────────────────────────────────────────
# مزوّدو الذكاء الاصطناعي (مجانيون، متوافقون مع OpenAI)
# ──────────────────────────────────────────────
# Gemini أساسي (شات + صور + أعراض) وGroq احتياطي + صوت (Whisper).
# OpenAI يبقى خياراً للتوافق مع الإعداد القديم.
# اختيار المزوّد من متغيرات البيئة:
#   AI_PRIMARY_PROVIDER  (الافتراضي: gemini)
#   AI_FALLBACK_PROVIDER (الافتراضي: groq)
# المفاتيح: GEMINI_API_KEY / GROQ_API_KEY / OPENAI_API_KEY.
# المزوّد الذي ليس له مفتاح يُتخطَّى بصمت.
PROVIDERS = {
    'gemini': {
        'base_url': 'https://generativelanguage.googleapis.com/v1beta/openai/',
        'key_env': 'GEMINI_API_KEY',
        # gemini-2.0-flash shut down 2026-06-01; Google's named replacement on
        # the Gemini Developer API is gemini-3.6-flash (free tier available).
        'chat_model': 'gemini-3.6-flash',
        'vision_model': 'gemini-3.6-flash',
        'voice_model': None,  # واجهة OpenAI المتوافقة من Gemini لا تدعم تحويل الصوت إلى نص
    },
    'groq': {
        'base_url': 'https://api.groq.com/openai/v1',
        'key_env': 'GROQ_API_KEY',
        # Groq shut down llama-3.3-70b-versatile on 2026-08-16 (every call 404s).
        # Replacement is Groq's own recommendation: openai/gpt-oss-120b (production,
        # free tier 30 RPM / 1,000 RPD). The old vision model llama-4-scout was
        # shut down 2026-07-17 too. qwen/qwen3.6-27b was shut down for the
        # free/developer tiers on 2026-09-14; qwen/qwen3.8-27b is Groq's
        # current (preview) vision model on the free plan — Gemini stays the
        # primary vision model, Groq vision is fallback only.
        'chat_model': 'openai/gpt-oss-120b',
        'vision_model': 'qwen/qwen3.8-27b',
        # whisper-large-v3 is more accurate than -turbo for Arabic dialect
        # at the same free-plan audio limits.
        'voice_model': 'whisper-large-v3',
    },
    'openai': {
        'base_url': None,  # يُؤخذ من OPENAI_API_BASE أو الافتراضي لدى OpenAI
        'key_env': 'OPENAI_API_KEY',
        'chat_model': 'gpt-4o',
        'vision_model': 'gpt-4o',
        'voice_model': 'whisper-1',
    },
}

_MODEL_KEY = {'chat': 'chat_model', 'vision': 'vision_model', 'voice': 'voice_model'}

# قدرات كل نوع ومهامه الفعلية في الخدمة (لا مهام مخترعة).
_CAPABILITIES = {
    'chat': ['text_chat'],
    'vision': ['text_chat', 'image_understanding'],
    'voice': ['audio_transcription'],
}
_TASKS = {
    'chat': ['chat', 'mental_chat', 'symptom_check', 'drug_interaction',
             'medication_adherence', 'family_health', 'health_report',
             'health_tips', 'doctor_assistant'],
    'vision': ['image_analysis', 'document_analysis', 'record_extraction',
               'symptom_check_image'],
    'voice': ['transcription'],
}


def _provider_role(name):
    primary = os.getenv('AI_PRIMARY_PROVIDER', 'gemini').strip().lower()
    fallback = os.getenv('AI_FALLBACK_PROVIDER', 'groq').strip().lower()
    if name == primary:
        return 'primary'
    if name == fallback:
        return 'fallback'
    return 'configured_only'


def _registry_entries():
    entries = []
    for provider, cfg in PROVIDERS.items():
        available = bool(os.getenv(cfg['key_env']))
        for kind, model_key in _MODEL_KEY.items():
            model = cfg.get(model_key)
            if not model:
                continue
            entries.append({
                'provider': provider,
                'model': model,
                'kind': kind,
                'capabilities': list(_CAPABILITIES[kind]),
                'tasks': list(_TASKS[kind]),
                'role': _provider_role(provider),
                'status': 'available' if available else 'unavailable_no_key',
                'available': available,
                'key_env': cfg['key_env'],
                # لا أرقام مخترعة: تُستبدل بالمقاس فعلياً فقط.
                'latency_ms': UNMEASURED,
                'cost': UNMEASURED,
                'error_rate': UNMEASURED,
                'runs_measured': 0,
            })
    return entries


# سجلّ ثابت الشكل؛ التوفر يُقرأ من البيئة وقت بناء السجلّ، والأرقام
# المقاسة تأتي من model_registry() عند وجود سطور تشغيل فعلية.
MODEL_REGISTRY = _registry_entries()


def _measured_stats():
    """{(provider, model): {runs, avg_latency_ms, error_rate}} من ai_model_runs."""
    from sqlalchemy import case, func

    from src.models.ai_ops import AIModelRun
    from src.models.user import db

    rows = (
        db.session.query(
            AIModelRun.provider,
            AIModelRun.model,
            func.count(AIModelRun.id),
            func.avg(AIModelRun.latency_ms),
            func.sum(case((AIModelRun.success.is_(False), 1), else_=0)),
        )
        .group_by(AIModelRun.provider, AIModelRun.model)
        .all()
    )
    stats = {}
    for provider, model, runs, avg_latency, failures in rows:
        if not provider or not model or not runs:
            continue
        stats[(provider, model)] = {
            'runs': int(runs),
            'avg_latency_ms': (round(float(avg_latency), 1)
                               if avg_latency is not None else UNMEASURED),
            'error_rate': round((failures or 0) / runs, 4),
        }
    return stats


def model_registry():
    """السجلّ الحالي: توفر بمفتاح البيئة + أرقام مقاسة فقط إن وُجدت.

    التكلفة تبقى «غير مقاس» دائماً (مزودون مجانيون، لا سعر مخترع).
    خارج سياق التطبيق أو عند غياب الجدول يرجع السجلّ بلا أرقام مقاسة.
    """
    entries = _registry_entries()
    try:
        stats = _measured_stats()
    except Exception:
        try:
            from src.models.user import db
            db.session.rollback()
        except Exception:
            pass
        return entries
    for entry in entries:
        measured = stats.get((entry['provider'], entry['model']))
        if measured:
            entry['latency_ms'] = measured['avg_latency_ms']
            entry['error_rate'] = measured['error_rate']
            entry['runs_measured'] = measured['runs']
    return entries


# ──────────────────────────────────────────────
# تسجيل التشغيل وأحداث السلامة (best-effort)
# ──────────────────────────────────────────────
_ensured_engines = set()


def ensure_ai_ops_tables():
    """إنشاء ذاتي آمن بنفس نمط المشروع (checkfirst) — الجدولان فقط.

    قاعدة الإنتاج قد لا تكون طبّقت أي migration (التطبيق لا يشغّل
    Alembic عند الإقلاع)، فأول تسجيل ينشئ الجدولين إن غابا.
    """
    from src.models.ai_ops import AIModelRun, AISafetyEvent
    from src.models.user import db

    engine_key = id(db.engine)
    if engine_key in _ensured_engines:
        return
    AIModelRun.__table__.create(db.engine, checkfirst=True)
    AISafetyEvent.__table__.create(db.engine, checkfirst=True)
    _ensured_engines.add(engine_key)


def _insert_row(table, values):
    """إدخال عبر اتصال مستقل حتى لا نلتزم (commit) بمعاملة الطلب الجارية."""
    from src.models.user import db

    try:
        ensure_ai_ops_tables()
        with db.engine.begin() as conn:
            conn.execute(table.insert().values(**values))
    except Exception:
        # مرة واحدة بعد إنشاء الجداول قسراً (محرك جديد/جدول محذوف)،
        # ثم صمت تام — التسجيل لا يُسقط الطلب أبداً.
        try:
            _ensured_engines.discard(id(db.engine))
            ensure_ai_ops_tables()
            with db.engine.begin() as conn:
                conn.execute(table.insert().values(**values))
        except Exception:
            pass


def record_model_run(task, provider, model, success, latency_ms=None,
                     prompt_tokens=None, completion_tokens=None,
                     total_tokens=None, error_code=None):
    """سطر تشغيل واحد بلا أي نص PHI. best-effort — لا يرفع أبداً."""
    try:
        from src.models.ai_ops import AIModelRun

        _insert_row(AIModelRun.__table__, {
            'task': str(task or 'unknown')[:60],
            'provider': (str(provider)[:40] if provider else None),
            'model': (str(model)[:120] if model else None),
            'success': bool(success),
            'latency_ms': (int(latency_ms) if latency_ms is not None else None),
            'prompt_tokens': prompt_tokens,
            'completion_tokens': completion_tokens,
            'total_tokens': total_tokens,
            'error_code': (str(error_code)[:60] if error_code else None),
            'created_at': datetime.utcnow(),
        })
    except Exception:
        pass


SAFETY_EVENT_TYPES = ('emergency', 'crisis', 'dosage_refusal', 'allergy_guard')


def record_safety_event(event_type):
    """حدث سلامة بالنوع فقط — لا نص مستخدم ولا معرّف. best-effort."""
    if event_type not in SAFETY_EVENT_TYPES:
        return
    try:
        from src.models.ai_ops import AISafetyEvent

        _insert_row(AISafetyEvent.__table__, {
            'event_type': event_type,
            'created_at': datetime.utcnow(),
        })
    except Exception:
        pass


def usage_tokens(response):
    """(prompt, completion, total) من رد المزوّد إن رجعت، وإلا None."""
    usage = getattr(response, 'usage', None)
    if usage is None:
        return None, None, None

    def _int(value):
        try:
            return int(value) if value is not None else None
        except (TypeError, ValueError):
            return None

    return (
        _int(getattr(usage, 'prompt_tokens', None)),
        _int(getattr(usage, 'completion_tokens', None)),
        _int(getattr(usage, 'total_tokens', None)),
    )
