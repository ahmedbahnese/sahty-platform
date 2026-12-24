"""رمز مشاركة كارت الطوارئ: QR يفتح الملف الطبي الشامل للقراءة فقط.

الرمز نفسه لا يُحفظ في قاعدة البيانات أبدًا — يُشتق لحظيًا بـ HMAC
بمفتاح الخادم من (جيل الاشتقاق، patient_id, version)، ولا يُحفظ إلا
تجزئته SHA-256. بذلك يمكن إعادة بناء نفس QR للمريض عند كل فتح، ويبطل
فورًا عند التجديد (version+1) أو الإلغاء، وتسريب قاعدة البيانات وحده
لا يكشف أي رابط صالح.

التجديد الشامل 2026-12-21 (بموافقة أحمد): رُفع جيل الاشتقاق إلى 2 لأن
روابط الجيل الأول سبق إرسالها لخدمة QR خارجية قبل توليدها محليًا.
أي رابط قديم يبطل فورًا عند النشر حتى قبل أن يفتح صاحبه بطاقته، لأن
التحقق يقارن الرمز المقدَّم بالمشتق الحالي من الجيل الجديد. وعند أول
فتح للبطاقة أو الإعدادات أو التقرير يُحدَّث سجل المريض لرمز جديد
محلي التوليد ويصله إشعار داخل الموقع بطباعة كارت جديد — مرة واحدة
فقط، بلا أي بيانات طبية في الإشعار.
"""
import base64
import hashlib
import hmac
import os
from datetime import datetime, timedelta

from src.models.user import db
from src.models.emergency import EmergencyShareAccessLog, EmergencyShareToken

_table_ready = False

# جيل اشتقاق الرمز. رفعه يبطل كل الروابط الصادرة من الأجيال السابقة
# فورًا لكل المرضى دفعة واحدة، من غير لمس بيانات أي مريض.
SHARE_EPOCH = 2

# صلاحية رمز QR: 180 يومًا من الإنشاء/التجديد/التمديد. المالك يمدّد
# من بطاقة الطوارئ أو الإعدادات دون تغيير الرمز (الكارت المطبوع يبقى
# يعمل)، أو يجدّد الرمز فيبطل القديم فورًا كما كان.
SHARE_VALIDITY_DAYS = 180

# مهلة معلنة للبطاقات القائمة قبل ميزة الانتهاء (expires_at فارغ):
# تعمل كما هي حتى هذا التاريخ (90 يومًا من نشر الميزة 2026-12-24)
# ويصل صاحبها إشعار داخل الموقع مرة واحدة وتظهر المهلة في بطاقته
# وإعداداته، وبعدها لا يفتح الكارت الملف حتى يمدّد المالك الصلاحية.
LEGACY_GRACE_UNTIL = datetime(2027, 3, 24)

EXPIRY_NOTICE_TITLE = 'صلاحية رمز QR كارت الطوارئ'
EXPIRY_NOTICE_MESSAGE = (
    'لحماية ملفك الطبي أصبح لرمز QR كارت الطوارئ تاريخ انتهاء. '
    'كارتك الحالي يعمل كما هو حتى 2027-03-24، وبعدها لن يفتح '
    'الملف حتى تمدّد الصلاحية من بطاقة الطوارئ — التمديد لا '
    'يغيّر الكارت المطبوع.')

RENEWAL_NOTICE_TITLE = 'تم تجديد رمز QR كارت الطوارئ'
RENEWAL_NOTICE_MESSAGE = (
    'لحماية ملفك الطبي جدّدنا رمز QR لكل المرضى، فالكارت المطبوع '
    'القديم لم يعد يعمل. افتح بطاقة الطوارئ واطبع كارتًا جديدًا '
    'بالرمز الجديد.')


def ensure_share_table():
    """إنشاء ذاتي آمن (checkfirst) — التطبيق لا يشغّل alembic عند الإقلاع.

    يضيف أعمدة الانتهاء للجدول القائم وينشئ جدول سجل الوصول، ويفعّل
    RLS على الجدولين في Postgres (بلا منح) حتى لا تنكسر حماية 120/120.
    """
    global _table_ready
    if _table_ready:
        return
    try:
        EmergencyShareToken.__table__.create(db.engine, checkfirst=True)
        EmergencyShareAccessLog.__table__.create(db.engine, checkfirst=True)
        from sqlalchemy import inspect, text
        inspector = inspect(db.engine)
        existing = {c['name'] for c in
                    inspector.get_columns('emergency_share_tokens')}
        is_sqlite = db.engine.dialect.name == 'sqlite'
        for name, ddl in (('expires_at', 'TIMESTAMP'),
                          ('expiry_notice_sent',
                           'BOOLEAN DEFAULT FALSE')):
            if name in existing:
                continue
            use_ddl = ddl
            if is_sqlite:
                use_ddl = (ddl.replace('TIMESTAMP', 'DATETIME')
                           .replace('BOOLEAN DEFAULT FALSE',
                                    'BOOLEAN DEFAULT 0'))
            try:
                with db.engine.begin() as conn:
                    conn.execute(text(
                        'ALTER TABLE emergency_share_tokens '
                        f'ADD COLUMN {name} {use_ddl}'))
            except Exception:
                pass
        if db.engine.dialect.name == 'postgresql':
            for table in ('emergency_share_tokens',
                          'emergency_share_access_logs'):
                try:
                    with db.engine.begin() as conn:
                        conn.execute(text(
                            f'ALTER TABLE {table} '
                            'ENABLE ROW LEVEL SECURITY'))
                except Exception:
                    pass
        _table_ready = True
    except Exception:
        try:
            db.session.rollback()
        except Exception:
            pass


def _secret() -> bytes:
    secret = os.environ.get('JWT_SECRET') or os.environ.get('SESSION_SECRET') or ''
    return secret.encode('utf-8')


def derive_token(patient_id: int, version: int) -> str:
    digest = hmac.new(
        _secret(),
        f'sahty-emergency-share:v{SHARE_EPOCH}:{patient_id}:{version}'
        .encode('utf-8'),
        hashlib.sha256,
    ).digest()
    return base64.urlsafe_b64encode(digest).decode('ascii').rstrip('=')


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


def _notify_renewal(patient_id: int):
    """إشعار داخل الموقع مرة واحدة عند ترحيل سجل قديم للجيل الجديد.

    لا يحمل أي بيانات طبية ولا الرمز نفسه، والضغط عليه يفتح صفحة
    الطوارئ حيث البطاقة الجديدة وزر الطباعة.
    """
    from src.models.notification import Notification
    from src.models.patient import Patient
    patient = db.session.get(Patient, patient_id)
    if patient is None or not patient.user_id:
        return
    db.session.add(Notification(
        user_id=patient.user_id,
        title=RENEWAL_NOTICE_TITLE,
        message=RENEWAL_NOTICE_MESSAGE,
        type='emergency',
        reference_type='emergency',
        reference_id=None,
    ))


def effective_expiry(row):
    """تاريخ الانتهاء الفعلي: المسجل، أو مهلة البطاقات القائمة."""
    return row.expires_at or LEGACY_GRACE_UNTIL


def is_expired(row, now=None):
    return effective_expiry(row) <= (now or datetime.utcnow())


def _fresh_expiry(now=None):
    return (now or datetime.utcnow()) + timedelta(
        days=SHARE_VALIDITY_DAYS)


def record_access(patient_id, event_type):
    """سجل وصول: وقت ونوع حدث فقط — بلا رمز/IP/بيانات طبية.

    فشل التسجيل لا يمنع فتح ملف الطوارئ ولا يغيّر رد الرفض الآمن.
    """
    try:
        ensure_share_table()
        db.session.add(EmergencyShareAccessLog(
            patient_id=patient_id, event_type=event_type))
        db.session.commit()
    except Exception:
        try:
            db.session.rollback()
        except Exception:
            pass


def recent_access(patient_id, limit=50):
    ensure_share_table()
    rows = (EmergencyShareAccessLog.query
            .filter_by(patient_id=patient_id)
            .order_by(EmergencyShareAccessLog.created_at.desc(),
                      EmergencyShareAccessLog.id.desc())
            .limit(limit).all())
    return [{'event_type': r.event_type,
             'created_at': r.created_at.isoformat() + 'Z'
             if r.created_at else None} for r in rows]


def share_state(row):
    """حالة المشاركة للمالك: مفعّلة/ملغاة/منتهية وتاريخ الانتهاء."""
    expired = is_expired(row)
    return {
        'enabled': row.revoked_at is None and not expired,
        'revoked': row.revoked_at is not None,
        'expired': expired and row.revoked_at is None,
        'expires_at': effective_expiry(row).isoformat() + 'Z',
        'validity_days': SHARE_VALIDITY_DAYS,
    }


def _notify_expiry_grace(patient_id):
    """إشعار المهلة المعلنة مرة واحدة — بلا بيانات طبية ولا رمز."""
    from src.models.notification import Notification
    from src.models.patient import Patient
    patient = db.session.get(Patient, patient_id)
    if patient is None or not patient.user_id:
        return
    db.session.add(Notification(
        user_id=patient.user_id,
        title=EXPIRY_NOTICE_TITLE,
        message=EXPIRY_NOTICE_MESSAGE,
        type='emergency',
        reference_type='emergency',
        reference_id=None,
    ))


def get_or_create_share(patient_id: int) -> EmergencyShareToken:
    ensure_share_table()
    row = EmergencyShareToken.query.filter_by(patient_id=patient_id).first()
    if row is None:
        row = EmergencyShareToken(patient_id=patient_id, version=1)
        row.token_hash = token_hash(derive_token(patient_id, row.version))
        row.expires_at = _fresh_expiry()
        row.expiry_notice_sent = True
        row.renewal_notice = False
        db.session.add(row)
        db.session.commit()
        return row

    row.renewal_notice = False
    expected_hash = token_hash(derive_token(patient_id, row.version))
    if not hmac.compare_digest(row.token_hash or '', expected_hash):
        # سجل من جيل اشتقاق سابق (أو مفتاح خادم تغيّر): رابطه القديم
        # باطل أصلًا منذ رفع الجيل، والآن نرحّله لرمز جديد صالح.
        # رفع النسخة أيضًا حتى لا يعود أي رمز سابق عند إعادة التفعيل.
        was_enabled = row.revoked_at is None
        row.version += 1
        row.token_hash = token_hash(derive_token(patient_id, row.version))
        row.rotated_at = datetime.utcnow()
        row.expires_at = _fresh_expiry()
        row.expiry_notice_sent = True
        if was_enabled:
            _notify_renewal(patient_id)
            row.renewal_notice = True
        db.session.commit()
        return row
    if row.expires_at is None:
        # بطاقة قائمة قبل ميزة الانتهاء: مهلة معلنة ثابتة لا انتهاء
        # فوري، وإشعار مرة واحدة لصاحبها إن كانت مفعّلة.
        row.expires_at = LEGACY_GRACE_UNTIL
        if row.revoked_at is None and not row.expiry_notice_sent:
            _notify_expiry_grace(patient_id)
        row.expiry_notice_sent = True
        db.session.commit()
    return row


def current_token(row: EmergencyShareToken):
    """الرمز الحالي إن كانت المشاركة مفعّلة، وإلا None."""
    if row is None or row.revoked_at is not None or is_expired(row):
        return None
    return derive_token(row.patient_id, row.version)


def rotate_share(row: EmergencyShareToken) -> EmergencyShareToken:
    row.version += 1
    row.token_hash = token_hash(derive_token(row.patient_id, row.version))
    row.revoked_at = None
    row.rotated_at = datetime.utcnow()
    row.expires_at = _fresh_expiry()
    row.expiry_notice_sent = True
    row.renewal_notice = False
    db.session.commit()
    return row


def revoke_share(row: EmergencyShareToken) -> EmergencyShareToken:
    # رفع النسخة أيضًا حتى لا يعود الرمز القديم عند إعادة التفعيل.
    row.version += 1
    row.token_hash = token_hash(derive_token(row.patient_id, row.version))
    row.revoked_at = datetime.utcnow()
    row.renewal_notice = False
    db.session.commit()
    return row


def enable_share(row: EmergencyShareToken) -> EmergencyShareToken:
    row.revoked_at = None
    row.rotated_at = datetime.utcnow()
    row.expires_at = _fresh_expiry()
    row.expiry_notice_sent = True
    row.renewal_notice = False
    db.session.commit()
    return row


def renew_share(row: EmergencyShareToken):
    """تمديد الصلاحية من المالك دون تغيير الرمز — الكارت المطبوع
    يبقى يعمل. الملغاة لا تُمدَّد ولا تُفعَّل بالتمديد (يرجع None)."""
    if row.revoked_at is not None:
        return None
    row.expires_at = _fresh_expiry()
    row.expiry_notice_sent = True
    row.renewal_notice = False
    db.session.commit()
    return row


def find_share_by_token(token: str):
    """بحث بالتجزئة فقط؛ الملغي والغلط والقديم يرجعان None بنفس الشكل."""
    if not token or len(token) > 128:
        return None
    ensure_share_table()
    row = EmergencyShareToken.query.filter_by(token_hash=token_hash(token)).first()
    if row is None:
        return None
    # تحقق ثابت الزمن من أن الرمز هو المشتق الحالي فعلًا. رابط من جيل
    # سابق يفشل هنا فورًا حتى لو لم يُرحَّل سجل صاحبه بعد.
    expected = derive_token(row.patient_id, row.version)
    if not hmac.compare_digest(expected, token):
        return None
    # الرد للخارج واحد آمن في كل رفض؛ السجل للمالك وقت/نوع فقط.
    if row.revoked_at is not None:
        record_access(row.patient_id, 'denied_revoked')
        return None
    if is_expired(row):
        record_access(row.patient_id, 'denied_expired')
        return None
    record_access(row.patient_id, 'viewed')
    return row
