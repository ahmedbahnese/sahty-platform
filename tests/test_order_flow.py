"""OrderFlow: قبول منظومة الطلبات الموحدة فوق الجداول القائمة."""
import uuid
from datetime import datetime, timedelta

from werkzeug.security import generate_password_hash

from src.models.drugs import Drug, PharmacyDrug, ensure_drug_tables
from src.models.lab_imaging import (
    ImagingExam, ImagingPrice, LabTestCatalog, LabTestPrice)
from src.models.lab_radiology import LabRequest, RadiologyRequest
from src.models.medication import PharmacyOrder
from src.models.order_flow import (
    OrderNotificationAttempt, OrderNotificationJob,
    ensure_order_flow_tables)
from src.models.patient import Patient
from src.models.provider import ProviderRegistration
from src.models.user import User, db
from src.routes.auth import _issue_session
from src.services.lab_imaging import seed_catalog
from src.services.order_flow import (
    ALLOWED_TRANSITIONS, FLOW_STATUSES, compute_breakdown,
    fasting_calculator)


def _user(user_type):
    user = User(email=f'of-{uuid.uuid4().hex}@test.com',
                password_hash=generate_password_hash('x'),
                user_type=user_type, is_active=True)
    db.session.add(user)
    db.session.flush()
    token, _ = _issue_session(user)
    return user, {'Authorization': f'Bearer {token}'}


def _patient():
    user, headers = _user('patient')
    patient = Patient(
        user_id=user.id, first_name='مريض', last_name='اختبار',
        gender='male', national_id='2' + uuid.uuid4().hex[:13],
        phone='01000000002', email=user.email)
    db.session.add(patient)
    db.session.commit()
    return user, patient, headers


def _provider(user_type, provider_type, name, details=None):
    user, headers = _user(user_type)
    reg = ProviderRegistration(
        user_id=user.id, provider_type=provider_type, legal_name=name,
        license_number='L1', phone='01012345678', address='عنوان',
        city='القاهرة', status='approved', details=details or {})
    db.session.add(reg)
    db.session.commit()
    return user, reg, headers


def _lab_with_price(price=150):
    seed_catalog()
    ensure_order_flow_tables()
    user, reg, headers = _provider('lab', 'lab', 'معمل موحد')
    test = LabTestCatalog.query.first()
    db.session.add(LabTestPrice(
        lab_id=reg.id, lab_user_id=user.id, test_id=test.id,
        price_egp=price, in_stock=True))
    db.session.commit()
    return user, reg, headers, test


def test_status_dictionary_and_transitions():
    assert set(FLOW_STATUSES) == {
        'draft', 'submitted', 'under_review', 'needs_action',
        'accepted', 'scheduled', 'in_progress', 'ready', 'completed',
        'rejected', 'cancelled', 'expired'}
    for kind in ('lab', 'radiology', 'pharmacy'):
        assert 'completed' not in ALLOWED_TRANSITIONS[kind]['submitted']
        assert ALLOWED_TRANSITIONS[kind]['completed'] == set()
    # صيام فقط بساعات موثقة وموعد ومصدر
    assert fasting_calculator({'source': None}, '2027-01-01T10:00') is None
    calc = fasting_calculator(
        {'source': 'provider', 'fasting_hours': 8},
        '2027-01-01T10:00')
    assert calc['fast_from'].startswith('2027-01-01T02:00')
    # سعر فارغ لا يُخترع
    breakdown = compute_breakdown(
        [{'name': 'x', 'quantity': 2, 'unit_price_egp': None}])
    assert breakdown['total_egp'] is None
    assert breakdown['all_priced'] is False


def test_no_provider_locked_and_no_void_order(client):
    _, _, headers = _patient()
    seed_catalog()
    test = LabTestCatalog.query.first()
    before = LabRequest.query.count()
    res = client.post('/api/orders/lab', headers=headers, json={
        'confirmed': True, 'provider_registration_id': 999999,
        'items': [{'item_id': test.id, 'quantity': 1}]})
    assert res.status_code == 409
    assert res.get_json()['code'] == 'ORDER_NO_PROVIDER'
    assert LabRequest.query.count() == before
    # جهة لا تقدم العنصر فعلًا لا تظهر ولا تقبل
    _, reg, _, _ = _lab_with_price()
    other = LabTestCatalog.query.filter(
        LabTestCatalog.id != test.id).first()
    res = client.get(
        f'/api/orders/providers/lab?item_ids={other.id}',
        headers=headers)
    assert all(p['registration_id'] != reg.id
               for p in res.get_json()['providers'])


def test_lab_order_quote_confirm_idempotent_timeline(client):
    _, _, headers = _patient()
    _, reg, lab_headers, test = _lab_with_price(150)
    quote = client.post('/api/orders/quote', headers=headers, json={
        'kind': 'lab', 'provider_registration_id': reg.id,
        'items': [{'item_id': test.id, 'quantity': 2}]})
    assert quote.status_code == 200, quote.get_json()
    assert quote.get_json()['price']['breakdown']['total_egp'] == 300
    # لا إرسال قبل تأكيد مريض
    before = LabRequest.query.count()
    denied = client.post('/api/orders/lab', headers=headers, json={
        'provider_registration_id': reg.id,
        'items': [{'item_id': test.id, 'quantity': 2}]})
    assert denied.status_code == 409
    assert LabRequest.query.count() == before
    payload = {
        'confirmed': True, 'idempotency_key': 'key-1-' + uuid.uuid4().hex,
        'provider_registration_id': reg.id,
        'items': [{'item_id': test.id, 'quantity': 2}],
        'proposed_datetime': '2027-02-01T10:00:00'}
    created = client.post('/api/orders/lab', headers=headers,
                          json=payload)
    assert created.status_code == 201, created.get_json()
    order = created.get_json()['order']
    assert order['status'] == 'submitted'
    assert order['provider']['registration_id'] == reg.id
    assert order['appointment']['state'] == 'proposed'
    assert order['appointment']['confirmed_datetime'] is None
    assert created.get_json()['notification']['notified'] is True
    # تكرار الضغط لا يكرر طلبًا ولا إشعارًا
    again = client.post('/api/orders/lab', headers=headers,
                        json=payload)
    assert again.status_code == 200
    assert again.get_json()['duplicate'] is True
    assert LabRequest.query.filter_by(
        idempotency_key=payload['idempotency_key']).count() == 1
    jobs = OrderNotificationJob.query.filter_by(
        kind='lab', order_id=order['id'],
        event_type='submitted').all()
    assert len(jobs) == len({j.dedupe_key for j in jobs})
    # حدث ≠ مهمة ≠ نجاح: محاولات مسجلة، in_app ناجح، push بلا اشتراك فاشل
    attempts = OrderNotificationAttempt.query.join(
        OrderNotificationJob).filter(
            OrderNotificationJob.kind == 'lab',
            OrderNotificationJob.order_id == order['id']).all()
    assert any(a.channel == 'in_app' and a.result == 'success'
               for a in attempts)
    assert any(a.channel == 'push' and a.result == 'failed'
               for a in attempts)
    # رابط مباشر وتفاصيل وtimeline
    detail = client.get(f"/api/orders/lab/{order['id']}",
                        headers=headers)
    assert detail.status_code == 200
    assert detail.get_json()['order']['timeline']
    # مريض آخر لا يرى
    _, _, other_headers = _patient()
    assert client.get(f"/api/orders/lab/{order['id']}",
                      headers=other_headers).status_code == 404
    # مريض لا يغير حالة تشغيلية، وانتقال عشوائي ممنوع للجهة
    assert client.post(
        f"/api/orders/lab/{order['id']}/transition",
        headers=headers, json={'to': 'accepted'}).status_code == 403
    assert client.post(
        f"/api/orders/lab/{order['id']}/transition",
        headers=lab_headers,
        json={'to': 'completed'}).status_code == 409
    # قبول الجهة ≠ موعد مؤكد
    accepted = client.post(
        f"/api/orders/lab/{order['id']}/transition",
        headers=lab_headers, json={'to': 'accepted'})
    assert accepted.status_code == 200, accepted.get_json()
    assert accepted.get_json()['order']['appointment']['state'] \
        == 'proposed'
    # ICS لموعد مؤكد فقط
    assert client.get(f"/api/orders/lab/{order['id']}/ics",
                      headers=headers).status_code == 409
    confirmed = client.post(
        f"/api/orders/lab/{order['id']}/appointment",
        headers=headers, json={
            'datetime': '2027-02-01T10:00:00', 'confirm': True})
    assert confirmed.status_code == 200, confirmed.get_json()
    assert confirmed.get_json()['order']['status'] == 'scheduled'
    ics = client.get(f"/api/orders/lab/{order['id']}/ics",
                     headers=headers)
    assert ics.status_code == 200
    # تنبيه عرض + منبه صوتي قبل الموعد بـ30 وعنده
    assert ics.data.count(b'BEGIN:VALARM') == 4
    assert ics.data.count(b'ACTION:AUDIO') == 2
    assert b'TRIGGER:-PT30M' in ics.data
    assert b'TRIGGER:PT0M' in ics.data


def test_price_change_needs_patient_approval(client):
    _, _, headers = _patient()
    _, reg, lab_headers, test = _lab_with_price(100)
    created = client.post('/api/orders/lab', headers=headers, json={
        'confirmed': True, 'provider_registration_id': reg.id,
        'items': [{'item_id': test.id, 'quantity': 1}]})
    oid = created.get_json()['order']['id']
    priced = client.post(f'/api/orders/lab/{oid}/price',
                         headers=lab_headers, json={
                             'unit_prices': [130],
                             'reason': 'سعر محدث من المعمل'})
    assert priced.status_code == 200, priced.get_json()
    assert priced.get_json()['order']['price']['state'] \
        == 'provider_confirmed'
    # لا تنفيذ بسعر جديد قبل موافقة المريض
    blocked = client.post(f'/api/orders/lab/{oid}/transition',
                          headers=lab_headers,
                          json={'to': 'accepted'})
    assert blocked.status_code == 409
    approved = client.post(f'/api/orders/lab/{oid}/price/approve',
                           headers=headers, json={})
    assert approved.status_code == 200
    assert approved.get_json()['order']['price']['state'] == 'locked'
    assert approved.get_json()['order']['price_history']
    assert client.post(f'/api/orders/lab/{oid}/transition',
                       headers=lab_headers,
                       json={'to': 'accepted'}).status_code == 200


def test_radiology_and_pharmacy_orders_no_cross_access(client):
    seed_catalog()
    ensure_drug_tables()
    _, _, headers = _patient()
    rad_user, rad_reg, rad_headers = _provider(
        'radiology_center', 'radiology_center', 'مركز أشعة موحد')
    exam = ImagingExam.query.filter_by(uses_contrast=False).first()
    db.session.add(ImagingPrice(
        center_id=rad_reg.id, center_user_id=rad_user.id,
        exam_id=exam.id, price_egp=500, available=True))
    pharm_user, pharm_reg, pharm_headers = _provider(
        'pharmacy', 'pharmacy', 'صيدلية موحدة',
        details={'delivery_fee_egp': 30})
    drug = Drug(name_ar='دواء اختبار', name_en='Test Drug',
                dedupe_key='of-' + uuid.uuid4().hex,
                reference_price_egp=999)
    db.session.add(drug)
    db.session.flush()
    db.session.add(PharmacyDrug(
        pharmacy_user_id=pharm_user.id,
        provider_registration_id=pharm_reg.id, drug_id=drug.id,
        price_egp=80, is_available=True))
    db.session.commit()
    rad = client.post('/api/orders/radiology', headers=headers, json={
        'confirmed': True, 'provider_registration_id': rad_reg.id,
        'items': [{'item_id': exam.id, 'quantity': 1}]})
    assert rad.status_code == 201, rad.get_json()
    assert rad.get_json()['order']['price']['total_egp'] == 500
    pharm = client.post('/api/orders/pharmacy', headers=headers, json={
        'confirmed': True, 'provider_registration_id': pharm_reg.id,
        'fulfillment': 'delivery',
        'address_snapshot': {'address': 'شارع الاختبار 1'},
        'items': [{'item_id': drug.id, 'quantity': 2}]})
    assert pharm.status_code == 201, pharm.get_json()
    # سعر الصيدلية 80×2 + توصيل 30 من بياناتها، لا السعر المرجعي
    assert pharm.get_json()['order']['price']['total_egp'] == 190
    # لا وصول عبر الأنواع: صيدلية لا ترى أشعة، وأشعة لا ترى صيدلية
    assert client.get(
        f"/api/orders/radiology/{rad.get_json()['order']['id']}",
        headers=pharm_headers).status_code == 404
    assert client.get(
        f"/api/orders/pharmacy/{pharm.get_json()['order']['id']}",
        headers=rad_headers).status_code == 404
    # طلباتي موحدة بفلاتر
    mine = client.get('/api/orders?filter=in_progress',
                      headers=headers).get_json()['orders']
    kinds = {o['kind'] for o in mine}
    assert {'radiology', 'pharmacy'} <= kinds
    # لوحة جهة: المسند فقط
    inbox = client.get('/api/provider/orders', headers=pharm_headers)
    assert inbox.status_code == 200
    assert all(o['kind'] == 'pharmacy'
               for o in inbox.get_json()['orders'])


def test_manual_item_draft_location_and_needs_action(client):
    _, _, headers = _patient()
    _, reg, lab_headers, catalog_test = _lab_with_price()
    # مسودة مستقلة لا تظهر مرسلة
    assert client.put('/api/orders/drafts/lab', headers=headers, json={
        'step': 'items',
        'payload': {'items': [{'manual_name': 'تحليل يدوي'}]},
    }).status_code == 200
    draft = client.get('/api/orders/drafts/lab',
                       headers=headers).get_json()['draft']
    assert draft['status'] == 'draft'
    # Phase 6: نص حر بلا catalog_item_id مرفوض خادميًا ولا طلب
    before = LabRequest.query.count()
    rejected = client.post('/api/orders/lab', headers=headers, json={
        'confirmed': True, 'provider_registration_id': reg.id,
        'items': [{'manual_name': 'تحليل مكتوب يدويًا',
                   'quantity': 1}]})
    assert rejected.status_code == 400
    assert rejected.get_json()['code'] == \
        'ORDER_CATALOG_ITEM_REQUIRED'
    assert LabRequest.query.count() == before
    created = client.post('/api/orders/lab', headers=headers, json={
        'confirmed': True, 'provider_registration_id': reg.id,
        'items': [{'catalog_item_id': catalog_test.id,
                   'quantity': 1}]})
    assert created.status_code == 201, created.get_json()
    order = created.get_json()['order']
    assert order['manual_review'] is False
    assert client.get('/api/orders/drafts/lab',
                      headers=headers).get_json()['draft'] is None
    # جهة تطلب معلومات بسبب، ومريض يستكمل
    needs = client.post(f"/api/orders/lab/{order['id']}/transition",
                        headers=lab_headers, json={
                            'to': 'needs_action',
                            'reason': 'صورة الروشتة غير واضحة'})
    assert needs.status_code == 200
    mine = client.get('/api/orders?filter=needs_action',
                      headers=headers).get_json()['orders']
    assert any(o['id'] == order['id'] for o in mine)
    back = client.post(f"/api/orders/lab/{order['id']}/transition",
                       headers=headers, json={'to': 'submitted'})
    assert back.status_code == 200
    # موقع بموافقة فقط وقابل للحذف، ويدوي كامل
    denied = client.put('/api/orders/location', headers=headers, json={
        'latitude': 30.05, 'longitude': 31.25})
    assert denied.status_code == 400
    saved = client.put('/api/orders/location', headers=headers, json={
        'latitude': 30.05, 'longitude': 31.25, 'accuracy_m': 20,
        'address': 'عنوان يدوي', 'consent': True})
    assert saved.status_code == 200
    assert client.delete('/api/orders/location',
                         headers=headers).status_code == 200
    assert client.get('/api/orders/location',
                      headers=headers).get_json()['location'] is None


def test_legacy_orders_still_visible_and_expire(client):
    _, patient, headers = _patient()
    legacy = LabRequest(
        patient_id=patient.id, requesting_user_id=patient.user_id,
        test_name='تحليل قديم', lab_center_name='معمل قديم',
        status='requested',
        expires_at=datetime.utcnow() - timedelta(days=1),
        flow_status='submitted')
    db.session.add(legacy)
    db.session.commit()
    detail = client.get(f'/api/orders/lab/{legacy.id}',
                        headers=headers)
    assert detail.status_code == 200
    assert detail.get_json()['order']['status'] == 'expired'
    # جداول قائمة لم تُستبدل
    assert LabRequest.query.get(legacy.id) is not None
    assert RadiologyRequest.query.count() >= 0
    assert PharmacyOrder.query.count() >= 0
