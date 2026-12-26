"""
مسارات متابعة الأدوية — Sprint X Enhancement
يشمل: الاستيراد من الوصفة، إحصائيات الالتزام، إشعار الطبيب عند تكرار التفويت.
"""

from datetime import datetime, date, time, timedelta, timezone
import hmac
import json
import os
import re

from flask import Blueprint, Response, request, jsonify
from src.routes.auth import token_required
from src.models.user import db
from src.models.medication import Medication, MedicationSchedule, MedicationLog
from src.models.patient import Patient
from src.models.notification import Notification
from src.services.record_batch2 import (
    expire_medications, parse_schedule_times, sync_medication_schedules,
    validate_medication_dates)
from src.services.medication_reminders import (
    build_medication_ics, cancel_pending, dispatch_due, get_settings,
    on_dose_logged, parse_reminder_days, refresh_medication,
    refresh_patient_medications, user_timezone, valid_timezone)

medication_bp = Blueprint('medication', __name__, url_prefix='/api/medications')


# ─────────────────────────────────────────
# مساعدات
# ─────────────────────────────────────────

def _notify_user(user_id, title, message, ref_type='medication', ref_id=None):
    db.session.add(Notification(
        user_id=user_id,
        title=title,
        message=message,
        type=ref_type,
        reference_id=ref_id,
        reference_type=ref_type,
    ))


def _reminder_inputs(data):
    """(days|'keep', tz_name|None, error): أيام محددة ومنطقة زمنية
    من طلب إضافة/تعديل دواء. غياب الحقل = إبقاء الحالي."""
    days = 'keep'
    if 'reminder_days' in data:
        days, error = parse_reminder_days(data.get('reminder_days'))
        if error:
            return None, None, error
    tz_name = None
    if data.get('timezone'):
        tz_name = valid_timezone(data.get('timezone'))
        if not tz_name:
            return None, None, 'المنطقة الزمنية غير صالحة'
    return days, tz_name, None


def _apply_timezone(current_user, patient, tz_name):
    """حفظ منطقة المستخدم؛ تغييرها يعيد جدولة كل أدويته بمواعيد UTC
    الصحيحة ويلغي القديمة."""
    if not tz_name:
        return
    settings = get_settings(current_user.id, create=True)
    if settings.timezone != tz_name:
        settings.timezone = tz_name
        db.session.flush()
        refresh_patient_medications(patient.id)


def _duration_days(duration_text):
    """أيام مدة الوصفة من نصها الحر («7 أيام»، «أسبوعين»، «شهر»،
    «2 weeks») — None إن لم تُفهم، بلا اختراع مدة."""
    text = str(duration_text or '').strip()
    if not text:
        return None
    # أرقام عربية مشرقية → غربية
    text = text.translate(str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789'))
    lowered = text.lower()
    if any(w in lowered for w in ('أسبوعين', 'اسبوعين', 'two weeks')):
        return 14
    if any(w in lowered for w in ('شهرين', 'two months')):
        return 60
    match = re.search(r'(\d+)', lowered)
    number = int(match.group(1)) if match else None
    if any(w in lowered for w in ('أسبوع', 'اسبوع', 'week')):
        return (number or 1) * 7
    if any(w in lowered for w in ('شهر', 'month')):
        return (number or 1) * 30
    if any(w in lowered for w in ('يوم', 'أيام', 'ايام', 'day')):
        return number
    # رقم وحده في حقل المدة = أيام كما كتبه الطبيب
    return number


def _check_and_notify_missed(med, patient):
    """إشعار الطبيب إذا تكررت الجرعات الفائتة أكثر من الحد المسموح."""
    if not med.notify_doctor_on_missed or not med.doctor_id:
        return

    threshold = med.missed_dose_threshold or 3
    # عدد الجرعات الفائتة في آخر 7 أيام
    since = datetime.utcnow() - timedelta(days=7)
    missed_count = MedicationLog.query.filter(
        MedicationLog.medication_id == med.id,
        MedicationLog.status.in_(['missed']),
        MedicationLog.created_at >= since,
    ).count()

    if missed_count >= threshold:
        from src.models.doctor import Doctor
        doctor = Doctor.query.get(med.doctor_id)
        if doctor:
            _notify_user(
                doctor.user_id,
                f'تنبيه: المريض يتغيب عن دواء {med.name}',
                f'المريض {patient.first_name} {patient.last_name} فوّت {missed_count} جرعات '
                f'من دواء "{med.name}" خلال آخر 7 أيام. يُرجى المتابعة.',
                'medication', med.id,
            )


def _notify_family_missed(med, patient):
    """إشعار أفراد الأسرة عند تفويت جرعة."""
    if not med.notify_family:
        return
    try:
        from src.models.family_health import FamilyMember
        members = FamilyMember.query.filter_by(patient_id=patient.id).all()
        for m in members:
            if m.user_id:
                _notify_user(
                    m.user_id,
                    f'تنبيه: {patient.first_name} فوّت جرعة دواء',
                    f'فوّت {patient.first_name} جرعة دواء "{med.name}". يرجى المتابعة.',
                    'medication', med.id,
                )
    except Exception:
        pass


# ─────────────────────────────────────────
# الأدوية
# ─────────────────────────────────────────
@medication_bp.route('', methods=['GET'])
@medication_bp.route('/', methods=['GET'])
@token_required
def get_medications(current_user):
    """جلب أدوية المريض"""
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'success': False, 'error': 'ملف المريض غير موجود'}), 404

    expire_medications(patient.id)
    status = request.args.get('status', 'active')  # active, all, completed
    query = Medication.query.filter_by(patient_id=patient.id)
    if status == 'active':
        query = query.filter_by(is_active=True, is_completed=False)
    elif status == 'completed':
        query = query.filter_by(is_completed=True)

    medications = query.order_by(Medication.created_at.desc()).all()

    result = []
    for med in medications:
        med_dict = med.to_dict()
        schedules = MedicationSchedule.query.filter_by(medication_id=med.id, is_active=True).all()
        med_dict['schedules'] = [s.to_dict() for s in schedules]

        # حساب نسبة الالتزام
        total_logs = MedicationLog.query.filter_by(medication_id=med.id).count()
        taken_logs = MedicationLog.query.filter_by(medication_id=med.id, status='taken').count()
        med_dict['adherence_rate'] = round((taken_logs / total_logs * 100) if total_logs > 0 else 0, 1)
        result.append(med_dict)

    return jsonify({'success': True, 'medications': result})


@medication_bp.route('', methods=['POST'])
@medication_bp.route('/', methods=['POST'])
@token_required
def add_medication(current_user):
    """إضافة دواء جديد"""
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'success': False, 'error': 'ملف المريض غير موجود'}), 404

    data = request.get_json(silent=True) or {}
    if not str(data.get('name') or '').strip():
        return jsonify({'success': False, 'error': 'اسم الدواء مطلوب'}), 400
    try:
        start = date.fromisoformat(str(data['start_date'])[:10]) if data.get('start_date') else None
        end = date.fromisoformat(str(data['end_date'])[:10]) if data.get('end_date') else None
    except ValueError:
        return jsonify({'success': False, 'error': 'تنسيق التاريخ غير صحيح'}), 400
    date_error = validate_medication_dates(start, end)
    if date_error:
        return jsonify({'success': False, 'error': date_error}), 400
    times, time_error = parse_schedule_times(data.get('schedule_times'))
    if time_error:
        return jsonify({'success': False, 'error': time_error}), 400
    reminder = data.get('reminder_enabled')
    reminder = bool(times) if reminder is None else bool(reminder)
    if reminder and not times:
        return jsonify({'success': False, 'error': 'فعّلت التذكير — اكتب موعدًا واحدًا على الأقل مثل 08:00'}), 400
    days, tz_name, reminder_error = _reminder_inputs(data)
    if reminder_error:
        return jsonify({'success': False, 'error': reminder_error}), 400

    med = Medication(
        patient_id=patient.id,
        name=str(data['name']).strip(),
        generic_name=data.get('generic_name'),
        dosage=data.get('dosage') or None,
        strength=data.get('strength'),
        route=data.get('route'),
        prescriber_name=data.get('prescriber_name'),
        form=data.get('form'),
        frequency=data.get('frequency') or None,
        duration=data.get('duration'),
        instructions=data.get('instructions'),
        start_date=start,
        end_date=end,
        side_effects=data.get('side_effects'),
        warnings=data.get('warnings'),
        is_active=True,
        notify_family=data.get('notify_family', False),
        notify_doctor_on_missed=data.get('notify_doctor_on_missed', False),
        missed_dose_threshold=data.get('missed_dose_threshold', 3),
        # واجهة المتابعة ترسل False حتى يجيب المستخدم على سؤال
        # الملف الطبي؛ غياب الحقل (مسارات أخرى) = ظاهر كما كان.
        in_medical_record=data.get('in_medical_record') is not False,
        source=data.get('source', 'manual'),
        prescription_id=data.get('prescription_id'),
    )
    if end and end < date.today():
        med.is_active, med.is_completed, reminder = False, True, False
    db.session.add(med)
    db.session.flush()
    sync_medication_schedules(med, times, reminder, days=days)
    db.session.flush()
    _apply_timezone(current_user, patient, tz_name)
    refresh_medication(med)

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        return jsonify({'success': False, 'error': 'تعذّر حفظ الدواء في قاعدة البيانات — حاول مرة أخرى'}), 500
    return jsonify({'success': True, 'medication': med.to_dict()}), 201


@medication_bp.route('/import-from-prescription/<int:prescription_id>', methods=['POST'])
@token_required
def import_from_prescription(current_user, prescription_id):
    """استيراد الأدوية تلقائياً من وصفة طبيب الى متابعة الأدوية."""
    from src.models.prescription import Prescription, PrescriptionItem

    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'success': False, 'error': 'ملف المريض غير موجود'}), 404

    rx = Prescription.query.get(prescription_id)
    if not rx:
        return jsonify({'success': False, 'error': 'الوصفة غير موجودة'}), 404
    if rx.patient_id != patient.id:
        return jsonify({'success': False, 'error': 'غير مصرح'}), 403

    items = PrescriptionItem.query.filter_by(prescription_id=rx.id).all()
    if not items:
        return jsonify({'success': False, 'error': 'الوصفة لا تحتوي على أدوية'}), 400

    data_body = request.get_json(silent=True) or {}
    notify_family = data_body.get('notify_family', False)
    notify_doctor = data_body.get('notify_doctor_on_missed', False)

    created = []
    today = date.today()
    for item in items:
        # تجنّب الاستيراد المكرر
        existing = Medication.query.filter_by(
            patient_id=patient.id, prescription_id=rx.id, name=item.drug_name
        ).first()
        if existing:
            continue

        # احسب تاريخ الانتهاء من مدة الوصفة النصية (duration)
        days = _duration_days(item.duration)
        end_date = today + timedelta(days=days) if days else None

        med = Medication(
            patient_id=patient.id,
            doctor_id=rx.doctor_id,
            prescription_id=rx.id,
            source='prescription',
            name=item.drug_name,
            dosage=item.dosage or None,
            form=item.form or None,
            frequency=item.frequency or None,
            duration=item.duration or None,
            instructions=item.instructions,
            start_date=today,
            end_date=end_date,
            is_active=True,
            notify_family=notify_family,
            notify_doctor_on_missed=notify_doctor,
        )
        db.session.add(med)
        db.session.flush()

        # لا موعد تذكير مخترع: يضبطه المريض بنفسه من صفحة الأدوية
        created.append(med.to_dict())

    db.session.commit()
    return jsonify({'success': True, 'imported': len(created), 'medications': created}), 201


@medication_bp.route('/adherence-stats', methods=['GET'])
@token_required
def adherence_stats(current_user):
    """إحصائيات الالتزام الشاملة للمريض."""
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'success': False, 'error': 'ملف المريض غير موجود'}), 404

    days = request.args.get('days', 30, type=int)
    since = datetime.utcnow() - timedelta(days=days)

    meds = Medication.query.filter_by(patient_id=patient.id).all()
    stats = []
    overall_taken = 0
    overall_total = 0

    for med in meds:
        logs = MedicationLog.query.filter(
            MedicationLog.medication_id == med.id,
            MedicationLog.created_at >= since,
        ).all()
        total = len(logs)
        taken = sum(1 for l in logs if l.status == 'taken')
        missed = sum(1 for l in logs if l.status == 'missed')
        skipped = sum(1 for l in logs if l.status == 'skipped')
        overall_taken += taken
        overall_total += total

        stats.append({
            'medication_id': med.id,
            'medication_name': med.name,
            'dosage': med.dosage,
            'frequency': med.frequency,
            'total_logs': total,
            'taken': taken,
            'missed': missed,
            'skipped': skipped,
            'adherence_rate': round((taken / total * 100) if total else 0, 1),
        })

    overall_rate = round((overall_taken / overall_total * 100) if overall_total else 0, 1)
    return jsonify({
        'success': True,
        'period_days': days,
        'overall_adherence_rate': overall_rate,
        'medications': stats,
    })


@medication_bp.route('/<int:med_id>', methods=['GET'])
@token_required
def get_medication(current_user, med_id):
    med = _get_med_or_403(current_user, med_id)
    if isinstance(med, tuple):
        return med
    med_dict = med.to_dict()
    schedules = MedicationSchedule.query.filter_by(medication_id=med_id).all()
    logs = MedicationLog.query.filter_by(medication_id=med_id).order_by(
        MedicationLog.scheduled_time.desc()).limit(30).all()
    med_dict['schedules'] = [s.to_dict() for s in schedules]
    med_dict['recent_logs'] = [l.to_dict() for l in logs]
    return jsonify({'success': True, 'medication': med_dict})


@medication_bp.route('/<int:med_id>', methods=['PUT'])
@token_required
def update_medication(current_user, med_id):
    med = _get_med_or_403(current_user, med_id)
    if isinstance(med, tuple):
        return med

    data = request.get_json(silent=True) or {}
    updatable = ['name', 'generic_name', 'dosage', 'strength', 'route',
                 'prescriber_name', 'form', 'frequency', 'duration',
                 'instructions', 'side_effects', 'warnings', 'is_active', 'is_completed',
                 'notify_family', 'notify_doctor_on_missed', 'missed_dose_threshold']
    for field in updatable:
        if field in data:
            setattr(med, field, data[field] or None if isinstance(data[field], str) else data[field])
    for field in ('start_date', 'end_date'):
        if field in data:
            try:
                setattr(med, field, date.fromisoformat(str(data[field])[:10])
                        if data[field] else None)
            except ValueError:
                db.session.rollback()
                return jsonify({'success': False, 'error': 'تنسيق التاريخ غير صحيح'}), 400
    date_error = validate_medication_dates(med.start_date, med.end_date)
    if date_error:
        db.session.rollback()
        return jsonify({'success': False, 'error': date_error}), 400
    times = None
    if 'schedule_times' in data:
        times, time_error = parse_schedule_times(data.get('schedule_times'))
        if time_error:
            db.session.rollback()
            return jsonify({'success': False, 'error': time_error}), 400
    reminder = data.get('reminder_enabled')
    reminder = (bool(times) if times is not None else bool(med.reminder_enabled)) \
        if reminder is None else bool(reminder)
    if reminder and times is not None and not times:
        db.session.rollback()
        return jsonify({'success': False, 'error': 'فعّلت التذكير — اكتب موعدًا واحدًا على الأقل مثل 08:00'}), 400
    days, tz_name, reminder_error = _reminder_inputs(data)
    if reminder_error:
        db.session.rollback()
        return jsonify({'success': False, 'error': reminder_error}), 400
    if med.end_date and med.end_date < date.today():
        med.is_active, med.is_completed, reminder = False, True, False
    if times is not None or 'reminder_enabled' in data \
            or days != 'keep':
        existing = times if times is not None else [
            row.time_of_day for row in MedicationSchedule.query.filter_by(
                medication_id=med.id, is_active=True).all()]
        sync_medication_schedules(med, existing, reminder, days=days)
    elif not med.is_active or med.is_completed:
        med.reminder_enabled = False

    med.updated_at = datetime.utcnow()
    db.session.flush()
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    _apply_timezone(current_user, patient, tz_name)
    # أي تعديل (دواء/موعد/أيام/إيقاف) يلغي القديم فورًا ويعيد
    # إنشاء الصحيح — لا تنبيهات قديمة.
    refresh_medication(med)
    db.session.commit()
    return jsonify({'success': True, 'medication': med.to_dict()})


@medication_bp.route('/<int:med_id>', methods=['DELETE'])
@token_required
def delete_medication(current_user, med_id):
    med = _get_med_or_403(current_user, med_id)
    if isinstance(med, tuple):
        return med
    med.is_active = False
    med.reminder_enabled = False
    MedicationSchedule.query.filter_by(medication_id=med.id).update(
        {'is_active': False, 'reminder_enabled': False}, synchronize_session=False)
    cancel_pending(med.id)
    db.session.commit()
    return jsonify({'success': True, 'message': 'تم إلغاء تفعيل الدواء'})


# ─────────────────────────────────────────
# سجلات التناول (Logs)
# ─────────────────────────────────────────
@medication_bp.route('/<int:med_id>/log', methods=['POST'])
@token_required
def log_medication(current_user, med_id):
    """تسجيل تناول / تفويت دواء — مع إشعار الأسرة والطبيب."""
    med = _get_med_or_403(current_user, med_id)
    if isinstance(med, tuple):
        return med

    patient = Patient.query.filter_by(user_id=current_user.id).first()
    expire_medications(patient.id)
    data = request.get_json(silent=True) or {}
    if not med.is_active or med.is_completed:
        return jsonify({'success': False, 'error': 'هذا الدواء منتهٍ أو موقوف — لا تُسجَّل له جرعات جديدة'}), 400

    if not data.get('status') or data['status'] not in ('taken', 'missed', 'skipped', 'delayed'):
        return jsonify({'success': False, 'error': 'الحالة يجب أن تكون: taken, missed, skipped, delayed'}), 400

    # dose_at: موعد الجرعة المحددة (UTC) من التنبيه/الواجهة، فيرتبط
    # التسجيل بنفس الجرعة ويوقف تنبيهاتها اللاحقة. بدونه يبقى
    # السلوك القديم (تسجيل الآن) كما هو.
    dose_at = None
    raw_dose = data.get('dose_at') or data.get('scheduled_time')
    scheduled_time = datetime.utcnow()
    if raw_dose:
        try:
            parsed = datetime.fromisoformat(
                str(raw_dose).replace('Z', '+00:00'))
        except ValueError:
            return jsonify({'success': False, 'error': 'موعد الجرعة غير صالح'}), 400
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
        scheduled_time = parsed
        dose_at = parsed if data.get('dose_at') else None

    actual_time = None
    if data['status'] == 'taken':
        actual_time = datetime.utcnow()
        if data.get('actual_time'):
            try:
                actual_time = datetime.fromisoformat(
                    str(data['actual_time']).replace('Z', '+00:00'))
                if actual_time.tzinfo is not None:
                    actual_time = actual_time.astimezone(
                        timezone.utc).replace(tzinfo=None)
            except ValueError:
                pass

    # جرعة محددة لها سجل واحد: إعادة التسجيل تصحّح الحالة ولا تكررها.
    log = None
    if dose_at is not None:
        log = MedicationLog.query.filter_by(
            medication_id=med_id, scheduled_time=dose_at).first()
    if log is None:
        log = MedicationLog(
            medication_id=med_id, patient_id=patient.id,
            scheduled_time=scheduled_time)
        db.session.add(log)
    log.actual_time = actual_time
    log.status = data['status']
    log.notes = data.get('notes')
    log.side_effects_experienced = data.get('side_effects_experienced')
    db.session.flush()
    if dose_at is not None:
        on_dose_logged(med, dose_at, data['status'], current_user.id)
    db.session.commit()

    # إشعارات عند التفويت
    if data['status'] == 'missed' and patient:
        _notify_family_missed(med, patient)
        _check_and_notify_missed(med, patient)
        db.session.commit()

    return jsonify({'success': True, 'log': log.to_dict()}), 201


@medication_bp.route('/<int:med_id>/logs', methods=['GET'])
@token_required
def get_medication_logs(current_user, med_id):
    med = _get_med_or_403(current_user, med_id)
    if isinstance(med, tuple):
        return med

    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)

    logs = MedicationLog.query.filter_by(medication_id=med_id).order_by(
        MedicationLog.scheduled_time.desc()
    ).paginate(page=page, per_page=per_page, error_out=False)

    return jsonify({
        'success': True,
        'logs': [l.to_dict() for l in logs.items],
        'total': logs.total,
        'pages': logs.pages,
        'current_page': page
    })


# ─────────────────────────────────────────
# ملخص اليوم
# ─────────────────────────────────────────
@medication_bp.route('/today-summary', methods=['GET'])
@token_required
def today_summary(current_user):
    """ملخص أدوية اليوم"""
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'success': False, 'error': 'ملف المريض غير موجود'}), 404

    expire_medications(patient.id)
    active_meds = Medication.query.filter_by(patient_id=patient.id, is_active=True, is_completed=False).all()

    today = date.today()
    summary = []
    for med in active_meds:
        if med.start_date and med.start_date > today:
            continue
        if med.end_date and med.end_date < today:
            continue

        schedules = MedicationSchedule.query.filter_by(medication_id=med.id, is_active=True).all()
        taken_today = MedicationLog.query.filter(
            MedicationLog.medication_id == med.id,
            MedicationLog.status == 'taken',
            MedicationLog.scheduled_time >= datetime.combine(today, time.min),
            MedicationLog.scheduled_time <= datetime.combine(today, time.max)
        ).count()

        summary.append({
            'medication': med.to_dict(),
            'schedules': [s.to_dict() for s in schedules],
            'taken_today': taken_today,
            'total_doses_today': len(schedules),
            'is_complete': taken_today >= len(schedules)
        })

    return jsonify({'success': True, 'summary': summary, 'date': today.isoformat()})


@medication_bp.route('/due-reminders', methods=['GET'])
@token_required
def due_reminders(current_user):
    """جرعات مستحقة الآن بمنطقة المستخدم وأيام التذكير، بلا حالة
    مسجلة — للعرض داخل التطبيق. الإرسال الفعلي (Push) من مسار
    الإرسال المجدول، لا من فتح الصفحة."""
    from zoneinfo import ZoneInfo
    from src.services.medication_reminders import (
        dose_local_to_utc, dose_status, schedule_days)
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'success': False, 'error': 'ملف المريض غير موجود'}), 404
    expire_medications(patient.id)
    tz_name = user_timezone(current_user.id)
    now_local = datetime.now(ZoneInfo(tz_name))
    today = now_local.date()
    now_utc = datetime.utcnow()
    due = []
    meds = Medication.query.filter_by(
        patient_id=patient.id, is_active=True, is_completed=False,
        reminder_enabled=True).all()
    for med in meds:
        if (med.start_date and med.start_date > today) or \
                (med.end_date and med.end_date < today):
            continue
        for schedule in MedicationSchedule.query.filter_by(
                medication_id=med.id, is_active=True,
                reminder_enabled=True).all():
            if not schedule.time_of_day:
                continue
            days = schedule_days(schedule)
            if days is not None and today.weekday() not in days:
                continue
            dose_utc = dose_local_to_utc(
                today, schedule.time_of_day, tz_name)
            if dose_utc > now_utc:
                continue
            if dose_status(med.id, dose_utc):
                continue
            due.append({
                'medication_id': med.id, 'name': med.name,
                'dosage': med.dosage, 'strength': med.strength,
                'route': med.route,
                'time': schedule.time_of_day.strftime('%H:%M'),
                'date': today.isoformat(),
                'dose_at': dose_utc.isoformat() + 'Z',
                'already_notified': False})
    return jsonify({'success': True, 'due': due,
                    'timezone': tz_name})


# ─────────────────────────────────────────
# إعدادات التذكير + تقويم + إرسال مجدول
# ─────────────────────────────────────────
@medication_bp.route('/reminder-settings', methods=['GET', 'PUT'])
@token_required
def reminder_settings(current_user):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'success': False, 'error': 'ملف المريض غير موجود'}), 404
    settings = get_settings(current_user.id, create=True)
    if request.method == 'PUT':
        data = request.get_json(silent=True) or {}
        if 'followup_after_taken' in data:
            settings.followup_after_taken = bool(
                data['followup_after_taken'])
        tz_changed = False
        if data.get('timezone'):
            tz_name = valid_timezone(data['timezone'])
            if not tz_name:
                db.session.rollback()
                return jsonify({'success': False,
                                'error': 'المنطقة الزمنية غير صالحة'}), 400
            tz_changed = settings.timezone != tz_name
            settings.timezone = tz_name
        db.session.flush()
        if tz_changed:
            refresh_patient_medications(patient.id)
        db.session.commit()
    return jsonify({'success': True, 'settings': settings.to_dict()})


@medication_bp.route('/<int:med_id>/calendar.ics', methods=['GET'])
@token_required
def medication_calendar(current_user, med_id):
    """ملف تقويم الدواء: حدثان منفصلان لكل موعد (قبل 30 وعند
    الموعد) بتكرار يومي/أيام محددة — يعمل بلا إنترنت بعد إضافته
    لتقويم الهاتف، وهو تنبيه تقويم لا منبه أصلي."""
    med = _get_med_or_403(current_user, med_id)
    if isinstance(med, tuple):
        return med
    schedules = MedicationSchedule.query.filter_by(
        medication_id=med.id, is_active=True,
        reminder_enabled=True).all()
    if not med.reminder_enabled or not schedules:
        return jsonify({'success': False,
                        'error': 'فعّل تذكير الدواء واكتب موعدًا أولًا'}), 400
    ics = build_medication_ics(med, user_timezone(current_user.id))
    return Response(
        ics, mimetype='text/calendar; charset=utf-8',
        headers={'Content-Disposition':
                 f'attachment; filename="saheaty-medication-{med.id}.ics"'})


@medication_bp.route('/<int:med_id>/medical-record', methods=['PUT'])
@token_required
def set_medication_medical_record(current_user, med_id):
    """جواب «هل تريد إضافته للملف الطبي؟» بعد إضافة دواء للمتابعة.

    نفس صف الدواء يُعلَّم ظاهرًا في الملف — لا نسخة ثانية ولا تكرار.
    صاحب الدواء فقط، وقيمة غير منطقية تُرفض صراحة."""
    med = _get_med_or_403(current_user, med_id)
    if isinstance(med, tuple):
        return med
    data = request.get_json(silent=True) or {}
    value = data.get('in_medical_record')
    if not isinstance(value, bool):
        return jsonify({'success': False,
                        'error': 'اختر نعم أو لا لإضافة الدواء للملف الطبي'}), 400
    med.in_medical_record = value
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        return jsonify({'success': False,
                        'error': 'تعذّر حفظ اختيار الملف الطبي — حاول مرة أخرى'}), 500
    return jsonify({'success': True, 'medication': med.to_dict()})


@medication_bp.route('/reminders/dispatch', methods=['POST'])
def reminders_dispatch():
    """مسار الإرسال الخادمي الذي يستدعيه pg_cron كل دقيقة.

    محمي بسرّ MEDICATION_REMINDER_CRON_SECRET في بيئة الخادم فقط
    (يُقارن بزمن ثابت، ولا يظهر في الكود أو الرد). بلا السرّ يرفض
    503 صراحة — لا إرسال بلا حماية ولا ادعاء تفعيل.
    """
    secret = os.environ.get('MEDICATION_REMINDER_CRON_SECRET', '')
    if not secret:
        return jsonify({'success': False,
                        'error': 'scheduler_not_configured'}), 503
    provided = request.headers.get('Authorization', '')
    if provided.startswith('Bearer '):
        provided = provided[len('Bearer '):]
    if not provided or not hmac.compare_digest(provided, secret):
        return jsonify({'success': False, 'error': 'unauthorized'}), 401
    result = dispatch_due()
    return jsonify({'success': True, **result})


# ─────────────────────────────────────────
# helper
# ─────────────────────────────────────────
def _get_med_or_403(current_user, med_id):
    med = Medication.query.get(med_id)
    if not med:
        return jsonify({'success': False, 'error': 'الدواء غير موجود'}), 404
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient or med.patient_id != patient.id:
        return jsonify({'success': False, 'error': 'غير مصرح'}), 403
    return med
