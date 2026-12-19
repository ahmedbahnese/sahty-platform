from datetime import datetime, timedelta

from src.models.user import db


class Consultation(db.Model):
    __tablename__ = "consultations"

    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    doctor_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    status = db.Column(db.String(30), nullable=False, default="requested", index=True)
    scheduled_at = db.Column(db.DateTime)
    meeting_provider = db.Column(db.String(40), nullable=False, default="jitsi")
    meeting_room = db.Column(db.String(180), nullable=False, unique=True)
    meeting_url = db.Column(db.String(500), nullable=False)
    diagnosis = db.Column(db.Text)
    treatment_plan = db.Column(db.Text)
    prescription_data = db.Column(db.JSON)
    referral_type = db.Column(db.String(40))
    referral_note = db.Column(db.Text)
    emergency_requested = db.Column(db.Boolean, nullable=False, default=False)
    # مرحلة 3 (الطبيب): مدة الجلسة والخدمة المختارة (سعر/مدة من الطبيب)
    duration_minutes = db.Column(db.Integer)
    provider_service_id = db.Column(db.Integer)
    # حذف من قائمة طرف واحد فقط؛ سجل الطرف الآخر والتدقيق يبقيان.
    deleted_by_patient_at = db.Column(db.DateTime)
    deleted_by_doctor_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    messages = db.relationship("ConsultationMessage", backref="consultation", lazy=True, cascade="all, delete-orphan")
    attachments = db.relationship("ConsultationAttachment", backref="consultation", lazy=True, cascade="all, delete-orphan")

    # قواعد جلسة الفيديو (مرحلة 3): لا رابط إلا لاستشارة مقبولة
    # وفي وقتها — يفتح قبل الموعد بـ15 دقيقة ويغلق بعد المدة
    # +30 دقيقة سماح لانقطاع الاتصال وإعادة الدخول بنفس الرابط.
    JOIN_EARLY_MINUTES = 15
    JOIN_GRACE_MINUTES = 30

    def session_window(self):
        if not self.scheduled_at:
            return None, None
        start = self.scheduled_at
        if start.tzinfo is not None:
            start = start.replace(tzinfo=None)
        duration = self.duration_minutes or 60
        opens = start - timedelta(minutes=self.JOIN_EARLY_MINUTES)
        closes = start + timedelta(
            minutes=duration + self.JOIN_GRACE_MINUTES)
        return opens, closes

    def join_state(self, now=None):
        """(متاح الآن؟، سبب المنع) — المصادقة والملكية في المسار."""
        if self.status != "accepted":
            return False, "not_accepted"
        opens, closes = self.session_window()
        if opens is None:
            return False, "no_schedule"
        now = now or datetime.utcnow()
        if now < opens:
            return False, "too_early"
        if now > closes:
            return False, "ended"
        return True, None

    def to_dict(self, include_private=True):
        join_available, join_reason = self.join_state()
        opens, closes = self.session_window()
        data = {
            "id": self.id,
            "patient_id": self.patient_id,
            "doctor_id": self.doctor_id,
            "status": self.status,
            "scheduled_at": self.scheduled_at.isoformat() if self.scheduled_at else None,
            "meeting_provider": self.meeting_provider,
            # الرابط الآمن لا يظهر إلا في وقت جلسة مقبولة؛
            # الدخول الفعلي عبر POST /join الذي يعيد التحقق خادميًا.
            "meeting_room": self.meeting_room if join_available else None,
            "meeting_url": self.meeting_url if join_available else None,
            "join_available": join_available,
            "join_reason": join_reason,
            "join_opens_at": opens.isoformat() if opens else None,
            "join_closes_at": closes.isoformat() if closes else None,
            "duration_minutes": self.duration_minutes,
            "provider_service_id": self.provider_service_id,
            "diagnosis": self.diagnosis,
            "treatment_plan": self.treatment_plan,
            "referral_type": self.referral_type,
            "referral_note": self.referral_note,
            "emergency_requested": self.emergency_requested,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            "attachments": [item.to_dict() for item in self.attachments],
        }
        if include_private:
            data["prescription_data"] = self.prescription_data or {}
            data["messages"] = [item.to_dict() for item in sorted(self.messages, key=lambda row: row.created_at)]
        return data


class ConsultationMessage(db.Model):
    __tablename__ = "consultation_messages"

    id = db.Column(db.Integer, primary_key=True)
    consultation_id = db.Column(db.Integer, db.ForeignKey("consultations.id", ondelete="CASCADE"), nullable=False, index=True)
    sender_user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    body = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    def to_dict(self):
        return {
            "id": self.id,
            "consultation_id": self.consultation_id,
            "sender_user_id": self.sender_user_id,
            "body": self.body,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class ConsultationAttachment(db.Model):
    __tablename__ = "consultation_attachments"

    id = db.Column(db.Integer, primary_key=True)
    consultation_id = db.Column(db.Integer, db.ForeignKey("consultations.id", ondelete="CASCADE"), nullable=False, index=True)
    uploaded_by_user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    file_path = db.Column(db.String(500), nullable=False)
    file_name = db.Column(db.String(255), nullable=False)
    mime_type = db.Column(db.String(120))
    file_size = db.Column(db.Integer)
    kind = db.Column(db.String(40), nullable=False, default="medical_report")
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    def to_dict(self):
        return {
            "id": self.id,
            "consultation_id": self.consultation_id,
            "uploaded_by_user_id": self.uploaded_by_user_id,
            "file_path": self.file_path,
            "file_name": self.file_name,
            "mime_type": self.mime_type,
            "file_size": self.file_size,
            "kind": self.kind,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
