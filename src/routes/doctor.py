"""
مسارات API للأطباء
يشمل: قائمة الأطباء، البحث، الملف الشخصي، الأوقات المتاحة، إدارة الملف
"""
import os
import uuid
from flask import Blueprint, request, jsonify, send_from_directory, g
from datetime import datetime, date, timedelta, time
from werkzeug.utils import secure_filename
from sqlalchemy import or_, and_, cast, Date
from src.models.user import db, User
from src.models.doctor import Doctor, DoctorAvailability
from src.models.appointment import Appointment, AppointmentRating
from src.models.patient import Patient, MedicalRecord, Allergy
from src.models.medication import Medication
from src.models.medical_record import LabTest, Radiology, Disease, Surgery, Vaccination
from src.models.lab_radiology import LabRequest, RadiologyRequest
from src.routes.auth import token_required

doctor_bp = Blueprint('doctor', __name__, url_prefix='/api/doctors')
PROFILE_UPLOAD_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', 'static', 'uploads', 'doctor_profiles'))
ALLOWED_PROFILE_EXTENSIONS = {'jpg', 'jpeg', 'png', 'webp'}

from src.services.specialty_canonical import (
    canonical_specialties, canonical_specialty, specialty_groups)
from src.services.doctor_visibility import (
    CONTACT_CLINIC_MESSAGE, is_bookable_doctor, is_demo_doctor as _is_demo_doctor,
    is_public_doctor, public_doctors_query)

DAYS_AR = {0: 'الاثنين', 1: 'الثلاثاء', 2: 'الأربعاء',
           3: 'الخميس', 4: 'الجمعة', 5: 'السبت', 6: 'الأحد'}


# ────────────────────────────────────────────
# قائمة الأطباء / البحث
# ────────────────────────────────────────────

@doctor_bp.route('', methods=['GET'])
def list_doctors():
    """
    البحث عن أطباء.
    ?search=اسم  ?specialization=تخصص  ?city=مدينة
    ?telemedicine=1  ?verified=1  ?page=1  ?per_page=20
    """
    search         = request.args.get('search', '').strip()
    specialization = request.args.get('specialization', '').strip()
    city           = request.args.get('city', '').strip()
    telemedicine   = request.args.get('telemedicine') == '1'
    verified_only  = request.args.get('verified') == '1'
    page           = request.args.get('page', 1, type=int)
    per_page       = min(request.args.get('per_page', 20, type=int), 50)

    # العامة فقط: معتمد من الإدارة أو طبيب دليل مزروع للعرض.
    # المسجّل ذاتيًا قبل الاعتماد وغير المنشور والتجريبي مخفيون.
    query = public_doctors_query()

    if search:
        query = query.filter(or_(
            Doctor.first_name.ilike(f'%{search}%'),
            Doctor.last_name.ilike(f'%{search}%'),
            Doctor.specialization.ilike(f'%{search}%'),
            Doctor.clinic_name.ilike(f'%{search}%'),
        ))
    # الفلترة بالاسم الموحد القصير (قلب/باطنة...) تشمل كل صيغ
    # الاسم المسجل الطويلة، وطلب صيغة طويلة قديمة يعمل أيضًا.
    wanted_specialty = canonical_specialty(specialization) if specialization else ''
    if city:
        query = query.filter(or_(
            Doctor.clinic_address.ilike(f'%{city}%'),
            Doctor.hospital_affiliation.ilike(f'%{city}%'),
        ))
    if telemedicine:
        query = query.filter_by(available_for_telemedicine=True)
    if verified_only:
        query = query.filter_by(is_verified=True)

    ordered = [d for d in query.order_by(
        Doctor.rating.desc(), Doctor.is_verified.desc()).all()
        if is_public_doctor(d)]
    if wanted_specialty:
        ordered = [d for d in ordered
                   if canonical_specialty(d.specialization) == wanted_specialty]
    total = len(ordered)
    doctors = ordered[(page - 1) * per_page: page * per_page]

    return jsonify({
        'doctors':  [_doctor_summary(d) for d in doctors],
        'total':    total,
        'page':     page,
        'per_page': per_page,
        'pages':    (total + per_page - 1) // per_page,
    }), 200


@doctor_bp.route('/filters', methods=['GET'])
def doctor_filters():
    """فلاتر فعلية فقط: تخصصات موحدة قصيرة بلا تكرار لصيغ الاسم
    المسجل الطويلة، ومناطق الأطباء الظاهرين للعامة — لا تخصص ثابت
    بلا طبيب. specialty_groups يوثق الصيغ الأصلية لكل اسم موحد."""
    doctors = [d for d in public_doctors_query().all()
               if is_public_doctor(d)]
    raw_specialties = [(d.specialization or '').strip() for d in doctors]
    specialties = canonical_specialties(raw_specialties)
    from src.services.assistant_booking import _AREA_WORDS
    haystacks = [' '.join(filter(None, [
        d.clinic_address, d.hospital_affiliation, d.clinic_name]))
        for d in doctors]
    areas = [area for area in _AREA_WORDS
             if any(area in text for text in haystacks)]
    # إزالة الأعم عند وجود الأخص (التجمع داخل التجمع الخامس مثلًا)
    areas = [a for a in areas
             if not any(a != other and a in other for other in areas)]
    return jsonify({
        'specialties': specialties,
        'specialty_groups': specialty_groups(raw_specialties),
        'areas': areas,
        'telemedicine_count': sum(
            1 for d in doctors if d.available_for_telemedicine),
        'total': len(doctors),
    }), 200


def _doctor_summary(doctor):
    """ملخص بيانات الطبيب لقوائم البحث"""
    d = doctor.to_public_dict()
    # حساب عدد المواعيد المكتملة
    d['appointments_count'] = Appointment.query.filter_by(
        doctor_id=doctor.id, status='completed'
    ).count()
    d['availability_days'] = _get_availability_days(doctor.id)
    d['bookable'] = is_bookable_doctor(doctor)
    return d


def _get_availability_days(doctor_id):
    """أيام العمل المتاحة"""
    avail = DoctorAvailability.query.filter_by(doctor_id=doctor_id, is_available=True).all()
    return [{'day': DAYS_AR.get(a.day_of_week, ''), 'day_num': a.day_of_week,
             'start': a.start_time.strftime('%H:%M') if a.start_time else None,
             'end':   a.end_time.strftime('%H:%M')   if a.end_time   else None}
            for a in avail]


# ────────────────────────────────────────────
# ملف طبيب مفصل
# ────────────────────────────────────────────

@doctor_bp.route('/<int:doctor_id>', methods=['GET'])
def get_doctor(doctor_id):
    """الملف الشخصي الكامل للطبيب"""
    doctor = Doctor.query.get_or_404(doctor_id)
    if not is_public_doctor(doctor):
        return jsonify({'error': 'الطبيب غير متاح'}), 404

    data = doctor.to_public_dict()
    data['bookable'] = is_bookable_doctor(doctor)
    data['availability']  = _get_availability_days(doctor_id)
    data['appointments_count'] = Appointment.query.filter_by(
        doctor_id=doctor_id, status='completed'
    ).count()
    # تقييمات موحّدة (برد الطبيب) + قديمة، بخصوصية الاسم الأول وحرف
    from src.routes.provider_foundation import (
        _public_reviews, _rating_summary)
    summary = _rating_summary(doctor.user_id, 'doctor')
    data['rating'] = summary['average'] or 0.0
    data['total_reviews'] = summary['count']
    data['reviews'] = [{
        'id': r['id'], 'rating': r['rating'], 'review': r['comment'],
        'comment': r['comment'],
        'reply': r['reply'], 'service_name': r['service_name'],
        'patient_name': r['reviewer_name'],
        'created_at': r['created_at'],
    } for r in _public_reviews(doctor.user_id, 'doctor')[:10]]

    return jsonify({'doctor': data}), 200


def _format_rating(rating):
    from src.models.patient import Patient
    from src.models.user import User
    patient = Patient.query.get(
        Appointment.query.get(rating.appointment_id).patient_id
    ) if rating.appointment_id else None
    return {
        'id':         rating.id,
        'rating':     rating.rating,
        'review':     rating.review,
        'created_at': rating.created_at.isoformat() if rating.created_at else None,
        'patient_name': f"{patient.first_name} {patient.last_name[0]}." if patient else 'مريض',
    }


# ────────────────────────────────────────────
# الأوقات المتاحة للحجز
# ────────────────────────────────────────────

@doctor_bp.route('/<int:doctor_id>/available-slots', methods=['GET'])
def get_available_slots(doctor_id):
    """
    الأوقات الشاغرة للحجز خلال الأيام القادمة.
    ?days=7  (عدد الأيام للأمام، افتراضياً 7)
    """
    doctor = Doctor.query.get_or_404(doctor_id)
    if not is_bookable_doctor(doctor):
        # غير معتمد/غير منشور/بلا جدول توفر أو رسوم مفعّلة:
        # لا مواعيد حجز — تواصل مع العيادة.
        return jsonify({'slots': [], 'total': 0, 'doctor_id': doctor_id,
                        'bookable': False,
                        'message': CONTACT_CLINIC_MESSAGE}), 200

    days_ahead = min(request.args.get('days', 7, type=int), 30)
    duration   = doctor.consultation_duration or 30  # دقيقة

    # جدول التوفر المتكرر
    availability = DoctorAvailability.query.filter_by(
        doctor_id=doctor_id, is_available=True
    ).all()
    avail_by_day = {a.day_of_week: a for a in availability}

    # المواعيد المحجوزة خلال الفترة
    start_dt = datetime.utcnow()
    end_dt   = start_dt + timedelta(days=days_ahead)
    booked   = Appointment.query.filter(
        Appointment.doctor_id == doctor_id,
        Appointment.appointment_date >= start_dt,
        Appointment.appointment_date < end_dt,
        Appointment.status.in_(['scheduled', 'confirmed']),
    ).all()
    booked_times = {a.appointment_date.replace(second=0, microsecond=0) for a in booked}

    # فترات إغلاق/إجازة الطبيب (الأساس المشترك) تخرج من المواعيد المتاحة.
    from src.models.provider_foundation import (
        ProviderClosure, ensure_provider_foundation_tables)
    ensure_provider_foundation_tables()
    closures = ProviderClosure.query.filter_by(
        user_id=doctor.user_id, role='doctor').all()

    slots = []
    for day_offset in range(days_ahead):
        day_date = (start_dt + timedelta(days=day_offset)).date()
        weekday  = day_date.weekday()  # 0=Monday … 6=Sunday

        if any(c.start_date <= day_date <= c.end_date for c in closures):
            continue
        if weekday not in avail_by_day:
            continue

        avail = avail_by_day[weekday]
        slot_time = datetime.combine(day_date, avail.start_time)
        end_time  = datetime.combine(day_date, avail.end_time)

        while slot_time + timedelta(minutes=duration) <= end_time:
            # تجاوز الأوقات الماضية
            if slot_time > start_dt:
                is_booked = slot_time.replace(second=0, microsecond=0) in booked_times
                slots.append({
                    'datetime':  slot_time.isoformat(),
                    'date':      day_date.isoformat(),
                    'time':      slot_time.strftime('%H:%M'),
                    'day':       DAYS_AR.get(weekday, ''),
                    'duration':  duration,
                    # Keep booked slots in the response so the UI can explain
                    # why a time cannot be selected instead of silently
                    # shifting the schedule.
                    'available': not is_booked,
                    'status':    'booked' if is_booked else 'available',
                })
            slot_time += timedelta(minutes=duration)

    return jsonify({
        'slots':    slots,
        'total':    len(slots),
        'doctor_id': doctor_id,
        'duration': duration,
    }), 200


# ────────────────────────────────────────────
# إدارة ملف الطبيب (الطبيب نفسه)
# ────────────────────────────────────────────

@doctor_bp.route('/me', methods=['GET'])
@token_required
def get_my_profile(current_user):
    """الملف الشخصي للطبيب المسجل دخوله"""
    role = getattr(g, 'current_role', None) or current_user.user_type
    if role != 'doctor':
        return jsonify({'error': 'غير مصرح — فقط الأطباء'}), 403

    doctor = Doctor.query.filter_by(user_id=current_user.id).first()
    if not doctor:
        return jsonify({'error': 'لم يتم العثور على ملف الطبيب'}), 404

    data = doctor.to_dict()
    data['availability'] = [a.to_dict() for a in doctor.availability]
    # إحصائيات سريعة
    data['stats'] = {
        'total_appointments': Appointment.query.filter_by(doctor_id=doctor.id).count(),
        'completed':          Appointment.query.filter_by(doctor_id=doctor.id, status='completed').count(),
        'upcoming':           Appointment.query.filter(
            Appointment.doctor_id == doctor.id,
            Appointment.appointment_date >= datetime.utcnow(),
            Appointment.status.in_(['scheduled', 'confirmed']),
        ).count(),
    }
    return jsonify({'doctor': data}), 200


@doctor_bp.route('/me', methods=['PUT'])
@token_required
def update_my_profile(current_user):
    """تحديث الملف الشخصي للطبيب"""
    role = getattr(g, 'current_role', None) or current_user.user_type
    if role != 'doctor':
        return jsonify({'error': 'غير مصرح'}), 403

    doctor = Doctor.query.filter_by(user_id=current_user.id).first()
    if not doctor:
        return jsonify({'error': 'لم يتم العثور على ملف الطبيب'}), 404

    data = request.get_json() or {}
    updatable = [
        'first_name', 'last_name', 'phone',
        'specialization', 'sub_specialization', 'years_of_experience',
        'clinic_name', 'clinic_address', 'clinic_locations', 'profile_image_url', 'hospital_affiliation',
        'consultation_fee', 'consultation_duration', 'available_for_telemedicine',
    ]
    for field in updatable:
        if field in data:
            if field == 'clinic_locations' and not isinstance(data[field], list):
                return jsonify({'error': 'clinic_locations يجب أن تكون قائمة عيادات'}), 400
            setattr(doctor, field, data[field])

    db.session.commit()
    return jsonify({'success': True, 'doctor': doctor.to_dict()}), 200


@doctor_bp.route('/me/profile-image', methods=['POST'])
@token_required
def upload_my_profile_image(current_user):
    role = getattr(g, 'current_role', None) or current_user.user_type
    if role != 'doctor':
        return jsonify({'error': 'غير مصرح'}), 403
    doctor = Doctor.query.filter_by(user_id=current_user.id).first()
    image = request.files.get('image')
    if not doctor or not image or not image.filename:
        return jsonify({'error': 'صورة الطبيب مطلوبة'}), 400
    original = secure_filename(image.filename)
    extension = original.rsplit('.', 1)[-1].lower() if '.' in original else ''
    if extension not in ALLOWED_PROFILE_EXTENSIONS:
        return jsonify({'error': 'الامتدادات المسموحة: jpg, jpeg, png, webp'}), 400
    os.makedirs(PROFILE_UPLOAD_DIR, exist_ok=True)
    raw = image.read()
    if len(raw) > 8 * 1024 * 1024:
        return jsonify({'error': 'الصورة كبيرة جداً — الحد الأقصى 8 ميجابايت'}), 400
    from src.services.image_compress import compress_image_bytes
    out, compressed_ext, _info = compress_image_bytes(raw, kind='profile')
    if _info.get('original_dimensions') is None:
        return jsonify({'error': 'الملف مش صورة صالحة'}), 400
    if compressed_ext:
        extension = compressed_ext
    filename = f'{uuid.uuid4().hex}.{extension}'
    with open(os.path.join(PROFILE_UPLOAD_DIR, filename), 'wb') as fh:
        fh.write(out)
    doctor.profile_image_url = f'/api/doctors/profile-images/{filename}'
    db.session.commit()
    return jsonify({'success': True, 'profile_image_url': doctor.profile_image_url,
                    'compression': {'original_size': _info['original_size'],
                                    'compressed_size': _info['compressed_size'],
                                    'compressed': _info['compressed']}}), 200


@doctor_bp.route('/profile-images/<path:filename>', methods=['GET'])
@token_required
def get_profile_image(current_user, filename):
    return send_from_directory(PROFILE_UPLOAD_DIR, filename)


@doctor_bp.route('/me/availability', methods=['POST'])
@token_required
def set_availability(current_user):
    """
    تحديث أوقات العمل للطبيب.
    يستقبل قائمة: [{ day_of_week, start_time, end_time, is_available }]
    يستبدل جدول العمل الحالي بالكامل.
    """
    role = getattr(g, 'current_role', None) or current_user.user_type
    if role != 'doctor':
        return jsonify({'error': 'غير مصرح'}), 403

    doctor = Doctor.query.filter_by(user_id=current_user.id).first()
    if not doctor:
        return jsonify({'error': 'لم يتم العثور على ملف الطبيب'}), 404

    data = request.get_json() or {}
    slots = data.get('availability', [])
    if not isinstance(slots, list):
        return jsonify({'error': 'يجب إرسال قائمة بأوقات العمل'}), 400

    # احذف القديم وأضف الجديد
    DoctorAvailability.query.filter_by(doctor_id=doctor.id).delete()

    for slot in slots:
        try:
            start = time.fromisoformat(slot['start_time'])
            end   = time.fromisoformat(slot['end_time'])
        except (KeyError, ValueError):
            continue

        db.session.add(DoctorAvailability(
            doctor_id=doctor.id,
            day_of_week=int(slot['day_of_week']),
            start_time=start,
            end_time=end,
            is_available=slot.get('is_available', True),
        ))

    db.session.commit()
    return jsonify({
        'success': True,
        'availability': [a.to_dict() for a in DoctorAvailability.query.filter_by(doctor_id=doctor.id).all()],
    }), 200


# ────────────────────────────────────────────
# إدارة مرضى الطبيب والملف الطبي
# ────────────────────────────────────────────

# مرضى الطبيب (مرحلة 3): المرتبطون به عبر موعد غير ملغي أو
# علاقة علاجية مصرحة (استشارة فيديو مقبولة/مكتملة) فقط — لا بحث
# ولا تصفح لكل مرضى المنصة، وخصوصية صارمة في الحقول المعروضة.
_LINKED_APPT_STATUSES = ('scheduled', 'confirmed', 'completed')
_LINKED_CONSULT_STATUSES = ('accepted', 'completed')


def _linked_patient_ids(doctor):
    from src.models.consultation import Consultation
    appt_ids = {row[0] for row in db.session.query(Appointment.patient_id)
                .filter(Appointment.doctor_id == doctor.id,
                        Appointment.status.in_(_LINKED_APPT_STATUSES))
                .distinct().all()}
    consult_user_ids = {
        row[0] for row in db.session.query(Consultation.patient_id)
        .filter(Consultation.doctor_id == doctor.user_id,
                Consultation.status.in_(_LINKED_CONSULT_STATUSES))
        .distinct().all()}
    if consult_user_ids:
        appt_ids |= {row[0] for row in db.session.query(Patient.id)
                     .filter(Patient.user_id.in_(consult_user_ids)).all()}
    return appt_ids


def _doctor_patient_access(doctor, patient_id):
    if patient_id not in _linked_patient_ids(doctor):
        return None
    return Patient.query.get(patient_id)


def _patient_summary(patient, doctor=None):
    """حقول لازمة لعمل الطبيب فقط — لا رقم قومي ولا عنوان ولا
    تأمين ولا بريد ولا جهة طوارئ."""
    today = date.today()
    age = None
    if patient.date_of_birth:
        age = today.year - patient.date_of_birth.year - (
            (today.month, today.day)
            < (patient.date_of_birth.month, patient.date_of_birth.day))
    data = {
        'id': patient.id,
        'user_id': patient.user_id,
        'first_name': patient.first_name,
        'last_name': patient.last_name,
        'full_name': f'{patient.first_name} {patient.last_name}'.strip(),
        'medical_number': f'Saheaty-P-{patient.id:06d}',
        'phone': patient.phone,
        'gender': patient.gender,
        'age_years': age,
        'blood_type': patient.blood_type,
        'last_exam_date': None,
        'next_appointment_date': None,
        'appointments_with_doctor': 0,
        'relation': [],
    }
    if doctor:
        mine = Appointment.query.filter_by(
            patient_id=patient.id, doctor_id=doctor.id)
        data['appointments_with_doctor'] = mine.filter(
            Appointment.status.in_(_LINKED_APPT_STATUSES)).count()
        last = mine.filter(
            Appointment.status.in_(_LINKED_APPT_STATUSES)).order_by(
            Appointment.appointment_date.desc()).first()
        if last and last.appointment_date:
            data['last_exam_date'] = last.appointment_date.isoformat()
        upcoming = mine.filter(
            Appointment.appointment_date >= datetime.utcnow(),
            Appointment.status.in_(('scheduled', 'confirmed')),
        ).order_by(Appointment.appointment_date).first()
        if upcoming:
            data['next_appointment_date'] = \
                upcoming.appointment_date.isoformat()
        if data['appointments_with_doctor']:
            data['relation'].append('appointment')
        from src.models.consultation import Consultation
        if Consultation.query.filter_by(
                doctor_id=doctor.user_id, patient_id=patient.user_id).filter(
                Consultation.status.in_(_LINKED_CONSULT_STATUSES)).first():
            data['relation'].append('consultation')
    return data


@doctor_bp.route('/me/patients', methods=['GET'])
@token_required
def list_my_patients(current_user):
    """مرضاي المرتبطون بي فقط؛ البحث داخلهم هم لا في كل المرضى."""
    role = getattr(g, 'current_role', None) or current_user.user_type
    if role != 'doctor':
        return jsonify({'error': 'غير مصرح — فقط الأطباء'}), 403
    doctor = Doctor.query.filter_by(user_id=current_user.id).first()
    if not doctor:
        return jsonify({'error': 'لم يتم العثور على ملف الطبيب'}), 404

    linked_ids = _linked_patient_ids(doctor)
    if not linked_ids:
        return jsonify({'patients': [], 'total': 0}), 200
    search = request.args.get('search', '').strip()
    exam_date = request.args.get('exam_date', '').strip()
    query = Patient.query.filter(Patient.id.in_(linked_ids))
    if search:
        medical_number = search.removeprefix('Saheaty-P-').lstrip('0') or '0'
        filters = [
            Patient.first_name.ilike(f'%{search}%'),
            Patient.last_name.ilike(f'%{search}%'),
            Patient.phone.ilike(f'%{search}%'),
        ]
        if medical_number.isdigit():
            filters.append(Patient.id == int(medical_number))
        query = query.filter(or_(*filters))
    if exam_date:
        try:
            parsed_date = date.fromisoformat(exam_date)
        except ValueError:
            return jsonify({'error': 'صيغة تاريخ الفحص يجب أن تكون YYYY-MM-DD'}), 400
        query = query.join(
            Appointment, Appointment.patient_id == Patient.id).filter(
            Appointment.doctor_id == doctor.id,
            cast(Appointment.appointment_date, Date) == parsed_date)

    patients = query.distinct().order_by(
        Patient.first_name, Patient.last_name).limit(100).all()
    return jsonify({
        'patients': [_patient_summary(p, doctor) for p in patients],
        'total': len(patients),
    }), 200


@doctor_bp.route('/me/patients/<int:patient_id>/medical-records', methods=['POST'])
@token_required
def create_patient_medical_record(current_user, patient_id):
    role = getattr(g, 'current_role', None) or current_user.user_type
    if role != 'doctor':
        return jsonify({'error': 'غير مصرح — فقط الأطباء'}), 403
    doctor = Doctor.query.filter_by(user_id=current_user.id).first()
    patient = _doctor_patient_access(doctor, patient_id) if doctor else None
    if not patient:
        return jsonify({'error': 'لا يملك الطبيب صلاحية هذا الملف'}), 403
    data = request.get_json(silent=True) or {}
    if not any(data.get(field) for field in ('diagnosis', 'treatment', 'notes')):
        return jsonify({'error': 'يجب إدخال التشخيص أو العلاج أو الملاحظات'}), 400
    record = MedicalRecord(
        patient_id=patient.id,
        doctor_id=doctor.id,
        visit_date=datetime.utcnow(),
        diagnosis=data.get('diagnosis'),
        symptoms=data.get('symptoms'),
        treatment=data.get('treatment'),
        notes=data.get('notes'),
        vital_signs=data.get('vital_signs'),
        lab_results=data.get('lab_results'),
    )
    db.session.add(record)
    db.session.commit()
    return jsonify({'success': True, 'record': record.to_dict()}), 201


@doctor_bp.route('/me/patients/<int:patient_id>/medical-record', methods=['GET'])
@token_required
def get_my_patient_record(current_user, patient_id):
    role = getattr(g, 'current_role', None) or current_user.user_type
    if role != 'doctor':
        return jsonify({'error': 'غير مصرح — فقط الأطباء'}), 403
    doctor = Doctor.query.filter_by(user_id=current_user.id).first()
    patient = _doctor_patient_access(doctor, patient_id) if doctor else None
    if not patient:
        return jsonify({'error': 'لا يملك الطبيب صلاحية هذا الملف'}), 403

    return jsonify({
        'patient': _patient_summary(patient, doctor),
        'medical_records': [r.to_dict() for r in MedicalRecord.query.filter_by(patient_id=patient.id).order_by(MedicalRecord.visit_date.desc()).limit(50).all()],
        'allergies': [a.to_dict() for a in Allergy.query.filter_by(patient_id=patient.id).all()],
        'medications': [m.to_dict() for m in Medication.query.filter_by(patient_id=patient.id).filter(Medication.in_record_filter()).order_by(Medication.start_date.desc()).limit(50).all()],
        'lab_tests': [item.to_dict() for item in LabTest.query.filter_by(patient_id=patient.id).order_by(LabTest.test_date.desc()).limit(50).all()],
        'radiology': [item.to_dict() for item in Radiology.query.filter_by(patient_id=patient.id).order_by(Radiology.scan_date.desc()).limit(50).all()],
        'lab_requests': [item.to_dict() for item in LabRequest.query.filter_by(patient_id=patient.id).order_by(LabRequest.created_at.desc()).limit(50).all()],
        'radiology_requests': [item.to_dict() for item in RadiologyRequest.query.filter_by(patient_id=patient.id).order_by(RadiologyRequest.created_at.desc()).limit(50).all()],
        'diseases': [item.to_dict() for item in Disease.query.filter_by(patient_id=patient.id).all()],
        'surgeries': [item.to_dict() for item in Surgery.query.filter_by(patient_id=patient.id).all()],
        'vaccinations': [item.to_dict() for item in Vaccination.query.filter_by(patient_id=patient.id).all()],
    }), 200


# ────────────────────────────────────────────
# تقييم الطبيب
# ────────────────────────────────────────────

@doctor_bp.route('/<int:doctor_id>/rate', methods=['POST'])
@token_required
def rate_doctor(current_user, doctor_id):
    """تقييم الطبيب بعد اكتمال الموعد — بنفس نظام تقييمات التمريض
    الموحّد: مرة واحدة لكل موعد، ويظهر في صفحة الطبيب ولوحته برد
    وإبلاغ ومراجعة إدارة."""
    from src.models.provider_foundation import ProviderReview
    from src.routes.provider_foundation import (
        _notify, _review_dict, _sync_doctor_rating)

    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'error': 'ملف المريض غير موجود'}), 404
    data = request.get_json(silent=True) or {}
    try:
        appointment_id = int(data.get('appointment_id'))
        rating_val = int(data.get('rating'))
    except (TypeError, ValueError):
        return jsonify({'error': 'appointment_id و rating مطلوبان'}), 400
    if not (1 <= rating_val <= 5):
        return jsonify({'error': 'التقييم يجب أن يكون بين 1 و 5'}), 400
    appt = db.session.get(Appointment, appointment_id)
    if not appt or appt.patient_id != patient.id \
            or appt.doctor_id != doctor_id:
        return jsonify({'error': 'غير مصرح'}), 403
    if appt.status != 'completed':
        return jsonify({'error': 'يمكن التقييم فقط بعد اكتمال الموعد'}), 400
    doctor = db.session.get(Doctor, doctor_id)
    if not doctor:
        return jsonify({'error': 'الطبيب غير موجود'}), 404
    if ProviderReview.query.filter_by(
            entity_type='appointment', entity_id=appt.id).first():
        return jsonify({'error': 'قيّمت هذا الموعد من قبل'}), 409
    labels = {'in_person': 'حجز عيادة', 'telemedicine': 'استشارة عن بعد',
              'home_visit': 'زيارة منزلية'}
    review = ProviderReview(
        provider_user_id=doctor.user_id, provider_role='doctor',
        patient_user_id=current_user.id, entity_type='appointment',
        entity_id=appt.id,
        service_name=labels.get(appt.appointment_type, 'موعد طبيب'),
        rating=rating_val,
        comment=str(data.get('review') or data.get('comment')
                    or '').strip()[:2000])
    db.session.add(review)
    db.session.flush()
    _sync_doctor_rating(doctor.user_id)
    _notify(doctor.user_id, 'تقييم جديد لخدمتك',
            f'قيّم مريض موعده بـ{rating_val} من 5.',
            'provider_review', review.id)
    db.session.commit()
    return jsonify({'success': True, 'message': 'شكراً على تقييمك',
                    'review': _review_dict(review)}), 201
