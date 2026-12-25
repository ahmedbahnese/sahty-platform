"""سجل الزيارات: تلقائي من المواعيد بلا تكرار + يدوي مستقل."""
import uuid
from datetime import datetime

from werkzeug.security import generate_password_hash

from src.models.user import db, User
from src.models.terms import CURRENT_TERMS_VERSION
from src.models.patient import Patient
from src.models.doctor import Doctor
from src.models.appointment import Appointment
from src.models.family_health import FamilyGroup, FamilyMember


def _register(client):
    email = f"visits-{uuid.uuid4().hex[:8]}@example.org"
    res = client.post('/api/auth/register', json={
        'email': email, 'password': 'password123', 'user_type': 'patient', 'terms_version': CURRENT_TERMS_VERSION,
        'first_name': 'زائر', 'last_name': 'تجربة', 'phone': '01098765432',
    })
    assert res.status_code == 201, res.get_json()
    patient = Patient.query.filter_by(email=email).first()
    return {'Authorization': f"Bearer {res.get_json()['token']}"}, patient


def test_visit_log_auto_from_appointments_and_manual(client):
    headers, patient = _register(client)
    suffix = uuid.uuid4().hex[:8]
    doc_user = User(email=f"d-{suffix}@example.org",
                    password_hash=generate_password_hash('password123'),
                    user_type='doctor')
    db.session.add(doc_user)
    db.session.flush()
    doctor = Doctor(user_id=doc_user.id, first_name='طبيب', last_name='قلب',
                    specialization='قلب', phone='01098765432',
                    license_number=f'LIC-{suffix}',
                    clinic_name='عيادة القلب', email=doc_user.email)
    db.session.add(doctor)
    db.session.commit()
    appt = Appointment(patient_id=patient.id, doctor_id=doctor.id,
                       appointment_date=datetime(2026, 12, 20, 10, 30),
                       appointment_type='in_person', status='completed',
                       reason='متابعة ضغط')
    cancelled = Appointment(patient_id=patient.id, doctor_id=doctor.id,
                            appointment_date=datetime(2026, 12, 19, 9, 0),
                            appointment_type='in_person', status='cancelled')
    db.session.add_all([appt, cancelled])
    db.session.commit()

    rows = client.get('/api/medical-record/visit-log', headers=headers).get_json()
    auto = [r for r in rows if r['source'] == 'appointment']
    assert len(auto) == 1
    assert auto[0]['appointment_id'] == appt.id
    assert auto[0]['visit_date'] == '2026-12-20'
    assert auto[0]['visit_time'] == '10:30'
    assert 'قلب' in auto[0]['provider']

    # تحديث ثانٍ لا يكرر التلقائي
    rows2 = client.get('/api/medical-record/visit-log', headers=headers).get_json()
    assert len([r for r in rows2 if r['source'] == 'appointment']) == 1

    # إدخال يدوي خارج المنصة ثم حذفه لا يمس الموعد الأصلي
    manual = client.post('/api/medical-record/visit-log', json={
        'visit_date': '2026-12-21', 'visit_time': '12:00',
        'provider': 'تحليل صورة دم', 'place': 'معمل خارجي',
        'reason': 'فحص دوري', 'result_notes': 'طبيعي',
        'follow_up_date': '2027-01-21',
    }, headers=headers)
    assert manual.status_code == 201, manual.get_json()
    assert manual.get_json()['source'] == 'manual'
    mid = manual.get_json()['id']
    assert client.delete(f'/api/medical-record/visit-log/{mid}',
                         headers=headers).status_code == 200
    assert db.session.get(Appointment, appt.id) is not None
    rows3 = client.get('/api/medical-record/visit-log', headers=headers).get_json()
    assert len(rows3) == 1 and rows3[0]['source'] == 'appointment'

    # يظهر في التقرير وQR
    report = client.get('/api/medical-record/report', headers=headers).get_json()
    assert len(report['visit_log']) == 1
    tok = client.get('/api/medical-record/public-token', headers=headers).get_json()
    pub = client.get(f"/api/medical-record/public/{tok['token']}").get_json()
    assert len(pub['visit_log']) == 1
    assert 'appointment_id' not in pub['visit_log'][0]


def test_family_member_visit_log_and_record_details(client):
    headers, patient = _register(client)
    group = FamilyGroup(name='أسرة زيارات', owner_user_id=patient.user_id)
    db.session.add(group)
    db.session.commit()
    member = FamilyMember(group_id=group.id, first_name='فرد', last_name='أسرة',
                          relationship='ابن')
    db.session.add(member)
    db.session.commit()

    res = client.post(f'/api/family/members/{member.id}/visit-log', json={
        'visit_date': '2026-12-21', 'provider': 'د. أسنان', 'place': 'عيادة',
    }, headers=headers)
    assert res.status_code == 201, res.get_json()
    assert res.get_json()['source'] == 'manual'

    rec = client.post(f'/api/family/members/{member.id}/records', json={
        'record_type': 'disease', 'title': 'سكري', 'date': '2026-12-21',
        'details': {'اسم المرض *': 'سكري', 'الحالة': 'مزمن', 'الطبيب المعالج': 'د. باطنة'},
    }, headers=headers)
    assert rec.status_code == 201, rec.get_json()
    assert rec.get_json()['record']['details']['الحالة'] == 'مزمن'

    report = client.get(f'/api/family/members/{member.id}/report',
                        headers=headers).get_json()
    assert len(report['visit_log']) == 1
    assert report['records'][0]['details']['الطبيب المعالج'] == 'د. باطنة'
