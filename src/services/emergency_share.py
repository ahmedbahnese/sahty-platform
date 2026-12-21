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
from datetime import datetime

from src.models.user import db
from src.models.emergency import EmergencyShareToken

_table_ready = False

# جيل اشتقاق الرمز. رفعه يبطل كل الروابط الصادرة من الأجيال السابقة
# فورًا لكل المرضى دفعة واحدة، من غير لمس بيانات أي مريض.
SHARE_EPOCH = 2

RENEWAL_NOTICE_TITLE = 'تم تجديد رمز QR كارت الطوارئ'
RENEWAL_NOTICE_MESSAGE = (
    'لحماية ملفك الطبي جدّدنا رمز QR لكل المرضى، فالكارت المطبوع '
    'القديم لم يعد يعمل. افتح بطاقة الطوارئ واطبع كارتًا جديدًا '
    'بالرمز الجديد.')


def ensure_share_table():
    """إنشاء ذاتي آمن (checkfirst) — التطبيق لا يشغّل alembic عند الإقلاع."""
    global _table_ready
    if _table_ready:
        return
    try:
        EmergencyShareToken.__table__.create(db.engine, checkfirst=True)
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


def get_or_create_share(patient_id: int) -> EmergencyShareToken:
    ensure_share_table()
    row = EmergencyShareToken.query.filter_by(patient_id=patient_id).first()
    if row is None:
        row = EmergencyShareToken(patient_id=patient_id, version=1)
        row.token_hash = token_hash(derive_token(patient_id, row.version))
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
        if was_enabled:
            _notify_renewal(patient_id)
            row.renewal_notice = True
        db.session.commit()
    return row


def current_token(row: EmergencyShareToken):
    """الرمز الحالي إن كانت المشاركة مفعّلة، وإلا None."""
    if row is None or row.revoked_at is not None:
        return None
    return derive_token(row.patient_id, row.version)


def rotate_share(row: EmergencyShareToken) -> EmergencyShareToken:
    row.version += 1
    row.token_hash = token_hash(derive_token(row.patient_id, row.version))
    row.revoked_at = None
    row.rotated_at = datetime.utcnow()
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
    row.renewal_notice = False
    db.session.commit()
    return row


def find_share_by_token(token: str):
    """بحث بالتجزئة فقط؛ الملغي والغلط والقديم يرجعان None بنفس الشكل."""
    if not token or len(token) > 128:
        return None
    ensure_share_table()
    row = EmergencyShareToken.query.filter_by(token_hash=token_hash(token)).first()
    if row is None or row.revoked_at is not None:
        return None
    # تحقق ثابت الزمن من أن الرمز هو المشتق الحالي فعلًا. رابط من جيل
    # سابق يفشل هنا فورًا حتى لو لم يُرحَّل سجل صاحبه بعد.
    expected = derive_token(row.patient_id, row.version)
    if not hmac.compare_digest(expected, token):
        return None
    return row
