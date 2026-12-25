"""إشعارات داخل الموقع للأدوية والمواعيد وتقييم الخدمة.

تُولَّد عند قراءة الإشعارات/العدّاد (الجرس يعمل polling)، بعلامة
reference_type فريدة لكل حدث فلا تتكرر مهما تكررت القراءة، وكل
إشعار يحمل reference يفتح صفحته الخاصة عبر Notification.target_url.
لا تعتمد على Push: تظهر في الموقع حتى بلا اشتراك دفع.
"""
from datetime import datetime, timedelta

from src.models.user import db
from src.models.notification import Notification


def _add(user_id, title, message, type_, reference_id, marker):
    if Notification.query.filter_by(
            user_id=user_id, reference_type=marker).first():
        return 0
    db.session.add(Notification(
        user_id=user_id, title=title[:200], message=message,
        type=type_, reference_id=reference_id, reference_type=marker))
    return 1


def _medication_notifications(user, patient, now):
    from src.models.medication import Medication
    from src.models.medication_reminder import (
        MedicationReminderEvent, ensure_medication_reminder_tables)
    from src.services.medication_reminders import (
        _alert_text, _event_still_valid, materialize_medication)
    ensure_medication_reminder_tables()
    created = 0
    for med in Medication.query.filter_by(
            patient_id=patient.id, is_active=True, is_completed=False,
            reminder_enabled=True).all():
        try:
            materialize_medication(med, now_utc=now)
        except Exception:
            db.session.rollback()
    events = MedicationReminderEvent.query.filter(
        MedicationReminderEvent.user_id == user.id,
        MedicationReminderEvent.notify_at_utc <= now,
        MedicationReminderEvent.dose_at_utc >= now - timedelta(hours=2),
        MedicationReminderEvent.status.in_(
            ('pending', 'failed', 'sent', 'sending')),
    ).order_by(MedicationReminderEvent.notify_at_utc).limit(50).all()
    for event in events:
        med, invalid = _event_still_valid(event, now)
        if invalid or med is None:
            continue
        title, body = _alert_text(med, event)
        marker = (f"med-rem:{med.id}:"
                  f"{event.dose_at_utc.strftime('%y%m%d%H%M')}:"
                  f"{event.alert_type}")
        created += _add(user.id, title, body, 'medication', med.id, marker)
    return created


def _appointment_notifications(user, patient, now):
    from src.models.appointment import Appointment
    from src.models.doctor import Doctor
    created = 0
    appts = Appointment.query.filter(
        Appointment.patient_id == patient.id,
        Appointment.status.in_(('scheduled', 'confirmed')),
        Appointment.appointment_date > now,
        Appointment.appointment_date <= now + timedelta(hours=24),
    ).order_by(Appointment.appointment_date).limit(20).all()
    for appt in appts:
        doctor = db.session.get(Doctor, appt.doctor_id)
        name = (f"د. {doctor.first_name} {doctor.last_name}"
                if doctor else 'الطبيب')
        when = appt.appointment_date.strftime('%d/%m/%Y %H:%M')
        hours = (appt.appointment_date - now).total_seconds() / 3600
        windows = [('24h', 'غدًا')] if hours <= 24 else []
        if hours <= 1:
            windows.append(('1h', 'خلال ساعة'))
        for code, label in windows:
            created += _add(
                user.id, f'تذكير بموعدك {label}',
                f'موعدك مع {name} بتاريخ {when}. '
                'اضغط لفتح صفحة الموعد.',
                'appointment', appt.id, f'appt-rem:{code}:{appt.id}')
    return created


def _rating_notifications(user, patient, now):
    from src.models.appointment import Appointment
    from src.models.consultation import Consultation
    from src.models.lab_radiology import LabRequest, RadiologyRequest
    from src.models.medication import PharmacyOrder
    from src.models.professional import NursingServiceRequest
    from src.models.provider_foundation import ProviderReview
    reviewed = {(r.entity_type, r.entity_id) for r in
                ProviderReview.query.filter_by(
                    patient_user_id=user.id).all()}
    created = 0
    since = now - timedelta(days=30)
    groups = [
        ('appointment', Appointment.query.filter_by(
            patient_id=patient.id, status='completed').filter(
            Appointment.updated_at >= since).limit(20).all(),
         'موعد الطبيب'),
        ('consultation', Consultation.query.filter_by(
            patient_id=user.id, status='completed').filter(
            Consultation.updated_at >= since).limit(20).all(),
         'الاستشارة'),
        ('lab_request', LabRequest.query.filter(
            LabRequest.requesting_user_id == user.id,
            LabRequest.status == 'completed',
            LabRequest.updated_at >= since).limit(20).all(), 'المعمل'),
        ('radiology_request', RadiologyRequest.query.filter(
            RadiologyRequest.requesting_user_id == user.id,
            RadiologyRequest.status == 'shared',
            RadiologyRequest.updated_at >= since).limit(20).all(),
         'مركز الأشعة'),
        ('pharmacy_order', PharmacyOrder.query.filter(
            PharmacyOrder.patient_id == patient.id,
            PharmacyOrder.status.in_(('dispensed', 'delivered')),
            PharmacyOrder.updated_at >= since).limit(20).all(),
         'الصيدلية'),
        ('nursing_request', NursingServiceRequest.query.filter_by(
            patient_id=user.id, status='COMPLETED').filter(
            NursingServiceRequest.updated_at >= since).limit(20).all(),
         'خدمة التمريض/الزيارة المنزلية'),
    ]
    for entity_type, items, label in groups:
        for item in items:
            if (entity_type, item.id) in reviewed:
                continue
            created += _add(
                user.id, 'قيّم الخدمة',
                f'اكتملت خدمة {label} — رأيك يساعد غيرك. '
                'اضغط لفتح صفحة الخدمة وتقييمها.',
                'rating', item.id, f'rate:{entity_type}:{item.id}')
    return created


def ensure_site_notifications(user, now=None):
    """إنشاء المستحق الآن فقط؛ آمن عند التكرار وبلا تكرار."""
    from src.models.patient import Patient
    now = now or datetime.utcnow()
    patient = Patient.query.filter_by(user_id=user.id).first()
    if patient is None:
        return 0
    created = 0
    for fn in (_medication_notifications, _appointment_notifications,
               _rating_notifications):
        try:
            created += fn(user, patient, now)
            db.session.commit()
        except Exception:
            db.session.rollback()
    return created
