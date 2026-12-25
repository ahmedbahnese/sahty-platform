"""دورة كلمة السر: الاستعادة تلغي المحلية القديمة، وGoogle بلا كلمة محلية."""
import uuid

import pytest
from werkzeug.security import generate_password_hash

import src.routes.auth as auth_module
from src.models.terms import CURRENT_TERMS_VERSION
from src.models.user import db, User


def _email(prefix):
    return f'{prefix}-{uuid.uuid4().hex[:10]}@example.com'


def _supa(email, provider='google'):
    return {
        'email': email,
        'email_confirmed_at': '2026-12-23T00:00:00Z',
        'app_metadata': {'provider': provider},
        'user_metadata': {'full_name': 'مريض تجريبي'},
    }


@pytest.fixture()
def mock_supabase(monkeypatch):
    state = {}
    monkeypatch.setattr(
        auth_module, '_supabase_user',
        lambda token: state.get('result', (None, 'invalid_token')))

    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setenv('SUPABASE_URL', 'https://example.supabase.co')
    monkeypatch.setenv('SUPABASE_ANON_KEY', 'anon-test')
    monkeypatch.setattr(
        auth_module.urllib.request, 'urlopen',
        lambda req, timeout=15: _Resp())
    return state


def _google_login(client, mock_supabase, email):
    mock_supabase['result'] = (_supa(email), None)
    resp = client.post('/api/auth/supabase', json={'access_token': 'tok', 'terms_version': CURRENT_TERMS_VERSION})
    assert resp.status_code in (200, 201), resp.get_json()
    return resp.get_json()


def test_google_user_has_no_local_password_and_can_set_one(
        client, mock_supabase):
    email = _email('google-set')
    data = _google_login(client, mock_supabase, email)
    assert data['user']['has_local_password'] is False
    headers = {'Authorization': f"Bearer {data['token']}"}
    resp = client.post('/api/auth/change-password', headers=headers, json={
        'new_password': 'newpassword123'})
    assert resp.status_code == 200, resp.get_json()
    # الجلسة أُلغيت بعد التعيين، والدخول المحلي بالجديدة يعمل
    login = client.post('/api/auth/login', json={
        'email': email, 'password': 'newpassword123'})
    assert login.status_code == 200, login.get_json()
    assert login.get_json()['user']['has_local_password'] is True


def test_google_user_can_delete_and_restore_without_password(
        client, mock_supabase):
    email = _email('google-del')
    data = _google_login(client, mock_supabase, email)
    headers = {'Authorization': f"Bearer {data['token']}"}
    bad = client.delete('/api/auth/account', headers=headers,
                        json={'confirm_word': 'غلط'})
    assert bad.status_code == 401
    resp = client.delete('/api/auth/account', headers=headers,
                         json={'confirm_word': 'حذف'})
    assert resp.status_code == 200, resp.get_json()
    # دخول جديد بجوجل ثم استعادة بكلمة التأكيد فقط
    data2 = _google_login(client, mock_supabase, email)
    headers2 = {'Authorization': f"Bearer {data2['token']}"}
    restore = client.post('/api/auth/account/restore', headers=headers2,
                          json={'confirm': True, 'confirm_word': 'استعادة'})
    assert restore.status_code == 200, restore.get_json()


def test_reset_password_rotates_local_and_revokes_sessions(
        client, mock_supabase):
    email = _email('reset')
    user = User(username=email.split('@')[0], email=email,
                password_hash=generate_password_hash('oldpassword123'),
                user_type='patient', is_active=True)
    db.session.add(user)
    db.session.commit()
    login = client.post('/api/auth/login', json={
        'email': email, 'password': 'oldpassword123'})
    assert login.status_code == 200
    old_token = login.get_json()['token']

    mock_supabase['result'] = (_supa(email, provider='email'), None)
    resp = client.post('/api/auth/reset-password', json={
        'access_token': 'recovery-tok', 'new_password': 'brandnew123'})
    assert resp.status_code == 200, resp.get_json()

    # القديمة ماتت محليًا، والجديدة تعمل، والجلسة القديمة ملغاة
    assert client.post('/api/auth/login', json={
        'email': email, 'password': 'oldpassword123'}).status_code == 401
    assert client.post('/api/auth/login', json={
        'email': email, 'password': 'brandnew123'}).status_code == 200
    profile = client.get('/api/auth/profile',
                         headers={'Authorization': f'Bearer {old_token}'})
    assert profile.status_code == 401


def test_local_user_still_needs_current_password(client):
    email = _email('local')
    db.session.add(User(username=email.split('@')[0], email=email,
                        password_hash=generate_password_hash('password123'),
                        user_type='patient', is_active=True))
    db.session.commit()
    login = client.post('/api/auth/login', json={
        'email': email, 'password': 'password123'})
    headers = {'Authorization': f"Bearer {login.get_json()['token']}"}
    resp = client.post('/api/auth/change-password', headers=headers, json={
        'new_password': 'another12345'})
    assert resp.status_code == 400
    delete = client.delete('/api/auth/account', headers=headers,
                           json={'confirm_word': 'حذف'})
    assert delete.status_code == 401
