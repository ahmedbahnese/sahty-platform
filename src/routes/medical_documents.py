"""مستندات طبية B2 خاص: رفع/عرض/معاينة/تنزيل بصلاحية وجلسة.

RLS فعليًا طبقتان: سياسات Postgres في docs/protection-runbook.md
لأي وصول مباشر، وفحص خادمي هنا لكل طلب (المتصفح لا يصل B2 ولا
Supabase مباشرة بمفاتيح). جهة ترى طلباتها فقط، مريض ملفاته فقط.
"""
import hashlib
from datetime import datetime

from flask import Blueprint, jsonify, request

from src.models.user import db
from src.routes.auth import is_platform_admin, token_required

medical_documents_bp = Blueprint('medical_documents', __name__)


def _patient_of(user):
    from src.models.patient import Patient
    return Patient.query.filter_by(user_id=user.id).first()


def _provider_owns_order(user, order_type, order):
    """جهة مسجلة معتمدة وطلبها هي فقط — معرف تسجيل ثابت أو من اعتمد/رفع فعليًا، لا اسم.
    home_care: المقدم المسند بعد قبول عرضه فقط — لا مرفقات قبل القبول."""
    if order_type == 'home_care':
        return bool(getattr(order, 'nurse_id', None) == user.id)
    from src.models.provider import ProviderRegistration
    type_map = {'lab': 'lab', 'radiology': 'radiology_center',
                'pharmacy': 'pharmacy'}
    provider = ProviderRegistration.query.filter_by(
        user_id=user.id, provider_type=type_map.get(order_type),
        status='approved').first()
    if provider is None:
        return False
    if order_type == 'lab':
        if getattr(order, 'provider_registration_id', None):
            return order.provider_registration_id == provider.id
        return (order.approved_by_user_id == user.id
                or order.result_uploaded_by == user.id)
    if order_type == 'radiology':
        if getattr(order, 'provider_registration_id', None):
            return order.provider_registration_id == provider.id
        return (order.approved_by_user_id == user.id
                or order.images_uploaded_by == user.id
                or order.report_uploaded_by == user.id)
    if order_type == 'pharmacy':
        return order.preferred_pharmacy_id == provider.id
    return False


def _load_order(order_type, order_id):
    if not order_id:
        return None
    try:
        order_id = int(order_id)
    except (TypeError, ValueError):
        return None
    if order_type == 'lab':
        from src.models.lab_radiology import LabRequest
        return db.session.get(LabRequest, order_id)
    if order_type == 'radiology':
        from src.models.lab_radiology import RadiologyRequest
        return db.session.get(RadiologyRequest, order_id)
    if order_type == 'pharmacy':
        from src.models.medication import PharmacyOrder
        return db.session.get(PharmacyOrder, order_id)
    if order_type in ('appointment', 'visit'):
        from src.models.appointment import Appointment
        return db.session.get(Appointment, order_id)
    if order_type == 'home_care':
        from src.models.professional import NursingServiceRequest
        return db.session.get(NursingServiceRequest, order_id)
    return None


def _can_access(user, doc):
    """مريض ملفاته، جهة طلباتها، طبيب روشتاته — لا متبادل ولا ملف كامل."""
    if is_platform_admin(user):
        return True
    patient = _patient_of(user)
    if patient and doc.patient_id == patient.id:
        return True
    if doc.uploader_user_id == user.id:
        return True
    if doc.doctor_user_id == user.id:
        return True
    if doc.provider_user_id == user.id:
        order = _load_order(doc.order_type, doc.order_id)
        return bool(order and _provider_owns_order(user, doc.order_type, order))
    return False


def _notify(user_id, title, message, reference_id=None):
    if not user_id:
        return
    from src.models.notification import Notification
    db.session.add(Notification(
        user_id=user_id, title=title, message=message,
        type='medical_document', reference_type='medical_document',
        reference_id=reference_id))


@medical_documents_bp.route('/medical-documents', methods=['POST'])
@token_required
def upload_document(current_user):
    from src.models.protection import MedicalDocument, ensure_protection_tables
    from src.services.medical_documents import (
        CATEGORIES, MAX_DOCUMENT_BYTES, audit, detect_type,
        make_thumbnail, process_document)
    from src.services.storage_service import StorageError, get_storage_service

    ensure_protection_tables()
    from src.models.patient import Patient
    category = (request.form.get('category') or '').strip()
    order_type = (request.form.get('order_type') or 'none').strip()
    order_id = request.form.get('order_id')
    order_number = (request.form.get('order_number') or '').strip() or None
    if category not in CATEGORIES:
        return jsonify({'message': 'تصنيف المستند غير صالح'}), 400
    upload = request.files.get('file')
    if upload is None:
        return jsonify({'message': 'اختر ملف المستند أولًا'}), 400
    data = upload.read()
    if not data or len(data) > MAX_DOCUMENT_BYTES:
        return jsonify({'message': 'حجم المستند يجب ألا يتجاوز 10 ميجابايت'}), 400
    detected = detect_type(data)
    if detected is None:
        return jsonify({'message': 'نوع الملف غير مدعوم — PDF أو JPG أو PNG أو WebP فقط'}), 400
    content_type, ext = detected

    # تصنيف المستند يطابق نوع الطلب: صيدلية لا نتائج معمل/أشعة
    _cat_order = {'lab': 'lab', 'radiology': 'radiology',
                  'prescription': None, 'pharmacy_receipt': 'pharmacy',
                  'home_care': 'home_care'}
    if order_type in ('lab', 'radiology', 'pharmacy', 'home_care') and \
            _cat_order.get(category) not in (None, order_type):
        return jsonify({'message': 'تصنيف المستند لا يطابق نوع الطلب'}), 400
    if category in ('lab', 'radiology') and order_type == 'pharmacy':
        return jsonify({'message': 'الصيدلية لا تصل لنتائج معمل أو أشعة'}), 403
    order = _load_order(order_type, order_id) if order_type != 'none' else None
    if order_type != 'none' and order is None:
        return jsonify({'message': 'الطلب المرتبط غير موجود'}), 404

    patient = _patient_of(current_user)
    provider_user_id = doctor_user_id = None
    facility_name = None
    if order is not None and current_user.user_type not in ('patient',):
        # جهة/طبيب: طلباتهم/علاقتهم الموثقة فقط
        if order_type in ('lab', 'radiology', 'pharmacy', 'home_care'):
            if not _provider_owns_order(current_user, order_type, order):
                audit(None, current_user.id, 'upload', 'denied')
                db.session.commit()
                return jsonify({'message': 'هذا الطلب ليس من طلبات جهتك'}), 403
            provider_user_id = current_user.id
            facility_name = (getattr(order, 'lab_center_name', None)
                             or getattr(order, 'radiology_center_name', None)
                             or getattr(order, 'preferred_pharmacy_name', None))
            if order_type == 'home_care':
                # patient_id بالتمريض users.id — المستندات patients.id
                owner_patient = Patient.query.filter_by(
                    user_id=order.patient_id).first()
                if owner_patient is None:
                    return jsonify(
                        {'message': 'ملف المريض غير موجود'}), 404
                patient_id = owner_patient.id
            else:
                patient_id = order.patient_id
        else:  # appointment/visit: طبيب معتمد بعلاقة حجز مؤكد
            from src.models.doctor import Doctor
            doctor = Doctor.query.filter_by(user_id=current_user.id).first()
            if (doctor is None or not doctor.is_verified
                    or not doctor.is_active
                    or order.doctor_id != doctor.id
                    or order.status not in ('confirmed', 'completed')):
                audit(None, current_user.id, 'upload', 'denied')
                db.session.commit()
                return jsonify({'message': 'روشتة الطبيب تحتاج طبيبًا معتمدًا وحجزًا مؤكدًا مع المريض'}), 403
            if category != 'prescription':
                return jsonify({'message': 'الطبيب يرفع روشتة لمريضه فقط'}), 403
            doctor_user_id = current_user.id
            patient_id = order.patient_id
    elif patient is not None:
        patient_id = patient.id
        if order is not None and not (
                order.patient_id == patient.id or (
                    order_type == 'home_care'
                    and order.patient_id == current_user.id)):
            return jsonify({'message': 'هذا الطلب ليس من طلباتك'}), 403
    else:
        return jsonify({'message': 'رفع المستند للمريض أو جهة طلبها أو طبيب معتمد فقط'}), 403

    owner = db.session.get(Patient, patient_id)
    owner_user_id = owner.user_id if owner else None

    doc = MedicalDocument(
        patient_id=patient_id, owner_user_id=owner_user_id,
        uploader_user_id=current_user.id,
        provider_user_id=provider_user_id, doctor_user_id=doctor_user_id,
        category=category, order_type=order_type,
        order_id=int(order_id) if order_id else None,
        order_number=order_number, facility_name=facility_name,
        content_type=content_type, status='in_progress',
        processing_status='processing', processing_attempts=1)
    db.session.add(doc)
    db.session.flush()

    storage = get_storage_service()
    if not storage.is_configured:
        doc.status = 'pending'
        doc.processing_status = 'storage_unconfigured'
        doc.processing_error = 'تخزين B2 غير مهيأ — لم يُحفظ المستند'
        audit(doc.id, current_user.id, 'upload', 'failed')
        db.session.commit()
        return jsonify({'message': 'تخزين الملفات غير مهيأ حاليًا — لم يُحفظ المستند ولم يكتمل الطلب',
                        'document': doc.to_dict()}), 503

    processed, info = process_document(data, content_type)
    try:
        stored = storage.upload_file(
            processed, filename=f'document.{ext}',
            content_type=content_type, prefix='medical-documents')
    except StorageError as exc:
        doc.status = 'pending'
        doc.processing_status = 'upload_failed'
        doc.processing_error = str(exc)[:300]
        audit(doc.id, current_user.id, 'upload', 'failed')
        db.session.commit()
        return jsonify({'message': 'فشل حفظ المستند — لم يكتمل الطلب ويمكن إعادة المحاولة',
                        'document': doc.to_dict()}), 502
    if not stored:
        doc.status = 'pending'
        doc.processing_status = 'upload_failed'
        audit(doc.id, current_user.id, 'upload', 'failed')
        db.session.commit()
        return jsonify({'message': 'فشل حفظ المستند — لم يكتمل الطلب'}), 502

    doc.storage_key = stored['key']
    doc.size_bytes = stored['size']
    doc.sha256 = stored['sha256']
    doc.original_sha256 = info['original_sha256']
    doc.processing_status = info['method']
    # مصغرة كروت فقط — فشلها لا يفشل المستند وتُصنع لاحقًا
    thumb = make_thumbnail(processed, content_type)
    if thumb:
        try:
            stored_thumb = storage.upload_file(
                thumb, filename='thumbnail.webp',
                content_type='image/webp', prefix='medical-thumbnails')
            if stored_thumb:
                doc.thumbnail_key = stored_thumb['key']
        except StorageError:
            doc.processing_error = 'thumbnail_failed_retry_later'
    # لا اكتمال إلا بعد حفظ وربط وتحقق checksum
    head = storage.head_file(doc.storage_key)
    if not head or head.get('sha256') != doc.sha256:
        doc.status = 'pending'
        doc.processing_status = 'verify_failed'
        audit(doc.id, current_user.id, 'upload', 'failed')
        db.session.commit()
        return jsonify({'message': 'تعذر التحقق من حفظ المستند — لم يكتمل الطلب',
                        'document': doc.to_dict()}), 502
    doc.status = 'completed'
    doc.completed_at = datetime.utcnow()
    audit(doc.id, current_user.id, 'upload', 'success')
    if owner_user_id and owner_user_id != current_user.id:
        _notify(owner_user_id, 'مستند طبي جديد',
                'أُضيف مستند جديد إلى ملفك الطبي في صحتي.')
    if provider_user_id and provider_user_id != current_user.id:
        _notify(provider_user_id, 'مستند جديد لطلبك',
                'أُضيف مستند إلى أحد طلبات جهتك.')
    db.session.commit()
    return jsonify({'message': 'حُفظ المستند وربط بملفك الطبي',
                    'document': doc.to_dict()}), 201


@medical_documents_bp.route('/medical-documents', methods=['GET'])
@token_required
def list_documents(current_user):
    from src.models.protection import MedicalDocument, ensure_protection_tables
    ensure_protection_tables()
    query = MedicalDocument.query
    if not is_platform_admin(current_user):
        patient = _patient_of(current_user)
        conditions = [MedicalDocument.uploader_user_id == current_user.id,
                      MedicalDocument.doctor_user_id == current_user.id,
                      MedicalDocument.provider_user_id == current_user.id]
        if patient:
            conditions.append(MedicalDocument.patient_id == patient.id)
        query = query.filter(db.or_(*conditions))
    category = request.args.get('category')
    if category:
        query = query.filter_by(category=category)
    docs = query.order_by(MedicalDocument.created_at.desc()).limit(200).all()
    # جهة لا ترى إلا طلباتها حتى لو رفعت سابقًا ثم تغيرت الملكية
    visible = [d for d in docs if _can_access(current_user, d)]
    return jsonify({'documents': [d.to_dict() for d in visible]})


@medical_documents_bp.route('/medical-documents/<doc_id>/access',
                            methods=['POST'])
@token_required
def document_access(current_user, doc_id):
    """رابط موقّع 5-10 دقائق بعد جلسة وصلاحية + audit فتح/معاينة/تنزيل."""
    from src.models.protection import MedicalDocument, ensure_protection_tables
    from src.services.medical_documents import audit
    from src.services.storage_service import get_storage_service
    ensure_protection_tables()
    action = (request.get_json(silent=True) or {}).get('action', 'preview')
    if action not in ('open', 'preview', 'download'):
        action = 'preview'
    doc = db.session.get(MedicalDocument, doc_id)
    if doc is None or not _can_access(current_user, doc):
        audit(doc_id, current_user.id, action, 'denied')
        db.session.commit()
        return jsonify({'message': 'المستند غير موجود أو لا صلاحية لك عليه'}), 404
    if not doc.storage_key or doc.status != 'completed':
        audit(doc.id, current_user.id, action, 'failed')
        db.session.commit()
        return jsonify({'message': 'المستند لم يكتمل حفظه بعد'}), 409
    storage = get_storage_service()
    key = doc.storage_key
    if action == 'preview' and doc.thumbnail_key and \
            (request.get_json(silent=True) or {}).get('thumbnail'):
        key = doc.thumbnail_key
    url = storage.presigned_download_url(key, expires_in=600)
    if not url:
        audit(doc.id, current_user.id, action, 'failed')
        db.session.commit()
        return jsonify({'message': 'تعذر إصدار رابط آمن الآن'}), 503
    audit(doc.id, current_user.id, action, 'success')
    db.session.commit()
    return jsonify({'url': url, 'expires_in_seconds': 600,
                    'content_type': doc.content_type})


@medical_documents_bp.route('/medical-documents/<doc_id>/status',
                            methods=['POST'])
@token_required
def document_status(current_user, doc_id):
    """دورة حالة بسبب ظاهر وإشعار طرفين؛ اكتمال يدوي ممنوع بلا ملف محفوظ."""
    from src.models.protection import MedicalDocument, ensure_protection_tables
    from src.services.medical_documents import audit
    ensure_protection_tables()
    data = request.get_json(silent=True) or {}
    new_status = data.get('status')
    reason = (data.get('reason') or '').strip() or None
    if new_status not in ('pending', 'in_progress', 'completed',
                          'rejected', 'cancelled'):
        return jsonify({'message': 'حالة غير صالحة'}), 400
    if new_status in ('rejected', 'cancelled') and not reason:
        return jsonify({'message': 'اذكر سبب الرفض أو الإلغاء ليظهر للطرف الآخر'}), 400
    doc = db.session.get(MedicalDocument, doc_id)
    if doc is None or not _can_access(current_user, doc):
        audit(doc_id, current_user.id, 'status', 'denied')
        db.session.commit()
        return jsonify({'message': 'المستند غير موجود أو لا صلاحية لك عليه'}), 404
    if new_status == 'completed' and not doc.storage_key:
        return jsonify({'message': 'لا اكتمال قبل حفظ التقرير وربطه والتحقق منه'}), 409
    doc.status = new_status
    doc.status_reason = reason
    if new_status == 'completed':
        doc.completed_at = datetime.utcnow()
    audit(doc.id, current_user.id, 'status', 'success')
    for target in {doc.owner_user_id, doc.uploader_user_id,
                   doc.provider_user_id, doc.doctor_user_id}:
        if target and target != current_user.id:
            _notify(target, 'تحديث مستند طبي',
                    f'تغيرت حالة مستند طبي إلى {new_status}'
                    + (f': {reason}' if reason else '.'))
    db.session.commit()
    return jsonify({'document': doc.to_dict()})


@medical_documents_bp.route('/cron/daily-maintenance', methods=['GET', 'POST'])
def daily_maintenance():
    """مهمة يومية Vercel Cron بسر خادمي: حذف مستحق، حجم DB، إشعارات."""
    import os
    secret = os.environ.get('CRON_SECRET') or ''
    auth = request.headers.get('Authorization') or ''
    if not secret or auth != f'Bearer {secret}':
        return jsonify({'message': 'غير مصرح'}), 401
    from datetime import datetime as _dt
    from src.services.protection_jobs import (
        cleanup_old_read_notifications, db_size_status, run_due_purges)
    # مهام إشعارات الطلبات المستحقة: إعادة محاولة موثوقة بلا تكرار
    order_notifications = {'processed': 0, 'sent': 0, 'failed': 0}
    try:
        from datetime import datetime as _dt
        from src.models.order_flow import (
            OrderNotificationJob, ensure_order_flow_tables)
        from src.services.order_flow import run_notification_job
        ensure_order_flow_tables()
        due = OrderNotificationJob.query.filter(
            OrderNotificationJob.status == 'queued',
            db.or_(OrderNotificationJob.next_attempt_at.is_(None),
                   OrderNotificationJob.next_attempt_at <= _dt.utcnow())
        ).limit(100).all()
        for job in due:
            run_notification_job(job)
            db.session.commit()
            order_notifications['processed'] += 1
            if job.status == 'sent':
                order_notifications['sent'] += 1
            elif job.status == 'failed':
                order_notifications['failed'] += 1
    except Exception:
        db.session.rollback()
    telegram_cleanup = 0
    try:
        from datetime import timedelta as _td
        from src.models.telegram import MessagingPendingAction
        cutoff = _dt.utcnow() - _td(days=7)
        telegram_cleanup = MessagingPendingAction.query.filter(
            MessagingPendingAction.expires_at <= cutoff).delete(
                synchronize_session=False)
        db.session.commit()
    except Exception:
        db.session.rollback()
    return jsonify({
        'telegram_cleanup': telegram_cleanup,
        'purges': run_due_purges(),
        'db_size': db_size_status(),
        'notifications': cleanup_old_read_notifications(),
        'order_notifications': order_notifications,
    })


@medical_documents_bp.route('/admin/protection-status', methods=['GET'])
@token_required
def protection_status(current_user):
    """لوحة إدارة: حجم DB وB2 وآخر نسخة — بلا ادعاء تنبيه خارجي."""
    if not is_platform_admin(current_user):
        return jsonify({'message': 'للإدارة فقط'}), 403
    from src.models.protection import BackupRun, ensure_protection_tables
    from src.services.protection_jobs import db_size_status
    from src.services.storage_service import get_storage_service
    ensure_protection_tables()
    last = BackupRun.query.order_by(BackupRun.id.desc()).first()
    return jsonify({
        'db_size': db_size_status(),
        'b2': get_storage_service().usage_status(),
        'last_backup': None if last is None else {
            'status': last.status, 'verified': last.verified,
            'size_bytes': last.size_bytes,
            'finished_at': last.finished_at.isoformat() + 'Z'
            if last.finished_at else None,
        },
    })
