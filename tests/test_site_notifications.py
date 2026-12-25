"""إشعارات الموقع: أدوية ومواعيد محجوزة وتقييم، بلا تكرار."""
import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from werkzeug.security import generate_password_hash

from src.models.appointment import Appointment
from src.models.doctor import Doctor
from src.models.medication import Medication, MedicationSchedule
from src.models.notification import Notification
from src.models.patient import Patient
from src.models.user import User, db
from src.services.site_notifications import ensure_site_notifications

PASSWORD = 'Test-Pass-12345'


def _user(kind):
    suffix = uuid.uuid4().hex[:10]
    user = User(username=f'{kind}-{suffix}',
                email=f'{kind}-{suffix}@example.org',
                password_hash=generate_password_hash(PASSWORD),
                user_type=kind, is_active=True)
    db.session.add(user)
    db.session.flush()
    return user


def test_site_notifications_once_with_own_pages(client):
    now = datetime.utcnow()
    user = _user('patient')
    patient = Patient(
        user_id=user.id, first_name='أحمد', last_name='اختبار',
        gender='male', national_id=uuid.uuid4().hex[:14],
        phone='01000000001', email=user.email)
    doctor_user = _user('doctor')
    doctor = Doctor(
        user_id=doctor_user.id, first_name='سارة', last_name='طبيبة',
        phone='01000000002', email=doctor_user.email,
        license_number=f'LIC-{uuid.uuid4().hex[:8]}',
        specialization='باطنة', is_verified=True)
    db.session.add_all([patient, doctor])
    db.session.flush()

    cairo_now = now.replace(tzinfo=timezone.utc).astimezone(
        ZoneInfo('Africa/Cairo'))
    med = Medication(patient_id=patient.id, name='دواء اختبار',
                     reminder_enabled=True, is_active=True,
                     is_completed=False)
    db.session.add(med)
    db.session.flush()
    db.session.add(MedicationSchedule(
        medication_id=med.id, time_of_day=cairo_now.time().replace(
            second=0, microsecond=0), reminder_enabled=True,
        is_active=True))
    upcoming = Appointment(
        patient_id=patient.id, doctor_id=doctor.id,
        appointment_date=now + timedelta(minutes=30),
        appointment_type='in_person', status='confirmed')
    completed = Appointment(
        patient_id=patient.id, doctor_id=doctor.id,
        appointment_date=now - timedelta(days=1),
        appointment_type='in_person', status='completed',
        updated_at=now)
    db.session.add_all([upcoming, completed])
    db.session.commit()

    assert ensure_site_notifications(user, now=now) >= 3
    first = Notification.query.filter_by(user_id=user.id).count()
    assert ensure_site_notifications(user, now=now) == 0
    assert Notification.query.filter_by(user_id=user.id).count() == first

    rows = Notification.query.filter_by(user_id=user.id).all()
    by_marker = {r.reference_type: r for r in rows}
    med_row = next(r for r in rows
                   if r.reference_type.startswith('med-rem:'))
    assert med_row.target_url == f'/medications?medication={med.id}'
    assert by_marker[f'appt-rem:24h:{upcoming.id}'].target_url == (
        f'/appointments?appointment={upcoming.id}')
    assert by_marker[f'appt-rem:1h:{upcoming.id}'].target_url == (
        f'/appointments?appointment={upcoming.id}')
    assert by_marker[f'rate:appointment:{completed.id}'].target_url == (
        f'/appointments?appointment={completed.id}&review=1')

    login = client.post('/api/auth/login', json={
        'email': user.email, 'password': PASSWORD})
    headers = {'Authorization': f"Bearer {login.get_json()['token']}"}
    res = client.get('/api/notifications', headers=headers)
    assert res.status_code == 200
    assert Notification.query.filter_by(user_id=user.id).count() == first
