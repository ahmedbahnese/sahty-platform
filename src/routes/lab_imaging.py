"""مسارات قاموس التحاليل والأشعة وأسعار الجهات وتعليمات المركز
النهائية وأسئلة/إجابات ما قبل الفحص ووظائف الكلى للصبغة.

الصلاحية خادمية لكل طلب (RLS مفعّل على الجداول في Postgres ولا
وصول مباشر من المتصفح). ملفات التحضير والكلى مستندات طبية خاصة
في B2 بروابط موقعة 5-10 دقائق عبر مسار المستندات القائم.
"""
from datetime import date, datetime

from flask import Blueprint, jsonify, request

from src.models.user import db
from src.routes.auth import token_required

lab_imaging_bp = Blueprint('lab_imaging', __name__)


def _search(kind):
    from src.models.lab_imaging import ImagingExam, LabTestCatalog
    from src.services.lab_imaging import provider_offers, search_catalog
    model = LabTestCatalog if kind == 'lab' else ImagingExam
    q = request.args.get('q') or ''
    rows = search_catalog(model, q)
    offers = provider_offers(kind, [r.id for r in rows])
    key = 'tests' if kind == 'lab' else 'exams'
    return jsonify({'query': q,
                    key: [r.to_dict(offers.get(r.id, [])) for r in rows],
                    'note': 'السعر المعتمد هو سعر الجهة — لا سعر قاموس'})


@lab_imaging_bp.route('/lab-tests/search', methods=['GET'])
def search_lab_tests():
    return _search('lab')


@lab_imaging_bp.route('/imaging/search', methods=['GET'])
def search_imaging():
    return _search('imaging')


@lab_imaging_bp.route('/exam-questions', methods=['GET'])
def exam_questions():
    from src.services.lab_imaging import getQuestionsForExam
    kind = request.args.get('kind') or ''
    try:
        exam_id = int(request.args.get('exam_id') or 0)
    except ValueError:
        exam_id = -1
    # exam_id=0 احتياطي الكتابة الحرة؛ غياب النوع وحده خطأ
    if kind not in ('lab', 'imaging') or exam_id < 0:
        return jsonify({'message': 'نوع الفحص ومعرفه مطلوبان'}), 400
    if exam_id:
        from src.models.lab_imaging import ImagingExam, LabTestCatalog
        model = LabTestCatalog if kind == 'lab' else ImagingExam
        if db.session.get(model, exam_id) is None:
            return jsonify(
                {'message': 'الفحص غير موجود في القاموس'}), 404
    contrast = request.args.get('contrast')
    rows = getQuestionsForExam(
        kind, exam_id, gender=request.args.get('gender'),
        age=request.args.get('age'),
        contrast=(None if contrast is None
                  else contrast in ('1', 'true', 'yes')))
    return jsonify({'questions': [q.to_dict() for q in rows]})


def _approved_provider(user, provider_type):
    from src.models.provider import ProviderRegistration
    return ProviderRegistration.query.filter_by(
        user_id=user.id, provider_type=provider_type,
        status='approved').first()


@lab_imaging_bp.route('/lab-tests/prices', methods=['POST'])
@token_required
def set_lab_price(current_user):
    from src.models.lab_imaging import (
        LabTestCatalog, LabTestPrice, ensure_lab_imaging_tables)
    from src.services.lab_imaging import seed_catalog
    seed_catalog()
    ensure_lab_imaging_tables()
    provider = _approved_provider(current_user, 'lab')
    if provider is None:
        return jsonify({'message': 'تسعير التحاليل لمعمل مسجل معتمد فقط'}), 403
    data = request.get_json(silent=True) or {}
    test = db.session.get(LabTestCatalog, data.get('test_id') or 0)
    if test is None:
        return jsonify({'message': 'التحليل غير موجود في القاموس'}), 404
    row = LabTestPrice.query.filter_by(
        lab_id=provider.id, test_id=test.id).first()
    if row is None:
        row = LabTestPrice(lab_id=provider.id,
                           lab_user_id=current_user.id, test_id=test.id)
        db.session.add(row)
    if 'price_egp' in data:
        from src.services.catalog_phase6 import valid_price
        price, error = valid_price(data['price_egp'])
        if error:
            return jsonify({'message': error}), 400
        row.price_egp = price
    if 'in_stock' in data:
        row.in_stock = bool(data['in_stock'])
    from src.models.catalog_review import ensure_catalog_phase6
    from src.services.catalog_phase6 import apply_offer_fields
    ensure_catalog_phase6()
    error = apply_offer_fields(row, data)
    if error:
        db.session.rollback()
        return jsonify({'message': error}), 400
    db.session.commit()
    return jsonify({'message': 'حُفظ سعر وتوافر معملك لهذا التحليل',
                    'test_id': test.id, 'price_egp': row.price_egp,
                    'in_stock': row.in_stock,
                    'duration_minutes': row.duration_minutes,
                    'preparation_note': row.preparation_note})


@lab_imaging_bp.route('/imaging/prices', methods=['POST'])
@token_required
def set_imaging_price(current_user):
    from src.models.lab_imaging import (
        ImagingExam, ImagingPrice, ensure_lab_imaging_tables)
    from src.services.lab_imaging import seed_catalog
    seed_catalog()
    ensure_lab_imaging_tables()
    provider = _approved_provider(current_user, 'radiology_center')
    if provider is None:
        return jsonify(
            {'message': 'تسعير الأشعة لمركز مسجل معتمد فقط'}), 403
    data = request.get_json(silent=True) or {}
    exam = db.session.get(ImagingExam, data.get('exam_id') or 0)
    if exam is None:
        return jsonify({'message': 'الفحص غير موجود في القاموس'}), 404
    row = ImagingPrice.query.filter_by(
        center_id=provider.id, exam_id=exam.id).first()
    if row is None:
        row = ImagingPrice(center_id=provider.id,
                           center_user_id=current_user.id,
                           exam_id=exam.id)
        db.session.add(row)
    if 'price_egp' in data:
        from src.services.catalog_phase6 import valid_price
        price, error = valid_price(data['price_egp'])
        if error:
            return jsonify({'message': error}), 400
        row.price_egp = price
    if 'available' in data:
        row.available = bool(data['available'])
    from src.models.catalog_review import ensure_catalog_phase6
    from src.services.catalog_phase6 import apply_offer_fields
    ensure_catalog_phase6()
    error = apply_offer_fields(row, data)
    if error:
        db.session.rollback()
        return jsonify({'message': error}), 400
    db.session.commit()
    return jsonify({'message': 'حُفظ سعر وتوافر مركزك لهذا الفحص',
                    'exam_id': exam.id, 'price_egp': row.price_egp,
                    'available': row.available,
                    'duration_minutes': row.duration_minutes,
                    'preparation_note': row.preparation_note})


# ── طلبات: تعليمات نهائية / استكمال / مراجعة إجابات / كلى ──────

def _load_request(kind, req_id):
    from src.models.lab_radiology import LabRequest, RadiologyRequest
    model = LabRequest if kind == 'lab' else RadiologyRequest
    return model.query.get(req_id)


def _center_denial(current_user, kind, item):
    from src.routes.lab_radiology import _authorize_center_action
    if kind == 'lab':
        return _authorize_center_action(
            current_user, item, 'lab_center_name',
            ('lab', 'laboratory'))
    return _authorize_center_action(
        current_user, item, 'radiology_center_name',
        ('radiology_center',))


def _notify(user_id, title, message, ref_type, ref_id):
    from src.models.notification import Notification
    db.session.add(Notification(
        user_id=user_id, title=title, message=message,
        type=ref_type, reference_id=ref_id, reference_type=ref_type))


def _notify_patient(item, kind, title, message):
    from src.models.patient import Patient
    patient = Patient.query.get(item.patient_id)
    ref = 'lab_request' if kind == 'lab' else 'radiology_request'
    targets = {item.requesting_user_id}
    if patient:
        targets.add(patient.user_id)
    for user_id in targets:
        _notify(user_id, title, message, ref, item.id)


def _store_private_file(current_user, item, kind, upload, category):
    """ملف طبي خاص B2 عبر منظومة المستندات — (doc, error_response)."""
    from src.models.protection import (
        MedicalDocument, ensure_protection_tables)
    from src.services.medical_documents import (
        MAX_DOCUMENT_BYTES, audit, detect_type, process_document)
    from src.services.storage_service import (
        StorageError, get_storage_service)
    ensure_protection_tables()
    data = upload.read()
    if not data or len(data) > MAX_DOCUMENT_BYTES:
        return None, (jsonify(
            {'message': 'حجم الملف يجب ألا يتجاوز 10 ميجابايت'}), 400)
    detected = detect_type(data)
    if detected is None:
        return None, (jsonify(
            {'message': 'نوع الملف غير مدعوم — PDF أو JPG أو PNG '
                        'أو WebP فقط'}), 400)
    content_type, ext = detected
    storage = get_storage_service()
    if not storage.is_configured:
        return None, (jsonify(
            {'message': 'تخزين الملفات الخاصة غير مهيأ حاليًا — '
                        'لم يُحفظ الملف'}), 503)
    processed, info = process_document(data, content_type)
    try:
        stored = storage.upload_file(
            processed, filename=f'document.{ext}',
            content_type=content_type, prefix='medical-documents')
    except StorageError:
        return None, (jsonify(
            {'message': 'فشل حفظ الملف — يمكن إعادة المحاولة'}), 502)
    if not stored:
        return None, (jsonify({'message': 'فشل حفظ الملف'}), 502)
    head = storage.head_file(stored['key'])
    if not head or head.get('sha256') != stored['sha256']:
        return None, (jsonify(
            {'message': 'تعذر التحقق من حفظ الملف'}), 502)
    # خصوصية: مركز الطلب فقط يصل للمستند — provider_user_id هو
    # مستخدم تسجيل المركز المسند للطلب، لا أي مركز آخر. رفع
    # المريض نفسه يربط المستند بمركز طلبه وحده لمراجعته.
    centre_user_id = None
    reg_id = getattr(item, 'provider_registration_id', None)
    if reg_id:
        from src.models.provider import ProviderRegistration
        reg = db.session.get(ProviderRegistration, reg_id)
        centre_user_id = reg.user_id if reg else None
    if centre_user_id is None:
        centre_name = (getattr(item, 'lab_center_name', None)
                       or getattr(item, 'radiology_center_name', None))
        if centre_name:
            from src.models.provider import ProviderRegistration
            reg = ProviderRegistration.query.filter_by(
                legal_name=centre_name, status='approved').first()
            centre_user_id = reg.user_id if reg else None
    doc = MedicalDocument(
        patient_id=item.patient_id, uploader_user_id=current_user.id,
        provider_user_id=(centre_user_id
                          or (current_user.id
                              if current_user.id
                              != item.requesting_user_id else None)),
        category=category, order_type=kind, order_id=item.id,
        facility_name=(getattr(item, 'lab_center_name', None)
                       or getattr(item, 'radiology_center_name', None)),
        content_type=content_type, status='completed',
        processing_status=info['method'],
        storage_key=stored['key'], size_bytes=stored['size'],
        sha256=stored['sha256'],
        original_sha256=info['original_sha256'],
        completed_at=datetime.utcnow())
    db.session.add(doc)
    db.session.flush()
    audit(doc.id, current_user.id, 'upload', 'success')
    return doc, None


def _instructions(kind, req_id, current_user):
    from src.models.lab_imaging import (
        RequestInstruction, ensure_lab_imaging_tables)
    ensure_lab_imaging_tables()
    item = _load_request(kind, req_id)
    if item is None:
        return jsonify({'message': 'الطلب غير موجود'}), 404
    if request.method == 'GET':
        from src.routes.lab_radiology import _can_access_request
        if not _can_access_request(current_user, item):
            return jsonify({'message': 'غير مصرح'}), 403
        rows = RequestInstruction.query.filter_by(
            request_kind=kind, request_id=req_id).order_by(
            RequestInstruction.id.desc()).all()
        return jsonify({
            'final_instruction': rows[0].to_dict() if rows else None,
            'history': [r.to_dict() for r in rows]})
    denial = _center_denial(current_user, kind, item)
    if denial:
        return denial
    text = (request.form.get('text') or '').strip() or None
    upload = request.files.get('file')
    if not text and not upload:
        return jsonify(
            {'message': 'اكتب تعليمات أو ارفع صورة/ملف تعليمات'}), 400
    doc = None
    if upload:
        doc, error = _store_private_file(
            current_user, item, kind, upload,
            'lab' if kind == 'lab' else 'radiology')
        if error:
            db.session.rollback()
            return error
    center_name = (getattr(item, 'lab_center_name', None)
                   or getattr(item, 'radiology_center_name', None))
    row = RequestInstruction(
        request_kind=kind, request_id=req_id,
        center_user_id=current_user.id, center_name=center_name,
        text=text, document_id=doc.id if doc else None)
    db.session.add(row)
    # تعليمات المركز النهائية وحدها تُعرض بعد الإرسال
    import json as _json
    if text:
        item.preparation_instructions = _json.dumps(
            [line.strip() for line in text.splitlines()
             if line.strip()], ensure_ascii=False)
    _notify_patient(item, kind, 'تعليمات تحضير من المركز',
                    'أرسل المركز تعليمات التحضير النهائية لطلبك — '
                    'راجعها في صفحة الطلبات.')
    db.session.commit()
    return jsonify({'message': 'أُرسلت تعليمات المركز النهائية للمريض',
                    'instruction': row.to_dict()}), 201


@lab_imaging_bp.route('/lab-requests/<int:req_id>/instructions',
                      methods=['GET', 'POST'])
@token_required
def lab_instructions(current_user, req_id):
    return _instructions('lab', req_id, current_user)


@lab_imaging_bp.route('/radiology-requests/<int:req_id>/instructions',
                      methods=['GET', 'POST'])
@token_required
def radiology_instructions(current_user, req_id):
    return _instructions('radiology', req_id, current_user)


def _request_info(kind, req_id, current_user):
    from src.models.lab_imaging import ensure_lab_imaging_tables
    ensure_lab_imaging_tables()
    item = _load_request(kind, req_id)
    if item is None:
        return jsonify({'message': 'الطلب غير موجود'}), 404
    denial = _center_denial(current_user, kind, item)
    if denial:
        return denial
    data = request.get_json(silent=True) or {}
    note = (data.get('note') or '').strip()
    if not note:
        return jsonify({'message': 'اكتب ما يحتاج استكمالًا'}), 400
    item.review_state = 'needs_info'
    item.availability_note = note
    _notify_patient(item, kind, 'المركز يحتاج استكمال بيانات',
                    f'طلب المركز استكمال بيانات طلبك: {note}')
    db.session.commit()
    return jsonify({'message': 'أُرسل طلب الاستكمال للمريض',
                    'review_state': item.review_state})


@lab_imaging_bp.route('/lab-requests/<int:req_id>/request-info',
                      methods=['POST'])
@token_required
def lab_request_info(current_user, req_id):
    return _request_info('lab', req_id, current_user)


@lab_imaging_bp.route('/radiology-requests/<int:req_id>/request-info',
                      methods=['POST'])
@token_required
def radiology_request_info(current_user, req_id):
    return _request_info('radiology', req_id, current_user)


def _complete_info(kind, req_id, current_user):
    """المريض استكمل: يعود الطلب لمراجعة المركز لا تأكيد تلقائي."""
    from src.models.lab_imaging import ensure_lab_imaging_tables
    from src.routes.lab_radiology import _can_access_request
    ensure_lab_imaging_tables()
    item = _load_request(kind, req_id)
    if item is None:
        return jsonify({'message': 'الطلب غير موجود'}), 404
    if not _can_access_request(current_user, item):
        return jsonify({'message': 'غير مصرح'}), 403
    if item.review_state != 'needs_info':
        return jsonify({'message': 'الطلب لا ينتظر استكمالًا'}), 400
    item.review_state = 'needs_center_review'
    from src.routes.lab_radiology import _notify_center
    center = (getattr(item, 'lab_center_name', None)
              or getattr(item, 'radiology_center_name', None))
    _notify_center(center, 'استكمل المريض بيانات الطلب',
                   f'استكمل المريض بيانات الطلب رقم #{item.id} — '
                   'راجعه للتأكيد.',
                   'lab_request' if kind == 'lab'
                   else 'radiology_request', item.id)
    db.session.commit()
    return jsonify({'message': 'أُرسل الاستكمال لمراجعة المركز',
                    'review_state': item.review_state})


@lab_imaging_bp.route('/lab-requests/<int:req_id>/complete-info',
                      methods=['POST'])
@token_required
def lab_complete_info(current_user, req_id):
    return _complete_info('lab', req_id, current_user)


@lab_imaging_bp.route('/radiology-requests/<int:req_id>/complete-info',
                      methods=['POST'])
@token_required
def radiology_complete_info(current_user, req_id):
    return _complete_info('radiology', req_id, current_user)


def _review_answers(kind, req_id, current_user):
    from src.models.lab_imaging import ExamAnswer, ensure_lab_imaging_tables
    ensure_lab_imaging_tables()
    item = _load_request(kind, req_id)
    if item is None:
        return jsonify({'message': 'الطلب غير موجود'}), 404
    denial = _center_denial(current_user, kind, item)
    if denial:
        return denial
    data = request.get_json(silent=True) or {}
    decision = data.get('decision') or 'accepted'
    if decision not in ('accepted', 'needs_info'):
        return jsonify({'message': 'قرار مراجعة غير صالح'}), 400
    rows = ExamAnswer.query.filter_by(
        request_kind=kind, request_id=req_id,
        review_status='needs_review').all()
    for row in rows:
        row.review_status = ('accepted' if decision == 'accepted'
                             else 'needs_review')
        row.review_result = data.get('note')
        row.reviewed_by = current_user.id
        row.reviewed_at = datetime.utcnow()
    if decision == 'accepted':
        item.review_state = 'none'
        _notify_patient(item, kind, 'راجع المركز إجاباتك',
                        'راجع المركز إجابات ما قبل الفحص — '
                        'سيؤكد الموعد أو يتواصل معك.')
    else:
        item.review_state = 'needs_info'
        item.availability_note = data.get('note')
        _notify_patient(item, kind, 'المركز يحتاج استكمال بيانات',
                        'راجع المركز إجاباتك ويحتاج استكمال بيانات '
                        'قبل تأكيد الموعد.')
    db.session.commit()
    return jsonify({'message': 'سُجلت مراجعة المركز للإجابات',
                    'reviewed': len(rows),
                    'review_state': item.review_state})


@lab_imaging_bp.route('/lab-requests/<int:req_id>/answers/review',
                      methods=['PUT'])
@token_required
def lab_review_answers(current_user, req_id):
    return _review_answers('lab', req_id, current_user)


@lab_imaging_bp.route('/radiology-requests/<int:req_id>/answers/review',
                      methods=['PUT'])
@token_required
def radiology_review_answers(current_user, req_id):
    return _review_answers('radiology', req_id, current_user)


@lab_imaging_bp.route('/radiology-requests/<int:req_id>/kidney-result',
                      methods=['POST'])
@token_required
def upload_kidney_result(current_user, req_id):
    from src.models.lab_imaging import (
        KidneyFunctionResult, ensure_lab_imaging_tables)
    from src.routes.lab_radiology import _can_access_request
    ensure_lab_imaging_tables()
    item = _load_request('radiology', req_id)
    if item is None:
        return jsonify({'message': 'الطلب غير موجود'}), 404
    if not _can_access_request(current_user, item):
        return jsonify({'message': 'غير مصرح'}), 403
    upload = request.files.get('file')
    if upload is None:
        return jsonify({'message': 'ارفع ملف نتيجة وظائف الكلى'}), 400
    test_date = None
    if request.form.get('test_date'):
        try:
            test_date = date.fromisoformat(request.form['test_date'])
        except ValueError:
            return jsonify({'message': 'تاريخ التحليل غير صالح'}), 400
    # ربط بالفحص المحدد: من الطلب نفسه، أو exam_id مرسل يطابق
    # فحوص الطلب — غير المطابق يرفض قبل الحفظ
    exam_id = getattr(item, 'exam_id', None)
    form_exam = request.form.get('exam_id')
    if form_exam:
        try:
            form_exam = int(form_exam)
        except ValueError:
            return jsonify({'message': 'معرف الفحص غير صالح'}), 400
        import json as _json
        try:
            order_exams = _json.loads(
                getattr(item, 'exams_json', None) or '[]')
        except Exception:
            order_exams = []
        known = {exam_id} | {
            e.get('exam_id') or e.get('item_id')
            for e in order_exams if isinstance(e, dict)}
        if form_exam not in known:
            return jsonify({
                'message': 'هذا الفحص ليس من فحوص هذا الطلب'}), 400
        exam_id = form_exam
    doc, error = _store_private_file(
        current_user, item, 'radiology', upload, 'lab')
    if error:
        db.session.rollback()
        return error
    row = KidneyFunctionResult(
        request_kind='radiology', request_id=req_id,
        patient_id=item.patient_id, exam_id=exam_id,
        document_id=doc.id,
        test_date=test_date, status='pending')
    db.session.add(row)
    from src.routes.lab_radiology import _notify_center
    _notify_center(item.radiology_center_name,
                   'نتيجة وظائف كلى بانتظار المراجعة',
                   f'رفع المريض نتيجة وظائف الكلى للطلب رقم '
                   f'#{item.id} — راجعها قبل تأكيد الموعد.',
                   'radiology_request', item.id)
    db.session.commit()
    return jsonify({
        'message': 'رُفعت نتيجة وظائف الكلى وحُفظت مضغوطة دون '
                   'فقد بياناتها — الرفع وحده ليس اعتمادًا، '
                   'وبانتظار مراجعة مختص المركز قبل تأكيد الموعد '
                   'عند اشتراط البروتوكول',
        'kidney_result': row.to_dict()}), 201


@lab_imaging_bp.route(
    '/radiology-requests/<int:req_id>/kidney-result/<int:result_id>/review',
    methods=['PUT'])
@token_required
def review_kidney_result(current_user, req_id, result_id):
    from src.models.lab_imaging import (
        KidneyFunctionResult, ensure_lab_imaging_tables)
    ensure_lab_imaging_tables()
    item = _load_request('radiology', req_id)
    if item is None:
        return jsonify({'message': 'الطلب غير موجود'}), 404
    denial = _center_denial(current_user, 'radiology', item)
    if denial:
        return denial
    row = KidneyFunctionResult.query.filter_by(
        id=result_id, request_id=req_id).first()
    if row is None:
        return jsonify({'message': 'نتيجة وظائف الكلى غير موجودة'}), 404
    data = request.get_json(silent=True) or {}
    decision = data.get('decision')
    if decision not in ('accepted', 'rejected'):
        return jsonify({'message': 'القرار مقبولة أو مرفوضة فقط'}), 400
    if decision == 'accepted':
        if not data.get('valid_until'):
            return jsonify({
                'message': 'حدد تاريخ انتهاء صلاحية النتيجة وفق '
                           'بروتوكول مركزك'}), 400
        try:
            row.valid_until = datetime.fromisoformat(
                str(data['valid_until']).replace('Z', '+00:00')
            ).replace(tzinfo=None)
        except ValueError:
            return jsonify({'message': 'تاريخ الصلاحية غير صالح'}), 400
        row.status = 'accepted'
        row.rejection_reason = None
    else:
        reason = (data.get('rejection_reason') or '').strip()
        if not reason:
            return jsonify({'message': 'سبب رفض النتيجة مطلوب'}), 400
        row.status = 'rejected'
        row.rejection_reason = reason
    row.protocol_ref = data.get('protocol_ref')
    row.protocol_version = data.get('protocol_version')
    row.reviewed_by = current_user.id
    row.reviewed_at = datetime.utcnow()
    _notify_patient(
        item, 'radiology', 'مراجعة نتيجة وظائف الكلى',
        'قُبلت نتيجة وظائف الكلى من المركز.' if decision == 'accepted'
        else f'رُفضت نتيجة وظائف الكلى: {row.rejection_reason}')
    db.session.commit()
    return jsonify({'message': 'سُجل قرار مختص المركز',
                    'kidney_result': row.to_dict()})
