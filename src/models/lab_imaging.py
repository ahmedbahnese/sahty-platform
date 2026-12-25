"""قاموس التحاليل والأشعة وأسعار الجهات وأسئلة ما قبل الفحص.

ملحوظة بنية: جدول ``lab_tests`` القائم هو نتائج تحاليل المرضى في
الملف الطبي (patient_id/result_value) فلا يصلح قاموسًا ولا يُستبدل؛
جدول القاموس اسمه ``lab_test_catalog`` وواجهته كما طُلبت
``GET /api/lab-tests/search``. لا أسعار/مدد/تحضير مخترعة: الحقول
تبقى فارغة حتى مصدر موثوق مراجع أو إدخال الجهة نفسها.
"""
from datetime import datetime

from src.models.user import db


class LabTestCatalog(db.Model):
    __tablename__ = 'lab_test_catalog'

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(80), unique=True, nullable=False, index=True)
    name_ar = db.Column(db.String(200), nullable=False, index=True)
    name_en = db.Column(db.String(200), nullable=False, index=True)
    sample_type = db.Column(db.String(60))
    category = db.Column(db.String(60), index=True)
    # تحضير فقط من مصدر طبي موثوق مراجع مع مصدره وتاريخ مراجعته
    preparation = db.Column(db.Text)
    preparation_source = db.Column(db.String(300))
    preparation_reviewed_at = db.Column(db.DateTime)
    turnaround_hours = db.Column(db.Float)  # فارغ حتى مصدر/جهة
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow,
                           onupdate=datetime.utcnow)

    def to_dict(self, offers=None):
        return {
            'id': self.id, 'code': self.code,
            'name_ar': self.name_ar, 'name_en': self.name_en,
            'sample_type': self.sample_type, 'category': self.category,
            'preparation': self.preparation,
            'preparation_source': self.preparation_source,
            'preparation_reviewed_at': (
                self.preparation_reviewed_at.isoformat()
                if self.preparation_reviewed_at else None),
            'turnaround_hours': self.turnaround_hours,
            'preparation_note': (
                'تعليمات مبدئية — التعليمات النهائية بتيجي من المركز'
                if self.preparation else None),
            'provider_offers': offers or [],
        }


class ImagingExam(db.Model):
    __tablename__ = 'imaging_exams'

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(80), unique=True, nullable=False, index=True)
    name_ar = db.Column(db.String(200), nullable=False, index=True)
    name_en = db.Column(db.String(200), nullable=False, index=True)
    modality = db.Column(db.String(40), index=True)
    body_part = db.Column(db.String(100), index=True)
    preparation = db.Column(db.Text)
    preparation_source = db.Column(db.String(300))
    preparation_reviewed_at = db.Column(db.DateTime)
    duration_minutes = db.Column(db.Integer)  # فارغ حتى مصدر/جهة
    uses_contrast = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow,
                           onupdate=datetime.utcnow)

    def to_dict(self, offers=None):
        return {
            'id': self.id, 'code': self.code,
            'name_ar': self.name_ar, 'name_en': self.name_en,
            'modality': self.modality, 'body_part': self.body_part,
            'preparation': self.preparation,
            'preparation_source': self.preparation_source,
            'preparation_reviewed_at': (
                self.preparation_reviewed_at.isoformat()
                if self.preparation_reviewed_at else None),
            'duration_minutes': self.duration_minutes,
            'uses_contrast': bool(self.uses_contrast),
            'preparation_note': (
                'تعليمات مبدئية — التعليمات النهائية بتيجي من المركز'
                if self.preparation else None),
            'provider_offers': offers or [],
        }


class LabTestPrice(db.Model):
    """سعر/توافر معمل معتمد لخدماته فقط — سعره هو المعتمد."""
    __tablename__ = 'lab_test_prices'
    __table_args__ = (db.UniqueConstraint(
        'lab_id', 'test_id', name='uq_lab_test_price'),)

    id = db.Column(db.Integer, primary_key=True)
    lab_id = db.Column(db.Integer,
                       db.ForeignKey('provider_registrations.id'),
                       nullable=False, index=True)
    lab_user_id = db.Column(db.Integer, db.ForeignKey('users.id'),
                            nullable=False, index=True)
    test_id = db.Column(db.Integer, db.ForeignKey('lab_test_catalog.id'),
                        nullable=False, index=True)
    price_egp = db.Column(db.Float)
    in_stock = db.Column(db.Boolean, default=True)
    # Phase 6: مدة/تحضير يعلنهما المزود نفسه — فارغ = غير معلن
    duration_minutes = db.Column(db.Integer)
    preparation_note = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow,
                           onupdate=datetime.utcnow)


class ImagingPrice(db.Model):
    __tablename__ = 'imaging_prices'
    __table_args__ = (db.UniqueConstraint(
        'center_id', 'exam_id', name='uq_imaging_price'),)

    id = db.Column(db.Integer, primary_key=True)
    center_id = db.Column(db.Integer,
                          db.ForeignKey('provider_registrations.id'),
                          nullable=False, index=True)
    center_user_id = db.Column(db.Integer, db.ForeignKey('users.id'),
                               nullable=False, index=True)
    exam_id = db.Column(db.Integer, db.ForeignKey('imaging_exams.id'),
                        nullable=False, index=True)
    price_egp = db.Column(db.Float)
    available = db.Column(db.Boolean, default=True)
    duration_minutes = db.Column(db.Integer)
    preparation_note = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow,
                           onupdate=datetime.utcnow)


class ExamQuestion(db.Model):
    """سؤال ما قبل الفحص من بروتوكول مركز أو مصدر موثوق مراجع."""
    __tablename__ = 'exam_questions'
    __table_args__ = (db.CheckConstraint(
        "exam_kind IN ('imaging', 'lab')", name='ck_exam_question_kind'),)

    id = db.Column(db.BigInteger().with_variant(db.Integer, 'sqlite'),
                   primary_key=True)
    exam_kind = db.Column(db.String(10), nullable=False, index=True)
    exam_id = db.Column(db.BigInteger, nullable=False, index=True)
    question_ar = db.Column(db.Text, nullable=False)
    answer_type = db.Column(db.String(20), nullable=False,
                            default='boolean')
    options = db.Column(db.JSON)
    required = db.Column(db.Boolean, default=False)
    blocks_booking = db.Column(db.Boolean, default=False)
    sort_order = db.Column(db.Integer, default=0)
    source = db.Column(db.Text)
    reviewed_at = db.Column(db.DateTime)
    protocol_ref = db.Column(db.String(200))
    protocol_version = db.Column(db.String(80))
    # سؤال خاص بجهة (بروتوكولها) أو عام من مصدر موثوق عند الفراغ
    provider_user_id = db.Column(db.Integer, db.ForeignKey('users.id'),
                                 index=True)
    # نسخة 4 — توسع إضافي قابل لإعادة التشغيل بلا كسر الحالي:
    # code ثابت للبذرة، trigger_rule شرط ظهور JSON (جنس/عمر/صبغة)،
    # risk_answer إجابة الخطر، warning_ar تحذير أصفر مع إرسال متاح
    code = db.Column(db.String(80), index=True)
    trigger_rule = db.Column(db.JSON)
    risk_answer = db.Column(db.String(80))
    warning_ar = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id, 'exam_kind': self.exam_kind,
            'exam_id': self.exam_id, 'question_ar': self.question_ar,
            'answer_type': self.answer_type, 'options': self.options,
            'required': bool(self.required),
            'blocks_booking': bool(self.blocks_booking),
            'sort_order': self.sort_order or 0,
            'source': self.source,
            'reviewed_at': (self.reviewed_at.isoformat()
                            if self.reviewed_at else None),
            'protocol_ref': self.protocol_ref,
            'protocol_version': self.protocol_version,
            'code': self.code,
            'trigger_rule': self.trigger_rule,
            'risk_answer': self.risk_answer,
            'warning_ar': self.warning_ar,
        }


class ExamAnswer(db.Model):
    """إجابة محفوظة مع الطلب بنص السؤال ونسخة بروتوكوله وقت الإجابة."""
    __tablename__ = 'exam_answers'

    id = db.Column(db.Integer, primary_key=True)
    request_kind = db.Column(db.String(20), nullable=False, index=True)
    request_id = db.Column(db.Integer, nullable=False, index=True)
    patient_id = db.Column(db.Integer, db.ForeignKey('patients.id'),
                           nullable=False, index=True)
    question_id = db.Column(db.BigInteger,
                            db.ForeignKey('exam_questions.id'),
                            nullable=False, index=True)
    answer = db.Column(db.Text)
    question_text_snapshot = db.Column(db.Text, nullable=False)
    # نسخة 4: الإجابة مرتبطة بعنصرها داخل الطلب وباسمه وقت الإرسال
    item_id = db.Column(db.BigInteger, index=True)
    item_name_snapshot = db.Column(db.String(300))
    warning_snapshot = db.Column(db.Text)
    protocol_ref = db.Column(db.String(200))
    protocol_version = db.Column(db.String(80))
    # pending | accepted | needs_review
    review_status = db.Column(db.String(20), default='pending')
    review_result = db.Column(db.Text)
    reviewed_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    reviewed_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id, 'question_id': self.question_id,
            'question_text_snapshot': self.question_text_snapshot,
            'item_id': self.item_id,
            'item_name_snapshot': self.item_name_snapshot,
            'warning_snapshot': self.warning_snapshot,
            'answer': self.answer,
            'protocol_ref': self.protocol_ref,
            'protocol_version': self.protocol_version,
            'review_status': self.review_status,
            'review_result': self.review_result,
            'reviewed_at': (self.reviewed_at.isoformat()
                            if self.reviewed_at else None),
            'created_at': (self.created_at.isoformat()
                           if self.created_at else None),
        }


class RequestInstruction(db.Model):
    """تعليمات تحضير نهائية من المركز (نص/صورة/ملف) بسجل تعديلات:
    كل إرسال صف جديد، والأحدث هو المعروض وحده، والقديم تاريخ."""
    __tablename__ = 'request_instructions'

    id = db.Column(db.Integer, primary_key=True)
    request_kind = db.Column(db.String(20), nullable=False, index=True)
    request_id = db.Column(db.Integer, nullable=False, index=True)
    center_user_id = db.Column(db.Integer, db.ForeignKey('users.id'),
                               nullable=False)
    center_name = db.Column(db.String(200))
    text = db.Column(db.Text)
    document_id = db.Column(db.String(36), index=True)  # medical_documents
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id, 'center_name': self.center_name,
            'text': self.text, 'document_id': self.document_id,
            'created_at': (self.created_at.isoformat()
                           if self.created_at else None),
        }


class KidneyFunctionResult(db.Model):
    """نتيجة وظائف كلى لفحص صبغة: رفع وحده لا يكفي، مراجعة مختص
    معتمد وصلاحية valid_until من بروتوكول المركز لا مدة ثابتة."""
    __tablename__ = 'kidney_function_results'

    id = db.Column(db.Integer, primary_key=True)
    request_kind = db.Column(db.String(20), nullable=False, index=True)
    request_id = db.Column(db.Integer, nullable=False, index=True)
    patient_id = db.Column(db.Integer, db.ForeignKey('patients.id'),
                           nullable=False, index=True)
    # ربط بالفحص المحدد داخل الطلب (إضافة آمنة قابلة للتراجع)
    exam_id = db.Column(db.Integer, index=True)
    document_id = db.Column(db.String(36), index=True)
    test_date = db.Column(db.Date)
    valid_until = db.Column(db.DateTime)
    # pending | accepted | rejected
    status = db.Column(db.String(20), default='pending', index=True)
    rejection_reason = db.Column(db.Text)
    protocol_ref = db.Column(db.String(200))
    protocol_version = db.Column(db.String(80))
    reviewed_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    reviewed_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id, 'document_id': self.document_id,
            'exam_id': getattr(self, 'exam_id', None),
            'status_label_ar': {
                'pending': 'بانتظار مراجعة مختص المركز — الرفع '
                           'وحده ليس اعتمادًا',
                'accepted': 'اعتمدها مختص المركز',
                'rejected': 'رفضها مختص المركز',
            }.get(self.status, self.status),
            'test_date': (self.test_date.isoformat()
                          if self.test_date else None),
            'valid_until': (self.valid_until.isoformat()
                            if self.valid_until else None),
            'status': self.status,
            'rejection_reason': self.rejection_reason,
            'reviewed_at': (self.reviewed_at.isoformat()
                            if self.reviewed_at else None),
            'created_at': (self.created_at.isoformat()
                           if self.created_at else None),
        }


_MODELS = (LabTestCatalog, ImagingExam, LabTestPrice, ImagingPrice,
           ExamQuestion, ExamAnswer, RequestInstruction,
           KidneyFunctionResult)
_ready = False


def ensure_lab_imaging_tables():
    global _ready
    if _ready:
        return
    for model in _MODELS:
        model.__table__.create(db.engine, checkfirst=True)
    _ensure_request_columns()
    if db.engine.dialect.name == 'postgresql':
        from sqlalchemy import text
        statements = [
            'CREATE EXTENSION IF NOT EXISTS pg_trgm',
            'CREATE INDEX IF NOT EXISTS ix_lab_catalog_name_ar_trgm '
            'ON lab_test_catalog USING gin (name_ar gin_trgm_ops)',
            'CREATE INDEX IF NOT EXISTS ix_lab_catalog_name_en_trgm '
            'ON lab_test_catalog USING gin (name_en gin_trgm_ops)',
            'CREATE INDEX IF NOT EXISTS ix_imaging_name_ar_trgm '
            'ON imaging_exams USING gin (name_ar gin_trgm_ops)',
            'CREATE INDEX IF NOT EXISTS ix_imaging_name_en_trgm '
            'ON imaging_exams USING gin (name_en gin_trgm_ops)',
            # RLS: لا وصول مباشر من أدوار Supabase العامة؛ الخادم
            # (مالك الجداول) يتحقق من الصلاحية لكل طلب
            'ALTER TABLE lab_test_catalog ENABLE ROW LEVEL SECURITY',
            'ALTER TABLE imaging_exams ENABLE ROW LEVEL SECURITY',
            'ALTER TABLE lab_test_prices ENABLE ROW LEVEL SECURITY',
            'ALTER TABLE imaging_prices ENABLE ROW LEVEL SECURITY',
            'ALTER TABLE exam_questions ENABLE ROW LEVEL SECURITY',
            'ALTER TABLE exam_answers ENABLE ROW LEVEL SECURITY',
            'ALTER TABLE request_instructions ENABLE ROW LEVEL SECURITY',
            'ALTER TABLE kidney_function_results ENABLE ROW LEVEL SECURITY',
        ]
        for statement in statements:
            try:
                with db.engine.begin() as conn:
                    conn.execute(text(statement))
            except Exception:
                pass
    _ready = True


def _ensure_request_columns():
    """أعمدة ربط القاموس بالطلبات القائمة بلا كسر قديم."""
    from sqlalchemy import inspect, text
    wanted = {
        'lab_requests': {
            'catalog_test_id': 'INTEGER',
            'confirmed_price_egp': 'FLOAT',
            'availability_note': 'TEXT',
            'review_state': "VARCHAR(30) DEFAULT 'none'",
        },
        'radiology_requests': {
            'exam_id': 'INTEGER',
            'exams_json': "TEXT DEFAULT '[]'", 
            'confirmed_price_egp': 'FLOAT',
            'availability_note': 'TEXT',
            'review_state': "VARCHAR(30) DEFAULT 'none'",
        },
    }
    wanted['exam_questions'] = {
        'code': 'VARCHAR(80)', 'trigger_rule': 'JSON',
        'risk_answer': 'VARCHAR(80)', 'warning_ar': 'TEXT',
    }
    wanted['kidney_function_results'] = {'exam_id': 'INTEGER'}
    wanted['exam_answers'] = {
        'item_id': 'BIGINT', 'item_name_snapshot': 'VARCHAR(300)',
        'warning_snapshot': 'TEXT',
    }
    inspector = inspect(db.engine)
    tables = set(inspector.get_table_names())
    for table, columns in wanted.items():
        if table not in tables:
            continue
        existing = {c['name'] for c in inspector.get_columns(table)}
        for name, ddl in columns.items():
            if name in existing:
                continue
            try:
                with db.engine.begin() as conn:
                    conn.execute(text(
                        f'ALTER TABLE {table} ADD COLUMN {name} {ddl}'))
            except Exception:
                pass
