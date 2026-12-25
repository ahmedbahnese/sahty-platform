"""مهام حماية يومية: حذف نهائي بعد مهلة، حجم DB، تنظيف إشعارات.

الحذف النهائي (purge) صارم ولا يدّعي نجاحًا جزئيًا:
1) Tombstone مشفر أولًا في bucket النسخ الاحتياطي المنفصل
   (B2_BACKUP_*) بمفتاح حتمي بلا هوية، مع قراءة راجعة وفك تحقق —
   حتى لا يعود المحذوف عند استعادة نسخة أقدم. لا يُكتب أبدًا في
   bucket ملفات المرضى.
2) ملفات B2 المملوكة فقط، وتأكيد غياب صارم (NotFound فقط؛ أي
   خطأ آخر فشل) قبل حذف مرجعها. مستند مريض آخر يبقى.
3) بيانات شخصية/طبية صاحب الحساب فقط بقائمة صريحة، بلا ابتلاع
   أخطاء FK: أي فشل يوقف ويبقي الطلب pending لإعادة المحاولة.
   سجلات طرف آخر (مواعيد/طلبات/روشتات) تبقى بعد إخفاء الهوية.
4) حذف Supabase auth.users بـAdmin API مع pagination كاملة
   وتحقق غياب؛ غياب التهيئة فشل صريح لا نجاح مدّعى.
5) إخفاء هوية محلي أخيرًا (صف user/patient مجهول يبقى لسلامة
   FK سجلات الطرف الآخر) ثم purged.

التفعيل الإنتاجي ما زال معطلًا افتراضيًا: يلزم SAHTY_PURGE_ENABLED=1
+ SAHTY_TOMBSTONE_KEY_HEX + B2_BACKUP_* منفصل + SUPABASE service
role + اختبار بيئة منفصلة + مراجعة قانونية. بلا أي منها لا يعمل.
"""
import base64
import hashlib
import hmac
import json
import os
from datetime import datetime, timedelta

from src.models.user import db

_TOMBSTONE_ENV = ('SAHTY_TOMBSTONE_KEY_HEX', 'B2_ENDPOINT_URL',
                  'B2_BACKUP_BUCKET_NAME', 'B2_BACKUP_KEY_ID',
                  'B2_BACKUP_APPLICATION_KEY')
_AUTH_ENV = ('SUPABASE_URL', 'SUPABASE_SERVICE_ROLE_KEY')


def purge_readiness(environ=None):
    """أسباب عدم الجاهزية بأسماء المتغيرات فقط — بلا أي قيم."""
    env = os.environ if environ is None else environ
    missing = [n for n in _TOMBSTONE_ENV + _AUTH_ENV
               if not (env.get(n) or '').strip()]
    return {'enabled_flag': env.get('SAHTY_PURGE_ENABLED') == '1',
            'missing_env': missing,
            'ready': env.get('SAHTY_PURGE_ENABLED') == '1'
            and not missing}


def _tombstone_key_material(environ=None):
    env = os.environ if environ is None else environ
    key_hex = (env.get('SAHTY_TOMBSTONE_KEY_HEX') or '').strip()
    if not key_hex:
        raise RuntimeError('tombstone_key_unconfigured')
    try:
        raw_key = bytes.fromhex(key_hex)
    except ValueError:
        raise RuntimeError('tombstone_key_not_hex')
    if len(raw_key) != 32:
        raise RuntimeError('tombstone_key_must_be_32_bytes')
    return raw_key


def tombstone_object_key(user_id, raw_key):
    """مفتاح حتمي بلا هوية: إعادة المحاولة تكتب نفس الكائن."""
    digest = hmac.new(raw_key, f'sahty-tombstone:{user_id}'.encode(),
                      hashlib.sha256).hexdigest()
    return f'tombstones/{digest}.bin'


def _backup_bucket_client(environ=None):
    """عميل bucket النسخ المنفصل — لا bucket المرضى أبدًا."""
    env = os.environ if environ is None else environ
    missing = [n for n in _TOMBSTONE_ENV[1:]
               if not (env.get(n) or '').strip()]
    if missing:
        raise RuntimeError('tombstone_backup_bucket_unconfigured:'
                           + ','.join(missing))
    import boto3
    client = boto3.client(
        's3', endpoint_url=env['B2_ENDPOINT_URL'],
        region_name=env.get('B2_REGION'),
        aws_access_key_id=env['B2_BACKUP_KEY_ID'],
        aws_secret_access_key=env['B2_BACKUP_APPLICATION_KEY'])
    return client, env['B2_BACKUP_BUCKET_NAME']


def _write_tombstone(user_id, client=None, bucket=None, environ=None):
    """Tombstone {account_id, purged_at} مشفر، قراءة راجعة متحقق منها."""
    from cryptography.fernet import Fernet
    raw_key = _tombstone_key_material(environ)
    if client is None:
        client, bucket = _backup_bucket_client(environ)
    fernet = Fernet(base64.urlsafe_b64encode(raw_key))
    payload = json.dumps({
        'account_id': user_id,
        'purged_at': datetime.utcnow().isoformat() + 'Z',
    }).encode()
    token = fernet.encrypt(payload)
    key = tombstone_object_key(user_id, raw_key)
    client.put_object(Bucket=bucket, Key=key, Body=token,
                      ContentType='application/octet-stream')
    body = client.get_object(Bucket=bucket, Key=key)['Body'].read()
    decoded = json.loads(fernet.decrypt(body))
    if decoded.get('account_id') != user_id:
        raise RuntimeError('tombstone_readback_mismatch')
    return key


def _is_not_found(exc):
    text = str(exc)
    return ('NotFound' in text or 'NoSuchKey' in text
            or '404' in text)


def _delete_b2_key(storage, key):
    """حذف نهائي وتحقق غياب صارم: NotFound فقط يعني غائب."""
    if not key:
        return True
    if not storage.is_configured:
        return False
    storage.delete_file(key)
    try:
        return storage.head_file(key) is None
    except Exception as exc:
        if _is_not_found(exc):
            return True
        raise RuntimeError('b2_delete_unconfirmed') from exc


def _delete_supabase_auth_user(email, environ=None, opener=None):
    """Admin API: pagination كاملة، حذف، تحقق غياب. بلا تهيئة = فشل."""
    env = os.environ if environ is None else environ
    url = (env.get('SUPABASE_URL') or '').rstrip('/')
    key = env.get('SUPABASE_SERVICE_ROLE_KEY') or ''
    if not url or not key:
        raise RuntimeError('supabase_auth_admin_unconfigured')
    import urllib.request
    open_fn = opener or urllib.request.urlopen
    headers = {'apikey': key, 'Authorization': f'Bearer {key}'}

    def _list_all():
        users, page = [], 1
        while True:
            req = urllib.request.Request(
                f'{url}/auth/v1/admin/users?page={page}&per_page=1000',
                headers=headers)
            with open_fn(req, timeout=20) as resp:
                batch = json.loads(resp.read()).get('users', [])
            users.extend(batch)
            if len(batch) < 1000:
                return users
            page += 1

    target = (email or '').lower()
    match = next((u for u in _list_all()
                  if (u.get('email') or '').lower() == target), None)
    if match is None:
        return 'not_found'
    req = urllib.request.Request(
        f"{url}/auth/v1/admin/users/{match['id']}",
        method='DELETE', headers=headers)
    with open_fn(req, timeout=20):
        pass
    if any((u.get('email') or '').lower() == target
           for u in _list_all()):
        raise RuntimeError('supabase_auth_delete_unconfirmed')
    return 'deleted'


def _delete_where(model, **filters):
    return model.query.filter_by(**filters).delete(
        synchronize_session=False)


def _purge_personal_rows(user, patient):
    """قائمة صريحة بلا ابتلاع أخطاء؛ تحقق صفري بعد الحذف.

    تبقى سجلات الطرف الآخر (مواعيد/طلبات معمل وأشعة وصيدلية/
    روشتات/استشارات كهيكل) لتصبح مجهولة عبر anonymize_account؛
    رسائل الاستشارة ومرفقاتها ورسائل AI والملف الطبي تُحذف.
    """
    uid = user.id
    pid = patient.id if patient else None

    if pid is not None:
        from src.models import medical_record as mr
        from src.models.appointment import AppointmentRating
        from src.models.blood_bank import (
            BloodDonation, BloodDonor, BloodRequest,
            BloodRequestResponse)
        from src.models.emergency import (
            EmergencyShareAccessLog, EmergencyShareToken)
        from src.models.hospital import HospitalReview
        from src.models.medication import (
            Medication, MedicationLog, MedicationSchedule)
        from src.models.patient import Allergy, MedicalRecord
        from src.services.emergency_share import ensure_share_table
        ensure_share_table()
        # أبناء قبل آباء لأجل FK
        med_ids = [m.id for m in Medication.query.filter_by(
            patient_id=pid).all()]
        if med_ids:
            from src.models.medication_reminder import (
                MedicationReminderEvent, ensure_medication_reminder_tables)
            ensure_medication_reminder_tables()
            MedicationReminderEvent.query.filter(
                MedicationReminderEvent.medication_id.in_(med_ids)).delete(
                    synchronize_session=False)
            MedicationSchedule.query.filter(
                MedicationSchedule.medication_id.in_(med_ids)).delete(
                    synchronize_session=False)
        _delete_where(MedicationLog, patient_id=pid)
        _delete_where(Medication, patient_id=pid)
        donor_ids = [d.id for d in BloodDonor.query.filter_by(
            patient_id=pid).all()]
        if donor_ids:
            BloodRequestResponse.query.filter(
                BloodRequestResponse.donor_id.in_(donor_ids)).delete(
                    synchronize_session=False)
            BloodDonation.query.filter(
                BloodDonation.donor_id.in_(donor_ids)).delete(
                    synchronize_session=False)
        req_ids = [r.id for r in BloodRequest.query.filter_by(
            patient_id=pid).all()]
        if req_ids:
            BloodRequestResponse.query.filter(
                BloodRequestResponse.request_id.in_(req_ids)).delete(
                    synchronize_session=False)
            BloodDonation.query.filter(
                BloodDonation.request_id.in_(req_ids)).update(
                    {'request_id': None}, synchronize_session=False)
        _delete_where(BloodRequest, patient_id=pid)
        _delete_where(BloodDonor, patient_id=pid)
        _delete_where(AppointmentRating, patient_id=pid)
        _delete_where(HospitalReview, patient_id=pid)
        _delete_where(EmergencyShareAccessLog, patient_id=pid)
        _delete_where(EmergencyShareToken, patient_id=pid)
        patient_models = [
            mr.Disease, mr.Surgery, mr.Vaccination, mr.LabTest,
            mr.Radiology, mr.BloodGasReading, mr.ECGRecord,
            mr.MedicalHistory, mr.VitalSignsReading, mr.VisitLog,
            MedicalRecord, Allergy]
        for model in patient_models:
            _delete_where(model, patient_id=pid)
        db.session.flush()
        for model in patient_models + [Medication, MedicationLog]:
            if model.query.filter_by(patient_id=pid).count():
                raise RuntimeError(
                    f'purge_verify_failed:{model.__tablename__}')

    from src.models.ai_ops import AIConversation
    from src.models.ai_usage import AIDailyUsage
    from src.models.consultation import (
        Consultation, ConsultationAttachment, ConsultationMessage)
    from src.models.emergency import EmergencyAlert, FamilyContact
    from src.models.family_health import FamilyGroup, FamilyMember
    from src.models.notification import Notification
    from src.models.push_subscription import PushSubscription
    from src.models.user import UserSession

    for conv in AIConversation.query.filter_by(user_id=uid).all():
        db.session.delete(conv)  # cascade رسائلها
    from src.models.medication_reminder import (
        MedicationReminderSettings, ensure_medication_reminder_tables)
    ensure_medication_reminder_tables()
    _delete_where(MedicationReminderSettings, user_id=uid)
    _delete_where(AIDailyUsage, user_id=uid)
    cons_ids = [c.id for c in Consultation.query.filter(
        db.or_(Consultation.patient_id == uid,
               Consultation.doctor_id == uid)).all()]
    if cons_ids:
        ConsultationAttachment.query.filter(
            ConsultationAttachment.consultation_id.in_(
                cons_ids)).delete(synchronize_session=False)
        ConsultationMessage.query.filter(
            ConsultationMessage.consultation_id.in_(cons_ids)).delete(
                synchronize_session=False)
    _delete_where(EmergencyAlert, user_id=uid)
    _delete_where(FamilyContact, user_id=uid)
    # مجموعات أسرة يملكها: حذف كامل بcascade أفرادها وسجلاتهم
    for group in FamilyGroup.query.filter_by(owner_user_id=uid).all():
        db.session.delete(group)
    # نسخته عند آخرين: فك ربط وإخفاء هوية بلا مساس بحساباتهم
    FamilyMember.query.filter_by(linked_user_id=uid).update(
        {'linked_user_id': None, 'linked_patient_id': None,
         'first_name': 'حساب', 'last_name': 'محذوف', 'phone': None,
         'date_of_birth': None, 'chronic_diseases': None,
         'allergies': None, 'current_medications': None,
         'notes': None, 'is_active': False},
        synchronize_session=False)
    _delete_where(Notification, user_id=uid)
    _delete_where(PushSubscription, user_id=uid)
    _delete_where(UserSession, user_id=uid)

    # سجلات تدقيق/إشعار طلبات: فك الهوية لا حذف سجل الطرف الآخر
    try:
        from src.models.home_care import (
            DataAccessLog, ensure_home_care_tables)
        ensure_home_care_tables()
        DataAccessLog.query.filter_by(viewer_user_id=uid).update(
            {'viewer_user_id': None}, synchronize_session=False)
    except Exception:
        db.session.rollback()
        raise
    try:
        from src.models.order_flow import (
            OrderNotificationJob, ensure_order_flow_tables)
        ensure_order_flow_tables()
        OrderNotificationJob.query.filter_by(
            recipient_user_id=uid).update(
                {'recipient_user_id': None, 'title': 'حذف حساب',
                 'message': ''}, synchronize_session=False)
    except Exception:
        db.session.rollback()
        raise
    from src.models.protection import DocumentAuditLog
    DocumentAuditLog.query.filter_by(user_id=uid).update(
        {'user_id': None}, synchronize_session=False)
    db.session.flush()


def purge_account(row, storage=None, tombstone_client=None,
                  tombstone_bucket=None, auth_deleter=None,
                  environ=None):
    """tombstone → b2_files → personal_data → auth → anonymize."""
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
    original_email = user.email
    row.status = 'purging'
    row.deletion_attempts = (row.deletion_attempts or 0) + 1
    row.last_attempt_at = datetime.utcnow()
    db.session.commit()
    try:
        patient = Patient.query.filter_by(user_id=user.id).first()

        row.purging_step = 'tombstone'
        db.session.commit()
        _write_tombstone(user.id, client=tombstone_client,
                         bucket=tombstone_bucket, environ=environ)

        row.purging_step = 'b2_files'
        db.session.commit()
        docs = MedicalDocument.query.filter(
            db.or_(MedicalDocument.owner_user_id == user.id,
                   MedicalDocument.uploader_user_id == user.id)).all()
        for doc in docs:
            if doc.owner_user_id and doc.owner_user_id != user.id:
                continue  # مستند مريض آخر يبقى
            for key in (doc.storage_key, doc.thumbnail_key, doc.ocr_key):
                if key and not _delete_b2_key(storage, key):
                    raise RuntimeError('b2_delete_unconfirmed')
            db.session.delete(doc)
        db.session.commit()

        row.purging_step = 'personal_data'
        db.session.commit()
        _purge_personal_rows(user, patient)
        db.session.commit()

        row.purging_step = 'supabase_auth'
        db.session.commit()
        if auth_deleter is not None:
            auth_deleter(original_email)
        else:
            _delete_supabase_auth_user(original_email, environ=environ)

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
        row.status = 'pending'  # إعادة لاحقة — لا اكتمال مدّعى
        row.last_error = str(exc)[:300]
        db.session.commit()
        return False


def run_due_purges(limit=20, environ=None):
    readiness = purge_readiness(environ)
    if not readiness['ready']:
        return {'enabled': False, 'purged': 0,
                'missing_env': readiness['missing_env'],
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
