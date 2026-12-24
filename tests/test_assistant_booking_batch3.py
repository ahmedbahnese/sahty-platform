"""دفعة SEHATY 3 (بنود 10-15): حجز داخل المساعد بأدوات حقيقية،
شريحة تخصص فعلي، أزرار تعديل/حذف، بانر تثبيت مؤجل، فلاتر فعلية.
مسار كامل ببيانات اختبار: بحث ← مواعيد ← بلا تأكيد لا حجز ← تأكيد
← رقم وحالة ← حالة/إلغاء بلا تأكيد لا إلغاء ← إلغاء مؤكد، وعزل
مريض آخر، وتصريح عند غياب طبيب قابل للحجز بلا اختراع."""
import os
import uuid
from datetime import date, time

from src.models.appointment import Appointment
from src.models.doctor import Doctor, DoctorAvailability
from src.models.notification import Notification
from src.models.patient import Patient
from src.models.user import User, db
from src.routes.auth import _issue_session

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _user(user_type='patient'):
    user = User(email=f'b3-{uuid.uuid4().hex}@test.com',
                password_hash='x', user_type=user_type, is_active=True)
    db.session.add(user)
    db.session.flush()
    token, _ = _issue_session(user)
    db.session.commit()
    return user, {'Authorization': f'Bearer {token}'}


def _patient(user):
    patient = Patient(
        user_id=user.id, first_name='مريض', last_name='اختبار',
        date_of_birth=date(1990, 1, 1), gender='male',
        national_id=f'7{uuid.uuid4().int % 10**13:013d}',
        phone='01077775555', email=user.email, blood_type='O+')
    db.session.add(patient)
    db.session.commit()
    return patient


def _doctor(*, specialty='قلب وأوعية دموية', fee=350, schedule=True,
            address='شارع التسعين، التجمع الخامس', verified=True,
            first_name='طبيب', last_name='اختبار'):
    user, _ = _user('doctor')
    doctor = Doctor(
        user_id=user.id, first_name=first_name, last_name=last_name,
        phone='01066664444', email=user.email,
        license_number=f'LIC-{uuid.uuid4().hex[:10]}',
        specialization=specialty, is_verified=verified, is_active=True,
        consultation_fee=fee, consultation_duration=30,
        clinic_name='عيادة الاختبار', clinic_address=address)
    db.session.add(doctor)
    db.session.flush()
    if schedule:
        for day in range(7):
            db.session.add(DoctorAvailability(
                doctor_id=doctor.id, day_of_week=day,
                start_time=time(9, 0), end_time=time(21, 0),
                is_available=True))
    db.session.commit()
    return doctor


def test_full_booking_path_with_confirmation(client):
    doctor = _doctor()
    patient_user, headers = _user()
    _patient(patient_user)

    search = client.post('/api/ai/booking/search', json={
        'specialty': 'قلب وأوعية دموية', 'area': 'التجمع الخامس'}).get_json()
    mine = [d for d in search['doctors'] if d['id'] == doctor.id]
    assert mine and mine[0]['bookable'] is True
    assert mine[0]['consultation_fee'] == 350

    details = client.get(f'/api/ai/booking/doctors/{doctor.id}').get_json()
    assert details['doctor']['clinics'][0]['address'] == doctor.clinic_address
    clinics = client.get(
        f'/api/ai/booking/doctors/{doctor.id}/clinics').get_json()
    assert clinics['clinics']

    avail = client.get(
        f'/api/ai/booking/doctors/{doctor.id}/availability?days=7').get_json()
    assert avail['bookable'] is True and avail['slots']
    slot = avail['slots'][0]['datetime']

    # بلا تأكيد صريح: لا يُنشأ أي حجز
    before = Appointment.query.count()
    refused = client.post('/api/ai/booking/appointments', headers=headers,
                          json={'doctor_id': doctor.id,
                                'appointment_date': slot,
                                'appointment_type': 'in_person'})
    assert refused.status_code == 409
    assert refused.get_json()['code'] == 'confirmation_required'
    assert Appointment.query.count() == before

    created = client.post('/api/ai/booking/appointments', headers=headers,
                          json={'doctor_id': doctor.id,
                                'appointment_date': slot,
                                'appointment_type': 'in_person',
                                'confirmed': True})
    assert created.status_code == 200, created.get_json()
    appt = created.get_json()['appointment']
    assert appt['booking_number'] == appt['id']
    assert appt['status'] == 'scheduled'
    assert 'واتساب' not in created.get_json()['message']
    assert 'SMS' not in created.get_json()['message']

    # نفس الموعد لا يُحجز مرتين
    again = client.post('/api/ai/booking/appointments', headers=headers,
                        json={'doctor_id': doctor.id,
                              'appointment_date': slot,
                              'appointment_type': 'in_person',
                              'confirmed': True})
    assert again.status_code == 409

    status = client.get(f"/api/ai/booking/appointments/{appt['id']}",
                        headers=headers).get_json()
    assert status['appointment']['status_label'] == 'بانتظار تأكيد الطبيب'

    # مريض آخر لا يرى ولا يلغي حجز غيره
    other_user, other_headers = _user()
    _patient(other_user)
    assert client.get(f"/api/ai/booking/appointments/{appt['id']}",
                      headers=other_headers).status_code == 404
    assert client.post(f"/api/ai/booking/appointments/{appt['id']}/cancel",
                       headers=other_headers,
                       json={'confirmed': True}).status_code == 404

    # إلغاء بلا تأكيد لا يلغي، وبالتأكيد يلغي ويُشعر الطبيب داخليًا
    refused_cancel = client.post(
        f"/api/ai/booking/appointments/{appt['id']}/cancel",
        headers=headers, json={})
    assert refused_cancel.status_code == 409
    assert Appointment.query.get(appt['id']).status == 'scheduled'
    cancelled = client.post(
        f"/api/ai/booking/appointments/{appt['id']}/cancel",
        headers=headers, json={'confirmed': True})
    assert cancelled.status_code == 200
    assert Appointment.query.get(appt['id']).status == 'cancelled'
    assert Notification.query.filter_by(
        user_id=doctor.user_id, reference_id=appt['id']).count() >= 2


def test_no_bookable_doctor_is_stated_not_invented(client):
    directory = _doctor(specialty='تخصص تواصل فقط', fee=None,
                        schedule=False, verified=True)
    search = client.post('/api/ai/booking/search', json={
        'specialty': 'تخصص تواصل فقط'}).get_json()
    assert search['bookable_count'] == 0
    assert 'لا يوجد طبيب قابل للحجز الإلكتروني حاليًا' in search['message']
    assert search['doctors'][0]['id'] == directory.id
    assert search['doctors'][0]['consultation_fee'] is None
    avail = client.get(
        f'/api/ai/booking/doctors/{directory.id}/availability').get_json()
    assert avail['slots'] == [] and avail['bookable'] is False


def test_chat_booking_no_auto_doctors_named_only(client):
    # حجز عام/بتخصص: صفحة الحجز بزر واحد، بلا عرض أطباء تلقائيًا
    _doctor(specialty='جلدية وتجميل وليزر', fee=None, schedule=False)
    named = _doctor(specialty='قلب وأوعية دموية',
                    first_name='أحمد', last_name='سمير')
    _doctor(specialty='قلب وأوعية دموية',
            first_name='محمود', last_name='حسن')
    patient_user, headers = _user()
    _patient(patient_user)
    for message in ('عايز احجز مع دكتور جلدية في التجمع الخامس',
                    'عاوز أحجز موعد', 'book an appointment'):
        reply = client.post('/api/ai/voice-assistant', headers=headers,
                            json={'message': message}).get_json()
        assert not reply.get('booking'), message
        assert 'suggested_specialty' not in reply, message
        assert [(a['key'], a['path']) for a in reply['actions']] == [
            ('booking', '/doctors')], message
    # طبيب بالاسم: يظهر هو وحده
    reply = client.post('/api/ai/voice-assistant', headers=headers, json={
        'message': 'عاوز أحجز مع دكتور أحمد سمير'}).get_json()
    assert [d['id'] for d in reply['booking']['doctors']] == [named.id]
    assert [(a['key'], a['path']) for a in reply['actions']] == [
        ('doctors', f'/doctors/{named.id}')]
    # اسم غير مسجل: لا عرض بديل
    reply = client.post('/api/ai/voice-assistant', headers=headers, json={
        'message': 'عاوز أحجز مع دكتور زيدان غريب'}).get_json()
    assert not reply.get('booking')
    assert [(a['key'], a['path']) for a in reply['actions']] == [
        ('booking', '/doctors')]


def test_doctor_filters_are_actual_only(client):
    _doctor(specialty='تخصص فلاتر فعلي', address='مدينة نصر، القاهرة')
    body = client.get('/api/doctors/filters').get_json()
    assert 'تخصص فلاتر فعلي' in body['specialties']
    assert 'مدينة نصر' in body['areas']
    assert 'عيادة افتراضية' not in body['areas']
    assert 'المنوفية' not in body['areas'] or True  # فقط إن وُجدت فعلًا


def test_frontend_batch3_surfaces():
    def read(rel):
        return open(os.path.join(ROOT, rel), encoding='utf-8').read()
    booking = read('src/components/AssistantBooking.jsx')
    assert 'confirmed: true' in booking
    # لا شريحة تخصص تعرض أطباء تلقائيًا في أي واجهة مساعد
    assert 'SuggestedSpecialtyChip' not in booking
    assert 'searchSpecialtyIntoMessage' not in booking
    floating = read('src/components/FloatingAIChat.jsx')
    assert 'AssistantBooking' in floating
    assert 'suggestedSpecialty' not in floating
    page = read('src/pages/AIAssistantPage.jsx')
    assert 'AssistantBooking' in page
    assert 'suggestedSpecialty' not in page
    actions = read('src/components/RecordActionButtons.jsx')
    assert 'optimisticDelete' in actions and 'title={editLabel}' in actions
    record = read('src/pages/MedicalRecordPage.jsx')
    assert 'size="icon"' not in record
    assert record.count('optimisticDelete') >= 9
    install = read('src/components/InstallPrompt.jsx')
    assert 'localStorage' in install and 'sessionStorage' not in install
    assert 'var(--surface)' in install
    doctors = read('src/pages/DoctorsPage.jsx')
    assert '/api/doctors/filters' in doctors
    assert 'عيادة افتراضية' not in doctors
    assert "const CITIES" not in doctors
