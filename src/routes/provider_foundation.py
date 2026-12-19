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
from src.models.appointment import Appointment, AppointmentHistory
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
    PROVIDER_FOUNDATION_ROLES, ProviderClosure, ProviderProfile,
    ProviderRequestEvent, ProviderReview, ProviderService,
    ProviderWorkingHours,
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
        'approved': False, 'published': False,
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
                license_number=doc.license_number or '',
                # حالة تحقق بيانات الطبيب كما هي في سجله — للعرض
                # في لوحته فقط، ولا يظهر رقم الترخيص للعامة أبدًا.
                verification={
                    'is_verified': bool(doc.is_verified),
                    'is_active': bool(doc.is_active),
                    'license_present': bool(
                        doc.license_number
                        and not doc.license_number.startswith('ADMIN-ROLE-')),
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
                license_number=nurse.license_number or '',
                approved=bool(nurse.is_active),
                published=bool(nurse.is_active and creds.get('published', True)),
            )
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
    merged['clinics'] = defaults.get('clinics') or []
    merged['license_number'] = defaults.get('license_number') or ''
    # بيانات مهنية افتراضية من سجل الطبيب لا تضيع إن لم تُحفظ بعد
    if defaults.get('professional_details'):
        merged['professional_details'] = {
            **defaults['professional_details'],
            **(merged.get('professional_details') or {})}
    merged.update(user_id=user_id, role=role,
                  role_label=ROLE_LABELS.get(role, role),
                  has_precise_location=bool(
                      merged['latitude'] is not None
                      and merged['longitude'] is not None))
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
    return jsonify({'profile': _merged_profile(current_user.id, role)})


@provider_foundation_bp.route('/profile', methods=['PUT'])
@token_required
def update_profile(current_user):
    role, denial = _require_provider(current_user)
    if denial:
        return denial
    data = request.get_json(silent=True) or {}
    row = ProviderProfile.query.filter_by(
        user_id=current_user.id, role=role).first()
    if not row:
        row = ProviderProfile(user_id=current_user.id, role=role)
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
    _sync_underlying(current_user.id, role, row)
    db.session.commit()
    return jsonify({
        'message': 'تم حفظ الملف المهني',
        'profile': _merged_profile(current_user.id, role)})


@provider_foundation_bp.route('/profile-image', methods=['POST'])
@token_required
def upload_profile_image(current_user):
    role, denial = _require_provider(current_user)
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
        user_id=current_user.id, role=role).first()
    if not row:
        row = ProviderProfile(user_id=current_user.id, role=role)
        db.session.add(row)
    row.image_url = data_url
    db.session.flush()
    _sync_underlying(current_user.id, role, row)
    db.session.commit()
    return jsonify({'success': True, 'image_url': data_url,
                    'profile': _merged_profile(current_user.id, role)})


# ── الخدمات ──────────────────────────────────────────────────────────

def _service_payload(data, row=None):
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
    if 'is_active' in data:
        row.is_active = bool(data['is_active'])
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
        user_id=current_user.id, role=role) \
        .order_by(ProviderService.created_at.desc()).all()
    return jsonify({'services': [r.to_dict() for r in rows]})


@provider_foundation_bp.route('/services', methods=['POST'])
@token_required
def create_service(current_user):
    role, denial = _require_provider(current_user)
    if denial:
        return denial
    data = request.get_json(silent=True) or {}
    error = _category_error(role, data)
    if error:
        return jsonify({'message': error}), 400
    row, error = _service_payload(data)
    if error:
        return jsonify({'message': error}), 400
    row.user_id = current_user.id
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
    row = ProviderService.query.filter_by(
        id=service_id, user_id=current_user.id, role=role).first()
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
    row, error = _service_payload(data, row)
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
        user_id=current_user.id, role=role) \
        .order_by(ProviderClosure.start_date).all()
    return jsonify({
        'working_hours': _hours_dicts(current_user.id, role),
        'closures': [c.to_dict() for c in closures],
    })


@provider_foundation_bp.route('/working-hours', methods=['PUT'])
@token_required
def set_working_hours(current_user):
    role, denial = _require_provider(current_user)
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
        user_id=current_user.id, role=role).delete()
    for day, start, end, is_open in parsed:
        db.session.add(ProviderWorkingHours(
            user_id=current_user.id, role=role, day_of_week=day,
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
        'working_hours': _hours_dicts(current_user.id, role)})


@provider_foundation_bp.route('/closures', methods=['GET', 'POST'])
@token_required
def closures(current_user):
    role, denial = _require_provider(current_user)
    if denial:
        return denial
    if request.method == 'GET':
        rows = ProviderClosure.query.filter_by(
            user_id=current_user.id, role=role) \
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
        user_id=current_user.id, role=role, start_date=start, end_date=end,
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
        id=closure_id, user_id=current_user.id, role=role).first()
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
        clinics.append({
            'id': str(item.get('id') or f'clinic-{index + 1}')[:60],
            'name': str(item.get('name') or '').strip()[:200],
            'address': str(item.get('address') or '').strip()[:1000],
            'city': str(item.get('city') or '').strip()[:100],
            'phones': [str(p).strip()[:30] for p in phones
                       if str(p).strip()][:5],
            'latitude': item.get('latitude'),
            'longitude': item.get('longitude'),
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
    if not profile['approved'] or not profile['published']:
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
        'longitude', 'has_precise_location', 'phones', 'service_areas',
        'contact_methods', 'professional_details')}
    if role == 'doctor':
        verification = profile.get('verification') or {}
        public['is_verified'] = bool(verification.get('is_verified'))
        public['clinics'] = [
            c for c in (profile.get('clinics') or []) if c.get('is_active')]
    return jsonify({
        'profile': public,
        'services': [s.to_dict() for s in services],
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
    'blood_request': 'طلب دم',
}
DETAIL_PATHS = {
    'appointment': '/appointments', 'consultation': '/consultations',
    'nursing_request': '/nursing', 'lab_request': '/lab-requests',
    'radiology_request': '/radiology', 'pharmacy_order': '/medication-orders',
    'blood_request': '/blood-bank',
}


def _patient_name(patient_id):
    patient = Patient.query.get(patient_id) if patient_id else None
    if not patient:
        return ''
    return f'{patient.first_name} {patient.last_name}'.strip()


def _user_display(user_id):
    patient = Patient.query.filter_by(user_id=user_id).first()
    if patient:
        return f'{patient.first_name} {patient.last_name}'.strip()
    user = User.query.get(user_id) if user_id else None
    return (user.username or user.email) if user else ''


def _center_names(user_id, role):
    query = ProviderRegistration.query.filter_by(
        user_id=user_id, status='approved')
    if role in ('lab', 'radiology_center', 'hospital', 'pharmacy', 'blood_bank'):
        query = query.filter_by(provider_type=role)
    return [r.legal_name.strip() for r in query.all()
            if r.legal_name and r.legal_name.strip()]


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
        if raw_status in ('PENDING', 'UNDER_REVIEW') and not mine:
            if getattr(item, 'requested_nurse_id', None) == current_user.id:
                return ['under_review', 'accepted', 'rejected']
            return ['under_review', 'accepted']
        if mine and raw_status in ('UNDER_REVIEW', 'ACCEPTED', 'SCHEDULED', 'IN_PROGRESS'):
            return ['accepted', 'completed', 'rejected', 'cancelled'] \
                if raw_status == 'UNDER_REVIEW' else ['completed', 'cancelled']
    elif entity_type in ('lab_request', 'radiology_request'):
        if role in ('lab', 'radiology_center') and unified == 'new':
            return ['accepted', 'rejected']
    elif entity_type == 'pharmacy_order':
        if unified == 'new':
            options = ['accepted', 'rejected', 'cancelled']
            if item.fulfillment_method != 'delivery':
                options.append('completed')
            return options
        if unified == 'accepted':
            options = ['cancelled']
            if item.fulfillment_method != 'delivery':
                options.append('completed')
            return options
    return []


def _inbox_item(entity_type, item, current_user, role, title, subtitle,
                patient_name, scheduled_at=None):
    return {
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
        'detail_path': DETAIL_PATHS[entity_type],
        'allowed_transitions': _allowed_transitions(
            entity_type, item.status, item, current_user, role),
    }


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
            # خصوصية: قبل القبول (طلب عام غير مسند) الاسم الأول فقط
            # وبلا عنوان تفصيلي؛ التفاصيل بعد الإسناد/التوجيه لي.
            patient_name = _user_display(row.patient_id)
            if not mine and not targeted:
                patient_name = patient_name.split(' ')[0] if patient_name else ''
            items.append(_inbox_item(
                'nursing_request', row, current_user, role,
                row.service_type,
                row.address if (mine or targeted) else '',
                patient_name, row.scheduled_at))
    elif role in ('lab', 'hospital'):
        names = _center_names(current_user.id, role)
        if names:
            rows = LabRequest.query.filter(or_(*[
                LabRequest.lab_center_name.ilike(f'%{n}%') for n in names
            ])).order_by(LabRequest.created_at.desc()).limit(200).all()
            for row in rows:
                if _center_matches(row.lab_center_name, names):
                    items.append(_inbox_item(
                        'lab_request', row, current_user, role,
                        row.test_name, row.lab_center_name or '',
                        _patient_name(row.patient_id), row.scheduled_datetime))
    if role in ('radiology_center', 'hospital'):
        names = _center_names(current_user.id, role)
        if names:
            rows = RadiologyRequest.query.filter(or_(*[
                RadiologyRequest.radiology_center_name.ilike(f'%{n}%')
                for n in names
            ])).order_by(RadiologyRequest.created_at.desc()).limit(200).all()
            for row in rows:
                if _center_matches(row.radiology_center_name, names):
                    items.append(_inbox_item(
                        'radiology_request', row, current_user, role,
                        f'{row.scan_type} — {row.body_part}',
                        row.radiology_center_name or '',
                        _patient_name(row.patient_id), row.scheduled_datetime))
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
    counts = {status: 0 for status in
              ('new', 'under_review', 'accepted', 'rejected',
               'completed', 'cancelled')}
    for item in items:
        counts[item['unified_status']] = counts.get(item['unified_status'], 0) + 1
    status_filter = request.args.get('status')
    if status_filter:
        items = [i for i in items if i['unified_status'] == status_filter]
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
    'lab_request': {'accepted': 'approved', 'rejected': 'rejected'},
    'radiology_request': {'accepted': 'approved', 'rejected': 'rejected'},
    'pharmacy_order': {'accepted': 'confirmed', 'rejected': 'cancelled',
                       'completed': 'dispensed', 'cancelled': 'cancelled'},
    'blood_request': {},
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
    if target not in summary['allowed_transitions']:
        return jsonify({
            'message': 'هذا الانتقال غير متاح لحالة الطلب الحالية — '
                       'أكمل الإجراء من صفحة الطلب الأصلية إن لزم'}), 400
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
        if target == 'accepted':
            item.approved_by_user_id = current_user.id
            item.approved_at = datetime.utcnow()
            if note:
                item.approval_notes = note
        elif target == 'rejected':
            item.rejection_reason = note
    elif entity_type == 'pharmacy_order':
        if target == 'completed':
            item.dispensed_at = datetime.utcnow()
        if target in ('rejected', 'cancelled'):
            item.cancelled_reason = note

    item.status = raw_target
    if hasattr(item, 'updated_at'):
        item.updated_at = datetime.utcnow()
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
    labels = {'accepted': 'تم قبول طلبك', 'rejected': 'تم رفض طلبك',
              'completed': 'اكتمل طلبك', 'cancelled': 'تم إلغاء طلبك',
              'under_review': 'طلبك قيد المراجعة'}
    if patient_user_id and patient_user_id != current_user.id:
        _notify(patient_user_id, labels.get(target, 'تحديث على طلبك'),
                note or f'{ENTITY_LABELS[entity_type]} رقم #{item.id}',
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
    for row in history:
        if not row.get('changed_by_name') and row.get('changed_by_user_id'):
            row['changed_by_name'] = _user_display(row['changed_by_user_id'])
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


def _public_reviews(user_id, role):
    rows = ProviderReview.query.filter_by(
        provider_user_id=user_id, provider_role=role, status='visible') \
        .order_by(ProviderReview.created_at.desc()).limit(50).all()
    return [_review_dict(r) for r in rows]


def _rating_summary(user_id, role):
    rows = ProviderReview.query.filter_by(
        provider_user_id=user_id, provider_role=role,
        status='visible').all()
    if not rows:
        return {'average': None, 'count': 0}
    return {
        'average': round(sum(r.rating for r in rows) / len(rows), 1),
        'count': len(rows),
    }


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
    db.session.commit()
    return jsonify({
        'message': 'تم الإبلاغ — اختفى التقييم من العرض العام '
                   'حتى تراجعه الإدارة',
        'review': _review_dict(review, public=False)})


def _require_admin(current_user):
    real_role = current_user.user_type
    if real_role not in ('admin', 'super_admin'):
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
    db.session.commit()
    return jsonify({'message': 'تم تحديث حالة التقييم',
                    'review': _review_dict(review, public=False)})
