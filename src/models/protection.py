"""جداول الحماية: حذف حساب بمهلة، مستندات طبية B2، تدقيق، نسخ.

تُنشأ ذاتيًا عند أول استخدام (التطبيق لا يشغّل alembic عند الإقلاع).
لا محتوى ملفات هنا — metadata وروابط مفاتيح عشوائية فقط.
"""
import uuid
from datetime import datetime

from src.models.user import db


class AccountDeletionRequest(db.Model):
    __tablename__ = 'account_deletion_requests'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'),
                        nullable=False, unique=True, index=True)
    # pending | purging | purged | restored
    status = db.Column(db.String(20), nullable=False, default='pending')
    requested_at = db.Column(db.DateTime, default=datetime.utcnow)
    purge_after = db.Column(db.DateTime, nullable=False)
    restored_at = db.Column(db.DateTime)
    purged_at = db.Column(db.DateTime)
    deletion_attempts = db.Column(db.Integer, default=0)
    last_error = db.Column(db.Text)
    last_attempt_at = db.Column(db.DateTime)
    purging_step = db.Column(db.String(80))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow,
                           onupdate=datetime.utcnow)

    def to_dict(self):
        return {
            'status': self.status,
            'requested_at': self.requested_at.isoformat() + 'Z'
            if self.requested_at else None,
            'purge_after': self.purge_after.isoformat() + 'Z'
            if self.purge_after else None,
            'deletion_attempts': self.deletion_attempts or 0,
            'purging_step': self.purging_step,
        }


class MedicalDocument(db.Model):
    __tablename__ = 'medical_documents'

    id = db.Column(db.String(36), primary_key=True,
                   default=lambda: str(uuid.uuid4()))
    patient_id = db.Column(db.Integer, db.ForeignKey('patients.id'),
                           nullable=False, index=True)
    owner_user_id = db.Column(db.Integer, db.ForeignKey('users.id'),
                              index=True)
    uploader_user_id = db.Column(db.Integer, db.ForeignKey('users.id'),
                                 nullable=False, index=True)
    provider_user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    doctor_user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    # lab | radiology | prescription | pharmacy_receipt
    category = db.Column(db.String(30), nullable=False, index=True)
    # lab | radiology | pharmacy | appointment | visit | none
    order_type = db.Column(db.String(30), default='none')
    order_id = db.Column(db.Integer, index=True)
    order_number = db.Column(db.String(80))
    facility_name = db.Column(db.String(200))
    storage_key = db.Column(db.String(500))       # B2 خاص، اسم عشوائي
    thumbnail_key = db.Column(db.String(500))
    ocr_key = db.Column(db.String(500))
    content_type = db.Column(db.String(100))
    size_bytes = db.Column(db.Integer)
    sha256 = db.Column(db.String(64))
    original_sha256 = db.Column(db.String(64))
    # pending | in_progress | completed | rejected | cancelled
    status = db.Column(db.String(20), nullable=False, default='pending',
                       index=True)
    status_reason = db.Column(db.Text)
    processing_status = db.Column(db.String(40), default='pending')
    processing_error = db.Column(db.Text)
    processing_attempts = db.Column(db.Integer, default=0)
    completed_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow,
                           onupdate=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'patient_id': self.patient_id,
            'category': self.category,
            'order_type': self.order_type,
            'order_id': self.order_id,
            'order_number': self.order_number,
            'facility_name': self.facility_name,
            'content_type': self.content_type,
            'size_bytes': self.size_bytes,
            'sha256': self.sha256,
            'status': self.status,
            'status_reason': self.status_reason,
            'processing_status': self.processing_status,
            'has_thumbnail': bool(self.thumbnail_key),
            'completed_at': self.completed_at.isoformat() + 'Z'
            if self.completed_at else None,
            'created_at': self.created_at.isoformat() + 'Z'
            if self.created_at else None,
            'updated_at': self.updated_at.isoformat() + 'Z'
            if self.updated_at else None,
        }


class DocumentAuditLog(db.Model):
    """تدقيق دائم: لا تحديث ولا حذف عبر التطبيق."""
    __tablename__ = 'document_audit_logs'

    id = db.Column(db.Integer, primary_key=True)
    document_id = db.Column(db.String(36), index=True)
    user_id = db.Column(db.Integer, index=True)
    # upload | open | preview | download | status | denied
    action = db.Column(db.String(30), nullable=False)
    result = db.Column(db.String(20), nullable=False)  # success/denied/failed
    created_at = db.Column(db.DateTime, default=datetime.utcnow,
                           nullable=False)


class BackupRun(db.Model):
    __tablename__ = 'backup_runs'

    id = db.Column(db.Integer, primary_key=True)
    # running | verified | failed
    status = db.Column(db.String(20), nullable=False, default='running')
    object_key = db.Column(db.String(500))  # عشوائي بلا هوية
    size_bytes = db.Column(db.Integer)
    sha256 = db.Column(db.String(64))
    verified = db.Column(db.Boolean, default=False)
    retained_count = db.Column(db.Integer)
    error = db.Column(db.Text)
    started_at = db.Column(db.DateTime, default=datetime.utcnow)
    finished_at = db.Column(db.DateTime)


class DbSizeSnapshot(db.Model):
    __tablename__ = 'db_size_snapshots'

    id = db.Column(db.Integer, primary_key=True)
    size_bytes = db.Column(db.BigInteger, nullable=False)
    limit_bytes = db.Column(db.BigInteger, nullable=False)
    used_ratio = db.Column(db.Float, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow,
                           nullable=False)


_ready = False


def ensure_protection_tables():
    global _ready
    if _ready:
        return
    for model in (AccountDeletionRequest, MedicalDocument,
                  DocumentAuditLog, BackupRun, DbSizeSnapshot):
        model.__table__.create(db.engine, checkfirst=True)
    _ready = True
