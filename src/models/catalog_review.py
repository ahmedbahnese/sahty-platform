"""Phase 6: طلبات مراجعة القاموس + مدة/تحضير عرض المزود.

إضافي فقط: جدول ``catalog_review_requests`` جديد، وأعمدة nullable
``duration_minutes``/``preparation_note`` على جداول عروض المزود
القائمة (فارغ = غير معلن، لا اختراع). لا حذف ولا إعادة كتابة
لعناصر يدوية قديمة في طلبات قائمة — تبقى مقروءة موسومة manual.
التطبيق يضمن المخطط ذاتيًا عند أول طلب (alembic لا يعمل عند
الإقلاع)؛ SQL موثق في Alembic 0018 وSupabase 20261226040000.
"""
from datetime import datetime

from src.models.user import db

REVIEW_KINDS = ('lab', 'radiology', 'pharmacy')
REVIEW_STATUSES = ('pending', 'approved', 'rejected')


class CatalogReviewRequest(db.Model):
    """«مش لاقي العنصر؟ اطلب مراجعته» — لا يدخل الطلب الحالي أبدًا."""
    __tablename__ = 'catalog_review_requests'
    __table_args__ = (
        db.CheckConstraint(
            "kind IN ('lab', 'radiology', 'pharmacy')",
            name='ck_catalog_review_kind'),
        db.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')",
            name='ck_catalog_review_status'),
    )

    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(20), nullable=False, index=True)
    proposed_name_ar = db.Column(db.String(300))
    proposed_name_en = db.Column(db.String(300))
    details = db.Column(db.Text)
    requester_user_id = db.Column(
        db.Integer, db.ForeignKey('users.id'), nullable=False,
        index=True)
    status = db.Column(db.String(20), nullable=False,
                       default='pending', index=True)
    reviewer_user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    decision_note = db.Column(db.Text)
    catalog_item_id = db.Column(db.Integer)  # بعد الاعتماد فقط
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    decided_at = db.Column(db.DateTime)

    def to_dict(self):
        return {
            'id': self.id, 'kind': self.kind,
            'proposed_name_ar': self.proposed_name_ar,
            'proposed_name_en': self.proposed_name_en,
            'details': self.details,
            'requester_user_id': self.requester_user_id,
            'status': self.status,
            'status_label_ar': {
                'pending': 'قيد المراجعة',
                'approved': 'اعتُمد وأُضيف للقاموس',
                'rejected': 'لم يُعتمد',
            }.get(self.status, self.status),
            'decision_note': self.decision_note,
            'catalog_item_id': self.catalog_item_id,
            'created_at': (self.created_at.isoformat()
                           if self.created_at else None),
            'decided_at': (self.decided_at.isoformat()
                           if self.decided_at else None),
        }


_OFFER_TABLES = ('lab_test_prices', 'imaging_prices', 'pharmacy_drugs')
_ensured_engines = set()


def ensure_catalog_phase6():
    """جدول المراجعة + أعمدة مدة/تحضير العروض + RLS، مرة لكل محرك."""
    try:
        engine_key = id(db.engine)
    except Exception:
        return
    if engine_key in _ensured_engines:
        return
    from sqlalchemy import inspect, text
    try:
        CatalogReviewRequest.__table__.create(
            db.engine, checkfirst=True)
        inspector = inspect(db.engine)
        is_sqlite = db.engine.dialect.name == 'sqlite'
        for table in _OFFER_TABLES:
            if not inspector.has_table(table):
                continue
            existing = {c['name']
                        for c in inspector.get_columns(table)}
            for column, ddl_type in (
                    ('duration_minutes', 'INTEGER'),
                    ('preparation_note', 'TEXT')):
                if column in existing:
                    continue
                ddl = (f'ALTER TABLE {table} ADD COLUMN '
                       f'{column} {ddl_type}')
                if not is_sqlite:
                    ddl = ddl.replace(
                        'ADD COLUMN', 'ADD COLUMN IF NOT EXISTS')
                with db.engine.begin() as conn:
                    conn.execute(text(ddl))
        if not is_sqlite:
            statements = [
                'ALTER TABLE catalog_review_requests '
                'ENABLE ROW LEVEL SECURITY',
                'REVOKE ALL ON catalog_review_requests '
                'FROM anon, authenticated',
            ]
            for statement in statements:
                try:
                    with db.engine.begin() as conn:
                        conn.execute(text(statement))
                except Exception:
                    pass
    except Exception:
        return
    _ensured_engines.add(engine_key)
