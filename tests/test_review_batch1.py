"""External-review batch 1: demo hiding, required center/pharmacy."""
import uuid


from src.models.terms import CURRENT_TERMS_VERSION
def _register(client):
    email = f"batch1-{uuid.uuid4().hex[:8]}@example.org"
    res = client.post('/api/auth/register', json={
        'email': email, 'password': 'password123', 'user_type': 'patient', 'terms_version': CURRENT_TERMS_VERSION,
        'first_name': 'اختبار', 'last_name': 'مراجعة', 'phone': '01098765432',
    })
    assert res.status_code == 201, res.get_json()
    return {'Authorization': f"Bearer {res.get_json()['token']}"}


def test_demo_doctor_hidden_from_public_list(client):
    res = client.get('/api/doctors?per_page=50')
    assert res.status_code == 200
    phones = [d.get('phone') for d in res.get_json()['doctors']]
    assert '01098761234' not in phones


def test_pharmacy_order_requires_platform_pharmacy(client):
    headers = _register(client)
    res = client.post('/api/pharmacy-orders', headers=headers, json={
        'order_type': 'manual',
        'medications_json': '[{"name": "دواء"}]',
    })
    assert res.status_code == 400
    assert 'صيدلية' in res.get_json()['message']


def test_lab_request_requires_center(client):
    headers = _register(client)
    res = client.post('/api/lab-requests', headers=headers, json={
        'test_name': 'CBC',
    })
    assert res.status_code == 400
    assert 'مركز' in res.get_json()['message']


def test_radiology_request_requires_center(client):
    headers = _register(client)
    res = client.post('/api/radiology-requests', headers=headers, json={
        'scan_type': 'xray', 'body_part': 'الصدر',
    })
    assert res.status_code == 400
    assert 'مركز' in res.get_json()['message']
