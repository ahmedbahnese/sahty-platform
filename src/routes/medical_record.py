"""
مسارات API للملف الطبي الإلكتروني الكامل.
يشمل: الأمراض، العمليات، الحساسية، الأدوية، التطعيمات، التحاليل، الأشعة، التاريخ المرضي.
"""
from flask import Blueprint, request, jsonify
from datetime import datetime, date
from src.models.user import db
from src.models.patient import Patient, Allergy
from src.models.medication import Medication
from src.models.medical_record import (
    Disease, Surgery, Vaccination, LabTest, Radiology, MedicalHistory,
    BloodGasReading, ECGRecord, VitalSignsReading, ensure_vital_signs_table,
    VisitLog, ensure_visit_logs_table
)
from src.routes.auth import token_required
from src.services.bmi import bmi_info, parse_body_measure
from src.services.age import calc_age, parse_dob
from src.services.record_batch2 import (
    LAB_TRANSITIONS, LAB_WORKFLOW, append_lab_history, ensure_batch2_columns,
    expire_medications, parse_schedule_times, sync_medication_schedules,
    validate_lab_dates, validate_medication_dates)
from src.services.medication_reminders import (
    cancel_pending, get_settings, parse_reminder_days, refresh_medication,
    refresh_patient_medications, valid_timezone)

medical_record_bp = Blueprint('medical_record', __name__)


def _get_patient(current_user):
    """استرجاع ملف المريض للمستخدم الحالي."""
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return None, jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    return patient, None, None


def _to_int(value, default=None):
    # '' من نموذج فارغ يرفضه PostgreSQL في عمود رقمي (500 صامت).
    if value in (None, ''):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _parse_date(value):
    if not value:
        return None
    try:
        return datetime.strptime(str(value)[:10], '%Y-%m-%d').date()
    except ValueError:
        return None


def _date_field(data, field):
    """(date|None, error|None): قيمة موجودة غير صالحة خطأ واضح لا صمت."""
    if field not in data or data.get(field) in (None, ''):
        return None, None
    parsed = _parse_date(data[field])
    if parsed is None:
        return None, f'التاريخ في حقل {field} غير صالح'
    return parsed, None


def _medication_payload(patient, data, med=None):
    """تحقق مشترك لأدوية الملف: لا جرعة/تكرار/موعد مخترع."""
    name = str(data.get('name') or (med.name if med else '')).strip()
    if not name:
        return None, 'اسم الدواء مطلوب'
    start, err = _date_field(data, 'start_date')
    if err:
        return None, err
    end, err = _date_field(data, 'end_date')
    if err:
        return None, err
    if med is not None:
        if 'start_date' not in data:
            start = med.start_date
        if 'end_date' not in data:
            end = med.end_date
    err = validate_medication_dates(start, end)
    if err:
        return None, err
    times = None
    if 'schedule_times' in data:
        times, err = parse_schedule_times(data.get('schedule_times'))
        if err:
            return None, err
    reminder = data.get('reminder_enabled')
    if reminder is None:
        reminder = bool(times) if times is not None else bool(
            med.reminder_enabled if med else False)
    if reminder and not times and med is None:
        return None, 'فعّلت التذكير — اكتب موعدًا واحدًا على الأقل مثل 08:00'
    if reminder and times is not None and not times:
        return None, 'فعّلت التذكير — اكتب موعدًا واحدًا على الأقل مثل 08:00'
    fields = {'name': name, 'start_date': start, 'end_date': end}
    for field in ('generic_name', 'dosage', 'strength', 'form', 'route',
                  'frequency', 'duration', 'instructions', 'prescriber_name',
                  'side_effects', 'warnings'):
        if field in data:
            value = data[field]
            fields[field] = str(value).strip() or None if isinstance(value, str) else value
        elif med is None:
            fields[field] = None
    days = 'keep'
    if 'reminder_days' in data:
        days, err = parse_reminder_days(data.get('reminder_days'))
        if err:
            return None, err
    tz_name = None
    if data.get('timezone'):
        tz_name = valid_timezone(data.get('timezone'))
        if not tz_name:
            return None, 'المنطقة الزمنية غير صالحة'
    return (fields, times, bool(reminder), days, tz_name), None


def _apply_reminder_timezone(current_user, patient, tz_name):
    if not tz_name:
        return
    settings = get_settings(current_user.id, create=True)
    if settings.timezone != tz_name:
        settings.timezone = tz_name
        db.session.flush()
        refresh_patient_medications(patient.id)


def _bulk_items(data, limit=50):
    """(items, error): قائمة إضافة متعددة صالحة الشكل أو خطأ واضح."""
    items = (data or {}).get('items')
    if not isinstance(items, list) or not items:
        return None, 'أضف عنصرًا واحدًا على الأقل'
    if len(items) > limit:
        return None, f'الحد الأقصى {limit} عنصرًا في المرة الواحدة'
    if any(not isinstance(item, dict) for item in items):
        return None, 'كل عنصر يجب أن يكون بيانات كاملة'
    return items, None


# ──────────────────────────────────────────────
# ملخص الملف الطبي الكامل
# ──────────────────────────────────────────────

def _compressed_attachment(value):
    """ضغط تلقائي لصورة مرفقة (تحليل/أشعة/روشتة) مع الحفاظ على وضوحها."""
    if not value:
        return value
    try:
        from src.services.image_compress import compress_data_url
        compressed, _info = compress_data_url(value, kind='medical')
        return compressed
    except Exception:
        return value

@medical_record_bp.route('/summary', methods=['GET'])
@token_required
def get_full_summary(current_user):
    """جلب كامل الملف الطبي دفعة واحدة."""
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404

    expire_medications(patient.id)
    history = MedicalHistory.query.filter_by(patient_id=patient.id).first()

    return jsonify({
        'patient': patient.to_dict(),
        'diseases': [d.to_dict() for d in Disease.query.filter_by(patient_id=patient.id).order_by(Disease.diagnosis_date.desc()).all()],
        'surgeries': [s.to_dict() for s in Surgery.query.filter_by(patient_id=patient.id).order_by(Surgery.surgery_date.desc()).all()],
        'allergies': [a.to_dict() for a in Allergy.query.filter_by(patient_id=patient.id).all()],
        'medications': [m.to_dict() for m in Medication.query.filter_by(patient_id=patient.id).filter(Medication.in_record_filter()).order_by(Medication.start_date.desc()).all()],
        'vaccinations': [v.to_dict() for v in Vaccination.query.filter_by(patient_id=patient.id).order_by(Vaccination.date_given.desc()).all()],
        'lab_tests': [l.to_dict() for l in LabTest.query.filter_by(patient_id=patient.id).order_by(LabTest.test_date.desc()).all()],
        'radiology': [r.to_dict() for r in Radiology.query.filter_by(patient_id=patient.id).order_by(Radiology.scan_date.desc()).all()],
        'medical_history': history.to_dict() if history else None,
    }), 200


# ──────────────────────────────────────────────
# الأمراض
# ──────────────────────────────────────────────
@medical_record_bp.route('/diseases', methods=['GET'])
@token_required
def get_diseases(current_user):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    diseases = Disease.query.filter_by(patient_id=patient.id).order_by(Disease.diagnosis_date.desc()).all()
    return jsonify([d.to_dict() for d in diseases]), 200


@medical_record_bp.route('/diseases', methods=['POST'])
@token_required
def add_disease(current_user):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    data = request.get_json(silent=True) or {}
    if not data.get('name'):
        return jsonify({'message': 'اسم المرض مطلوب'}), 400
    disease = Disease(
        patient_id=patient.id,
        name=data['name'],
        icd_code=data.get('icd_code'),
        status=data.get('status', 'active'),
        severity=data.get('severity'),
        diagnosis_date=_parse_date(data.get('diagnosis_date')),
        resolution_date=_parse_date(data.get('resolution_date')),
        treating_doctor=data.get('treating_doctor'),
        hospital=data.get('hospital'),
        treatment_summary=data.get('treatment_summary'),
        notes=data.get('notes'),
        attachment_data=_compressed_attachment(data.get('attachment_data')),
    )
    db.session.add(disease)
    db.session.commit()
    return jsonify(disease.to_dict()), 201


@medical_record_bp.route('/diseases/<int:disease_id>', methods=['PUT'])
@token_required
def update_disease(current_user, disease_id):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    disease = Disease.query.filter_by(id=disease_id, patient_id=patient.id).first()
    if not disease:
        return jsonify({'message': 'لم يتم العثور على المرض'}), 404
    data = request.get_json(silent=True) or {}
    for field in ('name', 'icd_code', 'status', 'severity', 'treating_doctor', 'hospital', 'treatment_summary', 'notes', 'attachment_data'):
        if field in data:
            setattr(disease, field, data[field])
    for date_field in ('diagnosis_date', 'resolution_date'):
        if date_field in data:
            setattr(disease, date_field, _parse_date(data[date_field]))
    db.session.commit()
    return jsonify(disease.to_dict()), 200


@medical_record_bp.route('/diseases/<int:disease_id>', methods=['DELETE'])
@token_required
def delete_disease(current_user, disease_id):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    disease = Disease.query.filter_by(id=disease_id, patient_id=patient.id).first()
    if not disease:
        return jsonify({'message': 'لم يتم العثور على المرض'}), 404
    db.session.delete(disease)
    db.session.commit()
    return jsonify({'message': 'تم الحذف بنجاح'}), 200


# ──────────────────────────────────────────────
# العمليات الجراحية
# ──────────────────────────────────────────────
@medical_record_bp.route('/surgeries', methods=['GET'])
@token_required
def get_surgeries(current_user):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    surgeries = Surgery.query.filter_by(patient_id=patient.id).order_by(Surgery.surgery_date.desc()).all()
    return jsonify([s.to_dict() for s in surgeries]), 200


@medical_record_bp.route('/surgeries', methods=['POST'])
@token_required
def add_surgery(current_user):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    data = request.get_json(silent=True) or {}
    if not data.get('name'):
        return jsonify({'message': 'اسم العملية مطلوب'}), 400
    surgery = Surgery(
        patient_id=patient.id,
        name=data['name'],
        surgery_type=data.get('surgery_type'),
        surgery_date=_parse_date(data.get('surgery_date')),
        hospital=data.get('hospital'),
        surgeon=data.get('surgeon'),
        anesthesia_type=data.get('anesthesia_type'),
        duration_minutes=data.get('duration_minutes'),
        outcome=data.get('outcome'),
        complications=data.get('complications'),
        post_op_notes=data.get('post_op_notes'),
        follow_up_date=_parse_date(data.get('follow_up_date')),
        notes=data.get('notes'),
    )
    db.session.add(surgery)
    db.session.commit()
    return jsonify(surgery.to_dict()), 201


@medical_record_bp.route('/surgeries/<int:surgery_id>', methods=['PUT'])
@token_required
def update_surgery(current_user, surgery_id):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    surgery = Surgery.query.filter_by(id=surgery_id, patient_id=patient.id).first()
    if not surgery:
        return jsonify({'message': 'لم يتم العثور على العملية'}), 404
    data = request.get_json(silent=True) or {}
    for field in ('name', 'surgery_type', 'hospital', 'surgeon', 'anesthesia_type',
                  'duration_minutes', 'outcome', 'complications', 'post_op_notes', 'notes'):
        if field in data:
            setattr(surgery, field, data[field])
    for date_field in ('surgery_date', 'follow_up_date'):
        if date_field in data:
            setattr(surgery, date_field, _parse_date(data[date_field]))
    db.session.commit()
    return jsonify(surgery.to_dict()), 200


@medical_record_bp.route('/surgeries/<int:surgery_id>', methods=['DELETE'])
@token_required
def delete_surgery(current_user, surgery_id):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    surgery = Surgery.query.filter_by(id=surgery_id, patient_id=patient.id).first()
    if not surgery:
        return jsonify({'message': 'لم يتم العثور على العملية'}), 404
    db.session.delete(surgery)
    db.session.commit()
    return jsonify({'message': 'تم الحذف بنجاح'}), 200


# ──────────────────────────────────────────────
# الحساسية
# ──────────────────────────────────────────────
@medical_record_bp.route('/allergies', methods=['GET'])
@token_required
def get_allergies(current_user):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    allergies = Allergy.query.filter_by(patient_id=patient.id).all()
    return jsonify([a.to_dict() for a in allergies]), 200


@medical_record_bp.route('/allergies', methods=['POST'])
@token_required
def add_allergy(current_user):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    data = request.get_json(silent=True) or {}
    if not data.get('allergen'):
        return jsonify({'message': 'اسم المسبب للحساسية مطلوب'}), 400
    allergy = Allergy(
        patient_id=patient.id,
        allergen=data['allergen'],
        severity=data.get('severity'),
        reaction=data.get('reaction'),
        notes=data.get('notes'),
    )
    db.session.add(allergy)
    db.session.commit()
    return jsonify(allergy.to_dict()), 201


@medical_record_bp.route('/allergies/<int:allergy_id>', methods=['PUT'])
@token_required
def update_allergy(current_user, allergy_id):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    allergy = Allergy.query.filter_by(id=allergy_id, patient_id=patient.id).first()
    if not allergy:
        return jsonify({'message': 'لم يتم العثور على سجل الحساسية'}), 404
    data = request.get_json(silent=True) or {}
    for field in ('allergen', 'severity', 'reaction', 'notes'):
        if field in data:
            setattr(allergy, field, data[field])
    db.session.commit()
    return jsonify(allergy.to_dict()), 200


@medical_record_bp.route('/allergies/<int:allergy_id>', methods=['DELETE'])
@token_required
def delete_allergy(current_user, allergy_id):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    allergy = Allergy.query.filter_by(id=allergy_id, patient_id=patient.id).first()
    if not allergy:
        return jsonify({'message': 'لم يتم العثور على سجل الحساسية'}), 404
    db.session.delete(allergy)
    db.session.commit()
    return jsonify({'message': 'تم الحذف بنجاح'}), 200


# ──────────────────────────────────────────────
# الأدوية
# ──────────────────────────────────────────────
@medical_record_bp.route('/medications', methods=['GET'])
@token_required
def get_medications(current_user):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    expire_medications(patient.id)
    meds = Medication.query.filter_by(patient_id=patient.id).filter(Medication.in_record_filter()).order_by(Medication.start_date.desc()).all()
    return jsonify([m.to_dict() for m in meds]), 200


@medical_record_bp.route('/medications', methods=['POST'])
@token_required
def add_medication(current_user):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    data = request.get_json(silent=True) or {}
    parsed, err = _medication_payload(patient, data)
    if err:
        return jsonify({'message': err}), 400
    fields, times, reminder, days, tz_name = parsed
    med = Medication(
        patient_id=patient.id, is_active=data.get('is_active', True),
        is_completed=False,
        attachment_data=_compressed_attachment(data.get('attachment_data')),
        **fields)
    if med.end_date and med.end_date < date.today():
        med.is_active, med.is_completed, reminder = False, True, False
    db.session.add(med)
    db.session.flush()
    sync_medication_schedules(med, times or [], reminder, days=days)
    db.session.flush()
    _apply_reminder_timezone(current_user, patient, tz_name)
    refresh_medication(med)
    db.session.commit()
    return jsonify(med.to_dict()), 201


@medical_record_bp.route('/medications/bulk', methods=['POST'])
@token_required
def add_medications_bulk(current_user):
    """إضافة أدوية متعددة مرة واحدة (من القاموس أو كتابة حرة).

    الكل أو لا شيء: يُتحقق من كل دواء قبل أي حفظ، فلا تُحفظ قائمة
    ناقصة بصمت عند خطأ في عنصر واحد.
    """
    patient, err, code = _get_patient(current_user)
    if err:
        return err, code
    data = request.get_json(silent=True) or {}
    items, err = _bulk_items(data)
    if err:
        return jsonify({'message': err}), 400
    parsed_items = []
    for index, item in enumerate(items, 1):
        parsed, item_err = _medication_payload(patient, item)
        if item_err:
            return jsonify({'message': f'الدواء رقم {index}: {item_err}'}), 400
        parsed_items.append((item, parsed))
    created = []
    for item, (fields, times, reminder, days, tz_name) in parsed_items:
        med = Medication(
            patient_id=patient.id, is_active=item.get('is_active', True),
            is_completed=False,
            attachment_data=_compressed_attachment(item.get('attachment_data')),
            **fields)
        if med.end_date and med.end_date < date.today():
            med.is_active, med.is_completed, reminder = False, True, False
        db.session.add(med)
        db.session.flush()
        sync_medication_schedules(med, times or [], reminder, days=days)
        db.session.flush()
        _apply_reminder_timezone(current_user, patient, tz_name)
        refresh_medication(med)
        created.append(med)
    db.session.commit()
    return jsonify({'success': True, 'count': len(created),
                    'items': [m.to_dict() for m in created]}), 201


@medical_record_bp.route('/medications/<int:med_id>', methods=['PUT'])
@token_required
def update_medication(current_user, med_id):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    med = Medication.query.filter_by(id=med_id, patient_id=patient.id).first()
    if not med:
        return jsonify({'message': 'لم يتم العثور على الدواء'}), 404
    data = request.get_json(silent=True) or {}
    parsed, err = _medication_payload(patient, data, med)
    if err:
        return jsonify({'message': err}), 400
    fields, times, reminder, days, tz_name = parsed
    for field, value in fields.items():
        setattr(med, field, value)
    for field in ('is_active', 'is_completed'):
        if field in data:
            setattr(med, field, bool(data[field]))
    if 'attachment_data' in data:
        med.attachment_data = _compressed_attachment(data['attachment_data'])
    if med.end_date and med.end_date < date.today():
        med.is_active, med.is_completed, reminder = False, True, False
    if times is not None or 'reminder_enabled' in data or days != 'keep':
        existing = times
        if existing is None:
            from src.models.medication import MedicationSchedule
            existing = [row.time_of_day for row in MedicationSchedule.query.filter_by(
                medication_id=med.id, is_active=True).all()]
        sync_medication_schedules(med, existing, reminder, days=days)
    elif not med.is_active or med.is_completed:
        med.reminder_enabled = False
    db.session.flush()
    _apply_reminder_timezone(current_user, patient, tz_name)
    # تعديل/إيقاف: إلغاء القديم فورًا وإنشاء الصحيح.
    refresh_medication(med)
    db.session.commit()
    return jsonify(med.to_dict()), 200


@medical_record_bp.route('/medications/<int:med_id>', methods=['DELETE'])
@token_required
def delete_medication(current_user, med_id):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    med = Medication.query.filter_by(id=med_id, patient_id=patient.id).first()
    if not med:
        return jsonify({'message': 'لم يتم العثور على الدواء'}), 404
    cancel_pending(med.id)
    db.session.delete(med)
    db.session.commit()
    return jsonify({'message': 'تم الحذف بنجاح'}), 200


# ──────────────────────────────────────────────
# التطعيمات
# ──────────────────────────────────────────────
@medical_record_bp.route('/vaccinations', methods=['GET'])
@token_required
def get_vaccinations(current_user):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    vaccinations = Vaccination.query.filter_by(patient_id=patient.id).order_by(Vaccination.date_given.desc()).all()
    return jsonify([v.to_dict() for v in vaccinations]), 200


@medical_record_bp.route('/vaccinations', methods=['POST'])
@token_required
def add_vaccination(current_user):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    data = request.get_json(silent=True) or {}
    if not data.get('vaccine_name'):
        return jsonify({'message': 'اسم التطعيم مطلوب'}), 400
    vaccination = Vaccination(
        patient_id=patient.id,
        vaccine_name=data['vaccine_name'],
        disease_prevented=data.get('disease_prevented'),
        dose_number=_to_int(data.get('dose_number'), 1),
        total_doses=_to_int(data.get('total_doses')),
        date_given=_parse_date(data.get('date_given')),
        next_due_date=_parse_date(data.get('next_due_date')),
        provider=data.get('provider'),
        batch_number=data.get('batch_number'),
        administration_site=data.get('administration_site'),
        reaction=data.get('reaction'),
        notes=data.get('notes'),
        attachment_data=_compressed_attachment(data.get('attachment_data')),
    )
    db.session.add(vaccination)
    db.session.commit()
    return jsonify(vaccination.to_dict()), 201


@medical_record_bp.route('/vaccinations/bulk', methods=['POST'])
@token_required
def add_vaccinations_bulk(current_user):
    """تسجيل تطعيمات محددة من الجدول بتاريخ واحد للكل، بعد موافقة.

    التاريخ واحد خادميًا (أي تاريخ داخل عنصر يُتجاهل)، والمكرر
    (مسجل قبلًا بنفس الاسم أو مكرر داخل الطلب) يُتخطى ويُبلَّغ عنه
    بدل تسجيله مرتين.
    """
    patient, err, code = _get_patient(current_user)
    if err:
        return err, code
    data = request.get_json(silent=True) or {}
    items, err = _bulk_items(data)
    if err:
        return jsonify({'message': err}), 400
    given_date, date_err = _date_field(data, 'date_given')
    if date_err or given_date is None:
        return jsonify({'message': 'اكتب تاريخ التطعيم'}), 400
    existing = {
        (v.vaccine_name or '').strip().lower()
        for v in Vaccination.query.filter_by(patient_id=patient.id).all()}
    created, skipped, seen = [], [], set()
    for item in items:
        name = str(item.get('vaccine_name') or '').strip()
        if not name:
            return jsonify({'message': 'اسم التطعيم مطلوب لكل عنصر'}), 400
        key = name.lower()
        if key in existing or key in seen:
            skipped.append(name)
            continue
        seen.add(key)
        vaccination = Vaccination(
            patient_id=patient.id, vaccine_name=name,
            disease_prevented=item.get('disease_prevented'),
            dose_number=_to_int(item.get('dose_number'), 1),
            total_doses=_to_int(item.get('total_doses')),
            date_given=given_date,
            next_due_date=_parse_date(item.get('next_due_date')),
            provider=item.get('provider'),
            batch_number=item.get('batch_number'),
            administration_site=item.get('administration_site'),
            reaction=item.get('reaction'), notes=item.get('notes'))
        db.session.add(vaccination)
        created.append(vaccination)
    db.session.commit()
    return jsonify({'success': True, 'count': len(created),
                    'skipped': skipped,
                    'items': [v.to_dict() for v in created]}), 201


@medical_record_bp.route('/vaccinations/<int:vacc_id>', methods=['PUT'])
@token_required
def update_vaccination(current_user, vacc_id):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    vaccination = Vaccination.query.filter_by(id=vacc_id, patient_id=patient.id).first()
    if not vaccination:
        return jsonify({'message': 'لم يتم العثور على التطعيم'}), 404
    data = request.get_json(silent=True) or {}
    for field in ('vaccine_name', 'disease_prevented',
                  'provider', 'batch_number', 'administration_site', 'reaction', 'notes', 'attachment_data'):
        if field in data:
            setattr(vaccination, field, data[field])
    if 'dose_number' in data:
        vaccination.dose_number = _to_int(data['dose_number'], 1)
    if 'total_doses' in data:
        vaccination.total_doses = _to_int(data['total_doses'])
    for date_field in ('date_given', 'next_due_date'):
        if date_field in data:
            setattr(vaccination, date_field, _parse_date(data[date_field]))
    db.session.commit()
    return jsonify(vaccination.to_dict()), 200


@medical_record_bp.route('/vaccinations/<int:vacc_id>', methods=['DELETE'])
@token_required
def delete_vaccination(current_user, vacc_id):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    vaccination = Vaccination.query.filter_by(id=vacc_id, patient_id=patient.id).first()
    if not vaccination:
        return jsonify({'message': 'لم يتم العثور على التطعيم'}), 404
    db.session.delete(vaccination)
    db.session.commit()
    return jsonify({'message': 'تم الحذف بنجاح'}), 200


# ──────────────────────────────────────────────
# التحاليل المخبرية
# ──────────────────────────────────────────────
@medical_record_bp.route('/lab-tests', methods=['GET'])
@token_required
def get_lab_tests(current_user):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    tests = LabTest.query.filter_by(patient_id=patient.id).order_by(LabTest.test_date.desc()).all()
    return jsonify([t.to_dict() for t in tests]), 200


def _lab_payload(data, test=None):
    name = str(data.get('test_name') or (test.test_name if test else '')).strip()
    if not name:
        return None, 'اسم التحليل مطلوب'
    dates = {}
    for field in ('test_date', 'requested_date', 'sample_date', 'result_date'):
        value, err = _date_field(data, field)
        if err:
            return None, err
        dates[field] = value if field in data else (
            getattr(test, field) if test else None)
    # test_date القديم = تاريخ النتيجة إن وُجدت نتيجة ولم يُكتب تاريخها
    if dates['result_date'] is None and dates['test_date'] and (
            data.get('result_value') or (test and test.result_value)):
        dates['result_date'] = dates['test_date']
    err = validate_lab_dates(dates['requested_date'], dates['sample_date'],
                             dates['result_date'])
    if err:
        return None, err
    workflow = data.get('workflow_status') or (
        test.workflow_status if test else None) or (
        'completed' if (data.get('result_value') or dates['result_date'])
        else 'pending')
    if workflow not in LAB_WORKFLOW:
        return None, 'حالة التحليل يجب أن تكون: قيد الانتظار أو جارٍ التنفيذ أو مكتمل أو ملغي'
    if test is not None and workflow != (test.workflow_status or 'pending'):
        allowed = LAB_TRANSITIONS.get(test.workflow_status or 'pending', set())
        if workflow not in allowed:
            return None, 'لا يمكن نقل التحليل من حالته الحالية إلى هذه الحالة مباشرة'
    if workflow == 'completed' and not (
            data.get('result_value') or (test and test.result_value)
            or dates['result_date']):
        return None, 'التحليل المكتمل يحتاج نتيجة أو تاريخ نتيجة — أو اختر «قيد الانتظار»'
    result_status = data.get('status') or (test.status if test else 'normal')
    if result_status not in ('normal', 'abnormal', 'critical'):
        return None, 'تقييم النتيجة يجب أن يكون: طبيعي أو غير طبيعي أو حرج'
    fields = {'test_name': name, 'workflow_status': workflow,
              'status': result_status, **dates}
    for field in ('test_category', 'lab_name', 'ordering_doctor',
                  'result_value', 'unit', 'reference_range',
                  'interpretation', 'notes'):
        if field in data:
            value = data[field]
            fields[field] = str(value).strip() or None if isinstance(value, str) else value
        elif test is None:
            fields[field] = None
    return fields, None


@medical_record_bp.route('/lab-tests', methods=['POST'])
@token_required
def add_lab_test(current_user):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    data = request.get_json(silent=True) or {}
    fields, err = _lab_payload(data)
    if err:
        return jsonify({'message': err}), 400
    test = LabTest(patient_id=patient.id,
                   attachment_data=_compressed_attachment(data.get('attachment_data')),
                   status_history='[]', **fields)
    db.session.add(test)
    db.session.flush()
    append_lab_history(test, current_user.id, {
        'workflow_status': [None, test.workflow_status],
        'requested_date': [None, fields['requested_date'].isoformat() if fields['requested_date'] else None],
        'sample_date': [None, fields['sample_date'].isoformat() if fields['sample_date'] else None],
        'result_date': [None, fields['result_date'].isoformat() if fields['result_date'] else None],
    })
    db.session.commit()
    blood_type_val = data.get('result_value', '') or ''
    if blood_type_val and any(k in data.get('test_name', '').lower() for k in ('blood type', 'فصيلة', 'blood group', 'abo')):
        for bt in ['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-']:
            if bt.lower() in blood_type_val.lower() or bt in blood_type_val:
                patient.blood_type = bt
                db.session.commit()
                break
    return jsonify(test.to_dict()), 201


@medical_record_bp.route('/lab-tests/bulk', methods=['POST'])
@token_required
def add_lab_tests_bulk(current_user):
    """إضافة تحاليل متعددة من القاموس مرة واحدة، بنتيجة لكل تحليل.

    الكل أو لا شيء مثل الأدوية: تحقق كامل قبل أي حفظ.
    """
    patient, err, code = _get_patient(current_user)
    if err:
        return err, code
    data = request.get_json(silent=True) or {}
    items, err = _bulk_items(data)
    if err:
        return jsonify({'message': err}), 400
    parsed_items = []
    for index, item in enumerate(items, 1):
        fields, item_err = _lab_payload(item)
        if item_err:
            return jsonify({'message': f'التحليل رقم {index}: {item_err}'}), 400
        parsed_items.append((item, fields))
    created = []
    for item, fields in parsed_items:
        test = LabTest(
            patient_id=patient.id,
            attachment_data=_compressed_attachment(item.get('attachment_data')),
            status_history='[]', **fields)
        db.session.add(test)
        db.session.flush()
        append_lab_history(test, current_user.id, {
            'workflow_status': [None, test.workflow_status],
            'requested_date': [None, fields['requested_date'].isoformat()
                               if fields['requested_date'] else None],
            'sample_date': [None, fields['sample_date'].isoformat()
                            if fields['sample_date'] else None],
            'result_date': [None, fields['result_date'].isoformat()
                            if fields['result_date'] else None],
        })
        created.append(test)
        # فصيلة الدم من نتيجتها كما في الإضافة المفردة تمامًا.
        value = str(item.get('result_value') or '')
        if value and any(k in str(item.get('test_name') or '').lower()
                         for k in ('blood type', 'فصيلة', 'blood group', 'abo')):
            for bt in ['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-']:
                if bt.lower() in value.lower() or bt in value:
                    patient.blood_type = bt
                    break
    db.session.commit()
    return jsonify({'success': True, 'count': len(created),
                    'items': [t.to_dict() for t in created]}), 201


@medical_record_bp.route('/lab-tests/<int:test_id>', methods=['PUT'])
@token_required
def update_lab_test(current_user, test_id):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    test = LabTest.query.filter_by(id=test_id, patient_id=patient.id).first()
    if not test:
        return jsonify({'message': 'لم يتم العثور على التحليل'}), 404
    data = request.get_json(silent=True) or {}
    fields, err = _lab_payload(data, test)
    if err:
        return jsonify({'message': err}), 400
    changes = {}
    for field, value in fields.items():
        old = getattr(test, field)
        if old != value:
            changes[field] = [
                old.isoformat() if hasattr(old, 'isoformat') else old,
                value.isoformat() if hasattr(value, 'isoformat') else value]
            setattr(test, field, value)
    if 'attachment_data' in data:
        test.attachment_data = _compressed_attachment(data['attachment_data'])
    append_lab_history(test, current_user.id, changes)
    db.session.commit()
    return jsonify(test.to_dict()), 200


@medical_record_bp.route('/lab-tests/<int:test_id>', methods=['DELETE'])
@token_required
def delete_lab_test(current_user, test_id):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    test = LabTest.query.filter_by(id=test_id, patient_id=patient.id).first()
    if not test:
        return jsonify({'message': 'لم يتم العثور على التحليل'}), 404
    db.session.delete(test)
    db.session.commit()
    return jsonify({'message': 'تم الحذف بنجاح'}), 200


# ──────────────────────────────────────────────
# الأشعة والتصوير الطبي
# ──────────────────────────────────────────────
@medical_record_bp.route('/radiology', methods=['GET'])
@token_required
def get_radiology(current_user):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    scans = Radiology.query.filter_by(patient_id=patient.id).order_by(Radiology.scan_date.desc()).all()
    return jsonify([r.to_dict() for r in scans]), 200


@medical_record_bp.route('/radiology', methods=['POST'])
@token_required
def add_radiology(current_user):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    data = request.get_json(silent=True) or {}
    if not data.get('scan_type') or not data.get('body_part'):
        return jsonify({'message': 'نوع الأشعة والجزء المصوَّر مطلوبان'}), 400
    scan = Radiology(
        patient_id=patient.id,
        scan_type=data['scan_type'],
        body_part=data['body_part'],
        scan_date=_parse_date(data.get('scan_date')),
        facility=data.get('facility'),
        radiologist=data.get('radiologist'),
        ordering_doctor=data.get('ordering_doctor'),
        reason=data.get('reason'),
        findings=data.get('findings'),
        impression=data.get('impression'),
        recommendation=data.get('recommendation'),
        notes=data.get('notes'),
        attachment_data=_compressed_attachment(data.get('attachment_data')),
        report_data=data.get('report_data'),
    )
    db.session.add(scan)
    db.session.commit()
    return jsonify(scan.to_dict()), 201


@medical_record_bp.route('/radiology/<int:scan_id>', methods=['PUT'])
@token_required
def update_radiology(current_user, scan_id):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    scan = Radiology.query.filter_by(id=scan_id, patient_id=patient.id).first()
    if not scan:
        return jsonify({'message': 'لم يتم العثور على الأشعة'}), 404
    data = request.get_json(silent=True) or {}
    for field in ('scan_type', 'body_part', 'facility', 'radiologist', 'ordering_doctor',
                  'reason', 'findings', 'impression', 'recommendation', 'notes',
                  'attachment_data', 'report_data'):
        if field in data:
            setattr(scan, field, data[field])
    if 'scan_date' in data:
        scan.scan_date = _parse_date(data['scan_date'])
    db.session.commit()
    return jsonify(scan.to_dict()), 200


@medical_record_bp.route('/radiology/<int:scan_id>', methods=['DELETE'])
@token_required
def delete_radiology(current_user, scan_id):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    scan = Radiology.query.filter_by(id=scan_id, patient_id=patient.id).first()
    if not scan:
        return jsonify({'message': 'لم يتم العثور على الأشعة'}), 404
    db.session.delete(scan)
    db.session.commit()
    return jsonify({'message': 'تم الحذف بنجاح'}), 200


# ──────────────────────────────────────────────
# التاريخ المرضي
# ──────────────────────────────────────────────
@medical_record_bp.route('/history', methods=['GET'])
@token_required
def get_medical_history(current_user):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    history = MedicalHistory.query.filter_by(patient_id=patient.id).first()
    return jsonify(history.to_dict() if history else {'family_history': []}), 200


@medical_record_bp.route('/history', methods=['PUT'])
@token_required
def upsert_medical_history(current_user):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    data = request.get_json(silent=True) or {}
    history = MedicalHistory.query.filter_by(patient_id=patient.id).first()
    if not history:
        history = MedicalHistory(patient_id=patient.id)
        db.session.add(history)
    for field in ('smoking_status', 'smoking_years', 'alcohol_use', 'physical_activity',
                  'diet_type', 'family_history', 'chronic_conditions', 'genetic_conditions', 'general_notes'):
        if field in data:
            setattr(history, field, data[field])
    db.session.commit()
    return jsonify(history.to_dict()), 200


# ──────────────────────────────────────────────
# بيانات المريض الحيوية (وزن، طول، فصيلة الدم)
# ──────────────────────────────────────────────
@medical_record_bp.route('/patient-profile', methods=['GET'])
@token_required
def get_patient_profile(current_user):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    # مزامنة تلقائية مع ملف فرد الأسرة المرتبط بموافقة صاحب الحساب
    from src.services.family_sync import auto_sync_for_patient
    auto_sync_for_patient(patient.id)
    allergies = [a.to_dict() for a in Allergy.query.filter_by(patient_id=patient.id).all()]
    return jsonify({
        'id': patient.id,
        'first_name': patient.first_name,
        'last_name': patient.last_name,
        'date_of_birth': patient.date_of_birth.isoformat() if patient.date_of_birth else None,
        'dob_needs_confirmation': bool(patient.dob_needs_confirmation) or not patient.date_of_birth,
        'age': calc_age(patient.date_of_birth),
        'gender': patient.gender,
        'blood_type': patient.blood_type,
        'height': patient.height,
        'weight': patient.weight,
        **bmi_info(patient.height, patient.weight, calc_age(patient.date_of_birth)),
        'phone': patient.phone,
        'address': patient.address,
        'allergies': allergies,
    }), 200


@medical_record_bp.route('/patient-vitals', methods=['PUT'])
@token_required
def update_patient_vitals(current_user):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    data = request.get_json(silent=True) or {}
    for kind in ('height', 'weight'):
        if kind in data:
            value, err = parse_body_measure(data.get(kind), kind)
            if err:
                return jsonify({'message': err}), 400
            setattr(patient, kind, value)
    if 'blood_type' in data and data['blood_type']:
        patient.blood_type = data['blood_type']
    if 'date_of_birth' in data and data['date_of_birth']:
        dob, dob_error = parse_dob(data['date_of_birth'])
        if dob_error or dob is None:
            return jsonify({'message': dob_error or 'اكتب تاريخ ميلادك لتصحيحه'}), 400
        patient.date_of_birth = dob
        patient.dob_needs_confirmation = False
    if 'phone' in data and data['phone']:
        phone = str(data['phone']).replace(' ', '').replace('-', '')
        if not (phone.lstrip('+').isdigit() and 8 <= len(phone.lstrip('+')) <= 15):
            return jsonify({'message': 'رقم الهاتف غير صالح'}), 400
        patient.phone = phone
    if 'address' in data and data['address'] is not None:
        patient.address = str(data['address']).strip()[:500]
    db.session.commit()
    return jsonify({'height': patient.height, 'weight': patient.weight,
                    **bmi_info(patient.height, patient.weight, calc_age(patient.date_of_birth)),
                    'blood_type': patient.blood_type,
                    'phone': patient.phone, 'address': patient.address,
                    'date_of_birth': patient.date_of_birth.isoformat() if patient.date_of_birth else None}), 200



def _visit_logs_of(patient_id):
    from src.services.visit_log_sync import sync_visit_log
    sync_visit_log(patient_id=patient_id)
    return [r.to_dict() for r in VisitLog.query.filter_by(
        patient_id=patient_id).order_by(
        VisitLog.visit_date.desc(), VisitLog.created_at.desc()).all()]


def _vital_signs_of(patient_id):
    ensure_vital_signs_table()
    return [r.to_dict() for r in VitalSignsReading.query.filter_by(
        patient_id=patient_id).order_by(
        VitalSignsReading.reading_date.desc(),
        VitalSignsReading.created_at.desc()).all()]


# ──────────────────────────────────────────────
# تقرير طبي شامل (JSON)
# ──────────────────────────────────────────────
@medical_record_bp.route('/report', methods=['GET'])
@token_required
def get_medical_report(current_user):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    expire_medications(patient.id)
    allergies = [a.to_dict() for a in Allergy.query.filter_by(patient_id=patient.id).all()]
    diseases = [d.to_dict() for d in Disease.query.filter_by(patient_id=patient.id).all()]
    medications = [m.to_dict() for m in Medication.query.filter_by(patient_id=patient.id, is_active=True).filter(Medication.in_record_filter()).all()]
    vaccinations = [v.to_dict() for v in Vaccination.query.filter_by(patient_id=patient.id).all()]
    lab_tests = [l.to_dict() for l in LabTest.query.filter_by(patient_id=patient.id).order_by(LabTest.test_date.desc()).limit(20).all()]
    radiology = [r.to_dict() for r in Radiology.query.filter_by(patient_id=patient.id).order_by(Radiology.scan_date.desc()).limit(10).all()]
    history = MedicalHistory.query.filter_by(patient_id=patient.id).first()
    from datetime import date as dt_date
    today = dt_date.today()
    from src.services.age import calc_age
    age = calc_age(patient.date_of_birth, today)
    return jsonify({
        'generated_at': datetime.utcnow().isoformat(),
        'patient': {
            'name': f'{patient.first_name} {patient.last_name}',
            'date_of_birth': patient.date_of_birth.isoformat() if patient.date_of_birth else None,
            'age': age,
            'gender': patient.gender,
            'blood_type': patient.blood_type,
            'height': patient.height,
            'weight': patient.weight,
            **bmi_info(patient.height, patient.weight, age),
            'phone': patient.phone,
            'address': patient.address,
            'emergency_contact_name': patient.emergency_contact_name,
            'emergency_contact_phone': patient.emergency_contact_phone,
        },
        'allergies': allergies,
        'active_diseases': [d for d in diseases if d.get('status') in ('active', 'chronic')],
        'current_medications': medications,
        'vaccinations': vaccinations,
        'recent_lab_tests': lab_tests,
        'recent_radiology': radiology,
        'surgeries': [s.to_dict() for s in Surgery.query.filter_by(patient_id=patient.id).order_by(Surgery.surgery_date.desc()).all()],
        'medical_history': history.to_dict() if history else {},
        'diseases': diseases,
        'vital_signs': _vital_signs_of(patient.id),
        'visit_log': _visit_logs_of(patient.id),
        'blood_gas': [r.to_dict() for r in BloodGasReading.query.filter_by(
            patient_id=patient.id).order_by(BloodGasReading.reading_date.desc()).all()],
        'ecg_records': [r.to_dict() for r in ECGRecord.query.filter_by(
            patient_id=patient.id).order_by(ECGRecord.ecg_date.desc()).all()],
    }), 200


# ──────────────────────────────────────────────
# الملخص السريري الشامل (Patient Clinical Summary)
# ──────────────────────────────────────────────
@medical_record_bp.route('/clinical-summary', methods=['GET'])
@token_required
def get_clinical_summary(current_user):
    """
    ملخص سريري شامل يشمل:
    - بيانات المريض
    - الأمراض والتاريخ الجراحي والحساسية
    - الأدوية الحالية
    - التحاليل المكتملة فقط (لها نتائج)
    - الأشعة المكتملة فقط (لها تقارير)
    - زيارات الطبيب المكتملة (مع بيانات الطبيب)
    """
    from src.models.appointment import Appointment
    from src.models.doctor import Doctor
    from datetime import date as dt_date

    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404

    # ── حساب العمر ──
    today = dt_date.today()
    from src.services.age import calc_age
    age = calc_age(patient.date_of_birth, today)

    # ── التحاليل المكتملة فقط (لها قيمة نتيجة) ──
    completed_labs = LabTest.query.filter(
        LabTest.patient_id == patient.id,
        LabTest.result_value.isnot(None),
        LabTest.result_value != ''
    ).order_by(LabTest.test_date.asc()).all()

    # ── الأشعة المكتملة فقط (لها نتائج أو تقرير — وليست فارغة) ──
    completed_radiology = Radiology.query.filter(
        Radiology.patient_id == patient.id,
        db.or_(
            db.and_(Radiology.findings.isnot(None), Radiology.findings != ''),
            db.and_(Radiology.impression.isnot(None), Radiology.impression != ''),
            db.and_(Radiology.report_data.isnot(None), Radiology.report_data != '')
        )
    ).order_by(Radiology.scan_date.asc()).all()

    # ── زيارات الطبيب المكتملة ──
    completed_visits = Appointment.query.filter_by(
        patient_id=patient.id,
        status='completed'
    ).order_by(Appointment.appointment_date.asc()).all()

    visits_data = []
    for appt in completed_visits:
        doc = db.session.get(Doctor, appt.doctor_id)
        d = appt.to_dict()
        d['doctor'] = {
            'id': doc.id,
            'name': f"د. {doc.first_name} {doc.last_name}",
            'specialization': doc.specialization,
            'clinic_name': doc.clinic_name,
        } if doc else None
        visits_data.append(d)

    expire_medications(patient.id)
    # ── الأدوية الحالية (نشطة) ──
    current_meds = Medication.query.filter_by(
        patient_id=patient.id,
        is_active=True
    ).filter(Medication.in_record_filter()).order_by(Medication.start_date.desc()).all()

    patient_dict = patient.to_dict()
    patient_dict['age'] = age

    return jsonify({
        'patient': patient_dict,
        'diseases': [d.to_dict() for d in Disease.query.filter_by(patient_id=patient.id).order_by(Disease.diagnosis_date.desc()).all()],
        'surgeries': [s.to_dict() for s in Surgery.query.filter_by(patient_id=patient.id).order_by(Surgery.surgery_date.desc()).all()],
        'allergies': [a.to_dict() for a in Allergy.query.filter_by(patient_id=patient.id).all()],
        'current_medications': [m.to_dict() for m in current_meds],
        'lab_tests': [l.to_dict() for l in completed_labs],
        'radiology': [r.to_dict() for r in completed_radiology],
        'visits': visits_data,
        'vaccinations': [v.to_dict() for v in Vaccination.query.filter_by(patient_id=patient.id).all()],
        'vital_signs': _vital_signs_of(patient.id),
        'blood_gas': [r.to_dict() for r in BloodGasReading.query.filter_by(
            patient_id=patient.id).order_by(BloodGasReading.reading_date.desc()).all()],
        'ecg_records': [r.to_dict() for r in ECGRecord.query.filter_by(
            patient_id=patient.id).order_by(ECGRecord.ecg_date.desc()).all()],
        'visit_log': _visit_logs_of(patient.id),
        'medical_history': (lambda h: h.to_dict() if h else {})(
            MedicalHistory.query.filter_by(patient_id=patient.id).first()),
    }), 200


# ──────────────────────────────────────────────
# غازات الدم (ABG)
# ──────────────────────────────────────────────
@medical_record_bp.route('/blood-gas', methods=['GET'])
@token_required
def get_blood_gas(current_user):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    readings = BloodGasReading.query.filter_by(patient_id=patient.id).order_by(
        BloodGasReading.reading_date.desc(), BloodGasReading.created_at.desc()).all()
    return jsonify([r.to_dict() for r in readings]), 200


@medical_record_bp.route('/blood-gas', methods=['POST'])
@token_required
def add_blood_gas(current_user):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    data = request.get_json(silent=True) or {}
    reading = BloodGasReading(
        patient_id=patient.id,
        reading_date=_parse_date(data.get('reading_date')),
        reading_time=data.get('reading_time'),
        mode=data.get('mode'),
        ph=data.get('ph'),
        pco2=data.get('pco2'),
        hco3=data.get('hco3'),
        o2=data.get('o2'),
        spo2=data.get('spo2'),
        k=data.get('k'),
        lactate=data.get('lactate'),
        notes=data.get('notes'),
        attachment_data=_compressed_attachment(data.get('attachment_data')),
    )
    db.session.add(reading)
    db.session.commit()
    return jsonify(reading.to_dict()), 201


@medical_record_bp.route('/blood-gas/<int:rid>', methods=['PUT'])
@token_required
def update_blood_gas(current_user, rid):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    reading = BloodGasReading.query.filter_by(id=rid, patient_id=patient.id).first()
    if not reading:
        return jsonify({'message': 'لم يتم العثور على القراءة'}), 404
    data = request.get_json(silent=True) or {}
    for f in ('reading_time', 'mode', 'ph', 'pco2', 'hco3', 'o2', 'spo2', 'k', 'lactate', 'notes', 'attachment_data'):
        if f in data:
            setattr(reading, f, data[f])
    if 'reading_date' in data:
        reading.reading_date = _parse_date(data['reading_date'])
    db.session.commit()
    return jsonify(reading.to_dict()), 200


@medical_record_bp.route('/blood-gas/<int:rid>', methods=['DELETE'])
@token_required
def delete_blood_gas(current_user, rid):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    reading = BloodGasReading.query.filter_by(id=rid, patient_id=patient.id).first()
    if not reading:
        return jsonify({'message': 'لم يتم العثور على القراءة'}), 404
    db.session.delete(reading)
    db.session.commit()
    return jsonify({'message': 'تم الحذف'}), 200



# ──────────────────────────────────────────────
# العلامات الحيوية (سطر واحد للقراءة)
# ──────────────────────────────────────────────
_VITAL_FIELDS = ('reading_time', 'temperature', 'heart_rate', 'respiratory_rate',
                 'blood_pressure', 'spo2', 'blood_sugar', 'notes')


@medical_record_bp.route('/vital-signs', methods=['GET'])
@token_required
def get_vital_signs(current_user):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    ensure_vital_signs_table()
    rows = VitalSignsReading.query.filter_by(patient_id=patient.id).order_by(
        VitalSignsReading.reading_date.desc(), VitalSignsReading.created_at.desc()).all()
    return jsonify([r.to_dict() for r in rows]), 200


@medical_record_bp.route('/vital-signs', methods=['POST'])
@token_required
def add_vital_signs(current_user):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    ensure_vital_signs_table()
    data = request.get_json(silent=True) or {}
    row = VitalSignsReading(
        patient_id=patient.id,
        reading_date=_parse_date(data.get('reading_date')),
        attachment_data=_compressed_attachment(data.get('attachment_data')),
        **{f: data.get(f) for f in _VITAL_FIELDS},
    )
    db.session.add(row)
    db.session.commit()
    return jsonify(row.to_dict()), 201


@medical_record_bp.route('/vital-signs/<int:rid>', methods=['PUT'])
@token_required
def update_vital_signs(current_user, rid):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    ensure_vital_signs_table()
    row = VitalSignsReading.query.filter_by(id=rid, patient_id=patient.id).first()
    if not row:
        return jsonify({'message': 'لم يتم العثور على القراءة'}), 404
    data = request.get_json(silent=True) or {}
    for f in _VITAL_FIELDS:
        if f in data:
            setattr(row, f, data[f])
    if 'attachment_data' in data:
        row.attachment_data = _compressed_attachment(data['attachment_data'])
    if 'reading_date' in data:
        row.reading_date = _parse_date(data['reading_date'])
    db.session.commit()
    return jsonify(row.to_dict()), 200


@medical_record_bp.route('/vital-signs/<int:rid>', methods=['DELETE'])
@token_required
def delete_vital_signs(current_user, rid):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    ensure_vital_signs_table()
    row = VitalSignsReading.query.filter_by(id=rid, patient_id=patient.id).first()
    if not row:
        return jsonify({'message': 'لم يتم العثور على القراءة'}), 404
    db.session.delete(row)
    db.session.commit()
    return jsonify({'message': 'تم الحذف'}), 200


# ──────────────────────────────────────────────
# سجل الزيارات (طبيب/فحص)
# ──────────────────────────────────────────────
_VISIT_FIELDS = ('visit_time', 'provider', 'place', 'reason', 'result_notes')


@medical_record_bp.route('/visit-log', methods=['GET'])
@token_required
def get_visit_log(current_user):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    return jsonify(_visit_logs_of(patient.id)), 200


@medical_record_bp.route('/visit-log', methods=['POST'])
@token_required
def add_visit_log(current_user):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    ensure_visit_logs_table()
    data = request.get_json(silent=True) or {}
    row = VisitLog(
        patient_id=patient.id,
        visit_date=_parse_date(data.get('visit_date')),
        follow_up_date=_parse_date(data.get('follow_up_date')),
        attachment_data=_compressed_attachment(data.get('attachment_data')),
        **{f: data.get(f) for f in _VISIT_FIELDS},
    )
    db.session.add(row)
    db.session.commit()
    return jsonify(row.to_dict()), 201


@medical_record_bp.route('/visit-log/<int:rid>', methods=['PUT'])
@token_required
def update_visit_log(current_user, rid):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    ensure_visit_logs_table()
    row = VisitLog.query.filter_by(id=rid, patient_id=patient.id).first()
    if not row:
        return jsonify({'message': 'لم يتم العثور على الزيارة'}), 404
    data = request.get_json(silent=True) or {}
    for f in _VISIT_FIELDS:
        if f in data:
            setattr(row, f, data[f])
    if 'attachment_data' in data:
        row.attachment_data = _compressed_attachment(data['attachment_data'])
    if 'visit_date' in data:
        row.visit_date = _parse_date(data['visit_date'])
    if 'follow_up_date' in data:
        row.follow_up_date = _parse_date(data['follow_up_date'])
    db.session.commit()
    return jsonify(row.to_dict()), 200


@medical_record_bp.route('/visit-log/<int:rid>', methods=['DELETE'])
@token_required
def delete_visit_log(current_user, rid):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    ensure_visit_logs_table()
    row = VisitLog.query.filter_by(id=rid, patient_id=patient.id).first()
    if not row:
        return jsonify({'message': 'لم يتم العثور على الزيارة'}), 404
    db.session.delete(row)
    db.session.commit()
    return jsonify({'message': 'تم الحذف'}), 200

# ──────────────────────────────────────────────
# رسومات القلب (ECG)
# ──────────────────────────────────────────────
@medical_record_bp.route('/ecg', methods=['GET'])
@token_required
def get_ecg(current_user):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    records = ECGRecord.query.filter_by(patient_id=patient.id).order_by(ECGRecord.ecg_date.desc()).all()
    return jsonify([r.to_dict() for r in records]), 200


@medical_record_bp.route('/ecg', methods=['POST'])
@token_required
def add_ecg(current_user):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    data = request.get_json(silent=True) or {}
    record = ECGRecord(
        patient_id=patient.id,
        ecg_date=_parse_date(data.get('ecg_date')),
        facility=data.get('facility'),
        ordering_doctor=data.get('ordering_doctor'),
        findings=data.get('findings'),
        notes=data.get('notes'),
        attachment_data=_compressed_attachment(data.get('attachment_data')),
    )
    db.session.add(record)
    db.session.commit()
    return jsonify(record.to_dict()), 201


@medical_record_bp.route('/ecg/<int:rid>', methods=['PUT'])
@token_required
def update_ecg(current_user, rid):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    record = ECGRecord.query.filter_by(id=rid, patient_id=patient.id).first()
    if not record:
        return jsonify({'message': 'لم يتم العثور على السجل'}), 404
    data = request.get_json(silent=True) or {}
    for f in ('facility', 'ordering_doctor', 'findings', 'notes', 'attachment_data'):
        if f in data:
            setattr(record, f, data[f])
    if 'ecg_date' in data:
        record.ecg_date = _parse_date(data['ecg_date'])
    db.session.commit()
    return jsonify(record.to_dict()), 200


@medical_record_bp.route('/ecg/<int:rid>', methods=['DELETE'])
@token_required
def delete_ecg(current_user, rid):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404
    record = ECGRecord.query.filter_by(id=rid, patient_id=patient.id).first()
    if not record:
        return jsonify({'message': 'لم يتم العثور على السجل'}), 404
    db.session.delete(record)
    db.session.commit()
    return jsonify({'message': 'تم الحذف'}), 200


# ──────────────────────────────────────────────
# تقرير طبي عام (public - للـ QR code)
# ──────────────────────────────────────────────
@medical_record_bp.route('/public/<string:token>', methods=['GET'])
def get_public_report(token):
    """الملف الطبي الشامل للقراءة فقط عبر رمز كارت الطوارئ القابل للإلغاء/التجديد.

    الملغي والغلط يرجعان نفس الرسالة الآمنة من غير أي بيانات، ولا
    تخرج معرفات داخلية أو رقم قومي أو عنوان.
    """
    from src.services.emergency_share import find_share_by_token
    row = find_share_by_token(token)
    if row is None:
        return jsonify({'message': 'هذا الرابط غير صالح أو تم إلغاؤه'}), 404
    patient = db.session.get(Patient, row.patient_id)
    if patient is None:
        return jsonify({'message': 'هذا الرابط غير صالح أو تم إلغاؤه'}), 404

    def clean(rows):
        """سجلات كاملة بمرفقاتها، بلا معرفات داخلية."""
        out = []
        for r in rows:
            d = r.to_dict()
            for k in ('id', 'patient_id', 'family_member_id'):
                d.pop(k, None)
            out.append(d)
        return out

    allergies = Allergy.query.filter_by(patient_id=patient.id).all()
    diseases = Disease.query.filter_by(patient_id=patient.id).order_by(
        Disease.diagnosis_date.desc()).all()
    medications = Medication.query.filter_by(
        patient_id=patient.id, is_active=True).filter(Medication.in_record_filter()).all()
    history = MedicalHistory.query.filter_by(patient_id=patient.id).first()
    from src.services.age import calc_age
    age = calc_age(patient.date_of_birth)
    return jsonify({
        'patient': {
            'name': f"{patient.first_name} {patient.last_name}",
            'age': age,
            'date_of_birth': patient.date_of_birth.isoformat() if patient.date_of_birth else None,
            'gender': getattr(patient, 'gender', None),
            'blood_type': patient.blood_type or '—',
            'height': patient.height,
            'weight': patient.weight,
            **bmi_info(patient.height, patient.weight, age),
            'phone': patient.phone,
            'emergency_contact_name': patient.emergency_contact_name or '—',
            'emergency_contact_phone': patient.emergency_contact_phone or '—',
        },
        'allergies': clean(allergies),
        'diseases': clean(diseases),
        'active_diseases': clean([d for d in diseases if d.status in ('active', 'chronic')]),
        'surgeries': clean(Surgery.query.filter_by(patient_id=patient.id).order_by(
            Surgery.surgery_date.desc()).all()),
        'current_medications': clean(medications),
        'vaccinations': clean(Vaccination.query.filter_by(patient_id=patient.id).all()),
        'lab_tests': clean(LabTest.query.filter_by(patient_id=patient.id).order_by(
            LabTest.test_date.desc()).all()),
        'recent_lab_tests': clean(LabTest.query.filter_by(patient_id=patient.id).order_by(
            LabTest.test_date.desc()).all()),
        'radiology': clean(Radiology.query.filter_by(patient_id=patient.id).order_by(
            Radiology.scan_date.desc()).all()),
        'recent_radiology': clean(Radiology.query.filter_by(patient_id=patient.id).order_by(
            Radiology.scan_date.desc()).all()),
        'vital_signs': [{k: v for k, v in r.items()
                         if k not in ('id', 'patient_id', 'family_member_id')}
                        for r in _vital_signs_of(patient.id)],
        'visit_log': [{k: v for k, v in r.items()
                       if k not in ('id', 'patient_id', 'family_member_id', 'appointment_id')}
                      for r in _visit_logs_of(patient.id)],
        'blood_gas': clean(BloodGasReading.query.filter_by(patient_id=patient.id).order_by(
            BloodGasReading.reading_date.desc()).all()),
        'ecg_records': clean(ECGRecord.query.filter_by(patient_id=patient.id).order_by(
            ECGRecord.ecg_date.desc()).all()),
        'medical_history': ({k: v for k, v in history.to_dict().items()
                             if k not in ('id', 'patient_id')} if history else {}),
        'summary': (
            f"فصيلة الدم: {patient.blood_type or 'غير مسجلة'} — "
            f"الحساسية: {', '.join(a.allergen for a in allergies) or 'لا يوجد مسجل'} — "
            f"الأمراض المزمنة: {', '.join(d.name for d in diseases if d.status in ('active', 'chronic')) or 'لا يوجد مسجل'} — "
            f"الأدوية الحالية: {', '.join(m.name for m in medications) or 'لا يوجد مسجل'}"
        ),
        'full_record': True,
        'read_only': True,
    }), 200


@medical_record_bp.route('/public-token', methods=['GET'])
@token_required
def get_public_token(current_user):
    """رمز مشاركة المريض نفسه الحالي (نفس رمز كارت الطوارئ)."""
    from src.services.emergency_share import (
        current_token, get_or_create_share, share_state)
    patient, err, code = _get_patient(current_user)
    if err:
        return err, code
    row = get_or_create_share(patient.id)
    state = share_state(row)
    token = current_token(row)
    if not token:
        message = ('انتهت صلاحية رمز QR — مدّد الصلاحية من بطاقة الطوارئ'
                   if state['expired']
                   else 'مشاركة الملف ملغاة من إعداداتك')
        return jsonify({'message': message, **state}), 200
    public_url = f"{request.host_url.rstrip('/')}/public-record/{token}"
    # صورة QR تُولّد على خادمنا — الرابط لا يخرج لأي خدمة خارجية.
    from src.services.qr_image import qr_png_base64
    return jsonify({
        'token': token,
        **state,
        'public_url': public_url,
        'qr_base64': qr_png_base64(public_url),
    }), 200


@medical_record_bp.route('/visits/<int:appointment_id>', methods=['GET'])
@token_required
def get_visit_encounter(current_user, appointment_id):
    """تفاصيل الزيارة الكاملة (Encounter) عند النقر على زيارة محددة."""
    from src.models.appointment import Appointment
    from src.models.doctor import Doctor
    from src.models.patient import MedicalRecord
    from datetime import timedelta

    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'message': 'لم يتم العثور على ملف المريض'}), 404

    appt = Appointment.query.filter_by(id=appointment_id, patient_id=patient.id).first()
    if not appt:
        return jsonify({'message': 'لم يتم العثور على الموعد'}), 404

    doc = db.session.get(Doctor, appt.doctor_id)

    # ── البحث عن السجل الطبي المرتبط (أقرب تاريخ) ──
    medical_record = None
    if doc and appt.appointment_date:
        appt_date = appt.appointment_date
        medical_record = MedicalRecord.query.filter(
            MedicalRecord.patient_id == patient.id,
            MedicalRecord.doctor_id == appt.doctor_id,
            MedicalRecord.visit_date >= appt_date - timedelta(days=2),
            MedicalRecord.visit_date <= appt_date + timedelta(days=2),
        ).order_by(MedicalRecord.visit_date.asc()).first()

    result = appt.to_dict()
    result['doctor'] = {
        'id': doc.id,
        'name': f"د. {doc.first_name} {doc.last_name}",
        'specialization': doc.specialization,
        'sub_specialization': doc.sub_specialization,
        'clinic_name': doc.clinic_name,
        'hospital_affiliation': doc.hospital_affiliation,
        'license_number': doc.license_number,
    } if doc else None
    result['medical_record'] = medical_record.to_dict() if medical_record else None

    return jsonify(result), 200
