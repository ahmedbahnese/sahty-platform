"""بندا 2 و3 home_care: اعتذار مقدم يرفض عرضه وحده والطلب
يبقى مفتوحًا، وسعر مريض اختياري بمضاد حتى 3 جولات — بلا
لمس معمل/أشعة/صيدلية."""
import uuid

from src.models.home_care import OrderOffer
from src.models.order_flow import OrderNotificationJob
from src.models.professional import NursingServiceRequest
from src.models.provider_foundation import ProviderRequestEvent
from src.models.user import db
from src.services import order_flow as of
from tests.test_home_care_phase1 import _nurse, _open_payload, _patient

_GEO = [('الشرقية', 'الزقازيق'), ('الدقهلية', 'المنصورة'),
        ('الغربية', 'طنطا'), ('البحيرة', 'دمنهور'),
        ('دمياط', 'دمياط الجديدة'), ('بورسعيد', 'بورفؤاد')]
_idx = [0]


def _geo():
    pair = _GEO[_idx[0] % len(_GEO)]
    _idx[0] += 1
    return pair


def _create(client, headers, gov, city, **over):
    payload = _open_payload(area_label=city, governorate=gov,
                            city=city, **over)
    res = client.post('/api/orders/home_care', headers=headers,
                      json=payload)
    assert res.status_code == 201, res.get_json()
    return res.get_json()['order']


def test_provider_decline_keeps_order_open_and_private(client):
    _, _, headers = _patient()
    gov, city = _geo()
    nurse1, _, _, nurse1_h = _nurse(area=city, governorate=gov)
    nurse2, _, _, nurse2_h = _nurse(area=city, governorate=gov)
    order = _create(client, headers, gov, city)
    oid = order['id']
    item = db.session.get(NursingServiceRequest, oid)
    batch_before = (item.dispatch_batch, item.dispatch_next_at,
                    item.dispatch_recipients_json)
    # سبب من القائمة إلزامي
    assert client.post(f'/api/orders/home_care/{oid}/decline',
                       headers=nurse1_h, json={}).status_code == 400
    assert client.post(
        f'/api/orders/home_care/{oid}/decline', headers=nurse1_h,
        json={'reason_code': 'مش عايز'}).status_code == 400
    declined = client.post(
        f'/api/orders/home_care/{oid}/decline', headers=nurse1_h,
        json={'reason_code': 'unavailable_time'})
    assert declined.status_code == 200, declined.get_json()
    body = declined.get_json()
    assert body['offer']['status'] == 'rejected'
    assert body['offer']['rejection_reason_code'] == \
        'unavailable_time'
    assert body['offer']['decided_at']
    assert body['offer']['provider']['user_id'] == nurse1.id
    assert body['order']['status'] in ('submitted', 'under_review')
    db.session.expire_all()
    item = db.session.get(NursingServiceRequest, oid)
    assert item.flow_status in ('submitted', 'under_review')
    assert (item.dispatch_batch, item.dispatch_next_at,
            item.dispatch_recipients_json) == batch_before
    # إشعار offer_rejected للمريض بلا اسم مقدم
    jobs = OrderNotificationJob.query.filter_by(
        kind='home_care', order_id=oid,
        event_type='offer_rejected').all()
    assert jobs and all('مقدم خدمة اعتذر عن الطلب' in j.title
                        for j in jobs)
    assert all('ممرضة رعاية' not in (j.message or '')
               for j in jobs)
    # مريض: عدد ورسالة بلا اسم، ولا نص اتقفل/اتلغى
    detail = client.get(f'/api/orders/home_care/{oid}',
                        headers=headers).get_json()['order']
    assert detail['status'] in ('submitted', 'under_review')
    assert detail['provider_rejections']['count'] == 1
    assert detail['provider_rejections']['message_ar'] == \
        'مقدم خدمة اعتذر عن الطلب'
    assert 'ممرضة رعاية' not in str(detail)
    assert 'اتقفل' not in str(detail['next_step_ar'])
    assert 'اتلغى' not in str(detail['next_step_ar'])
    assert detail['offers'] == []
    # محاولة إغلاق بسبب الرفض: ORDER_CLOSE_NOT_ALLOWED مسجلة
    error = of.transition('home_care', item, 'rejected', nurse1,
                          reason='اعتذر مقدم')
    assert error['code'] == 'ORDER_CLOSE_NOT_ALLOWED'
    db.session.expire_all()
    item = db.session.get(NursingServiceRequest, oid)
    assert item.flow_status in ('submitted', 'under_review')
    logged = ProviderRequestEvent.query.filter(
        ProviderRequestEvent.entity_type == 'nursing_request',
        ProviderRequestEvent.entity_id == oid,
        ProviderRequestEvent.reason.like(
            '%ORDER_CLOSE_NOT_ALLOWED%')).first()
    assert logged is not None
    # زرا المريض عاملان: ابعت لحد تاني + زوّد السعر (رفع)
    resent = client.post(f'/api/orders/home_care/{oid}/redispatch',
                         headers=headers, json={})
    assert resent.status_code == 200, resent.get_json()
    assert resent.get_json()['recipients_count'] >= 1
    raised = client.post(f'/api/orders/home_care/{oid}/patient-price',
                         headers=headers, json={
                             'patient_price_amount': 260,
                             'patient_price_currency': 'EGP'})
    assert raised.status_code == 200, raised.get_json()
    # مقدم تاني لسه يقدر يعرض ويُقبل — الطلب لم يُغلق
    offer = client.post(f'/api/orders/home_care/{oid}/offers',
                        headers=nurse2_h, json={
                            'accept_patient_price': True,
                            'duration_minutes': 60})
    assert offer.status_code == 201, offer.get_json()
    accepted = client.post(
        f"/api/orders/home_care/{oid}/offers/"
        f"{offer.get_json()['offer']['id']}/accept",
        headers=headers, json={})
    assert accepted.status_code == 200
    assert accepted.get_json()['order']['price']['total_egp'] == 260


def test_decline_pending_offer_and_direct_redispatch(client):
    _, _, headers = _patient()
    gov, city = _geo()
    nurse, _, service, nurse_h = _nurse(area=city, governorate=gov,
                                        price=300)
    other, _, _, other_h = _nurse(area=city, governorate=gov)
    order = _create(client, headers, gov, city,
                    dispatch_mode='direct',
                    requested_nurse_id=nurse.id,
                    provider_service_id=service.id)
    oid = order['id']
    offer = client.post(f'/api/orders/home_care/{oid}/offers',
                        headers=nurse_h, json={
                            'price_egp': 300, 'duration_minutes': 60})
    assert offer.status_code == 201
    declined = client.post(
        f'/api/orders/home_care/{oid}/decline', headers=nurse_h,
        json={'reason_code': 'personal_emergency'})
    assert declined.status_code == 200, declined.get_json()
    assert declined.get_json()['offer']['id'] == \
        offer.get_json()['offer']['id']
    assert declined.get_json()['order']['status'] == 'submitted'
    # ابعت لحد تاني: مباشر يتحول مفتوحًا لمغطٍّ آخر
    resent = client.post(f'/api/orders/home_care/{oid}/redispatch',
                         headers=headers, json={})
    assert resent.status_code == 200, resent.get_json()
    assert resent.get_json()['order']['dispatch_mode'] == 'open'
    seen = client.get(f'/api/orders/home_care/{oid}',
                      headers=other_h)
    assert seen.status_code == 200
    assert 'شارع سري' not in str(seen.get_json())


def test_patient_price_validation_and_provider_views(client):
    _, _, headers = _patient()
    gov, city = _geo()
    nurse, _, _, nurse_h = _nurse(area=city, governorate=gov)
    for bad in (0, -50, 'abc'):
        res = client.post(
            '/api/orders/home_care', headers=headers,
            json=_open_payload(area_label=city, governorate=gov,
                               city=city, patient_price_amount=bad))
        assert res.status_code == 400, (bad, res.get_json())
    res = client.post(
        '/api/orders/home_care', headers=headers,
        json=_open_payload(area_label=city, governorate=gov,
                           city=city, patient_price_amount=200,
                           patient_price_currency='USD'))
    assert res.status_code == 400
    order = _create(client, headers, gov, city,
                    patient_price_amount=200,
                    patient_price_note='قابل للتفاوض البسيط')
    oid = order['id']
    assert order['price']['patient_price_amount'] == 200
    assert order['price']['patient_price_currency'] == 'EGP'
    assert order['price']['patient_price_set_at']
    assert 'تقديري' in order['price']['patient_price_label_ar']
    assert order['price']['total_egp'] is None  # لا نهائي بعد
    # بطاقة مقدم + تفاصيل مباشرة: سعر + نطاق (أو نقص بيانات صريح)
    cards = client.get('/api/provider/orders', headers=nurse_h
                       ).get_json()['orders']
    card = next(o for o in cards if o['id'] == oid)
    assert card['price']['patient_price_amount'] == 200
    assert 'سعر حدده المريض' in \
        card['price']['patient_price_label_ar']
    assert card['price']['area_price_range']['message']
    detail = client.get(f'/api/orders/home_care/{oid}',
                        headers=nurse_h).get_json()['order']
    assert detail['price']['patient_price_note'] == \
        'قابل للتفاوض البسيط'
    assert detail['price']['area_price_range']['message']
    assert 'شارع سري' not in str(detail)
    # قبول سعر المريض بسعر غيره مرفوض، وبسعره كما هو يقبل
    wrong = client.post(f'/api/orders/home_care/{oid}/offers',
                        headers=nurse_h, json={
                            'accept_patient_price': True,
                            'price_egp': 210, 'duration_minutes': 60})
    assert wrong.status_code == 400
    ok = client.post(f'/api/orders/home_care/{oid}/offers',
                     headers=nurse_h, json={
                         'accept_patient_price': True,
                         'duration_minutes': 60})
    assert ok.status_code == 201, ok.get_json()
    assert ok.get_json()['offer']['offer_basis'] == 'patient_price'
    assert ok.get_json()['offer']['price_egp'] == 200
    accepted = client.post(
        f"/api/orders/home_care/{oid}/offers/"
        f"{ok.get_json()['offer']['id']}/accept",
        headers=headers, json={})
    assert accepted.status_code == 200
    assert accepted.get_json()['order']['price']['total_egp'] == 200
    # لا تغيير سعر مريض بعد قبول
    late = client.post(f'/api/orders/home_care/{oid}/patient-price',
                       headers=headers,
                       json={'patient_price_amount': 300})
    assert late.status_code == 409


def test_counter_cycle_three_rounds(client):
    _, _, headers = _patient()
    gov, city = _geo()
    nurse, _, _, nurse_h = _nurse(area=city, governorate=gov)
    order = _create(client, headers, gov, city,
                    patient_price_amount=200)
    oid = order['id']

    def counter(price, reason='مسافة ووقت أطول'):
        payload = {'counter': True, 'price_egp': price,
                   'duration_minutes': 60}
        if reason:
            payload['price_change_reason'] = reason
        return client.post(f'/api/orders/home_care/{oid}/offers',
                           headers=nurse_h, json=payload)

    def active_count():
        return OrderOffer.query.filter_by(
            order_id=oid, provider_user_id=nurse.id,
            status='pending').count()

    # مختلف بلا سبب / نفس السعر كمضاد: مرفوضان
    assert counter(300, reason=None).status_code == 400
    assert counter(200).status_code == 400
    first = counter(300)
    assert first.status_code == 201, first.get_json()
    offer1 = first.get_json()['offer']
    assert offer1['offer_basis'] == 'counter'
    assert offer1['counter_round'] == 1
    assert active_count() == 1
    # مريض يرفض المضاد: لا يقفل الطلب
    rejected = client.post(
        f"/api/orders/home_care/{oid}/offers/{offer1['id']}/reject",
        headers=headers, json={'reason': 'غالي'})
    assert rejected.status_code == 200
    assert rejected.get_json()['order']['status'] in (
        'submitted', 'under_review')
    # جولة 2 مرتبطة بالسابق
    second = counter(280)
    assert second.status_code == 201, second.get_json()
    offer2 = second.get_json()['offer']
    assert offer2['counter_round'] == 2
    assert offer2['counter_of_offer_id'] == offer1['id']
    assert active_count() == 1
    # مريض يرفع سعره، مقدم يضاد جولة 3 والسابق superseded
    raised = client.post(f'/api/orders/home_care/{oid}/patient-price',
                         headers=headers,
                         json={'patient_price_amount': 250})
    assert raised.status_code == 200
    third = counter(270)
    assert third.status_code == 201, third.get_json()
    offer3 = third.get_json()['offer']
    assert offer3['counter_round'] == 3
    assert offer3['counter_of_offer_id'] == offer2['id']
    assert db.session.get(OrderOffer, offer2['id']).status == \
        'superseded'
    assert active_count() == 1
    # رفض الجولة 3 لا يقفل، وجولة 4 ممنوعة
    client.post(f"/api/orders/home_care/{oid}/offers/"
                f"{offer3['id']}/reject", headers=headers,
                json={'reason': 'لسه غالي'})
    detail = client.get(f'/api/orders/home_care/{oid}',
                        headers=headers).get_json()['order']
    assert detail['status'] in ('submitted', 'under_review')
    assert counter(260).status_code == 409
    # قبول سعر المريض الحالي متاح بعد الجولات
    ok = client.post(f'/api/orders/home_care/{oid}/offers',
                     headers=nurse_h, json={
                         'accept_patient_price': True,
                         'duration_minutes': 60})
    assert ok.status_code == 201, ok.get_json()
    assert ok.get_json()['offer']['price_egp'] == 250
    assert active_count() == 1
    accepted = client.post(
        f"/api/orders/home_care/{oid}/offers/"
        f"{ok.get_json()['offer']['id']}/accept",
        headers=headers, json={})
    assert accepted.status_code == 200
    assert accepted.get_json()['order']['price']['total_egp'] == 250


def test_no_patient_price_label_and_set_later(client):
    _, _, headers = _patient()
    gov, city = _geo()
    nurse, _, _, nurse_h = _nurse(area=city, governorate=gov)
    order = _create(client, headers, gov, city)
    oid = order['id']
    assert order['price']['patient_price_amount'] is None
    assert 'لم يحدد سعرًا' in \
        order['price']['patient_price_label_ar']
    detail = client.get(f'/api/orders/home_care/{oid}',
                        headers=nurse_h).get_json()['order']
    assert 'لم يحدد سعرًا' in \
        detail['price']['patient_price_label_ar']
    # حدود عند التحديد لاحقًا
    for bad in (0, -1, 999999):
        res = client.post(
            f'/api/orders/home_care/{oid}/patient-price',
            headers=headers, json={'patient_price_amount': bad})
        assert res.status_code == 400, (bad, res.get_json())
    ok = client.post(f'/api/orders/home_care/{oid}/patient-price',
                     headers=headers, json={
                         'patient_price_amount': 180,
                         'patient_price_note': 'ده آخر سعر عندي'})
    assert ok.status_code == 200, ok.get_json()
    assert ok.get_json()['patient_price'][
        'patient_price_amount'] == 180
    # مقدم آخر لا يرى عروض غيره ولا عنوان المريض قبل القبول
    _, _, _, stranger_h = _nurse(area='المعادي')
    assert client.get(f'/api/orders/home_care/{oid}',
                      headers=stranger_h).status_code == 404
    assert uuid  # منع تحذير استيراد غير مستخدم في بعض المهيئات
