"""بند 3/11: الموقع بالتحديد أو الإدخال اليدوي يُحفظ مع الطلب،
وبحث الممرض بالاسم/المحافظة بالكتابة."""
import json
import uuid

from src.models.lab_radiology import LabRequest
from src.routes.order_flow import _clean_address_snapshot
from tests.test_order_flow import _lab_with_price, _patient


def test_clean_snapshot_whitelist_and_consent():
    snap, err = _clean_address_snapshot({
        'address': ' شارع 1 ', 'governorate': 'الإسكندرية',
        'city': 'سموحة', 'latitude': 31.21, 'longitude': 29.95,
        'accuracy_m': 25, 'consent': True, 'source': 'gps+manual',
        'evil': 'x' * 5000,
    })
    assert err is None
    assert snap['governorate'] == 'الإسكندرية'
    assert snap['city'] == 'سموحة'
    assert snap['place_name'] == 'سموحة، الإسكندرية'
    assert snap['latitude'] == 31.21 and snap['accuracy_m'] == 25
    assert 'evil' not in snap
    # بلا موافقة: الإحداثيات وحدها تُحذف واليدوي يبقى
    snap, err = _clean_address_snapshot({
        'governorate': 'القاهرة', 'city': 'مدينة نصر',
        'latitude': 30.05, 'longitude': 31.25})
    assert err is None
    assert 'latitude' not in snap and snap['source'] == 'manual'
    # إحداثيات موافق عليها لكن غير صالحة: رفض صريح لا فقد صامت
    from flask import Flask
    with Flask(__name__).app_context():
        snap, err = _clean_address_snapshot({
            'latitude': 10.0, 'longitude': 10.0, 'consent': True})
    assert snap is None and err is not None


def test_pickup_order_keeps_manual_and_gps_location(client):
    _, _, headers = _patient()
    _, reg, _, test = _lab_with_price()
    created = client.post('/api/orders/lab', headers=headers, json={
        'confirmed': True,
        'idempotency_key': 'loc-' + uuid.uuid4().hex,
        'provider_registration_id': reg.id,
        'fulfillment': 'pickup',
        'items': [{'item_id': test.id, 'quantity': 1}],
        'address_snapshot': {
            'address': 'شارع الاختبار', 'address_details': 'دور 2',
            'governorate': 'الإسكندرية', 'city': 'سموحة',
            'latitude': 31.2156, 'longitude': 29.9553,
            'accuracy_m': 30, 'consent': True,
            'source': 'gps+manual', 'junk': 'drop-me',
        }})
    assert created.status_code == 201, created.get_json()
    snap = created.get_json()['order']['address_snapshot']
    assert snap['governorate'] == 'الإسكندرية'
    assert snap['city'] == 'سموحة'
    assert snap['latitude'] == 31.2156
    assert snap['source'] == 'gps+manual'
    assert 'junk' not in snap
    row = LabRequest.query.get(created.get_json()['order']['id'])
    assert json.loads(row.address_snapshot_json)['city'] == 'سموحة'
    # إحداثيات الاستلام لا تتحول لعنوان سحب منزلي
    assert row.collection_lat is None
    # التفاصيل تعيد الموقع المحفوظ مع الطلب
    detail = client.get(
        f"/api/orders/lab/{row.id}", headers=headers)
    assert detail.get_json()['order']['address_snapshot'][
        'place_name'] == 'سموحة، الإسكندرية'


def test_saved_location_keeps_governorate_city(client):
    _, _, headers = _patient()
    saved = client.put('/api/orders/location', headers=headers, json={
        'address': 'عنوان يدوي', 'governorate': 'البحيرة',
        'city': 'دمنهور'})
    assert saved.status_code == 200, saved.get_json()
    loc = saved.get_json()['location']
    assert loc['governorate'] == 'البحيرة'
    assert loc['city'] == 'دمنهور'
    assert loc['place_name'] == 'دمنهور، البحيرة'
    got = client.get('/api/orders/location', headers=headers)
    assert got.get_json()['location']['city'] == 'دمنهور'
