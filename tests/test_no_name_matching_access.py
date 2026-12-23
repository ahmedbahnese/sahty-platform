"""الاسم وحده لا يمنح جهة وصولًا لطلب قديم؛ معرف التسجيل الثابت فقط."""
import uuid
from datetime import date

from werkzeug.security import generate_password_hash

from src.models.lab_radiology import LabRequest
from src.models.patient import Patient
from src.models.provider import ProviderRegistration
from src.models.user import db, User
from flask import g

from src.services.order_flow import can_access_order


def _user(user_type):
    email = f"name-{user_type}-{uuid.uuid4().hex[:10]}@test.com"
    user = User(username=email.split('@')[0], email=email,
                password_hash=generate_password_hash('Secure123!'),
                user_type=user_type, is_active=True)
    db.session.add(user); db.session.commit()
    return user


def _headers(client, user):
    resp = client.post('/api/auth/login',
                       json={'identifier': user.email,
                             'password': 'Secure123!'})
    assert resp.status_code == 200, resp.get_json()
    return {'Authorization': f"Bearer {resp.get_json()['token']}"}


def test_legacy_name_only_lab_order_not_visible_to_same_name_lab(client):
    lab_user = _user('lab')
    reg = ProviderRegistration(
        user_id=lab_user.id, provider_type='lab',
        legal_name=f'معمل النور {uuid.uuid4().hex[:8]}', license_number='LAB-1',
        phone='01000000000', address='شارع', city='القاهرة',
        details={'published': True}, status='approved')
    db.session.add(reg)
    patient_user = _user('patient')
    patient = Patient(
        user_id=patient_user.id, first_name='مريض', last_name='اختبار',
        date_of_birth=date(1990, 1, 1), gender='male',
        national_id=f"2{uuid.uuid4().int % 10**13:013d}",
        phone='01011112222', email=patient_user.email)
    db.session.add(patient); db.session.commit()
    legacy = LabRequest(patient_id=patient.id,
                        requesting_user_id=patient_user.id,
                        test_name='CBC', lab_center_name=reg.legal_name,
                        provider_registration_id=None, status='requested')
    assigned = LabRequest(patient_id=patient.id,
                          requesting_user_id=patient_user.id,
                          test_name='CBC', lab_center_name=reg.legal_name,
                          provider_registration_id=reg.id,
                          status='requested')
    db.session.add_all([legacy, assigned]); db.session.commit()

    # سياق طلب صريح: g قد يحمل دور اختبار سابق في نفس الجلسة
    with client.application.test_request_context():
        g.current_role = 'lab'
        g.role_switched = False
        assert can_access_order(lab_user, 'lab', legacy) is False
        assert can_access_order(lab_user, 'lab', assigned) is True

    headers = _headers(client, lab_user)
    listed = client.get('/api/lab-requests', headers=headers)
    assert listed.status_code == 200, listed.get_json()
    ids = [row['id'] for row in listed.get_json()]
    assert legacy.id not in ids and assigned.id in ids
    assert client.get(f'/api/lab-requests/{legacy.id}',
                      headers=headers).status_code == 403
    assert client.put(f'/api/lab-requests/{legacy.id}/approve',
                      headers=headers, json={}).status_code == 403
