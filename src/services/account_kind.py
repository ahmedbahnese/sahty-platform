"""حسابات الدليل (Phase 5 — بند 8).

علم صريح ``users.account_kind='directory'`` لأطباء الدليل المزروعين
(ترخيص DIR-* + بريد @sahty.directory): يظهرون للعرض والتواصل فقط،
ولا يدخلون ولا يستعيدون كلمة سر ولا يُربطون بـ OAuth ولا تُصدر لهم
جلسة — نهائيًا (قرار أحمد 2026-12-25)، مع بقاء العرض العام كما هو.
حساب تبيّن أنه حقيقي لا يُحوَّل إلا بقرار موثق (تغيير العلم يدويًا
من الإدارة/قاعدة البيانات) — لا استثناء تلقائي في الكود.

العمود إضافي قابل للتراجع ويُنشأ ذاتيًا بنفس نمط المشروع (لا Alembic
عند الإقلاع)؛ SQL موثق في Alembic 0017 وSupabase migration. التعبئة
الرجعية لا تحذف ولا تغيّر كلمات سر: تعلّم الحسابات المطابقة وتلغي
جلساتها القائمة إن وُجدت.
"""
from src.models.user import db

DIRECTORY_EMAIL_SUFFIX = '@sahty.directory'
DIRECTORY_BLOCK_MESSAGE = (
    'هذا حساب دليل للعرض والتواصل فقط على صحتي — لا يمكن تسجيل '
    'الدخول أو استعادة كلمة المرور به. لو أنت صاحب العيادة فعلًا، '
    'سجّل حساب طبيب جديدًا بمستنداتك ليُعتمد.')
DIRECTORY_BLOCK_CODE = 'DIRECTORY_ACCOUNT'

_ensured_engines = set()


def is_directory_email(email):
    return (email or '').strip().lower().endswith(
        DIRECTORY_EMAIL_SUFFIX)


def is_directory_account(user):
    """علم صريح أو بصمة دليل قائمة (بريد/ترخيص) — أيٌّ منها يكفي."""
    if user is None:
        return False
    if getattr(user, 'account_kind', None) == 'directory':
        return True
    if is_directory_email(getattr(user, 'email', '')):
        return True
    if getattr(user, 'user_type', None) != 'doctor':
        return False
    try:
        from src.models.doctor import Doctor
        doctor = Doctor.query.filter_by(user_id=user.id).first()
        return bool(doctor) and (
            (doctor.license_number or '').startswith('DIR-')
            and is_directory_email(doctor.email))
    except Exception:
        try:
            db.session.rollback()
        except Exception:
            pass
        return False


def directory_block_response():
    from flask import jsonify
    return jsonify({
        'message': DIRECTORY_BLOCK_MESSAGE,
        'code': DIRECTORY_BLOCK_CODE,
        'directory_account': True,
    }), 403


def ensure_account_kind():
    """إضافة العمود + تعبئة رجعية + إلغاء جلسات الدليل، مرة لكل محرك."""
    try:
        engine_key = id(db.engine)
    except Exception:
        return
    if engine_key in _ensured_engines:
        return
    from sqlalchemy import inspect, text
    try:
        inspector = inspect(db.engine)
        if not inspector.has_table('users'):
            _ensured_engines.add(engine_key)
            return
        existing = {c['name'] for c in inspector.get_columns('users')}
        is_sqlite = db.engine.dialect.name == 'sqlite'
        if 'account_kind' not in existing:
            ddl = ("ALTER TABLE users ADD COLUMN account_kind "
                   "VARCHAR(20) NOT NULL DEFAULT 'real'")
            if not is_sqlite:
                ddl = ddl.replace('ADD COLUMN',
                                  'ADD COLUMN IF NOT EXISTS')
            with db.engine.begin() as conn:
                conn.execute(text(ddl))
        like = ("email LIKE '%@sahty.directory'" if is_sqlite else
                "lower(email) LIKE '%@sahty.directory'")
        doc_like = ("email LIKE '%@sahty.directory'" if is_sqlite else
                    "lower(email) LIKE '%@sahty.directory'")
        with db.engine.begin() as conn:
            conn.execute(text(
                "UPDATE users SET account_kind='directory' "
                "WHERE account_kind <> 'directory' AND ("
                f"{like} OR id IN (SELECT user_id FROM doctors "
                "WHERE license_number LIKE 'DIR-%' AND "
                f"{doc_like}))")) \
                if inspector.has_table('doctors') else conn.execute(
                text(
                    "UPDATE users SET account_kind='directory' "
                    "WHERE account_kind <> 'directory' AND "
                    f"{like}"))
            if inspector.has_table('user_sessions'):
                conn.execute(text(
                    'UPDATE user_sessions SET revoked_at='
                    'CURRENT_TIMESTAMP WHERE revoked_at IS NULL '
                    'AND user_id IN (SELECT id FROM users WHERE '
                    "account_kind='directory')"))
        _ensured_engines.add(engine_key)
    except Exception:
        try:
            db.session.rollback()
        except Exception:
            pass
