"""تذكيرات الأدوية المجدولة (مرحلة تذكير الأدوية).

جدولان إضافيان فقط فوق القائم:
- medication_reminder_settings: إعدادات المستخدم (المنطقة الزمنية،
  هل يصله تنبيه المتابعة بعد 30 دقيقة حتى لو أكّد التناول).
- medication_reminder_events: صف لكل تنبيه (قبل 30 / عند الموعد /
  بعد 30) بمعرّف فريد دواء+موعد جرعة UTC+نوع تنبيه، وقيد unique
  يمنع التكرار عند إعادة أو تأخر pg_cron. الحذف المتسلسل من الدواء
  والمستخدم حتى لا يمنع حذف الحساب/الدواء أبدًا.

التطبيق ينشئ الجدولين ذاتيًا (checkfirst) لأن alembic لا يعمل عند
الإقلاع في الإنتاج؛ وتوجد migration 0014 للتوثيق/التراجع.
"""
from datetime import datetime

from src.models.user import db

_ensured = False


class MedicationReminderSettings(db.Model):
    __tablename__ = 'medication_reminder_settings'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'),
        nullable=False, unique=True)
    timezone = db.Column(db.String(64), nullable=False,
                         default='Africa/Cairo')
    # افتراضيًا لا تنبيه متابعة (+30) بعد تأكيد التناول؛ المستخدم
    # يستطيع تفعيله من إعدادات التذكير.
    followup_after_taken = db.Column(db.Boolean, nullable=False,
                                     default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow,
                           nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow,
                           onupdate=datetime.utcnow, nullable=False)

    def to_dict(self):
        return {
            'timezone': self.timezone or 'Africa/Cairo',
            'followup_after_taken': bool(self.followup_after_taken),
        }


class MedicationReminderEvent(db.Model):
    __tablename__ = 'medication_reminder_events'
    __table_args__ = (
        db.UniqueConstraint(
            'medication_id', 'dose_at_utc', 'alert_type',
            name='uq_med_reminder_dose_alert'),
        db.Index('ix_med_reminder_due', 'status', 'notify_at_utc'),
        db.Index('ix_med_reminder_med_status', 'medication_id', 'status'),
    )

    id = db.Column(db.Integer, primary_key=True)
    medication_id = db.Column(
        db.Integer, db.ForeignKey('medications.id', ondelete='CASCADE'),
        nullable=False)
    patient_id = db.Column(
        db.Integer, db.ForeignKey('patients.id', ondelete='CASCADE'),
        nullable=False)
    user_id = db.Column(
        db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'),
        nullable=False)
    # موعد الجرعة نفسه وموعد هذا التنبيه، كلاهما UTC (naive مثل بقية
    # جداول المشروع) محسوبان من المنطقة الزمنية للمستخدم مع DST.
    dose_at_utc = db.Column(db.DateTime, nullable=False)
    notify_at_utc = db.Column(db.DateTime, nullable=False)
    alert_type = db.Column(db.String(20), nullable=False)
    timezone = db.Column(db.String(64), nullable=False)
    # pending/sending/sent/failed/cancelled/skipped/expired
    status = db.Column(db.String(20), nullable=False, default='pending')
    dedupe_key = db.Column(db.String(120), nullable=False, unique=True)
    attempts = db.Column(db.Integer, nullable=False, default=0)
    last_error = db.Column(db.String(200))
    sent_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow,
                           nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow,
                           onupdate=datetime.utcnow, nullable=False)

    def to_dict(self):
        return {
            'id': self.id,
            'medication_id': self.medication_id,
            'dose_at_utc': self.dose_at_utc.isoformat() + 'Z',
            'notify_at_utc': self.notify_at_utc.isoformat() + 'Z',
            'alert_type': self.alert_type,
            'timezone': self.timezone,
            'status': self.status,
            'dedupe_key': self.dedupe_key,
        }


def ensure_medication_reminder_tables(force=False):
    """إنشاء ذاتي مرة واحدة لكل عملية (نفس نمط بقية الجداول الجديدة)."""
    global _ensured
    if _ensured and not force:
        return
    try:
        MedicationReminderSettings.__table__.create(
            bind=db.engine, checkfirst=True)
        MedicationReminderEvent.__table__.create(
            bind=db.engine, checkfirst=True)
        _ensured = True
    except Exception:
        db.session.rollback()
