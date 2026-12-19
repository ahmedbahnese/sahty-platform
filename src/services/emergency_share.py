"""رمز مشاركة كارت الطوارئ: QR يفتح ملخص الملف الطبي للقراءة فقط.

الرمز نفسه لا يُحفظ في قاعدة البيانات أبدًا — يُشتق لحظيًا بـ HMAC
بمفتاح الخادم من (patient_id, version)، ولا يُحفظ إلا تجزئته SHA-256.
بذلك يمكن إعادة بناء نفس QR للمريض عند كل فتح، ويبطل فورًا عند
التجديد (version+1) أو الإلغاء، وتسريب قاعدة البيانات وحده لا يكشف
أي رابط صالح.
"""
import base64
import hashlib
import hmac
import os
from datetime import datetime

from src.models.user import db
from src.models.emergency import EmergencyShareToken

_table_ready = False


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
        f'sahty-emergency-share:{patient_id}:{version}'.encode('utf-8'),
        hashlib.sha256,
    ).digest()
    return base64.urlsafe_b64encode(digest).decode('ascii').rstrip('=')


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


def get_or_create_share(patient_id: int) -> EmergencyShareToken:
    ensure_share_table()
    row = EmergencyShareToken.query.filter_by(patient_id=patient_id).first()
    if row is None:
        row = EmergencyShareToken(patient_id=patient_id, version=1)
        row.token_hash = token_hash(derive_token(patient_id, row.version))
        db.session.add(row)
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
    db.session.commit()
    return row


def revoke_share(row: EmergencyShareToken) -> EmergencyShareToken:
    # رفع النسخة أيضًا حتى لا يعود الرمز القديم عند إعادة التفعيل.
    row.version += 1
    row.token_hash = token_hash(derive_token(row.patient_id, row.version))
    row.revoked_at = datetime.utcnow()
    db.session.commit()
    return row


def enable_share(row: EmergencyShareToken) -> EmergencyShareToken:
    row.revoked_at = None
    row.rotated_at = datetime.utcnow()
    db.session.commit()
    return row


def find_share_by_token(token: str):
    """بحث بالتجزئة فقط؛ الملغي والغلط يرجعان None بنفس الشكل."""
    if not token or len(token) > 128:
        return None
    ensure_share_table()
    row = EmergencyShareToken.query.filter_by(token_hash=token_hash(token)).first()
    if row is None or row.revoked_at is not None:
        return None
    # تحقق ثابت الزمن من أن الرمز هو المشتق الحالي فعلًا.
    expected = derive_token(row.patient_id, row.version)
    if not hmac.compare_digest(expected, token):
        return None
    return row
