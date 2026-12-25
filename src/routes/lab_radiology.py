"""
مسارات API لنظام طلبات التحاليل المخبرية والأشعة.

التحاليل:
  POST   /api/lab-requests                    — إنشاء طلب (يدعم تحاليل متعددة + رفع وثيقة + تحصيل منزلي)
  GET    /api/lab-requests                    — قائمة الطلبات (بحسب الدور)
  GET    /api/lab-requests/<id>               — تفاصيل طلب
  PUT    /api/lab-requests/<id>/approve       — اعتماد الطلب
  PUT    /api/lab-requests/<id>/reject        — رفض الطلب
  POST   /api/lab-requests/<id>/results       — رفع النتائج (multipart)
  POST   /api/lab-requests/<id>/notify        — إرسال الإشعارات + حفظ في السجل الطبي

الأشعة:
  POST   /api/radiology-requests              — إنشاء طلب (يدعم رفع وثيقة + مركز + موعد)
  GET    /api/radiology-requests              — قائمة الطلبات
  GET    /api/radiology-requests/<id>         — تفاصيل طلب
  PUT    /api/radiology-requests/<id>/approve — اعتماد الطلب (يحدد التجهيز والميعاد والتعليمات)
  PUT    /api/radiology-requests/<id>/reject  — رفض
  POST   /api/radiology-requests/<id>/images  — رفع الصور (multipart)
  POST   /api/radiology-requests/<id>/report  — رفع التقرير
  POST   /api/radiology-requests/<id>/share   — مشاركة النتائج + إشعار + حفظ في السجل الطبي
"""
import os
import json
import posixpath
import uuid
from datetime import datetime, date
from flask import Blueprint, request, jsonify, send_from_directory, current_app, g
from sqlalchemy import or_
from werkzeug.utils import secure_filename

from src.models.user    import db, User
from src.models.patient import Patient
from src.models.notification import Notification
from src.models.lab_radiology import LabRequest, RadiologyRequest
from src.models.medical_record import LabTest, Radiology
from src.models.medication import PharmacyOrder
from src.models.provider import ProviderRegistration
from src.models.doctor import Doctor
from src.models.appointment import Appointment
from src.models.egypt_healthcare import HealthcareDirectoryRecord
from src.routes.auth import token_required

lab_radiology_bp = Blueprint('lab_radiology', __name__)

# ─────────────────────────────────────────────────────────
# مجلد رفع الملفات
# ─────────────────────────────────────────────────────────
UPLOAD_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'static', 'uploads')
ALLOWED_EXTENSIONS = {'pdf', 'jpg', 'jpeg', 'png', 'gif', 'dcm', 'tiff', 'tif'}

def _ensure_upload_dir(subdir=''):
    path = os.path.join(UPLOAD_ROOT, subdir)
    os.makedirs(path, exist_ok=True)
    return path


def _allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def _save_uploaded_file(file_storage, subdir):
    """حفظ بفحص محتوى فعلي وفي B2 الخاص عند تهيئته (لا قرص مؤقت)."""
    from src.services.legacy_upload import save_legacy_upload
    from src.services.storage_service import StorageError
    try:
        return save_legacy_upload(
            file_storage, subdir, ALLOWED_EXTENSIONS, UPLOAD_ROOT)
    except StorageError:
        return None, None


def _normalize_upload_reference(path):
    """Normalize stored and requested paths to ``<subdir>/<filename>``."""
    normalized = posixpath.normpath(str(path or '').replace('\\', '/')).lstrip('/')
    if normalized.startswith('b2:legacy/'):
        normalized = normalized[len('b2:legacy/'):]
    for prefix in ('api/uploads/', 'uploads/'):
        if normalized.startswith(prefix):
            normalized = normalized[len(prefix):]
    return normalized


def _upload_path_matches(stored_path, subdir, requested_path):
    """Match both legacy filename-only values and newer relative paths."""
    stored = _normalize_upload_reference(stored_path)
    requested = _normalize_upload_reference(requested_path)
    if not stored or not requested:
        return False
    return (
        requested == stored
        or requested == f'{subdir}/{stored}'
        or stored == f'{subdir}/{requested}'
    )


def _can_access_patient_record(current_user, patient_id, requesting_user_id=None, uploader_ids=()):
    """Authorize a medical file through its owning patient or explicit actor."""
    if current_user.user_type in ('admin', 'super_admin') and not getattr(g, 'role_switched', False):
        return True
    if current_user.id == requesting_user_id or current_user.id in set(uploader_ids):
        return True
    return Patient.query.filter_by(
        id=patient_id,
        user_id=current_user.id,
    ).first() is not None


def _find_upload_record(filepath):
    """Return the record metadata that owns a stored upload path.

    4-tuple: (patient_id, requesting_user_id, uploader_ids,
    pharmacy_registration_id) — the last element is the assigned
    pharmacy's ProviderRegistration.id for prescription images,
    and None for lab/radiology files.
    """
    requested = _normalize_upload_reference(filepath)

    lab_rows = LabRequest.query.filter(or_(
        LabRequest.request_doc_path.isnot(None),
        LabRequest.result_file_path.isnot(None),
    )).all()
    for item in lab_rows:
        if _upload_path_matches(item.request_doc_path, 'lab_request_docs', requested):
            return item.patient_id, item.requesting_user_id, (item.result_uploaded_by,), None
        if _upload_path_matches(item.result_file_path, 'lab_results', requested):
            return item.patient_id, item.requesting_user_id, (item.result_uploaded_by,), None

    radiology_rows = RadiologyRequest.query.filter(or_(
        RadiologyRequest.request_doc_path.isnot(None),
        RadiologyRequest.image_paths_json.isnot(None),
        RadiologyRequest.report_file_path.isnot(None),
    )).all()
    for item in radiology_rows:
        if _upload_path_matches(item.request_doc_path, 'radiology_request_docs', requested):
            return item.patient_id, item.requesting_user_id, (
                item.images_uploaded_by,
                item.report_uploaded_by,
            ), None
        if any(
            _upload_path_matches(entry.get('path'), 'radiology_images', requested)
            for entry in item.image_paths
            if isinstance(entry, dict)
        ):
            return item.patient_id, item.requesting_user_id, (
                item.images_uploaded_by,
                item.report_uploaded_by,
            ), None
        if _upload_path_matches(item.report_file_path, 'radiology_reports', requested):
            return item.patient_id, item.requesting_user_id, (
                item.images_uploaded_by,
                item.report_uploaded_by,
            ), None

    pharmacy_rows = PharmacyOrder.query.filter(
        PharmacyOrder.prescription_image_path.isnot(None),
    ).all()
    for item in pharmacy_rows:
        if _upload_path_matches(item.prescription_image_path, 'prescription_images', requested):
            return item.patient_id, None, (), item.preferred_pharmacy_id

    from src.models.consultation import Consultation, ConsultationAttachment
    for att in ConsultationAttachment.query.all():
        if _upload_path_matches(att.file_path, 'consultations', requested):
            row = db.session.get(Consultation, att.consultation_id)
            if row:
                return None, row.patient_id, (row.doctor_id,), None

    return None


SERVICE_REQUEST_ROLES = {
    'admin', 'super_admin', 'doctor', 'nurse', 'hospital',
    'laboratory', 'lab', 'radiology', 'radiology_center',
}


def _provider_registration_ids(current_user):
    """معرفات تسجيل الجهة المعتمدة لهذا الحساب — أساس الوصول الوحيد."""
    role = getattr(g, 'current_role', current_user.user_type)
    query = ProviderRegistration.query.filter_by(
        user_id=current_user.id, status='approved')
    if role in ('lab', 'radiology_center'):
        query = query.filter_by(provider_type=role)
    return [r.id for r in query.all()]


def _unique_approved_registration(center_name, provider_type, kind):
    """إسناد عند الإنشاء فقط: اسم مركز يطابق جهة معتمدة واحدة بلا
    التباس يُربط بمعرفها الثابت فورًا؛ بعدها الوصول بالمعرف لا الاسم.
    تعدد نفس الاسم = لا إسناد (لا تخمين)."""
    name = (center_name or '').strip()
    if not name:
        return None
    regs = ProviderRegistration.query.filter_by(
        provider_type=provider_type, status='approved',
        legal_name=name).all()
    if len(regs) != 1:
        return None
    from src.services.order_flow import eligible_provider
    return eligible_provider(kind, regs[0].id)


def _provider_center_names(current_user):
    role = getattr(g, 'current_role', current_user.user_type)
    query = ProviderRegistration.query.filter_by(
        user_id=current_user.id, status='approved')
    if role in ('lab', 'radiology_center'):
        query = query.filter_by(provider_type=role)
    regs = query.all()
    return [r.legal_name.strip() for r in regs if r.legal_name and r.legal_name.strip()]

def _center_matches(center_name, names):
    center = (center_name or '').strip()
    if not center:
        return False
    return any(center == name or center in name or name in center for name in names)

def _notify_center(registration_id, title, message, ref_type, ref_id):
    """إشعار الجهة المسندة بمعرف التسجيل فقط؛ طلب بلا معرف لا يُشعر
    أي جهة بمطابقة الاسم (لا ادعاء إشعار بلا جهة مؤكدة)."""
    if not registration_id:
        return
    reg = db.session.get(ProviderRegistration, registration_id)
    if reg is None or reg.status != 'approved':
        return
    details = reg.details if isinstance(reg.details, dict) else {}
    if details.get('admin_role_account') and not details.get('published'):
        return
    _notify(reg.user_id, title, message, ref_type, ref_id)

def _center_booking_block(center_name, provider_type, when):
    """منع حجز موعد عند مركز مشترك خارج ساعاته/في إغلاقه (مرحلة 1).

    المركز من الدليل بلا حساب مشترك لا جدول له هنا فلا منع مخترع.
    """
    if not when or not center_name:
        return None
    from src.models.provider_foundation import booking_block_reason
    for reg in ProviderRegistration.query.filter_by(
            provider_type=provider_type, status='approved').all():
        details = reg.details if isinstance(reg.details, dict) else {}
        if details.get('admin_role_account') and not details.get('published'):
            continue
        if reg.legal_name and _center_matches(center_name, [reg.legal_name.strip()]):
            return booking_block_reason(reg.user_id, provider_type, when)
    return None


def _record(entity_type, item, to_status, current_user, previous, role, note=None):
    from src.models.provider_foundation import record_request_event
    record_request_event(
        entity_type, item.id, to_status, changed_by=current_user,
        from_status=previous, provider_user_id=current_user.id,
        provider_role=role, note=note)


def _can_access_request(current_user, item):
    if _can_access_patient_record(
        current_user,
        item.patient_id,
        getattr(item, 'requesting_user_id', None),
        (
            getattr(item, 'approved_by_user_id', None),
            getattr(item, 'result_uploaded_by', None),
            getattr(item, 'images_uploaded_by', None),
            getattr(item, 'report_uploaded_by', None),
        ),
    ):
        return True
    role = getattr(g, 'current_role', current_user.user_type)
    if role in ('admin', 'super_admin'):
        return True
    if role in ('lab', 'laboratory', 'radiology', 'radiology_center', 'hospital'):
        reg_id = getattr(item, 'provider_registration_id', None)
        return bool(reg_id) and reg_id in _provider_registration_ids(
            current_user)
    return False


ADMIN_ROLES = ('admin', 'super_admin')
LAB_CENTER_ROLES = ('lab', 'laboratory')
RADIOLOGY_CENTER_ROLES = ('radiology_center', 'radiology')


def _current_role(current_user):
    return getattr(g, 'current_role', None) or current_user.user_type


def _authorize_center_action(current_user, item, center_attr, allowed_roles):
    """اعتماد/رفض/رفع نتائج/إشعار: الأدمن، أو الجهة المسندة بمعرف
    التسجيل الثابت فقط — الاسم وحده لا يمنح أي إجراء. الدور وحده لا
    يكفي. يرجع None عند السماح أو (response, 403) عند الرفض."""
    role = _current_role(current_user)
    if role in ADMIN_ROLES:
        return None
    if role not in allowed_roles:
        return jsonify({'message': 'غير مصرح'}), 403
    reg_id = getattr(item, 'provider_registration_id', None)
    if not reg_id or reg_id not in _provider_registration_ids(current_user):
        return jsonify({'message': 'غير مصرح — هذا الطلب موجّه لمركز آخر'}), 403
    return None


def _has_documented_patient_relation(current_user, patient):
    """علاقة موثقة تسمح بإنشاء طلب تحليل/أشعة لمريض آخر.

    الأدمن، أو صاحب الملف نفسه، أو طبيب له موعد فعلي (غير ملغي) مع
    هذا المريض — نفس علاقة _doctor_patient_access في مسارات الطبيب.
    أي دور آخر بلا علاقة موثقة يُرفض بدل إنشاء طلب باسم مريض غريب.
    """
    role = _current_role(current_user)
    if role in ADMIN_ROLES:
        return True
    if patient.user_id == current_user.id:
        return True
    if role == 'doctor':
        doctor = Doctor.query.filter_by(user_id=current_user.id).first()
        if not doctor:
            return False
        return Appointment.query.filter(
            Appointment.doctor_id == doctor.id,
            Appointment.patient_id == patient.id,
            Appointment.status.notin_(('cancelled', 'no_show')),
        ).first() is not None
    return False


def _notify(user_id, title, message, ref_type, ref_id):
    n = Notification(
        user_id=user_id,
        title=title,
        message=message,
        type=ref_type,
        reference_id=ref_id,
        reference_type=ref_type,
    )
    db.session.add(n)


def _attach_patient_names(dicts):
    """إلحاق اسم المريض (patient_name) بكل قاموس طلب — استعلام واحد لكل الدفعة."""
    ids = [d.get('patient_id') for d in dicts if d.get('patient_id')]
    names = {}
    if ids:
        for p in Patient.query.filter(Patient.id.in_(ids)).all():
            full = ' '.join(x for x in (p.first_name, p.last_name) if x and str(x).strip())
            names[p.id] = full or None
    for d in dicts:
        d['patient_name'] = names.get(d.get('patient_id'))
    return dicts


def _get_patient_for_user(user):
    """إذا كان المستخدم مريضاً، أعِد سجل المريض. وإلا None."""
    if user.user_type == 'patient':
        return Patient.query.filter_by(user_id=user.id).first()
    return None


def _parse_bool(value):
    return value in (True, 'true', '1', 'yes', 'on')


def _parse_datetime(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return None


def _parse_instruction_list(value):
    """تحويل قيمة تعليمات (قائمة / نص JSON / نص بأسطر) إلى قائمة نصوص، أو None."""
    if value is None:
        return None
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            parsed = json.loads(text)
            if isinstance(parsed, list):
                return [str(v).strip() for v in parsed if str(v).strip()]
        except Exception:
            pass
        return [line.strip() for line in text.splitlines() if line.strip()]
    return None


def _validate_directory_center(name, facility_type):
    """لا تسمح الطلبات بمراكز مكتوبة عشوائياً إذا كان الدليل المستورد متاحاً."""
    name = (name or '').strip()
    if not name:
        return None
    record = HealthcareDirectoryRecord.query.filter(
        HealthcareDirectoryRecord.facility_type == facility_type,
        HealthcareDirectoryRecord.name_ar == name,
    ).first()
    if record:
        return record.name_ar
    # قواعد البيانات القديمة قد لا تحتوي على الاسم العربي نفسه؛ نقبل المطابقة الجزئية
    record = HealthcareDirectoryRecord.query.filter(
        HealthcareDirectoryRecord.facility_type == facility_type,
        db.or_(
            HealthcareDirectoryRecord.name_ar.ilike(f'%{name}%'),
            HealthcareDirectoryRecord.name_en.ilike(f'%{name}%'),
        ),
    ).first()
    return record.name_ar if record else None


def _catalog_answers(data):
    raw = data.get('answers') or data.get('answers_json') or []
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except Exception:
            raw = []
    return raw if isinstance(raw, list) else []


def _enrich(kind, dicts):
    try:
        from src.services.lab_imaging import enrich_request
        return [enrich_request(kind, d) for d in dicts]
    except Exception:
        return dicts


# تعليمات التحضير نسخة 4: خاص بالقاموس أو بذرة أو تعليمات المعمل
# — بلا صيام 8 افتراضي لأي تحليل خارج البذرة.
_LAB_PREP_BY_NAME = [
    (('صورة دم', 'complete blood'), 'لا يحتاج صيامًا عادة'),
    (('سكر صائم', 'سكر صيام', 'fasting glucose'),
     'صيام 8 ساعات (ماء مسموح)'),
    (('دهون', 'كولسترول', 'lipid', 'cholesterol'),
     'صيام 9–12 ساعة (ماء مسموح)'),
    (('وظائف الكبد', 'liver function'), 'لا يحتاج صيامًا عادة'),
    (('وظائف الكلى', 'kidney function'), 'لا يحتاج صيامًا عادة'),
    (('غدة درقية', 'thyroid'), 'يفضل سحب العينة صباحًا'),
    (('تحليل بول', 'urine analysis'),
     'عينة بول منتصف التبول من أول بول صباحي'),
    (('هيموجلوبين سكري', 'سكر تراكمي', 'hba1c'), 'لا يحتاج صيامًا'),
]


def _get_preparation_instructions(tests):
    """تحضير كل تحليل بترتيب القائمة وبلا تكرار."""
    from src.services.lab_imaging import LAB_PREPARATION_SEED
    instructions = []
    for entry in tests or []:
        if isinstance(entry, dict):
            text = entry.get('preparation')
            if not text and entry.get('code'):
                text = LAB_PREPARATION_SEED.get(entry['code'])
            name = entry.get('name', '')
        else:
            text, name = None, str(entry)
        if not text:
            lowered = str(name).lower()
            for keywords, seed_text in _LAB_PREP_BY_NAME:
                if any(k in lowered for k in keywords):
                    text = seed_text
                    break
        text = text or 'التحضير حسب تعليمات المعمل'
        if text not in instructions:
            instructions.append(text)
    return instructions or ['التحضير حسب تعليمات المعمل']


# ═══════════════════════════════════════════════════════════
# التحاليل المخبرية — Lab Requests
# ═══════════════════════════════════════════════════════════

@lab_radiology_bp.route('/lab-requests', methods=['POST'])
@token_required
def create_lab_request(current_user):
    """إنشاء طلب تحليل جديد — يدعم multipart لرفع وثيقة الطلب."""
    # يقبل JSON أو form-data
    if request.is_json:
        data = request.get_json(silent=True) or {}
    else:
        data = request.form.to_dict()

    # تحديد المريض
    role = getattr(g, 'current_role', None) or current_user.user_type
    if role == 'patient':
        patient = Patient.query.filter_by(user_id=current_user.id).first()
        if not patient:
            return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    else:
        patient_id = data.get('patient_id')
        if not patient_id:
            return jsonify({'message': 'معرّف المريض مطلوب'}), 400
        patient = Patient.query.get(patient_id)
        if not patient:
            return jsonify({'message': 'المريض غير موجود'}), 404
        if not _has_documented_patient_relation(current_user, patient):
            return jsonify({'message': 'غير مصرح — لا توجد علاقة موثقة بينك وبين هذا المريض'}), 403

    # التحاليل — قائمة JSON أو اسم واحد
    tests_raw = data.get('tests_json') or data.get('tests', '[]')
    if isinstance(tests_raw, str):
        try:
            tests = json.loads(tests_raw)
        except Exception:
            tests = []
    else:
        tests = tests_raw if isinstance(tests_raw, list) else []

    # اسم التحليل (للتوافق العكسي)
    test_name = data.get('test_name') or (tests[0].get('name') if tests else None)
    if not test_name:
        return jsonify({'message': 'اسم التحليل مطلوب'}), 400

    _reg = None
    if data.get('provider_registration_id'):
        from src.services.order_flow import eligible_provider
        _reg = eligible_provider('lab', data.get('provider_registration_id'))
        if _reg is None:
            return jsonify({'code': 'ORDER_NO_PROVIDER', 'message': 'الخدمة غير متاحة للطلب حاليًا: لا توجد جهة مسجلة معتمدة تستقبل هذا الطلب.'}), 409
        data['lab_center_name'] = _reg.legal_name
    if not (data.get('lab_center_name') or '').strip():
        return jsonify({'message': 'اختر مركز تحاليل من الدليل الطبي أولًا عشان الطلب يوصل لجهة محددة'}), 400
    if data.get('lab_center_name') and _reg is None:
        center = _validate_directory_center(data.get('lab_center_name'), 'Laboratory')
        if HealthcareDirectoryRecord.query.filter_by(facility_type='Laboratory').first() and not center:
            return jsonify({'message': 'اختر مركز تحاليل من الدليل الطبي الفعلي'}), 400
        data['lab_center_name'] = center or data.get('lab_center_name')
    if _reg is None:
        _reg = _unique_approved_registration(
            data.get('lab_center_name'), 'lab', 'lab')
    if _reg is None:
        # Phase1 بند1: جهة دليل بالاسم بلا حساب معتمد لا تستقبل طلبًا.
        return jsonify({'code': 'ORDER_NO_PROVIDER', 'message': 'الجهة المختارة موجودة في الدليل الطبي للتواصل فقط وليس لها حساب معتمد يستقبل الطلبات على صحتي. اختر معملًا مسجلًا معتمدًا أو تواصل مع الجهة مباشرة من الدليل.'}), 409

    # تعليمات التحضير
    prep_instructions = _get_preparation_instructions(tests or [{'name': test_name}])

    # التحصيل المنزلي
    home_collection = data.get('home_collection') in (True, 'true', '1', 'yes')
    collection_date = None
    if data.get('collection_date'):
        try:
            collection_date = date.fromisoformat(data['collection_date'])
        except Exception:
            pass

    scheduled_dt = None
    if data.get('scheduled_datetime'):
        try:
            scheduled_dt = datetime.fromisoformat(data['scheduled_datetime'])
        except Exception:
            pass

    block = _center_booking_block(
        data.get('lab_center_name'), 'lab', scheduled_dt)
    if block:
        return jsonify({'message': block}), 400

    # قاموس التحاليل: test_id لكل عنصر أو نص حر، وأسئلة بروتوكول
    from src.models.lab_imaging import LabTestCatalog, ensure_lab_imaging_tables
    from src.services.lab_imaging import save_answers, seed_catalog
    seed_catalog()
    ensure_lab_imaging_tables()
    catalog_ids = []
    for entry in tests:
        if not isinstance(entry, dict):
            continue
        tid = entry.get('test_id')
        if tid:
            row = db.session.get(LabTestCatalog, int(tid)) \
                if str(tid).isdigit() else None
            if row is None:
                return jsonify({'message': 'تحليل مختار غير موجود في القاموس'}), 400
            entry['test_id'] = row.id
            entry['name'] = entry.get('name') or row.name_ar
            entry['name_en'] = entry.get('name_en') or row.name_en
            entry['code'] = row.code
            entry['category'] = entry.get('category') or row.category
            entry['sample_type'] = entry.get('sample_type') \
                or row.sample_type
            if row.preparation:
                entry['preparation'] = row.preparation
            if row.id not in catalog_ids:
                catalog_ids.append(row.id)
    if data.get('test_id') and not catalog_ids:
        row = db.session.get(LabTestCatalog, int(data['test_id'])) \
            if str(data['test_id']).isdigit() else None
        if row is None:
            return jsonify({'message': 'التحليل غير موجود في القاموس'}), 400
        catalog_ids.append(row.id)
        if not tests:
            tests = [{'name': row.name_ar, 'name_en': row.name_en,
                      'code': row.code, 'category': row.category,
                      'sample_type': row.sample_type,
                      'test_id': row.id}]
            test_name = row.name_ar
    # تحضير بعد معرفة أكواد القاموس: خاص أو بذرة أو تعليمات معمل
    prep_instructions = _get_preparation_instructions(
        tests or [{'name': test_name}])

    lab_req = LabRequest(
        patient_id=patient.id,
        requesting_user_id=current_user.id,
        test_name=test_name,
        tests_json=json.dumps(tests, ensure_ascii=False),
        test_category=data.get('test_category'),
        urgency=data.get('urgency', 'routine'),
        clinical_notes=data.get('clinical_notes'),
        ordering_doctor=data.get('ordering_doctor'),
        lab_center_name=data.get('lab_center_name'),
        preparation_instructions=json.dumps(prep_instructions, ensure_ascii=False),
        preparation_notes=data.get('preparation_notes'),
        scheduled_datetime=scheduled_dt,
        home_collection=home_collection,
        collection_address=data.get('collection_address'),
        collection_lat=float(data['collection_lat']) if data.get('collection_lat') else None,
        collection_lng=float(data['collection_lng']) if data.get('collection_lng') else None,
        collection_date=collection_date,
        collection_time=data.get('collection_time'),
        collection_staff_name=data.get('collection_staff_name'),
        catalog_test_id=catalog_ids[0] if catalog_ids else None,
        provider_registration_id=(_reg.id if _reg else None),
        flow_status='submitted', submitted_at=datetime.utcnow(),
        status='requested',
    )
    db.session.add(lab_req)
    db.session.flush()
    has_free_test = any(
        isinstance(e, dict) and e.get('name') and not e.get('test_id')
        for e in tests)
    answer_exam_ids = catalog_ids + ([0] if has_free_test else [])
    item_names = {
        e['test_id']: e.get('name') for e in tests
        if isinstance(e, dict) and e.get('test_id')}
    if has_free_test:
        item_names[0] = next(
            e.get('name') for e in tests
            if isinstance(e, dict) and e.get('name')
            and not e.get('test_id'))
    error, needs_review = save_answers(
        'lab', lab_req.id, patient.id, 'lab', answer_exam_ids,
        _catalog_answers(data), patient=patient,
        item_names=item_names)
    if error:
        db.session.rollback()
        return jsonify({'message': error}), 400
    if needs_review:
        lab_req.review_state = 'needs_center_review'
    _record('lab_request', lab_req, 'requested', current_user, None, role)

    # رفع وثيقة الطلب الأصلي
    if 'request_doc' in request.files:
        saved_name, _ = _save_uploaded_file(request.files['request_doc'], 'lab_request_docs')
        if saved_name:
            lab_req.request_doc_path = saved_name
            lab_req.request_doc_name = request.files['request_doc'].filename

    db.session.commit()

    _notify_center(lab_req.provider_registration_id, 'طلب تحليل جديد',
                   f'وصلك طلب تحليل جديد رقم #{lab_req.id} على صحتي.',
                   'lab_request', lab_req.id)
    # إشعار المريض بتأكيد الطلب
    _notify(
        patient.user_id,
        'تم إرسال طلب التحليل',
        f'تم إرسال طلب التحليل رقم #{lab_req.id} "{test_name}" بنجاح. ستتلقى إشعاراً عند الاعتماد.',
        'lab_request', lab_req.id,
    )
    db.session.commit()
    return jsonify(lab_req.to_dict()), 201


def _owned_request(current_user, model, req_id):
    """طلب قابل للتعديل/الحذف من هذا الحساب فقط: الأدمن، أو المريض
    صاحب الطلب، أو من أنشأ الطلب نفسه. كل الأدوار الأخرى (طبيب آخر،
    مركز، ممرض...) مقيدة بكونها صاحبة الطلب — لا وصول بالدور وحده."""
    item = model.query.get_or_404(req_id)
    role = _current_role(current_user)
    if role in ADMIN_ROLES:
        return item
    if role == 'patient':
        patient = Patient.query.filter_by(user_id=current_user.id).first()
        if patient and item.patient_id == patient.id:
            return item
        return None
    if item.requesting_user_id == current_user.id:
        return item
    return None


@lab_radiology_bp.route('/lab-requests/<int:req_id>', methods=['PUT'])
@token_required
def update_lab_request(current_user, req_id):
    item = _owned_request(current_user, LabRequest, req_id)
    if not item:
        return jsonify({'message': 'غير مصرح'}), 403
    if item.status not in ('requested', 'approved'):
        return jsonify({'message': 'لا يمكن تعديل طلب مكتمل أو مرفوض'}), 400
    data = request.get_json(silent=True) or {}
    tests = data.get('tests', item.tests)
    if not isinstance(tests, list) or not tests or any(not isinstance(t, dict) or not t.get('name') for t in tests):
        return jsonify({'message': 'يجب إدخال تحليل واحد على الأقل'}), 400
    item.tests_json = json.dumps(tests, ensure_ascii=False)
    item.test_name = tests[0]['name']
    item.test_category = tests[0].get('category', item.test_category)
    # بعد الاعتماد يكون ردّ المركز (التجهيز والميعاد والتعليمات) نهائياً —
    # لا نعيد توليد تعليمات التحضير ولا نسمح بتغييرها من هنا.
    if item.status != 'approved':
        item.preparation_instructions = json.dumps(
            _get_preparation_instructions(tests), ensure_ascii=False
        )
    if 'lab_center_name' in data and (data['lab_center_name'] or '').strip() != (item.lab_center_name or '').strip():
        _reg = _unique_approved_registration(
            data.get('lab_center_name'), 'lab', 'lab')
        if _reg is None:
            return jsonify({'code': 'ORDER_NO_PROVIDER', 'message': 'لا يمكن نقل الطلب لجهة دليل بلا حساب معتمد يستقبل الطلبات. اختر معملًا مسجلًا معتمدًا.'}), 409
        item.provider_registration_id = _reg.id
        item.lab_center_name = _reg.legal_name
    for field in ('urgency', 'clinical_notes', 'ordering_doctor',
                  'collection_address', 'collection_time',
                  'collection_staff_name'):
        if field in data:
            setattr(item, field, data[field])
    if 'home_collection' in data:
        item.home_collection = bool(data['home_collection'])
    if item.status != 'approved':
        if 'preparation_notes' in data:
            item.preparation_notes = data['preparation_notes']
        if 'scheduled_datetime' in data:
            item.scheduled_datetime = _parse_datetime(data['scheduled_datetime'])
    if 'collection_date' in data:
        try:
            item.collection_date = date.fromisoformat(data['collection_date']) if data['collection_date'] else None
        except ValueError:
            return jsonify({'message': 'تاريخ السحب غير صالح'}), 400
    answers = _catalog_answers(data)
    if answers:
        from src.models.lab_imaging import ExamAnswer
        from src.services.lab_imaging import save_answers
        saved_ids = {a.question_id for a in ExamAnswer.query.filter_by(
            request_kind='lab', request_id=item.id).all()}
        fresh = [a for a in answers
                 if a.get('question_id') not in saved_ids]
        catalog_ids = [t['test_id'] for t in tests if t.get('test_id')]
        if any(not t.get('test_id') for t in tests):
            catalog_ids.append(0)
        patient = Patient.query.get(item.patient_id)
        error, needs_review = save_answers(
            'lab', item.id, item.patient_id, 'lab', catalog_ids,
            fresh, patient=patient)
        if error:
            db.session.rollback()
            return jsonify({'message': error}), 400
        if needs_review:
            item.review_state = 'needs_center_review'
    db.session.commit()
    return jsonify(item.to_dict())


@lab_radiology_bp.route('/lab-requests/<int:req_id>', methods=['DELETE'])
@token_required
def delete_lab_request(current_user, req_id):
    item = _owned_request(current_user, LabRequest, req_id)
    if not item:
        return jsonify({'message': 'غير مصرح'}), 403
    if item.status not in ('requested', 'rejected'):
        return jsonify({'message': 'لا يمكن حذف طلب تمت معالجته'}), 400
    db.session.delete(item)
    db.session.commit()
    return jsonify({'message': 'تم حذف الطلب'})


@lab_radiology_bp.route('/lab-requests', methods=['GET'])
@token_required
def list_lab_requests(current_user):
    """قائمة الطلبات — بحسب دور المستخدم."""
    role = getattr(g, 'current_role', None) or current_user.user_type
    if role == 'patient':
        patient = Patient.query.filter_by(user_id=current_user.id).first()
        if not patient:
            return jsonify([]), 200
        requests_q = LabRequest.query.filter_by(patient_id=patient.id)
    elif role in ('admin', 'super_admin'):
        requests_q = LabRequest.query
    elif role in ('lab', 'laboratory', 'hospital'):
        reg_ids = _provider_registration_ids(current_user)
        requests_q = LabRequest.query.filter(
            LabRequest.provider_registration_id.in_(reg_ids)
        ) if reg_ids else LabRequest.query.filter_by(id=-1)
    else:
        requests_q = LabRequest.query.filter_by(requesting_user_id=current_user.id)

    status_filter = request.args.get('status')
    if status_filter:
        requests_q = requests_q.filter_by(status=status_filter)

    items = requests_q.order_by(LabRequest.created_at.desc()).all()
    return jsonify(_enrich('lab', _attach_patient_names([r.to_dict() for r in items]))), 200


@lab_radiology_bp.route('/lab-requests/<int:req_id>', methods=['GET'])
@token_required
def get_lab_request(current_user, req_id):
    lab_req = LabRequest.query.get_or_404(req_id)
    if not _can_access_request(current_user, lab_req):
        return jsonify({'message': 'غير مصرح'}), 403
    return jsonify(_enrich('lab', _attach_patient_names([lab_req.to_dict()]))[0]), 200


@lab_radiology_bp.route('/lab-requests/<int:req_id>/approve', methods=['PUT'])
@token_required
def approve_lab_request(current_user, req_id):
    """اعتماد طلب التحليل — للمختبر أو المسؤول."""
    lab_req = LabRequest.query.get_or_404(req_id)
    denial = _authorize_center_action(
        current_user, lab_req, 'lab_center_name', LAB_CENTER_ROLES)
    if denial:
        return denial
    if lab_req.status != 'requested':
        return jsonify({'message': f'الطلب بحالة "{lab_req.status}" ولا يمكن اعتماده'}), 400
    from src.services.lab_imaging import confirmation_block
    block = confirmation_block('lab', lab_req)
    if block:
        return jsonify({'message': block}), 409
    data = request.get_json(silent=True) or {}
    if data.get('price_egp') is not None:
        lab_req.confirmed_price_egp = data['price_egp']
    if data.get('availability_note') is not None:
        lab_req.availability_note = data['availability_note']
    lab_req.status              = 'approved'
    _record('lab_request', lab_req, 'approved', current_user, 'requested', 'lab')
    lab_req.approved_by_user_id = current_user.id
    lab_req.approved_at         = datetime.utcnow()
    lab_req.approval_notes      = data.get('approval_notes', '')
    # ردّ المركز: التجهيز والميعاد والتعليمات لكل فحص
    prep = _parse_instruction_list(data.get('preparation_instructions'))
    if prep is not None:
        lab_req.preparation_instructions = json.dumps(prep, ensure_ascii=False)
    if data.get('preparation_notes') is not None:
        lab_req.preparation_notes = data['preparation_notes']
    if data.get('scheduled_datetime'):
        lab_req.scheduled_datetime = _parse_datetime(data['scheduled_datetime'])
    if data.get('collection_staff_name'):
        lab_req.collection_staff_name = data['collection_staff_name']
    db.session.commit()

    appt = lab_req.scheduled_datetime.strftime('%Y-%m-%d %H:%M') if lab_req.scheduled_datetime else ''
    msg = f'تم اعتماد طلبك للتحليل "{lab_req.test_name}".'
    if appt:
        msg += f' موعدك: {appt}.'
    msg += ' راجع تعليمات التجهيز في صفحة الطلبات.'
    _notify(
        lab_req.requesting_user_id,
        'تم اعتماد طلب التحليل',
        msg,
        'lab_request', lab_req.id,
    )
    patient = Patient.query.get(lab_req.patient_id)
    if patient and patient.user_id != lab_req.requesting_user_id:
        _notify(
            patient.user_id,
            'تم اعتماد طلب التحليل',
            msg,
            'lab_request', lab_req.id,
        )
    db.session.commit()
    return jsonify(lab_req.to_dict()), 200


@lab_radiology_bp.route('/lab-requests/<int:req_id>/reject', methods=['PUT'])
@token_required
def reject_lab_request(current_user, req_id):
    """رفض طلب التحليل."""
    lab_req = LabRequest.query.get_or_404(req_id)
    denial = _authorize_center_action(
        current_user, lab_req, 'lab_center_name', LAB_CENTER_ROLES)
    if denial:
        return denial
    if lab_req.status not in ('requested',):
        return jsonify({'message': 'الطلب لا يمكن رفضه في حالته الحالية'}), 400
    data = request.get_json(silent=True) or {}
    lab_req.status           = 'rejected'
    _record('lab_request', lab_req, 'rejected', current_user, 'requested', 'lab', None)
    lab_req.rejection_reason = data.get('rejection_reason', '')
    db.session.commit()

    _notify(
        lab_req.requesting_user_id,
        'تم رفض طلب التحليل',
        f'تم رفض طلبك للتحليل "{lab_req.test_name}". السبب: {lab_req.rejection_reason}',
        'lab_request', lab_req.id,
    )
    db.session.commit()
    return jsonify(lab_req.to_dict()), 200


@lab_radiology_bp.route('/lab-requests/<int:req_id>/results', methods=['POST'])
@token_required
def upload_lab_results(current_user, req_id):
    """رفع نتائج التحليل — نص + ملف اختياري."""
    lab_req = LabRequest.query.get_or_404(req_id)
    denial = _authorize_center_action(
        current_user, lab_req, 'lab_center_name', LAB_CENTER_ROLES)
    if denial:
        return denial
    if lab_req.status == 'rejected':
        return jsonify({'message': 'لا يمكن رفع نتائج لطلب مرفوض'}), 400

    if request.is_json:
        data = request.get_json(silent=True) or {}
    else:
        data = request.form.to_dict()

    lab_req.lab_name              = data.get('lab_name', lab_req.lab_name)
    lab_req.result_value          = data.get('result_value')
    lab_req.result_unit           = data.get('result_unit')
    lab_req.reference_range       = data.get('reference_range')
    lab_req.result_status         = data.get('result_status', 'normal')
    lab_req.result_interpretation = data.get('result_interpretation')
    lab_req.result_uploaded_at    = datetime.utcnow()
    lab_req.result_uploaded_by    = current_user.id
    lab_req.status                = 'results_uploaded'
    _record('lab_request', lab_req, 'results_uploaded', current_user, None, 'lab')

    if 'result_file' in request.files:
        saved_name, _ = _save_uploaded_file(request.files['result_file'], 'lab_results')
        if saved_name:
            lab_req.result_file_path = saved_name
            lab_req.result_file_name = request.files['result_file'].filename

    db.session.commit()
    return jsonify(lab_req.to_dict()), 200


@lab_radiology_bp.route('/lab-requests/<int:req_id>/notify', methods=['POST'])
@token_required
def notify_lab_results(current_user, req_id):
    """إرسال إشعار بنتائج التحليل للطبيب والمريض + حفظ في السجل الطبي."""
    lab_req = LabRequest.query.get_or_404(req_id)
    denial = _authorize_center_action(
        current_user, lab_req, 'lab_center_name', LAB_CENTER_ROLES)
    if denial:
        return denial
    if lab_req.status != 'results_uploaded':
        return jsonify({'message': 'لا توجد نتائج لإرسال إشعار عنها'}), 400

    patient    = Patient.query.get(lab_req.patient_id)
    msg_result = f'نتيجة: {lab_req.result_value} {lab_req.result_unit or ""} ({lab_req.result_status or ""})'

    # إشعار المريض
    if patient:
        _notify(
            patient.user_id,
            f'نتائج تحليل "{lab_req.test_name}" جاهزة',
            f'{msg_result}. يرجى مراجعة طبيبك لمناقشة النتائج.',
            'lab_request', lab_req.id,
        )

    # إشعار صاحب الطلب (إذا كان طبيباً أو مختلفاً عن المريض)
    if lab_req.requesting_user_id != (patient.user_id if patient else None):
        _notify(
            lab_req.requesting_user_id,
            f'نتائج التحليل "{lab_req.test_name}" جاهزة',
            f'المريض: {patient.first_name} {patient.last_name if patient else ""}. {msg_result}.',
            'lab_request', lab_req.id,
        )

    lab_req.notified_at = datetime.utcnow()
    lab_req.status      = 'completed'
    _record('lab_request', lab_req, 'completed', current_user, 'results_uploaded', 'lab')

    # ── حفظ في السجل الطبي تلقائياً ──────────────────────
    if patient:
        try:
            lab_test = LabTest(
                patient_id=patient.id,
                test_name=lab_req.test_name,
                test_category=lab_req.test_category,
                test_date=date.today(),
                lab_name=lab_req.lab_name or lab_req.lab_center_name,
                ordering_doctor=lab_req.ordering_doctor,
                result_value=lab_req.result_value,
                unit=lab_req.result_unit,
                reference_range=lab_req.reference_range,
                status=lab_req.result_status or 'normal',
                interpretation=lab_req.result_interpretation,
                notes=f'مرجع طلب التحليل: #{lab_req.id}',
            )
            db.session.add(lab_test)
        except Exception:
            pass   # لا تفشل الإشعار بسبب خطأ في السجل الطبي

    db.session.commit()
    return jsonify({'message': 'تم إرسال الإشعارات بنجاح', 'request': lab_req.to_dict()}), 200


# ═══════════════════════════════════════════════════════════
# الأشعة والتصوير الطبي — Radiology Requests
# ═══════════════════════════════════════════════════════════

@lab_radiology_bp.route('/radiology-requests', methods=['POST'])
@token_required
def create_radiology_request(current_user):
    """إنشاء طلب أشعة جديد — يدعم رفع وثيقة الطلب + مركز + موعد."""
    if request.is_json:
        data = request.get_json(silent=True) or {}
    else:
        data = request.form.to_dict()

    role = getattr(g, 'current_role', None) or current_user.user_type
    if role == 'patient':
        patient = Patient.query.filter_by(user_id=current_user.id).first()
        if not patient:
            return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    else:
        patient_id = data.get('patient_id')
        if not patient_id:
            return jsonify({'message': 'معرّف المريض مطلوب'}), 400
        patient = Patient.query.get(patient_id)
        if not patient:
            return jsonify({'message': 'المريض غير موجود'}), 404
        if not _has_documented_patient_relation(current_user, patient):
            return jsonify({'message': 'غير مصرح — لا توجد علاقة موثقة بينك وبين هذا المريض'}), 403

    # نسخة 4: قائمة فحوص مضافة؛ payload القديم بفحص واحد يعمل كما هو
    exams_raw = data.get('exams_json') or data.get('exams') or []
    if isinstance(exams_raw, str):
        try:
            exams_raw = json.loads(exams_raw)
        except Exception:
            exams_raw = []
    exams = [e for e in exams_raw if isinstance(e, dict)] \
        if isinstance(exams_raw, list) else []
    if exams and not data.get('scan_type'):
        data['scan_type'] = exams[0].get('scan_type') or 'other'
    if exams and not data.get('body_part'):
        data['body_part'] = exams[0].get('body_part') \
            or exams[0].get('body_part_label') or exams[0].get('name')
    if not data.get('scan_type') or not data.get('body_part'):
        return jsonify({'message': 'نوع الأشعة والجزء المصوَّر مطلوبان'}), 400

    _reg = None
    if data.get('provider_registration_id'):
        from src.services.order_flow import eligible_provider
        _reg = eligible_provider('radiology', data.get('provider_registration_id'))
        if _reg is None:
            return jsonify({'code': 'ORDER_NO_PROVIDER', 'message': 'الخدمة غير متاحة للطلب حاليًا: لا توجد جهة مسجلة معتمدة تستقبل هذا الطلب.'}), 409
        data['radiology_center_name'] = _reg.legal_name
    if not (data.get('radiology_center_name') or '').strip():
        return jsonify({'message': 'اختر مركز أشعة من الدليل الطبي أولًا عشان الطلب يوصل لجهة محددة'}), 400
    if data.get('radiology_center_name') and _reg is None:
        center = _validate_directory_center(data.get('radiology_center_name'), 'Radiology Center')
        if HealthcareDirectoryRecord.query.filter_by(facility_type='Radiology Center').first() and not center:
            return jsonify({'message': 'اختر مركز أشعة من الدليل الطبي الفعلي'}), 400
        data['radiology_center_name'] = center or data.get('radiology_center_name')
    if _reg is None:
        _reg = _unique_approved_registration(
            data.get('radiology_center_name'),
            'radiology_center', 'radiology')
    if _reg is None:
        return jsonify({'code': 'ORDER_NO_PROVIDER', 'message': 'الجهة المختارة موجودة في الدليل الطبي للتواصل فقط وليس لها حساب معتمد يستقبل الطلبات على صحتي. اختر مركز أشعة مسجلًا معتمدًا أو تواصل مع الجهة مباشرة من الدليل.'}), 409

    try:
        patient_weight = float(data['patient_weight']) if data.get('patient_weight') else None
    except (TypeError, ValueError):
        return jsonify({'message': 'وزن المريض غير صالح'}), 400
    checklist = data.get('preparation_checklist', [])
    if isinstance(checklist, str):
        try:
            checklist = json.loads(checklist)
        except Exception:
            checklist = [checklist] if checklist else []
    if not isinstance(checklist, list):
        checklist = []

    scheduled_dt = None
    if data.get('scheduled_datetime'):
        try:
            scheduled_dt = datetime.fromisoformat(data['scheduled_datetime'])
        except Exception:
            pass

    block = _center_booking_block(
        data.get('radiology_center_name'), 'radiology_center', scheduled_dt)
    if block:
        return jsonify({'message': block}), 400

    # قاموس الأشعة: exam_id أو نص حر، وصبغة من الفحص المختار
    from src.models.lab_imaging import ImagingExam, ensure_lab_imaging_tables
    from src.services.lab_imaging import save_answers, seed_catalog
    seed_catalog()
    ensure_lab_imaging_tables()
    catalog_exam = None
    if data.get('exam_id'):
        catalog_exam = db.session.get(ImagingExam, int(data['exam_id'])) \
            if str(data['exam_id']).isdigit() else None
        if catalog_exam is None:
            return jsonify({'message': 'فحص الأشعة غير موجود في القاموس'}), 400
    from src.services.lab_imaging import imaging_preparation_for
    catalog_ids = []
    for entry in exams:
        exam_id = entry.get('exam_id')
        if exam_id:
            row = db.session.get(ImagingExam, int(exam_id)) \
                if str(exam_id).isdigit() else None
            if row is None:
                return jsonify(
                    {'message': 'فحص الأشعة غير موجود في القاموس'}), 400
            entry['exam_id'] = row.id
            entry['name'] = entry.get('name') or row.name_ar
            entry['name_en'] = entry.get('name_en') or row.name_en
            entry['code'] = row.code
            entry['modality'] = row.modality
            entry['body_part_code'] = row.body_part
            entry['uses_contrast'] = bool(row.uses_contrast)
            if row.preparation:
                entry['preparation'] = row.preparation
            if row.id not in catalog_ids:
                catalog_ids.append(row.id)
        entry['preparation'] = entry.get('preparation') \
            or imaging_preparation_for(entry)
    if catalog_exam is not None and catalog_exam.id not in catalog_ids:
        catalog_ids.insert(0, catalog_exam.id)
    if not exams and catalog_exam is not None:
        exams = [{
            'exam_id': catalog_exam.id, 'name': catalog_exam.name_ar,
            'name_en': catalog_exam.name_en, 'code': catalog_exam.code,
            'modality': catalog_exam.modality,
            'body_part': data.get('body_part'),
            'body_part_code': catalog_exam.body_part,
            'scan_type': data.get('scan_type'),
            'uses_contrast': bool(catalog_exam.uses_contrast),
            'preparation': imaging_preparation_for(catalog_exam),
            'clinical_reason': data.get('clinical_reason') or '',
        }]
    any_contrast = _parse_bool(data.get('uses_contrast')) or any(
        e.get('uses_contrast') for e in exams)
    free_contrast = any(
        e.get('uses_contrast') and not e.get('exam_id') for e in exams)
    has_free_exam = any(not e.get('exam_id') for e in exams)
    if exams and not checklist:
        checklist = list(dict.fromkeys(
            e['preparation'] for e in exams if e.get('preparation')))
    clinical_reason = data.get('clinical_reason')
    if exams and any(e.get('clinical_reason') for e in exams):
        clinical_reason = '\n'.join(
            f"{e.get('name') or e.get('body_part') or 'فحص'}: "
            f"{e['clinical_reason']}"
            for e in exams if e.get('clinical_reason'))

    rad_req = RadiologyRequest(
        patient_id=patient.id,
        requesting_user_id=current_user.id,
        scan_type=data['scan_type'],
        body_part=data['body_part'],
        urgency=data.get('urgency', 'routine'),
        clinical_reason=clinical_reason,
        ordering_doctor=data.get('ordering_doctor'),
        radiology_center_name=data.get('radiology_center_name'),
        scheduled_datetime=scheduled_dt,
        body_part_code=data.get('body_part_code'),
        patient_weight=patient_weight,
        requires_sedation=_parse_bool(data.get('requires_sedation')),
        uses_contrast=any_contrast,
        preparation_required=bool(checklist) or _parse_bool(
            data.get('preparation_required')),
        preparation_checklist_json=json.dumps(checklist, ensure_ascii=False),
        exam_id=(catalog_ids[0] if catalog_ids else None),
        exams_json=json.dumps(exams, ensure_ascii=False),
        provider_registration_id=(_reg.id if _reg else None),
        flow_status='submitted', submitted_at=datetime.utcnow(),
        status='requested',
    )
    if any_contrast:
        rad_req.uses_contrast = True
    db.session.add(rad_req)
    db.session.flush()
    answer_exam_ids = catalog_ids + ([0] if has_free_exam else [])
    item_names = {
        e['exam_id']: e.get('name') for e in exams if e.get('exam_id')}
    if has_free_exam:
        item_names[0] = next(
            (e.get('name') or e.get('body_part') for e in exams
             if not e.get('exam_id')), '')
    error, needs_review = save_answers(
        'radiology', rad_req.id, patient.id, 'imaging',
        answer_exam_ids, _catalog_answers(data), patient=patient,
        contrast=free_contrast if has_free_exam else None,
        item_names=item_names)
    if error:
        db.session.rollback()
        return jsonify({'message': error}), 400
    if needs_review:
        rad_req.review_state = 'needs_center_review'
    _record('radiology_request', rad_req, 'requested', current_user, None, role)

    # رفع وثيقة الطلب الأصلي (PDF/صورة)
    if 'request_doc' in request.files:
        saved_name, _ = _save_uploaded_file(request.files['request_doc'], 'radiology_request_docs')
        if saved_name:
            rad_req.request_doc_path = saved_name
            rad_req.request_doc_name = request.files['request_doc'].filename

    db.session.commit()

    _notify_center(rad_req.provider_registration_id, 'طلب أشعة جديد',
                   f'وصلك طلب أشعة جديد رقم #{rad_req.id} على صحتي.',
                   'radiology_request', rad_req.id)
    # إشعار المريض بتأكيد الطلب
    _notify(
        patient.user_id,
        'تم إرسال طلب الأشعة',
        f'تم إرسال طلب الأشعة رقم #{rad_req.id} "{data["scan_type"]} — {data["body_part"]}" بنجاح. سيتواصل المركز بتعليمات التحضير إن لزم.',
        'radiology_request', rad_req.id,
    )
    db.session.commit()
    return jsonify(rad_req.to_dict()), 201


@lab_radiology_bp.route('/radiology-requests/<int:req_id>', methods=['PUT'])
@token_required
def update_radiology_request(current_user, req_id):
    item = _owned_request(current_user, RadiologyRequest, req_id)
    if not item:
        return jsonify({'message': 'غير مصرح'}), 403
    if item.status not in ('requested',):
        return jsonify({'message': 'لا يمكن تعديل طلب تمت معالجته'}), 400
    data = request.get_json(silent=True) or {}
    if 'radiology_center_name' in data and (data['radiology_center_name'] or '').strip() != (item.radiology_center_name or '').strip():
        _reg = _unique_approved_registration(
            data.get('radiology_center_name'), 'radiology_center', 'radiology')
        if _reg is None:
            return jsonify({'code': 'ORDER_NO_PROVIDER', 'message': 'لا يمكن نقل الطلب لجهة دليل بلا حساب معتمد يستقبل الطلبات. اختر مركز أشعة مسجلًا معتمدًا.'}), 409
        item.provider_registration_id = _reg.id
        item.radiology_center_name = _reg.legal_name
    for field in ('scan_type', 'body_part', 'body_part_code', 'urgency', 'clinical_reason',
                  'ordering_doctor'):
        if field in data and data[field] is not None:
            setattr(item, field, data[field])
    if 'patient_weight' in data:
        try:
            item.patient_weight = float(data['patient_weight']) if data['patient_weight'] else None
        except (TypeError, ValueError):
            return jsonify({'message': 'وزن المريض غير صالح'}), 400
    for field in ('requires_sedation', 'uses_contrast', 'preparation_required'):
        if field in data:
            setattr(item, field, _parse_bool(data[field]))
    if 'preparation_checklist' in data:
        item.preparation_checklist_json = json.dumps(data['preparation_checklist'] or [], ensure_ascii=False)
    exams = data.get('exams')
    if isinstance(exams, list) and exams:
        item.exams_json = json.dumps(exams, ensure_ascii=False)
        first = exams[0] if isinstance(exams[0], dict) else {}
        if first.get('exam_id'):
            item.exam_id = first['exam_id']
        item.uses_contrast = any(
            e.get('uses_contrast') for e in exams
            if isinstance(e, dict))
    if 'scheduled_datetime' in data:
        item.scheduled_datetime = _parse_datetime(data['scheduled_datetime'])
    answers = _catalog_answers(data)
    if answers:
        from src.models.lab_imaging import ExamAnswer
        from src.services.lab_imaging import save_answers
        saved_ids = {a.question_id for a in ExamAnswer.query.filter_by(
            request_kind='radiology', request_id=item.id).all()}
        fresh = [a for a in answers
                 if a.get('question_id') not in saved_ids]
        exam_list = exams if isinstance(exams, list) and exams \
            else item.exams
        catalog_ids = [e['exam_id'] for e in exam_list
                       if isinstance(e, dict) and e.get('exam_id')]
        has_free = any(isinstance(e, dict) and not e.get('exam_id')
                       for e in exam_list)
        if has_free:
            catalog_ids.append(0)
        patient = Patient.query.get(item.patient_id)
        error, needs_review = save_answers(
            'radiology', item.id, item.patient_id, 'imaging',
            catalog_ids, fresh, patient=patient,
            contrast=any(e.get('uses_contrast') and not e.get('exam_id')
                         for e in exam_list if isinstance(e, dict))
            if has_free else None)
        if error:
            db.session.rollback()
            return jsonify({'message': error}), 400
        if needs_review:
            item.review_state = 'needs_center_review'
    db.session.commit()
    return jsonify(item.to_dict())


@lab_radiology_bp.route('/radiology-requests/<int:req_id>', methods=['DELETE'])
@token_required
def delete_radiology_request(current_user, req_id):
    item = _owned_request(current_user, RadiologyRequest, req_id)
    if not item:
        return jsonify({'message': 'غير مصرح'}), 403
    if item.status not in ('requested', 'rejected'):
        return jsonify({'message': 'لا يمكن حذف طلب تمت معالجته'}), 400
    db.session.delete(item)
    db.session.commit()
    return jsonify({'message': 'تم حذف الطلب'})


@lab_radiology_bp.route('/radiology-requests', methods=['GET'])
@token_required
def list_radiology_requests(current_user):
    role = getattr(g, 'current_role', None) or current_user.user_type
    if role == 'patient':
        patient = Patient.query.filter_by(user_id=current_user.id).first()
        if not patient:
            return jsonify([]), 200
        q = RadiologyRequest.query.filter_by(patient_id=patient.id)
    elif role in ('admin', 'super_admin'):
        q = RadiologyRequest.query
    elif role in ('radiology', 'radiology_center', 'hospital'):
        reg_ids = _provider_registration_ids(current_user)
        q = RadiologyRequest.query.filter(
            RadiologyRequest.provider_registration_id.in_(reg_ids)
        ) if reg_ids else RadiologyRequest.query.filter_by(id=-1)
    else:
        q = RadiologyRequest.query.filter_by(requesting_user_id=current_user.id)

    status_filter = request.args.get('status')
    if status_filter:
        q = q.filter_by(status=status_filter)

    items = q.order_by(RadiologyRequest.created_at.desc()).all()
    return jsonify(_enrich('radiology', _attach_patient_names([r.to_dict() for r in items]))), 200


@lab_radiology_bp.route('/radiology-requests/<int:req_id>', methods=['GET'])
@token_required
def get_radiology_request(current_user, req_id):
    rad_req = RadiologyRequest.query.get_or_404(req_id)
    if not _can_access_request(current_user, rad_req):
        return jsonify({'message': 'غير مصرح'}), 403
    return jsonify(_enrich('radiology', _attach_patient_names([rad_req.to_dict()]))[0]), 200


@lab_radiology_bp.route('/radiology-requests/<int:req_id>/approve', methods=['PUT'])
@token_required
def approve_radiology_request(current_user, req_id):
    """اعتماد طلب الأشعة — لمركز الأشعة أو المسؤول؛ المركز يحدد عند الاعتماد التجهيز والميعاد والتعليمات."""
    rad_req = RadiologyRequest.query.get_or_404(req_id)
    denial = _authorize_center_action(
        current_user, rad_req, 'radiology_center_name',
        ('radiology_center',))
    if denial:
        return denial
    if rad_req.status != 'requested':
        return jsonify({'message': f'الطلب بحالة "{rad_req.status}" ولا يمكن اعتماده'}), 400
    from src.services.lab_imaging import confirmation_block
    block = confirmation_block('radiology', rad_req)
    if block:
        return jsonify({'message': block}), 409
    data = request.get_json(silent=True) or {}
    if data.get('price_egp') is not None:
        rad_req.confirmed_price_egp = data['price_egp']
    if data.get('availability_note') is not None:
        rad_req.availability_note = data['availability_note']
    rad_req.status              = 'approved'
    _record('radiology_request', rad_req, 'approved', current_user, 'requested', 'radiology_center')
    rad_req.approved_by_user_id = current_user.id
    rad_req.approved_at         = datetime.utcnow()
    rad_req.approval_notes      = data.get('approval_notes', '')
    # ردّ المركز: التجهيز والميعاد والتعليمات لكل فحص
    prep = _parse_instruction_list(data.get('preparation_instructions'))
    if prep is not None:
        rad_req.preparation_instructions = json.dumps(prep, ensure_ascii=False)
    checklist = _parse_instruction_list(data.get('preparation_checklist'))
    if checklist is not None:
        rad_req.preparation_checklist_json = json.dumps(checklist, ensure_ascii=False)
    if data.get('scheduled_datetime'):
        rad_req.scheduled_datetime = _parse_datetime(data['scheduled_datetime'])
    db.session.commit()

    appt = rad_req.scheduled_datetime.strftime('%Y-%m-%d %H:%M') if rad_req.scheduled_datetime else ''
    msg = f'تم اعتماد طلب الأشعة "{rad_req.scan_type} - {rad_req.body_part}".'
    if appt:
        msg += f' موعدك: {appt}.'
    msg += ' راجع تعليمات التجهيز في صفحة الطلبات.'
    _notify(
        rad_req.requesting_user_id,
        'تم اعتماد طلب الأشعة',
        msg,
        'radiology_request', rad_req.id,
    )
    patient = Patient.query.get(rad_req.patient_id)
    if patient and patient.user_id != rad_req.requesting_user_id:
        _notify(
            patient.user_id,
            'تم اعتماد طلب الأشعة',
            msg,
            'radiology_request', rad_req.id,
        )
    db.session.commit()
    return jsonify(rad_req.to_dict()), 200


@lab_radiology_bp.route('/radiology-requests/<int:req_id>/reject', methods=['PUT'])
@token_required
def reject_radiology_request(current_user, req_id):
    rad_req = RadiologyRequest.query.get_or_404(req_id)
    denial = _authorize_center_action(
        current_user, rad_req, 'radiology_center_name',
        ('radiology_center',))
    if denial:
        return denial
    if rad_req.status != 'requested':
        return jsonify({'message': 'الطلب لا يمكن رفضه في حالته الحالية'}), 400
    data = request.get_json(silent=True) or {}
    rad_req.status           = 'rejected'
    _record('radiology_request', rad_req, 'rejected', current_user, 'requested', 'radiology_center')
    rad_req.rejection_reason = data.get('rejection_reason', '')
    db.session.commit()

    _notify(
        rad_req.requesting_user_id,
        'تم رفض طلب الأشعة',
        f'تم رفض طلب الأشعة "{rad_req.scan_type} - {rad_req.body_part}". السبب: {rad_req.rejection_reason}',
        'radiology_request', rad_req.id,
    )
    db.session.commit()
    return jsonify(rad_req.to_dict()), 200


@lab_radiology_bp.route('/radiology-requests/<int:req_id>/images', methods=['POST'])
@token_required
def upload_radiology_images(current_user, req_id):
    """رفع صور الأشعة — يقبل ملفاً واحداً أو أكثر."""
    rad_req = RadiologyRequest.query.get_or_404(req_id)
    denial = _authorize_center_action(
        current_user, rad_req, 'radiology_center_name',
        ('radiology_center',))
    if denial:
        return denial
    if rad_req.status == 'rejected':
        return jsonify({'message': 'لا يمكن رفع صور لطلب مرفوض'}), 400

    saved_files = []
    files = request.files.getlist('images') or []
    for f in files:
        saved_name, _ = _save_uploaded_file(f, 'radiology_images')
        if saved_name:
            saved_files.append({'name': f.filename, 'path': saved_name})

    existing = rad_req.image_paths
    existing.extend(saved_files)
    rad_req.image_paths_json   = json.dumps(existing)
    rad_req.images_uploaded_at = datetime.utcnow()
    rad_req.images_uploaded_by = current_user.id
    if rad_req.status in ('requested', 'approved'):
        rad_req.status = 'images_uploaded'
        _record('radiology_request', rad_req, 'images_uploaded', current_user, None, 'radiology_center')

    if request.form.get('facility'):
        rad_req.facility = request.form.get('facility')

    db.session.commit()
    return jsonify(rad_req.to_dict()), 200


@lab_radiology_bp.route('/radiology-requests/<int:req_id>/report', methods=['POST'])
@token_required
def upload_radiology_report(current_user, req_id):
    """رفع تقرير الأشعة (نص + ملف اختياري)."""
    rad_req = RadiologyRequest.query.get_or_404(req_id)
    denial = _authorize_center_action(
        current_user, rad_req, 'radiology_center_name',
        ('radiology_center',))
    if denial:
        return denial
    if rad_req.status == 'rejected':
        return jsonify({'message': 'لا يمكن رفع تقرير لطلب مرفوض'}), 400

    if request.is_json:
        data = request.get_json(silent=True) or {}
    else:
        data = request.form.to_dict()

    rad_req.facility          = data.get('facility', rad_req.facility)
    rad_req.radiologist_name  = data.get('radiologist_name')
    rad_req.findings          = data.get('findings')
    rad_req.impression        = data.get('impression')
    rad_req.recommendation    = data.get('recommendation')
    rad_req.report_uploaded_at = datetime.utcnow()
    rad_req.report_uploaded_by = current_user.id
    rad_req.status             = 'report_uploaded'
    _record('radiology_request', rad_req, 'report_uploaded', current_user, None, 'radiology_center')

    if 'report_file' in request.files:
        saved_name, _ = _save_uploaded_file(request.files['report_file'], 'radiology_reports')
        if saved_name:
            rad_req.report_file_path = saved_name
            rad_req.report_file_name = request.files['report_file'].filename

    db.session.commit()
    return jsonify(rad_req.to_dict()), 200


@lab_radiology_bp.route('/radiology-requests/<int:req_id>/share', methods=['POST'])
@token_required
def share_radiology_results(current_user, req_id):
    """مشاركة نتائج الأشعة مع الطبيب والمريض + حفظ في السجل الطبي."""
    rad_req = RadiologyRequest.query.get_or_404(req_id)
    denial = _authorize_center_action(
        current_user, rad_req, 'radiology_center_name',
        ('radiology_center',))
    if denial:
        return denial
    if rad_req.status != 'report_uploaded':
        return jsonify({'message': 'لا يوجد تقرير لمشاركته'}), 400

    patient = Patient.query.get(rad_req.patient_id)
    scan_label = f'{rad_req.scan_type} — {rad_req.body_part}'

    if patient:
        _notify(
            patient.user_id,
            f'نتائج أشعة "{scan_label}" جاهزة',
            f'تم رفع تقرير أشعتك. الخلاصة: {rad_req.impression or rad_req.findings or "يرجى المراجعة"}',
            'radiology_request', rad_req.id,
        )

    if rad_req.requesting_user_id != (patient.user_id if patient else None):
        _notify(
            rad_req.requesting_user_id,
            'نتائج أشعة المريض جاهزة',
            f'أشعة "{scan_label}" للمريض {patient.first_name if patient else ""} {patient.last_name if patient else ""}. '
            f'الخلاصة: {rad_req.impression or rad_req.findings or "—"}',
            'radiology_request', rad_req.id,
        )

    rad_req.shared_at = datetime.utcnow()
    rad_req.status    = 'shared'
    _record('radiology_request', rad_req, 'shared', current_user, 'report_uploaded', 'radiology_center')

    # ── حفظ في السجل الطبي تلقائياً ──────────────────────
    if patient:
        try:
            radiology_record = Radiology(
                patient_id=patient.id,
                scan_type=rad_req.scan_type,
                body_part=rad_req.body_part,
                scan_date=date.today(),
                facility=rad_req.facility or rad_req.radiology_center_name,
                ordering_doctor=rad_req.ordering_doctor,
                radiologist=rad_req.radiologist_name,
                findings=rad_req.findings,
                impression=rad_req.impression,
                recommendation=rad_req.recommendation,
                notes=f'مرجع طلب الأشعة: #{rad_req.id}',
            )
            db.session.add(radiology_record)
        except Exception:
            pass

    db.session.commit()
    return jsonify({'message': 'تم مشاركة النتائج بنجاح', 'request': rad_req.to_dict()}), 200


# ─────────────────────────────────────────────────────────
# تقديم ملفات مرفوعة
# ─────────────────────────────────────────────────────────

def _current_pharmacy_registration_id(current_user):
    """id تسجيل المزوّد للصيدلية الحالية (المعتمَدة فقط)، أو None."""
    registration = ProviderRegistration.query.filter_by(
        user_id=current_user.id,
        provider_type='pharmacy',
        status='approved',
    ).first()
    return registration.id if registration else None


def _send_upload(filepath):
    """ملف محلي قديم كما هو، أو رابط B2 موقّع قصير بعد الصلاحية."""
    local = os.path.join(UPLOAD_ROOT, filepath)
    if os.path.isfile(local):
        return send_from_directory(UPLOAD_ROOT, filepath)
    from flask import redirect
    from src.services.storage_service import get_storage_service
    storage = get_storage_service()
    if storage.is_configured:
        url = storage.presigned_download_url(
            f"legacy/{_normalize_upload_reference(filepath)}")
        if url:
            return redirect(url)
    return jsonify({'message': 'الملف غير موجود'}), 404


@lab_radiology_bp.route('/uploads/<path:filepath>', methods=['GET'])
@token_required
def serve_upload(current_user, filepath):
    raw_path = filepath.replace('\\', '/')
    normalized_path = posixpath.normpath(raw_path)
    if (
        raw_path.startswith('/')
        or normalized_path == '..'
        or normalized_path.startswith('../')
    ):
        return jsonify({'message': 'غير مصرح'}), 403

    owner = _find_upload_record(normalized_path)
    if not owner:
        return jsonify({'message': 'غير مصرح'}), 403
    if _can_access_patient_record(
        current_user,
        owner[0],
        owner[1],
        owner[2],
    ):
        return _send_upload(filepath)
    # الصيدلية المعنية بالطلب فقط: يطابق id تسجيل المزوّد الحالي
    # الصيدليةَ المختارة في الطلب. ملفات المعمل/الأشعة تحمل None
    # في owner[3] فتبقى مغلقة أمام أي صيدلية.
    assigned_pharmacy_id = owner[3]
    if assigned_pharmacy_id is not None:
        current_pharmacy_id = _current_pharmacy_registration_id(current_user)
        if current_pharmacy_id and current_pharmacy_id == assigned_pharmacy_id:
            return _send_upload(filepath)
    return jsonify({'message': 'غير مصرح'}), 403
