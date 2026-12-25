"""رصد تشغيل الذكاء الاصطناعي — بلا أي نصوص مستخدم أو PHI.

ai_model_runs: سطر لكل محاولة استدعاء مزوّد (مهمة/مزوّد/موديل/نجاح أو
فشل/زمن/توكنز إن رجعت من المزوّد/رمز خطأ مصنّف). لا يُحفظ نص الرسالة
ولا رد النموذج ولا نص الاستثناء.

ai_safety_events: نوع الحدث فقط (طوارئ/أزمة/رفض جرعة) مع وقته — لا نص
المستخدم ولا معرّفه.

دفعة 2 تضيف:
- ai_review_records: مخرجات مساعد الطبيب وقرار الطبيب عليها
  (قبول/تعديل/رفض) — سجل سريري يملكه الطبيب المعالج وحده.
- ai_conversations / ai_messages: محادثات محفوظة باختيار صريح من
  المستخدم المسجل فقط (الافتراضي: لا حفظ؛ لا ضيف). مرحلة 3
  (2026-12-25، طلب أحمد الصريح): الصحة النفسية تُحفظ فقط بموافقة
  صريحة إضافية (save_consent) — تغيير سلوك عن «لا تُحفظ أبداً»،
  والنص فقط بلا أي تسجيل صوتي خام.
- medical_knowledge_sources: روابط مصادر موثقة وتراخيصها فقط، بلا
  أي محتوى منسوخ. RAG الكامل (embeddings/vector search) غير منفذ —
  متطلب متبقي لبنية مجانية موثوقة، ولا يُدَّعى غير ذلك.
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


class AIReviewRecord(db.Model):
    """قرار الطبيب على مخرجات مساعد الطبيب لمريض له معه موعد غير ملغي.

    يُنشأ بحالة pending عند توليد الملخص/التفريقي، ثم يحدّثه الطبيب
    وحده إلى accepted/edited/rejected. القرار النهائي للطبيب دائماً؛
    هذا السجل توثيق للمراجعة لا بديل عن حكم الطبيب.
    """

    __tablename__ = "ai_review_records"

    id = db.Column(db.Integer, primary_key=True)
    doctor_id = db.Column(db.Integer, db.ForeignKey("doctors.id"),
                          nullable=False, index=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id"),
                           nullable=False, index=True)
    # pending | accepted | edited | rejected
    decision = db.Column(db.String(20), nullable=False, default="pending",
                         index=True)
    # الأعراض كما أدخلها الطبيب (اختياري) ومخرجات النموذج كما عُرضت.
    symptoms = db.Column(db.Text, nullable=True)
    ai_summary = db.Column(db.Text, nullable=True)
    # JSON نصي: differential/red_flags/missing_info كما عُرضت على الطبيب.
    ai_output_json = db.Column(db.Text, nullable=True)
    # نص الطبيب بعد التعديل (عند decision=edited فقط).
    edited_text = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow,
                           nullable=False, index=True)
    decided_at = db.Column(db.DateTime, nullable=True)

    def to_dict(self, include_output=False):
        import json as _json

        data = {
            "id": self.id,
            "doctor_id": self.doctor_id,
            "patient_id": self.patient_id,
            "decision": self.decision,
            "symptoms": self.symptoms,
            "ai_summary": self.ai_summary,
            "edited_text": self.edited_text,
            "created_at": (self.created_at.isoformat()
                           if self.created_at else None),
            "decided_at": (self.decided_at.isoformat()
                           if self.decided_at else None),
        }
        if include_output:
            try:
                data["ai_output"] = (_json.loads(self.ai_output_json)
                                     if self.ai_output_json else None)
            except (ValueError, TypeError):
                data["ai_output"] = None
        return data


class AIConversation(db.Model):
    """محادثة مساعد محفوظة باختيار صريح من مستخدم مسجل.

    الافتراضي عدم الحفظ ولا حفظ لضيف. kind=mental لا تُنشأ إلا
    بموافقة صريحة إضافية في الطلب نفسه (مرحلة 3). المالك وحده
    يرى محادثاته ويستكملها ويحذفها — الملكية تُفحص خادمياً في
    كل استعلام.
    """

    __tablename__ = "ai_conversations"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"),
                        nullable=False, index=True)
    title = db.Column(db.String(120), nullable=True)
    # chat (المساعد الذكي) | mental (الدعم النفسي بموافقة صريحة).
    kind = db.Column(db.String(20), nullable=False, default="chat",
                     index=True)
    # وقت الموافقة الصريحة على الحفظ (إثبات اختيار المستخدم).
    consent_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow,
                           nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow,
                           onupdate=datetime.utcnow, nullable=False,
                           index=True)

    messages = db.relationship(
        "AIMessage", backref="conversation",
        cascade="all, delete-orphan",
        order_by="AIMessage.id",
    )

    def to_dict(self, message_count=None):
        return {
            "id": self.id,
            "title": self.title,
            "kind": self.kind,
            "message_count": message_count,
            "consent_at": (self.consent_at.isoformat()
                           if self.consent_at else None),
            "created_at": (self.created_at.isoformat()
                           if self.created_at else None),
            "updated_at": (self.updated_at.isoformat()
                           if self.updated_at else None),
        }


class AIMessage(db.Model):
    __tablename__ = "ai_messages"

    id = db.Column(db.Integer, primary_key=True)
    conversation_id = db.Column(
        db.Integer, db.ForeignKey("ai_conversations.id", ondelete="CASCADE"),
        nullable=False, index=True)
    # user | assistant فقط.
    role = db.Column(db.String(20), nullable=False)
    content = db.Column(db.Text, nullable=False)
    # text | voice — مصدر الرسالة؛ الصوت يُحفظ نصاً مفرّغاً فقط،
    # لا يُحفظ أي تسجيل صوتي خام في هذا الجدول أبداً.
    source = db.Column(db.String(10), nullable=False, default="text")
    created_at = db.Column(db.DateTime, default=datetime.utcnow,
                           nullable=False)

    def to_dict(self):
        return {
            "id": self.id,
            "role": self.role,
            "content": self.content,
            "source": self.source or "text",
            "created_at": (self.created_at.isoformat()
                           if self.created_at else None),
        }


class MedicalKnowledgeSource(db.Model):
    """مصدر معرفة طبي موثق الرابط والترخيص — روابط فقط، بلا محتوى منسوخ.

    RAG الكامل (embeddings/vector search) غير منفذ بعد: متطلب متبقي
    لبنية مجانية موثوقة (استضافة متجهات + نموذج تضمين مجاني ثابت).
    هذا الجدول سجل مصادر للعرض والاستشهاد، لا قاعدة استرجاع.
    """

    __tablename__ = "medical_knowledge_sources"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(160), nullable=False)
    url = db.Column(db.String(500), nullable=False, unique=True)
    license = db.Column(db.Text, nullable=False)
    description = db.Column(db.Text, nullable=True)
    reviewed_at = db.Column(db.Date, nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow,
                           nullable=False)

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "url": self.url,
            "license": self.license,
            "description": self.description,
            "reviewed_at": (self.reviewed_at.isoformat()
                            if self.reviewed_at else None),
        }
