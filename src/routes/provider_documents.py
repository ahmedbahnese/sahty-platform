"""مستندات اعتماد المقدّم: استكمال/إعادة رفع ووصول خاص (بند 4).

- GET  /api/provider-documents/mine?provider_type=  مستنداتي وحالتها
- POST /api/provider-documents  رفع ثانٍ/استكمال (multipart) —
  بعد needs_info يرجع الطلب pending للمراجعة من جديد.
- POST /api/provider-documents/<id>/access  رابط موقّع 5 دقائق
  للمالك أو مراجع الإدارة فقط — لا رابط عام أبدًا.
"""
from flask import Blueprint, jsonify, request

from src.models.notification import Notification
from src.models.professional import ProfessionalRoleRequest
from src.models.provider import PROVIDER_ROLES, ProviderRegistration
from src.models.provider_document import (
    ProviderDocument, ensure_provider_document_tables)
from src.models.user import db
from src.routes.auth import is_platform_admin, token_required
from src.services.provider_documents import (
    ProviderDocumentError, documents_summary, read_document_files,
    store_documents)

provider_documents_bp = Blueprint('provider_documents', __name__)

PROVIDER_TYPES = ('doctor', *PROVIDER_ROLES.keys())


@provider_documents_bp.before_request
def _ensure_tables():
    ensure_provider_document_tables()
    return None


def _registration(user_id, provider_type):
    return ProviderRegistration.query.filter_by(
        user_id=user_id, provider_type=provider_type).first()


def _role_request(user_id, provider_type):
    return ProfessionalRoleRequest.query.filter_by(
        user_id=user_id, requested_role=provider_type) \
        .order_by(ProfessionalRoleRequest.submitted_at.desc()).first()


@provider_documents_bp.route('/provider-documents/mine', methods=['GET'])
@token_required
def my_documents(current_user):
    provider_type = (request.args.get('provider_type') or '').strip()
    if not provider_type:
        # اكتشاف تلقائي: كل طلبات اعتماد صاحب الحساب (لوحة التحكم).
        regs = ProviderRegistration.query.filter_by(
            user_id=current_user.id).all()
        return jsonify({'registrations': [{
            'provider_type': reg.provider_type,
            'registration_status': reg.status,
            'needs_info': reg.status == 'more_information',
            'review_note': reg.review_note,
            **documents_summary(current_user.id, reg.provider_type, reg),
        } for reg in regs]})
    if provider_type not in PROVIDER_TYPES:
        return jsonify({'message': 'نوع مقدّم الخدمة غير صالح'}), 400
    reg = _registration(current_user.id, provider_type)
    summary = documents_summary(current_user.id, provider_type, reg)
    return jsonify({
        'provider_type': provider_type,
        'registration_status': reg.status if reg else None,
        'needs_info': bool(reg and reg.status == 'more_information'),
        'review_note': reg.review_note if reg else None,
        **summary,
    })


@provider_documents_bp.route('/provider-documents', methods=['POST'])
@token_required
def upload_my_documents(current_user):
    """استكمال/رفع ثانٍ: الثلاثة كاملة دائمًا حتى لا يبقى ناقص صامت."""
    provider_type = (request.form.get('provider_type') or '').strip()
    if provider_type not in PROVIDER_TYPES:
        return jsonify({'message': 'نوع مقدّم الخدمة غير صالح'}), 400
    reg = _registration(current_user.id, provider_type)
    role_request = _role_request(current_user.id, provider_type)
    if reg is None and role_request is None:
        return jsonify({
            'message': 'لا يوجد طلب اعتماد لهذا النوع — سجّل طلبك أولًا'}), 404
    if reg is not None and reg.status == 'approved':
        return jsonify({
            'message': 'حسابك معتمد بالفعل — لا حاجة لإعادة رفع المستندات'}), 409
    try:
        documents = read_document_files(request.files, required=True)
        rows = store_documents(
            current_user.id, provider_type, documents,
            registration=reg, role_request=role_request)
    except ProviderDocumentError as exc:
        db.session.rollback()
        # تدقيق محاولة الرفع الفاشلة (بلا محتوى/اسم ملف).
        try:
            from src.services.provider_approval import audit_provider_event
            audit_provider_event(
                current_user, current_user.id, provider_type,
                'provider_document_upload', result='failed',
                target_type='provider_document',
                detail={'error_status': exc.status})
            db.session.commit()
        except Exception:
            db.session.rollback()
        return jsonify({'message': exc.message}), exc.status
    # رفع ثانٍ بعد الاستكمال/رفض: العودة للمراجعة من بوابة الكتابة
    # الواحدة مع تدقيق دائم (Phase 2).
    from src.services.provider_approval import (
        transition_provider_to_pending)
    transition_provider_to_pending(
        current_user, current_user.id, provider_type,
        registration=reg, role_request=role_request)
    db.session.add(Notification(
        user_id=current_user.id,
        title='تم استلام مستندات الاعتماد',
        message='وصلت مستنداتك الثلاثة وطلبك عاد لمراجعة الإدارة.',
        type='system'))
    db.session.commit()
    return jsonify({
        'message': 'تم رفع المستندات — طلبك قيد المراجعة من جديد',
        'documents': [row.to_dict() for row in rows],
        'registration_status': reg.status if reg else None,
        'needs_info': False,
    }), 201


@provider_documents_bp.route(
    '/provider-documents/<int:document_id>/access', methods=['POST'])
@token_required
def document_access(current_user, document_id):
    """معاينة/تحميل برابط موقّع 5 دقائق — مالك أو مراجع فقط."""
    doc = db.session.get(ProviderDocument, document_id)
    is_owner = doc is not None and doc.provider_user_id == current_user.id
    is_reviewer = is_platform_admin(current_user)
    action = (request.get_json(silent=True) or {}).get('action', 'preview')
    if action not in ('preview', 'download'):
        action = 'preview'
    from src.services.provider_approval import audit_provider_event
    if doc is None or not (is_owner or is_reviewer):
        if doc is not None:
            # تدقيق محاولة فتح مرفوضة على مستند قائم (بلا محتوى).
            audit_provider_event(
                current_user, doc.provider_user_id, doc.provider_type,
                f'provider_document_{action}', result='denied',
                target_type='provider_document', target_id=doc.id,
                detail={'doc_type': doc.doc_type})
            db.session.commit()
        return jsonify({
            'message': 'المستند غير موجود أو لا صلاحية لك عليه'}), 404
    from src.services.storage_service import StorageError, get_storage_service
    storage = get_storage_service()
    url = None
    if storage.is_configured:
        try:
            url = storage.presigned_download_url(
                doc.storage_key, expires_in=300)
        except StorageError:
            url = None
    if not url:
        audit_provider_event(
            current_user, doc.provider_user_id, doc.provider_type,
            f'provider_document_{action}', result='failed',
            target_type='provider_document', target_id=doc.id,
            detail={'doc_type': doc.doc_type,
                    'actor_is_reviewer': bool(is_reviewer and not is_owner)})
        db.session.commit()
        return jsonify({'message': 'تعذر إصدار رابط آمن الآن'}), 503
    # تدقيق دائم عند نجاح الفتح/التحميل قبل إصدار الرابط (Phase 2).
    audit_provider_event(
        current_user, doc.provider_user_id, doc.provider_type,
        f'provider_document_{action}', result='success',
        target_type='provider_document', target_id=doc.id,
        detail={'doc_type': doc.doc_type,
                'actor_is_reviewer': bool(is_reviewer and not is_owner)})
    db.session.commit()
    return jsonify({
        'url': url, 'expires_in_seconds': 300, 'action': action,
        'content_type': doc.content_type, 'doc_type': doc.doc_type,
    })
