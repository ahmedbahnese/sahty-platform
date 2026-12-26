"""مسارات الأساس المشترك لمقدّمي الخدمات — مرحلة 1.

/api/provider/profile            GET/PUT  الملف المهني للدور الحالي
/api/provider/profile-image      POST     صورة/شعار (مضغوطة)
/api/provider/services           GET/POST خدماتي (+ PUT/DELETE /<id>)
/api/provider/working-hours      GET/PUT  أيام وساعات العمل
/api/provider/closures           GET/POST فترات الإغلاق (+ DELETE /<id>)
/api/provider/public/<role>/<user_id> GET ملف+خدمات مفعّلة للمرضى
/api/provider/inbox              GET      صندوق الطلبات الموحّد
/api/provider/inbox/<entity>/<id>/transition POST تغيير حالة
/api/provider/inbox/<entity>/<id>/history    GET  سجل من غيّر ومتى

كل دور يرى بيانات مهمته فقط: الصندوق يجمع طلبات الجهة نفسها
بنفس قواعد الرؤية القائمة في صفحاتها الأصلية، ولا اطلاع عام
على المرضى. تغيير الحالة من الصندوق يطبّق نفس قيود الحالة في
المسارات الأصلية ويُسجَّل في السجل الموحّد.
"""
import base64
from datetime import date, datetime, time

from flask import Blueprint, g, jsonify, request
from sqlalchemy import or_

from src.geo import parse_coords
from src.models.appointment import Appointment, AppointmentHistory, AppointmentRating
from src.models.blood_bank import BloodRequest
from src.models.consultation import Consultation
from src.models.doctor import Doctor, DoctorAvailability
from src.models.lab_radiology import LabRequest, RadiologyRequest
from src.models.medication import PharmacyOrder
from src.models.notification import Notification
from src.models.patient import Patient
from src.models.professional import (
    NurseProfile, NursingRequestStatusHistory, NursingServiceRequest)
from src.models.provider import PROVIDER_ROLES, ProviderRegistration
from src.models.provider_foundation import (
    BLOOD_COMPONENTS, BLOOD_TYPES, BloodCompatibilityCheck,
    BloodDonationOffer, BloodUnit,
    HOSPITAL_DEPARTMENT_TYPES, HOSPITAL_PERMISSIONS,
    HOSPITAL_REQUEST_PERMISSION, DepartmentCatalogItem,
    HospitalProviderDepartment,
    HOSPITAL_REQUEST_TYPES, PROVIDER_FOUNDATION_ROLES, HospitalRequest,
    HospitalSettings, ProviderAuditLog, ProviderClosure, ProviderProfile,
    ProviderRequestEvent, ProviderReview, ProviderService,
    ProviderStaffMember, ProviderWorkingHours,
    UNIFIED_STATUS_LABELS_AR, actor_name_of,
    ensure_provider_foundation_tables, record_request_event, unified_status)
from src.models.user import User, db
from src.routes.auth import token_required

provider_foundation_bp = Blueprint(
    'provider_foundation', __name__, url_prefix='/api/provider')

ROLE_LABELS = {
    'doctor': 'طبيب', 'nurse': 'تمريض', **PROVIDER_ROLES,
}
DELIVERY_PLACES = ('clinic', 'facility', 'home', 'online', 'delivery',
                   'pickup', 'other')
# تصنيفات خدمات التمريض (مرحلة 2) — مهام الرعاية يعتمدها المشروع
# كتصنيف، والاسم/السعر/المدة/المتطلبات بإدخال المزود نفسه.
NURSING_SERVICE_CATEGORIES = (
    'home_care_stay', 'home_visit', 'care_task', 'other')
# مرحلة 3 — الطبيب: أنواع الخدمة الثلاثة (سعرها من الطبيب نفسه،
# والمفعّلة فقط تظهر للمرضى ويُحجز بها).
DOCTOR_SERVICE_CATEGORIES = (
    'clinic_visit', 'video_consultation', 'home_visit', 'other')
DOCTOR_CATEGORY_PLACES = {
    'clinic_visit': 'clinic', 'video_consultation': 'online',
    'home_visit': 'home',
}
SERVICE_CATEGORIES_BY_ROLE = {
    'nurse': NURSING_SERVICE_CATEGORIES,
    'doctor': DOCTOR_SERVICE_CATEGORIES,
}
# مرحلة 5 — المعمل: أنواع التحاليل مقسمة حسب فئاتها والمزارع بأنواعها
LAB_SERVICE_CATEGORIES = (
    'hematology', 'chemistry', 'hormones', 'immunology',
    'microbiology_cultures', 'urine_stool', 'pathology', 'other')
SERVICE_CATEGORIES_BY_ROLE['lab'] = LAB_SERVICE_CATEGORIES
# مرحلة 6 — الصيدلية: منتجات مقسمة فئات (تعديل أحمد) + مخزون وتوصيل
PHARMACY_SERVICE_CATEGORIES = (
    'medicines', 'personal_care', 'baby', 'supplies', 'other')
SERVICE_CATEGORIES_BY_ROLE['pharmacy'] = PHARMACY_SERVICE_CATEGORIES
# مرحلة 7 — الأشعة: أنواع مقسمة حسب فئاتها والأشعات بأنواعها
RADIOLOGY_SERVICE_CATEGORIES = (
    'xray', 'ct', 'mri', 'ultrasound', 'mammography', 'pet',
    'dental', 'other')
SERVICE_CATEGORIES_BY_ROLE['radiology_center'] = RADIOLOGY_SERVICE_CATEGORIES
# مرحلة 8 — المخزون والفصائل: الخدمات أنواع دم ومكونات بسعر واشتراطات
SERVICE_CATEGORIES_BY_ROLE['blood_bank'] = (
    'whole_blood', 'red_cells', 'plasma', 'platelets',
    'cryoprecipitate', 'other')
# مخزون لم يُحدَّث منذ أكثر من 7 أيام لا يُعرض كمتوفر للمرضى
STOCK_STALE_DAYS = 7
# مفاتيح تفاصيل الخدمة التخصصية المسموحة (كلها بإدخال المزود)
SERVICE_DETAIL_KEYS = (
    'fasting_hours', 'sample_type', 'result_duration', 'restrictions',
    'home_collection', 'home_service', 'home_fee', 'service_areas',
    'culture_type',
    'preparation', 'contrast', 'delivery_enabled', 'delivery_zones',
    'delivery_fee', 'delivery_times', 'stock_quantity', 'stock_unit',
    'requires_prescription', 'blood_type', 'component', 'conditions',
    'stock_updated_at')


@provider_foundation_bp.before_request
def _ensure_tables():
    ensure_provider_foundation_tables()
    return None


def _role(current_user):
    return getattr(g, 'current_role', None) or current_user.user_type


def _require_provider(current_user):
    role = _role(current_user)
    if role not in PROVIDER_FOUNDATION_ROLES:
        return None, (jsonify({'message': 'هذه الصفحة لمقدّمي الخدمات فقط'}), 403)
    return role, None


def _notify(user_id, title, message, ref_type, ref_id):
    if user_id:
        db.session.add(Notification(
            user_id=user_id, title=title, message=message,
            type=ref_type, reference_id=ref_id, reference_type=ref_type))


# ── مرحلة 4: سياق المستشفى وصلاحيات مستخدميه الفرعيين ───────────────

def _staff_member(current_user, role):
    if role != 'hospital':
        return None
    return ProviderStaffMember.query.filter_by(
        member_user_id=current_user.id, role='hospital',
        is_active=True).first()


def _owner_id(current_user, role):
    """حساب المنشأة الفعلي: المستخدم الفرعي يعمل على حساب مستشفاه."""
    member = _staff_member(current_user, role)
    return member.owner_user_id if member else current_user.id


def _hospital_permission(current_user, role):
    """صلاحية الفاعل داخل المستشفى؛ صاحب الحساب نفسه مدير."""
    if role != 'hospital':
        return None
    member = _staff_member(current_user, role)
    return member.permission if member else 'manager'


def _manager_only(current_user, role):
    """كتابة البروفايل/الخدمات/الساعات/المستخدمين للمدير فقط."""
    if role == 'hospital' and _hospital_permission(current_user, role) != 'manager':
        return jsonify({
            'message': 'هذا الإجراء لمدير المستشفى فقط حسب صلاحيتك'}), 403
    return None


def _department_member(current_user, role, department):
    """عضوية قسم محدد؛ المدير/المالك للكل، والصلاحية العامة القديمة
    تعمل فقط إن لم يُربط العضو بقسم محدد."""
    permission = _hospital_permission(current_user, role)
    if permission == 'manager':
        return True
    member = _staff_member(current_user, role)
    if member and getattr(member, 'department_id', None):
        return member.department_id == department.id
    return permission == department.department_type


def _can_see_hospital_request(current_user, role, row):
    permission = _hospital_permission(current_user, role)
    if permission in ('manager', 'reception'):
        return True
    member = _staff_member(current_user, role)
    if member and getattr(member, 'department_id', None):
        return row.department_id == member.department_id
    return HOSPITAL_REQUEST_PERMISSION.get(row.request_type) == permission


def _department_payload(department):
    items = DepartmentCatalogItem.query.filter_by(
        department_id=department.id).order_by(
        DepartmentCatalogItem.id).all()
    return department.to_dict([i.to_dict() for i in items])


def _audit(owner_id, role, actor, action, target_type='', target_id=None,
           detail=''):
    db.session.add(ProviderAuditLog(
        owner_user_id=owner_id, role=role,
        actor_user_id=getattr(actor, 'id', None),
        actor_name=actor_name_of(actor, role) if actor else '',
        action=action, target_type=target_type, target_id=target_id,
        detail=str(detail or '')[:1000]))


# ── الملف المهني ─────────────────────────────────────────────────────

def _underlying_defaults(user_id, role):
    """قيم قائمة من سجل الدور الأصلي — تُعرض ولا تُكرَّر ولا تُفقد."""
    data = {
        'display_name': '', 'description': '', 'specialty': '',
        'image_url': None, 'address': '', 'city': '',
        'latitude': None, 'longitude': None,
        'location_accuracy_m': None, 'phones': [],
        'service_areas': [], 'contact_methods': {},
        'professional_details': {}, 'license_number': '',
        'approved': False, 'published': False, 'visibility': None,
        'verification': None, 'clinics': [],
    }
    if role == 'doctor':
        doc = Doctor.query.filter_by(user_id=user_id).first()
        if doc:
            data.update(
                display_name=f'{doc.first_name} {doc.last_name}'.strip(),
                specialty=doc.specialization or '',
                image_url=doc.profile_image_url,
                address=doc.clinic_address or '',
                phones=[doc.phone] if doc.phone else [],
                license_number='',
                # حالة تحقق بيانات الطبيب كما هي في سجله — للعرض
                # في لوحته فقط، ولا يظهر رقم الترخيص للعامة أبدًا.
                verification={
                    'is_verified': bool(doc.is_verified),
                    'is_active': bool(doc.is_active),
                    'license_present': False,
                    'sub_specialization': doc.sub_specialization or '',
                    'years_of_experience': doc.years_of_experience,
                    'hospital_affiliation': doc.hospital_affiliation or '',
                    'available_for_telemedicine':
                        bool(doc.available_for_telemedicine),
                    'consultation_duration': doc.consultation_duration,
                    'rating': doc.rating or 0,
                    'total_reviews': doc.total_reviews or 0,
                },
                clinics=normalize_clinics(doc.clinic_locations),
                professional_details={
                    **({'experience_years': doc.years_of_experience}
                       if doc.years_of_experience else {}),
                    **({'sub_specializations': doc.sub_specialization}
                       if doc.sub_specialization else {}),
                },
                approved=bool(doc.is_verified and doc.is_active),
                published=bool(
                    doc.is_active
                    and not (doc.license_number or '').startswith('ADMIN-ROLE-')
                    and (doc.phone or '') != '01012345678'),
            )
            # شارة الظهور من مصدر الحقيقة الواحد (Phase 2).
            from src.services.provider_approval import (
                provider_status_effective)
            _vis = provider_status_effective(user_id, 'doctor')
            data.update(approved=_vis['approved'],
                        published=_vis['published'], visibility=_vis)
    elif role == 'nurse':
        nurse = NurseProfile.query.filter_by(user_id=user_id).first()
        if nurse:
            creds = nurse.credentials if isinstance(nurse.credentials, dict) else {}
            data.update(
                display_name=nurse.full_name or '',
                specialty=nurse.qualification or '',
                description=str(creds.get('description') or ''),
                phones=[str(creds['phone'])] if creds.get('phone') else [],
                service_areas=creds.get('service_areas') or [],
                contact_methods=creds.get('contact_methods') or {},
                professional_details=creds.get('professional_details') or {},
                license_number='',
            )
            # نفس بوابة الأطباء حرفيًا + شارة سبب صريح للوحة الممرض؛
            # published متزامن مع الاعتماد وليس شرطًا مستقلًا.
            from src.services.provider_approval import nurse_visibility
            _vis = nurse_visibility(user_id)
            data.update(approved=_vis['approved'],
                        published=_vis['published'], visibility=_vis)
    elif role in PROVIDER_ROLES:
        reg = ProviderRegistration.query.filter_by(
            user_id=user_id, provider_type=role).first()
        if reg:
            details = reg.details if isinstance(reg.details, dict) else {}
            coords = reg.coords
            data.update(
                display_name=reg.legal_name or '',
                description=str(details.get('description') or ''),
                specialty=str(details.get('specialty')
                              or PROVIDER_ROLES.get(role, '')),
                image_url=details.get('image_url'),
                address=reg.address or '', city=reg.city or '',
                latitude=coords[0] if coords else None,
                longitude=coords[1] if coords else None,
                location_accuracy_m=reg.location_accuracy_m,
                phones=[reg.phone] if reg.phone else [],
                approved=reg.status == 'approved',
                published=bool(
                    reg.status == 'approved'
                    and not (details.get('admin_role_account')
                             and not details.get('published'))),
            )
            from src.services.provider_approval import provider_visibility
            _vis = provider_visibility(user_id, role)
            data.update(approved=_vis['approved'],
                        published=_vis['published'], visibility=_vis)
    if data.get('visibility') is None:
        # شارة بسبب واحد لكل الأنواع السبعة حتى بلا سجل بعد.
        from src.services.provider_approval import (
            provider_status_effective)
        _vis = provider_status_effective(user_id, role)
        data.update(approved=_vis['approved'],
                    published=_vis['published'], visibility=_vis)
    return data


def _merged_profile(user_id, role):
    defaults = _underlying_defaults(user_id, role)
    row = ProviderProfile.query.filter_by(user_id=user_id, role=role).first()
    merged = dict(defaults)
    if row:
        saved = row.to_dict()
        for key in ('display_name', 'description', 'specialty', 'image_url',
                    'address', 'city', 'latitude', 'longitude',
                    'location_accuracy_m', 'phones', 'service_areas',
                    'contact_methods', 'professional_details'):
            value = saved.get(key)
            if value not in (None, '', []):
                merged[key] = value
        merged['id'] = row.id
        merged['updated_at'] = saved['updated_at']
    merged['verification'] = defaults.get('verification')
    merged['visibility'] = defaults.get('visibility')
    merged['effective_status'] = defaults.get('visibility')
    merged['clinics'] = defaults.get('clinics') or []
    merged['license_number'] = defaults.get('license_number') or ''
    # بيانات مهنية افتراضية من سجل الطبيب لا تضيع إن لم تُحفظ بعد
    if defaults.get('professional_details'):
        merged['professional_details'] = {
            **defaults['professional_details'],
            **(merged.get('professional_details') or {})}
    precise = bool(merged['latitude'] is not None
                   and merged['longitude'] is not None)
    has_address = bool((merged.get('address') or '').strip()
                       or (merged.get('city') or '').strip())
    # ثلاث حالات موقع فقط — لا ادعاء دقة بلا إحداثي
    location_state = ('precise' if precise else
                      'address_only' if has_address else 'none')
    merged.update(
        user_id=user_id, role=role,
        role_label=ROLE_LABELS.get(role, role),
        has_precise_location=precise,
        location_state=location_state,
        location_label_ar={
            'precise': 'موقع دقيق محدد على الخريطة',
            'address_only': 'عنوان مكتوب — لا موقع خريطة محدد',
            'none': 'لا موقع محدد بعد',
        }[location_state],
        map_url=(f"https://www.google.com/maps?q="
                 f"{merged['latitude']},{merged['longitude']}"
                 if precise else None),
        # بانر الجهة باسمها هي لا اسم الشخص؛ غيابه = استكمال صريح
        entity_display_name=(merged.get('display_name') or '').strip()
        or None,
        entity_name_missing=not (merged.get('display_name')
                                 or '').strip(),
        # فارغ = ناقص لصاحبه/الإدارة، ويُخفى من العام (لا «غير متاح»)
        missing_fields=[
            {'field': f, 'label_ar': label}
            for f, label in (
                ('display_name', 'اسم الجهة'),
                ('city', 'المدينة'), ('address', 'العنوان'))
            if not str(merged.get(f) or '').strip()],
        license_number='',
    )
    return merged


def _sync_underlying(user_id, role, profile):
    """عكس الحقول المشتركة على سجل الدور الأصلي حتى تبقى الصفحات
    القائمة (الدليل/الحجز/الطلبات) محدّثة من غير مصدرين للحقيقة."""
    if role == 'doctor':
        doc = Doctor.query.filter_by(user_id=user_id).first()
        if doc:
            if profile.display_name:
                parts = profile.display_name.split(None, 1)
                doc.first_name = parts[0]
                if len(parts) > 1:
                    doc.last_name = parts[1]
            if profile.specialty:
                doc.specialization = profile.specialty
            doc.clinic_address = profile.address or doc.clinic_address
            if profile.phones:
                doc.phone = str(profile.phones[0])
            if profile.image_url:
                doc.profile_image_url = profile.image_url
            details = profile.professional_details \
                if isinstance(profile.professional_details, dict) else {}
            if details.get('experience_years') is not None:
                doc.years_of_experience = details['experience_years']
            if details.get('sub_specializations'):
                doc.sub_specialization = str(
                    details['sub_specializations'])[:100]
    elif role == 'nurse':
        nurse = NurseProfile.query.filter_by(user_id=user_id).first()
        if nurse:
            if profile.display_name:
                nurse.full_name = profile.display_name
            if profile.specialty:
                nurse.qualification = profile.specialty
            creds = dict(nurse.credentials or {}) \
                if isinstance(nurse.credentials, dict) else {}
            creds['description'] = profile.description or ''
            if profile.phones:
                creds['phone'] = str(profile.phones[0])
            creds['service_areas'] = profile.service_areas or []
            creds['contact_methods'] = profile.contact_methods or {}
            creds['professional_details'] = profile.professional_details or {}
            nurse.credentials = creds
    elif role in PROVIDER_ROLES:
        reg = ProviderRegistration.query.filter_by(
            user_id=user_id, provider_type=role).first()
        if reg:
            if profile.display_name:
                reg.legal_name = profile.display_name
            reg.address = profile.address or reg.address
            reg.city = profile.city or reg.city
            if profile.phones:
                reg.phone = str(profile.phones[0])
            if profile.latitude is not None and profile.longitude is not None:
                reg.latitude = profile.latitude
                reg.longitude = profile.longitude
                reg.location_accuracy_m = profile.location_accuracy_m
                reg.location_updated_at = datetime.utcnow()
            details = dict(reg.details or {}) \
                if isinstance(reg.details, dict) else {}
            details['description'] = profile.description or ''
            details['specialty'] = profile.specialty or ''
            if profile.image_url:
                details['image_url'] = profile.image_url
            reg.details = details


@provider_foundation_bp.route('/profile', methods=['GET'])
@token_required
def get_profile(current_user):
    role, denial = _require_provider(current_user)
    if denial:
        return denial
    return jsonify({'profile': _merged_profile(_owner_id(current_user, role), role)})


@provider_foundation_bp.route('/status/accepting', methods=['PUT'])
@token_required
def update_accepting_orders(current_user):
    """إيقاف/استئناف استقبال الطلبات من بوابة الكتابة الواحدة
    (Phase 2): صاحب الحساب (أو مدير المستشفى) فقط، وتدقيق دائم،
    والرد هو الحالة الفعلية بنفس سبب الشارة."""
    role, denial = _require_provider(current_user)
    if denial:
        return denial
    denial = _manager_only(current_user, role)
    if denial:
        return denial
    data = request.get_json(silent=True) or {}
    from src.services.provider_approval import (
        ProviderStatusError, set_accepting_orders)
    try:
        status = set_accepting_orders(
            current_user, _owner_id(current_user, role), role,
            data.get('accepting_orders'))
    except ProviderStatusError as exc:
        db.session.rollback()
        return jsonify({'message': exc.message}), exc.status
    db.session.commit()
    return jsonify({
        'message': ('تم استئناف استقبال الطلبات'
                    if data.get('accepting_orders')
                    else 'تم إيقاف استقبال الطلبات'),
        'effective_status': status,
        'visibility': status,
    })


@provider_foundation_bp.route('/profile', methods=['PUT'])
@token_required
def update_profile(current_user):
    role, denial = _require_provider(current_user)
    if denial:
        return denial
    denial = _manager_only(current_user, role)
    if denial:
        return denial
    data = request.get_json(silent=True) or {}
    row = ProviderProfile.query.filter_by(
        user_id=_owner_id(current_user, role), role=role).first()
    if not row:
        row = ProviderProfile(user_id=_owner_id(current_user, role), role=role)
        db.session.add(row)
    for field, limit in (('display_name', 200), ('specialty', 200),
                         ('city', 100)):
        if field in data:
            row.__setattr__(field, str(data[field] or '').strip()[:limit])
    for field in ('description', 'address'):
        if field in data:
            row.__setattr__(field, str(data[field] or '').strip()[:4000])
    if 'phones' in data:
        phones = data['phones']
        if isinstance(phones, str):
            phones = [p.strip() for p in phones.replace('،', ',').split(',')]
        if not isinstance(phones, list):
            return jsonify({'message': 'أرقام التواصل يجب أن تكون قائمة'}), 400
        row.phones = [str(p).strip()[:30] for p in phones if str(p).strip()][:5]
    if 'latitude' in data or 'longitude' in data:
        if data.get('latitude') in (None, '') and data.get('longitude') in (None, ''):
            row.latitude = row.longitude = row.location_accuracy_m = None
        else:
            coords = parse_coords(data.get('latitude'), data.get('longitude'))
            if not coords:
                return jsonify({
                    'message': 'إحداثيات الموقع غير صالحة أو خارج مصر'}), 400
            row.latitude, row.longitude = coords
            try:
                row.location_accuracy_m = float(data['location_accuracy_m']) \
                    if data.get('location_accuracy_m') not in (None, '') else None
            except (TypeError, ValueError):
                row.location_accuracy_m = None
    if 'service_areas' in data:
        areas = data['service_areas']
        if isinstance(areas, str):
            areas = [a.strip() for a in areas.replace('،', ',').split(',')]
        if not isinstance(areas, list):
            return jsonify({'message': 'مناطق الخدمة يجب أن تكون قائمة'}), 400
        row.service_areas = [
            str(a).strip()[:100] for a in areas if str(a).strip()][:20]
    if 'contact_methods' in data:
        methods = data['contact_methods']
        if not isinstance(methods, dict):
            return jsonify({'message': 'طرق التواصل غير صالحة'}), 400
        row.contact_methods = {
            key: str(methods.get(key) or '').strip()[:200]
            for key in ('whatsapp', 'email', 'phone_note')
            if str(methods.get(key) or '').strip()}
    if 'professional_details' in data:
        details = data['professional_details']
        if not isinstance(details, dict):
            return jsonify({'message': 'البيانات المهنية غير صالحة'}), 400
        cleaned = {}
        if str(details.get('experience_years') or '').strip():
            try:
                years = int(details['experience_years'])
            except (TypeError, ValueError):
                return jsonify({'message': 'سنوات الخبرة يجب أن تكون رقمًا'}), 400
            if years < 0 or years > 70:
                return jsonify({'message': 'سنوات خبرة غير معقولة'}), 400
            cleaned['experience_years'] = years
        for key in ('languages', 'certificates', 'gender',
                    'qualifications', 'sub_specializations',
                    'memberships'):
            value = str(details.get(key) or '').strip()[:500]
            if value:
                cleaned[key] = value
        row.professional_details = cleaned
    if 'image_url' in data:
        image_url = str(data['image_url'] or '').strip()
        if image_url and not image_url.startswith(
                ('https://', 'http://', '/api/', 'data:image/')):
            return jsonify({'message': 'رابط الصورة غير صالح'}), 400
        if len(image_url) > 600_000:
            return jsonify({'message': 'الصورة كبيرة جدًا'}), 400
        row.image_url = image_url or None
    db.session.flush()
    _sync_underlying(_owner_id(current_user, role), role, row)
    if ('latitude' in data or 'longitude' in data) and \
            row.latitude is None and row.longitude is None:
        # حذف صريح للإحداثي يزيل رابط الخريطة وادعاء الدقة فورًا
        reg = ProviderRegistration.query.filter_by(
            user_id=_owner_id(current_user, role),
            provider_type=role).first()
        if reg:
            reg.latitude = reg.longitude = None
            reg.location_accuracy_m = None
            reg.location_updated_at = datetime.utcnow()
    db.session.commit()
    return jsonify({
        'message': 'تم حفظ الملف المهني',
        'profile': _merged_profile(_owner_id(current_user, role), role)})


@provider_foundation_bp.route('/profile-image', methods=['POST'])
@token_required
def upload_profile_image(current_user):
    role, denial = _require_provider(current_user)
    if denial:
        return denial
    denial = _manager_only(current_user, role)
    if denial:
        return denial
    image = request.files.get('image')
    if not image or not image.filename:
        return jsonify({'message': 'الصورة مطلوبة'}), 400
    raw = image.read()
    if len(raw) > 8 * 1024 * 1024:
        return jsonify({'message': 'الصورة كبيرة جداً — الحد الأقصى 8 ميجابايت'}), 400
    from src.services.image_compress import compress_image_bytes
    out, ext, info = compress_image_bytes(raw, kind='profile')
    if info.get('original_dimensions') is None:
        return jsonify({
            'message': 'الملف مش صورة صالحة — الامتدادات المسموحة: jpg, jpeg, png, webp'}), 400
    mime = 'image/webp' if ext == 'webp' else (image.mimetype or 'image/jpeg')
    if mime not in ('image/jpeg', 'image/png', 'image/webp'):
        return jsonify({'message': 'الامتدادات المسموحة: jpg, jpeg, png, webp'}), 400
    data_url = f'data:{mime};base64,' + base64.b64encode(out).decode()
    if len(data_url) > 600_000:
        return jsonify({'message': 'الصورة كبيرة جدًا بعد الضغط — جرّب صورة أصغر'}), 400
    row = ProviderProfile.query.filter_by(
        user_id=_owner_id(current_user, role), role=role).first()
    if not row:
        row = ProviderProfile(user_id=_owner_id(current_user, role), role=role)
        db.session.add(row)
    row.image_url = data_url
    db.session.flush()
    _sync_underlying(_owner_id(current_user, role), role, row)
    db.session.commit()
    return jsonify({'success': True, 'image_url': data_url,
                    'profile': _merged_profile(_owner_id(current_user, role), role)})


# ── الخدمات ──────────────────────────────────────────────────────────

def _service_payload(data, row=None, role=None):
    row = row or ProviderService()
    name = str(data.get('name', row.name or '')).strip()
    if not name:
        return None, 'اسم الخدمة مطلوب'
    row.name = name[:200]
    if 'description' in data:
        row.description = str(data['description'] or '').strip()[:4000]
    if 'requirements' in data:
        row.requirements = str(data['requirements'] or '').strip()[:4000]
    if 'price' in data:
        raw = data['price']
        if raw in (None, ''):
            row.price = None  # السعر يحدد عند الطلب — لا اختراع
        else:
            try:
                price = float(raw)
            except (TypeError, ValueError):
                return None, 'السعر يجب أن يكون رقمًا أو فارغًا'
            if price < 0:
                return None, 'السعر لا يمكن أن يكون سالبًا'
            row.price = price
    if 'duration_minutes' in data:
        raw = data['duration_minutes']
        if raw in (None, ''):
            row.duration_minutes = None
        else:
            try:
                duration = int(raw)
            except (TypeError, ValueError):
                return None, 'المدة يجب أن تكون عدد دقائق'
            if duration <= 0 or duration > 30 * 24 * 60:
                return None, 'مدة غير معقولة'
            row.duration_minutes = duration
    if 'delivery_places' in data:
        places = data['delivery_places']
        if not isinstance(places, list) or any(
                p not in DELIVERY_PLACES for p in places):
            return None, 'أماكن تقديم غير صالحة'
        row.delivery_places = places
    if 'category' in data:
        row.category = str(data['category'] or '').strip()[:60]
    if 'details' in data:
        details = data['details']
        if not isinstance(details, dict):
            return None, 'تفاصيل الخدمة غير صالحة'
        cleaned = {}
        details = {k: v for k, v in details.items()
                   if k != 'stock_updated_at'}
        for key in SERVICE_DETAIL_KEYS:
            if key not in details or details[key] in (None, ''):
                continue
            value = details[key]
            if key in ('home_fee', 'delivery_fee'):
                try:
                    value = float(value)
                except (TypeError, ValueError):
                    return None, 'الرسوم يجب أن تكون رقمًا أو فارغة'
                if value < 0:
                    return None, 'الرسوم لا يمكن أن تكون سالبة'
            elif key in ('fasting_hours', 'stock_quantity'):
                try:
                    value = float(value)
                except (TypeError, ValueError):
                    return None, 'قيمة رقمية غير صالحة في تفاصيل الخدمة'
                if value < 0:
                    return None, 'قيمة سالبة غير صالحة'
                if float(value).is_integer():
                    value = int(value)
            elif key in ('home_collection', 'home_service', 'contrast',
                         'delivery_enabled', 'requires_prescription'):
                value = bool(value)
            elif key in ('service_areas', 'delivery_zones', 'delivery_times'):
                if isinstance(value, str):
                    value = [v.strip() for v in
                             value.replace('،', ',').split(',') if v.strip()]
                if not isinstance(value, list):
                    return None, 'قائمة غير صالحة في تفاصيل الخدمة'
                value = [str(v).strip()[:100] for v in value][:20]
            else:
                value = str(value).strip()[:1000]
            cleaned[key] = value
        # رسوم السحب المنزلي منفصلة عن سعر الفحص ولا تُخترع
        if cleaned.get('home_collection') is False and \
                cleaned.get('home_service') is False:
            cleaned.pop('home_fee', None)
        if 'stock_quantity' in cleaned:
            cleaned['stock_updated_at'] = datetime.utcnow().isoformat()
        row.details = cleaned
    if 'is_active' in data:
        row.is_active = bool(data['is_active'])
    from src.services.acceptance import validate_mode
    mode, mode_error = validate_mode(
        role or row.role, data.get('acceptance_mode', row.acceptance_mode))
    if mode_error:
        return None, mode_error
    row.acceptance_mode = mode
    return row, None


def _category_error(role, data):
    allowed = SERVICE_CATEGORIES_BY_ROLE.get(role)
    if allowed and data.get('category') not in (None, '', *allowed):
        return 'تصنيف الخدمة غير صالح لهذا الدور'
    # نوع خدمة الطبيب يحدد مكان تقديمها إن لم يُرسل صراحة
    if role == 'doctor' and not data.get('delivery_places'):
        place = DOCTOR_CATEGORY_PLACES.get(data.get('category'))
        if place:
            data['delivery_places'] = [place]
    return None


@provider_foundation_bp.route('/services', methods=['GET'])
@token_required
def list_my_services(current_user):
    role, denial = _require_provider(current_user)
    if denial:
        return denial
    rows = ProviderService.query.filter_by(
        user_id=_owner_id(current_user, role), role=role) \
        .order_by(ProviderService.created_at.desc()).all()
    return jsonify({'services': [r.to_dict() for r in rows]})


@provider_foundation_bp.route('/services', methods=['POST'])
@token_required
def create_service(current_user):
    role, denial = _require_provider(current_user)
    if denial:
        return denial
    denial = _manager_only(current_user, role)
    if denial:
        return denial
    data = request.get_json(silent=True) or {}
    error = _category_error(role, data)
    if error:
        return jsonify({'message': error}), 400
    row, error = _service_payload(data, role=role)
    if error:
        return jsonify({'message': error}), 400
    row.user_id = _owner_id(current_user, role)
    row.role = role
    db.session.add(row)
    db.session.commit()
    return jsonify({'message': 'تمت إضافة الخدمة', 'service': row.to_dict()}), 201


@provider_foundation_bp.route('/services/<int:service_id>', methods=['PUT', 'DELETE'])
@token_required
def update_service(current_user, service_id):
    role, denial = _require_provider(current_user)
    if denial:
        return denial
    denial = _manager_only(current_user, role)
    if denial:
        return denial
    row = ProviderService.query.filter_by(
        id=service_id, user_id=_owner_id(current_user, role), role=role).first()
    if not row:
        return jsonify({'message': 'الخدمة غير موجودة'}), 404
    if request.method == 'DELETE':
        db.session.delete(row)
        db.session.commit()
        return jsonify({'message': 'تم حذف الخدمة'})
    data = request.get_json(silent=True) or {}
    error = _category_error(role, data)
    if error:
        return jsonify({'message': error}), 400
    row, error = _service_payload(data, row, role=role)
    if error:
        return jsonify({'message': error}), 400
    db.session.commit()
    return jsonify({'message': 'تم حفظ الخدمة', 'service': row.to_dict()})


# ── ساعات العمل والإغلاقات ───────────────────────────────────────────

def _hours_dicts(user_id, role):
    rows = {r.day_of_week: r for r in ProviderWorkingHours.query.filter_by(
        user_id=user_id, role=role).all()}
    if not rows and role == 'doctor':
        # الطبيب له جدول قائم في DoctorAvailability — يُعرض كما هو.
        doc = Doctor.query.filter_by(user_id=user_id).first()
        if doc:
            return [{
                'day_of_week': a.day_of_week,
                'start_time': a.start_time.strftime('%H:%M') if a.start_time else None,
                'end_time': a.end_time.strftime('%H:%M') if a.end_time else None,
                'is_open': bool(a.is_available),
            } for a in DoctorAvailability.query.filter_by(doctor_id=doc.id).all()]
    return [rows[d].to_dict() for d in sorted(rows)]


@provider_foundation_bp.route('/working-hours', methods=['GET'])
@token_required
def get_working_hours(current_user):
    role, denial = _require_provider(current_user)
    if denial:
        return denial
    closures = ProviderClosure.query.filter_by(
        user_id=_owner_id(current_user, role), role=role) \
        .order_by(ProviderClosure.start_date).all()
    return jsonify({
        'working_hours': _hours_dicts(_owner_id(current_user, role), role),
        'closures': [c.to_dict() for c in closures],
    })


@provider_foundation_bp.route('/working-hours', methods=['PUT'])
@token_required
def set_working_hours(current_user):
    role, denial = _require_provider(current_user)
    if denial:
        return denial
    denial = _manager_only(current_user, role)
    if denial:
        return denial
    data = request.get_json(silent=True) or {}
    rows = data.get('working_hours')
    if not isinstance(rows, list):
        return jsonify({'message': 'أرسل قائمة أيام وساعات العمل'}), 400
    parsed = []
    seen = set()
    for item in rows:
        try:
            day = int(item['day_of_week'])
            start = time.fromisoformat(str(item['start_time'])[:5])
            end = time.fromisoformat(str(item['end_time'])[:5])
        except (KeyError, TypeError, ValueError):
            return jsonify({'message': 'يوم أو وقت غير صالح'}), 400
        if day < 0 or day > 6 or day in seen:
            return jsonify({'message': 'يوم مكرر أو خارج الأسبوع'}), 400
        if item.get('is_open', True) and end <= start:
            return jsonify({'message': 'وقت الإغلاق يجب أن يكون بعد وقت الفتح'}), 400
        seen.add(day)
        parsed.append((day, start, end, bool(item.get('is_open', True))))
    ProviderWorkingHours.query.filter_by(
        user_id=_owner_id(current_user, role), role=role).delete()
    for day, start, end, is_open in parsed:
        db.session.add(ProviderWorkingHours(
            user_id=_owner_id(current_user, role), role=role, day_of_week=day,
            start_time=start, end_time=end, is_open=is_open))
    if role == 'doctor':
        # مزامنة جدول الطبيب القائم الذي يقرأه الحجز والمواعيد المتاحة.
        doc = Doctor.query.filter_by(user_id=current_user.id).first()
        if doc:
            DoctorAvailability.query.filter_by(doctor_id=doc.id).delete()
            for day, start, end, is_open in parsed:
                if is_open:
                    db.session.add(DoctorAvailability(
                        doctor_id=doc.id, day_of_week=day,
                        start_time=start, end_time=end, is_available=True))
    db.session.commit()
    return jsonify({
        'message': 'تم حفظ أيام وساعات العمل',
        'working_hours': _hours_dicts(_owner_id(current_user, role), role)})


@provider_foundation_bp.route('/closures', methods=['GET', 'POST'])
@token_required
def closures(current_user):
    role, denial = _require_provider(current_user)
    if denial:
        return denial
    if request.method == 'GET':
        rows = ProviderClosure.query.filter_by(
            user_id=_owner_id(current_user, role), role=role) \
            .order_by(ProviderClosure.start_date).all()
        return jsonify({'closures': [r.to_dict() for r in rows]})
    data = request.get_json(silent=True) or {}
    try:
        start = date.fromisoformat(str(data['start_date'])[:10])
        end = date.fromisoformat(str(data['end_date'])[:10])
    except (KeyError, TypeError, ValueError):
        return jsonify({'message': 'تاريخا بداية ونهاية الإغلاق مطلوبان (ميلادي)'}), 400
    if end < start:
        return jsonify({'message': 'تاريخ نهاية الإغلاق قبل بدايته'}), 400
    if (end - start).days > 366:
        return jsonify({'message': 'فترة الإغلاق أطول من سنة'}), 400
    row = ProviderClosure(
        user_id=_owner_id(current_user, role), role=role, start_date=start, end_date=end,
        reason=str(data.get('reason') or '').strip()[:300])
    db.session.add(row)
    db.session.commit()
    return jsonify({'message': 'تمت إضافة فترة الإغلاق',
                    'closure': row.to_dict()}), 201


@provider_foundation_bp.route('/closures/<int:closure_id>', methods=['DELETE'])
@token_required
def delete_closure(current_user, closure_id):
    role, denial = _require_provider(current_user)
    if denial:
        return denial
    row = ProviderClosure.query.filter_by(
        id=closure_id, user_id=_owner_id(current_user, role), role=role).first()
    if not row:
        return jsonify({'message': 'فترة الإغلاق غير موجودة'}), 404
    db.session.delete(row)
    db.session.commit()
    return jsonify({'message': 'تم حذف فترة الإغلاق'})



# ── عيادات الطبيب المتعددة (مرحلة 3) ─────────────────────────────────
# تُحفظ في Doctor.clinic_locations القائم (لا جدول جديد ولا حذف):
# كل عيادة بموقعها وتواصلها وأيامها وساعاتها وخدماتها المتاحة فيها.
# أول عيادة مفعّلة تنعكس على clinic_name/clinic_address حتى تبقى
# صفحات الدليل والحجز القائمة محدّثة.

def normalize_clinics(raw):
    clinics = []
    if not isinstance(raw, list):
        return clinics
    for index, item in enumerate(raw[:10]):
        if not isinstance(item, dict):
            continue
        hours = []
        for row in (item.get('working_hours') or [])[:7]:
            if not isinstance(row, dict):
                continue
            try:
                day = int(row['day_of_week'])
                start = time.fromisoformat(str(row['start_time'])[:5])
                end = time.fromisoformat(str(row['end_time'])[:5])
            except (KeyError, TypeError, ValueError):
                continue
            if 0 <= day <= 6:
                hours.append({
                    'day_of_week': day,
                    'start_time': start.strftime('%H:%M'),
                    'end_time': end.strftime('%H:%M'),
                    'is_open': bool(row.get('is_open', True)),
                })
        phones = item.get('phones') or []
        if isinstance(phones, str):
            phones = [p.strip() for p in phones.replace('،', ',').split(',')]
        _coords = parse_coords(item.get('latitude'),
                               item.get('longitude'))
        _address = str(item.get('address') or '').strip()
        _city = str(item.get('city') or '').strip()
        _state = ('precise' if _coords else
                  'address_only' if (_address or _city) else 'none')
        clinics.append({
            'location_state': _state,
            'location_label_ar': {
                'precise': 'موقع دقيق محدد على الخريطة',
                'address_only': 'عنوان مكتوب — لا موقع خريطة محدد',
                'none': 'لا موقع محدد بعد'}[_state],
            'map_url': (f'https://www.google.com/maps?q='
                        f'{_coords[0]},{_coords[1]}'
                        if _coords else None),
            'id': str(item.get('id') or f'clinic-{index + 1}')[:60],
            'name': str(item.get('name') or '').strip()[:200],
            'address': str(item.get('address') or '').strip()[:1000],
            'city': str(item.get('city') or '').strip()[:100],
            'phones': [str(p).strip()[:30] for p in phones
                       if str(p).strip()][:5],
            'latitude': _coords[0] if _coords else None,
            'longitude': _coords[1] if _coords else None,
            'working_hours': hours,
            'service_ids': [int(v) for v in (item.get('service_ids') or [])
                            if str(v).isdigit()][:50],
            'is_active': bool(item.get('is_active', True)),
        })
    return clinics


def _doctor_record(current_user, role):
    if role != 'doctor':
        return None, (jsonify(
            {'message': 'إدارة العيادات للطبيب فقط'}), 403)
    doc = Doctor.query.filter_by(user_id=current_user.id).first()
    if not doc:
        return None, (jsonify(
            {'message': 'لم يتم العثور على ملف الطبيب'}), 404)
    return doc, None


def _save_clinics(doc, clinics):
    doc.clinic_locations = clinics
    first = next((c for c in clinics if c['is_active']), None)
    if first:
        if first['name']:
            doc.clinic_name = first['name']
        if first['address']:
            doc.clinic_address = first['address']
    db.session.commit()
    return jsonify({'message': 'تم حفظ العيادات', 'clinics': clinics})


def _clinic_payload(current_user, data, existing=None):
    clinic = dict(existing or {})
    name = str(data.get('name', clinic.get('name') or '')).strip()
    if not name:
        return None, 'اسم العيادة مطلوب'
    clinic['name'] = name[:200]
    for field, limit in (('address', 1000), ('city', 100)):
        if field in data:
            clinic[field] = str(data[field] or '').strip()[:limit]
    if 'phones' in data:
        clinic['phones'] = data['phones']
    if 'latitude' in data or 'longitude' in data:
        if data.get('latitude') in (None, '') and \
                data.get('longitude') in (None, ''):
            clinic['latitude'] = clinic['longitude'] = None
        else:
            coords = parse_coords(data.get('latitude'),
                                  data.get('longitude'))
            if not coords:
                return None, 'إحداثيات موقع العيادة غير صالحة أو خارج مصر'
            clinic['latitude'], clinic['longitude'] = coords
    if 'working_hours' in data:
        if not isinstance(data['working_hours'], list):
            return None, 'أيام وساعات العيادة يجب أن تكون قائمة'
        clinic['working_hours'] = data['working_hours']
    if 'service_ids' in data:
        ids = data['service_ids']
        if not isinstance(ids, list):
            return None, 'خدمات العيادة يجب أن تكون قائمة'
        owned = {row.id for row in ProviderService.query.filter_by(
            user_id=current_user.id, role='doctor').all()}
        clinic['service_ids'] = [
            int(v) for v in ids if str(v).isdigit() and int(v) in owned]
    if 'is_active' in data:
        clinic['is_active'] = bool(data['is_active'])
    normalized = normalize_clinics([clinic])
    if not normalized:
        return None, 'بيانات العيادة غير صالحة'
    result = normalized[0]
    for row in result['working_hours']:
        if row['is_open'] and row['end_time'] <= row['start_time']:
            return None, 'وقت إغلاق العيادة يجب أن يكون بعد وقت الفتح'
    return result, None


@provider_foundation_bp.route('/clinics', methods=['GET', 'POST'])
@token_required
def clinics(current_user):
    role, denial = _require_provider(current_user)
    if denial:
        return denial
    doc, denial = _doctor_record(current_user, role)
    if denial:
        return denial
    current = normalize_clinics(doc.clinic_locations)
    if request.method == 'GET':
        services = ProviderService.query.filter_by(
            user_id=current_user.id, role='doctor') \
            .order_by(ProviderService.name).all()
        return jsonify({'clinics': current,
                        'services': [s.to_dict() for s in services]})
    if len(current) >= 10:
        return jsonify({'message': 'الحد الأقصى 10 عيادات'}), 400
    data = request.get_json(silent=True) or {}
    clinic, error = _clinic_payload(current_user, data)
    if error:
        return jsonify({'message': error}), 400
    import uuid
    clinic['id'] = f"clinic-{uuid.uuid4().hex[:12]}"
    return _save_clinics(doc, current + [clinic])


@provider_foundation_bp.route('/clinics/<clinic_id>',
                              methods=['PUT', 'DELETE'])
@token_required
def update_clinic(current_user, clinic_id):
    role, denial = _require_provider(current_user)
    if denial:
        return denial
    doc, denial = _doctor_record(current_user, role)
    if denial:
        return denial
    current = normalize_clinics(doc.clinic_locations)
    index = next((i for i, c in enumerate(current)
                  if c['id'] == clinic_id), None)
    if index is None:
        return jsonify({'message': 'العيادة غير موجودة'}), 404
    if request.method == 'DELETE':
        return _save_clinics(
            doc, [c for c in current if c['id'] != clinic_id])
    data = request.get_json(silent=True) or {}
    clinic, error = _clinic_payload(current_user, data, current[index])
    if error:
        return jsonify({'message': error}), 400
    clinic['id'] = clinic_id
    current[index] = clinic
    return _save_clinics(doc, current)


def clinic_block_reason(doctor, clinic_id, when, duration_minutes=None):
    """منع حجز خارج أيام/ساعات العيادة المختارة (إن حدّدها الطبيب)."""
    if not clinic_id or when is None:
        return None
    clinic = next((c for c in normalize_clinics(doctor.clinic_locations)
                   if c['id'] == clinic_id), None)
    if clinic is None or not clinic['is_active']:
        return 'العيادة المختارة غير متاحة للحجز حاليًا.'
    if not clinic['working_hours']:
        return None
    end_minutes = when.hour * 60 + when.minute + int(duration_minutes or 0)
    for row in clinic['working_hours']:
        if not row['is_open'] or row['day_of_week'] != when.weekday():
            continue
        start = time.fromisoformat(row['start_time'])
        end = time.fromisoformat(row['end_time'])
        if start <= when.time() and \
                end_minutes <= end.hour * 60 + end.minute:
            return None
    return (f"الموعد خارج أيام/ساعات عمل {clinic['name']}. "
            'اختر وقتًا من الأوقات المتاحة في هذه العيادة.')


# ── العرض العام للمرضى ───────────────────────────────────────────────

@provider_foundation_bp.route('/public/<role>/<int:user_id>', methods=['GET'])
def public_profile(role, user_id):
    """ملف مهني + خدمات مفعّلة فقط، ومن حساب معتمد ومنشور فقط."""
    if role not in PROVIDER_FOUNDATION_ROLES:
        return jsonify({'message': 'دور غير صالح'}), 404
    profile = _merged_profile(user_id, role)
    # بوابة واحدة لكل الأنواع من مصدر الحقيقة (Phase 2): الظاهر
    # فعليًا فقط — published لا يحجب معتمدًا ولا يُظهر غير معتمد.
    if not (profile.get('visibility') or {}).get('visible'):
        return jsonify({'message': 'المقدّم غير متاح للعامة'}), 404
    services = ProviderService.query.filter_by(
        user_id=user_id, role=role, is_active=True) \
        .order_by(ProviderService.name).all()
    today = date.today()
    upcoming_closures = ProviderClosure.query.filter(
        ProviderClosure.user_id == user_id,
        ProviderClosure.role == role,
        ProviderClosure.end_date >= today,
    ).order_by(ProviderClosure.start_date).all()
    # لا رقم ترخيص ولا بيانات حساسة في العرض العام أبدًا.
    public = {k: profile[k] for k in (
        'user_id', 'role', 'role_label', 'display_name', 'description',
        'specialty', 'image_url', 'address', 'city', 'latitude',
        'longitude', 'has_precise_location', 'location_state',
        'location_label_ar', 'map_url', 'entity_display_name',
        'phones', 'service_areas',
        'contact_methods', 'professional_details')}
    # حقول فارغة تُخفى من العام — لا «غير متاح» ولا ترخيص داخلي
    public = {k: v for k, v in public.items()
              if v not in (None, '', [], {}) or k in (
                  'latitude', 'longitude', 'has_precise_location',
                  'location_state', 'location_label_ar', 'map_url')}
    if role == 'doctor':
        verification = profile.get('verification') or {}
        public['is_verified'] = bool(verification.get('is_verified'))
        public['clinics'] = [
            c for c in (profile.get('clinics') or []) if c.get('is_active')]
    service_dicts = []
    for svc in services:
        payload = svc.to_dict()
        details = payload.get('details') or {}
        available = True
        if role == 'pharmacy':
            qty = details.get('stock_quantity')
            if qty is not None and qty <= 0:
                available = False
            stamp = details.get('stock_updated_at')
            if stamp:
                try:
                    updated = datetime.fromisoformat(str(stamp))
                    if (datetime.utcnow() - updated).days > STOCK_STALE_DAYS:
                        available = False
                        payload['stock_stale'] = True
                except ValueError:
                    pass
        payload['available'] = available
        service_dicts.append(payload)
    category_filter = request.args.get('category')
    if category_filter:
        service_dicts = [d for d in service_dicts
                         if d.get('category') == category_filter]
    return jsonify({
        'profile': public,
        'services': service_dicts,
        'working_hours': _hours_dicts(user_id, role),
        'closures': [c.to_dict() for c in upcoming_closures],
        'reviews': _public_reviews(user_id, role),
        'rating_summary': _rating_summary(user_id, role),
    })


# ── صندوق الطلبات الموحّد ────────────────────────────────────────────

ENTITY_LABELS = {
    'appointment': 'موعد', 'consultation': 'استشارة',
    'nursing_request': 'طلب تمريض', 'lab_request': 'طلب تحليل',
    'radiology_request': 'طلب أشعة', 'pharmacy_order': 'طلب أدوية',
    'blood_request': 'طلب دم', 'hospital_request': 'طلب مستشفى',
}
DETAIL_PATHS = {
    'appointment': '/appointments', 'consultation': '/consultations',
    'nursing_request': '/nursing', 'lab_request': '/lab-requests',
    'radiology_request': '/radiology', 'pharmacy_order': '/medication-orders',
    'blood_request': '/blood-bank',
    'hospital_request': '/provider?tab=requests',
}


def _patient_name(patient_id):
    patient = Patient.query.get(patient_id) if patient_id else None
    if not patient:
        return ''
    return f'{patient.first_name} {patient.last_name}'.strip()


def _user_display(user_id):
    from src.models.provider_foundation import actor_name_of
    user = User.query.get(user_id) if user_id else None
    if not user:
        return ''
    name = actor_name_of(user)
    return '' if name == 'غير مسجل' else name


def _center_registration_ids(user_id, role):
    """معرفات تسجيل الجهة المعتمدة — أساس ظهور الطلبات في الصندوق،
    لا مطابقة اسم المركز أبدًا."""
    query = ProviderRegistration.query.filter_by(
        user_id=user_id, status='approved')
    if role in ('lab', 'radiology_center', 'hospital', 'pharmacy', 'blood_bank'):
        query = query.filter_by(provider_type=role)
    return [r.id for r in query.all()]


def _center_matches(center_name, names):
    center = (center_name or '').strip()
    if not center:
        return False
    return any(center == name or center in name or name in center
               for name in names)


def _allowed_transitions(entity_type, raw_status, item, current_user, role):
    unified = unified_status(entity_type, raw_status)
    if entity_type == 'appointment':
        if unified == 'new':
            return ['accepted', 'rejected', 'cancelled']
        if unified == 'accepted':
            return ['completed', 'cancelled']
    elif entity_type == 'consultation':
        if unified == 'new':
            return ['accepted', 'rejected', 'cancelled']
        if unified == 'accepted':
            return ['completed', 'cancelled']
    elif entity_type == 'nursing_request':
        mine = item.nurse_id == current_user.id
        if getattr(item, 'dispatch_mode', None):
            return []  # عروض/إتمام من صفحة الطلب فقط
        if raw_status in ('PENDING', 'UNDER_REVIEW') and not mine:
            if getattr(item, 'requested_nurse_id', None) == current_user.id:
                return ['under_review', 'accepted', 'rejected']
            return ['under_review', 'accepted']
        if mine and raw_status == 'UNDER_REVIEW':
            # لا إتمام قبل قبول أبدًا
            return ['accepted', 'rejected', 'cancelled']
        if mine and raw_status in ('ACCEPTED', 'SCHEDULED',
                                   'IN_PROGRESS'):
            return ['completed', 'cancelled']
    elif entity_type == 'lab_request':
        if role in ('lab', 'hospital') and unified == 'new':
            return ['accepted', 'rejected']
        if role in ('lab', 'hospital') and raw_status == 'approved':
            return ['under_review']  # تم سحب العينة
    elif entity_type == 'radiology_request':
        if role in ('radiology_center', 'hospital') and unified == 'new':
            return ['accepted', 'rejected']
    elif entity_type == 'hospital_request':
        if raw_status in ('new', 'escalated'):
            return ['under_review', 'accepted', 'rejected', 'cancelled']
        if raw_status == 'under_review':
            return ['accepted', 'rejected', 'cancelled']
        if raw_status == 'accepted':
            return ['completed', 'cancelled']
    elif entity_type == 'pharmacy_order':
        if unified == 'new':
            return ['accepted', 'rejected', 'cancelled']
        if unified == 'accepted':
            options = ['cancelled']
            if item.fulfillment_method != 'delivery':
                options.append('completed')
            return options
    return []


def _inbox_item(entity_type, item, current_user, role, title, subtitle,
                patient_name, scheduled_at=None, extra=None):
    from src.models.provider_foundation import record_receipt
    from src.services.acceptance import default_mode, payload as acc_payload
    _kind = {'lab_request': 'lab', 'radiology_request': 'radiology',
             'pharmacy_order': 'pharmacy',
             'nursing_request': 'home_care'}.get(entity_type, entity_type)
    _receipt = record_receipt(_kind, item.id, current_user.id, 'received')
    payload = {
        **acc_payload(default_mode(role)),
        'id': item.id, 'kind': _kind,
        'order_number': f'{_kind.upper()}-{item.id}',
        'receipt': _receipt.to_dict() if _receipt else None,
        'alternative_status': getattr(item, 'alternative_status', None),
        'alternative_date': (item.alternative_date.isoformat()
                             if getattr(item, 'alternative_date', None)
                             else None),
        'entity_type': entity_type,
        'entity_label': ENTITY_LABELS[entity_type],
        'entity_id': item.id,
        'title': title,
        'subtitle': subtitle or '',
        'patient_name': patient_name or '',
        'status': item.status,
        'unified_status': unified_status(entity_type, item.status),
        'scheduled_at': scheduled_at.isoformat() if scheduled_at else None,
        'created_at': item.created_at.isoformat() if item.created_at else None,
        'detail_path': (
            f'/orders/home_care/{item.id}'
            if entity_type == 'nursing_request' else
            f'/orders/lab/{item.id}'
            if entity_type == 'lab_request' else
            f'/orders/radiology/{item.id}'
            if entity_type == 'radiology_request' else
            f'/orders/pharmacy/{item.id}'
            if entity_type == 'pharmacy_order' else
            f'/consultations/{item.id}'
            if entity_type == 'consultation' else
            DETAIL_PATHS[entity_type]),
        'status_label_ar': UNIFIED_STATUS_LABELS_AR.get(
            unified_status(entity_type, item.status),
            'حالة غير معروفة'),
        'allowed_transitions': _allowed_transitions(
            entity_type, item.status, item, current_user, role),
    }
    if extra:
        payload.update(extra)
    return payload


def _collect_inbox(current_user, role):
    """طلبات الجهة نفسها فقط، بنفس قواعد رؤية صفحاتها الأصلية."""
    items = []
    if role == 'doctor':
        doc = Doctor.query.filter_by(user_id=current_user.id).first()
        if doc:
            for appt in Appointment.query.filter_by(doctor_id=doc.id) \
                    .order_by(Appointment.created_at.desc()).limit(200).all():
                type_labels = {
                    'in_person': 'كشف عيادة',
                    'telemedicine': 'استشارة فيديو',
                    'home_visit': 'زيارة منزلية',
                }
                items.append(_inbox_item(
                    'appointment', appt, current_user, role,
                    type_labels.get(appt.appointment_type, 'موعد'),
                    appt.reason or '', _patient_name(appt.patient_id),
                    appt.appointment_date))
        for row in Consultation.query.filter_by(doctor_id=current_user.id) \
                .order_by(Consultation.created_at.desc()).limit(200).all():
            items.append(_inbox_item(
                'consultation', row, current_user, role, 'استشارة مرئية',
                'طلب طارئ' if row.emergency_requested else '',
                _user_display(row.patient_id), row.scheduled_at))
    elif role == 'nurse':
        rows = NursingServiceRequest.query.filter(or_(
            NursingServiceRequest.nurse_id == current_user.id,
            NursingServiceRequest.requested_nurse_id == current_user.id,
            NursingServiceRequest.status.in_(('PENDING', 'UNDER_REVIEW')),
        )).order_by(NursingServiceRequest.created_at.desc()).limit(200).all()
        for row in rows:
            if row.patient_id == current_user.id and row.nurse_id != current_user.id:
                continue  # طلبي كمريض لا يدخل صندوقي كمقدّم
            # طلب موجّه لممرض آخر لا يظهر في صندوقي إطلاقًا.
            if (row.requested_nurse_id
                    and row.requested_nurse_id != current_user.id
                    and row.nurse_id != current_user.id):
                continue
            mine = row.nurse_id == current_user.id
            targeted = row.requested_nurse_id == current_user.id
            # خصوصية مراحل: قبل الإسناد الاسم الأول فقط وبلا عنوان
            # تفصيلي لأي مقدم — المنطقة العامة فقط إن وجدت.
            from src.services.home_care import (
                description_without_contact, patient_price_payload,
                short_patient_name)
            full_name = _user_display(row.patient_id)
            patient_name = full_name if mine else \
                short_patient_name(full_name)
            area = (getattr(row, 'area_label', None)
                    or ' — '.join(x for x in (
                        getattr(row, 'city', None),
                        getattr(row, 'governorate', None)) if x)
                    or 'غير محدد')
            entry = _inbox_item(
                'nursing_request', row, current_user, role,
                row.service_type,
                area if area != 'غير محدد' else '', patient_name,
                row.scheduled_at if mine else None)
            entry['inbox_card'] = {
                'patient_name': patient_name,
                'area_label': area,
                'scheduled_at': entry['scheduled_at'],
                'approx_time': None,
                'description': (row.description if mine else
                                description_without_contact(
                                    row.description))
                               or 'غير محدد',
                'patient_price_label_ar': patient_price_payload(
                    row)['patient_price_label_ar'],
                'service_type': row.service_type,
                'detail_url': f'/orders/home_care/{row.id}',
            }
            items.append(entry)
    elif role in ('lab', 'hospital'):
        reg_ids = _center_registration_ids(
            _owner_id(current_user, role), role)
        if reg_ids:
            rows = LabRequest.query.filter(
                LabRequest.provider_registration_id.in_(reg_ids)
            ).order_by(LabRequest.created_at.desc()).limit(200).all()
            for row in rows:
                items.append(_inbox_item(
                    'lab_request', row, current_user, role,
                        row.test_name, row.lab_center_name or '',
                        _patient_name(row.patient_id), row.scheduled_datetime,
                        extra={'home_collection': bool(row.home_collection),
                               'collection_address': row.collection_address or ''
                               if row.home_collection else ''}))
    if role in ('radiology_center', 'hospital'):
        reg_ids = _center_registration_ids(
            _owner_id(current_user, role), role)
        if reg_ids:
            rows = RadiologyRequest.query.filter(
                RadiologyRequest.provider_registration_id.in_(reg_ids)
            ).order_by(RadiologyRequest.created_at.desc()).limit(200).all()
            for row in rows:
                items.append(_inbox_item(
                    'radiology_request', row, current_user, role,
                        f'{row.scan_type} — {row.body_part}',
                        row.radiology_center_name or '',
                        _patient_name(row.patient_id), row.scheduled_datetime,
                        extra={'home_service': bool(
                                   getattr(row, 'home_service', False)),
                               'collection_address': (
                                   getattr(row, 'home_address', '') or '')
                               if getattr(row, 'home_service', False)
                               else ''}))
    if role == 'hospital':
        owner_id = _owner_id(current_user, role)
        permission = _hospital_permission(current_user, role)
        rows = HospitalRequest.query.filter_by(hospital_user_id=owner_id) \
            .order_by(HospitalRequest.created_at.desc()).limit(200).all()
        type_labels = {
            'ambulance': 'طلب إسعاف', 'emergency': 'طلب طوارئ',
            'lab': 'طلب تحاليل', 'radiology': 'طلب أشعة',
            'pharmacy': 'طلب صيدلية/صرف',
        }
        for row in rows:
            if not _can_see_hospital_request(current_user, role, row):
                continue  # كل قسم يرى طلباته فقط
            items.append(_inbox_item(
                'hospital_request', row, current_user, role,
                type_labels.get(row.request_type, 'طلب مستشفى'),
                f'أولوية: {row.priority}' if row.priority else '',
                row.patient_name))
    elif role == 'pharmacy':
        reg = ProviderRegistration.query.filter_by(
            user_id=current_user.id, provider_type='pharmacy',
            status='approved').first()
        if reg:
            rows = PharmacyOrder.query.filter_by(preferred_pharmacy_id=reg.id) \
                .order_by(PharmacyOrder.created_at.desc()).limit(200).all()
            for row in rows:
                meds = ', '.join(
                    str(m.get('name') or '') for m in row.medications
                    if isinstance(m, dict) and m.get('name'))
                items.append(_inbox_item(
                    'pharmacy_order', row, current_user, role,
                    meds or 'طلب أدوية',
                    'توصيل للمنزل' if row.fulfillment_method == 'delivery'
                    else 'استلام من الصيدلية',
                    _patient_name(row.patient_id)))
    elif role == 'blood_bank':
        # ما يصل المراكز فعلًا هو المُرسَل بعد مراجعة المستند (forwarded).
        rows = BloodRequest.query.filter_by(document_status='forwarded') \
            .order_by(BloodRequest.created_at.desc()).limit(200).all()
        for row in rows:
            items.append(_inbox_item(
                'blood_request', row, current_user, role,
                f'{row.blood_type} — {row.units_needed} وحدة',
                row.hospital_name or '', row.patient_name or '',
                row.needed_by_date))
    items.sort(key=lambda i: i['created_at'] or '', reverse=True)
    return items


@provider_foundation_bp.route('/inbox', methods=['GET'])
@token_required
def inbox(current_user):
    role, denial = _require_provider(current_user)
    if denial:
        return denial
    items = _collect_inbox(current_user, role)
    db.session.commit()
    counts = {status: 0 for status in
              ('new', 'under_review', 'accepted', 'rejected',
               'completed', 'cancelled')}
    for item in items:
        counts[item['unified_status']] = counts.get(item['unified_status'], 0) + 1
    status_filter = request.args.get('status')
    if status_filter:
        items = [i for i in items if i['unified_status'] == status_filter]
    if request.args.get('home') in ('1', 'true'):
        items = [i for i in items if i.get('home_collection')
                 or i.get('home_service')]
    return jsonify({'items': items, 'counts': counts, 'role': role})


def _owned_inbox_item(current_user, role, entity_type, entity_id):
    """نفس قواعد رؤية الصندوق، لعنصر واحد — غيره 404 لا تسريب."""
    for item in _collect_inbox(current_user, role):
        if item['entity_type'] == entity_type and item['entity_id'] == entity_id:
            models = {
                'appointment': Appointment, 'consultation': Consultation,
                'nursing_request': NursingServiceRequest,
                'lab_request': LabRequest,
                'radiology_request': RadiologyRequest,
                'pharmacy_order': PharmacyOrder,
                'blood_request': BloodRequest,
                'hospital_request': HospitalRequest,
            }
            return models[entity_type].query.get(entity_id), item
    return None, None


# انتقال موحّد → (حالة أصلية) لكل كيان؛ القيود في _allowed_transitions
TRANSITION_TARGETS = {
    'appointment': {'accepted': 'confirmed', 'rejected': 'cancelled',
                    'completed': 'completed', 'cancelled': 'cancelled'},
    'consultation': {'accepted': 'accepted', 'rejected': 'declined',
                     'completed': 'completed', 'cancelled': 'cancelled'},
    'nursing_request': {'under_review': 'UNDER_REVIEW',
                        'accepted': 'ACCEPTED', 'rejected': 'REJECTED',
                        'completed': 'COMPLETED', 'cancelled': 'CANCELLED'},
    'lab_request': {'accepted': 'approved', 'rejected': 'rejected',
                    'under_review': 'sample_collected'},
    'radiology_request': {'accepted': 'approved', 'rejected': 'rejected'},
    'pharmacy_order': {'accepted': 'confirmed', 'rejected': 'cancelled',
                       'completed': 'dispensed', 'cancelled': 'cancelled'},
    'blood_request': {},
    'hospital_request': {'under_review': 'under_review',
                         'accepted': 'accepted', 'rejected': 'rejected',
                         'completed': 'completed', 'cancelled': 'cancelled'},
}


@provider_foundation_bp.route(
    '/inbox/<entity_type>/<int:entity_id>/transition', methods=['POST'])
@token_required
def inbox_transition(current_user, entity_type, entity_id):
    role, denial = _require_provider(current_user)
    if denial:
        return denial
    item, summary = _owned_inbox_item(current_user, role, entity_type, entity_id)
    if not item:
        return jsonify({'message': 'الطلب غير موجود في صندوقك'}), 404
    data = request.get_json(silent=True) or {}
    target = data.get('to_status')
    note = str(data.get('note') or '').strip()[:1000]
    if target == 'rejected' and not note:
        return jsonify({'message': (
            'اكتب سبب الرفض — سيصل للمريض كما كتبته حرفيًا')}), 400
    if target not in summary['allowed_transitions']:
        return jsonify({
            'message': 'هذا الانتقال غير متاح لحالة الطلب الحالية — '
                       'أكمل الإجراء من صفحة الطلب الأصلية إن لزم'}), 400
    if target in ('accepted', 'under_review'):
        # لا استقبال/قبول قبل approved خادميًا (رفض/إلغاء يبقيان متاحين).
        from src.services.provider_approval import approval_state
        approved, reason, _reg = approval_state(
            _owner_id(current_user, role), role)
        if not approved:
            return jsonify({'message': (
                f'لا يمكن استقبال الطلبات قبل الاعتماد — {reason}')}), 403
    raw_target = TRANSITION_TARGETS[entity_type][target]
    previous = item.status

    if entity_type == 'nursing_request':
        nurse = NurseProfile.query.filter_by(
            user_id=current_user.id, is_active=True).first()
        if not nurse:
            return jsonify({'message': 'لا يمكن إلا للممرض المعتمد تنفيذ الطلبات'}), 403
        if target in ('under_review', 'accepted'):
            item.nurse_id = current_user.id
        if target == 'rejected':
            item.rejection_reason = note or None
        db.session.add(NursingRequestStatusHistory(
            request_id=item.id, status=raw_target,
            changed_by=current_user.id, note=note or None))
    elif entity_type == 'appointment':
        db.session.add(AppointmentHistory(
            appointment_id=item.id, previous_status=previous,
            new_status=raw_target,
            change_reason=note or 'تغيير من صندوق الطلبات',
            changed_by=current_user.id))
    elif entity_type in ('lab_request', 'radiology_request'):
        if target == 'rejected' and not note:
            return jsonify({'message': 'سبب الرفض مطلوب'}), 400
        if target == 'accepted':
            item.approved_by_user_id = current_user.id
            item.approved_at = datetime.utcnow()
            if note:
                item.approval_notes = note
        elif target == 'rejected':
            item.rejection_reason = note
    elif entity_type == 'hospital_request':
        if target == 'rejected' and not note:
            return jsonify({'message': 'سبب الرفض مطلوب'}), 400
        if target == 'rejected':
            item.rejection_reason = note
        item.handled_by_user_id = current_user.id
        _audit(item.hospital_user_id, 'hospital', current_user,
               f'hospital_request_{target}', 'hospital_request', item.id, note)
    elif entity_type == 'pharmacy_order':
        if target in ('rejected', 'cancelled') and not note:
            return jsonify({'message': (
                'سبب الرفض مطلوب (غير متوفر / يحتاج مراجعة وصفة / غيره)')}), 400
        if target == 'completed':
            item.dispensed_at = datetime.utcnow()
        if target in ('rejected', 'cancelled'):
            item.cancelled_reason = note

    item.status = raw_target
    if hasattr(item, 'updated_at'):
        item.updated_at = datetime.utcnow()
    from src.models.provider_foundation import record_receipt
    _kind = {'lab_request': 'lab', 'radiology_request': 'radiology',
             'pharmacy_order': 'pharmacy',
             'nursing_request': 'home_care'}.get(entity_type, entity_type)
    record_receipt(_kind, item.id, current_user.id, 'acted', target)
    record_request_event(
        entity_type, item.id, raw_target, changed_by=current_user,
        from_status=previous, provider_user_id=current_user.id,
        provider_role=role, note=note)

    # إشعار صاحب الطلب بنفس نمط الصفحات الأصلية
    patient_user_id = None
    if entity_type == 'appointment':
        patient = Patient.query.get(item.patient_id)
        patient_user_id = patient.user_id if patient else None
    elif entity_type in ('consultation', 'nursing_request'):
        patient_user_id = item.patient_id
    elif entity_type in ('lab_request', 'radiology_request'):
        patient_user_id = item.requesting_user_id
    elif entity_type == 'pharmacy_order':
        patient = Patient.query.get(item.patient_id)
        patient_user_id = patient.user_id if patient else None
    elif entity_type == 'hospital_request':
        patient_user_id = item.patient_user_id
    labels = {'accepted': 'تم قبول طلبك', 'rejected': 'تم رفض طلبك',
              'completed': 'اكتمل طلبك', 'cancelled': 'تم إلغاء طلبك',
              'under_review': 'طلبك قيد المراجعة'}
    if patient_user_id and patient_user_id != current_user.id:
        _notify(patient_user_id,
                f"{labels.get(target, 'تحديث على طلبك')} — "
                f"{ENTITY_LABELS[entity_type]} رقم #{item.id}",
                note or f'{ENTITY_LABELS[entity_type]} رقم #{item.id}: '
                        f'{labels.get(target, "تم تحديث الحالة")}.',
                entity_type, item.id)
    db.session.commit()
    refreshed = [i for i in _collect_inbox(current_user, role)
                 if i['entity_type'] == entity_type
                 and i['entity_id'] == entity_id]
    return jsonify({'message': 'تم تحديث حالة الطلب',
                    'item': refreshed[0] if refreshed else summary})


@provider_foundation_bp.route(
    '/inbox/<entity_type>/<int:entity_id>/history', methods=['GET'])
@token_required
def inbox_history(current_user, entity_type, entity_id):
    role, denial = _require_provider(current_user)
    if denial:
        return denial
    item, _summary = _owned_inbox_item(current_user, role, entity_type, entity_id)
    if not item:
        return jsonify({'message': 'الطلب غير موجود في صندوقك'}), 404
    events = [e.to_dict() for e in ProviderRequestEvent.query.filter_by(
        entity_type=entity_type, entity_id=entity_id)
        .order_by(ProviderRequestEvent.created_at).all()]
    # دمج السجلات القائمة قبل الأساس الموحّد (مواعيد/تمريض)
    legacy = []
    if entity_type == 'appointment':
        for row in AppointmentHistory.query.filter_by(
                appointment_id=entity_id).order_by(
                AppointmentHistory.created_at).all():
            legacy.append({
                'from_status': row.previous_status,
                'to_status': row.new_status,
                'unified_status': unified_status(entity_type, row.new_status),
                'changed_by_user_id': row.changed_by,
                'changed_by_name': _user_display(row.changed_by),
                'note': row.change_reason or '',
                'created_at': row.created_at.isoformat() if row.created_at else None,
                'legacy': True,
            })
    elif entity_type == 'nursing_request':
        for row in NursingRequestStatusHistory.query.filter_by(
                request_id=entity_id).order_by(
                NursingRequestStatusHistory.created_at).all():
            legacy.append({
                'from_status': None, 'to_status': row.status,
                'unified_status': unified_status(entity_type, row.status),
                'changed_by_user_id': row.changed_by,
                'changed_by_name': _user_display(row.changed_by),
                'note': row.note or '',
                'created_at': row.created_at.isoformat() if row.created_at else None,
                'legacy': True,
            })
    # السجل الموحّد يكرر ما كُتب في السجل الأصلي لنفس الانتقال؛
    # عند وجوده نفضّله ونضيف من القديم ما سبق أول حدث موحّد فقط.
    if events:
        first = events[0]['created_at'] or ''
        legacy = [row for row in legacy
                  if (row['created_at'] or '') < first]
    history = sorted(legacy + events, key=lambda r: r['created_at'] or '')
    from src.models.provider_foundation import (
        UNIFIED_STATUS_LABELS_AR, actor_label_of)
    for row in history:
        actor_user = (User.query.get(row['changed_by_user_id'])
                      if row.get('changed_by_user_id') else None)
        row['actor_label_ar'] = actor_label_of(
            actor_user, row.get('provider_role')
            or row.get('actor_role'), row.get('changed_by_name'))
        row['changed_by_name'] = row['actor_label_ar'].split(
            ' — ')[0]
        row['status_label_ar'] = UNIFIED_STATUS_LABELS_AR.get(
            row.get('unified_status'), 'حالة غير معروفة')
    return jsonify({'history': history})


# ── تقييمات الخدمة (مرحلة 2: التمريض) ────────────────────────────────
# خصوصية صارمة: العرض العام بالاسم الأول وحرف من الأخير فقط، بلا
# عنوان/تفاصيل حالة/تواصل. المزود يرد أو يُبلّغ؛ المُبلَّغ يختفي من
# العام حتى تراجعه الإدارة.

def _reviewer_display(patient_user_id):
    name = _user_display(patient_user_id)
    parts = [p for p in name.split(' ') if p]
    if not parts:
        return 'مريض'
    if len(parts) == 1:
        return parts[0]
    return f'{parts[0]} {parts[-1][0]}.'


def _review_dict(review, public=True):
    data = {
        'id': review.id,
        'rating': review.rating,
        'comment': review.comment or '',
        'reply': review.reply or '',
        'service_name': review.service_name or '',
        'reviewer_name': _reviewer_display(review.patient_user_id),
        'created_at': review.created_at.isoformat()
        if review.created_at else None,
        'replied_at': review.replied_at.isoformat()
        if review.replied_at else None,
    }
    if not public:
        data.update(status=review.status,
                    report_reason=review.report_reason or '')
    return data


def _legacy_doctor_ratings(user_id):
    """تقييمات الطبيب القديمة (appointment_ratings) التي لم تُنقل بعد
    لنظام التقييم الموحّد — تُعرض وتُحسب مرة واحدة فقط، ولا تُكرَّر
    إن وُجد تقييم موحّد لنفس الموعد."""
    doc = Doctor.query.filter_by(user_id=user_id).first()
    if not doc:
        return []
    reviewed = {r.entity_id for r in ProviderReview.query.filter_by(
        provider_user_id=user_id, provider_role='doctor',
        entity_type='appointment').all()}
    rows = AppointmentRating.query.join(Appointment).filter(
        Appointment.doctor_id == doc.id).all()
    return [r for r in rows if r.appointment_id not in reviewed]


def _public_reviews(user_id, role):
    rows = ProviderReview.query.filter_by(
        provider_user_id=user_id, provider_role=role, status='visible') \
        .order_by(ProviderReview.created_at.desc()).limit(50).all()
    result = [_review_dict(r) for r in rows]
    if role == 'doctor':
        for legacy in _legacy_doctor_ratings(user_id):
            appt = db.session.get(Appointment, legacy.appointment_id)
            patient = db.session.get(Patient, appt.patient_id) if appt else None
            name = (f'{patient.first_name} {patient.last_name[0]}.'
                    if patient and patient.last_name else 'مريض')
            result.append({
                'id': f'legacy-{legacy.id}', 'rating': legacy.rating,
                'comment': legacy.review or '', 'reply': '',
                'service_name': '', 'reviewer_name': name,
                'created_at': legacy.created_at.isoformat()
                if legacy.created_at else None, 'replied_at': None})
        result.sort(key=lambda r: r['created_at'] or '', reverse=True)
        result = result[:50]
    return result


def _rating_summary(user_id, role):
    rows = ProviderReview.query.filter_by(
        provider_user_id=user_id, provider_role=role,
        status='visible').all()
    values = [r.rating for r in rows]
    if role == 'doctor':
        values += [r.rating for r in _legacy_doctor_ratings(user_id)]
    if not values:
        return {'average': None, 'count': 0}
    return {
        'average': round(sum(values) / len(values), 1),
        'count': len(values),
    }


def _sync_doctor_rating(user_id):
    """متوسط الطبيب في الدليل = التقييمات الظاهرة فقط (موحّدة+قديمة)."""
    doc = Doctor.query.filter_by(user_id=user_id).first()
    if not doc:
        return
    summary = _rating_summary(user_id, 'doctor')
    doc.rating = summary['average'] or 0.0
    doc.total_reviews = summary['count']


# ── إنشاء تقييم بعد خدمة مكتملة (طبيب/معمل/صيدلية/أشعة) ─────────────
# نفس نظام التمريض: طلب مكتمل مرتبط بالمريض فعليًا فقط، مرة واحدة
# لكل خدمة، وخصوصية الاسم الأول وحرف من الأخير في العرض العام.

def _unique_center_user(center_name, provider_type):
    """مستخدم المنشأة المعتمدة المطابقة لاسم المركز إن كانت واحدة فقط
    — عند الغموض لا نخمّن صاحب التقييم."""
    matches = []
    for reg in ProviderRegistration.query.filter_by(
            provider_type=provider_type, status='approved').all():
        if _center_matches(center_name, [reg.legal_name or '']):
            matches.append(reg)
    return matches[0].user_id if len(matches) == 1 else None


def _review_target(current_user, entity_type, entity_id):
    """(provider_user_id, provider_role, service_name) أو (None, رسالة, كود)."""
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if entity_type == 'appointment':
        item = db.session.get(Appointment, entity_id)
        if not item or not patient or item.patient_id != patient.id:
            return None, 'الموعد غير موجود', 404
        if item.status != 'completed':
            return None, 'التقييم متاح بعد اكتمال الموعد فقط', 400
        doc = db.session.get(Doctor, item.doctor_id)
        if not doc:
            return None, 'الطبيب غير موجود', 404
        labels = {'in_person': 'حجز عيادة', 'telemedicine': 'استشارة عن بعد',
                  'home_visit': 'زيارة منزلية'}
        return (doc.user_id, 'doctor',
                labels.get(item.appointment_type, 'موعد طبيب')), None, None
    if entity_type == 'consultation':
        item = db.session.get(Consultation, entity_id)
        if not item or item.patient_id != current_user.id:
            return None, 'الاستشارة غير موجودة', 404
        if item.status != 'completed':
            return None, 'التقييم متاح بعد اكتمال الاستشارة فقط', 400
        return (item.doctor_id, 'doctor', 'استشارة عن بعد'), None, None
    if entity_type == 'lab_request':
        item = db.session.get(LabRequest, entity_id)
        if not item or not (patient and item.patient_id == patient.id) \
                and item.requesting_user_id != current_user.id:
            return None, 'طلب التحليل غير موجود', 404
        if item.status != 'completed':
            return None, 'التقييم متاح بعد اكتمال التحليل فقط', 400
        reg = db.session.get(ProviderRegistration,
                             item.provider_registration_id) \
            if item.provider_registration_id else None
        provider_id = item.result_uploaded_by or item.approved_by_user_id \
            or (reg.user_id if reg and reg.status == 'approved' else None)
        if not provider_id:
            return None, ('لا يمكن تحديد المعمل صاحب هذا الطلب على '
                          'المنصة، فلا يمكن نشر تقييم له'), 400
        return (provider_id, 'lab', item.test_name or 'تحليل'), None, None
    if entity_type == 'radiology_request':
        item = db.session.get(RadiologyRequest, entity_id)
        if not item or not (patient and item.patient_id == patient.id) \
                and item.requesting_user_id != current_user.id:
            return None, 'طلب الأشعة غير موجود', 404
        if item.status != 'shared':
            return None, 'التقييم متاح بعد اكتمال الأشعة واستلام التقرير فقط', 400
        reg = db.session.get(ProviderRegistration,
                             item.provider_registration_id) \
            if item.provider_registration_id else None
        provider_id = item.report_uploaded_by or item.images_uploaded_by \
            or item.approved_by_user_id \
            or (reg.user_id if reg and reg.status == 'approved' else None)
        if not provider_id:
            return None, ('لا يمكن تحديد مركز الأشعة صاحب هذا الطلب على '
                          'المنصة، فلا يمكن نشر تقييم له'), 400
        service = ' — '.join(x for x in (item.scan_type, item.body_part) if x)
        return (provider_id, 'radiology_center',
                service or 'أشعة'), None, None
    if entity_type == 'pharmacy_order':
        item = db.session.get(PharmacyOrder, entity_id)
        if not item or not patient or item.patient_id != patient.id:
            return None, 'طلب الأدوية غير موجود', 404
        if item.status not in ('dispensed', 'delivered'):
            return None, 'التقييم متاح بعد صرف الطلب أو توصيله فقط', 400
        reg = db.session.get(ProviderRegistration,
                             item.preferred_pharmacy_id) \
            if item.preferred_pharmacy_id else None
        if not reg or reg.provider_type != 'pharmacy' \
                or reg.status != 'approved':
            return None, ('لا يمكن تحديد الصيدلية صاحبة هذا الطلب على '
                          'المنصة، فلا يمكن نشر تقييم لها'), 400
        return (reg.user_id, 'pharmacy', 'طلب أدوية'), None, None
    return None, 'نوع خدمة غير صالح للتقييم', 400


@provider_foundation_bp.route('/reviews', methods=['POST'])
@token_required
def create_review(current_user):
    data = request.get_json(silent=True) or {}
    entity_type = str(data.get('entity_type') or '')
    try:
        entity_id = int(data.get('entity_id'))
        rating = int(data.get('rating'))
    except (TypeError, ValueError):
        return jsonify({'message': 'اختر تقييمًا من 1 إلى 5'}), 400
    if rating < 1 or rating > 5:
        return jsonify({'message': 'اختر تقييمًا من 1 إلى 5'}), 400
    target, message, code = _review_target(current_user, entity_type,
                                           entity_id)
    if not target:
        return jsonify({'message': message}), code
    provider_user_id, provider_role, service_name = target
    if provider_user_id == current_user.id:
        return jsonify({'message': 'لا يمكنك تقييم خدمتك بنفسك'}), 400
    existing = ProviderReview.query.filter_by(
        entity_type=entity_type, entity_id=entity_id).first()
    if existing:
        return jsonify({'message': 'قيّمت هذه الخدمة من قبل'}), 409
    review = ProviderReview(
        provider_user_id=provider_user_id, provider_role=provider_role,
        patient_user_id=current_user.id, entity_type=entity_type,
        entity_id=entity_id, service_name=service_name[:200],
        rating=rating,
        comment=str(data.get('comment') or '').strip()[:2000])
    db.session.add(review)
    db.session.flush()
    if provider_role == 'doctor':
        _sync_doctor_rating(provider_user_id)
    _notify(provider_user_id, 'تقييم جديد لخدمتك',
            f'قيّم مريض خدمة {service_name} بـ{rating} من 5.',
            'provider_review', review.id)
    db.session.commit()
    return jsonify({'message': 'شكرًا، تم نشر تقييمك',
                    'review': _review_dict(review)}), 201


@provider_foundation_bp.route('/reviews/reviewed', methods=['GET'])
@token_required
def my_reviewed_entities(current_user):
    """معرفات خدماتي التي قيّمتها — لإخفاء نموذج التقييم عنها."""
    entity_type = request.args.get('entity_type') or ''
    rows = ProviderReview.query.filter_by(
        patient_user_id=current_user.id, entity_type=entity_type).all()
    return jsonify({'entity_type': entity_type,
                    'reviewed_ids': [r.entity_id for r in rows]})


@provider_foundation_bp.route('/reviews', methods=['GET'])
@token_required
def my_reviews(current_user):
    role, denial = _require_provider(current_user)
    if denial:
        return denial
    rows = ProviderReview.query.filter_by(
        provider_user_id=current_user.id, provider_role=role) \
        .order_by(ProviderReview.created_at.desc()).limit(200).all()
    return jsonify({
        'reviews': [_review_dict(r, public=False) for r in rows],
        'rating_summary': _rating_summary(current_user.id, role),
    })


def _own_review(current_user, role, review_id):
    return ProviderReview.query.filter_by(
        id=review_id, provider_user_id=current_user.id,
        provider_role=role).first()


@provider_foundation_bp.route('/reviews/<int:review_id>/reply',
                              methods=['POST'])
@token_required
def reply_review(current_user, review_id):
    role, denial = _require_provider(current_user)
    if denial:
        return denial
    review = _own_review(current_user, role, review_id)
    if not review:
        return jsonify({'message': 'التقييم غير موجود'}), 404
    reply = str((request.get_json(silent=True) or {}).get('reply')
                or '').strip()[:2000]
    if not reply:
        return jsonify({'message': 'اكتب الرد أولًا'}), 400
    review.reply = reply
    review.replied_at = datetime.utcnow()
    _notify(review.patient_user_id, 'رد على تقييمك',
            'رد مقدّم الخدمة على تقييمك.', 'provider_review', review.id)
    db.session.commit()
    return jsonify({'message': 'تم نشر الرد',
                    'review': _review_dict(review, public=False)})


@provider_foundation_bp.route('/reviews/<int:review_id>/report',
                              methods=['POST'])
@token_required
def report_review(current_user, review_id):
    role, denial = _require_provider(current_user)
    if denial:
        return denial
    review = _own_review(current_user, role, review_id)
    if not review:
        return jsonify({'message': 'التقييم غير موجود'}), 404
    if review.status == 'reported':
        return jsonify({'message': 'هذا التقييم مُبلَّغ عنه بالفعل '
                                   'وبانتظار مراجعة الإدارة'}), 409
    reason = str((request.get_json(silent=True) or {}).get('reason')
                 or '').strip()[:1000]
    if not reason:
        return jsonify({'message': 'اذكر سبب الإبلاغ'}), 400
    review.status = 'reported'
    review.report_reason = reason
    review.reported_at = datetime.utcnow()
    if role == 'doctor':
        db.session.flush()
        _sync_doctor_rating(current_user.id)
    db.session.commit()
    return jsonify({
        'message': 'تم الإبلاغ — اختفى التقييم من العرض العام '
                   'حتى تراجعه الإدارة',
        'review': _review_dict(review, public=False)})


def _require_admin(current_user):
    from src.routes.auth import is_platform_admin
    if not is_platform_admin(current_user):
        return (jsonify({'message': 'للإدارة فقط'}), 403)
    return None


@provider_foundation_bp.route('/reviews/reported', methods=['GET'])
@token_required
def reported_reviews(current_user):
    denial = _require_admin(current_user)
    if denial:
        return denial
    rows = ProviderReview.query.filter_by(status='reported') \
        .order_by(ProviderReview.reported_at.desc()).limit(200).all()
    return jsonify({'reviews': [
        {**_review_dict(r, public=False),
         'provider_user_id': r.provider_user_id,
         'provider_role': r.provider_role,
         'provider_name': _user_display(r.provider_user_id)}
        for r in rows]})


@provider_foundation_bp.route('/reviews/<int:review_id>/moderate',
                              methods=['POST'])
@token_required
def moderate_review(current_user, review_id):
    denial = _require_admin(current_user)
    if denial:
        return denial
    review = db.session.get(ProviderReview, review_id)
    if not review:
        return jsonify({'message': 'التقييم غير موجود'}), 404
    action = (request.get_json(silent=True) or {}).get('action')
    if action == 'restore':
        review.status = 'visible'
        review.report_reason = ''
        review.reported_at = None
    elif action == 'hide':
        review.status = 'hidden'
    else:
        return jsonify({'message': 'إجراء غير صالح'}), 400
    if review.provider_role == 'doctor':
        db.session.flush()
        _sync_doctor_rating(review.provider_user_id)
    db.session.commit()
    return jsonify({'message': 'تم تحديث حالة التقييم',
                    'review': _review_dict(review, public=False)})


# ── مرحلة 4: المستشفى — إعدادات وطلبات استقبال ومستخدمون فرعيون ─────

HOSPITAL_PRIORITY_LEVELS = ('critical', 'urgent', 'routine')
EMERGENCY_DISCLAIMER = (
    'هذا الطلب داخل المنصة ليس بديلًا عن الطوارئ الرسمية — '
    'في حالة طارئة اتصل بالإسعاف 123 فورًا.')


def _hospital_settings(owner_id):
    row = HospitalSettings.query.filter_by(user_id=owner_id).first()
    if not row:
        row = HospitalSettings(user_id=owner_id, priority_levels=[])
        db.session.add(row)
        db.session.flush()
    return row


@provider_foundation_bp.route('/hospital/settings', methods=['GET', 'PUT'])
@token_required
def hospital_settings(current_user):
    role, denial = _require_provider(current_user)
    if denial:
        return denial
    if role != 'hospital':
        return jsonify({'message': 'هذه الصفحة للمستشفيات فقط'}), 403
    owner_id = _owner_id(current_user, role)
    row = _hospital_settings(owner_id)
    if request.method == 'GET':
        db.session.commit()
        return jsonify({'settings': row.to_dict(),
                        'permission': _hospital_permission(current_user, role),
                        'disclaimer': EMERGENCY_DISCLAIMER})
    denial = _manager_only(current_user, role)
    if denial:
        return denial
    data = request.get_json(silent=True) or {}
    if 'priority_levels' in data:
        levels = data['priority_levels']
        if not isinstance(levels, list) or any(
                level not in HOSPITAL_PRIORITY_LEVELS for level in levels):
            return jsonify({'message': 'مستويات أولوية غير صالحة'}), 400
        row.priority_levels = levels
    if 'notification_path' in data:
        path = str(data['notification_path'] or '').strip()
        if path not in ('', 'reception', 'manager', 'both'):
            return jsonify({'message': 'مسار إشعار غير صالح'}), 400
        row.notification_path = path
    if 'notification_note' in data:
        row.notification_note = str(data['notification_note'] or '').strip()[:1000]
    if 'escalation_minutes' in data:
        raw = data['escalation_minutes']
        if raw in (None, ''):
            row.escalation_minutes = None
        else:
            try:
                minutes = int(raw)
            except (TypeError, ValueError):
                return jsonify({'message': 'دقائق التصعيد يجب أن تكون رقمًا'}), 400
            if minutes <= 0 or minutes > 24 * 60:
                return jsonify({'message': 'دقائق تصعيد غير معقولة'}), 400
            row.escalation_minutes = minutes
    for field in ('ambulance_enabled', 'emergency_enabled'):
        if field in data:
            setattr(row, field, bool(data[field]))
    # ضبط الأولوية ومسار الإشعار قبل تفعيل الإسعاف/الطوارئ — إلزامي
    if (row.ambulance_enabled or row.emergency_enabled) and not (
            row.priority_levels and row.notification_path):
        db.session.rollback()
        return jsonify({'message': (
            'اضبط مستويات الأولوية ومسار الإشعار أولًا قبل تفعيل '
            'استقبال الإسعاف/الطوارئ')}), 400
    row.updated_by_user_id = current_user.id
    _audit(owner_id, 'hospital', current_user, 'hospital_settings_update',
           'hospital_settings', row.id,
           f"ambulance={bool(row.ambulance_enabled)} "
           f"emergency={bool(row.emergency_enabled)} "
           f"path={row.notification_path}")
    db.session.commit()
    return jsonify({'message': 'تم حفظ إعدادات المستشفى',
                    'settings': row.to_dict()})


@provider_foundation_bp.route('/hospital/requests', methods=['POST'])
@token_required
def create_hospital_request(current_user):
    """طلب مريض لمستشفى معتمد — حد أدنى بيانات، بلا رقم قومي/عنوان."""
    data = request.get_json(silent=True) or {}
    request_type = str(data.get('request_type') or '').strip()
    if request_type not in HOSPITAL_REQUEST_TYPES:
        return jsonify({'message': 'نوع طلب غير صالح'}), 400
    try:
        hospital_user_id = int(data.get('hospital_user_id'))
    except (TypeError, ValueError):
        return jsonify({'message': 'اختر المستشفى أولًا'}), 400
    reg = ProviderRegistration.query.filter_by(
        user_id=hospital_user_id, provider_type='hospital').first()
    if not reg:
        return jsonify({'message': 'المستشفى غير معتمد على المنصة'}), 404
    # تعريف «قابل للطلب» الواحد: طلب لمستشفى غير قابل = 409
    # بنفس سبب الشارة، لا طلب في الفراغ.
    from src.services.orderable import orderable_state
    _state = orderable_state(hospital_user_id, 'hospital')
    if not _state['orderable']:
        return jsonify({
            'code': 'ORDER_NO_PROVIDER',
            'message': ('المستشفى لا يستقبل طلبات حاليًا — '
                        + _state['reason_ar']),
            'reason_code': _state['reason_code'],
        }), 409
    department = None
    items_snapshot = []
    if request_type in ('lab', 'radiology', 'pharmacy'):
        try:
            department_id = int(data.get('department_id'))
        except (TypeError, ValueError):
            return jsonify({'code': 'DEPARTMENT_REQUIRED', 'message': (
                'اختر قسم المستشفى أولًا — طلبات المعمل والأشعة '
                'والصيدلية تصل لقسمها فقط')}), 400
        department = HospitalProviderDepartment.query.filter_by(
            id=department_id, hospital_user_id=hospital_user_id,
            department_type=request_type, is_active=True).first()
        if not department:
            return jsonify({'code': 'DEPARTMENT_MISMATCH', 'message': (
                'هذا القسم لا يتبع المستشفى المختار أو لا يطابق '
                'نوع الطلب')}), 400
        if not department.accepting_orders:
            return jsonify({'code': 'DEPARTMENT_STOPPED', 'message': (
                'هذا القسم موقوف الاستقبال حاليًا — اختر قسمًا آخر')}), 409
        raw_items = data.get('items') or []
        if not isinstance(raw_items, list):
            return jsonify({'message': 'عناصر الطلب غير صالحة'}), 400
        for raw in raw_items:
            if not isinstance(raw, dict):
                return jsonify({'message': 'عنصر طلب غير صالح'}), 400
            try:
                catalog_item_id = int(raw.get('catalog_item_id'))
                qty = int(raw.get('quantity') or 1)
            except (TypeError, ValueError):
                return jsonify({'message': (
                    'كل عنصر يحتاج catalog_item_id من قائمة القسم')}), 400
            offer = DepartmentCatalogItem.query.filter_by(
                department_id=department.id,
                catalog_item_id=catalog_item_id, is_available=True).first()
            if not offer or qty <= 0:
                return jsonify({'message': (
                    'عنصر غير متاح في قائمة هذا القسم')}), 409
            items_snapshot.append({**offer.to_dict(), 'quantity': qty})
    patient_name = str(data.get('patient_name') or '').strip()[:200]
    contact_phone = str(data.get('contact_phone') or '').strip()[:30]
    if not patient_name or not contact_phone:
        return jsonify({'message': 'الاسم ورقم التواصل مطلوبان'}), 400
    priority = str(data.get('priority') or 'routine').strip()
    if priority not in HOSPITAL_PRIORITY_LEVELS:
        return jsonify({'message': 'أولوية غير صالحة'}), 400
    if request_type in ('ambulance', 'emergency'):
        settings = HospitalSettings.query.filter_by(
            user_id=hospital_user_id).first()
        enabled = settings and (
            settings.ambulance_enabled if request_type == 'ambulance'
            else settings.emergency_enabled)
        if not enabled:
            return jsonify({'message': (
                'المستشفى لم يفعّل استقبال هذا النوع بعد. '
                + EMERGENCY_DISCLAIMER)}), 409
        if priority not in (settings.priority_levels or []):
            return jsonify({'message': 'المستشفى لا يستقبل هذه الأولوية'}), 400
    row = HospitalRequest(
        hospital_user_id=hospital_user_id, request_type=request_type,
        patient_user_id=current_user.id, patient_name=patient_name,
        contact_phone=contact_phone, priority=priority,
        description=str(data.get('description') or '').strip()[:1000],
        location_note=str(data.get('location_note') or '').strip()[:500],
        status='new',
        department_id=department.id if department else None,
        items_snapshot=items_snapshot)
    db.session.add(row)
    db.session.flush()
    record_request_event('hospital_request', row.id, 'new',
                         changed_by=current_user,
                         provider_user_id=hospital_user_id,
                         provider_role='hospital')
    # إشعار حسب مسار الإشعار المضبوط: المدير و/أو الريسبشن
    settings = HospitalSettings.query.filter_by(
        user_id=hospital_user_id).first()
    path = settings.notification_path if settings else ''
    recipients = {hospital_user_id}
    if path in ('reception', 'both', ''):
        for member in ProviderStaffMember.query.filter_by(
                owner_user_id=hospital_user_id, role='hospital',
                is_active=True).all():
            if member.permission in ('reception', 'manager') or (
                    department is not None and (
                        getattr(member, 'department_id', None) == department.id
                        or (not getattr(member, 'department_id', None)
                            and member.permission == request_type))) or (
                    department is None
                    and HOSPITAL_REQUEST_PERMISSION.get(request_type)
                    == member.permission):
                recipients.add(member.member_user_id)
    labels = {'ambulance': 'طلب إسعاف جديد', 'emergency': 'طلب طوارئ جديد',
              'lab': 'طلب تحاليل جديد', 'radiology': 'طلب أشعة جديد',
              'pharmacy': 'طلب صيدلية جديد'}
    for user_id in recipients:
        if user_id != current_user.id:
            _notify(user_id, labels[request_type],
                    f'طلب #{row.id} — أولوية {priority}',
                    'hospital_request', row.id)
    db.session.commit()
    return jsonify({'message': 'تم إرسال الطلب للمستشفى',
                    'request': row.to_dict(),
                    'disclaimer': EMERGENCY_DISCLAIMER}), 201


@provider_foundation_bp.route('/hospital/requests', methods=['GET'])
@token_required
def list_hospital_requests(current_user):
    role, denial = _require_provider(current_user)
    if denial:
        return denial
    if role != 'hospital':
        return jsonify({'message': 'هذه الصفحة للمستشفيات فقط'}), 403
    owner_id = _owner_id(current_user, role)
    permission = _hospital_permission(current_user, role)
    rows = HospitalRequest.query.filter_by(hospital_user_id=owner_id) \
        .order_by(HospitalRequest.created_at.desc()).limit(300).all()
    rows = [r for r in rows
            if _can_see_hospital_request(current_user, role, r)]
    department_filter = request.args.get('department_id')
    if department_filter == 'unclassified':
        rows = [r for r in rows if not r.department_id]
    elif department_filter:
        try:
            rows = [r for r in rows
                    if r.department_id == int(department_filter)]
        except ValueError:
            return jsonify({'message': 'قسم غير صالح'}), 400
    type_filter = request.args.get('type')
    if type_filter:
        rows = [r for r in rows if r.request_type == type_filter]
    counts = {t: 0 for t in HOSPITAL_REQUEST_TYPES}
    for row in HospitalRequest.query.filter_by(hospital_user_id=owner_id).all():
        if _can_see_hospital_request(current_user, role, row):
            counts[row.request_type] = counts.get(row.request_type, 0) + 1
    return jsonify({'requests': [r.to_dict() for r in rows],
                    'counts': counts, 'permission': permission,
                    'disclaimer': EMERGENCY_DISCLAIMER})


@provider_foundation_bp.route(
    '/hospital/requests/<int:request_id>/transition', methods=['POST'])
@token_required
def hospital_request_transition(current_user, request_id):
    role, denial = _require_provider(current_user)
    if denial:
        return denial
    if role != 'hospital':
        return jsonify({'message': 'هذه الصفحة للمستشفيات فقط'}), 403
    owner_id = _owner_id(current_user, role)
    permission = _hospital_permission(current_user, role)
    row = HospitalRequest.query.filter_by(
        id=request_id, hospital_user_id=owner_id).first()
    if not row or not _can_see_hospital_request(current_user, role, row):
        return jsonify({'message': 'الطلب غير موجود في قسمك'}), 404
    data = request.get_json(silent=True) or {}
    action = str(data.get('action') or '').strip()
    note = str(data.get('note') or '').strip()[:1000]
    allowed = {
        'new': ('under_review', 'accepted', 'rejected', 'escalated', 'cancelled'),
        'escalated': ('under_review', 'accepted', 'rejected', 'cancelled'),
        'under_review': ('accepted', 'rejected', 'escalated', 'cancelled'),
        'accepted': ('completed', 'escalated', 'cancelled'),
    }
    if action not in allowed.get(row.status, ()):
        return jsonify({'message': 'هذا الإجراء غير متاح لحالة الطلب'}), 400
    if action == 'rejected' and not note:
        return jsonify({'message': 'سبب الرفض مطلوب'}), 400
    previous = row.status
    if action == 'escalated':
        row.escalation_level = (row.escalation_level or 0) + 1
    if action == 'rejected':
        row.rejection_reason = note
    row.status = action
    row.handled_by_user_id = current_user.id
    record_request_event('hospital_request', row.id, action,
                         changed_by=current_user, from_status=previous,
                         provider_user_id=owner_id,
                         provider_role='hospital', note=note)
    _audit(owner_id, 'hospital', current_user,
           f'hospital_request_{action}', 'hospital_request', row.id, note)
    if row.patient_user_id and row.patient_user_id != current_user.id:
        labels = {'accepted': 'تم قبول طلبك من المستشفى',
                  'rejected': 'تم رفض طلبك من المستشفى',
                  'completed': 'اكتمل طلبك لدى المستشفى',
                  'under_review': 'طلبك قيد المراجعة بالمستشفى',
                  'escalated': 'تم تصعيد طلبك داخل المستشفى',
                  'cancelled': 'تم إلغاء طلبك'}
        _notify(row.patient_user_id, labels.get(action, 'تحديث على طلبك'),
                note or f'طلب مستشفى #{row.id}', 'hospital_request', row.id)
    db.session.commit()
    return jsonify({'message': 'تم تحديث الطلب', 'request': row.to_dict()})


@provider_foundation_bp.route(
    '/hospital/<int:hospital_user_id>/departments', methods=['GET'])
@token_required
def public_hospital_departments(current_user, hospital_user_id):
    """أقسام مستشفى معتمد للاختيار؛ الموقوف يظهر بسبب ولا يُختار."""
    reg = ProviderRegistration.query.filter_by(
        user_id=hospital_user_id, provider_type='hospital',
        status='approved').first()
    if not reg:
        return jsonify({'message': 'المستشفى غير معتمد على المنصة'}), 404
    rows = HospitalProviderDepartment.query.filter_by(
        hospital_user_id=hospital_user_id, is_active=True).order_by(
        HospitalProviderDepartment.id).all()
    return jsonify({'departments': [_department_payload(r) for r in rows]})


@provider_foundation_bp.route('/hospital/departments',
                              methods=['GET', 'POST'])
@token_required
def hospital_departments(current_user):
    role, denial = _require_provider(current_user)
    if denial:
        return denial
    if role != 'hospital':
        return jsonify({'message': 'هذه الصفحة للمستشفيات فقط'}), 403
    owner_id = _owner_id(current_user, role)
    if request.method == 'GET':
        rows = HospitalProviderDepartment.query.filter_by(
            hospital_user_id=owner_id, is_active=True).order_by(
            HospitalProviderDepartment.id).all()
        rows = [r for r in rows
                if _department_member(current_user, role, r)
                or _hospital_permission(current_user, role) == 'reception']
        return jsonify({'departments': [_department_payload(r) for r in rows],
                        'permission': _hospital_permission(current_user, role)})
    denial = _manager_only(current_user, role)
    if denial:
        return denial
    data = request.get_json(silent=True) or {}
    dtype = str(data.get('department_type') or '').strip()
    name = str(data.get('name') or '').strip()[:200]
    if dtype not in HOSPITAL_DEPARTMENT_TYPES or not name:
        return jsonify({'message': 'نوع القسم واسمه مطلوبان'}), 400
    reg = ProviderRegistration.query.filter_by(
        user_id=owner_id, provider_type='hospital').first()
    row = HospitalProviderDepartment(
        hospital_user_id=owner_id,
        provider_registration_id=reg.id if reg else None,
        department_type=dtype, name=name,
        accepting_orders=bool(data.get('accepting_orders', True)))
    db.session.add(row)
    try:
        db.session.flush()
    except Exception:
        db.session.rollback()
        return jsonify({'message': 'يوجد قسم بنفس الاسم والنوع'}), 409
    _audit(owner_id, 'hospital', current_user, 'department_created',
           'hospital_provider_department', row.id, f'type={dtype}')
    db.session.commit()
    return jsonify({'message': 'تم إنشاء القسم',
                    'department': _department_payload(row)}), 201


@provider_foundation_bp.route('/hospital/departments/<int:department_id>',
                              methods=['PUT'])
@token_required
def hospital_department_update(current_user, department_id):
    role, denial = _require_provider(current_user)
    if denial:
        return denial
    if role != 'hospital':
        return jsonify({'message': 'هذه الصفحة للمستشفيات فقط'}), 403
    denial = _manager_only(current_user, role)
    if denial:
        return denial
    owner_id = _owner_id(current_user, role)
    row = HospitalProviderDepartment.query.filter_by(
        id=department_id, hospital_user_id=owner_id).first()
    if not row:
        return jsonify({'message': 'القسم غير موجود'}), 404
    data = request.get_json(silent=True) or {}
    if 'name' in data:
        row.name = str(data['name'] or '').strip()[:200] or row.name
    if 'accepting_orders' in data:
        row.accepting_orders = bool(data['accepting_orders'])
    if 'is_active' in data:
        row.is_active = bool(data['is_active'])
    _audit(owner_id, 'hospital', current_user, 'department_updated',
           'hospital_provider_department', row.id,
           f"accepting={bool(row.accepting_orders)}")
    db.session.commit()
    return jsonify({'message': 'تم حفظ القسم',
                    'department': _department_payload(row)})


@provider_foundation_bp.route(
    '/hospital/departments/<int:department_id>/items',
    methods=['GET', 'POST'])
@token_required
def hospital_department_items(current_user, department_id):
    role, denial = _require_provider(current_user)
    if denial:
        return denial
    if role != 'hospital':
        return jsonify({'message': 'هذه الصفحة للمستشفيات فقط'}), 403
    owner_id = _owner_id(current_user, role)
    department = HospitalProviderDepartment.query.filter_by(
        id=department_id, hospital_user_id=owner_id, is_active=True).first()
    if not department or not _department_member(
            current_user, role, department):
        return jsonify({'message': 'القسم غير موجود في صلاحيتك'}), 403
    if request.method == 'GET':
        return jsonify({'department': _department_payload(department)})
    if department.department_type == 'other':
        return jsonify({'message': 'قائمة العناصر لأقسام الصيدلية والمعمل والأشعة'}), 400
    data = request.get_json(silent=True) or {}
    try:
        catalog_item_id = int(data.get('catalog_item_id'))
    except (TypeError, ValueError):
        return jsonify({'message': 'اختر عنصرًا من القاموس'}), 400
    name = code = ''
    if department.department_type == 'lab':
        from src.models.lab_imaging import LabTestCatalog
        catalog = LabTestCatalog.query.get(catalog_item_id)
        if catalog:
            name, code = catalog.name_ar, catalog.code
    elif department.department_type == 'radiology':
        from src.models.lab_imaging import ImagingExam
        catalog = ImagingExam.query.get(catalog_item_id)
        if catalog:
            name, code = catalog.name_ar, catalog.code
    else:
        from src.models.drugs import Drug
        catalog = Drug.query.get(catalog_item_id)
        if catalog:
            name = catalog.name_ar or catalog.name_en
    if not catalog:
        return jsonify({'message': 'العنصر غير موجود في القاموس'}), 404
    price = data.get('price_egp')
    if price not in (None, ''):
        try:
            price = float(price)
        except (TypeError, ValueError):
            return jsonify({'message': 'السعر يجب أن يكون رقمًا'}), 400
        if price < 0:
            return jsonify({'message': 'السعر لا يكون سالبًا'}), 400
    else:
        price = None
    row = DepartmentCatalogItem.query.filter_by(
        department_id=department.id,
        catalog_item_id=catalog_item_id).first()
    if row is None:
        row = DepartmentCatalogItem(
            department_id=department.id,
            catalog_kind=department.department_type,
            catalog_item_id=catalog_item_id)
        db.session.add(row)
    row.name_snapshot, row.code_snapshot = name, code
    row.price_egp = price
    row.duration_minutes = data.get('duration_minutes') or None
    row.preparation_note = str(data.get('preparation_note') or '')[:1000]
    row.is_available = bool(data.get('is_available', True))
    _audit(owner_id, 'hospital', current_user, 'department_item_saved',
           'department_catalog_item', catalog_item_id,
           f'department={department.id}')
    db.session.commit()
    return jsonify({'message': 'تم حفظ عنصر القسم', 'item': row.to_dict()}), 201


@provider_foundation_bp.route(
    '/hospital/departments/<int:department_id>/inbox', methods=['GET'])
@token_required
def hospital_department_inbox(current_user, department_id):
    role, denial = _require_provider(current_user)
    if denial:
        return denial
    if role != 'hospital':
        return jsonify({'message': 'هذه الصفحة للمستشفيات فقط'}), 403
    owner_id = _owner_id(current_user, role)
    department = HospitalProviderDepartment.query.filter_by(
        id=department_id, hospital_user_id=owner_id, is_active=True).first()
    if not department or not _department_member(
            current_user, role, department):
        return jsonify({'message': 'صندوق القسم لأعضائه فقط'}), 403
    rows = HospitalRequest.query.filter_by(
        hospital_user_id=owner_id, department_id=department.id).order_by(
        HospitalRequest.created_at.desc()).limit(300).all()
    return jsonify({'department': _department_payload(department),
                    'requests': [r.to_dict() for r in rows]})


@provider_foundation_bp.route('/hospital/staff', methods=['GET', 'POST'])
@token_required
def hospital_staff(current_user):
    role, denial = _require_provider(current_user)
    if denial:
        return denial
    if role != 'hospital':
        return jsonify({'message': 'هذه الصفحة للمستشفيات فقط'}), 403
    owner_id = _owner_id(current_user, role)
    if request.method == 'GET':
        rows = ProviderStaffMember.query.filter_by(
            owner_user_id=owner_id, role='hospital') \
            .order_by(ProviderStaffMember.created_at).all()
        members = []
        for row in rows:
            members.append(row.to_dict(User.query.get(row.member_user_id)))
        return jsonify({'staff': members,
                        'permission': _hospital_permission(current_user, role)})
    denial = _manager_only(current_user, role)
    if denial:
        return denial
    import secrets as _secrets
    from werkzeug.security import generate_password_hash
    data = request.get_json(silent=True) or {}
    email = str(data.get('email') or '').strip().lower()[:120]
    display_name = str(data.get('display_name') or '').strip()[:200]
    permission = str(data.get('permission') or '').strip()
    if permission not in HOSPITAL_PERMISSIONS:
        return jsonify({'message': 'صلاحية غير صالحة'}), 400
    if '@' not in email or '.' not in email.split('@')[-1]:
        return jsonify({'message': 'بريد إلكتروني غير صالح'}), 400
    if User.query.filter_by(email=email).first():
        return jsonify({'message': 'هذا البريد مسجل بالفعل'}), 409
    # كلمة سر مؤقتة: يحددها المدير أو تُولَّد وتظهر مرة واحدة فقط
    temp_password = str(data.get('temp_password') or '').strip()
    generated = False
    if not temp_password:
        temp_password = _secrets.token_urlsafe(9)
        generated = True
    if len(temp_password) < 8:
        return jsonify({'message': 'كلمة السر المؤقتة 8 أحرف على الأقل'}), 400
    member = User(
        username=(display_name or email.split('@')[0])[:80],
        email=email, password_hash=generate_password_hash(temp_password),
        user_type='hospital', is_active=True, must_change_password=True)
    db.session.add(member)
    db.session.flush()
    department_id = data.get('department_id')
    if department_id:
        dept = HospitalProviderDepartment.query.filter_by(
            id=department_id, hospital_user_id=owner_id).first()
        if not dept or dept.department_type != permission:
            return jsonify({'message': 'القسم لا يطابق صلاحية المستخدم'}), 400
    row = ProviderStaffMember(
        owner_user_id=owner_id, member_user_id=member.id, role='hospital',
        permission=permission, display_name=display_name, is_active=True,
        department_id=int(department_id) if department_id else None,
        created_by_user_id=current_user.id)
    db.session.add(row)
    _audit(owner_id, 'hospital', current_user, 'staff_created',
           'provider_staff_member', member.id,
           f'permission={permission} email={email}')
    db.session.commit()
    payload = {'message': 'تمت إضافة المستخدم — سيُجبر على تغيير كلمة السر أول دخول',
               'staff': row.to_dict(member)}
    if generated:
        payload['temp_password'] = temp_password  # تظهر مرة واحدة للمدير
    return jsonify(payload), 201


@provider_foundation_bp.route('/hospital/staff/<int:staff_id>',
                              methods=['PUT', 'DELETE'])
@token_required
def hospital_staff_member(current_user, staff_id):
    role, denial = _require_provider(current_user)
    if denial:
        return denial
    if role != 'hospital':
        return jsonify({'message': 'هذه الصفحة للمستشفيات فقط'}), 403
    denial = _manager_only(current_user, role)
    if denial:
        return denial
    owner_id = _owner_id(current_user, role)
    row = ProviderStaffMember.query.filter_by(
        id=staff_id, owner_user_id=owner_id, role='hospital').first()
    if not row:
        return jsonify({'message': 'المستخدم غير موجود'}), 404
    member = User.query.get(row.member_user_id)
    if request.method == 'DELETE':
        row.is_active = False
        if member:
            member.is_active = False
        _audit(owner_id, 'hospital', current_user, 'staff_disabled',
               'provider_staff_member', row.member_user_id)
        db.session.commit()
        return jsonify({'message': 'تم تعطيل المستخدم'})
    data = request.get_json(silent=True) or {}
    if 'permission' in data:
        if data['permission'] not in HOSPITAL_PERMISSIONS:
            return jsonify({'message': 'صلاحية غير صالحة'}), 400
        row.permission = data['permission']
    if 'department_id' in data:
        dept_id = data['department_id']
        if dept_id:
            dept = HospitalProviderDepartment.query.filter_by(
                id=dept_id, hospital_user_id=owner_id).first()
            if not dept or dept.department_type != row.permission:
                return jsonify({'message': 'القسم لا يطابق صلاحية المستخدم'}), 400
            row.department_id = dept.id
        else:
            row.department_id = None
    if 'display_name' in data:
        row.display_name = str(data['display_name'] or '').strip()[:200]
    if 'is_active' in data:
        row.is_active = bool(data['is_active'])
        if member:
            member.is_active = bool(data['is_active'])
    if data.get('reset_password'):
        import secrets as _secrets
        from werkzeug.security import generate_password_hash
        temp_password = _secrets.token_urlsafe(9)
        if member:
            member.password_hash = generate_password_hash(temp_password)
            member.must_change_password = True
        _audit(owner_id, 'hospital', current_user, 'staff_password_reset',
               'provider_staff_member', row.member_user_id)
        db.session.commit()
        return jsonify({'message': 'تم إصدار كلمة سر مؤقتة جديدة',
                        'temp_password': temp_password,
                        'staff': row.to_dict(member)})
    _audit(owner_id, 'hospital', current_user, 'staff_updated',
           'provider_staff_member', row.member_user_id,
           f'permission={row.permission} active={bool(row.is_active)}')
    db.session.commit()
    return jsonify({'message': 'تم حفظ المستخدم',
                    'staff': row.to_dict(member)})


@provider_foundation_bp.route('/hospital/audit', methods=['GET'])
@token_required
def hospital_audit(current_user):
    role, denial = _require_provider(current_user)
    if denial:
        return denial
    if role != 'hospital':
        return jsonify({'message': 'هذه الصفحة للمستشفيات فقط'}), 403
    denial = _manager_only(current_user, role)
    if denial:
        return denial
    owner_id = _owner_id(current_user, role)
    rows = ProviderAuditLog.query.filter_by(
        owner_user_id=owner_id, role='hospital') \
        .order_by(ProviderAuditLog.created_at.desc()).limit(200).all()
    return jsonify({'audit': [r.to_dict() for r in rows]})


# ── مرحلة 5: المعمل — تحديد ميعاد السحب ─────────────────────────────

@provider_foundation_bp.route('/lab/requests/<int:request_id>/schedule',
                              methods=['POST'])
@token_required
def schedule_lab_collection(current_user, request_id):
    """تحديد ميعاد سحب العينة (بالمعمل أو منزلي) لطلب موجّه لمعملي."""
    role, denial = _require_provider(current_user)
    if denial:
        return denial
    if role not in ('lab', 'hospital'):
        return jsonify({'message': 'هذه الصفحة للمعامل فقط'}), 403
    item, _summary = _owned_inbox_item(
        current_user, role, 'lab_request', request_id)
    if not item:
        return jsonify({'message': 'الطلب غير موجود في صندوقك'}), 404
    if item.status not in ('requested', 'approved'):
        return jsonify({'message': 'لا يمكن تحديد ميعاد لحالة الطلب الحالية'}), 400
    data = request.get_json(silent=True) or {}
    raw_when = str(data.get('scheduled_datetime') or '').strip()
    try:
        when = datetime.fromisoformat(raw_when.replace('Z', ''))
    except ValueError:
        return jsonify({'message': 'ميعاد السحب غير صالح'}), 400
    if when < datetime.utcnow():
        return jsonify({'message': 'ميعاد السحب في الماضي'}), 400
    from src.models.provider_foundation import booking_block_reason
    block = booking_block_reason(_owner_id(current_user, role), role, when)
    if block:
        return jsonify({'message': block}), 400
    if 'home_collection' in data:
        item.home_collection = bool(data['home_collection'])
    item.scheduled_datetime = when
    item.collection_date = when.date()
    item.collection_time = when.strftime('%H:%M')
    if data.get('collection_staff_name'):
        item.collection_staff_name = str(
            data['collection_staff_name']).strip()[:200]
    record_request_event(
        'lab_request', item.id, item.status, changed_by=current_user,
        from_status=item.status, provider_user_id=current_user.id,
        provider_role=role,
        note=f"ميعاد السحب: {when.isoformat()}"
             f"{' (منزلي)' if item.home_collection else ' (بالمعمل)'}")
    if item.requesting_user_id and item.requesting_user_id != current_user.id:
        _notify(item.requesting_user_id, 'تم تحديد ميعاد سحب العينة',
                f"{'سحب منزلي' if item.home_collection else 'سحب بالمعمل'}"
                f" — {when.strftime('%Y-%m-%d %H:%M')}",
                'lab_request', item.id)
    db.session.commit()
    return jsonify({'message': 'تم تحديد ميعاد السحب',
                    'request_id': item.id,
                    'scheduled_datetime': when.isoformat(),
                    'home_collection': bool(item.home_collection)})


# ── مرحلة 7: الأشعة — تحديد ميعاد الفحص ─────────────────────────────

@provider_foundation_bp.route(
    '/radiology/requests/<int:request_id>/schedule', methods=['POST'])
@token_required
def schedule_radiology_exam(current_user, request_id):
    """تحديد ميعاد أشعة (بالمركز أو منزلية) لطلب موجّه لمركزي."""
    role, denial = _require_provider(current_user)
    if denial:
        return denial
    if role not in ('radiology_center', 'hospital'):
        return jsonify({'message': 'هذه الصفحة لمراكز الأشعة فقط'}), 403
    item, _summary = _owned_inbox_item(
        current_user, role, 'radiology_request', request_id)
    if not item:
        return jsonify({'message': 'الطلب غير موجود في صندوقك'}), 404
    if item.status not in ('requested', 'approved'):
        return jsonify({'message': 'لا يمكن تحديد ميعاد لحالة الطلب الحالية'}), 400
    data = request.get_json(silent=True) or {}
    raw_when = str(data.get('scheduled_datetime') or '').strip()
    try:
        when = datetime.fromisoformat(raw_when.replace('Z', ''))
    except ValueError:
        return jsonify({'message': 'ميعاد الأشعة غير صالح'}), 400
    if when < datetime.utcnow():
        return jsonify({'message': 'ميعاد الأشعة في الماضي'}), 400
    from src.models.provider_foundation import booking_block_reason
    block = booking_block_reason(_owner_id(current_user, role), role, when)
    if block:
        return jsonify({'message': block}), 400
    if 'home_service' in data:
        item.home_service = bool(data['home_service'])
    item.scheduled_datetime = when
    record_request_event(
        'radiology_request', item.id, item.status, changed_by=current_user,
        from_status=item.status, provider_user_id=current_user.id,
        provider_role=role,
        note=f"ميعاد الأشعة: {when.isoformat()}"
             f"{' (منزلية)' if item.home_service else ' (بالمركز)'}")
    if item.requesting_user_id and item.requesting_user_id != current_user.id:
        _notify(item.requesting_user_id, 'تم تحديد ميعاد الأشعة',
                f"{'أشعة منزلية' if item.home_service else 'أشعة بالمركز'}"
                f" — {when.strftime('%Y-%m-%d %H:%M')}",
                'radiology_request', item.id)
    db.session.commit()
    return jsonify({'message': 'تم تحديد ميعاد الأشعة',
                    'request_id': item.id,
                    'scheduled_datetime': when.isoformat(),
                    'home_service': bool(item.home_service)})


# ── مرحلة 8: المخزون والفصائل ────────────────────────────────────────

def _require_blood_bank(current_user):
    role, denial = _require_provider(current_user)
    if denial:
        return None, denial
    if role != 'blood_bank':
        return None, (jsonify({
            'message': 'هذه الصفحة للمخزون والفصائل فقط'}), 403)
    return role, None


def _blood_alerts(owner_id):
    from datetime import date as _date, timedelta as _td
    today = _date.today()
    units = BloodUnit.query.filter_by(owner_user_id=owner_id).all()
    expiring = [u.to_dict() for u in units
                if u.status in ('available', 'reserved', 'under_testing')
                and u.expiry_date and today <= u.expiry_date
                <= today + _td(days=7)]
    counts = {}
    for unit in units:
        if unit.status == 'available' and not unit.is_expired(today):
            key = f'{unit.blood_type}|{unit.component}'
            counts[key] = counts.get(key, 0) + 1
    low = [{'blood_type': k.split('|')[0], 'component': k.split('|')[1],
            'available': v} for k, v in counts.items() if v < 2]
    return {'expiring_soon': expiring, 'low_stock': low,
            'available_counts': counts}


@provider_foundation_bp.route('/blood/units', methods=['GET', 'POST'])
@token_required
def blood_units(current_user):
    role, denial = _require_blood_bank(current_user)
    if denial:
        return denial
    if request.method == 'GET':
        rows = BloodUnit.query.filter_by(owner_user_id=current_user.id) \
            .order_by(BloodUnit.expiry_date).limit(500).all()
        status_filter = request.args.get('status')
        payload = [r.to_dict() for r in rows]
        if status_filter:
            payload = [u for u in payload if u['status'] == status_filter]
        return jsonify({'units': payload,
                        'alerts': _blood_alerts(current_user.id)})
    from src.models.provider_foundation import BLOOD_COMPONENTS, BLOOD_TYPES
    data = request.get_json(silent=True) or {}
    bag = str(data.get('bag_number') or '').strip()[:80]
    blood_type = str(data.get('blood_type') or '').strip()
    component = str(data.get('component') or 'whole_blood').strip()
    if not bag:
        return jsonify({'message': 'رقم الكيس مطلوب'}), 400
    if blood_type not in BLOOD_TYPES:
        return jsonify({'message': 'فصيلة دم غير صالحة'}), 400
    if component not in BLOOD_COMPONENTS:
        return jsonify({'message': 'مكون دم غير صالح'}), 400
    try:
        expiry = date.fromisoformat(str(data.get('expiry_date') or ''))
    except ValueError:
        return jsonify({'message': 'تاريخ انتهاء الصلاحية مطلوب وصالح'}), 400
    donation = None
    if data.get('donation_date'):
        try:
            donation = date.fromisoformat(str(data['donation_date']))
        except ValueError:
            return jsonify({'message': 'تاريخ التبرع غير صالح'}), 400
        if donation > expiry:
            return jsonify({'message': 'تاريخ التبرع بعد تاريخ الانتهاء'}), 400
    if BloodUnit.query.filter_by(owner_user_id=current_user.id,
                                 bag_number=bag).first():
        return jsonify({'message': 'رقم الكيس مسجل بالفعل في مخزونك'}), 409
    status = str(data.get('status') or 'under_testing').strip()
    if status not in ('available', 'under_testing', 'rejected'):
        return jsonify({'message': 'حالة وحدة غير صالحة عند الإضافة'}), 400
    if status == 'available' and expiry < date.today():
        return jsonify({'message': 'لا يمكن إتاحة وحدة منتهية الصلاحية'}), 400
    unit = BloodUnit(
        owner_user_id=current_user.id, bag_number=bag,
        blood_type=blood_type, component=component,
        donation_date=donation, expiry_date=expiry,
        storage_location=str(data.get('storage_location') or '').strip()[:200],
        status=status)
    db.session.add(unit)
    db.session.flush()
    _audit(current_user.id, 'blood_bank', current_user, 'blood_unit_created',
           'blood_unit', unit.id, f'bag={bag} {blood_type} {component}')
    db.session.commit()
    return jsonify({'message': 'تمت إضافة الوحدة', 'unit': unit.to_dict()}), 201


@provider_foundation_bp.route('/blood/units/<int:unit_id>', methods=['PUT'])
@token_required
def blood_unit_update(current_user, unit_id):
    role, denial = _require_blood_bank(current_user)
    if denial:
        return denial
    unit = BloodUnit.query.filter_by(
        id=unit_id, owner_user_id=current_user.id).first()
    if not unit:
        return jsonify({'message': 'الوحدة غير موجودة في مخزونك'}), 404
    data = request.get_json(silent=True) or {}
    action = str(data.get('action') or '').strip()
    if action == 'screen':
        result = str(data.get('screening_result') or '').strip()
        if result not in ('passed', 'failed'):
            return jsonify({'message': 'نتيجة فحص غير صالحة'}), 400
        unit.screening_result = result
        unit.screened_at = datetime.utcnow()
        unit.screened_by_user_id = current_user.id
        if result == 'failed':
            unit.status = 'rejected'
            unit.reserved_request_id = None
        elif unit.status == 'under_testing':
            unit.status = 'available' if not unit.is_expired() else 'expired'
    elif action == 'reject':
        if unit.status == 'dispensed':
            return jsonify({'message': 'وحدة مصروفة لا يمكن رفضها'}), 400
        unit.status = 'rejected'
        unit.reserved_request_id = None
    elif action == 'release':
        if unit.status != 'reserved':
            return jsonify({'message': 'الوحدة ليست محجوزة'}), 400
        unit.status = 'available' if not unit.is_expired() else 'expired'
        unit.reserved_request_id = None
    elif action == 'dispense':
        # منع صرف منتهية أو محجوزة لطلب آخر أو بلا توافق مسجل
        request_id = data.get('blood_request_id')
        if unit.is_expired():
            unit.status = 'expired'
            db.session.commit()
            return jsonify({'message': 'لا يمكن صرف وحدة منتهية الصلاحية'}), 400
        if unit.status == 'reserved' and \
                unit.reserved_request_id != request_id:
            return jsonify({'message': 'الوحدة محجوزة لطلب آخر'}), 409
        if unit.status not in ('available', 'reserved'):
            return jsonify({'message': 'حالة الوحدة لا تسمح بالصرف'}), 400
        if not request_id:
            return jsonify({'message': 'الصرف مرتبط بطلب دم محدد'}), 400
        check = BloodCompatibilityCheck.query.filter_by(
            owner_user_id=current_user.id, blood_request_id=request_id,
            blood_unit_id=unit.id, result='compatible').first()
        if not check:
            return jsonify({'message': (
                'لا صرف بلا فحص توافق متوافق مسجل لهذا الطلب — '
                'تشابه الفصيلة وحده لا يكفي')}), 400
        unit.status = 'dispensed'
        unit.reserved_request_id = request_id
    else:
        return jsonify({'message': 'إجراء غير صالح'}), 400
    _audit(current_user.id, 'blood_bank', current_user,
           f'blood_unit_{action}', 'blood_unit', unit.id,
           f'bag={unit.bag_number} status={unit.status}')
    db.session.commit()
    return jsonify({'message': 'تم تحديث الوحدة', 'unit': unit.to_dict()})


@provider_foundation_bp.route('/blood/requests', methods=['GET'])
@token_required
def blood_bank_requests(current_user):
    role, denial = _require_blood_bank(current_user)
    if denial:
        return denial
    rows = BloodRequest.query.filter_by(document_status='forwarded') \
        .order_by(BloodRequest.created_at.desc()).limit(200).all()
    payload = []
    for row in rows:
        checks = BloodCompatibilityCheck.query.filter_by(
            owner_user_id=current_user.id, blood_request_id=row.id) \
            .order_by(BloodCompatibilityCheck.performed_at.desc()).all()
        payload.append({
            'id': row.id, 'blood_type': row.blood_type,
            'component_type': row.component_type,
            'units_needed': row.units_needed,
            'urgency_level': row.urgency_level,
            'hospital_name': row.hospital_name,
            'city': row.city, 'status': row.status,
            'needed_by_date': row.needed_by_date.isoformat()
            if row.needed_by_date else None,
            'document_status': row.document_status,
            'compatibility_checks': [c.to_dict() for c in checks],
            'created_at': row.created_at.isoformat()
            if row.created_at else None,
        })
    return jsonify({'requests': payload,
                    'alerts': _blood_alerts(current_user.id)})


@provider_foundation_bp.route(
    '/blood/requests/<int:request_id>/compatibility', methods=['POST'])
@token_required
def blood_compatibility(current_user, request_id):
    role, denial = _require_blood_bank(current_user)
    if denial:
        return denial
    blood_request = BloodRequest.query.filter_by(
        id=request_id, document_status='forwarded').first()
    if not blood_request:
        return jsonify({'message': 'طلب الدم غير موجود أو غير مُرسَل للمراكز'}), 404
    data = request.get_json(silent=True) or {}
    unit = BloodUnit.query.filter_by(
        id=data.get('blood_unit_id'), owner_user_id=current_user.id).first()
    if not unit:
        return jsonify({'message': 'الوحدة غير موجودة في مخزونك'}), 404
    result = str(data.get('result') or '').strip()
    if result not in ('compatible', 'incompatible'):
        return jsonify({'message': 'نتيجة توافق غير صالحة'}), 400
    protocol = str(data.get('protocol') or '').strip()[:1000]
    if not protocol:
        return jsonify({'message': (
            'اذكر بروتوكول الفحص المعتمد — لا يُقبل تشابه الفصيلة فقط')}), 400
    if unit.is_expired():
        return jsonify({'message': 'لا فحص توافق لوحدة منتهية الصلاحية'}), 400
    check = BloodCompatibilityCheck(
        owner_user_id=current_user.id, blood_request_id=request_id,
        blood_unit_id=unit.id, result=result, protocol=protocol,
        performed_by_user_id=current_user.id,
        performed_by_name=current_user.username or current_user.email)
    db.session.add(check)
    db.session.flush()
    _audit(current_user.id, 'blood_bank', current_user,
           'blood_compatibility_check', 'blood_request', request_id,
           f'unit={unit.bag_number} result={result}')
    db.session.commit()
    return jsonify({'message': 'تم تسجيل فحص التوافق',
                    'check': check.to_dict()}), 201


@provider_foundation_bp.route(
    '/blood/requests/<int:request_id>/decision', methods=['POST'])
@token_required
def blood_request_decision(current_user, request_id):
    """قبول (بحجز وحدة متوافقة) أو رفض بسبب — بعد تحقق ومراجعة وتوافق."""
    role, denial = _require_blood_bank(current_user)
    if denial:
        return denial
    blood_request = BloodRequest.query.filter_by(
        id=request_id, document_status='forwarded').first()
    if not blood_request:
        return jsonify({'message': 'طلب الدم غير موجود أو غير مُرسَل للمراكز'}), 404
    data = request.get_json(silent=True) or {}
    action = str(data.get('action') or '').strip()
    note = str(data.get('note') or '').strip()[:1000]
    if action == 'reject':
        if not note:
            return jsonify({'message': 'سبب الرفض مطلوب'}), 400
        _audit(current_user.id, 'blood_bank', current_user,
               'blood_request_rejected', 'blood_request', request_id, note)
        record_request_event('blood_request', request_id, 'cancelled',
                             changed_by=current_user,
                             provider_user_id=current_user.id,
                             provider_role='blood_bank', note=note)
        db.session.commit()
        return jsonify({'message': 'تم تسجيل رفض الطلب من مركزك'})
    if action != 'accept':
        return jsonify({'message': 'إجراء غير صالح'}), 400
    unit = BloodUnit.query.filter_by(
        id=data.get('blood_unit_id'), owner_user_id=current_user.id).first()
    if not unit:
        return jsonify({'message': 'اختر وحدة من مخزونك للقبول'}), 400
    if unit.is_expired():
        return jsonify({'message': 'لا قبول بوحدة منتهية الصلاحية'}), 400
    if unit.status != 'available':
        return jsonify({'message': 'الوحدة غير متاحة (محجوزة/تحت الفحص/مصروفة)'}), 409
    check = BloodCompatibilityCheck.query.filter_by(
        owner_user_id=current_user.id, blood_request_id=request_id,
        blood_unit_id=unit.id, result='compatible').first()
    if not check:
        return jsonify({'message': (
            'لا قبول بلا فحص توافق متوافق مسجل لهذه الوحدة والطلب')}), 400
    unit.status = 'reserved'
    unit.reserved_request_id = request_id
    _audit(current_user.id, 'blood_bank', current_user,
           'blood_request_accepted', 'blood_request', request_id,
           f'unit={unit.bag_number}')
    record_request_event('blood_request', request_id, 'active',
                         changed_by=current_user,
                         provider_user_id=current_user.id,
                         provider_role='blood_bank',
                         note=f'قبول وحجز وحدة {unit.bag_number}')
    db.session.commit()
    return jsonify({'message': 'تم قبول الطلب وحجز الوحدة',
                    'unit': unit.to_dict()})


@provider_foundation_bp.route('/blood/donation-offers', methods=['POST'])
@token_required
def create_donation_offer(current_user):
    """متبرع يسجل طلب تبرعه لبنك محدد، بموافقة اتصال اختيارية."""
    from src.models.provider_foundation import BLOOD_TYPES
    data = request.get_json(silent=True) or {}
    blood_type = str(data.get('blood_type') or '').strip()
    if blood_type not in BLOOD_TYPES:
        return jsonify({'message': 'فصيلة دم غير صالحة'}), 400
    try:
        bank_user_id = int(data.get('blood_bank_user_id'))
    except (TypeError, ValueError):
        return jsonify({'message': 'اختر بنك الدم أولًا'}), 400
    reg = ProviderRegistration.query.filter_by(
        user_id=bank_user_id, provider_type='blood_bank',
        status='approved').first()
    if not reg:
        return jsonify({'message': 'بنك الدم غير معتمد على المنصة'}), 404
    available = None
    if data.get('available_date'):
        try:
            available = date.fromisoformat(str(data['available_date']))
        except ValueError:
            return jsonify({'message': 'تاريخ إتاحة غير صالح'}), 400
    coords = parse_coords(data.get('latitude'), data.get('longitude'))
    offer = BloodDonationOffer(
        blood_bank_user_id=bank_user_id, donor_user_id=current_user.id,
        blood_type=blood_type,
        city=str(data.get('city') or '').strip()[:100],
        latitude=coords[0] if coords else None,
        longitude=coords[1] if coords else None,
        available_date=available,
        contact_phone=str(data.get('contact_phone') or '').strip()[:30],
        consent_contact=bool(data.get('consent_contact')),
        note=str(data.get('note') or '').strip()[:500], status='new')
    db.session.add(offer)
    db.session.flush()
    _notify(bank_user_id, 'طلب تبرع جديد',
            f'متبرع فصيلة {blood_type} سجّل طلب تبرعه',
            'blood_donation_offer', offer.id)
    db.session.commit()
    return jsonify({'message': 'تم تسجيل طلب تبرعك',
                    'offer': offer.to_dict()}), 201


@provider_foundation_bp.route('/blood/donation-offers', methods=['GET'])
@token_required
def list_donation_offers(current_user):
    """صندوق طلبات المتبرعين — الأقرب أولًا، واتصال بموافقة فقط."""
    role, denial = _require_blood_bank(current_user)
    if denial:
        return denial
    import math
    profile = _merged_profile(current_user.id, 'blood_bank')
    bank_lat, bank_lng = profile.get('latitude'), profile.get('longitude')
    rows = BloodDonationOffer.query.filter_by(
        blood_bank_user_id=current_user.id) \
        .order_by(BloodDonationOffer.created_at.desc()).limit(300).all()
    payload = []
    for row in rows:
        distance = None
        if bank_lat is not None and row.latitude is not None:
            lat1, lng1, lat2, lng2 = map(math.radians, (
                bank_lat, bank_lng, row.latitude, row.longitude))
            hav = (math.sin((lat2 - lat1) / 2) ** 2
                   + math.cos(lat1) * math.cos(lat2)
                   * math.sin((lng2 - lng1) / 2) ** 2)
            distance = round(6371 * 2 * math.asin(math.sqrt(hav)), 1)
        include_contact = bool(row.consent_contact or row.linked_request_id)
        payload.append(row.to_dict(
            donor_name=_user_display(row.donor_user_id),
            include_contact=include_contact, distance_km=distance))
    payload.sort(key=lambda o: (
        o['distance_km'] is None, o['distance_km'] or 0))
    return jsonify({'offers': payload})


@provider_foundation_bp.route(
    '/blood/donation-offers/<int:offer_id>/transition', methods=['POST'])
@token_required
def donation_offer_transition(current_user, offer_id):
    role, denial = _require_blood_bank(current_user)
    if denial:
        return denial
    offer = BloodDonationOffer.query.filter_by(
        id=offer_id, blood_bank_user_id=current_user.id).first()
    if not offer:
        return jsonify({'message': 'طلب التبرع غير موجود'}), 404
    data = request.get_json(silent=True) or {}
    action = str(data.get('action') or '').strip()
    if action not in ('contacted', 'scheduled', 'completed', 'declined'):
        return jsonify({'message': 'إجراء غير صالح'}), 400
    if data.get('linked_request_id'):
        offer.linked_request_id = data['linked_request_id']
    offer.status = action
    _audit(current_user.id, 'blood_bank', current_user,
           f'donation_offer_{action}', 'blood_donation_offer', offer.id)
    db.session.commit()
    return jsonify({'message': 'تم تحديث طلب التبرع',
                    'offer': offer.to_dict(
                        donor_name=_user_display(offer.donor_user_id),
                        include_contact=bool(
                            offer.consent_contact
                            or offer.linked_request_id))})
