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
                  'expired', 'closed', 'superseded')
# أساس العرض: عرض مقدم عادي | قبول سعر المريض كما هو | سعر
# مضاد مختلف عن سعر المريض | اعتذار مقدم بلا عرض سعر (بند 2/3)
OFFER_BASES = ('provider_offer', 'patient_price', 'counter',
               'provider_declined')


class OrderOffer(db.Model):
    __tablename__ = 'order_offers'
    # لا قيد فريد على (طلب, مقدم): تاريخ العروض/المضاد/الاعتذار
    # صفوف متعددة، والنشط الواحد (pending) يفرضه كود الخدمة +
    # فهرس فريد جزئي في الهجرة/الإنشاء الذاتي على Postgres.
    __table_args__ = (
        db.Index('ix_order_offers_order_status',
                 'kind', 'order_id', 'status'),
    )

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
    # سعر صريح من المقدم نفسه فقط — لا سعر مخترع ولا تقديري هنا.
    # nullable لصف اعتذار المقدم (rejected بلا عرض سعر أصلًا).
    price_egp = db.Column(db.Float)
    offer_basis = db.Column(db.String(30), default='provider_offer')
    # سعر مضاد: العرض السابق الذي حل محله + رقم الجولة (حتى 3)
    counter_of_offer_id = db.Column(db.Integer)
    counter_round = db.Column(db.Integer, default=0)
    # رفض: كود سبب من قائمة إلزامية + من قرر (patient|provider)
    rejection_reason_code = db.Column(db.String(60))
    decision_by_role = db.Column(db.String(20))
    duration_minutes = db.Column(db.Integer)
    proposed_datetime = db.Column(db.DateTime)
    note = db.Column(db.Text)
    status = db.Column(db.String(20), nullable=False,
                       default='pending', index=True)
    # مرحلة 2: نسخة العرض تزيد عند كل تعديل سعر (صف واحد لكل مقدم
    # بقيد فريد قائم — السجل في الأحداث وسجل الأسعار)، وسبب تعديل
    # السعر عن التقديري/السابق إلزامي خادميًا.
    version = db.Column(db.Integer, default=1)
    price_change_reason = db.Column(db.Text)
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


class ProviderCoverage(db.Model):
    """تغطية هندسية لمقدم home_care: محافظة/مدينة من قائمة مغلقة
    موحدة + نطاق اختياري 1–30كم بمركز داخل نفس المحافظة.

    service_areas النصية القائمة تبقى للعرض/التوافق فقط ولا تكفي
    وحدها لاستقبال طلبات جديدة — لا استقبال قبل اكتمال التغطية
    (صف نشط واحد على الأقل). تعديل التغطية لا يمس طلبات قائمة:
    مستلمو التوزيع والمقدم الموجّه لقطة وقت الإنشاء. FK SET NULL
    حتى لا يعطّل حذف حساب pending/purging/purged، وإخفاء الهوية
    يعطّل الصفوف ويفرّغ المركز. RLS بلا سياسات عامة على Postgres
    — لم يُتحقق منه مستقلًا داخل Supabase. الإحداثيات الخام لا
    تخرج في أي عرض عام؛ المسافة تُحسب خادميًا فقط.
    """
    __tablename__ = 'provider_coverage'
    __table_args__ = (db.UniqueConstraint(
        'provider_user_id', 'role', 'governorate', 'city',
        name='uq_provider_coverage_area'),)

    id = db.Column(db.Integer, primary_key=True)
    provider_user_id = db.Column(
        db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'),
        index=True)
    role = db.Column(db.String(40), nullable=False, default='nurse',
                     index=True)
    governorate = db.Column(db.String(100), nullable=False, index=True)
    city = db.Column(db.String(150), nullable=False, index=True)
    center_lat = db.Column(db.Float)
    center_lng = db.Column(db.Float)
    radius_km = db.Column(db.Float)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow,
                           onupdate=datetime.utcnow)

    def public_dict(self):
        # بلا إحداثيات خام أبدًا في العرض العام
        return {
            'id': self.id, 'role': self.role,
            'governorate': self.governorate, 'city': self.city,
            'radius_km': self.radius_km,
            'has_center': self.center_lat is not None
            and self.center_lng is not None,
            'is_active': bool(self.is_active),
        }

    def owner_dict(self):
        # صاحب التغطية وحده يرى مركزه ليعدّله
        data = self.public_dict()
        data.update({'center_lat': self.center_lat,
                     'center_lng': self.center_lng})
        return data


_MODELS = (OrderOffer, DataAccessLog, ProviderCoverage)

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
    # مرحلة 2: رفع سعر المريض بحدود، إلغاء متدرج بسياسة محفوظة،
    # دفعات منطقة، وصول وتقرير زيارة، طلب تغيير بعد القبول.
    'patient_price_egp': 'FLOAT',
    'price_raise_count': 'INTEGER DEFAULT 0',
    'last_price_raise_at': 'TIMESTAMP',
    'cancellation_policy_json': 'TEXT',
    'cancellation_fee_egp': 'FLOAT',
    'cancellation_fee_percent': 'INTEGER',
    'cancelled_by_role': 'VARCHAR(20)',
    'dispatch_batch': 'INTEGER DEFAULT 0',
    'dispatch_status': 'VARCHAR(30)',
    'dispatch_next_at': 'TIMESTAMP',
    'dispatch_recipients_json': 'TEXT',
    'arrived_at': 'TIMESTAMP',
    'visit_report_json': 'TEXT',
    'change_request_json': 'TEXT',
    # تغطية هندسية: محافظة/مدينة الطلب من قائمة مغلقة (لقطة وقت
    # الإنشاء — تعديل تغطية مقدم لا يغير طلبًا قائمًا)
    'governorate': 'VARCHAR(100)',
    'city': 'VARCHAR(150)',
    # بند 3: سعر حدده المريض اختياريًا (patient_price_egp القديم
    # يبقى مرآة توافق) — تقديري قابل للتفاوض، لا نهائي إلا بعرض
    # مقبول، ولا تغيير بعد قبول عرض.
    'patient_price_amount': 'FLOAT',
    'patient_price_currency': "VARCHAR(3) DEFAULT 'EGP'",
    'patient_price_note': 'TEXT',
    'patient_price_set_at': 'TIMESTAMP',
}

# أعمدة مرحلة 2 + بندي 2/3 على order_offers القائم (إضافة فقط)
_OFFER_COLUMNS = {
    'version': 'INTEGER DEFAULT 1',
    'price_change_reason': 'TEXT',
    'offer_basis': "VARCHAR(30) DEFAULT 'provider_offer'",
    'counter_of_offer_id': 'INTEGER',
    'counter_round': 'INTEGER DEFAULT 0',
    'rejection_reason_code': 'VARCHAR(60)',
    'decision_by_role': 'VARCHAR(20)',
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
        is_sqlite = db.engine.dialect.name == 'sqlite'
        for table, columns in (
                ('nursing_service_requests', _NURSING_COLUMNS),
                ('order_offers', _OFFER_COLUMNS)):
            if not inspector.has_table(table):
                continue
            existing = {c['name'] for c in inspector.get_columns(table)}
            for name, ddl in columns.items():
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
                            f'ALTER TABLE {table} '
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
            # بندي 2/3: تاريخ عروض متعدد الصفوف لكل مقدم (مضاد/
            # اعتذار) — إسقاط القيد الفريد القديم، سعر الاعتذار
            # بلا قيمة، ونشط واحد فقط بفهرس فريد جزئي.
            for stmt in (
                'ALTER TABLE order_offers DROP CONSTRAINT '
                'IF EXISTS uq_order_offer_provider',
                'ALTER TABLE order_offers ALTER COLUMN price_egp '
                'DROP NOT NULL',
                'CREATE UNIQUE INDEX IF NOT EXISTS '
                'uq_order_offer_active_pending ON order_offers '
                "(kind, order_id, provider_user_id) "
                "WHERE status = 'pending' "
                'AND provider_user_id IS NOT NULL',
            ):
                try:
                    with db.engine.begin() as conn:
                        conn.execute(text(stmt))
                except Exception:
                    pass
        _ready_engines.add(engine_key)
    except Exception:
        try:
            db.session.rollback()
        except Exception:
            pass
