"""طلب شراء دواء من وصفة المنصة: ملكية، حالة، بنود كاملة، صيدلية معتمدة."""
import json
import uuid
from datetime import date

from werkzeug.security import generate_password_hash

from src.models.user import db, User
from src.models.terms import CURRENT_TERMS_VERSION
from src.models.patient import Patient
from src.models.doctor import Doctor
from src.models.provider import ProviderRegistration
from src.models.prescription import Prescription, PrescriptionItem


def _register_patient(client):
    email = f"rx-order-{uuid.uuid4().hex[:8]}@example.org"
    res = client.post('/api/auth/register', json={
        'email': email, 'password': 'password123', 'user_type': 'patient', 'terms_version': CURRENT_TERMS_VERSION,
        'first_name': 'اختبار', 'last_name': 'وصفة', 'phone': '01098765432',
    })
    assert res.status_code == 201, res.get_json()
    patient = Patient.query.filter_by(email=email).first()
    assert patient is not None
    return {'Authorization': f"Bearer {res.get_json()['token']}"}, patient


def _make_doctor():
    suffix = uuid.uuid4().hex[:8]
    user = User(email=f"rx-doc-{suffix}@example.org",
                password_hash=generate_password_hash('password123'),
                user_type='doctor')
    db.session.add(user)
    db.session.flush()
    doctor = Doctor(user_id=user.id, first_name='طبيب', last_name='اختبار',
                    phone='01098765432', email=user.email,
                    license_number=f'LIC-{suffix}', specialization='باطنة')
    db.session.add(doctor)
    db.session.commit()
    return doctor


def _make_pharmacy(demo=False):
    suffix = uuid.uuid4().hex[:8]
    email = f"pharmacy-{suffix}@sahty.app" if demo else f"pharmacy-{suffix}@example.org"
    user = User(email=email, password_hash=generate_password_hash('password123'),
                user_type='pharmacy')
    db.session.add(user)
    db.session.flush()
    reg = ProviderRegistration(
        user_id=user.id, provider_type='pharmacy',
        legal_name='صيدلية اختبار حقيقية', license_number=f'PH-{suffix}',
        phone='01098765432', address='عنوان اختبار', city='القاهرة',
        status='approved',
    )
    db.session.add(reg)
    db.session.commit()
    return reg


def _make_rx(patient, doctor, status='active'):
    rx = Prescription(patient_id=patient.id, doctor_id=doctor.id, status=status)
    db.session.add(rx)
    db.session.flush()
    db.session.add(PrescriptionItem(
        prescription_id=rx.id, drug_name='دواء اختبار', generic_name='Generic',
        dosage='500 مجم', form='أقراص', frequency='مرتان يومياً',
        duration='7 أيام', quantity='14 قرص', instructions='بعد الأكل',
    ))
    db.session.commit()
    return rx


def _order(client, headers, rx_id, pharmacy_id=None, **extra):
    body = {'order_type': 'from_prescription', 'source_prescription_id': rx_id, **extra}
    if pharmacy_id is not None:
        body['preferred_pharmacy_id'] = pharmacy_id
    return client.post('/api/pharmacy-orders', headers=headers, json=body)


def test_order_from_own_active_prescription(client):
    headers, patient = _register_patient(client)
    rx = _make_rx(patient, _make_doctor())
    pharmacy = _make_pharmacy()
    # أدوية يدوية مخالفة لازم تتجاهل — البنود من الوصفة كما هي
    res = _order(client, headers, rx.id, pharmacy.id,
                 medications_json='[{"name": "دواء مزيف", "dosage": "999"}]')
    assert res.status_code == 201, res.get_json()
    data = res.get_json()
    assert data['id']
    assert data['source_prescription_id'] == rx.id
    assert data['preferred_pharmacy_id'] == pharmacy.id
    meds = data['medications'] if 'medications' in data else json.loads(data['medications_json'])
    assert len(meds) == 1
    assert meds[0]['name'] == 'دواء اختبار'
    assert meds[0]['dosage'] == '500 مجم'
    assert meds[0]['frequency'] == 'مرتان يومياً'
    assert meds[0]['form'] == 'أقراص'
    assert meds[0]['duration'] == '7 أيام'
    assert meds[0]['quantity'] == '14 قرص'


def test_order_rejects_other_patients_prescription(client):
    headers, _patient = _register_patient(client)
    _other_headers, other = _register_patient(client)
    rx = _make_rx(other, _make_doctor())
    pharmacy = _make_pharmacy()
    res = _order(client, headers, rx.id, pharmacy.id,
                 medications_json='[{"name": "دواء"}]')
    assert res.status_code == 403


def test_order_rejects_cancelled_and_dispensed(client):
    headers, patient = _register_patient(client)
    doctor = _make_doctor()
    pharmacy = _make_pharmacy()
    for status in ('cancelled', 'dispensed'):
        rx = _make_rx(patient, doctor, status=status)
        res = _order(client, headers, rx.id, pharmacy.id)
        assert res.status_code == 400, (status, res.get_json())


def test_order_requires_real_platform_pharmacy(client):
    headers, patient = _register_patient(client)
    rx = _make_rx(patient, _make_doctor())
    assert _order(client, headers, rx.id).status_code == 400
    demo = _make_pharmacy(demo=True)
    # Phase 2: طلب لجهة غير ظاهرة/غير مستقبلة = 409 من الخادم.
    assert _order(client, headers, rx.id, demo.id).status_code == 409


def test_delivery_requires_address(client):
    headers, patient = _register_patient(client)
    rx = _make_rx(patient, _make_doctor())
    pharmacy = _make_pharmacy()
    res = _order(client, headers, rx.id, pharmacy.id, fulfillment_method='delivery')
    assert res.status_code == 400
    res = _order(client, headers, rx.id, pharmacy.id,
                 fulfillment_method='delivery', delivery_address='شارع اختبار 1')
    assert res.status_code == 201, res.get_json()
