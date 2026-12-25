"""موافقة الشروط الخادمية (Phase 3 — 2026-12-26).

مصدر الحقيقة الواحد لنسخة الشروط الحالية: الثوابت هنا + نص الأقسام
المشترك ``src/lib/termsSections.json`` الذي ترسمه صفحة الشروط نفسها،
فبصمة النص (body_hash) محسوبة من نفس ما يراه المستخدم.

- ``terms_versions``: كل نسخة منشورة (version + published_at + hash).
  رفع النسخة مستقبلًا = تغيير الثوابت ونص الأقسام؛ تُزرع النسخة
  الجديدة تلقائيًا ويُطلب من الجميع الموافقة عليها من جديد، وتبقى
  موافقات النسخ القديمة كما هي (لا حذف تاريخي).
- ``user_terms_acceptances``: سجل موافقة صريحة لكل (مستخدم، نسخة)
  مرة واحدة فقط: التاريخ وIP وUser-Agent والمصدر — لإثبات الموافقة
  فقط، ومذكور في سياسة الخصوصية.

حسابات الأدوار الإدارية وحسابات الدليل لا تُقفل: يُسجل رضاها
داخليًا بمصدر ``admin_directory_internal`` (قرار أحمد 2026-12-25).

الجدولان يُنشآن ذاتيًا (checkfirst) بنفس نمط المشروع لأن التطبيق لا
يشغّل Alembic عند الإقلاع؛ والهجرة 0015 وملف Supabase SQL يوثّقان
نفس المخطط. على Postgres يُفعَّل RLS بلا أي منح anon/authenticated.
"""
import hashlib
import json
import os
from datetime import datetime

from src.models.user import db

# ── النسخة الحالية الواحدة ──────────────────────────────────────────
CURRENT_TERMS_VERSION = '2026-12-26'
CURRENT_TERMS_PUBLISHED_AT = datetime(2026, 12, 26, 0, 0, 0)

TERMS_SOURCES = (
    'register', 'google', 'legacy_prompt', 'provider',
    'admin_directory_internal',
)

TERMS_REQUIRED_MESSAGE = (
    'لازم توافق على شروط الاستخدام وسياسة الخصوصية (النسخة الحالية) '
    'أولًا عشان تكمل استخدام حسابك.'
)
TERMS_VERSION_MISMATCH_MESSAGE = (
    'نسخة شروط الاستخدام اللي وافقت عليها مش هي النسخة الحالية — '
    'راجع الشروط الحالية ووافق عليها عشان تكمل.'
)

ADMIN_ROLES = ('admin', 'super_admin')
DIRECTORY_EMAIL_SUFFIX = '@sahty.directory'


def terms_body_hash():
    """بصمة نص الشروط المشترك مع صفحة الشروط (نفس الملف)."""
    path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        'lib', 'termsSections.json')
    try:
        with open(path, 'rb') as handle:
            raw = handle.read()
        # تطبيع JSON حتى لا تغيّر المسافات البصمة.
        canonical = json.dumps(
            json.loads(raw.decode('utf-8')),
            ensure_ascii=False, sort_keys=True,
            separators=(',', ':')).encode('utf-8')
    except Exception:
        canonical = (
            f'{CURRENT_TERMS_VERSION}|'
            f'{CURRENT_TERMS_PUBLISHED_AT.isoformat()}').encode('utf-8')
    return hashlib.sha256(canonical).hexdigest()


def current_terms_payload():
    return {
        'version': CURRENT_TERMS_VERSION,
        'published_at': CURRENT_TERMS_PUBLISHED_AT.isoformat() + 'Z',
        'body_hash': terms_body_hash(),
        'terms_url': '/terms',
        'privacy_url': '/privacy',
    }


class TermsVersion(db.Model):
    __tablename__ = 'terms_versions'

    version = db.Column(db.String(40), primary_key=True)
    published_at = db.Column(db.DateTime, nullable=False)
    body_hash = db.Column(db.String(64), nullable=False)
    created_at = db.Column(
        db.DateTime, default=datetime.utcnow, nullable=False)


class UserTermsAcceptance(db.Model):
    __tablename__ = 'user_terms_acceptances'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey('users.id', ondelete='CASCADE'),
        nullable=False, index=True)
    version = db.Column(
        db.String(40),
        db.ForeignKey('terms_versions.version'),
        nullable=False, index=True)
    accepted_at = db.Column(
        db.DateTime, default=datetime.utcnow, nullable=False)
    # لإثبات الموافقة فقط (مذكور في الخصوصية) — قد يغيب داخليًا.
    ip_address = db.Column(db.String(45))
    user_agent = db.Column(db.Text)
    source = db.Column(db.String(40), nullable=False)

    __table_args__ = (
        db.UniqueConstraint(
            'user_id', 'version',
            name='uq_user_terms_acceptance_user_version'),
        db.CheckConstraint(
            "source IN ('register', 'google', 'legacy_prompt', "
            "'provider', 'admin_directory_internal')",
            name='ck_user_terms_acceptance_source'),
    )

    def to_dict(self):
        """بلا IP/User-Agent — لا تُعرض بيانات الإثبات للعميل."""
        return {
            'version': self.version,
            'accepted_at': (self.accepted_at.isoformat()
                            if self.accepted_at else None),
            'source': self.source,
        }


_ensured_engines = set()


def _seed_current_version():
    """زرع صف النسخة الحالية إن غاب (إضافي، آمن للتكرار، بلا commit
    لمعاملة المستدعي — معاملة محرك مستقلة)."""
    from sqlalchemy import text
    is_sqlite = db.engine.dialect.name == 'sqlite'
    verb = 'INSERT OR IGNORE' if is_sqlite else 'INSERT'
    suffix = '' if is_sqlite else ' ON CONFLICT (version) DO NOTHING'
    with db.engine.begin() as conn:
        conn.execute(text(
            f'{verb} INTO terms_versions '
            '(version, published_at, body_hash, created_at) '
            'VALUES (:version, :published_at, :body_hash, :created_at)'
            f'{suffix}'),
            {
                'version': CURRENT_TERMS_VERSION,
                'published_at': CURRENT_TERMS_PUBLISHED_AT,
                'body_hash': terms_body_hash(),
                'created_at': datetime.utcnow(),
            })


def _backfill_internal_acceptances():
    """تسجيل داخلي لحسابات الإدارة والدليل القائمة بلا موافقة على
    النسخة الحالية — لا تُقفل أبدًا (قرار أحمد). إضافي فقط."""
    from sqlalchemy import text
    is_sqlite = db.engine.dialect.name == 'sqlite'
    verb = 'INSERT OR IGNORE' if is_sqlite else 'INSERT'
    suffix = ('' if is_sqlite else
              ' ON CONFLICT (user_id, version) DO NOTHING')
    like = "email LIKE '%@sahty.directory'" if is_sqlite else \
        "lower(email) LIKE '%@sahty.directory'"
    with db.engine.begin() as conn:
        conn.execute(text(
            f'{verb} INTO user_terms_acceptances '
            '(user_id, version, accepted_at, ip_address, user_agent, '
            'source) '
            'SELECT id, :version, :accepted_at, NULL, NULL, '
            "'admin_directory_internal' FROM users "
            f"WHERE user_type IN ('admin', 'super_admin') OR {like}"
            f'{suffix}'),
            {
                'version': CURRENT_TERMS_VERSION,
                'accepted_at': datetime.utcnow(),
            })


def _ensure_terms_rls():
    """RLS مفعّل وبلا منح anon/authenticated على جدولَي الشروط."""
    if db.engine.dialect.name != 'postgresql':
        return
    from sqlalchemy import text
    for table in ('terms_versions', 'user_terms_acceptances'):
        for statement in (
            f'ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY',
            f'REVOKE ALL ON TABLE public.{table} FROM anon',
            f'REVOKE ALL ON TABLE public.{table} FROM authenticated',
        ):
            try:
                with db.engine.begin() as conn:
                    conn.execute(text(statement))
            except Exception:
                pass


def ensure_terms_tables():
    """إنشاء ذاتي آمن (checkfirst) + زرع النسخة + RLS + تسجيل داخلي،
    مرة واحدة لكل محرك بنفس نمط المشروع."""
    try:
        engine_key = id(db.engine)
    except Exception:
        return
    if engine_key in _ensured_engines:
        return
    try:
        TermsVersion.__table__.create(db.engine, checkfirst=True)
        UserTermsAcceptance.__table__.create(db.engine, checkfirst=True)
        _seed_current_version()
        _ensure_terms_rls()
        _backfill_internal_acceptances()
        _ensured_engines.add(engine_key)
    except Exception:
        try:
            db.session.rollback()
        except Exception:
            pass


def is_terms_exempt(user):
    """إدارة/دليل: لا قفل أبدًا، والرضا يُسجل داخليًا."""
    if user is None:
        return False
    if getattr(user, 'user_type', None) in ADMIN_ROLES:
        return True
    email = (getattr(user, 'email', '') or '').strip().lower()
    if email.endswith(DIRECTORY_EMAIL_SUFFIX):
        return True
    if getattr(user, 'user_type', None) != 'doctor':
        return False
    # طبيب دليل بترخيص DIR-* وبريد دليل حتى لو اختلف بريد الحساب.
    try:
        from src.models.doctor import Doctor
        doctor = Doctor.query.filter_by(user_id=user.id).first()
        if doctor is not None:
            return (
                (doctor.license_number or '').startswith('DIR-')
                and (doctor.email or '').strip().lower()
                .endswith(DIRECTORY_EMAIL_SUFFIX))
    except Exception:
        try:
            db.session.rollback()
        except Exception:
            pass
    return False


def acceptance_for(user_id, version=None):
    ensure_terms_tables()
    return UserTermsAcceptance.query.filter_by(
        user_id=user_id,
        version=version or CURRENT_TERMS_VERSION).first()


def has_accepted_current(user):
    if user is None:
        return False
    if is_terms_exempt(user):
        return True
    try:
        return acceptance_for(user.id) is not None
    except Exception:
        try:
            db.session.rollback()
        except Exception:
            pass
        # فشل قراءة سجل الموافقة لا يفتح الاستخدام الكامل صامتًا؛
        # مسارات الشروط/الموافقة/الخروج تبقى متاحة من البوابة.
        return False


def terms_required_for(user):
    return user is not None and not has_accepted_current(user)


def terms_status_payload(user):
    exempt = is_terms_exempt(user) if user is not None else False
    if user is None:
        accepted = False
    elif exempt:
        accepted = True
    else:
        try:
            accepted = acceptance_for(user.id) is not None
        except Exception:
            try:
                db.session.rollback()
            except Exception:
                pass
            accepted = False
    return {
        'version': CURRENT_TERMS_VERSION,
        'published_at': CURRENT_TERMS_PUBLISHED_AT.isoformat() + 'Z',
        'accepted': accepted,
        'required': bool(user is not None and not accepted),
        'exempt': exempt,
    }


def is_current_terms_version(value):
    return (
        isinstance(value, str)
        and value.strip() == CURRENT_TERMS_VERSION)


def record_acceptance(user, source, ip_address=None, user_agent=None,
                      version=None):
    """تسجيل موافقة مرة واحدة لكل (مستخدم، نسخة) — بلا commit؛
    المستدعي يلتزم. التكرار يعيد الصف القائم ولا ينشئ ثانيًا."""
    ensure_terms_tables()
    version = version or CURRENT_TERMS_VERSION
    if version == CURRENT_TERMS_VERSION and db.session.get(
            TermsVersion, version) is None:
        # نسخة مستقبلية مرفوعة بالثوابت تُزرع قبل ربط الموافقة بها،
        # داخل معاملة المستدعي نفسها حتى لا يُلتزم شيء قبل اكتماله.
        db.session.add(TermsVersion(
            version=version,
            published_at=CURRENT_TERMS_PUBLISHED_AT,
            body_hash=terms_body_hash(),
        ))
        db.session.flush()
    existing = UserTermsAcceptance.query.filter_by(
        user_id=user.id, version=version).first()
    if existing is not None:
        return existing
    if source not in TERMS_SOURCES:
        source = 'legacy_prompt'
    row = UserTermsAcceptance(
        user_id=user.id,
        version=version,
        accepted_at=datetime.utcnow(),
        ip_address=(str(ip_address)[:45] if ip_address else None),
        user_agent=(str(user_agent)[:1000] if user_agent else None),
        source=source,
    )
    db.session.add(row)
    db.session.flush()
    return row


def record_internal_acceptance(user):
    """رضا داخلي لحساب إدارة/دليل إن غاب — بلا commit."""
    if user is None or not is_terms_exempt(user):
        return None
    try:
        return record_acceptance(user, 'admin_directory_internal')
    except Exception:
        try:
            db.session.rollback()
        except Exception:
            pass
        return None
