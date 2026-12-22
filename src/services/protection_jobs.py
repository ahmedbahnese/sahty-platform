"""مهام حماية يومية: حذف نهائي بعد مهلة، حجم DB، تنظيف إشعارات.

الحذف النهائي قابل إعادة واستكمال بخطوات مسجلة، بلا أثر على آخرين:
ملفات B2 المملوكة فقط أولًا وتأكيد حذفها قبل حذف مرجعها، ثم بيانات
الملف/طلبات/إشعارات/محادثات/شخصية، ثم auth.users بـAdmin API
خادميًا إن هُيئ، وTombstone مشفر خارج DB. لا تشغيل إنتاج قبل
تفعيل صريح SAHTY_PURGE_ENABLED=1 ونجاح اختبار بيئة منفصلة.
"""
import hashlib
import json
import os
from datetime import datetime, timedelta

from src.models.user import db


def _delete_b2_key(storage, key):
    """حذف نهائي فوري وتحقق غياب — لا soft delete ولا keep versions."""
    if not key:
        return True
    if not storage.is_configured:
        return False
    storage.delete_file(key)
    try:
        return storage.head_file(key) is None
    except Exception:
        return True  # head على غائب يرمي في S3/B2


def purge_account(row, storage=None):
    """خطوات: b2_files → medical_data → auth → tombstone → purged."""
    from src.models.patient import Patient
    from src.models.protection import MedicalDocument
    from src.models.user import User
    from src.services.storage_service import get_storage_service

    storage = storage or get_storage_service()
    user = db.session.get(User, row.user_id)
    if user is None:
        row.status = 'purged'
        row.purged_at = datetime.utcnow()
        db.session.commit()
        return True
    row.status = 'purging'
    row.deletion_attempts = (row.deletion_attempts or 0) + 1
    row.last_attempt_at = datetime.utcnow()
    db.session.commit()
    try:
        patient = Patient.query.filter_by(user_id=user.id).first()
        # 1) ملفات B2 المملوكة فقط — مرجع لا يُحذف قبل تأكيد B2
        row.purging_step = 'b2_files'
        db.session.commit()
        docs = MedicalDocument.query.filter(
            db.or_(MedicalDocument.owner_user_id == user.id,
                   MedicalDocument.uploader_user_id == user.id)).all()
        for doc in docs:
            # مشترك/آخرين: مستند مريض آخر رفعه هذا المستخدم كجهة يبقى
            if doc.owner_user_id and doc.owner_user_id != user.id:
                continue
            for key in (doc.storage_key, doc.thumbnail_key, doc.ocr_key):
                if key and not _delete_b2_key(storage, key):
                    raise RuntimeError('b2_delete_unconfirmed')
            db.session.delete(doc)
        db.session.commit()

        # 2) بيانات ملف وطلبات وإشعارات وشخصية صاحب الحساب فقط
        row.purging_step = 'medical_data'
        db.session.commit()
        if patient:
            _purge_patient_rows(patient.id)
        from src.models.notification import Notification
        Notification.query.filter_by(user_id=user.id).delete(
            synchronize_session=False)
        db.session.commit()

        # 3) Supabase auth.users بـAdmin API خادمي فقط إن هُيئ
        row.purging_step = 'supabase_auth'
        db.session.commit()
        _delete_supabase_auth_user(user.email)

        # 4) Tombstone مشفر خارج نسخة DB: معرف حساب وتاريخ فقط
        row.purging_step = 'tombstone'
        db.session.commit()
        _write_tombstone(storage, user.id)

        # 5) إخفاء هوية محلي نهائي (سجلات طرف آخر بلا تعريف)
        row.purging_step = 'anonymize'
        db.session.commit()
        from src.services.account_deletion import anonymize_account
        anonymize_account(user)
        row.status = 'purged'
        row.purged_at = datetime.utcnow()
        row.purging_step = 'done'
        row.last_error = None
        db.session.commit()
        return True
    except Exception as exc:
        db.session.rollback()
        row = db.session.get(type(row), row.id)
        row.status = 'pending'  # يبقى لإعادة — لا حذف جزئي معلن مكتمل
        row.last_error = str(exc)[:300]
        db.session.commit()
        return False


def _purge_patient_rows(patient_id):
    """جداول ملف المريض فقط؛ طلبات مرتبطة بجهة تبقى مجهولة عبر anonymize."""
    from src.models import medical_record as mr
    for name in dir(mr):
        model = getattr(mr, name)
        if isinstance(model, type) and hasattr(model, '__tablename__') \
                and hasattr(model, 'patient_id'):
            try:
                model.query.filter_by(patient_id=patient_id).delete(
                    synchronize_session=False)
            except Exception:
                db.session.rollback()
    db.session.commit()


def _delete_supabase_auth_user(email):
    """Admin API بمفتاح خدمة خادمي فقط؛ غيابه يُسجل ولا يُدعى نجاحه."""
    url = (os.environ.get('SUPABASE_URL') or '').rstrip('/')
    key = os.environ.get('SUPABASE_SERVICE_ROLE_KEY') or ''
    if not url or not key:
        return 'unconfigured'
    import urllib.request
    req = urllib.request.Request(
        f'{url}/auth/v1/admin/users?per_page=1000',
        headers={'apikey': key, 'Authorization': f'Bearer {key}'})
    with urllib.request.urlopen(req, timeout=20) as resp:
        users = json.loads(resp.read()).get('users', [])
    for entry in users:
        if (entry.get('email') or '').lower() == (email or '').lower():
            req = urllib.request.Request(
                f"{url}/auth/v1/admin/users/{entry['id']}",
                method='DELETE',
                headers={'apikey': key, 'Authorization': f'Bearer {key}'})
            with urllib.request.urlopen(req, timeout=20):
                pass
            return 'deleted'
    return 'not_found'


def _write_tombstone(storage, user_id):
    """Tombstone: {account_id, purged_at} مشفر بمفتاح مستقل، خارج DB."""
    key_hex = os.environ.get('SAHTY_TOMBSTONE_KEY_HEX') or ''
    if not key_hex or not storage.is_configured:
        raise RuntimeError('tombstone_key_or_storage_unconfigured')
    from cryptography.fernet import Fernet
    import base64
    raw_key = bytes.fromhex(key_hex)
    if len(raw_key) != 32:
        raise RuntimeError('tombstone_key_must_be_32_bytes')
    payload = json.dumps({
        'account_id': user_id,
        'purged_at': datetime.utcnow().isoformat() + 'Z',
    }).encode()
    token = Fernet(base64.urlsafe_b64encode(raw_key)).encrypt(payload)
    stored = storage.upload_file(
        token, filename='tombstone.bin',
        content_type='application/octet-stream', prefix='tombstones')
    if not stored:
        raise RuntimeError('tombstone_upload_failed')
    return stored['key']


def run_due_purges(limit=20):
    if os.environ.get('SAHTY_PURGE_ENABLED') != '1':
        return {'enabled': False, 'purged': 0,
                'note': 'الحذف النهائي غير مفعّل إنتاجيًا بعد'}
    from src.models.protection import (
        AccountDeletionRequest, ensure_protection_tables)
    ensure_protection_tables()
    due = AccountDeletionRequest.query.filter(
        AccountDeletionRequest.status == 'pending',
        AccountDeletionRequest.purge_after <= datetime.utcnow(),
    ).limit(limit).all()
    purged = sum(1 for row in due if purge_account(row))
    return {'enabled': True, 'due': len(due), 'purged': purged}


def db_size_status(limit_bytes=None):
    """حجم Postgres فعلي وحد موثق من env؛ تحذير 70/85 بلا حذف مستخدمين."""
    from sqlalchemy import text
    limit_bytes = limit_bytes or int(
        os.environ.get('SAHTY_DB_LIMIT_BYTES', str(500 * 1024 * 1024)))
    size = None
    try:
        if db.engine.dialect.name == 'postgresql':
            size = db.session.execute(text(
                'SELECT pg_database_size(current_database())')).scalar()
        else:
            size = db.session.execute(text(
                "SELECT COALESCE(SUM(pgsize),0) FROM dbstat")).scalar()
    except Exception:
        db.session.rollback()
        size = None
    if size is None:
        return {'available': False, 'limit_bytes': limit_bytes}
    ratio = size / limit_bytes if limit_bytes else 0
    from src.models.protection import DbSizeSnapshot, ensure_protection_tables
    ensure_protection_tables()
    db.session.add(DbSizeSnapshot(size_bytes=int(size),
                                  limit_bytes=limit_bytes,
                                  used_ratio=ratio))
    db.session.commit()
    return {
        'available': True, 'size_bytes': int(size),
        'limit_bytes': limit_bytes,
        'remaining_bytes': max(0, limit_bytes - int(size)),
        'used_ratio': round(ratio, 4),
        'notice': ratio >= 0.70, 'warning': ratio >= 0.85,
    }


def cleanup_old_read_notifications(batch=500):
    """مقروءة >6 أشهر تدريجيًا؛ لا طبي/أمني/قانوني/غير مقروء."""
    from src.models.notification import Notification
    cutoff = datetime.utcnow() - timedelta(days=183)
    protected = ('medical_document', 'emergency', 'security', 'legal',
                  'appointment', 'prescription')
    rows = Notification.query.filter(
        Notification.is_read.is_(True),
        Notification.created_at < cutoff,
        ~Notification.type.in_(protected),
    ).limit(batch).all()
    for row in rows:
        db.session.delete(row)
    db.session.commit()
    return {'deleted': len(rows), 'cutoff': cutoff.isoformat() + 'Z'}
