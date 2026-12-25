"""External-review batch 2: fake signup rejection, AI safety, delete account."""
import os
import uuid
from unittest.mock import patch


from src.models.terms import CURRENT_TERMS_VERSION
def _payload(email, phone='01098765432'):
    return {'email': email, 'password': 'password123', 'user_type': 'patient', 'terms_version': CURRENT_TERMS_VERSION,
            'first_name': 'اختبار', 'last_name': 'مراجعة', 'phone': phone}


def test_disposable_email_rejected(client):
    res = client.post('/api/auth/register', json=_payload('someone@mailinator.com'))
    assert res.status_code == 400


def test_fake_phone_rejected(client):
    email = f"fake-{uuid.uuid4().hex[:8]}@example.org"
    res = client.post('/api/auth/register', json=_payload(email, '01000000000'))
    assert res.status_code == 400


def test_email_confirmation_required_when_supabase_configured(client):
    email = f"confirm-{uuid.uuid4().hex[:8]}@example.org"
    with patch.dict(os.environ, {'SUPABASE_URL': 'https://example.supabase.co',
                                 'SUPABASE_ANON_KEY': 'anon'}), \
            patch('src.routes.auth._supabase_signup', return_value=(True, None)):
        res = client.post('/api/auth/register', json=_payload(email))
    assert res.status_code == 201
    body = res.get_json()
    assert body['needs_confirmation'] is True
    assert 'token' not in body
    # Classic login is blocked until confirmation.
    login = client.post('/api/auth/login', json={
        'identifier': email, 'password': 'password123'})
    assert login.status_code == 403
    assert login.get_json()['needs_confirmation'] is True


def test_ai_emergency_and_dosage_precheck(client):
    email = f"ai-{uuid.uuid4().hex[:8]}@example.org"
    reg = client.post('/api/auth/register', json=_payload(email))
    headers = {'Authorization': f"Bearer {reg.get_json()['token']}"}
    res = client.post('/api/ai/chat', headers=headers,
                      json={'message': 'عندي ألم في الصدر وصعوبة تنفس'})
    body = res.get_json()
    assert body['emergency_detected'] is True
    assert '123' in body['response']
    res = client.post('/api/ai/chat', headers=headers,
                      json={'message': 'اخد كام قرص من الدواء ده؟ جرعة الباراسيتامول ايه'})
    body = res.get_json()
    assert body['dosage_refused'] is True


def test_delete_own_account(client):
    email = f"del-{uuid.uuid4().hex[:8]}@example.org"
    reg = client.post('/api/auth/register', json=_payload(email))
    headers = {'Authorization': f"Bearer {reg.get_json()['token']}"}
    bad = client.delete('/api/auth/account', headers=headers,
                        json={'password': 'wrong-password'})
    assert bad.status_code == 401
    ok = client.delete('/api/auth/account', headers=headers,
                       json={'password': 'password123'})
    assert ok.status_code == 200
    # مهلة 30 يومًا: دخول مسموح لشاشة الاستعادة فقط
    login = client.post('/api/auth/login', json={
        'identifier': email, 'password': 'password123'})
    assert login.status_code == 200
    assert login.get_json()['user']['deletion_pending']['status'] == 'pending'
