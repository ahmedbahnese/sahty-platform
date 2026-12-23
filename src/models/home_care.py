"""home_care مرحلة 1: عروض وسجل وصول فوق nursing_service_requests
القائم — لا جدول orders ولا نقل/حذف بيانات.

- order_offers: عرض مقدم بسعر صريح منه وصلاحية؛ السعر النهائي
  للطلب لا يثبت إلا بقبول المريض عرضًا واحدًا (قبول ذري أول-يفوز
  في الخدمة). حالات: pending|accepted|rejected|withdrawn|expired|
  closed (أُغلق لقبول عرض آخر/إلغاء الطلب).
- data_access_log: من رأى طلب رعاية منزلية وبأي مستوى (preview قبل
  القبول: منطقة/وقت تقريبي/وصف لازم فقط — full بعد القبول: عنوان
  تفصيلي وتواصل ومرفقات لازمة) وأسماء الحقول فقط، بلا أي بيانات
  طبية/عنوان/تواصل في السجل نفسه.

FK وحذف الحساب (pending→purging→purged): لا RESTRICT يعطّل purge؛
عرض المقدم SET NULL عند حذف مستخدمه (يبقى سجل بلا هوية)، وسجل
الوصول SET NULL. تُنشأ ذاتيًا checkfirst بنفس نمط المشروع، ومعها
هجرة Supabase موثقة. RLS على Postgres بلا سياسات عامة — لم يُتحقق
منه مستقلًا داخل Supabase.
"""
from datetime import datetime

from src.models.user import db

OFFER_STATUSES = ('pending', 'accepted', 'rejected', 'withdrawn',
                  'expired', 'closed')


class OrderOffer(db.Model):
    __tablename__ = 'order_offers'
    __table_args__ = (db.UniqueConstraint(
        'kind', 'order_id', 'provider_user_id',
        name='uq_order_offer_provider'),)

    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(20), nullable=False, default='home_care',
                     index=True)
    # nursing_service_requests.id — بلا FK حتى لا يعطّل حذف/تطهير
    # أي طرف، وبنفس نمط order_price_history/order_notification_jobs.
    order_id = db.Column(db.Integer, nullable=False, index=True)
    provider_user_id = db.Column(
        db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'),
        index=True)
    provider_service_id = db.Column(db.Integer)
    # سعر صريح من المقدم نفسه فقط — لا سعر مخترع ولا تقديري هنا
    price_egp = db.Column(db.Float, nullable=False)
    duration_minutes = db.Column(db.Integer)
    proposed_datetime = db.Column(db.DateTime)
    note = db.Column(db.Text)
    status = db.Column(db.String(20), nullable=False,
                       default='pending', index=True)
    expires_at = db.Column(db.DateTime)
    decided_at = db.Column(db.DateTime)
    decision_reason = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow,
                           onupdate=datetime.utcnow)


class DataAccessLog(db.Model):
    __tablename__ = 'data_access_log'

    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(20), nullable=False, default='home_care',
                     index=True)
    order_id = db.Column(db.Integer, nullable=False, index=True)
    viewer_user_id = db.Column(
        db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'),
        index=True)
    viewer_role = db.Column(db.String(40))
    # preview|full — أسماء حقول فقط في fields_json، لا قيم
    access_level = db.Column(db.String(20), nullable=False)
    fields_json = db.Column(db.Text)
    context = db.Column(db.String(60))
    created_at = db.Column(db.DateTime, default=datetime.utcnow,
                           index=True)


_MODELS = (OrderOffer, DataAccessLog)

# أعمدة home_care/OrderFlow المضافة لـnursing_service_requests
# (إضافة فقط، nullable/افتراضية، قابلة للتراجع — الطلبات القديمة
# dispatch_mode=NULL تبقى بمسارها القائم دون تغيير سلوك)
_NURSING_COLUMNS = {
    'flow_status': 'VARCHAR(30)',
    'price_state': "VARCHAR(30) DEFAULT 'estimated'",
    'price_breakdown_json': 'TEXT',
    'total_egp': 'FLOAT',
    'appointment_state': "VARCHAR(20) DEFAULT 'none'",
    'proposed_datetime': 'TIMESTAMP',
    'address_snapshot_json': 'TEXT',
    'manual_review': 'BOOLEAN DEFAULT FALSE',
    'expires_at': 'TIMESTAMP',
    'idempotency_key': 'VARCHAR(120)',
    'submitted_at': 'TIMESTAMP',
    # direct (مقدم بعينه) | open (عروض من مغطّي المنطقة)
    'dispatch_mode': 'VARCHAR(20)',
    # منطقة عامة فقط تظهر قبل القبول — العنوان التفصيلي بعد القبول
    'area_label': 'VARCHAR(200)',
    # تصنيف خدمة التمريض القائم: home_care_stay|home_visit|care_task|other
    'service_category': 'VARCHAR(60)',
    'accepted_offer_id': 'INTEGER',
}

_ready_engines = set()


def ensure_home_care_tables():
    try:
        engine_key = id(db.engine)
    except Exception:
        return
    if engine_key in _ready_engines:
        return
    from sqlalchemy import inspect, text
    try:
        for model in _MODELS:
            model.__table__.create(db.engine, checkfirst=True)
        inspector = inspect(db.engine)
        if inspector.has_table('nursing_service_requests'):
            existing = {c['name'] for c in inspector.get_columns(
                'nursing_service_requests')}
            is_sqlite = db.engine.dialect.name == 'sqlite'
            for name, ddl in _NURSING_COLUMNS.items():
                if name in existing:
                    continue
                use_ddl = ddl
                if is_sqlite:
                    use_ddl = (ddl.replace('FLOAT', 'REAL')
                               .replace('TIMESTAMP', 'DATETIME')
                               .replace('BOOLEAN DEFAULT FALSE',
                                        'BOOLEAN DEFAULT 0'))
                try:
                    with db.engine.begin() as conn:
                        conn.execute(text(
                            'ALTER TABLE nursing_service_requests '
                            f'ADD COLUMN {name} {use_ddl}'))
                except Exception:
                    pass
        if db.engine.dialect.name == 'postgresql':
            for table in [m.__tablename__ for m in _MODELS]:
                try:
                    with db.engine.begin() as conn:
                        conn.execute(text(
                            f'ALTER TABLE {table} '
                            'ENABLE ROW LEVEL SECURITY'))
                except Exception:
                    pass
        _ready_engines.add(engine_key)
    except Exception:
        try:
            db.session.rollback()
        except Exception:
            pass
