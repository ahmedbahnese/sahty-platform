"""home_care تغطية هندسية: قائمة مغلقة، نطاق داخل المحافظة،
مسافة مستقيمة/وصول تقديري موثق فقط، ترتيب، خصوصية، طلب قائم
لا يتأثر بتعديل التغطية — بلا دفع إلكتروني."""
from datetime import datetime, timedelta

from src.models.home_care import ProviderCoverage
from src.models.professional import NursingServiceRequest
from src.models.user import User, db
from src.services.coverage_geo import (
    GOVERNORATES, eta_estimate, validate_coverage_entry)
from src.services.home_care import (
    coverage_complete, match_coverage, sorted_covering_nurses)
from tests.test_home_care_phase1 import _nurse, _open_payload, _patient

# مدينة نصر تقريبًا ومركز قريب منها داخل القاهرة
NASR = (30.0511, 31.3656)
NEAR_NASR = (30.0600, 31.3700)
MAADI = (29.9602, 31.2569)


def test_closed_list_and_validation_units():
    assert len(GOVERNORATES) == 27
    ok, err = validate_coverage_entry({
        'governorate': 'القاهرة', 'city': 'مدينة نصر',
        'center_lat': NASR[0], 'center_lng': NASR[1],
        'radius_km': 10})
    assert err is None and ok['radius_km'] == 10
    # مدينة خارج محافظتها / محافظة خارج القائمة ترفض
    assert validate_coverage_entry({
        'governorate': 'القاهرة', 'city': 'دمنهور'})[1]
    assert validate_coverage_entry({
        'governorate': 'محافظة مخترعة', 'city': 'مدينة نصر'})[1]
    # نطاق خارج 1–30 أو بلا مركز يرفض
    assert validate_coverage_entry({
        'governorate': 'القاهرة', 'city': 'مدينة نصر',
        'center_lat': NASR[0], 'center_lng': NASR[1],
        'radius_km': 31})[1]
    assert validate_coverage_entry({
        'governorate': 'القاهرة', 'city': 'مدينة نصر',
        'radius_km': 5})[1]
    # مركز خارج نفس المحافظة (الإسكندرية لقاهرة) يرفض
    assert validate_coverage_entry({
        'governorate': 'القاهرة', 'city': 'مدينة نصر',
        'center_lat': 31.2001, 'center_lng': 29.9187,
        'radius_km': 5})[1]
    # وصول تقديري من مسافة فقط وموسوم تقدير
    eta = eta_estimate(10)
    assert eta['eta_minutes_min'] < eta['eta_minutes_max']
    assert 'تقديري' in eta['eta_label_ar']
    assert eta_estimate(None) is None


def test_incomplete_coverage_no_receiving_and_panel_message(client):
    _, _, headers = _patient()
    nurse, _, service, nurse_h = _nurse(coverage=False)
    assert not coverage_complete(nurse.id)
    # لوحة المقدم: رسالة صريحة + قائمة مغلقة
    panel = client.get('/api/provider/home-care-coverage',
                       headers=nurse_h)
    assert panel.status_code == 200, panel.get_json()
    body = panel.get_json()
    assert body['complete'] is False
    assert 'لن تستقبل طلبات' in body['message_ar']
    assert len(body['options']['governorates']) == 27
    # مفتوح ومباشر وقائمة مقدمين: لا استقبال قبل الاكتمال
    assert client.post('/api/orders/home_care', headers=headers,
                       json=_open_payload(
                           city='الزيتون',
                           area_label='الزيتون')).status_code == 409
    assert client.post('/api/orders/home_care', headers=headers,
                       json=_open_payload(
                           dispatch_mode='direct', city='الزيتون',
                           area_label='الزيتون',
                           requested_nurse_id=nurse.id,
                           provider_service_id=service.id)
                       ).status_code == 409
    providers = client.get(
        '/api/orders/providers/home_care', headers=headers,
        query_string={'governorate': 'القاهرة',
                      'city': 'الزيتون'}).get_json()
    assert all(p['provider_user_id'] != nurse.id
               for p in providers['providers'])
    # حفظ تغطية صالحة يكملها، وخاطئة ترفض وتبقي القديمة
    bad = client.put('/api/provider/home-care-coverage',
                     headers=nurse_h, json={'coverage': [{
                         'governorate': 'القاهرة',
                         'city': 'الزيتون', 'radius_km': 99,
                         'center_lat': NASR[0],
                         'center_lng': NASR[1]}]})
    assert bad.status_code == 400
    assert not coverage_complete(nurse.id)
    saved = client.put('/api/provider/home-care-coverage',
                       headers=nurse_h, json={'coverage': [{
                           'governorate': 'القاهرة',
                           'city': 'الزيتون',
                           'center_lat': NASR[0],
                           'center_lng': NASR[1],
                           'radius_km': 10}]})
    assert saved.status_code == 200, saved.get_json()
    assert saved.get_json()['complete'] is True
    assert coverage_complete(nurse.id)


def test_radius_match_within_governorate_only_and_distance(client):
    _, _, headers = _patient()
    # تغطية مدينة نصر بنطاق 15كم: المعادي داخل النطاق تقريبًا
    # (نفس المحافظة) لكن بلا إحداثيات مريض لا مطابقة نطاق
    nurse, _, _, nurse_h = _nurse(
        area='حلوان', city='حلوان',
        center=(29.8410, 31.3340), radius_km=15)
    assert match_coverage(nurse.id, 'القاهرة', 'طرة',
                          (29.9500, 31.2800))['matched']
    assert not match_coverage(nurse.id, 'القاهرة', 'طرة',
                              None)['matched']
    # نطاق لا يعبر محافظة: جيزة قريبة جغرافيًا لكن خارج القاهرة
    assert not match_coverage(nurse.id, 'الجيزة', 'الدقي',
                              (30.038, 31.212))['matched']
    # طلب بإحداثيات موثقة بموافقة: مسافة مستقيمة + وصول تقديري
    # للمقدم والمريض، بلا إحداثيات خام ولا عنوان قبل القبول
    created = client.post('/api/orders/home_care', headers=headers,
                          json=_open_payload(
                              city='طرة', area_label='طرة',
                              address_snapshot={
                                  'address': '7 شارع سري هندسي',
                                  'latitude': 29.9500,
                                  'longitude': 31.2800,
                                  'consent': True}))
    assert created.status_code == 201, created.get_json()
    oid = created.get_json()['order']['id']
    assert created.get_json()['order']['governorate'] == 'القاهرة'
    preview = client.get(f'/api/orders/home_care/{oid}',
                         headers=nurse_h).get_json()['order']
    assert preview['access_level'] == 'preview'
    assert preview['distance_km'] is not None
    assert 'خط مستقيم' in preview['distance_label_ar']
    assert preview['eta'] and 'تقديري' in preview['eta'][
        'eta_label_ar']
    blob = str(preview)
    assert 'شارع سري هندسي' not in blob
    assert '29.95' not in blob and '29.841' not in blob
    offer = client.post(f'/api/orders/home_care/{oid}/offers',
                        headers=nurse_h,
                        json={'price_egp': 300,
                              'duration_minutes': 60})
    assert offer.status_code == 201, offer.get_json()
    assert offer.get_json()['offer']['distance_km'] == \
        preview['distance_km']
    # بلا موافقة على الإحداثيات يرفض الطلب صراحة
    refused = client.post('/api/orders/home_care', headers=headers,
                          json=_open_payload(address_snapshot={
                              'address': 'عنوان',
                              'latitude': MAADI[0],
                              'longitude': MAADI[1]}))
    assert refused.status_code == 400


def test_no_coords_no_invented_distance_and_sorting(client):
    far, _, _, _ = _nurse(area='المطرية', city='المطرية',
                          center=(30.10, 31.40), radius_km=30)
    near, _, _, _ = _nurse(area='المطرية', city='المطرية',
                           center=NEAR_NASR, radius_km=30)
    no_center, _, _, _ = _nurse(area='المطرية', city='المطرية')
    ordered = [n.user_id for n in sorted_covering_nurses(
        category='home_visit', governorate='القاهرة',
        city='المطرية', patient_coords=NASR)]
    # الأقرب موثقًا أولًا، وبلا مركز أخيرًا بلا رقم مخترع
    assert ordered.index(near.id) < ordered.index(far.id)
    assert ordered.index(far.id) < ordered.index(no_center.id)
    _, _, headers = _patient()
    providers = client.get(
        '/api/orders/providers/home_care', headers=headers,
        query_string={'governorate': 'القاهرة',
                      'city': 'المطرية'}).get_json()['providers']
    mine = [p for p in providers
            if p['provider_user_id'] == no_center.id]
    assert mine and mine[0]['distance_km'] is None
    assert mine[0]['eta'] is None
    assert 'غير محددة' in mine[0]['distance_label_ar']
    # لا إحداثيات خام في عرض المقدمين
    assert 'center_lat' not in str(providers)


def test_coverage_edit_does_not_affect_existing_order(client):
    _, _, headers = _patient()
    nurse, _, _, nurse_h = _nurse(
        area='البساتين', governorate='القاهرة', city='البساتين')
    created = client.post('/api/orders/home_care', headers=headers,
                          json=_open_payload(
                              city='البساتين', area_label='البساتين'))
    assert created.status_code == 201, created.get_json()
    oid = created.get_json()['order']['id']
    # المقدم يغيّر تغطيته بعيدًا بعد إنشاء الطلب
    saved = client.put('/api/provider/home-care-coverage',
                       headers=nurse_h, json={'coverage': [{
                           'governorate': 'الإسكندرية',
                           'city': 'سموحة'}]})
    assert saved.status_code == 200
    # الطلب القائم يبقى مرئيًا ويقبل عرضه (لقطة مستلمين)
    assert client.get(f'/api/orders/home_care/{oid}',
                      headers=nurse_h).status_code == 200
    offer = client.post(f'/api/orders/home_care/{oid}/offers',
                        headers=nurse_h,
                        json={'price_egp': 250,
                              'duration_minutes': 45})
    assert offer.status_code == 201, offer.get_json()
    item = db.session.get(NursingServiceRequest, oid)
    assert item.governorate == 'القاهرة' and item.city == 'البساتين'


def test_coverage_fk_set_null_and_anonymize(client):
    nurse, _, _, _ = _nurse(area='طرة', city='طرة')
    row = ProviderCoverage.query.filter_by(
        provider_user_id=nurse.id).first()
    assert row is not None
    fk = list(ProviderCoverage.__table__.c.provider_user_id
              .foreign_keys)[0]
    assert fk.ondelete == 'SET NULL'
    from src.services.account_deletion import anonymize_account
    user = db.session.get(User, nurse.id)
    anonymize_account(user)
    db.session.commit()
    db.session.expire_all()
    row = db.session.get(ProviderCoverage, row.id)
    assert row.is_active is False and row.center_lat is None
    assert not coverage_complete(nurse.id)


def test_last_activity_tiebreak_unit(client):
    older, _, _, _ = _nurse(area='المرج', city='المرج')
    newer, _, _, _ = _nurse(area='المرج', city='المرج')
    db.session.get(User, older.id).last_login = \
        datetime.utcnow() - timedelta(days=2)
    db.session.get(User, newer.id).last_login = datetime.utcnow()
    db.session.commit()
    ordered = [n.user_id for n in sorted_covering_nurses(
        category='home_visit', governorate='القاهرة',
        city='المرج', patient_coords=None)]
    # بلا مسافة/تقييم: آخر نشاط أولًا
    assert ordered.index(newer.id) < ordered.index(older.id)
