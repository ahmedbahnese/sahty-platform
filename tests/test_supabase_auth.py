"""Supabase Auth sign-in (Google / Microsoft / email) — linking rules.

The Supabase token check is mocked; no network and no real Supabase project
is touched. Covered: new patient creation, linking an existing patient,
rejecting privileged accounts, unconfirmed email, invalid token, and the
not-configured state.
"""
import uuid

import pytest
from werkzeug.security import generate_password_hash

import src.routes.auth as auth_module
from src.models.terms import CURRENT_TERMS_VERSION
from src.models.user import db, User


def _email(prefix):
    return f'{prefix}-{uuid.uuid4().hex[:10]}@example.com'


def _supa(email, provider='google', confirmed=True, name='مريض تجريبي'):
    return {
        'email': email,
        'email_confirmed_at': '2026-12-11T00:00:00Z' if confirmed else None,
        'app_metadata': {'provider': provider},
        'user_metadata': {'full_name': name},
    }


@pytest.fixture()
def mock_supabase(monkeypatch):
    state = {}

    def fake(access_token):
        return state.get('result', (None, 'invalid_token'))

    monkeypatch.setattr(auth_module, '_supabase_user', fake)
    return state


def _post(client, token='test-token'):
    return client.post('/api/auth/supabase', json={'access_token': token, 'terms_version': CURRENT_TERMS_VERSION})


def test_new_google_user_becomes_patient(client, mock_supabase):
    email = _email('google-new')
    mock_supabase['result'] = (_supa(email), None)
    resp = _post(client)
    assert resp.status_code == 201
    data = resp.get_json()
    assert data['is_new'] is True
    assert data['user']['email'] == email
    assert data['user']['user_type'] == 'patient'
    assert data['token']
    # The issued session works exactly like a password login session.
    profile = client.get(
        '/api/auth/profile',
        headers={'Authorization': f"Bearer {data['token']}"},
    )
    assert profile.status_code == 200


def test_existing_patient_links_by_email(client, mock_supabase):
    email = _email('patient-link')
    user = User(
        username=email.split('@')[0],
        email=email,
        password_hash=generate_password_hash('password123'),
        user_type='patient',
        is_active=True,
    )
    db.session.add(user)
    db.session.commit()

    mock_supabase['result'] = (_supa(email, provider='azure'), None)
    resp = _post(client)
    assert resp.status_code == 200
    data = resp.get_json()
    assert data['is_new'] is False
    assert data['user']['id'] == user.id


@pytest.mark.parametrize('user_type', ['super_admin', 'doctor', 'hospital', 'pharmacy'])
def test_privileged_accounts_rejected(client, mock_supabase, user_type):
    email = _email(f'priv-{user_type}')
    db.session.add(User(
        username=email.split('@')[0],
        email=email,
        password_hash=generate_password_hash('password123'),
        user_type=user_type,
        is_active=True,
    ))
    db.session.commit()

    mock_supabase['result'] = (_supa(email), None)
    resp = _post(client)
    assert resp.status_code == 403
    assert 'كلمة المرور' in resp.get_json()['message']
    assert 'token' not in resp.get_json()


def test_unconfirmed_email_rejected(client, mock_supabase):
    mock_supabase['result'] = (_supa(_email('unconfirmed'), confirmed=False), None)
    resp = _post(client)
    assert resp.status_code == 403


def test_invalid_token_rejected(client, mock_supabase):
    mock_supabase['result'] = (None, 'invalid_token')
    resp = _post(client)
    assert resp.status_code == 401


def test_not_configured_returns_503(client, mock_supabase):
    mock_supabase['result'] = (None, 'not_configured')
    resp = _post(client)
    assert resp.status_code == 503


def test_missing_token_rejected(client, mock_supabase):
    resp = client.post('/api/auth/supabase', json={})
    assert resp.status_code == 400
