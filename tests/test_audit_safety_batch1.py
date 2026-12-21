"""تدقيق شامل 2026-12-21 — دفعة السلامة/الخصوصية الأولى.

يثبت: QR الملف الطبي يُولّد محليًا ولا يخرج لخدمة خارجية، الطبيب
غير المعتمد/غير المنشور مخفي من الدليل والصفحة والحجز وsitemap،
لا حجز بلا جدول توفر ورسوم مفعّلة، رسالة الإسعاف صادقة (تسجيل
فقط + 123)، استيراد أدوية الوصفة يعمل بحقلي duration/form، وحد
AI لا يحجب الأزمة/الطوارئ/تنفيذ الملف ورسالة 429 بلا عدد الحد.
"""
import base64
import os
import uuid
from datetime import date, datetime, time, timedelta

from src.models.ai_usage import AIDailyUsage
from src.models.doctor import Doctor, DoctorAvailability
from src.models.patient import Patient
from src.models.prescription import Prescription, PrescriptionItem
from src.models.user import User, db
from src.routes.ai import _cairo_today
from src.routes.auth import _issue_session

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _user(user_type='patient', email=None):
    user = User(email=email or f'audit-{uuid.uuid4().hex}@test.com',
                password_hash='x', user_type=user_type, is_active=True)
    db.session.add(user)
    db.session.flush()
    token, _ = _issue_session(user)
    db.session.commit()
    return user, {'Authorization': f'Bearer {token}'}


def _patient(user):
    patient = Patient(
        user_id=user.id, first_name='مريض', last_name='تدقيق',
        date_of_birth=date(1990, 1, 1), gender='male',
        national_id=f'8{uuid.uuid4().int % 10**13:013d}',
        phone='01077776666', email=user.email, blood_type='O+')
    db.session.add(patient)
    db.session.commit()
    return patient


def _doctor(user, *, verified, active=True, fee=None, schedule=False,
            license_number=None, email=None):
    doctor = Doctor(
        user_id=user.id, first_name='طبيب', last_name='تدقيق',
        phone='01066665555', email=email or user.email,
        license_number=license_number or f'LIC-{uuid.uuid4().hex[:10]}',
        specialization='باطنة', is_verified=verified, is_active=active,
        consultation_fee=fee, consultation_duration=30)
    db.session.add(doctor)
    db.session.flush()
    if schedule:
        for day in range(7):
            db.session.add(DoctorAvailability(
                doctor_id=doctor.id, day_of_week=day,
                start_time=time(8, 0), end_time=time(20, 0),
                is_available=True))
    db.session.commit()
    return doctor


def _book(client, headers, doctor_id):
    when = datetime.utcnow() + timedelta(days=2)
    when = when.replace(hour=10, minute=0, second=0, microsecond=0)
    return client.post('/api/appointments', headers=headers, json={
        'doctor_id': doctor_id, 'appointment_date': when.isoformat(),
        'appointment_type': 'in_person'})


# ── 1) QR محلي ───────────────────────────────────────
def test_public_token_qr_generated_locally(client):
    user, headers = _user()
    _patient(user)
    body = client.get('/api/medical-record/public-token',
                      headers=headers).get_json()
    assert body['enabled'] is True
    png = base64.b64decode(body['qr_base64'])
    assert png.startswith(b'\x89PNG')
    assert body['token'] not in body['qr_base64']


def test_no_external_qr_service_in_frontend():
    for base, _dirs, files in os.walk(os.path.join(ROOT, 'src')):
        for name in files:
            if name.endswith(('.js', '.jsx')):
                text = open(os.path.join(base, name),
                            encoding='utf-8').read()
                assert 'qrserver' not in text, name


# ── 2) رؤية الطبيب والحجز ────────────────────────────
def test_unapproved_doctor_hidden_everywhere(client):
    doc_user, _ = _user('doctor')
    pending = _doctor(doc_user, verified=False, active=True,
                      fee=300, schedule=True)
    patient_user, headers = _user()
    _patient(patient_user)

    listed = client.get('/api/doctors?per_page=50').get_json()['doctors']
    assert pending.id not in [d['id'] for d in listed]
    assert client.get(f'/api/doctors/{pending.id}').status_code == 404
    slots = client.get(
        f'/api/doctors/{pending.id}/available-slots').get_json()
    assert slots['slots'] == [] and slots['bookable'] is False
    assert _book(client, headers, pending.id).status_code == 404
    sitemap = client.get('/sitemap.xml').get_data(as_text=True)
    assert f'/doctors/{pending.id}<' not in sitemap


def test_directory_doctor_visible_but_not_bookable(client):
    doc_user, _ = _user('doctor', email='directory-x@sahty.directory')
    directory = _doctor(
        doc_user, verified=False, active=True,
        license_number=f'DIR-TST-{uuid.uuid4().hex[:6]}',
        email='directory-x@sahty.directory')
    patient_user, headers = _user()
    _patient(patient_user)

    profile = client.get(f'/api/doctors/{directory.id}')
    assert profile.status_code == 200
    assert profile.get_json()['doctor']['bookable'] is False
    booked = _book(client, headers, directory.id)
    assert booked.status_code == 400
    assert 'تواصل مع العيادة' in booked.get_json()['message']
    sitemap = client.get('/sitemap.xml').get_data(as_text=True)
    assert f'/doctors/{directory.id}<' in sitemap


def test_booking_requires_schedule_and_fee(client):
    patient_user, headers = _user()
    _patient(patient_user)

    no_fee_user, _ = _user('doctor')
    no_fee = _doctor(no_fee_user, verified=True, schedule=True)
    res = _book(client, headers, no_fee.id)
    assert res.status_code == 400
    assert 'تواصل مع العيادة' in res.get_json()['message']

    no_sched_user, _ = _user('doctor')
    no_sched = _doctor(no_sched_user, verified=True, fee=300)
    res = _book(client, headers, no_sched.id)
    assert res.status_code == 400
    assert 'تواصل مع العيادة' in res.get_json()['message']

    ok_user, _ = _user('doctor')
    ok = _doctor(ok_user, verified=True, fee=300, schedule=True)
    assert _book(client, headers, ok.id).status_code == 201
    profile = client.get(f'/api/doctors/{ok.id}').get_json()['doctor']
    assert profile['bookable'] is True


# ── 3) الإسعاف ───────────────────────────────────────
def test_ambulance_request_is_record_only(client):
    user, headers = _user()
    _patient(user)
    res = client.post('/api/emergency/ambulance', headers=headers, json={
        'location_text': 'شارع التحرير', 'emergency_type': 'حادث',
        'caller_name': 'مريض', 'caller_phone': '01077776666'})
    assert res.status_code == 201
    body = res.get_json()
    assert body['dispatched'] is False
    assert body['recipient'] is None
    assert body['call_number'] == '123'
    assert 'لم يُرسَل' in body['message']
    assert '123' in body['message']
    assert 'تم إرسال' not in body['message']


# ── 4) استيراد أدوية الوصفة ──────────────────────────
def test_prescription_medication_import(client):
    patient_user, headers = _user()
    patient = _patient(patient_user)
    doc_user, _ = _user('doctor')
    doctor = _doctor(doc_user, verified=True)
    rx = Prescription(patient_id=patient.id, doctor_id=doctor.id,
                      status='active')
    db.session.add(rx)
    db.session.flush()
    db.session.add_all([
        PrescriptionItem(prescription_id=rx.id, drug_name='دواء أ',
                         dosage='500mg', form='capsule',
                         frequency='مرتين يومياً', duration='7 أيام'),
        PrescriptionItem(prescription_id=rx.id, drug_name='دواء ب',
                         dosage='10ml', form='syrup',
                         frequency='مرة يومياً', duration='أسبوعين'),
    ])
    db.session.commit()

    res = client.post(
        f'/api/medications/import-from-prescription/{rx.id}',
        headers=headers, json={})
    assert res.status_code == 201, res.get_json()
    meds = {m['name']: m for m in res.get_json()['medications']}
    assert meds['دواء أ']['form'] == 'capsule'
    assert meds['دواء أ']['duration'] == '7 أيام'
    assert meds['دواء أ']['end_date'] == (
        date.today() + timedelta(days=7)).isoformat()
    assert meds['دواء ب']['form'] == 'syrup'
    assert meds['دواء ب']['end_date'] == (
        date.today() + timedelta(days=14)).isoformat()


# ── 5) حد AI ─────────────────────────────────────────
def _exhaust(user):
    db.session.add(AIDailyUsage(
        user_id=user.id, usage_date=_cairo_today(),
        chat_count=999, image_count=999, symptom_count=999,
        mental_count=999))
    db.session.commit()


def test_quota_never_blocks_crisis_or_emergency(client):
    user, headers = _user()
    _patient(user)
    _exhaust(user)

    crisis = client.post('/api/ai/chat', headers=headers, json={
        'message': 'أفكر في الانتحار'})
    assert crisis.status_code == 200
    assert crisis.get_json()['crisis_detected'] is True
    assert '123' in crisis.get_json()['response']

    mental = client.post('/api/ai/mental-chat', headers=headers, json={
        'message': 'أريد أن أموت'})
    assert mental.status_code == 200
    assert mental.get_json()['crisis_detected'] is True

    emergency = client.post('/api/ai/chat', headers=headers, json={
        'message': 'عندي ألم في الصدر وضيق تنفس دلوقتي'})
    assert emergency.status_code == 200
    assert emergency.get_json()['emergency_detected'] is True

    symptom = client.post('/api/ai/symptom-checker-v2', headers=headers,
                          json={'symptoms': ['ألم في الصدر', 'ضيق تنفس']})
    assert symptom.status_code == 200
    assert symptom.get_json()['emergency_detected'] is True


def test_quota_never_blocks_clear_record_execution(client):
    user, headers = _user()
    _patient(user)
    _exhaust(user)
    res = client.post('/api/ai/chat', headers=headers, json={
        'message': 'عندي حساسية من البنسلين'})
    assert res.status_code == 200, res.get_json()
    assert 'بنسلين' in res.get_json()['response']


def test_429_message_has_renewal_time_only(client):
    user, headers = _user()
    _patient(user)
    _exhaust(user)
    res = client.post('/api/ai/chat', headers=headers, json={
        'message': 'ما هي أسباب الصداع؟'})
    assert res.status_code == 429
    body = res.get_json()
    assert '12:00' in body['error']
    assert '20' not in body['error']
    assert 'limit' not in body and 'used' not in body
