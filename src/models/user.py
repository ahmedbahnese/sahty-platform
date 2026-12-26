from flask_sqlalchemy import SQLAlchemy
from datetime import datetime

db = SQLAlchemy()

class User(db.Model):
    """
    نموذج قاعدة البيانات للمستخدمين.
    يمثل جدول المستخدمين في قاعدة البيانات.
    """
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    user_type = db.Column(db.String(50), nullable=False, default='patient')  # patient, doctor, admin, super_admin
    is_active = db.Column(db.Boolean, default=True)
    # كلمة سر مؤقتة عيّنها المدير العام: يجب تغييرها عند أول دخول.
    must_change_password = db.Column(db.Boolean, default=False, nullable=False)
    # حساب Google/Azure فقط: كلمة محلية عشوائية مجهولة لصاحبه.
    has_local_password = db.Column(db.Boolean, nullable=False, default=True, server_default='1')
    # تفضيل المظهر المحفوظ مع الحساب: light/dark/system
    theme_preference = db.Column(db.String(10), nullable=True)
    # صوت رد المساعد المحفوظ مع الحساب (يعمل على الموقع وتليجرام)
    voice_gender = db.Column(db.String(10), nullable=True)
    voice_speed = db.Column(db.Float, nullable=True)
    # اسم المساعد الذي يختاره المستخدم بنفسه (اختياري)
    assistant_name = db.Column(db.String(30), nullable=True)
    # real|directory — حساب الدليل عرض/تواصل فقط، لا دخول (Phase 5)
    account_kind = db.Column(db.String(20), nullable=False,
                             default='real', server_default='real')
    last_login = db.Column(db.DateTime)
    login_count = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def __repr__(self):
        return f'<User {self.email}>'

    def to_dict(self):
        return {
            'id': self.id,
            'username': self.username,
            'email': self.email,
            'user_type': self.user_type,
            'is_active': self.is_active,
            'must_change_password': bool(self.must_change_password),
            'has_local_password': bool(self.has_local_password),
            'theme_preference': getattr(self, 'theme_preference', None),
            'voice_gender': getattr(self, 'voice_gender', None),
            'voice_speed': getattr(self, 'voice_speed', None),
            'assistant_name': getattr(self, 'assistant_name', None),
            'last_login': self.last_login.isoformat() if self.last_login else None,
            'login_count': self.login_count,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


class UserSession(db.Model):
    """جلسة دخول محفوظة في قاعدة البيانات ويمكن إلغاؤها من الخادم."""

    __tablename__ = 'user_sessions'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    jwt_id = db.Column(db.String(128), unique=True, nullable=False, index=True)
    token_hash = db.Column(db.String(128), unique=True, nullable=False, index=True)
    expires_at = db.Column(db.DateTime, nullable=False, index=True)
    revoked_at = db.Column(db.DateTime)
    ip_address = db.Column(db.String(45))
    user_agent = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    last_seen_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    user = db.relationship(
        'User',
        backref=db.backref('sessions', lazy=True, cascade='all, delete-orphan')
    )

    @property
    def is_valid(self):
        return self.revoked_at is None and self.expires_at > datetime.utcnow()


_user_security_columns_ready = False


def ensure_user_security_columns():
    """إضافة عمود إجبار تغيير كلمة السر إن غاب عن قاعدة الإنتاج.

    التطبيق لا يشغّل alembic عند الإقلاع، والنموذج يقرأ العمود في كل
    استعلام مستخدم، لذا يُنشأ مرة واحدة قبل أول طلب API.
    """
    global _user_security_columns_ready
    if _user_security_columns_ready:
        return
    from sqlalchemy import inspect, text

    try:
        inspector = inspect(db.engine)
        if not inspector.has_table('users'):
            _user_security_columns_ready = True
            return
        existing = {c['name'] for c in inspector.get_columns('users')}
        is_sqlite = db.engine.dialect.name == 'sqlite'
        for column, default in (('must_change_password', '0'),
                                ('has_local_password', '1')):
            if column in existing:
                continue
            boolean_default = default if is_sqlite else (
                'TRUE' if default == '1' else 'FALSE')
            ddl = (f'ALTER TABLE users ADD COLUMN {column} '
                   f'BOOLEAN NOT NULL DEFAULT {boolean_default}')
            if not is_sqlite:
                ddl = ddl.replace('ADD COLUMN', 'ADD COLUMN IF NOT EXISTS')
            with db.engine.begin() as conn:
                conn.execute(text(ddl))
        for column, ddl_type in (('theme_preference', 'VARCHAR(10)'),
                                 ('voice_gender', 'VARCHAR(10)'),
                                 ('voice_speed', 'FLOAT'),
                                 ('assistant_name', 'VARCHAR(30)')):
            if column in existing:
                continue
            ddl = f'ALTER TABLE users ADD COLUMN {column} {ddl_type}'
            if not is_sqlite:
                ddl = ddl.replace('ADD COLUMN', 'ADD COLUMN IF NOT EXISTS')
            with db.engine.begin() as conn:
                conn.execute(text(ddl))
        _user_security_columns_ready = True
    except Exception:
        try:
            db.session.rollback()
        except Exception:
            pass
