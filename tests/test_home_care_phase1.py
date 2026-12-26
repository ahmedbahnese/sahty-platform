"""home_care مرحلة 1: أساس خلفي + واجهة حد أدنى فوق OrderFlow."""
import uuid
from datetime import datetime, timedelta

from werkzeug.security import generate_password_hash

from src.models.home_care import (
    DataAccessLog, OrderOffer, ProviderCoverage,
    ensure_home_care_tables)
from src.models.order_flow import (
    OrderNotificationAttempt, OrderNotificationJob)
from src.models.patient import Patient
from src.models.professional import NurseProfile, NursingServiceRequest
from src.models.provider_foundation import ProviderProfile, ProviderService
from src.models.user import User, db
from src.routes.auth import _issue_session
from src.services.home_care import area_matches, normalize_area
from src.services.order_flow import ALLOWED_TRANSITIONS, CONFIGS


def _user(user_type):
    user = User(email=f'hc-{uuid.uuid4().hex}@test.com',
                password_hash=generate_password_hash('x'),
                user_type=user_type, is_active=True)
    db.session.add(user)
    db.session.flush()
    token, _ = _issue_session(user)
    return user, {'Authorization': f'Bearer {token}'}


def _patient():
    user, headers = _user('patient')
    patient = Patient(
        user_id=user.id, first_name='مريض', last_name='رعاية',
        gender='female', national_id='2' + uuid.uuid4().hex[:13],
        phone='01000000009', email=user.email)
    db.session.add(patient)
    db.session.commit()
    return user, patient, headers


def _nurse(area='مدينة نصر', price=300, published=True, active=True,
           governorate='القاهرة', city=None, coverage=True,
           center=None, radius_km=None):
    ensure_home_care_tables()
    user, headers = _user('nurse')
    nurse = NurseProfile(
        user_id=user.id, full_name='ممرضة رعاية',
        qualification='بكالوريوس تمريض',
        license_number=f'HC-{uuid.uuid4().hex[:8]}',
        credentials={'published': published, 'phone': '01012345678'},
        is_active=active)
    db.session.add(nurse)
    db.session.add(ProviderProfile(
        user_id=user.id, role='nurse', display_name='ممرضة رعاية',
        specialty='بكالوريوس تمريض', city='القاهرة',
        service_areas=[area], phones=['01012345678']))
    service = ProviderService(
        user_id=user.id, role='nurse', name='زيارة تمريضية منزلية',
        category='home_visit', price=price, duration_minutes=60,
        delivery_places=['home'], is_active=True)
    db.session.add(service)
    if coverage:
        # تغطية هندسية مكتملة: محافظة/مدينة من القائمة المغلقة
        db.session.add(ProviderCoverage(
            provider_user_id=user.id, role='nurse',
            governorate=governorate, city=city or area,
            center_lat=center[0] if center else None,
            center_lng=center[1] if center else None,
            radius_km=radius_km, is_active=True))
    db.session.commit()
    return user, nurse, service, headers


def _open_payload(**over):
    payload = {
        'confirmed': True, 'dispatch_mode': 'open',
        'service_category': 'home_visit', 'area_label': 'مدينة نصر',
        'governorate': 'القاهرة', 'city': 'مدينة نصر',
        'address_snapshot': {'address': '12 شارع سري جدًا'},
        'description': 'حقنة عضل يومية — وصف لازم',
        'scheduled_at': '2027-02-01T10:00:00',
        'offer_validity_hours': 48,
    }
    payload.update(over)
    return payload


def test_config_transitions_and_area_normalization():
    assert CONFIGS['home_care']['entity_type'] == 'nursing_request'
    # مرحلة 2: ready بعد تقرير زيارة، ولا إغلاق مباشر من التنفيذ
    assert 'ready' in ALLOWED_TRANSITIONS['home_care']['in_progress']
    assert 'completed' not in ALLOWED_TRANSITIONS['home_care'][
        'in_progress']
    assert normalize_area('مدينةُ نصر') == normalize_area('مدينه نصر')
    assert area_matches('مدينة نصر', ['القاهرة — مدينة نصر'])
    assert not area_matches('المعادي', ['مدينة نصر'])
    assert not area_matches('', ['مدينة نصر'])


def test_no_covering_provider_locked_no_void_order(client):
    _, _, headers = _patient()
    _nurse(area='المعادي')
    before = NursingServiceRequest.query.count()
    # منطقة لا يغطيها أي اختبار آخر في الجلسة المشتركة (مدينة نصر
    # صارت مغطاة من اختبارات أدوار المدير التي تسبق هذا الملف)
    res = client.post('/api/orders/home_care', headers=headers,
                      json=_open_payload(area_label='سيوة',
                                         governorate='مطروح',
                                         city='سيوة'))
    assert res.status_code == 409
    assert res.get_json()['code'] == 'ORDER_NO_PROVIDER'
    assert NursingServiceRequest.query.count() == before
    avail = client.get('/api/orders/availability',
                       headers=headers).get_json()['services']
    assert 'home_care' in avail


def test_open_order_offers_atomic_accept_privacy(client):
    patient_user, _, headers = _patient()
    nurse1, _, _, nurse1_h = _nurse()
    nurse2, _, _, nurse2_h = _nurse()
    outsider, _, _, outsider_h = _nurse(area='المعادي')
    created = client.post('/api/orders/home_care', headers=headers,
                          json=_open_payload(
                              idempotency_key='hc-' + uuid.uuid4().hex))
    assert created.status_code == 201, created.get_json()
    order = created.get_json()['order']
    oid = order['id']
    assert order['status'] == 'submitted'
    assert order['price']['total_egp'] is None  # لا نهائي قبل عرض
    assert 'تقديري' in order['price']['estimated_label'] or \
        'بعرض' in order['price']['estimated_label']
    assert created.get_json()['notification']['notified'] is True
    # إشعار: حدث ≠ مهمة ≠ محاولة مسجلة
    jobs = OrderNotificationJob.query.filter_by(
        kind='home_care', order_id=oid, event_type='submitted').all()
    assert jobs and len(jobs) == len({j.dedupe_key for j in jobs})
    attempts = OrderNotificationAttempt.query.join(
        OrderNotificationJob).filter(
            OrderNotificationJob.kind == 'home_care',
            OrderNotificationJob.order_id == oid).all()
    assert any(a.result == 'success' for a in attempts)

    # خصوصية قبل القبول: مغطٍّ يرى preview بلا عنوان/تواصل/مرفقات
    preview = client.get(f'/api/orders/home_care/{oid}',
                         headers=nurse1_h)
    assert preview.status_code == 200, preview.get_json()
    seen = preview.get_json()['order']
    assert seen['access_level'] == 'preview'
    assert seen['area_label'] == 'مدينة نصر'
    assert seen['address_snapshot'] is None
    assert seen['contact']['phone'] is None
    assert seen['documents'] == []
    assert 'شارع سري' not in str(seen)
    assert DataAccessLog.query.filter_by(
        order_id=oid, viewer_user_id=nurse1.id,
        access_level='preview').first() is not None
    # خارج التغطية لا يرى ولا يعرض
    assert client.get(f'/api/orders/home_care/{oid}',
                      headers=outsider_h).status_code == 404
    assert client.post(f'/api/orders/home_care/{oid}/offers',
                       headers=outsider_h,
                       json={'price_egp': 100}).status_code in (403, 404)
    # قبول مباشر بلا عرض محظور
    assert client.post(f'/api/orders/home_care/{oid}/transition',
                       headers=nurse1_h,
                       json={'to': 'accepted'}).status_code == 409
    assert client.post(f'/api/nursing/requests/{oid}/accept',
                       headers=nurse1_h, json={}).status_code == 409

    offer1 = client.post(f'/api/orders/home_care/{oid}/offers',
                         headers=nurse1_h, json={
                             'price_egp': 350, 'duration_minutes': 60,
                             'proposed_datetime': '2027-02-01T11:00:00'})
    assert offer1.status_code == 201, offer1.get_json()
    offer2 = client.post(f'/api/orders/home_care/{oid}/offers',
                         headers=nurse2_h, json={'price_egp': 320, 'duration_minutes': 45, 'price_change_reason': 'حسب الحالة'})
    assert offer2.status_code == 201, offer2.get_json()
    # مريض يرى العرضين، مقدم يرى عرضه فقط
    mine = client.get(f'/api/orders/home_care/{oid}',
                      headers=headers).get_json()['order']
    assert len(mine['offers']) == 2
    theirs = client.get(f'/api/orders/home_care/{oid}',
                        headers=nurse1_h).get_json()['order']
    assert len(theirs['offers']) == 1

    accepted = client.post(
        f"/api/orders/home_care/{oid}/offers/"
        f"{offer2.get_json()['offer']['id']}/accept",
        headers=headers, json={})
    assert accepted.status_code == 200, accepted.get_json()
    done = accepted.get_json()['order']
    assert done['status'] == 'accepted'
    assert done['price']['state'] == 'locked'
    assert done['price']['total_egp'] == 320
    item = db.session.get(NursingServiceRequest, oid)
    assert item.nurse_id == nurse2.id and item.status == 'ACCEPTED'
    statuses = {o.provider_user_id: o.status for o in
                OrderOffer.query.filter_by(order_id=oid).all()}
    assert statuses[nurse2.id] == 'accepted'
    assert statuses[nurse1.id] == 'closed'
    # قبول ثانٍ يخسر ذريًا ولا يغير المسند/السعر
    again = client.post(
        f"/api/orders/home_care/{oid}/offers/"
        f"{offer1.get_json()['offer']['id']}/accept",
        headers=headers, json={})
    assert again.status_code == 409
    db.session.expire_all()
    item = db.session.get(NursingServiceRequest, oid)
    assert item.nurse_id == nurse2.id and item.total_egp == 320

    # بعد القبول: المقبول فقط يرى عنوانًا وتواصلًا، والخاسر لا
    full = client.get(f'/api/orders/home_care/{oid}',
                      headers=nurse2_h).get_json()['order']
    assert full['access_level'] == 'full'
    assert 'شارع سري' in str(full['address_snapshot'])
    assert full['contact']['phone'] == '01000000009'
    assert DataAccessLog.query.filter_by(
        order_id=oid, viewer_user_id=nurse2.id,
        access_level='full').first() is not None
    loser = client.get(f'/api/orders/home_care/{oid}',
                       headers=nurse1_h).get_json()['order']
    assert loser['access_level'] == 'preview'
    assert 'شارع سري' not in str(loser)
    # طلباتي ولوحة مقدم
    assert any(o['id'] == oid for o in client.get(
        '/api/orders?kind=home_care', headers=headers
    ).get_json()['orders'])
    assert any(o['id'] == oid for o in client.get(
        '/api/provider/orders', headers=nurse2_h
    ).get_json()['orders'])
    # مرحلة 2: وصول موثق ثم تقرير ثم تأكيد مريض للإغلاق
    assert client.post(f'/api/orders/home_care/{oid}/transition',
                       headers=nurse2_h, json={
                           'to': 'in_progress'}).status_code == 409
    arrived = client.post(f'/api/orders/home_care/{oid}/arrive',
                          headers=nurse2_h, json={})
    assert arrived.status_code == 200, arrived.get_json()
    report = client.post(f'/api/orders/home_care/{oid}/visit-report',
                         headers=nurse2_h,
                         json={'done': 'تمت الزيارة والحقنة'})
    assert report.status_code == 200, report.get_json()
    assert report.get_json()['order']['status'] == 'ready'
    completed = client.post(
        f'/api/orders/home_care/{oid}/confirm-completion',
        headers=headers, json={})
    assert completed.status_code == 200, completed.get_json()
    assert completed.get_json()['order']['status'] == 'completed'


def test_direct_estimated_label_decline_and_expiry(client):
    _, _, headers = _patient()
    nurse, _, service, nurse_h = _nurse(price=300)
    quote = client.post('/api/orders/quote', headers=headers, json={
        'kind': 'home_care', 'dispatch_mode': 'direct',
        'service_category': 'home_visit',
        'requested_nurse_id': nurse.id,
        'governorate': 'القاهرة', 'city': 'مدينة نصر',
        'provider_service_id': service.id})
    assert quote.status_code == 200, quote.get_json()
    assert quote.get_json()['price']['estimated_egp'] == 300
    assert 'تقديري' in quote.get_json()['price']['estimated_label']
    assert quote.get_json()['price']['total_egp'] is None
    created = client.post('/api/orders/home_care', headers=headers,
                          json=_open_payload(
                              dispatch_mode='direct',
                              requested_nurse_id=nurse.id,
                              provider_service_id=service.id))
    assert created.status_code == 201, created.get_json()
    order = created.get_json()['order']
    assert order['price']['estimated_egp'] == 300
    assert order['price']['total_egp'] is None
    # موجّه له يرى preview فقط قبل قبول عرضه
    seen = client.get(f"/api/orders/home_care/{order['id']}",
                      headers=nurse_h).get_json()['order']
    assert seen['access_level'] == 'preview'
    assert 'شارع سري' not in str(seen)
    declined = client.post(
        f"/api/orders/home_care/{order['id']}/decline",
        headers=nurse_h, json={'reason_code': 'unavailable_time'})
    assert declined.status_code == 200, declined.get_json()
    # بند 2: اعتذار مقدم يرفض عرضه وحده — الطلب يبقى مفتوحًا
    assert declined.get_json()['order']['status'] == 'submitted'
    assert declined.get_json()['offer']['status'] == 'rejected'

    # انتهاء صلاحية عرض وطلب
    nurse2, _, _, nurse2_h = _nurse()
    created2 = client.post('/api/orders/home_care', headers=headers,
                           json=_open_payload(offer_validity_hours=1))
    oid2 = created2.get_json()['order']['id']
    offer = client.post(f'/api/orders/home_care/{oid2}/offers',
                        headers=nurse2_h, json={'price_egp': 200, 'duration_minutes': 30})
    assert offer.status_code == 201
    item = db.session.get(NursingServiceRequest, oid2)
    item.expires_at = datetime.utcnow() - timedelta(minutes=1)
    db.session.commit()
    detail = client.get(f'/api/orders/home_care/{oid2}',
                        headers=headers).get_json()['order']
    assert detail['status'] == 'expired'
    assert detail['offers'][0]['status'] in ('expired', 'closed')
    assert client.post(
        f"/api/orders/home_care/{oid2}/offers/"
        f"{offer.get_json()['offer']['id']}/accept",
        headers=headers, json={}).status_code == 409


def test_offer_reject_withdraw_and_cancel_closes(client):
    _, _, headers = _patient()
    nurse, _, _, nurse_h = _nurse()
    created = client.post('/api/orders/home_care', headers=headers,
                          json=_open_payload())
    oid = created.get_json()['order']['id']
    offer = client.post(f'/api/orders/home_care/{oid}/offers',
                        headers=nurse_h, json={'price_egp': 280, 'duration_minutes': 30})
    offer_id = offer.get_json()['offer']['id']
    rejected = client.post(
        f'/api/orders/home_care/{oid}/offers/{offer_id}/reject',
        headers=headers, json={'reason': 'السعر مرتفع'})
    assert rejected.status_code == 200
    assert rejected.get_json()['offer']['status'] == 'rejected'
    # إعادة عرض بعد رفض ثم سحب
    offer2 = client.post(f'/api/orders/home_care/{oid}/offers',
                         headers=nurse_h, json={'price_egp': 250, 'duration_minutes': 30})
    assert offer2.status_code == 201
    withdrawn = client.post(
        f"/api/orders/home_care/{oid}/offers/"
        f"{offer2.get_json()['offer']['id']}/withdraw",
        headers=nurse_h, json={})
    assert withdrawn.status_code == 200
    assert withdrawn.get_json()['offer']['status'] == 'withdrawn'
    # إلغاء مريض يغلق العروض المعلقة
    client.post(f'/api/orders/home_care/{oid}/offers',
                headers=nurse_h, json={'price_egp': 240, 'duration_minutes': 30})
    cancelled = client.post(
        f'/api/orders/home_care/{oid}/transition', headers=headers,
        json={'to': 'cancelled', 'reason': 'تغيرت الظروف'})
    assert cancelled.status_code == 200, cancelled.get_json()
    assert OrderOffer.query.filter_by(
        order_id=oid, status='pending').count() == 0
