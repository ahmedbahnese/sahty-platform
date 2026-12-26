"""OrderFlow: جداول مساندة صغيرة فوق طلبات المعمل/الأشعة/الصيدلية
القائمة — لا جدول orders جديد ولا نقل/حذف بيانات.

- order_drafts: مسودة مستقلة لا تظهر مرسلة أبدًا.
- order_price_history: سجل سعر قديم/جديد/سبب/معدّل/موافق (لا حذف).
- order_notification_jobs/attempts: حدث ≠ مهمة ≠ نجاح؛ النجاح فقط
  بتأكيد قناة فعلية (إشعار داخل التطبيق محفوظ أو Push مقبول).
- order_idempotency_keys: منع تكرار الإرسال/الضغط.
- user_saved_locations: موقع موحد بموافقة صريحة، قابل للحذف،
  بلا سجل تحركات.

FK: حذف حساب (pending→purging→purged) لا يتعطل: بيانات شخصية
CASCADE، وسجلات تدقيق/سعر/إشعار SET NULL بلا بيانات طبية شخصية.
تُنشأ ذاتيًا checkfirst بنفس نمط المشروع (لا alembic عند الإقلاع)،
ومعها هجرة Supabase موثقة في supabase/migrations. RLS يُفعَّل على
Postgres بلا سياسات عامة (الخادم مالك الجداول يفحص كل طلب) —
لم يُتحقق منه مستقلًا داخل Supabase.
"""
from datetime import datetime

from src.models.user import db


class OrderDraft(db.Model):
    __tablename__ = 'order_drafts'
    __table_args__ = (db.UniqueConstraint(
        'user_id', 'kind', name='uq_order_draft_user_kind'),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey('users.id', ondelete='CASCADE'),
        nullable=False, index=True)
    kind = db.Column(db.String(20), nullable=False)  # lab|radiology|pharmacy
    step = db.Column(db.String(40), default='items')
    payload_json = db.Column(db.Text, default='{}')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow,
                           onupdate=datetime.utcnow)


class OrderPriceHistory(db.Model):
    __tablename__ = 'order_price_history'

    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(20), nullable=False, index=True)
    order_id = db.Column(db.Integer, nullable=False, index=True)
    old_total_egp = db.Column(db.Float)
    new_total_egp = db.Column(db.Float)
    old_breakdown_json = db.Column(db.Text)
    new_breakdown_json = db.Column(db.Text)
    reason = db.Column(db.Text)
    # estimated|provider_confirmed|patient_accepted|locked
    price_state = db.Column(db.String(30), nullable=False,
                            default='estimated')
    changed_by_user_id = db.Column(
        db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'))
    approved_by_user_id = db.Column(
        db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'))
    approved_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class OrderNotificationJob(db.Model):
    __tablename__ = 'order_notification_jobs'
    __table_args__ = (db.UniqueConstraint(
        'dedupe_key', name='uq_order_notif_job_dedupe'),)

    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(20), nullable=False, index=True)
    order_id = db.Column(db.Integer, nullable=False, index=True)
    event_type = db.Column(db.String(60), nullable=False)
    recipient_user_id = db.Column(
        db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'),
        index=True)
    channel = db.Column(db.String(20), nullable=False)  # in_app|push
    title = db.Column(db.String(200), nullable=False)
    message = db.Column(db.Text, nullable=False)
    # queued|sending|sent|failed
    status = db.Column(db.String(20), nullable=False, default='queued',
                       index=True)
    attempts_count = db.Column(db.Integer, default=0)
    next_attempt_at = db.Column(db.DateTime)
    dedupe_key = db.Column(db.String(200), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow,
                           onupdate=datetime.utcnow)


class OrderNotificationAttempt(db.Model):
    __tablename__ = 'order_notification_attempts'

    id = db.Column(db.Integer, primary_key=True)
    job_id = db.Column(
        db.Integer,
        db.ForeignKey('order_notification_jobs.id', ondelete='CASCADE'),
        nullable=False, index=True)
    channel = db.Column(db.String(20), nullable=False)
    # success|failed — success فقط بتأكيد القناة
    result = db.Column(db.String(20), nullable=False)
    provider_message_id = db.Column(db.String(200))
    error = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class OrderIdempotencyKey(db.Model):
    __tablename__ = 'order_idempotency_keys'
    __table_args__ = (db.UniqueConstraint(
        'user_id', 'key', name='uq_order_idempotency_user_key'),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'),
        nullable=False, index=True)
    key = db.Column(db.String(120), nullable=False)
    kind = db.Column(db.String(20), nullable=False)
    order_id = db.Column(db.Integer)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class UserSavedLocation(db.Model):
    __tablename__ = 'user_saved_locations'
    __table_args__ = (db.UniqueConstraint(
        'user_id', name='uq_user_saved_location'),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'),
        nullable=False, index=True)
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    accuracy_m = db.Column(db.Float)
    address = db.Column(db.Text)
    address_details = db.Column(db.Text)
    governorate = db.Column(db.String(120))
    city = db.Column(db.String(120))
    place_name = db.Column(db.String(200))
    consent_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow,
                           onupdate=datetime.utcnow)

    def to_dict(self):
        return {
            'latitude': self.latitude, 'longitude': self.longitude,
            'accuracy_m': self.accuracy_m, 'address': self.address,
            'address_details': self.address_details,
            'governorate': self.governorate, 'city': self.city,
            'place_name': self.place_name,
            'consent_at': (self.consent_at.isoformat() + 'Z'
                           if self.consent_at else None),
            'updated_at': (self.updated_at.isoformat() + 'Z'
                           if self.updated_at else None),
        }


_MODELS = (OrderDraft, OrderPriceHistory, OrderNotificationJob,
           OrderNotificationAttempt, OrderIdempotencyKey,
           UserSavedLocation)

# أعمدة OrderFlow المضافة للجداول القائمة (إضافة فقط، قابلة للتراجع)
_ORDER_COLUMNS = {
    'flow_status': 'VARCHAR(30)',
    'price_state': "VARCHAR(30) DEFAULT 'estimated'",
    'price_breakdown_json': 'TEXT',
    'service_fee_egp': 'FLOAT',
    'delivery_fee_egp': 'FLOAT',
    'total_egp': 'FLOAT',
    'provider_ceiling_egp': 'FLOAT',
    'patient_ceiling_egp': 'FLOAT',
    'max_total_egp': 'FLOAT',
    'appointment_state': "VARCHAR(20) DEFAULT 'none'",
    'proposed_datetime': 'TIMESTAMP',
    'address_snapshot_json': 'TEXT',
    'manual_review': 'BOOLEAN DEFAULT FALSE',
    'expires_at': 'TIMESTAMP',
    'idempotency_key': 'VARCHAR(120)',
    'submitted_at': 'TIMESTAMP',
}
_TABLE_COLUMNS = {
    'lab_requests': dict(_ORDER_COLUMNS,
                         provider_registration_id='INTEGER'),
    'radiology_requests': dict(_ORDER_COLUMNS,
                               provider_registration_id='INTEGER'),
    'pharmacy_orders': dict(_ORDER_COLUMNS),
    'provider_request_events': {
        'unified_from_status': 'VARCHAR(30)',
        'reason': 'TEXT',
        'metadata_json': 'TEXT',
    },
    # موقع محفوظ: محافظة/مدينة الإدخال اليدوي (إضافة فقط)
    'user_saved_locations': {
        'governorate': 'VARCHAR(120)',
        'city': 'VARCHAR(120)',
    },
}

_ready_engines = set()


def ensure_order_flow_tables():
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
        tables = set(inspector.get_table_names())
        is_sqlite = db.engine.dialect.name == 'sqlite'
        for table, columns in _TABLE_COLUMNS.items():
            if table not in tables:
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
                            f'ALTER TABLE {table} ADD COLUMN '
                            f'{name} {use_ddl}'))
                except Exception:
                    pass
        if db.engine.dialect.name == 'postgresql':
            # RLS بلا سياسات عامة: لا وصول مباشر من anon/authenticated؛
            # الخادم يفحص الملكية/الإسناد لكل طلب. (غير متحقق داخل
            # Supabase مستقلًا — انظر تقرير التسليم.)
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
