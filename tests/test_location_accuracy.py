"""دقة الموقع والقرب بالمسافة الفعلية: لا مدينة مستنتجة ولا مسافة مخترعة."""

import io
import uuid

import pytest

from src.geo import distance_km, parse_coords
from src.models.terms import CURRENT_TERMS_VERSION
from src.models.egypt_healthcare import HealthcareDirectoryRecord
from src.models.provider import ProviderRegistration
from src.models.user import db


def test_parse_coords_egypt_bounds():
    assert parse_coords(30.0444, 31.2357) == (30.0444, 31.2357)
    assert parse_coords('30.0444', '31.2357') == (30.0444, 31.2357)
    # خارج مصر أو ناقصة: مرفوضة
    assert parse_coords(48.85, 2.35) is None  # باريس
    assert parse_coords(None, 31.2) is None
    assert parse_coords(30.0, '') is None
    assert parse_coords('x', 'y') is None


def test_distance_km_street_level_precision():
    # ~١١١ مترًا شمالًا
    assert abs(distance_km(30.0, 31.0, 30.001, 31.0) - 0.111) < 0.005
    assert distance_km(30.0, 31.0, 30.0, 31.0) == 0


def _record(name, lat=None, lng=None):
    return HealthcareDirectoryRecord(
        name_ar=name, name_en=name, facility_type='laboratory',
        governorate='القاهرة', city='مدينة نصر', address='شارع مثال',
        phone='01000000000', latitude=lat, longitude=lng,
    )


def test_directory_nearest_located_first_unlocated_after(client):
    suffix = uuid.uuid4().hex[:6]
    db.session.add_all([
        _record(f'معمل بعيد {suffix}', 30.10, 31.30),
        _record(f'معمل قريب {suffix}', 30.045, 31.236),
        _record(f'معمل بلا موقع {suffix}'),
    ])
    db.session.commit()

    res = client.get(
        '/api/facilities?type=lab&nearest=1&lat=30.0444&lng=31.2357&per_page=100')
    assert res.status_code == 200
    facilities = [f for f in res.get_json()['facilities'] if suffix in f['name_ar']]
    assert [f['name_ar'] for f in facilities] == [
        f'معمل قريب {suffix}', f'معمل بعيد {suffix}', f'معمل بلا موقع {suffix}']
    assert facilities[0]['distance_km'] < facilities[1]['distance_km']
    assert facilities[0]['has_precise_location'] is True
    # غير المحددة: بعد المحددة وبلا مسافة مخترعة
    assert facilities[2]['distance_km'] is None
    assert facilities[2]['has_precise_location'] is False


def test_directory_nearest_ignores_coords_outside_egypt(client):
    res = client.get('/api/facilities?type=lab&nearest=1&lat=48.85&lng=2.35')
    assert res.status_code == 200
    assert all(f['distance_km'] is None for f in res.get_json()['facilities'])


class _FakeStorage:
    is_configured = True

    def upload_file(self, data, filename=None, content_type=None,
                    prefix='uploads'):
        return {'key': f'{prefix}/{uuid.uuid4().hex}', 'size': len(data),
                'content_type': content_type, 'sha256': 'a' * 64}


@pytest.fixture(autouse=True)
def _fake_storage(monkeypatch):
    fake = _FakeStorage()
    monkeypatch.setattr(
        'src.services.provider_documents.get_storage_service', lambda: fake)
    monkeypatch.setattr(
        'src.services.storage_service.get_storage_service', lambda: fake)


def _register_pharmacy(client, **extra):
    email = f"loc-pharmacy-{uuid.uuid4().hex[:8]}@example.org"
    payload = {
        'email': email, 'password': 'password123', 'user_type': 'pharmacy', 'terms_version': CURRENT_TERMS_VERSION,
        'first_name': 'صيدلية', 'last_name': 'موقع', 'phone': '01098765432',
        'legal_name': 'صيدلية الموقع الدقيق', 'license_number': 'PH-LOC-1',
        'address': 'شارع مثال', 'city': 'القاهرة',
        # مستندات اعتماد إلزامية (بند 4)
        'doc_license': (io.BytesIO(b'\xff\xd8\xff' + b'x' * 50), 'l.jpg'),
        'doc_id_front': (io.BytesIO(b'\x89PNG\r\n\x1a\n' + b'x' * 50), 'f.png'),
        'doc_id_back': (io.BytesIO(b'%PDF-1.4\n' + b'x' * 50), 'b.pdf'),
    }
    payload.update(extra)
    return client.post('/api/auth/register', data=payload,
                       content_type='multipart/form-data'), email


def test_register_pharmacy_with_precise_location(client):
    res, email = _register_pharmacy(
        client, latitude=30.0444, longitude=31.2357, location_accuracy_m=12)
    assert res.status_code == 201, res.get_json()
    provider = ProviderRegistration.query.join(
        ProviderRegistration.user).filter_by(email=email).first()
    assert provider is not None
    assert provider.coords == (30.0444, 31.2357)
    assert provider.to_dict()['has_precise_location'] is True
    assert provider.to_dict()['location_accuracy_m'] == 12


def test_register_pharmacy_rejects_coords_outside_egypt(client):
    res, _ = _register_pharmacy(client, latitude=48.85, longitude=2.35)
    assert res.status_code == 400


def test_provider_location_update_and_clear(client):
    res, email = _register_pharmacy(client)
    assert res.status_code == 201, res.get_json()
    headers = {'Authorization': f"Bearer {res.get_json()['token']}"}

    bad = client.put('/api/auth/provider-location', headers=headers,
                     json={'latitude': 48.85, 'longitude': 2.35})
    assert bad.status_code == 400

    ok = client.put('/api/auth/provider-location', headers=headers, json={
        'latitude': 30.05, 'longitude': 31.24, 'location_accuracy_m': 8})
    assert ok.status_code == 200, ok.get_json()
    assert ok.get_json()['provider']['has_precise_location'] is True
    assert ok.get_json()['provider']['latitude'] == 30.05

    cleared = client.delete('/api/auth/provider-location', headers=headers)
    assert cleared.status_code == 200
    assert cleared.get_json()['provider']['has_precise_location'] is False


def test_pharmacy_providers_sorted_by_real_distance(client):
    # صيدليتان معتمدتان: قريبة محددة، وأخرى بلا موقع تظهر بعدها.
    from werkzeug.security import generate_password_hash
    from src.models.user import User

    suffix = uuid.uuid4().hex[:6]
    for name, lat, lng in [(f'صيدلية قريبة {suffix}', 30.045, 31.236),
                           (f'صيدلية بلا موقع {suffix}', None, None)]:
        user = User(email=f"loc-{uuid.uuid4().hex[:8]}@example.org",
                    password_hash=generate_password_hash('password123'),
                    user_type='pharmacy')
        db.session.add(user)
        db.session.flush()
        db.session.add(ProviderRegistration(
            user_id=user.id, provider_type='pharmacy', legal_name=name,
            license_number=f'PH-{uuid.uuid4().hex[:6]}', phone='01098765432',
            address='شارع مثال', city='القاهرة', status='approved',
            latitude=lat, longitude=lng))
    db.session.commit()

    res, _ = _register_pharmacy(client)
    headers = {'Authorization': f"Bearer {res.get_json()['token']}"}
    listed = client.get(
        '/api/pharmacies/providers?lat=30.0444&lng=31.2357', headers=headers)
    assert listed.status_code == 200
    rows = [r for r in listed.get_json() if suffix in r['name']]
    assert [r['name'] for r in rows] == [
        f'صيدلية قريبة {suffix}', f'صيدلية بلا موقع {suffix}']
    assert rows[0]['distance_km'] is not None and rows[0]['distance_km'] < 1
    assert rows[1]['distance_km'] is None
    assert rows[1]['has_precise_location'] is False
