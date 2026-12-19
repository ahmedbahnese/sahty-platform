"""رصد تشغيل الذكاء الاصطناعي — بلا أي نصوص مستخدم أو PHI.

ai_model_runs: سطر لكل محاولة استدعاء مزوّد (مهمة/مزوّد/موديل/نجاح أو
فشل/زمن/توكنز إن رجعت من المزوّد/رمز خطأ مصنّف). لا يُحفظ نص الرسالة
ولا رد النموذج ولا نص الاستثناء.

ai_safety_events: نوع الحدث فقط (طوارئ/أزمة/رفض جرعة) مع وقته — لا نص
المستخدم ولا معرّفه.
"""

from datetime import datetime

from src.models.user import db


class AIModelRun(db.Model):
    __tablename__ = "ai_model_runs"

    id = db.Column(db.Integer, primary_key=True)
    task = db.Column(db.String(60), nullable=False, index=True)
    provider = db.Column(db.String(40), nullable=True, index=True)
    model = db.Column(db.String(120), nullable=True, index=True)
    success = db.Column(db.Boolean, nullable=False, default=False)
    latency_ms = db.Column(db.Integer, nullable=True)
    prompt_tokens = db.Column(db.Integer, nullable=True)
    completion_tokens = db.Column(db.Integer, nullable=True)
    total_tokens = db.Column(db.Integer, nullable=True)
    # رمز مصنّف فقط (rate_limit/provider_error/...) — أبداً نص الاستثناء.
    error_code = db.Column(db.String(60), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False,
                           index=True)

    def to_dict(self):
        return {
            "id": self.id,
            "task": self.task,
            "provider": self.provider,
            "model": self.model,
            "success": self.success,
            "latency_ms": self.latency_ms,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "error_code": self.error_code,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class AISafetyEvent(db.Model):
    __tablename__ = "ai_safety_events"

    id = db.Column(db.Integer, primary_key=True)
    # emergency | crisis | dosage_refusal — النوع فقط، بلا أي نص مستخدم.
    event_type = db.Column(db.String(40), nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False,
                           index=True)

    def to_dict(self):
        return {
            "id": self.id,
            "event_type": self.event_type,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
