"""تفضيل المظهر المحفوظ مع الحساب: light/dark/system فقط."""
import uuid


from src.models.terms import CURRENT_TERMS_VERSION
def _token(client):
    email = f"theme_{uuid.uuid4().hex[:8]}@test.com"
    client.post('/api/auth/register', json={
        'first_name': 'Theme', 'last_name': 'User', 'email': email,
        'password': 'Secure123!', 'date_of_birth': '1990-01-01',
        'gender': 'male', 'user_type': 'patient', 'terms_version': CURRENT_TERMS_VERSION,
        'national_id': '2' + uuid.uuid4().hex[:13].translate(str.maketrans('abcdef', '123456')),
    })
    res = client.post('/api/auth/login', json={'email': email, 'password': 'Secure123!'})
    data = res.get_json() or {}
    return data.get('token') or data.get('access_token')


def test_theme_saved_with_account(client):
    token = _token(client)
    assert token
    headers = {'Authorization': f'Bearer {token}'}
    res = client.put('/api/auth/theme', json={'theme_preference': 'dark'}, headers=headers)
    assert res.status_code == 200
    assert res.get_json()['theme_preference'] == 'dark'
    profile = client.get('/api/auth/profile', headers=headers)
    assert profile.status_code == 200
    assert profile.get_json()['user']['theme_preference'] == 'dark'


def test_theme_invalid_rejected(client):
    token = _token(client)
    headers = {'Authorization': f'Bearer {token}'}
    res = client.put('/api/auth/theme', json={'theme_preference': 'blue'}, headers=headers)
    assert res.status_code == 400


def test_theme_requires_auth(client):
    res = client.put('/api/auth/theme', json={'theme_preference': 'dark'})
    assert res.status_code in (401, 403)
