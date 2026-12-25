"""العلامات الحيوية بسطر واحد، توحيد ملفي المريض والأسرة، وQR الشامل."""
import uuid
from datetime import date

from src.models.user import db
from src.models.terms import CURRENT_TERMS_VERSION
from src.models.patient import Patient
from src.models.medical_record import LabTest, ECGRecord
from src.models.family_health import FamilyGroup, FamilyMember

VITAL = {
    'reading_date': '2026-12-21', 'reading_time': '09:30',
    'temperature': '37.2', 'heart_rate': '82', 'respiratory_rate': '16',
    'blood_pressure': '120/80', 'spo2': '98', 'blood_sugar': '110',
}


def _register(client):
    email = f"vitals-{uuid.uuid4().hex[:8]}@example.org"
    res = client.post('/api/auth/register', json={
        'email': email, 'password': 'password123', 'user_type': 'patient', 'terms_version': CURRENT_TERMS_VERSION,
        'first_name': 'علامات', 'last_name': 'حيوية', 'phone': '01098765432',
    })
    assert res.status_code == 201, res.get_json()
    patient = Patient.query.filter_by(email=email).first()
    return {'Authorization': f"Bearer {res.get_json()['token']}"}, patient


def test_patient_vital_signs_crud_and_report(client):
    headers, patient = _register(client)
    res = client.post('/api/medical-record/vital-signs', json=VITAL, headers=headers)
    assert res.status_code == 201, res.get_json()
    row = res.get_json()
    assert row['temperature'] == '37.2' and row['blood_pressure'] == '120/80'
    assert row['reading_date'] == '2026-12-21' and row['reading_time'] == '09:30'

    rows = client.get('/api/medical-record/vital-signs', headers=headers).get_json()
    assert len(rows) == 1

    res = client.put(f"/api/medical-record/vital-signs/{row['id']}",
                     json={'heart_rate': '90'}, headers=headers)
    assert res.get_json()['heart_rate'] == '90'

    report = client.get('/api/medical-record/report', headers=headers).get_json()
    assert report['vital_signs'][0]['spo2'] == '98'
    summary = client.get('/api/medical-record/clinical-summary', headers=headers).get_json()
    assert summary['vital_signs'][0]['blood_sugar'] == '110'

    # مريض آخر لا يرى ولا يحذف قراءة غيره
    other_headers, _ = _register(client)
    assert client.get('/api/medical-record/vital-signs',
                      headers=other_headers).get_json() == []
    assert client.delete(f"/api/medical-record/vital-signs/{row['id']}",
                         headers=other_headers).status_code == 404

    assert client.delete(f"/api/medical-record/vital-signs/{row['id']}",
                         headers=headers).status_code == 200
    assert client.get('/api/medical-record/vital-signs', headers=headers).get_json() == []


def test_family_member_vital_signs_same_section(client):
    headers, patient = _register(client)
    group = FamilyGroup(name='أسرة اختبار', owner_user_id=patient.user_id)
    db.session.add(group)
    db.session.flush()
    member = FamilyMember(group_id=group.id, first_name='فرد', last_name='أسرة',
                          relationship='ابن')
    db.session.add(member)
    db.session.commit()

    url = f'/api/family/members/{member.id}/vital-signs'
    res = client.post(url, json=VITAL, headers=headers)
    assert res.status_code == 201, res.get_json()
    assert client.get(url, headers=headers).get_json()[0]['respiratory_rate'] == '16'

    report = client.get(f'/api/family/members/{member.id}/report',
                        headers=headers).get_json()
    assert report['vital_signs'][0]['temperature'] == '37.2'

    other_headers, _ = _register(client)
    assert client.get(url, headers=other_headers).status_code in (403, 404)


def test_qr_opens_full_record_with_attachments(client):
    headers, patient = _register(client)
    img = 'data:image/png;base64,iVBORw0KGgo='
    db.session.add_all([
        LabTest(patient_id=patient.id, test_name='صورة دم', test_date=date.today(),
                result_value='13.5', unit='g/dL', attachment_data=img),
        ECGRecord(patient_id=patient.id, ecg_date=date.today(),
                  findings='طبيعي', attachment_data=img),
    ])
    db.session.commit()
    client.post('/api/medical-record/vital-signs', json=VITAL, headers=headers)

    tok = client.get('/api/medical-record/public-token', headers=headers).get_json()
    assert tok['enabled'] is True
    pub = client.get(f"/api/medical-record/public/{tok['token']}")
    assert pub.status_code == 200
    data = pub.get_json()
    assert data['full_record'] is True and data['read_only'] is True
    assert data['lab_tests'][0]['attachment_data'] == img
    assert data['ecg_records'][0]['attachment_data'] == img
    assert data['vital_signs'][0]['blood_pressure'] == '120/80'
    for section in ('diseases', 'surgeries', 'vaccinations', 'radiology',
                    'blood_gas', 'medical_history'):
        assert section in data
    # بلا معرفات داخلية أو رقم قومي أو عنوان
    assert 'patient_id' not in data['lab_tests'][0]
    assert 'national_id' not in data['patient']
    assert 'address' not in data['patient']
