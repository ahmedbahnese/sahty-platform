"""مستندات اعتماد مقدّمي الخدمة (بند 4 — 2026-12-25).

جدول مراجع فقط: نوع المستند ومساره الخاص وحالته وتاريخه، مرتبط
بطلب الاعتماد (ProviderRegistration و/أو ProfessionalRoleRequest).
الملف نفسه في تخزين B2 الخاص القائم تحت
``provider-documents/{provider_id}/{doc_type}/...`` — لا رابط عام
أبدًا، والوصول للمالك/المراجع فقط عبر رابط موقّع قصير خادميًا.

تعذّر إنشاء Supabase bucket خاص من هنا: لا جلسة Supabase متاحة
لهذه الدفعة، والتخزين الخاص القائم فعليًا هو B2 (مفعّل)، لذا
يُستخدم هو — بنفس ضمانات الخصوصية (bucket خاص + signed قصير).

الجدول يُنشأ ذاتيًا (checkfirst) عند أول استخدام بنفس نمط المشروع،
لأن التطبيق لا يشغّل Alembic عند الإقلاع في الإنتاج؛ والهجرة
0013 توثّق نفس المخطط + backfill لقيم published.
"""
from datetime import datetime

from src.models.user import db

# أنواع المستندات الإلزامية لكل مقدّم (طبيب/ممرض/كل جهة):
# ترخيص مزاولة + وجه البطاقة + ظهر البطاقة.
PROVIDER_DOCUMENT_TYPES = ('license', 'id_front', 'id_back')
PROVIDER_DOCUMENT_LABELS_AR = {
    'license': 'ترخيص مزاولة المهنة',
    'id_front': 'بطاقة الرقم القومي — الوجه',
    'id_back': 'بطاقة الرقم القومي — الظهر',
}
# pending بانتظار المراجعة، approved معتمد، rejected مرفوض،
# needs_reupload مطلوب إعادة رفعه (طلب الاعتماد يرجع needs_info).
PROVIDER_DOCUMENT_STATUSES = (
    'pending', 'approved', 'rejected', 'needs_reupload')


class ProviderDocument(db.Model):
    __tablename__ = 'provider_documents'

    id = db.Column(db.Integer, primary_key=True)
    provider_user_id = db.Column(
        db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    provider_type = db.Column(db.String(40), nullable=False)
    provider_registration_id = db.Column(
        db.Integer, db.ForeignKey('provider_registrations.id'), index=True)
    role_request_id = db.Column(
        db.Integer, db.ForeignKey('professional_role_requests.id'),
        index=True)
    doc_type = db.Column(db.String(30), nullable=False)
    # مسار خاص داخل B2 — لا يُعرض للعامة ولا يُبنى منه رابط عام.
    storage_key = db.Column(db.Text, nullable=False)
    content_type = db.Column(db.String(80), nullable=False)
    size_bytes = db.Column(db.Integer, nullable=False)
    sha256 = db.Column(db.String(64))
    original_filename = db.Column(db.String(255))
    status = db.Column(
        db.String(30), nullable=False, default='pending', index=True)
    review_note = db.Column(db.Text)
    reviewed_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    reviewed_at = db.Column(db.DateTime)
    created_at = db.Column(
        db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime, default=datetime.utcnow,
        onupdate=datetime.utcnow, nullable=False)

    __table_args__ = (
        db.UniqueConstraint(
            'provider_user_id', 'provider_type', 'doc_type',
            name='uq_provider_document_user_type_doc'),
    )

    def to_dict(self):
        """للمالك/المراجع فقط — بلا storage_key وبلا أي رابط."""
        return {
            'id': self.id,
            'provider_user_id': self.provider_user_id,
            'provider_type': self.provider_type,
            'provider_registration_id': self.provider_registration_id,
            'role_request_id': self.role_request_id,
            'doc_type': self.doc_type,
            'doc_label_ar': PROVIDER_DOCUMENT_LABELS_AR.get(
                self.doc_type, self.doc_type),
            'content_type': self.content_type,
            'size_bytes': self.size_bytes,
            'status': self.status,
            'review_note': self.review_note,
            'reviewed_at': (self.reviewed_at.isoformat()
                            if self.reviewed_at else None),
            'created_at': (self.created_at.isoformat()
                           if self.created_at else None),
            'updated_at': (self.updated_at.isoformat()
                           if self.updated_at else None),
        }


_ensured_engines = set()


def ensure_provider_document_tables():
    """إنشاء ذاتي آمن (checkfirst) + backfill published مرة لكل محرك."""
    try:
        engine_key = id(db.engine)
    except Exception:
        return
    if engine_key in _ensured_engines:
        return
    try:
        ProviderDocument.__table__.create(db.engine, checkfirst=True)
        _ensured_engines.add(engine_key)
        try:
            from src.services.provider_approval import backfill_published
            backfill_published()
        except Exception:
            db.session.rollback()
    except Exception:
        try:
            db.session.rollback()
        except Exception:
            pass
