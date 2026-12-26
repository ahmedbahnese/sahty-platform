"""Phase 8 triple: acceptance_mode/inbox/receipt/alternative."""
import uuid
from datetime import datetime, timedelta
from werkzeug.security import generate_password_hash
from src.models.appointment import Appointment
from src.models.doctor import Doctor
from src.models.provider_foundation import OrderReceiptLog, ProviderService
from src.models.user import User, db
from src.routes.auth import _issue_session
from tests.test_order_flow import _lab_with_price, _patient

def _doctor(verified=True):
    user = User(email=f'doc-{uuid.uuid4().hex}@test.com',
                password_hash=generate_password_hash('x'),
                user_type='doctor', is_active=True)
    db.session.add(user); db.session.flush()
    doctor = Doctor(user_id=user.id, first_name='طبيب', last_name='اختبار',
                    specialization='باطنة', phone='01000000003', email=user.email, license_number='D'+uuid.uuid4().hex[:8],
                    is_verified=verified, is_active=True, consultation_fee=200)
    db.session.add(doctor); db.session.commit()
    token, _ = _issue_session(user)
    return user, doctor, {'Authorization': f'Bearer {token}'}

def test_instant_inbox_receipt_and_wrong_mode_rejected(client):
    _, _, headers = _patient()
    lab_user, reg, lab_headers, test = _lab_with_price(150)
    created = client.post('/api/orders/lab', headers=headers, json={
        'confirmed': True, 'provider_registration_id': reg.id,
        'items': [{'catalog_item_id': test.id, 'quantity': 1}]})
    assert created.status_code == 201, created.get_json()
    order = created.get_json()['order']
    assert order['acceptance_mode'] == 'instant'
    assert 'accept' in order['acceptance_actions']
    inbox = client.get('/api/provider/inbox', headers=lab_headers)
    assert inbox.status_code == 200, inbox.get_json()
    item = [x for x in inbox.get_json()['items'] if x.get('id') == order['id']][0]
    assert item['receipt']['received_at']
    detail = client.get(f"/api/orders/lab/{order['id']}", headers=lab_headers)
    assert detail.get_json()['order']['receipt']['first_opened_at']
    acted = client.post(f"/api/orders/lab/{order['id']}/transition",
                        headers=lab_headers, json={'to': 'under_review'})
    assert acted.status_code == 200, acted.get_json()
    row = OrderReceiptLog.query.filter_by(kind='lab', order_id=order['id'],
                                          provider_user_id=lab_user.id).one()
    assert row.acted_at and row.last_action == 'under_review'
    # API مباشر: وضع استقبال لا يناسب المعمل مرفوض عربيًا ولا خدمة
    before = ProviderService.query.count()
    bad = client.post('/api/provider/services', headers=lab_headers, json={
        'name': 'خدمة', 'acceptance_mode': 'appointment'})
    assert bad.status_code == 400
    assert 'لا تناسب' in bad.get_json()['message']
    assert ProviderService.query.count() == before
    good = client.post('/api/provider/services', headers=lab_headers, json={
        'name': 'تحليل', 'acceptance_mode': 'instant'})
    assert good.status_code == 201, good.get_json()
    assert good.get_json()['service']['acceptance_mode_label_ar'] == 'طلب كتالوج فوري'

def test_doctor_alternative_needs_patient_approval(client):
    _, patient, headers = _patient()
    _, doctor, doc_headers = _doctor()
    original = datetime.utcnow() + timedelta(days=3)
    appt = Appointment(patient_id=patient.id, doctor_id=doctor.id,
                       appointment_date=original, appointment_type='in_person',
                       status='scheduled')
    db.session.add(appt); db.session.commit()
    alternative = original + timedelta(days=1)
    proposed = client.post(f'/api/appointments/{appt.id}/propose-alternative',
                           headers=doc_headers,
                           json={'alternative_date': alternative.isoformat()})
    assert proposed.status_code == 200, proposed.get_json()
    row = db.session.get(Appointment, appt.id)
    assert row.appointment_date == original  # لا يسري قبل موافقة المريض
    assert row.alternative_status == 'pending'
    # API مباشر: طبيب آخر لا يقترح، ومريض آخر لا يرد
    _, _, other_doc = _doctor()
    assert client.post(f'/api/appointments/{appt.id}/propose-alternative',
                       headers=other_doc,
                       json={'alternative_date': alternative.isoformat()}).status_code == 403
    _, _, other_patient = _patient()
    assert client.post(f'/api/appointments/{appt.id}/alternative/respond',
                       headers=other_patient, json={'accept': True}).status_code == 403
    rejected = client.post(f'/api/appointments/{appt.id}/alternative/respond',
                           headers=headers, json={'accept': False})
    assert rejected.status_code == 200
    assert db.session.get(Appointment, appt.id).appointment_date == original
    client.post(f'/api/appointments/{appt.id}/propose-alternative',
                headers=doc_headers,
                json={'alternative_date': alternative.isoformat()})
    accepted = client.post(f'/api/appointments/{appt.id}/alternative/respond',
                           headers=headers, json={'accept': True})
    assert accepted.status_code == 200, accepted.get_json()
    assert db.session.get(Appointment, appt.id).appointment_date == alternative
    inbox = client.get('/api/provider/inbox', headers=doc_headers)
    item = [x for x in inbox.get_json()['items'] if x['kind'] == 'appointment'][0]
    assert item['acceptance_mode'] == 'appointment'

def test_unapproved_doctor_and_patient_inbox_rejected(client):
    _, patient, headers = _patient()
    _, doctor, doc_headers = _doctor(verified=False)
    appt = Appointment(patient_id=patient.id, doctor_id=doctor.id,
                       appointment_date=datetime.utcnow() + timedelta(days=2),
                       appointment_type='in_person', status='scheduled')
    db.session.add(appt); db.session.commit()
    res = client.post(f'/api/appointments/{appt.id}/propose-alternative',
                      headers=doc_headers,
                      json={'alternative_date': (datetime.utcnow() + timedelta(days=4)).isoformat()})
    assert res.status_code == 403
    assert 'قبل الاعتماد' in res.get_json()['message']
    assert client.get('/api/provider/inbox', headers=headers).status_code == 403
