"""مستندات اعتماد المقدّمين: تحقق ورفع خاص وملخص مراجعة (بند 4).

- إلزامية عند تسجيل طبيب/ممرض/كل مقدّم: ترخيص + وجه/ظهر بطاقة.
- JPG/PNG/PDF فقط (magic bytes، لا ثقة بامتداد العميل)، 5MB كحد.
- التخزين: B2 الخاص القائم (تعذّر Supabase bucket بلا جلسة —
  صُرّح في نموذج ProviderDocument) تحت
  ``provider-documents/{provider_id}/{doc_type}/...``
  بلا رابط عام؛ الوصول signed قصير للمالك/المراجع فقط.
- القدماء المعتمدون بلا مستندات يعملون؛ الملخص يرفع تنبيه أدمن.
"""
import hashlib

from src.models.provider_document import (
    PROVIDER_DOCUMENT_LABELS_AR, PROVIDER_DOCUMENT_TYPES, ProviderDocument,
    ensure_provider_document_tables)
from src.models.user import db
from src.services.storage_service import StorageError, get_storage_service

MAX_PROVIDER_DOCUMENT_BYTES = 5 * 1024 * 1024
# أسماء الحقول في multipart (واجهة وخادم بنفس الأسماء).
DOCUMENT_FIELDS = {
    'license': 'doc_license',
    'id_front': 'doc_id_front',
    'id_back': 'doc_id_back',
}
_ALLOWED = {'image/jpeg': 'jpg', 'image/png': 'png',
            'application/pdf': 'pdf'}


class ProviderDocumentError(Exception):
    """خطأ مستندات برسالة عربية وكود HTTP (400 تحقق / 503 تخزين)."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


def _detect(data):
    if data[:5] == b'%PDF-':
        return 'application/pdf', 'pdf'
    if data[:3] == b'\xff\xd8\xff':
        return 'image/jpeg', 'jpg'
    if data[:8] == b'\x89PNG\r\n\x1a\n':
        return 'image/png', 'png'
    return None


def read_document_files(files, required=True):
    """يقرأ ويتحقق من الملفات الثلاثة قبل أي إنشاء/حفظ.

    يرجع {doc_type: (data, content_type, ext, filename)}.
    غياب/نقص/نوع/حجم = ProviderDocumentError(400) صريح لكل مستند.
    """
    out = {}
    for doc_type in PROVIDER_DOCUMENT_TYPES:
        field = DOCUMENT_FIELDS[doc_type]
        upload = files.get(field) if files is not None else None
        label = PROVIDER_DOCUMENT_LABELS_AR[doc_type]
        if upload is None or not getattr(upload, 'filename', ''):
            if required:
                raise ProviderDocumentError(
                    f'مستند «{label}» مطلوب — ارفعه بصيغة JPG أو PNG أو PDF')
            continue
        data = upload.read()
        if not data:
            raise ProviderDocumentError(f'ملف «{label}» فارغ — ارفع ملفًا صحيحًا')
        if len(data) > MAX_PROVIDER_DOCUMENT_BYTES:
            raise ProviderDocumentError(
                f'حجم «{label}» يتجاوز 5 ميجابايت — صغّر الملف وحاول مرة أخرى')
        detected = _detect(data)
        if detected is None or detected[0] not in _ALLOWED:
            raise ProviderDocumentError(
                f'صيغة «{label}» غير مدعومة — JPG أو PNG أو PDF فقط')
        out[doc_type] = (data, detected[0], detected[1],
                         str(upload.filename)[:255])
    if required and len(out) != len(PROVIDER_DOCUMENT_TYPES):
        raise ProviderDocumentError(
            'المستندات الثلاثة مطلوبة: الترخيص ووجه البطاقة وظهرها')
    return out


def store_documents(user_id, provider_type, documents,
                    registration=None, role_request=None):
    """يرفع للخاص وينشئ/يحدّث صفوف المراجع (upsert لكل نوع).

    provider_id في المسار = معرف تسجيل الجهة إن وُجد وإلا معرف
    المستخدم. بلا commit — المستدعي يلتزم بعد نجاح الكل؛ فشل
    التخزين يرفع 503 ولا يُعتمد أي مستند جزئيًا في قاعدة البيانات
    (الملفات المرفوعة قبل الفشل تبقى يتيمة خاصة بلا مرجع ولا رابط).
    """
    ensure_provider_document_tables()
    storage = get_storage_service()
    if not storage.is_configured:
        raise ProviderDocumentError(
            'تخزين المستندات الخاص غير مهيأ حاليًا — لم يُحفظ الطلب. '
            'حاول لاحقًا أو تواصل مع الإدارة.', status=503)
    provider_id = registration.id if registration is not None else user_id
    rows = []
    for doc_type, (data, content_type, ext, filename) in documents.items():
        try:
            stored = storage.upload_file(
                data, filename=f'{doc_type}.{ext}',
                content_type=content_type,
                prefix=f'provider-documents/{provider_id}/{doc_type}')
        except StorageError as exc:
            raise ProviderDocumentError(str(exc), status=503) from exc
        if not stored or not stored.get('key'):
            raise ProviderDocumentError(
                'تعذر حفظ المستند في التخزين الخاص — لم يُكمل الطلب',
                status=503)
        row = ProviderDocument.query.filter_by(
            provider_user_id=user_id, provider_type=provider_type,
            doc_type=doc_type).first()
        if row is None:
            row = ProviderDocument(
                provider_user_id=user_id, provider_type=provider_type,
                doc_type=doc_type, storage_key=stored['key'],
                content_type=content_type, size_bytes=len(data))
            db.session.add(row)
        row.storage_key = stored['key']
        row.content_type = content_type
        row.size_bytes = len(data)
        row.sha256 = stored.get('sha256') or hashlib.sha256(data).hexdigest()
        row.original_filename = filename
        row.status = 'pending'
        row.review_note = None
        row.reviewed_by = None
        row.reviewed_at = None
        if registration is not None:
            row.provider_registration_id = registration.id
        if role_request is not None:
            row.role_request_id = role_request.id
        rows.append(row)
    db.session.flush()
    # تدقيق دائم لرفع مستندات الاعتماد (Phase 2): أنواع ومعرفات فقط،
    # بلا اسم ملف وبلا محتوى وبلا مسار تخزين.
    # التدقيق جزء من العملية: فشله يفشل الرفع ولا يمر صامتًا.
    from src.models.user import User
    from src.services.provider_approval import audit_provider_event
    audit_provider_event(
        db.session.get(User, user_id), user_id, provider_type,
        'provider_document_upload',
        target_type='provider_document',
        target_id=rows[0].id if rows else None,
        detail={'doc_types': sorted(documents.keys()),
                'document_ids': [row.id for row in rows]})
    return rows


def documents_for(user_id, provider_type):
    ensure_provider_document_tables()
    return ProviderDocument.query.filter_by(
        provider_user_id=user_id, provider_type=provider_type) \
        .order_by(ProviderDocument.doc_type).all()


def documents_summary(user_id, provider_type, registration=None):
    """ملخص مراجعة للأدمن/المالك + تنبيه القدماء بلا مستندات."""
    rows = documents_for(user_id, provider_type)
    by_type = {row.doc_type: row for row in rows}
    details = registration.details if registration is not None \
        and isinstance(registration.details, dict) else {}
    required = bool(details.get('documents_required')) or bool(rows)
    missing = [t for t in PROVIDER_DOCUMENT_TYPES if t not in by_type]
    legacy_without = bool(
        registration is not None and registration.status == 'approved'
        and not rows)
    return {
        'documents': [by_type[t].to_dict() for t in
                      PROVIDER_DOCUMENT_TYPES if t in by_type],
        'documents_complete': not missing,
        'documents_missing': missing,
        'documents_required': required,
        # إعادة الرفع تظهر فقط بمستند مطلوب فعلًا: ناقص مطلوب أو
        # مستند مرفوض/مطلوب إعادة رفعه — لا بمجرد حالة الاعتماد.
        'reupload_required': bool(
            (required and missing) or any(
                row.status in ('needs_reupload', 'rejected')
                for row in rows)),
        'legacy_approved_without_documents': legacy_without,
        'admin_warning_ar': (
            'تنبيه: مقدّم قديم معتمد قبل إلزام المستندات — يعمل كما هو '
            'وبلا مستندات مرفوعة؛ اطلبها منه عند أي تجديد.'
            if legacy_without else None),
    }


def approval_documents_block(user_id, provider_type, registration=None):
    """سبب منع الاعتماد لنقص المستندات، أو None.

    يُمنع اعتماد طلب جديد (documents_required أو له مستندات جزئية)
    قبل اكتمال الثلاثة. طلب قديم بلا علم وبلا مستندات لا يُحبس
    بأثر رجعي — يظهر تنبيه الأدمن بدل الحبس.
    """
    summary = documents_summary(user_id, provider_type, registration)
    if summary['documents_required'] and not summary['documents_complete']:
        labels = '، '.join(PROVIDER_DOCUMENT_LABELS_AR[t]
                            for t in summary['documents_missing'])
        return f'لا يمكن الاعتماد قبل اكتمال المستندات — الناقص: {labels}'
    return None


def mark_documents_reviewed(user_id, provider_type, decision,
                            reviewer_id, note=None):
    """قرار المراجع على المستندات: approved/rejected/needs_reupload."""
    from datetime import datetime
    status = {'approved': 'approved', 'rejected': 'rejected',
              'needs_info': 'needs_reupload',
              'more_information': 'needs_reupload'}.get(decision)
    if status is None:
        return
    for row in documents_for(user_id, provider_type):
        row.status = status
        row.review_note = note
        row.reviewed_by = reviewer_id
        row.reviewed_at = datetime.utcnow()
