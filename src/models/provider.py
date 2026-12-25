from datetime import datetime

from src.models.user import db


PROVIDER_ROLES = {
    'pharmacy': 'صيدلية',
    'lab': 'معمل',
    'radiology_center': 'مركز أشعة',
    'hospital': 'مستشفى',
    'blood_bank': 'بنك دم',
    'nurse': 'ممرض',
}


class ProviderRegistration(db.Model):
    """بيانات الجهات الطبية التي تنتظر اعتماد الإدارة."""

    __tablename__ = 'provider_registrations'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    provider_type = db.Column(db.String(40), nullable=False)
    legal_name = db.Column(db.String(200), nullable=False)
    license_number = db.Column(db.String(100), nullable=True)  # منشأة: إلزامي خادميًا؛ طبيب/ممرض: بالمستند
    # Phase 4: أرقام موثقة يكتبها المراجع اختياريًا من المستندات؛
    # لا تظهر للعامة ولا في to_dict، وتدقيق كل كتابة.
    verified_license_number = db.Column(db.String(100))
    verified_syndicate_number = db.Column(db.String(100))
    verified_national_id = db.Column(db.String(30))
    verified_numbers_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    verified_numbers_at = db.Column(db.DateTime)
    phone = db.Column(db.String(30), nullable=False)
    address = db.Column(db.Text, nullable=False)
    city = db.Column(db.String(100), nullable=False, default='')
    # الموقع الدقيق الذي حددته المنشأة بنفسها (GPS داخلها/دبوس/إدخال يدوي).
    # فارغ = غير محدد: تظهر بعد المحددة موقعها بلا مسافة مخترعة.
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    location_accuracy_m = db.Column(db.Float)
    location_updated_at = db.Column(db.DateTime)
    details = db.Column(db.JSON)
    status = db.Column(db.String(20), nullable=False, default='pending')
    review_note = db.Column(db.Text)
    reviewed_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    reviewed_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
        nullable=False,
    )

    # سجل واحد لكل (مستخدم، نوع منشأة): مدير المنصة يملك سجلًا لكل دور.
    __table_args__ = (
        db.UniqueConstraint('user_id', 'provider_type', name='uq_provider_user_type'),
    )

    user = db.relationship('User', foreign_keys=[user_id], backref='provider_registrations')
    reviewer = db.relationship('User', foreign_keys=[reviewed_by])

    @property
    def coords(self):
        """إحداثيات دقيقة صالحة داخل مصر، أو None (لا اختراع لموقع)."""
        from src.geo import parse_coords

        parsed = parse_coords(self.latitude, self.longitude)
        if parsed:
            return parsed
        details = self.details if isinstance(self.details, dict) else {}
        for lat_key, lng_key in (('latitude', 'longitude'), ('lat', 'lng')):
            parsed = parse_coords(details.get(lat_key), details.get(lng_key))
            if parsed:
                return parsed
        return None

    def to_dict(self):
        coords = self.coords
        return {
            'id': self.id,
            'user_id': self.user_id,
            'provider_type': self.provider_type,
            'provider_label': PROVIDER_ROLES.get(self.provider_type, self.provider_type),
            'legal_name': self.legal_name,
            # ترخيص داخلي (دور مدير/قيد اعتماد) لا يظهر أبدًا
            'license_number': (
                '' if self.provider_type in ('doctor', 'nurse')
                or str(self.license_number or '').startswith(
                    ('ADMIN-ROLE-', 'PENDING-', 'ADMIN-'))
                else self.license_number),
            'phone': self.phone,
            'address': self.address,
            'city': self.city,
            'latitude': coords[0] if coords else None,
            'longitude': coords[1] if coords else None,
            'has_precise_location': coords is not None,
            'location_accuracy_m': self.location_accuracy_m,
            'location_updated_at': self.location_updated_at.isoformat() if self.location_updated_at else None,
            'details': self.details or {},
            'status': self.status,
            'review_note': self.review_note,
            'reviewed_at': self.reviewed_at.isoformat() if self.reviewed_at else None,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'user': {
                'id': self.user.id,
                'email': self.user.email,
                'username': self.user.username,
                'is_active': self.user.is_active,
            } if self.user else None,
        }

_LOCATION_COLUMNS = {
    'latitude': 'DOUBLE PRECISION',
    'longitude': 'DOUBLE PRECISION',
    'location_accuracy_m': 'DOUBLE PRECISION',
    'location_updated_at': 'TIMESTAMP',
    # Phase 4: أرقام موثقة من المراجع (اختيارية، غير عامة)
    'verified_license_number': 'VARCHAR(100)',
    'verified_syndicate_number': 'VARCHAR(100)',
    'verified_national_id': 'VARCHAR(30)',
    'verified_numbers_by': 'INTEGER',
    'verified_numbers_at': 'TIMESTAMP',
}
_location_columns_ready = False


def ensure_provider_location_columns():
    """إضافة أعمدة الموقع الدقيق إن غابت عن قاعدة الإنتاج (إصلاح ذاتي).

    التطبيق لا يشغّل alembic عند الإقلاع، والنموذج يقرأ الأعمدة في كل
    استعلام، لذا تُنشأ مرة واحدة قبل أول طلب يمس تسجيلات المنشآت.
    """
    global _location_columns_ready
    if _location_columns_ready:
        return
    from sqlalchemy import inspect, text

    try:
        inspector = inspect(db.engine)
        if not inspector.has_table('provider_registrations'):
            _location_columns_ready = True
            return
        if db.engine.dialect.name == 'postgresql':
            with db.engine.begin() as conn:
                legacy = conn.execute(text(
                    "SELECT conname FROM pg_constraint "
                    "WHERE conrelid = 'provider_registrations'::regclass "
                    "AND contype = 'u' AND array_length(conkey, 1) = 1 "
                    "AND conkey[1] = (SELECT attnum FROM pg_attribute "
                    "WHERE attrelid = 'provider_registrations'::regclass "
                    "AND attname = 'user_id')"
                )).scalars().all()
                for conname in legacy:
                    conn.execute(text(
                        f'ALTER TABLE provider_registrations DROP CONSTRAINT "{conname}"'))
                conn.execute(text(
                    'CREATE UNIQUE INDEX IF NOT EXISTS uq_provider_user_type '
                    'ON provider_registrations (user_id, provider_type)'))
                # Phase 4: إلغاء NOT NULL عن أرقام الترخيص اليدوية
                # (طبيب/ممرض بالمستند؛ المنشأة إلزامها خادمي). إضافي
                # قابل للتراجع، بلا حذف أو تعديل أي قيمة قديمة.
                for table in ('provider_registrations', 'doctors',
                              'nurse_profiles'):
                    if inspector.has_table(table):
                        conn.execute(text(
                            f'ALTER TABLE {table} ALTER COLUMN '
                            'license_number DROP NOT NULL'))
        existing = {c['name'] for c in inspector.get_columns('provider_registrations')}
        missing = {k: v for k, v in _LOCATION_COLUMNS.items() if k not in existing}
        if missing:
            is_sqlite = db.engine.dialect.name == 'sqlite'
            with db.engine.begin() as conn:
                for name, ddl in missing.items():
                    if is_sqlite:
                        ddl = ('REAL' if 'PRECISION' in ddl else 'INTEGER' if ddl == 'INTEGER'
                               else ddl if ddl.startswith('VARCHAR') else 'DATETIME')
                        conn.execute(text(
                            f'ALTER TABLE provider_registrations ADD COLUMN {name} {ddl}'))
                    else:
                        conn.execute(text(
                            'ALTER TABLE provider_registrations '
                            f'ADD COLUMN IF NOT EXISTS {name} {ddl}'))
        _location_columns_ready = True
    except Exception:
        # لا نكسر الطلبات: المحاولة التالية تعيد الفحص.
        try:
            db.session.rollback()
        except Exception:
            pass
