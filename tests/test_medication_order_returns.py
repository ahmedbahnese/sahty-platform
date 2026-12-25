"""طلب دواء حر متعدد + بحث/أقرب صيدلية مشتركة + استرجاع خلال 14 يومًا."""
import json
import uuid
from datetime import datetime, timedelta

from werkzeug.security import generate_password_hash

from src.models.user import db, User
from src.models.terms import CURRENT_TERMS_VERSION
from src.models.patient import Patient
from src.models.provider import ProviderRegistration
from src.models.medication import PharmacyOrder


def _register_patient(client):
    email = f"med-order-{uuid.uuid4().hex[:8]}@example.org"
    res = client.post('/api/auth/register', json={
        'email': email, 'password': 'password123', 'user_type': 'patient', 'terms_version': CURRENT_TERMS_VERSION,
        'first_name': 'اختبار', 'last_name': 'دواء', 'phone': '01098765432',
    })
    assert res.status_code == 201, res.get_json()
    patient = Patient.query.filter_by(email=email).first()
    return {'Authorization': f"Bearer {res.get_json()['token']}"}, patient


def _make_pharmacy(name='صيدلية النور', city='القاهرة', details=None, demo=False):
    suffix = uuid.uuid4().hex[:8]
    email = f"ph-{suffix}@sahty.app" if demo else f"ph-{suffix}@example.org"
    user = User(email=email, password_hash=generate_password_hash('password123'),
                user_type='pharmacy')
    db.session.add(user)
    db.session.flush()
    reg = ProviderRegistration(
        user_id=user.id, provider_type='pharmacy', legal_name=name,
        license_number=f'PH-{suffix}', phone='01098765432',
        address='شارع اختبار', city=city, details=details, status='approved',
    )
    db.session.add(reg)
    db.session.commit()
    return reg, user


def _login(client, email):
    res = client.post('/api/auth/login', json={'email': email, 'password': 'password123'})
    assert res.status_code == 200, res.get_json()
    return {'Authorization': f"Bearer {res.get_json()['token']}"}


def _manual_order(client, headers, pharmacy_id, meds=None):
    return client.post('/api/pharmacy-orders', headers=headers, json={
        'order_type': 'manual',
        'preferred_pharmacy_id': pharmacy_id,
        'medications_json': json.dumps(meds if meds is not None else [
            {'name': 'باراسيتامول', 'concentration': '500 مجم', 'form': 'أقراص',
             'quantity': 'علبة', 'notes': ''},
            {'name': 'فيتامين د', 'concentration': '1000 وحدة', 'form': 'كبسولات',
             'quantity': 'علبتان', 'notes': 'بعد الأكل'},
        ], ensure_ascii=False),
    })


def test_manual_multi_medicine_order(client):
    headers, _patient = _register_patient(client)
    pharmacy, _user = _make_pharmacy()
    res = _manual_order(client, headers, pharmacy.id)
    assert res.status_code == 201, res.get_json()
    meds = res.get_json()['medications']
    assert [m['name'] for m in meds] == ['باراسيتامول', 'فيتامين د']
    assert meds[0]['concentration'] == '500 مجم'
    assert meds[0]['form'] == 'أقراص'
    assert meds[1]['quantity'] == 'علبتان'


def test_manual_order_requires_named_medicine(client):
    headers, _patient = _register_patient(client)
    pharmacy, _user = _make_pharmacy()
    res = _manual_order(client, headers, pharmacy.id,
                        meds=[{'name': '  ', 'concentration': '500 مجم'}])
    assert res.status_code == 400
    demo, _demo_user = _make_pharmacy(demo=True)
    # Phase 2: طلب لجهة غير ظاهرة/غير مستقبلة = 409 من الخادم.
    assert _manual_order(client, headers, demo.id).status_code == 409


def test_pharmacy_search_and_nearest(client):
    headers, _patient = _register_patient(client)
    near, _ = _make_pharmacy(name='صيدلية قريبة فريدة', city='الجيزة',
                             details={'latitude': 30.05, 'longitude': 31.24})
    far, _ = _make_pharmacy(name='صيدلية بعيدة فريدة', city='أسوان',
                            details={'latitude': 24.09, 'longitude': 32.90})
    no_coords, _ = _make_pharmacy(name='صيدلية بلا إحداثيات فريدة', city='طنطا')

    res = client.get('/api/pharmacies/providers?q=قريبة فريدة', headers=headers)
    assert res.status_code == 200
    assert [p['id'] for p in res.get_json()] == [near.id]

    res = client.get('/api/pharmacies/providers?lat=30.0444&lng=31.2357',
                     headers=headers)
    assert res.status_code == 200
    rows = {p['id']: p for p in res.get_json()}
    assert rows[near.id]['distance_km'] < rows[far.id]['distance_km']
    assert rows[no_coords.id]['distance_km'] is None
    ids = [p['id'] for p in res.get_json() if p['id'] in rows]
    assert ids.index(near.id) < ids.index(far.id) < ids.index(no_coords.id)


def _received_order(client, headers, patient, pharmacy, days_ago=1):
    res = _manual_order(client, headers, pharmacy.id)
    assert res.status_code == 201, res.get_json()
    order = PharmacyOrder.query.get(res.get_json()['id'])
    order.status = 'delivered'
    order.delivered_at = datetime.utcnow() - timedelta(days=days_ago)
    db.session.commit()
    return order


def test_return_flow_approve_and_complete(client):
    headers, patient = _register_patient(client)
    pharmacy, pharmacy_user = _make_pharmacy()
    order = _received_order(client, headers, patient, pharmacy)

    res = client.post(f'/api/pharmacy-orders/{order.id}/return-request',
                      headers=headers, json={'reason': 'الدواء غير مطلوب'})
    assert res.status_code == 200, res.get_json()
    assert res.get_json()['return_status'] == 'requested'
    # طلب ثانٍ أثناء وجود طلب قائم مرفوض
    res = client.post(f'/api/pharmacy-orders/{order.id}/return-request',
                      headers=headers, json={'reason': 'مرة أخرى'})
    assert res.status_code == 400

    pharmacy_headers = _login(client, pharmacy_user.email)
    res = client.put(f'/api/pharmacy-orders/{order.id}/return-decision',
                     headers=pharmacy_headers, json={'decision': 'approved'})
    assert res.status_code == 200, res.get_json()
    assert res.get_json()['return_status'] == 'approved'
    res = client.put(f'/api/pharmacy-orders/{order.id}/return-decision',
                     headers=pharmacy_headers, json={'decision': 'completed'})
    assert res.status_code == 200
    assert res.get_json()['return_status'] == 'completed'


def test_return_reject_requires_reason_and_isolation(client):
    headers, patient = _register_patient(client)
    other_headers, _other = _register_patient(client)
    pharmacy, pharmacy_user = _make_pharmacy()
    order = _received_order(client, headers, patient, pharmacy)

    # مريض آخر لا يستطيع طلب استرجاع طلب غيره
    res = client.post(f'/api/pharmacy-orders/{order.id}/return-request',
                      headers=other_headers, json={'reason': 'ليس طلبي'})
    assert res.status_code == 403

    res = client.post(f'/api/pharmacy-orders/{order.id}/return-request',
                      headers=headers, json={'reason': 'علبة تالفة'})
    assert res.status_code == 200

    # صيدلية أخرى لا تقرر في طلب ليس لها
    _other_pharmacy, other_pharmacy_user = _make_pharmacy(name='صيدلية أخرى')
    other_pharmacy_headers = _login(client, other_pharmacy_user.email)
    res = client.put(f'/api/pharmacy-orders/{order.id}/return-decision',
                     headers=other_pharmacy_headers, json={'decision': 'approved'})
    assert res.status_code == 403

    pharmacy_headers = _login(client, pharmacy_user.email)
    res = client.put(f'/api/pharmacy-orders/{order.id}/return-decision',
                     headers=pharmacy_headers, json={'decision': 'rejected'})
    assert res.status_code == 400
    res = client.put(f'/api/pharmacy-orders/{order.id}/return-decision',
                     headers=pharmacy_headers,
                     json={'decision': 'rejected', 'note': 'العلبة مفتوحة'})
    assert res.status_code == 200
    assert res.get_json()['return_status'] == 'rejected'


def test_return_outside_window_rejected(client):
    headers, patient = _register_patient(client)
    pharmacy, _user = _make_pharmacy()
    order = _received_order(client, headers, patient, pharmacy, days_ago=15)
    res = client.post(f'/api/pharmacy-orders/{order.id}/return-request',
                      headers=headers, json={'reason': 'متأخر'})
    assert res.status_code == 400


def test_cancel_after_execution_rejected(client):
    headers, patient = _register_patient(client)
    pharmacy, _user = _make_pharmacy()
    res = _manual_order(client, headers, pharmacy.id)
    order = PharmacyOrder.query.get(res.get_json()['id'])
    # إلغاء قبل التنفيذ يعمل
    res = client.put(f'/api/pharmacy-orders/{order.id}/cancel',
                     headers=headers, json={'reason': 'تغيير رأي'})
    assert res.status_code == 200

    res = _manual_order(client, headers, pharmacy.id)
    order = PharmacyOrder.query.get(res.get_json()['id'])
    order.status = 'out_for_delivery'
    db.session.commit()
    res = client.put(f'/api/pharmacy-orders/{order.id}/cancel',
                     headers=headers, json={})
    assert res.status_code == 400
