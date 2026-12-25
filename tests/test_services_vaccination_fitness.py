"""خدمات/تطعيمات/لياقة/سرعة وحذف الاستشارات المنتهية."""
import io
import uuid

import pytest


from src.models.terms import CURRENT_TERMS_VERSION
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


def _register(client, user_type='patient'):
    email = f"svc-{uuid.uuid4().hex[:8]}@example.org"
    payload = {
        'email': email, 'password': 'password123', 'user_type': user_type, 'terms_version': CURRENT_TERMS_VERSION,
        'first_name': 'اختبار', 'last_name': 'خدمات', 'phone': '01098765434',
        'legal_name': 'طبيب اختبار', 'license_number': 'DOC-TEST-1',
        'address': 'القاهرة', 'city': 'القاهرة',
    }
    if user_type != 'patient':
        # مستندات اعتماد إلزامية (بند 4)
        payload.update({
            'doc_license': (io.BytesIO(b'\xff\xd8\xff' + b'x' * 50), 'l.jpg'),
            'doc_id_front': (io.BytesIO(b'\x89PNG\r\n\x1a\n' + b'x' * 50), 'f.png'),
            'doc_id_back': (io.BytesIO(b'%PDF-1.4\n' + b'x' * 50), 'b.pdf'),
        })
        res = client.post('/api/auth/register', data=payload,
                          content_type='multipart/form-data')
    else:
        res = client.post('/api/auth/register', json=payload)
    assert res.status_code == 201, res.get_json()
    data = res.get_json()
    return {'Authorization': f"Bearer {data['token']}"}, data['user']['id']


def test_vaccination_family_members_from_all_groups(client):
    headers, _ = _register(client)
    names = []
    for group_name, member_name in [('عائلة أولى', 'ليلى'), ('عائلة ثانية', 'عمر')]:
        group = client.post('/api/family/groups', headers=headers,
                            json={'name': group_name}).get_json()['group']
        res = client.post(f"/api/family/groups/{group['id']}/members",
                          headers=headers, json={
                              'first_name': member_name, 'last_name': 'علي',
                              'relationship': 'ابن'})
        assert res.status_code == 201, res.get_json()
        names.append(member_name)

    res = client.get('/api/vaccinations/family-members', headers=headers)
    assert res.status_code == 200, res.get_json()
    members = res.get_json()['members']
    assert {m['first_name'] for m in members} >= set(names)
    assert {m['group_name'] for m in members} >= {'عائلة أولى', 'عائلة ثانية'}


def test_vaccination_schedule_child_adult_with_sources(client):
    headers, _ = _register(client)
    res = client.get('/api/vaccinations/schedule', headers=headers)
    assert res.status_code == 200, res.get_json()
    data = res.get_json()
    assert len(data['child_schedule']) >= 18
    assert len(data['adult_schedule']) >= 8
    assert any(v['category'] == 'mandatory' and 'الخماسي' in v['vaccine_name']
               for v in data['child_schedule'])
    assert 'وزارة الصحة والسكان المصرية' in data['sources']['child']['name']
    assert 'CDC' in data['sources']['adult']['name']


def test_delete_only_finished_consultation_from_own_list(client, app):
    patient_headers, patient_id = _register(client)
    _, doctor_id = _register(client, 'doctor')

    from src.models.consultation import Consultation
    from src.models.user import db
    with app.app_context():
        finished = Consultation(patient_id=patient_id, doctor_id=doctor_id,
                                status='cancelled', meeting_room='test-finished', meeting_url='https://example.org/finished')
        upcoming = Consultation(patient_id=patient_id, doctor_id=doctor_id,
                                status='accepted', meeting_room='test-upcoming', meeting_url='https://example.org/upcoming')
        db.session.add_all([finished, upcoming])
        db.session.commit()
        finished_id, upcoming_id = finished.id, upcoming.id

    blocked = client.delete(f'/api/consultations/{upcoming_id}',
                            headers=patient_headers)
    assert blocked.status_code == 400

    deleted = client.delete(f'/api/consultations/{finished_id}',
                            headers=patient_headers)
    assert deleted.status_code == 200, deleted.get_json()

    mine = client.get('/api/consultations', headers=patient_headers).get_json()
    assert finished_id not in {row['id'] for row in mine['consultations']}
    assert upcoming_id in {row['id'] for row in mine['consultations']}

    from src.models.provider_foundation import ProviderRequestEvent as RequestEvent
    with app.app_context():
        event = (RequestEvent.query
                 .filter_by(entity_type='consultation', entity_id=finished_id,
                            to_status='deleted')
                 .first())
        assert event is not None


def test_public_bootstrap_one_request_and_cache(client):
    res = client.get('/api/public/bootstrap')
    assert res.status_code == 200, res.get_json()
    data = res.get_json()
    assert data['success'] is True
    assert 'settings' in data and 'cms' in data
    assert 's-maxage=15' in res.headers.get('Cache-Control', '')
