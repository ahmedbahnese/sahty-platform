"""كارت الطوارئ: QR يفتح ملخص الملف للقراءة فقط برمز قابل للإلغاء/التجديد."""
import base64
import uuid
from datetime import date

from src.models.user import db
from src.models.terms import CURRENT_TERMS_VERSION
from src.models.patient import Patient, Allergy
from src.models.medical_record import Disease
from src.models.medication import Medication
from src.models.emergency import EmergencyShareToken


def _register_patient(client, first='اختبار'):
    email = f"emg-card-{uuid.uuid4().hex[:8]}@example.org"
    res = client.post('/api/auth/register', json={
        'email': email, 'password': 'password123', 'user_type': 'patient', 'terms_version': CURRENT_TERMS_VERSION,
        'first_name': first, 'last_name': 'طوارئ', 'phone': '01098765432',
    })
    assert res.status_code == 201, res.get_json()
    patient = Patient.query.filter_by(email=email).first()
    assert patient is not None
    return {'Authorization': f"Bearer {res.get_json()['token']}"}, patient


def _seed_record(patient):
    patient.blood_type = 'O+'
    patient.emergency_contact_name = 'جهة اختبار'
    patient.emergency_contact_phone = '01000000001'
    db.session.add_all([
        Allergy(patient_id=patient.id, allergen='بنسلين', severity='severe'),
        Disease(patient_id=patient.id, name='سكري', status='chronic'),
        Medication(patient_id=patient.id, name='ميتفورمين', dosage='500mg',
                   frequency='مرتين يوميًا', start_date=date.today(),
                   is_active=True),
    ])
    db.session.commit()


def _token_from_url(url):
    return url.rstrip('/').rsplit('/', 1)[-1]


def test_qr_opens_readonly_summary_without_national_id(client):
    headers, patient = _register_patient(client)
    _seed_record(patient)
    res = client.get('/api/emergency/qr', headers=headers)
    assert res.status_code == 200, res.get_json()
    data = res.get_json()
    assert data['share']['enabled'] is True
    assert '/public-record/' in data['share']['public_url']
    assert 'national_id' not in data['card']
    # QR صورة PNG صالحة
    assert base64.b64decode(data['qr_base64'])[:8] == b'\x89PNG\r\n\x1a\n'

    token = _token_from_url(data['share']['public_url'])
    # الرمز نفسه غير محفوظ في القاعدة — تجزئته فقط
    row = EmergencyShareToken.query.filter_by(patient_id=patient.id).first()
    assert row is not None and row.token_hash != token and len(row.token_hash) == 64

    pub = client.get(f'/api/medical-record/public/{token}')
    assert pub.status_code == 200, pub.get_json()
    body = pub.get_json()
    assert body['read_only'] is True
    assert body['patient']['blood_type'] == 'O+'
    assert body['patient']['emergency_contact_phone'] == '01000000001'
    assert body['allergies'][0]['allergen'] == 'بنسلين'
    assert body['active_diseases'][0]['name'] == 'سكري'
    assert body['current_medications'][0]['name'] == 'ميتفورمين'
    assert 'national_id' not in str(body) and 'address' not in str(body)


def test_rotate_and_revoke_invalidate_old_token(client):
    headers, patient = _register_patient(client)
    _seed_record(patient)
    old = _token_from_url(
        client.get('/api/emergency/qr', headers=headers).get_json()['share']['public_url'])

    res = client.post('/api/emergency/share-token/rotate', headers=headers)
    assert res.status_code == 200
    new = _token_from_url(res.get_json()['share']['public_url'])
    assert new != old
    assert client.get(f'/api/medical-record/public/{old}').status_code == 404
    assert client.get(f'/api/medical-record/public/{new}').status_code == 200

    res = client.post('/api/emergency/share-token/revoke', headers=headers)
    assert res.status_code == 200
    assert res.get_json()['share']['enabled'] is False
    gone = client.get(f'/api/medical-record/public/{new}')
    assert gone.status_code == 404
    assert 'patient' not in gone.get_json()

    # إعادة التفعيل برمز جديد لا يعيد القديم
    res = client.post('/api/emergency/share-token/enable', headers=headers)
    assert res.status_code == 200
    revived = _token_from_url(res.get_json()['share']['public_url'])
    assert revived not in (old, new)
    assert client.get(f'/api/medical-record/public/{revived}').status_code == 200


def test_wrong_token_and_patient_isolation(client):
    headers_a, patient_a = _register_patient(client, first='أول')
    _seed_record(patient_a)
    headers_b, patient_b = _register_patient(client, first='ثاني')
    _seed_record(patient_b)

    wrong = client.get('/api/medical-record/public/' + 'x' * 43)
    assert wrong.status_code == 404
    assert wrong.get_json() == {'message': 'هذا الرابط غير صالح أو تم إلغاؤه'}

    token_a = _token_from_url(
        client.get('/api/emergency/qr', headers=headers_a).get_json()['share']['public_url'])
    token_b = _token_from_url(
        client.get('/api/emergency/qr', headers=headers_b).get_json()['share']['public_url'])
    assert token_a != token_b
    body_a = client.get(f'/api/medical-record/public/{token_a}').get_json()
    assert 'أول' in body_a['patient']['name']

    # إلغاء أ لا يمس ب
    client.post('/api/emergency/share-token/revoke', headers=headers_a)
    assert client.get(f'/api/medical-record/public/{token_a}').status_code == 404
    assert client.get(f'/api/medical-record/public/{token_b}').status_code == 200

    # public-token يرجع رمز صاحبه نفسه
    mine = client.get('/api/medical-record/public-token', headers=headers_b)
    assert mine.status_code == 200
    assert mine.get_json()['token'] == token_b
