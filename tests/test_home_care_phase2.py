"""home_care مرحلة 2: رفع سعر/إلغاء متدرج/مقارنة/هدوء/دفعات/
تقرير زيارة/تعديل وطلب تغيير — بلا كسر معمل/أشعة/صيدلية."""
import uuid
from datetime import datetime, timedelta

from src.models.home_care import OrderOffer
from src.models.order_flow import OrderNotificationJob
from src.models.professional import NursingServiceRequest
from src.models.user import db
from src.services.home_care import (
    cancellation_quote, quiet_until_utc)
from tests.test_home_care_phase1 import _nurse, _open_payload, _patient


_GEO_POOL = [
    ('أسوان', 'إدفو'), ('قنا', 'نجع حمادي'), ('سوهاج', 'طهطا'),
    ('أسيوط', 'ديروط'), ('المنيا', 'ملوي'), ('بني سويف', 'الواسطى'),
    ('الفيوم', 'سنورس'), ('المنوفية', 'منوف'),
]
_geo_idx = [0]


def _geo():
    gov, city = _GEO_POOL[_geo_idx[0] % len(_GEO_POOL)]
    _geo_idx[0] += 1
    return gov, city


def _create(client, headers, **over):
    res = client.post('/api/orders/home_care', headers=headers,
                      json=_open_payload(**over))
    assert res.status_code == 201, res.get_json()
    return res.get_json()['order']


def _offer(client, headers, oid, price=300, **over):
    payload = {'price_egp': price, 'duration_minutes': 60}
    payload.update(over)
    return client.post(f'/api/orders/home_care/{oid}/offers',
                       headers=headers, json=payload)


def test_price_raise_bounds_range_and_notify(client):
    _, _, headers = _patient()
    nurse, _, service, nurse_h = _nurse(price=300)
    order = _create(client, headers, dispatch_mode='direct',
                    requested_nurse_id=nurse.id,
                    provider_service_id=service.id)
    oid = order['id']
    assert order['cancellation']['policy_label_ar']
    rng = client.get(f'/api/orders/home_care/{oid}/price-range',
                     headers=headers).get_json()
    assert rng['range']['available'] is False
    assert 'لا توجد بيانات كافية' in rng['range']['message']
    assert rng['bounds'] == {'min_egp': 300, 'max_egp': 900,
                             'base_egp': 300}
    # خارج الحدود يرفض (خطأ كتابي 20000)
    bad = client.post(f'/api/orders/home_care/{oid}/price-raise',
                      headers=headers, json={'price_egp': 20000})
    assert bad.status_code == 400
    assert 'بين 300 و900' in bad.get_json()['message']
    raised = client.post(f'/api/orders/home_care/{oid}/price-raise',
                         headers=headers, json={'price_egp': 450})
    assert raised.status_code == 200, raised.get_json()
    assert raised.get_json()['order']['price'][
        'patient_price_egp'] == 450
    jobs = OrderNotificationJob.query.filter_by(
        kind='home_care', order_id=oid,
        event_type='price_raised').all()
    assert jobs and all('السعر اتغير' in j.title for j in jobs)
    # فاصل زمني بين الرفعين
    again = client.post(f'/api/orders/home_care/{oid}/price-raise',
                        headers=headers, json={'price_egp': 500})
    assert again.status_code == 409


def test_offer_rules_version_and_reason(client):
    _, _, headers = _patient()
    nurse, _, service, nurse_h = _nurse(price=300)
    order = _create(client, headers, dispatch_mode='direct',
                    requested_nurse_id=nurse.id,
                    provider_service_id=service.id)
    oid = order['id']
    assert _offer(client, nurse_h, oid, price=0).status_code == 400
    no_duration = client.post(
        f'/api/orders/home_care/{oid}/offers', headers=nurse_h,
        json={'price_egp': 300})
    assert no_duration.status_code == 400
    # مخالفة التقديري بلا سبب ترفض، وبسبب تقبل
    assert _offer(client, nurse_h, oid,
                  price=350).status_code == 400
    ok = _offer(client, nurse_h, oid, price=350,
                price_change_reason='مسافة أطول')
    assert ok.status_code == 201, ok.get_json()
    assert ok.get_json()['offer']['version'] == 1
    edited = _offer(client, nurse_h, oid, price=340,
                    price_change_reason='خصم')
    assert edited.status_code == 201
    assert edited.get_json()['offer']['version'] == 2
    assert OrderOffer.query.filter_by(order_id=oid).count() == 1


def test_cancellation_tiers_and_fee_confirm(client):
    _, _, headers = _patient()
    gov, city = _geo()
    nurse, _, _, nurse_h = _nurse(area=city, governorate=gov)
    soon = (datetime.utcnow() + timedelta(minutes=30)).isoformat()
    order = _create(client, headers, scheduled_at=soon,
                    area_label=city, governorate=gov, city=city)
    oid = order['id']
    offer = _offer(client, nurse_h, oid, price=400)
    assert offer.status_code == 201, offer.get_json()
    accepted = client.post(
        f"/api/orders/home_care/{oid}/offers/"
        f"{offer.get_json()['offer']['id']}/accept",
        headers=headers, json={})
    assert accepted.status_code == 200, accepted.get_json()
    quote = client.get(
        f'/api/orders/home_care/{oid}/cancellation-quote',
        headers=headers).get_json()['cancellation']
    assert quote['percent'] == 100 and quote['fee_egp'] == 400
    # بلا تأكيد مبلغ لا إلغاء
    blocked = client.post(f'/api/orders/home_care/{oid}/transition',
                          headers=headers, json={
                              'to': 'cancelled', 'reason': 'ظرف'})
    assert blocked.status_code == 409
    assert '400' in blocked.get_json()['message']
    done = client.post(f'/api/orders/home_care/{oid}/transition',
                       headers=headers, json={
                           'to': 'cancelled', 'reason': 'ظرف',
                           'confirm_fee': True})
    assert done.status_code == 200, done.get_json()
    item = db.session.get(NursingServiceRequest, oid)
    assert item.cancellation_fee_egp == 400
    assert item.cancelled_by_role == 'patient'
    # وحدة: أكثر من 4 ساعات مجاني
    item2 = NursingServiceRequest(
        patient_id=1, service_type='x', total_egp=400,
        scheduled_at=datetime.utcnow() + timedelta(hours=5))
    assert cancellation_quote(item2)['fee_egp'] == 0


def test_dispatch_batches_and_expand(client):
    _, _, headers = _patient()
    gov, city = _geo()
    nurses = [_nurse(area=city, governorate=gov) for _ in range(12)]
    order = _create(client, headers, area_label=city,
                    governorate=gov, city=city)
    oid = order['id']
    assert order['dispatch']['batch'] == 1
    assert order['dispatch']['recipients_count'] == 10
    # خارج الدفعة الأولى لا يرى الطلب
    visible = [n for n, _, _, h in nurses
               if client.get(f'/api/orders/home_care/{oid}',
                             headers=h).status_code == 200]
    assert len(visible) == 10
    # استحقاق التوسيع بلا عروض: قراءة المريض توسع للدفعة الثانية
    item = db.session.get(NursingServiceRequest, oid)
    item.dispatch_next_at = datetime.utcnow() - timedelta(minutes=1)
    db.session.commit()
    detail = client.get(f'/api/orders/home_care/{oid}',
                        headers=headers).get_json()['order']
    assert detail['dispatch']['batch'] == 2
    assert detail['dispatch']['recipients_count'] == 12
    visible = [n for n, _, _, h in nurses
               if client.get(f'/api/orders/home_care/{oid}',
                             headers=h).status_code == 200]
    assert len(visible) == 12


def test_edit_before_accept_and_change_request(client):
    _, _, headers = _patient()
    gov, city = _geo()
    nurse, _, _, nurse_h = _nurse(area=city, governorate=gov)
    other, _, _, _ = _nurse(area='المعادي')
    order = _create(client, headers, area_label=city,
                    governorate=gov, city=city)
    oid = order['id']
    offer = _offer(client, nurse_h, oid, price=300)
    assert offer.status_code == 201
    # تعديل منطقة لبلا مغطٍّ يرفض ويبقي الطلب كما هو
    bad = client.post(f'/api/orders/home_care/{oid}/edit',
                      headers=headers,
                      json={'governorate': 'أسوان',
                            'city': 'أسوان الجديدة'})
    assert bad.status_code == 409
    edited = client.post(f'/api/orders/home_care/{oid}/edit',
                         headers=headers, json={
                             'description': 'وصف محدث لازم',
                             'scheduled_at': '2027-02-02T09:00:00'})
    assert edited.status_code == 200, edited.get_json()
    accepted = client.post(
        f"/api/orders/home_care/{oid}/offers/"
        f"{offer.get_json()['offer']['id']}/accept",
        headers=headers, json={})
    assert accepted.status_code == 200
    # تعديل مباشر بعد القبول محظور، طلب تغيير بموافقة مقدم
    assert client.post(f'/api/orders/home_care/{oid}/edit',
                       headers=headers,
                       json={'description': 'x'}).status_code == 409
    change = client.post(
        f'/api/orders/home_care/{oid}/change-request',
        headers=headers, json={'scheduled_at': '2027-02-03T12:00:00',
                               'note': 'تأجيل يوم'})
    assert change.status_code == 200, change.get_json()
    decided = client.post(
        f'/api/orders/home_care/{oid}/change-request/decide',
        headers=nurse_h, json={'approve': True})
    assert decided.status_code == 200, decided.get_json()
    assert decided.get_json()['order']['status'] == 'scheduled'
    assert decided.get_json()['order']['change_request'][
        'status'] == 'approved'


def test_provider_cancel_republishes_and_report_gate(client):
    _, _, headers = _patient()
    gov, city = _geo()
    nurse, _, _, nurse_h = _nurse(area=city, governorate=gov)
    nurse2, _, _, nurse2_h = _nurse(area=city, governorate=gov)
    order = _create(client, headers, area_label=city,
                    governorate=gov, city=city)
    oid = order['id']
    offer = _offer(client, nurse_h, oid, price=300)
    client.post(f"/api/orders/home_care/{oid}/offers/"
                f"{offer.get_json()['offer']['id']}/accept",
                headers=headers, json={})
    # إغلاق بلا وصول/تقرير محظور
    assert client.post(f'/api/orders/home_care/{oid}/visit-report',
                       headers=nurse_h,
                       json={'done': 'x'}).status_code == 409
    cancelled = client.post(
        f'/api/orders/home_care/{oid}/transition', headers=nurse_h,
        json={'to': 'cancelled', 'reason': 'ظرف طارئ'})
    assert cancelled.status_code == 200, cancelled.get_json()
    reopened = cancelled.get_json()['order']
    assert reopened['status'] == 'submitted'
    item = db.session.get(NursingServiceRequest, oid)
    assert item.nurse_id is None and item.total_egp is None
    # مقدم آخر يقدم ويُقبل، وصول ثم تقرير ثم تأكيد
    offer2 = _offer(client, nurse2_h, oid, price=310)
    assert offer2.status_code == 201, offer2.get_json()
    client.post(f"/api/orders/home_care/{oid}/offers/"
                f"{offer2.get_json()['offer']['id']}/accept",
                headers=headers, json={})
    assert client.post(f'/api/orders/home_care/{oid}/arrive',
                       headers=nurse2_h, json={}).status_code == 200
    assert client.post(
        f'/api/orders/home_care/{oid}/confirm-completion',
        headers=headers, json={}).status_code == 409
    report = client.post(f'/api/orders/home_care/{oid}/visit-report',
                         headers=nurse2_h, json={
                             'done': 'غيّرت على الجرح',
                             'vitals': 'ضغط 120/80',
                             'followup': 'متابعة بعد يومين'})
    assert report.status_code == 200, report.get_json()
    assert report.get_json()['order']['visit_report'][
        'done'] == 'غيّرت على الجرح'
    done = client.post(
        f'/api/orders/home_care/{oid}/confirm-completion',
        headers=headers, json={})
    assert done.get_json()['order']['status'] == 'completed'


def test_quiet_hours_unit():
    # 22:00 UTC = 00:00 القاهرة (شتاء UTC+2) داخل الهدوء
    night = datetime(2026, 12, 23, 22, 0)
    until = quiet_until_utc(night)
    assert until is not None and until.hour == 5  # 07:00 القاهرة
    noon = datetime(2026, 12, 23, 10, 0)
    assert quiet_until_utc(noon) is None
