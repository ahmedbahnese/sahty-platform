"""BMI من الطول والوزن للمريض وفرد الأسرة، في البطاقة والتقرير وQR."""
import uuid

from src.models.user import db
from src.models.terms import CURRENT_TERMS_VERSION
from src.models.patient import Patient
from src.models.family_health import FamilyGroup, FamilyMember
from src.services.bmi import bmi_info, parse_body_measure


def _register(client):
    email = f"bmi-{uuid.uuid4().hex[:8]}@example.org"
    res = client.post('/api/auth/register', json={
        'email': email, 'password': 'password123', 'user_type': 'patient', 'terms_version': CURRENT_TERMS_VERSION,
        'first_name': 'مؤشر', 'last_name': 'كتلة', 'phone': '01098765432',
    })
    assert res.status_code == 201, res.get_json()
    patient = Patient.query.filter_by(email=email).first()
    return {'Authorization': f"Bearer {res.get_json()['token']}"}, patient


def test_bmi_categories_and_validation():
    assert bmi_info(170, 70, 30)['bmi'] == 24.2
    assert bmi_info(170, 70, 30)['bmi_category'] == 'ضمن النطاق الطبيعي'
    assert bmi_info(170, 50, 30)['bmi_category'] == 'نقص الوزن'
    assert bmi_info(170, 80, 30)['bmi_category'] == 'زيادة الوزن'
    assert bmi_info(170, 95, 30)['bmi_category'] == 'سمنة'
    child = bmi_info(120, 30, 8)
    assert child['bmi_category'] == 'يحتاج تقييم حسب العمر'
    assert 'لا بتصنيف البالغين' in child['bmi_note']
    assert bmi_info(None, 70)['bmi'] is None
    assert parse_body_measure('abc', 'height')[1]
    assert parse_body_measure(999, 'weight')[1]
    assert parse_body_measure('', 'height') == (None, None)


def test_patient_bmi_updates_everywhere(client):
    headers, patient = _register(client)
    res = client.put('/api/medical-record/patient-vitals',
                     json={'height': 170, 'weight': 70,
                           'date_of_birth': '1996-01-01'}, headers=headers)
    assert res.status_code == 200, res.get_json()
    assert res.get_json()['bmi'] == 24.2

    profile = client.get('/api/medical-record/patient-profile',
                         headers=headers).get_json()
    assert profile['bmi_category'] == 'ضمن النطاق الطبيعي'
    assert 'لا تشخيص' in profile['bmi_note']

    report = client.get('/api/medical-record/report', headers=headers).get_json()
    assert report['patient']['bmi'] == 24.2

    tok = client.get('/api/medical-record/public-token', headers=headers).get_json()
    pub = client.get(f"/api/medical-record/public/{tok['token']}").get_json()
    assert pub['patient']['bmi'] == 24.2
    assert pub['patient']['bmi_category'] == 'ضمن النطاق الطبيعي'

    # تعديل الوزن من الإعدادات ينعكس فورًا في التقرير وQR بلا BMI مخزن
    res = client.put('/api/auth/profile', json={'weight': 95}, headers=headers)
    assert res.status_code == 200, res.get_json()
    report = client.get('/api/medical-record/report', headers=headers).get_json()
    assert report['patient']['bmi'] == 32.9
    assert report['patient']['bmi_category'] == 'سمنة'
    pub = client.get(f"/api/medical-record/public/{tok['token']}").get_json()
    assert pub['patient']['bmi'] == 32.9

    bad = client.put('/api/medical-record/patient-vitals',
                     json={'height': 'طويل'}, headers=headers)
    assert bad.status_code == 400


def test_family_member_height_weight_bmi_and_report(client):
    headers, patient = _register(client)
    group = FamilyGroup(name='أسرة BMI', owner_user_id=patient.user_id)
    db.session.add(group)
    db.session.commit()

    res = client.post(f'/api/family/groups/{group.id}/members', json={
        'first_name': 'فرد', 'last_name': 'أسرة', 'relationship': 'ابن',
        'date_of_birth': '1996-01-01', 'height': 180, 'weight': 90,
    }, headers=headers)
    assert res.status_code == 201, res.get_json()
    member = res.get_json()['member']
    assert member['height'] == 180 and member['weight'] == 90
    assert member['bmi'] == 27.8
    assert member['bmi_category'] == 'زيادة الوزن'

    res = client.put(f"/api/family/members/{member['id']}",
                     json={'weight': 75}, headers=headers)
    assert res.status_code == 200, res.get_json()
    assert res.get_json()['member']['bmi'] == 23.1
    assert res.get_json()['member']['bmi_category'] == 'ضمن النطاق الطبيعي'

    report = client.get(f"/api/family/members/{member['id']}/report",
                        headers=headers).get_json()
    assert report['member']['bmi'] == 23.1
    assert 'لا تشخيص' in report['member']['bmi_note']

    bad = client.put(f"/api/family/members/{member['id']}",
                     json={'height': 999}, headers=headers)
    assert bad.status_code == 400

    other_headers, _ = _register(client)
    assert client.get(f"/api/family/members/{member['id']}/report",
                      headers=other_headers).status_code in (403, 404)
    assert FamilyMember.query.get(member['id']).weight == 75
