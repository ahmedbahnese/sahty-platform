"""أدوات حجز الأطباء داخل المساعد — backend حقيقي لا وعود نصية.

الأدوات الموثقة (تُستدعى من مسارات /api/ai/booking/* ومن رد الشات
الحتمي قبل النموذج والحصة):
    search_doctors(specialty, area)      بحث تخصص/منطقة في الأطباء
                                         الظاهرين للعامة فقط، مع علم
                                         bookable الحقيقي لكل طبيب.
    get_doctor_details(doctor_id)        بيانات عامة + رسوم مسجلة فقط.
    get_doctor_availability(doctor_id)   مواعيد حقيقية من جدول التوفر
                                         وساعات العمل، بلا إغلاقات
                                         وبلا مواعيد محجوزة.
    get_clinic_locations(doctor_id)      عيادات الطبيب المسجلة فقط.
    create_appointment(...)              إنشاء بعد تأكيد صريح من
                                         المريض (confirmed=True) وبنفس
                                         قواعد حجز صفحة الأطباء.
    get_appointment_status(user, id)     حالة موعد صاحب الحساب فقط.
    cancel_appointment(user, id)         إلغاء بعد تأكيد صريح، مع
                                         إشعار الطبيب داخل صحتي فقط.

لا سعر ولا موعد ولا طبيب مخترع: الرسوم من consultation_fee أو خدمة
مفعّلة بسعر مسجل، والمواعيد من جداول الطبيب نفسه، وإن لم يوجد طبيب
قابل للحجز يُصرَّح بذلك وتُعرض بيانات التواصل/الدليل كما هي مسجلة.
لا وعد SMS/واتساب: التأكيد داخل صحتي (رقم الحجز + إشعار داخلي).
"""

import re
from datetime import datetime, time, timedelta

from sqlalchemy import or_

from src.models.appointment import Appointment, AppointmentHistory
from src.models.doctor import Doctor, DoctorAvailability
from src.models.notification import Notification
from src.models.patient import Patient
from src.models.user import db
from src.services.specialty_canonical import (
    canonical_specialties, canonical_specialty)
from src.services.doctor_visibility import (
    CONTACT_CLINIC_MESSAGE, has_availability_schedule, has_enabled_fee,
    is_bookable_doctor, is_directory_doctor, is_public_doctor,
    public_doctors_query)

DAYS_AR = {0: 'الاثنين', 1: 'الثلاثاء', 2: 'الأربعاء', 3: 'الخميس',
           4: 'الجمعة', 5: 'السبت', 6: 'الأحد'}
STATUS_AR = {
    'scheduled': 'بانتظار تأكيد الطبيب',
    'confirmed': 'مؤكد من الطبيب',
    'completed': 'مكتمل',
    'cancelled': 'ملغي',
}
APPOINTMENT_TYPES = ('in_person', 'telemedicine', 'home_visit')


class BookingError(Exception):
    def __init__(self, message, status=400, code=None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code


def _norm(text):
    text = str(text or '').translate(
        str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789')).lower()
    text = re.sub(r'[إأآ]', 'ا', text).replace('ة', 'ه').replace('ى', 'ي')
    return re.sub(r'\s+', ' ', re.sub(r'[^\w\s+]', ' ', text)).strip()


# ── تخصص مقترح من رسالة المستخدم الحالية ─────────────────────────────
# كل مفهوم له كلمات أعراض/طلب، ومرشحات تُطابَق مع تخصصات الأطباء
# الفعلية المسجلة — لا تُعرض شريحة لتخصص غير موجود في الدليل.
_SPECIALTY_CONCEPTS = [
    (('قلب', 'صدر', 'خفقان', 'نبض', 'ذبحه', 'ضغط الدم', 'cardio', 'heart'),
     ('قلب',)),
    (('طفل', 'رضيع', 'مولود', 'اطفال', 'ابني', 'بنتي', 'pediatric', 'child'),
     ('أطفال', 'اطفال')),
    (('عظام', 'مفصل', 'ركبه', 'ظهر', 'كسر', 'فقرات', 'كتف', 'bone', 'joint'),
     ('عظام',)),
    (('عين', 'نظر', 'بصر', 'نظاره', 'eye', 'vision'), ('عيون', 'عين')),
    (('مخ', 'اعصاب', 'صداع', 'دوخه', 'تنميل', 'صرع', 'neuro'),
     ('أعصاب', 'اعصاب', 'مخ')),
    (('كحه', 'سعال', 'ربو', 'رئه', 'تنفس', 'بلغم', 'chest', 'asthma'),
     ('صدر', 'تنفس')),
    (('بطن', 'معده', 'قولون', 'كبد', 'اسهال', 'امساك', 'غثيان', 'قيء',
      'حرقه', 'هضم', 'stomach', 'liver'), ('هضمي', 'كبد', 'باطنة', 'باطنه')),
    (('جلد', 'بشره', 'طفح', 'حبوب', 'اكزيما', 'شعر', 'skin', 'derma'),
     ('جلدية', 'جلديه')),
    (('حمل', 'ولاده', 'نساء', 'رحم', 'مبيض', 'دوره شهريه', 'gyne', 'pregnan'),
     ('نساء',)),
    (('كلي', 'بول', 'مثانه', 'حصوه', 'مسالك', 'urolog', 'kidney'),
     ('مسالك', 'كلى', 'كلي')),
    (('سكر', 'غده', 'هرمون', 'درقيه', 'انسولين', 'diabetes', 'thyroid'),
     ('غدد', 'سكر')),
    (('نفسي', 'اكتئاب', 'قلق', 'توتر', 'وسواس', 'ادمان', 'psych'),
     ('نفسي',)),
    (('اسنان', 'ضرس', 'لثه', 'تسوس', 'dental', 'tooth'), ('أسنان', 'اسنان')),
    (('انف', 'اذن', 'حلق', 'لوز', 'جيوب انفيه', 'سمع', 'ent'),
     ('أنف وأذن', 'انف واذن')),
    (('جراحه', 'فتق', 'زايده', 'مراره', 'surgery'), ('جراحة', 'جراحه')),
    (('باطنه', 'باطنة', 'internal'), ('باطنة', 'باطنه')),
]

_AREA_WORDS = (
    'مدينة نصر', 'مصر الجديدة', 'التجمع الخامس', 'التجمع', 'المعادي',
    'زهراء المعادي', 'وسط البلد', 'باب اللوق', 'الرحاب', 'مدينتي',
    'القاهرة', 'الجيزة', 'الإسكندرية', 'الاسكندرية', 'محرم بك',
    'الحضرة', 'الإبراهيمية', 'الابراهيمية', 'الأزاريطة', 'الازاريطة',
    'بحري', 'دمنهور', 'حوش عيسى', 'البحيرة', 'الشرقية', 'المنوفية',
)


def actual_specialties():
    """تخصصات الأطباء الظاهرين بأسماء موحدة قصيرة بلا تكرار صيغ."""
    rows = public_doctors_query().with_entities(
        Doctor.specialization).distinct().all()
    return canonical_specialties([r[0] for r in rows])


def suggest_specialty(message):
    """شريحة تخصص من الرسالة الحالية فقط، مربوطة بتخصص فعلي موجود.

    يرجع {'specialty': الاسم الفعلي المسجل} أو None. ذكر المستخدم
    لتخصص فعلي بالاسم يُحترم كما هو قبل استنتاج الأعراض.
    """
    text = _norm(message)
    if not text:
        return None
    specialties = actual_specialties()
    if not specialties:
        return None
    for spec in specialties:
        if _norm(spec) and _norm(spec) in text:
            return {'specialty': spec}
    best, best_score = None, 0
    for keywords, matchers in _SPECIALTY_CONCEPTS:
        score = sum(1 for kw in keywords if _norm(kw) in text)
        if not score:
            continue
        for spec in specialties:
            if any(m in spec or canonical_specialty(m) == spec
                   for m in matchers) and score > best_score:
                best, best_score = spec, score
    return {'specialty': best} if best else None


def extract_area(message):
    text = _norm(message)
    for area in _AREA_WORDS:
        if _norm(area) in text:
            return area
    return ''


# ── أدوات القراءة ─────────────────────────────────────────────────────

def _doctor_payload(doctor):
    data = doctor.to_public_dict()
    data['name'] = f'د. {doctor.first_name} {doctor.last_name}'.strip()
    data['bookable'] = is_bookable_doctor(doctor)
    data['availability_days'] = [
        {'day': DAYS_AR.get(a.day_of_week, ''), 'day_num': a.day_of_week,
         'start': a.start_time.strftime('%H:%M') if a.start_time else None,
         'end': a.end_time.strftime('%H:%M') if a.end_time else None}
        for a in DoctorAvailability.query.filter_by(
            doctor_id=doctor.id, is_available=True).all()]
    if not data['bookable']:
        data['booking_note'] = CONTACT_CLINIC_MESSAGE
    return data


def search_doctors(specialty='', area='', limit=10):
    """بحث تخصص/منطقة. القابلون للحجز أولًا، ثم أطباء التواصل/الدليل."""
    query = public_doctors_query()
    wanted = canonical_specialty(specialty) if specialty else ''
    if area:
        query = query.filter(or_(
            Doctor.clinic_address.ilike(f'%{area}%'),
            Doctor.hospital_affiliation.ilike(f'%{area}%'),
            Doctor.clinic_name.ilike(f'%{area}%'),
        ))
    doctors = query.order_by(
        Doctor.rating.desc(), Doctor.is_verified.desc()).all()
    if wanted:
        doctors = [d for d in doctors
                   if canonical_specialty(d.specialization) == wanted]
    doctors = doctors[:50]
    payloads = [_doctor_payload(d) for d in doctors]
    payloads.sort(key=lambda d: (not d['bookable'],))
    bookable = [d for d in payloads if d['bookable']]
    return {
        'doctors': payloads[:limit],
        'total': len(payloads),
        'bookable_count': len(bookable),
        'specialty': specialty or None,
        'area': area or None,
        'message': (None if bookable else
                    'لا يوجد طبيب قابل للحجز الإلكتروني حاليًا'
                    + (f' في تخصص {specialty}' if specialty else '')
                    + (f' بمنطقة {area}' if area else '')
                    + ' — الأطباء المعروضون للتواصل مع العيادة مباشرة '
                      'أو من الدليل، ولم يتم إنشاء أي حجز.'),
    }


def _public_doctor_or_error(doctor_id):
    try:
        doctor_id = int(doctor_id)
    except (TypeError, ValueError):
        raise BookingError('معرف الطبيب غير صالح', 400)
    doctor = Doctor.query.get(doctor_id)
    if not doctor or not is_public_doctor(doctor):
        raise BookingError('الطبيب غير متاح', 404)
    return doctor


def get_doctor_details(doctor_id):
    doctor = _public_doctor_or_error(doctor_id)
    data = _doctor_payload(doctor)
    data['clinics'] = get_clinic_locations(doctor_id)['clinics']
    return {'doctor': data}


def get_clinic_locations(doctor_id):
    doctor = _public_doctor_or_error(doctor_id)
    clinics = []
    try:
        from src.routes.provider_foundation import normalize_clinics
        for clinic in normalize_clinics(doctor.clinic_locations):
            if clinic.get('is_active'):
                clinics.append({
                    'id': clinic.get('id'), 'name': clinic.get('name'),
                    'address': clinic.get('address'),
                    'city': clinic.get('city'),
                    'working_hours': clinic.get('working_hours') or [],
                })
    except Exception:
        clinics = []
    if not clinics and (doctor.clinic_name or doctor.clinic_address):
        clinics = [{'id': None, 'name': doctor.clinic_name,
                    'address': doctor.clinic_address, 'city': None,
                    'working_hours': []}]
    return {'doctor_id': doctor.id, 'clinics': clinics}


def _working_windows(doctor):
    """نوافذ عمل (يوم، بداية، نهاية) من كل المصادر المسجلة."""
    windows = []
    for a in DoctorAvailability.query.filter_by(
            doctor_id=doctor.id, is_available=True).all():
        if a.start_time and a.end_time:
            windows.append((a.day_of_week, a.start_time, a.end_time))
    try:
        from src.models.provider_foundation import (
            ProviderWorkingHours, ensure_provider_foundation_tables)
        ensure_provider_foundation_tables()
        for row in ProviderWorkingHours.query.filter_by(
                user_id=doctor.user_id, role='doctor', is_open=True).all():
            windows.append((row.day_of_week, row.start_time, row.end_time))
    except Exception:
        pass
    for clinic in get_clinic_locations(doctor.id)['clinics']:
        for row in clinic.get('working_hours') or []:
            if not isinstance(row, dict) or not row.get('is_open'):
                continue
            try:
                windows.append((
                    int(row['day_of_week']),
                    time.fromisoformat(str(row['start_time'])),
                    time.fromisoformat(str(row['end_time']))))
            except (KeyError, TypeError, ValueError):
                continue
    return sorted(set(windows))


def get_doctor_availability(doctor_id, days=14):
    doctor = _public_doctor_or_error(doctor_id)
    if not is_bookable_doctor(doctor):
        return {'doctor_id': doctor.id, 'bookable': False, 'slots': [],
                'total': 0, 'message': CONTACT_CLINIC_MESSAGE}
    days = max(1, min(int(days or 14), 30))
    duration = doctor.consultation_duration or 30
    windows = _working_windows(doctor)
    start_dt = datetime.utcnow()
    end_dt = start_dt + timedelta(days=days)
    booked = {
        a.appointment_date.replace(second=0, microsecond=0)
        for a in Appointment.query.filter(
            Appointment.doctor_id == doctor.id,
            Appointment.appointment_date >= start_dt,
            Appointment.appointment_date < end_dt,
            Appointment.status.in_(['scheduled', 'confirmed'])).all()}
    closures = []
    try:
        from src.models.provider_foundation import ProviderClosure
        closures = ProviderClosure.query.filter_by(
            user_id=doctor.user_id, role='doctor').all()
    except Exception:
        closures = []
    slots, seen = [], set()
    for offset in range(days):
        day_date = (start_dt + timedelta(days=offset)).date()
        if any(c.start_date <= day_date <= c.end_date for c in closures):
            continue
        for weekday, win_start, win_end in windows:
            if weekday != day_date.weekday():
                continue
            slot = datetime.combine(day_date, win_start)
            end = datetime.combine(day_date, win_end)
            while slot + timedelta(minutes=duration) <= end:
                key = slot.replace(second=0, microsecond=0)
                if slot > start_dt and key not in booked and key not in seen:
                    seen.add(key)
                    slots.append({
                        'datetime': slot.isoformat(),
                        'date': day_date.isoformat(),
                        'time': slot.strftime('%H:%M'),
                        'day': DAYS_AR.get(weekday, ''),
                        'duration': duration, 'available': True,
                    })
                slot += timedelta(minutes=duration)
    slots.sort(key=lambda s: s['datetime'])
    return {'doctor_id': doctor.id, 'bookable': True, 'slots': slots,
            'total': len(slots), 'duration': duration,
            'consultation_fee': doctor.consultation_fee}


# ── أدوات الكتابة (تأكيد المريض أولًا دائمًا) ─────────────────────────

def _notify(user_id, title, message, ref_id=None):
    db.session.add(Notification(
        user_id=user_id, title=title, message=message, type='appointment',
        reference_id=ref_id, reference_type='appointment'))


def _appointment_payload(appt):
    doctor = Doctor.query.get(appt.doctor_id)
    return {
        'id': appt.id,
        'booking_number': appt.id,
        'status': appt.status,
        'status_label': STATUS_AR.get(appt.status, appt.status),
        'appointment_date': (appt.appointment_date.isoformat()
                             if appt.appointment_date else None),
        'appointment_type': appt.appointment_type,
        'duration': appt.duration,
        'fee': appt.fee,
        'doctor': ({
            'id': doctor.id,
            'name': f'د. {doctor.first_name} {doctor.last_name}',
            'specialization': doctor.specialization,
            'clinic_name': doctor.clinic_name,
            'clinic_address': doctor.clinic_address,
            'phone': doctor.phone,
        } if doctor else None),
    }


def _own_patient(current_user):
    if current_user is None:
        raise BookingError('سجّل دخولك أولًا لإتمام الحجز.', 401,
                           code='login_required')
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        raise BookingError('لم يتم العثور على ملف المريض', 404)
    return patient


def create_appointment(current_user, doctor_id, appointment_date,
                       appointment_type='in_person', confirmed=False,
                       clinic_id=None, reason=None):
    """إنشاء حجز — لا يُنشأ شيء قبل تأكيد المريض الصريح."""
    patient = _own_patient(current_user)
    doctor = _public_doctor_or_error(doctor_id)
    if appointment_type not in APPOINTMENT_TYPES:
        raise BookingError('نوع الموعد غير مدعوم', 400)
    try:
        when = datetime.fromisoformat(str(appointment_date))
    except (TypeError, ValueError):
        raise BookingError('صيغة التاريخ غير صحيحة (ISO 8601)', 400)
    summary = {
        'doctor_id': doctor.id,
        'doctor_name': f'د. {doctor.first_name} {doctor.last_name}',
        'specialization': doctor.specialization,
        'appointment_date': when.isoformat(),
        'appointment_type': appointment_type,
        'fee': doctor.consultation_fee,
        'clinic_name': doctor.clinic_name,
        'clinic_address': doctor.clinic_address,
    }
    if confirmed is not True:
        raise BookingError(
            'لم يتم إنشاء أي حجز بعد — راجع الطبيب والموعد والرسوم '
            'المسجلة ثم أكّد الحجز صراحة.', 409,
            code='confirmation_required')
    if is_directory_doctor(doctor) or not doctor.is_verified:
        raise BookingError(CONTACT_CLINIC_MESSAGE, 400)
    if when < datetime.utcnow():
        raise BookingError('لا يمكن حجز موعد في الماضي', 400)
    if not has_availability_schedule(doctor) or not has_enabled_fee(doctor):
        raise BookingError(CONTACT_CLINIC_MESSAGE, 400)
    duration = doctor.consultation_duration or 30
    # الموعد يجب أن يكون من المواعيد الحقيقية المعروضة (جدول + إغلاقات)
    offered = {s['datetime'] for s in
               get_doctor_availability(doctor.id, days=30)['slots']}
    if when.isoformat() not in offered:
        raise BookingError(
            'هذا الموعد غير متاح حاليًا — اختر وقتًا من الأوقات المتاحة.',
            409)
    if clinic_id and appointment_type == 'in_person':
        from src.routes.provider_foundation import clinic_block_reason
        block = clinic_block_reason(doctor, str(clinic_id), when, duration)
        if block:
            raise BookingError(block, 400)
    existing = Appointment.query.filter_by(
        doctor_id=doctor.id, appointment_date=when).filter(
        Appointment.status.in_(['scheduled', 'confirmed'])).first()
    if existing:
        raise BookingError(
            'هذا الموعد لم يعد متاحاً، يرجى اختيار وقت آخر', 409)
    appt = Appointment(
        patient_id=patient.id, doctor_id=doctor.id, appointment_date=when,
        appointment_type=appointment_type, duration=duration,
        reason=reason or 'حجز عبر المساعد الطبي',
        fee=doctor.consultation_fee,
        clinic_id=str(clinic_id) if clinic_id else None,
        status='scheduled')
    db.session.add(appt)
    db.session.flush()
    db.session.add(AppointmentHistory(
        appointment_id=appt.id, previous_status=None,
        new_status='scheduled', change_reason='حجز جديد عبر المساعد',
        changed_by=current_user.id))
    try:
        from src.models.provider_foundation import record_request_event
        record_request_event(
            'appointment', appt.id, 'scheduled', changed_by=current_user,
            from_status=None, provider_user_id=doctor.user_id,
            provider_role='doctor', note='حجز عبر المساعد')
    except Exception:
        pass
    _notify(doctor.user_id, 'طلب موعد جديد',
            f'المريض {patient.first_name} {patient.last_name} يطلب موعداً '
            f'بتاريخ {when.strftime("%Y-%m-%d %H:%M")} عبر المساعد الطبي.',
            ref_id=appt.id)
    _notify(patient.user_id, 'تم استلام طلب الحجز',
            f'رقم حجزك #{appt.id} عند د. {doctor.first_name} '
            f'{doctor.last_name} بتاريخ {when.strftime("%d/%m/%Y %H:%M")} '
            '— بانتظار تأكيد الطبيب. تقدر تتابع أو تلغي من صفحة مواعيدي '
            'أو من المساعد.', ref_id=appt.id)
    db.session.commit()
    return {'message': f'تم إنشاء الحجز بنجاح. رقم حجزك #{appt.id} '
                       'وحالته: بانتظار تأكيد الطبيب. التأكيد والمتابعة '
                       'داخل صحتي في صفحة مواعيدي.',
            'appointment': _appointment_payload(appt),
            'summary': summary}


def _own_appointment(current_user, appointment_id):
    patient = _own_patient(current_user)
    try:
        appointment_id = int(appointment_id)
    except (TypeError, ValueError):
        raise BookingError('رقم الحجز غير صالح', 400)
    appt = Appointment.query.get(appointment_id)
    if not appt or appt.patient_id != patient.id:
        raise BookingError('الحجز غير موجود في حسابك', 404)
    return patient, appt


def get_appointment_status(current_user, appointment_id):
    _patient, appt = _own_appointment(current_user, appointment_id)
    return {'appointment': _appointment_payload(appt)}


def list_my_appointments(current_user, limit=10):
    patient = _own_patient(current_user)
    rows = (Appointment.query.filter_by(patient_id=patient.id)
            .filter(Appointment.status.in_(['scheduled', 'confirmed']))
            .filter(Appointment.appointment_date >= datetime.utcnow())
            .order_by(Appointment.appointment_date).limit(limit).all())
    return {'appointments': [_appointment_payload(a) for a in rows],
            'total': len(rows)}


def cancel_appointment(current_user, appointment_id, confirmed=False,
                       reason=None):
    patient, appt = _own_appointment(current_user, appointment_id)
    if appt.status in ('completed', 'cancelled'):
        raise BookingError('لا يمكن إلغاء موعد مكتمل أو ملغى مسبقاً', 400)
    if confirmed is not True:
        raise BookingError(
            'لم يتم إلغاء أي شيء بعد — أكّد إلغاء الحجز صراحة.', 409,
            code='confirmation_required')
    previous = appt.status
    appt.status = 'cancelled'
    db.session.add(AppointmentHistory(
        appointment_id=appt.id, previous_status=previous,
        new_status='cancelled',
        change_reason=reason or 'إلغاء عبر المساعد بواسطة المريض',
        changed_by=current_user.id))
    doctor = Doctor.query.get(appt.doctor_id)
    try:
        from src.models.provider_foundation import record_request_event
        record_request_event(
            'appointment', appt.id, 'cancelled', changed_by=current_user,
            from_status=previous,
            provider_user_id=doctor.user_id if doctor else None,
            provider_role='doctor', note='إلغاء عبر المساعد')
    except Exception:
        pass
    if doctor:
        _notify(doctor.user_id, 'تم إلغاء موعد',
                f'ألغى المريض {patient.first_name} {patient.last_name} '
                f'الموعد بتاريخ '
                f'{appt.appointment_date.strftime("%Y-%m-%d %H:%M")} '
                'عبر المساعد الطبي.', ref_id=appt.id)
    db.session.commit()
    return {'message': f'تم إلغاء الحجز #{appt.id}.',
            'appointment': _appointment_payload(appt)}


# ── فهم نية الحجز/الحالة/الإلغاء من رسالة الشات ───────────────────────
# قاعدة التوجيه: حجز موعد عام = شرح مختصر + زر صفحة الحجز فقط، بلا
# عرض أطباء تلقائيًا. لا يظهر طبيب إلا لو طلبه المستخدم بالاسم،
# فيظهر هو وحده (أو من يطابق الاسم المذكور). طلبات المعمل/الأشعة/
# الصيدلية تُفحص قبل هذا المسار في routes/ai.py فلا تصل هنا أصلًا.

_BOOKING_RE = re.compile(
    r'احجز|حجز موعد|حجز عند|موعد مع|عاوز دكتور|عايز دكتور|محتاج دكتور|'
    r'ابحث عن دكتور|دور على دكتور|اكشف عند|عاوز طبيب|عايز طبيب|'
    r'مين دكتور|فين دكتور|مين طبيب|'
    r'\bbook(?:ing)?\b.{0,25}\b(?:appointment|doctor)\b|'
    r'\bappointment\b|\bsee a doctor\b|\bfind a doctor\b|'
    r'\bneed a doctor\b|\bwant a doctor\b')
_STATUS_RE = re.compile(
    r'حاله (حجزي|موعدي|الحجز)|مواعيدي|حجوزاتي|رقم حجزي|'
    r'\bmy appointments?\b|\bappointment status\b')
_CANCEL_RE = re.compile(r'الغي|إلغاء|الغاء|\bcancel\b')
# كلمات بعد «دكتور» ليست اسمًا: تخصص/صفة/حرف جر — لا تُعامل كاسم مفقود
_NOT_A_NAME = {
    'جلديه', 'قلب', 'اطفال', 'باطنه', 'عظام', 'نساء', 'اسنان', 'عيون',
    'نفسي', 'نفسيه', 'عام', 'باطني', 'استشاري', 'اخصائي', 'متخصص',
    'شاطر', 'كويس', 'ممتاز', 'قريب', 'مناسب', 'في', 'عند', 'مع',
    'كويسه', 'شاطره', 'جراحه', 'اعصاب', 'مسالك', 'كلي', 'سكر', 'غدد',
    'صدر', 'انف', 'اذن', 'حلق', 'تجميل', 'ليزر', 'اوعيه', 'دمويه',
    'for', 'in', 'near', 'with', 'a', 'an', 'the', 'good', 'best',
}


def _is_english(text):
    return bool(re.search(r'[a-z]', text)) \
        and not re.search(r'[\u0600-\u06FF]', text)


def find_doctors_by_name(message):
    """أطباء ظاهرون للعامة طابق اسمهم ما ذكره المستخدم صراحة.

    الاسم الكامل أولًا؛ وإن لم يوجد، الاسم الأول/الأخير بعد
    «دكتور/طبيب/doctor/dr» أو بعد «عند/مع/with» في سياق حجز.
    لا بحث بالتخصص ولا عرض عام هنا.
    """
    text = _norm(message)
    if not text:
        return []
    doctors = public_doctors_query().all()
    strong, weak = [], []
    for doctor in doctors:
        first = _norm(doctor.first_name)
        last = _norm(doctor.last_name)
        if not first:
            continue
        full = f'{first} {last}'.strip()
        if last and re.search(rf'(?:^|\s){re.escape(full)}(?:\s|$)', text):
            strong.append(doctor)
            continue
        for name in {first, last} - {''}:
            if re.search(
                    rf'(?:دكتور|طبيب|doctor|dr|عند|مع|with)\s+'
                    rf'{re.escape(name)}(?:\s|$)', text):
                weak.append(doctor)
                break
    return strong or weak


def _named_doctor_requested(message):
    """هل سمّى المستخدم طبيبًا (حتى لو غير مسجل)؟ يرجع الاسم أو None."""
    text = _norm(message)
    match = re.search(
        r'(?:دكتور|طبيب|doctor|dr)\s+([^\s]+)(?:\s+([^\s]+))?', text)
    if not match:
        return None
    first = match.group(1)
    if first in _NOT_A_NAME or first.isdigit():
        return None
    # تخصص فعلي مسجل بعد «دكتور» ليس اسمًا («دكتور جلدية»)
    specialty_words = set()
    for spec in actual_specialties():
        specialty_words.update(_norm(spec).split())
    if first in specialty_words:
        return None
    second = match.group(2)
    if second and second not in _NOT_A_NAME \
            and second not in specialty_words:
        return f'{first} {second}'
    return first


def appointment_management_reply(current_user, message):
    """إلغاء/حالة موعد قائم بأدوات حقيقية، أو None لغير ذلك.

    يُفحص قبل طلبات الخدمات حتى لا يبتلع «الغي موعد الأشعة» شرحُ
    طلب الأشعة. الإلغاء لا يحدث إلا بتأكيد صريح في الواجهة.
    """
    text = _norm(message)
    if not text:
        return None
    numbers = re.findall(r'\d+', text)
    if _CANCEL_RE.search(text) and re.search(
            r'حجز|موعد|\bappointment\b|\bbooking\b', text):
        if current_user is None:
            return _reply('عشان ألغي حجزك لازم تسجل دخولك أولًا، '
                          'ولم يتم إلغاء أي شيء.', login=True)
        if numbers:
            try:
                status = get_appointment_status(current_user, numbers[-1])
            except BookingError as exc:
                return _reply(exc.message, actions=('appointments',))
            return _reply(
                'راجع الحجز ثم أكّد الإلغاء من الزر — لن يُلغى شيء قبل '
                'تأكيدك.', booking={'kind': 'cancel_confirm',
                                     **status})
        mine = list_my_appointments(current_user)
        if not mine['appointments']:
            return _reply('لا توجد حجوزات قادمة في حسابك لإلغائها.',
                          actions=('appointments',))
        return _reply('اختر الحجز اللي عاوز تلغيه ثم أكّد الإلغاء — '
                      'لن يُلغى شيء قبل تأكيدك.',
                      booking={'kind': 'my_appointments', **mine})
    if _STATUS_RE.search(text) and not _BOOKING_RE.search(text):
        if current_user is None:
            return _reply('عشان أعرض حالة حجوزاتك لازم تسجل دخولك أولًا.',
                          login=True)
        if numbers and ('حاله' in text or 'رقم' in text
                        or 'status' in text):
            try:
                status = get_appointment_status(current_user, numbers[-1])
            except BookingError as exc:
                return _reply(exc.message, actions=('appointments',))
            appt = status['appointment']
            doctor = appt.get('doctor') or {}
            return _reply(
                f"حجزك #{appt['id']} عند {doctor.get('name', 'الطبيب')} "
                f"بتاريخ {appt['appointment_date']} — الحالة: "
                f"{appt['status_label']}.",
                booking={'kind': 'status', **status},
                actions=('appointments',))
        mine = list_my_appointments(current_user)
        if not mine['appointments']:
            return _reply('لا توجد حجوزات قادمة مسجلة في حسابك حاليًا.',
                          actions=('appointments',))
        lines = ['حجوزاتك القادمة:']
        for appt in mine['appointments']:
            doctor = appt.get('doctor') or {}
            lines.append(
                f"• #{appt['id']} — {doctor.get('name', 'طبيب')} — "
                f"{appt['appointment_date']} — {appt['status_label']}")
        return _reply('\n'.join(lines),
                      booking={'kind': 'my_appointments', **mine},
                      actions=('appointments',))
    return None


def booking_chat_reply(current_user, message):
    """حجز موعد: صفحة الحجز مباشرة بلا عرض أطباء، إلا طبيب بالاسم.

    الإنشاء لا يحدث من نص الشات وحده — الواجهة تعرض التأكيد ثم
    تستدعي أداة الحجز الحقيقية.
    """
    text = _norm(message)
    # «دكتور أحمد سمير» وحدها طلب طبيب بالاسم؛ جملة أطول كلام عام
    bare_named = bool(re.fullmatch(
        r'(?:دكتور|طبيب|doctor|dr)(?: \S+){1,3}', text))
    if not text or not (_BOOKING_RE.search(text) or bare_named):
        return None
    english = _is_english(text)
    named = find_doctors_by_name(message)
    if named:
        payloads = [_doctor_payload(d) for d in named]
        bookable = [d for d in payloads if d['bookable']]
        slots_by_doctor = {}
        if bookable:
            slots = get_doctor_availability(
                bookable[0]['id'], days=14)['slots'][:12]
            slots_by_doctor = {str(bookable[0]['id']): slots}
        if len(payloads) == 1:
            doctor = payloads[0]
            if english:
                body = (f"This is the doctor you asked for by name: "
                        f"{doctor['name']}"
                        + (f" — {doctor['specialization']}"
                           if doctor.get('specialization') else '')
                        + ('. Pick a time and confirm — no booking '
                           'is created before your confirmation.'
                           if doctor['bookable'] else
                           '. Online booking is not available for '
                           'this doctor right now — contact the '
                           'clinic directly.'))
            else:
                body = (f"ده الطبيب اللي طلبته بالاسم: {doctor['name']}"
                        + (f" — {doctor['specialization']}"
                           if doctor.get('specialization') else '')
                        + ('. اختر الموعد المناسب وراجع الرسوم '
                           'المسجلة ثم أكّد الحجز — لن يُنشأ أي حجز '
                           'قبل تأكيدك.'
                           if doctor['bookable'] else
                           '. الحجز الإلكتروني غير متاح له حاليًا '
                           '— تواصل مع العيادة مباشرة.'))
            action = {'key': 'doctors', 'label': 'صفحة الطبيب',
                      'path': f"/doctors/{doctor['id']}"}
        else:
            body = ('More than one registered doctor matches that '
                    'name — pick the one you mean. No booking is '
                    'created before your confirmation.'
                    if english else
                    'فيه أكتر من طبيب مسجل بنفس الاسم — اختر '
                    'المقصود منهم. لن يُنشأ أي حجز قبل تأكيدك.')
            action = {'key': 'booking', 'label': 'حجز موعد',
                      'path': '/doctors'}
        reply = _reply(body, booking={
            'kind': 'search', 'doctors': payloads,
            'total': len(payloads),
            'bookable_count': len(bookable),
            'slots_by_doctor': slots_by_doctor})
        reply['actions'] = [action]
        return reply
    requested_name = _named_doctor_requested(message)
    if requested_name:
        body = ('I could not find a registered doctor with that '
                'name on Saheaty right now, so I will not show other '
                'doctors instead. Open the booking page to search '
                'by name or specialty — no booking has been made.'
                if english else
                'مش لاقي طبيبًا مسجلًا بالاسم ده في صحتي حاليًا، '
                'ومش هعرض أطباء تانيين بدلًا منه. افتح صفحة الحجز '
                'وابحث بالاسم أو التخصص — لسه ما اتعملش حجز.')
        return _reply(body, actions=('booking',))
    body = ('To book an appointment, open the booking page, '
            'choose the specialty, doctor and time that suit you, '
            'and review the registered fee before confirming. '
            'No booking has been made yet.'
            if english else
            'لحجز موعد: افتح صفحة الحجز، اختر التخصص والطبيب '
            'والموعد المناسب، وراجع الرسوم المسجلة قبل التأكيد. '
            'لسه ما اتعملش حجز.')
    return _reply(body, actions=('booking',))


def _reply(text, booking=None, actions=(), login=False):
    catalog = {
        'doctors': ('الأطباء', '/doctors'),
        'booking': ('حجز موعد', '/doctors'),
        'directory': ('الدليل الطبي', '/directory'),
        'appointments': ('مواعيدي', '/appointments'),
        'login': ('تسجيل الدخول', '/login'),
    }
    keys = (('login',) if login else ()) + tuple(actions)
    return {
        'success': True, 'response': text,
        'actions': [{'key': k, 'label': catalog[k][0], 'path': catalog[k][1]}
                    for k in keys],
        'booking': booking,
        'record_grounded': False, 'record_state': 'not_requested',
        'record_sections': [],
    }
