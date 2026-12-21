"""مزامنة سجل الزيارات تلقائيًا من مواعيد المنصة بلا تكرار.

الموعد المكتمل/المؤكد يظهر مرة واحدة بسجل زيارات صاحبه (المريض أو
فرد الأسرة المحجوز له)، والإدخال اليدوي مستقل تمامًا: حذف سجل يدوي
لا يمس الموعد الأصلي، وحذف/تعديل سجل تلقائي لا يغيّر الموعد.
"""
from src.models.user import db
from src.models.appointment import Appointment
from src.models.doctor import Doctor
from src.models.medical_record import VisitLog, ensure_visit_logs_table

AUTO_STATUSES = ('completed', 'confirmed')


def sync_visit_log(patient_id=None, family_member_id=None):
    ensure_visit_logs_table()
    query = Appointment.query.filter(Appointment.status.in_(AUTO_STATUSES))
    if family_member_id:
        query = query.filter_by(for_family_member_id=family_member_id)
    else:
        query = query.filter_by(patient_id=patient_id).filter(
            Appointment.for_family_member_id.is_(None))
    existing = {r.appointment_id for r in VisitLog.query.filter(
        VisitLog.appointment_id.isnot(None)).all()}
    changed = False
    for appt in query.all():
        if appt.id in existing:
            continue
        doc = db.session.get(Doctor, appt.doctor_id)
        provider = None
        place = None
        if doc:
            provider = f"د. {doc.first_name} {doc.last_name}"
            if doc.specialization:
                provider += f" — {doc.specialization}"
            place = getattr(doc, 'clinic_name', None)
        when = appt.appointment_date
        db.session.add(VisitLog(
            patient_id=None if family_member_id else patient_id,
            family_member_id=family_member_id,
            visit_date=when.date() if when else None,
            visit_time=when.strftime('%H:%M') if when else None,
            provider=provider or 'موعد طبي',
            place=place,
            reason=appt.reason,
            result_notes=appt.notes,
            source='appointment',
            appointment_id=appt.id,
        ))
        changed = True
    if changed:
        db.session.commit()
