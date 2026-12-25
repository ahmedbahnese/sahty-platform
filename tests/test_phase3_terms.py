"""Phase 3 — موافقة شروط خادمية (بند 5).

كل بند ثلاثي: صحيح، مرفوض برسالة عربية، وAPI مباشر يرفضه الخادم
بنفس القاعدة. لا حساب/جلسة كاملة بلا نسخة حالية، والقدامى بجلسة
مقيدة حتى الموافقة، والإدارة والدليل لا يُقفلون.
"""
import io
import pathlib
import uuid

import pytest
from werkzeug.security import generate_password_hash

import src.models.terms as terms_module
import src.routes.auth as auth_module
from src.models.doctor import Doctor
from src.models.patient import Patient
from src.models.professional import ProfessionalRoleRequest
from src.models.terms import (
    CURRENT_TERMS_VERSION, UserTermsAcceptance, terms_body_hash,
)
from src.models.user import User, db

ROOT = pathlib.Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def _no_auto_accept(monkeypatch):
    # اختبارات الشروط تختبر الرفض والقدامى فعليًا بلا قبول تلقائي.
    monkeypatch.setenv('SAHTY_TEST_AUTO_ACCEPT_TERMS', '0')
JPG = b'\xff\xd8\xff\xe0' + b'x' * 100
PNG = b'\x89PNG\r\n\x1a\n' + b'x' * 100
PDF = b'%PDF-1.4\n' + b'x' * 100
UA = {'User-Agent': 'Phase3Test/1.0'}


def _email(prefix):
    return f'{prefix}-{uuid.uuid4().hex[:10]}@example.com'


def _docs():
    return {
        'doc_license': (io.BytesIO(JPG), 'license.jpg'),
        'doc_id_front': (io.BytesIO(PNG), 'front.png'),
        'doc_id_back': (io.BytesIO(PDF), 'back.pdf'),
    }


class FakeStorage:
    is_configured = True

    def upload_file(self, data, filename=None, content_type=None,
                    prefix='uploads'):
        return {'key': f'{prefix}/{uuid.uuid4().hex}.jpg',
                'size': len(data), 'content_type': content_type,
                'sha256': 'a' * 64}

    def presigned_download_url(self, key, expires_in=300):
        return f'https://signed.invalid/{key}?exp={expires_in}'


@pytest.fixture()
def fake_storage(monkeypatch):
    fake = FakeStorage()
    monkeypatch.setattr(
        'src.services.provider_documents.get_storage_service',
        lambda: fake)
    monkeypatch.setattr(
        'src.services.storage_service.get_storage_service',
        lambda: fake)
    return fake


@pytest.fixture()
def mock_supabase(monkeypatch):
    state = {}
    monkeypatch.setattr(
        auth_module, '_supabase_user',
        lambda token: state.get('result', (None, 'invalid_token')))
    return state


def _supa(email, provider='google'):
    return {
        'email': email,
        'email_confirmed_at': '2026-12-26T00:00:00Z',
        'app_metadata': {'provider': provider},
        'user_metadata': {'full_name': 'مريض جوجل'},
    }


def _make_user(user_type='patient', email=None, accept=False):
    email = email or _email(user_type)
    user = User(username=f'u{uuid.uuid4().hex[:12]}', email=email,
                password_hash=generate_password_hash('password123'),
                user_type=user_type, is_active=True)
    db.session.add(user)
    db.session.flush()
    db.session.add(Patient(
        user_id=user.id, first_name='قديم', last_name='اختبار',
        email=email, phone='01098765432', gender='other',
        national_id=f'9{uuid.uuid4().int % 10**13:013d}'))
    if accept:
        terms_module.record_acceptance(user, 'register')
    db.session.commit()
    return user


def _login(client, user):
    res = client.post('/api/auth/login', headers=UA, json={
        'email': user.email, 'password': 'password123'})
    assert res.status_code == 200, res.get_json()
    return res.get_json()


def _headers(token):
    return {'Authorization': f'Bearer {token}', **UA}


def _acceptances(user_id):
    return UserTermsAcceptance.query.filter_by(user_id=user_id).all()


# ── مصدر الحقيقة والنص ───────────────────────────────────────────────

def test_current_terms_endpoint_is_single_source(client):
    res = client.get('/api/auth/terms/current')
    assert res.status_code == 200
    terms = res.get_json()['terms']
    assert terms['version'] == CURRENT_TERMS_VERSION
    assert terms['published_at'].startswith('2026-12-26')
    assert terms['body_hash'] == terms_body_hash()
    assert len(terms['body_hash']) == 64


def test_terms_and_privacy_texts_have_no_continuation_acceptance():
    sections = (ROOT / 'src/lib/termsSections.json').read_text('utf-8')
    terms_page = (ROOT / 'src/pages/TermsPage.jsx').read_text('utf-8')
    privacy = (ROOT / 'src/pages/PrivacyPage.jsx').read_text('utf-8')
    assert 'استمرارك' not in sections
    assert 'termsSections.json' in terms_page
    assert 'استمرارك' not in privacy
    # الخصوصية تذكر حفظ IP لغرض إثبات الموافقة.
    assert 'عنوان IP' in privacy
    assert 'إثبات الموافقة' in privacy


def test_frontend_sends_terms_version_and_gate_exists():
    register = (ROOT / 'src/pages/RegisterPage.jsx').read_text('utf-8')
    callback = (ROOT / 'src/pages/AuthCallbackPage.jsx').read_text('utf-8')
    gate = (ROOT / 'src/components/TermsGate.jsx').read_text('utf-8')
    context = (ROOT / 'src/contexts/AuthContext.jsx').read_text('utf-8')
    assert 'terms_version: termsVersion' in register
    assert 'checked={termsConsent}' in register
    assert 'TERMS_REQUIRED' in callback
    assert 'terms_required' in callback
    assert 'acceptTerms' in gate and 'تسجيل الخروج' in gate
    assert 'terms_version' in context


# ── التسجيل العادي والمقدم ───────────────────────────────────────────

def _patient_payload(email, **extra):
    return {
        'email': email, 'password': 'password123',
        'user_type': 'patient', 'first_name': 'جديد',
        'last_name': 'اختبار', 'phone': '01098765432', **extra,
    }


def test_register_patient_with_current_version_records_acceptance(client):
    email = _email('reg-ok')
    res = client.post('/api/auth/register', headers=UA, json=_patient_payload(
        email, terms_version=CURRENT_TERMS_VERSION))
    assert res.status_code == 201, res.get_json()
    assert res.get_json()['terms_required'] is False
    user = User.query.filter_by(email=email).one()
    rows = _acceptances(user.id)
    assert len(rows) == 1
    assert rows[0].version == CURRENT_TERMS_VERSION
    assert rows[0].source == 'register'
    assert rows[0].accepted_at is not None
    assert rows[0].ip_address
    assert rows[0].user_agent == 'Phase3Test/1.0'
    # الجلسة صالحة للاستخدام العادي فورًا.
    profile = client.get('/api/auth/profile',
                         headers=_headers(res.get_json()['token']))
    assert profile.status_code == 200
    assert profile.get_json()['user']['terms_required'] is False


@pytest.mark.parametrize('version', [None, '', '2026-12-11', 'bogus'])
def test_register_patient_without_current_version_422_no_account(
        client, version):
    email = _email('reg-no')
    payload = _patient_payload(email)
    if version is not None:
        payload['terms_version'] = version
    res = client.post('/api/auth/register', headers=UA, json=payload)
    assert res.status_code == 422, res.get_json()
    data = res.get_json()
    assert data['code'] == 'TERMS_REQUIRED'
    assert 'شروط الاستخدام' in data['message']
    assert 'token' not in data
    assert User.query.filter_by(email=email).first() is None


def test_register_provider_terms_gate_and_source(client, fake_storage):
    payload = {
        'email': _email('prov-no'), 'password': 'password123',
        'user_type': 'doctor', 'first_name': 'طبيب', 'last_name': 'اختبار',
        'phone': '01098765432', 'legal_name': 'طبيب اختبار',
        'address': 'شارع مثال', 'city': 'القاهرة',
        'specialization': 'باطنة',
    }
    # API مباشر بلا نسخة: 422 ولا حساب رغم اكتمال المستندات.
    res = client.post('/api/auth/register', headers=UA,
                      data={**payload, **_docs()},
                      content_type='multipart/form-data')
    assert res.status_code == 422, res.get_json()
    assert res.get_json()['code'] == 'TERMS_REQUIRED'
    assert User.query.filter_by(email=payload['email']).first() is None

    payload['email'] = _email('prov-ok')
    payload['terms_version'] = CURRENT_TERMS_VERSION
    res = client.post('/api/auth/register', headers=UA,
                      data={**payload, **_docs()},
                      content_type='multipart/form-data')
    assert res.status_code == 201, res.get_json()
    user = User.query.filter_by(email=payload['email']).one()
    rows = _acceptances(user.id)
    assert len(rows) == 1 and rows[0].source == 'provider'


# ── القدامى: جلسة مقيدة حتى الموافقة ─────────────────────────────────

def test_legacy_user_restricted_until_acceptance(client):
    user = _make_user()
    data = _login(client, user)
    assert data['user']['terms_required'] is True
    assert data['user']['terms']['version'] == CURRENT_TERMS_VERSION
    headers = _headers(data['token'])

    # مسموح: قراءة الحالة والملف، ومسارات الشروط.
    assert client.get('/api/auth/profile', headers=headers).status_code == 200
    status = client.get('/api/auth/terms/status', headers=headers)
    assert status.status_code == 200
    assert status.get_json()['terms_required'] is True

    # ممنوع: استخدام عادي (قراءة وكتابة) برسالة عربية 422.
    for method, path, kwargs in (
        ('get', '/api/auth/doctors', {}),
        ('put', '/api/auth/profile', {'json': {'phone': '01011112222'}}),
        ('post', '/api/auth/apply-role', {'json': {'role': 'doctor'}}),
    ):
        res = getattr(client, method)(path, headers=headers, **kwargs)
        assert res.status_code == 422, (path, res.get_json())
        assert res.get_json()['code'] == 'TERMS_REQUIRED'
        assert 'شروط الاستخدام' in res.get_json()['message']

    # نسخة خاطئة مرفوضة ولا تُسجل.
    res = client.post('/api/auth/terms/accept', headers=headers,
                      json={'terms_version': '2026-12-11'})
    assert res.status_code == 422
    assert _acceptances(user.id) == []

    # موافقة صحيحة تفتح الاستخدام، وتكرارها لا يكرر السجل.
    res = client.post('/api/auth/terms/accept', headers=headers, json={
        'terms_version': CURRENT_TERMS_VERSION, 'source': 'legacy_prompt'})
    assert res.status_code == 200, res.get_json()
    assert res.get_json()['terms_required'] is False
    assert res.get_json()['acceptance']['source'] == 'legacy_prompt'
    assert 'ip_address' not in res.get_json()['acceptance']
    res = client.post('/api/auth/terms/accept', headers=headers, json={
        'terms_version': CURRENT_TERMS_VERSION, 'source': 'legacy_prompt'})
    assert res.status_code == 200
    rows = _acceptances(user.id)
    assert len(rows) == 1
    assert rows[0].ip_address and rows[0].user_agent == 'Phase3Test/1.0'
    assert client.get('/api/auth/doctors', headers=headers).status_code == 200


def test_legacy_user_can_logout_before_acceptance(client):
    user = _make_user()
    data = _login(client, user)
    res = client.post('/api/auth/logout', headers=_headers(data['token']))
    assert res.status_code == 200


def test_legacy_professional_also_prompted_not_closed(client):
    user = _make_user(user_type='pharmacy')
    data = _login(client, user)
    assert data['user']['terms_required'] is True
    res = client.get('/api/auth/profile', headers=_headers(data['token']))
    assert res.status_code == 200


# ── جوجل/Supabase ────────────────────────────────────────────────────

def test_google_new_without_terms_422_no_account_then_accept(
        client, mock_supabase):
    email = _email('google-new')
    mock_supabase['result'] = (_supa(email), None)
    res = client.post('/api/auth/supabase', headers=UA,
                      json={'access_token': 'tok'})
    assert res.status_code == 422, res.get_json()
    assert res.get_json()['code'] == 'TERMS_REQUIRED'
    assert 'token' not in res.get_json()
    assert User.query.filter_by(email=email).first() is None

    res = client.post('/api/auth/supabase', headers=UA, json={
        'access_token': 'tok', 'terms_version': CURRENT_TERMS_VERSION})
    assert res.status_code == 201, res.get_json()
    assert res.get_json()['is_new'] is True
    assert res.get_json()['user']['terms_required'] is False
    user = User.query.filter_by(email=email).one()
    rows = _acceptances(user.id)
    assert len(rows) == 1 and rows[0].source == 'google'


def test_google_legacy_restricted_until_acceptance(client, mock_supabase):
    user = _make_user()
    mock_supabase['result'] = (_supa(user.email), None)
    res = client.post('/api/auth/supabase', headers=UA,
                      json={'access_token': 'tok'})
    assert res.status_code == 200, res.get_json()
    assert res.get_json()['user']['terms_required'] is True
    headers = _headers(res.get_json()['token'])
    blocked = client.get('/api/auth/doctors', headers=headers)
    assert blocked.status_code == 422
    accepted = client.post('/api/auth/terms/accept', headers=headers, json={
        'terms_version': CURRENT_TERMS_VERSION, 'source': 'google'})
    assert accepted.status_code == 200
    assert _acceptances(user.id)[0].source == 'google'
    assert client.get('/api/auth/doctors', headers=headers).status_code == 200


def test_google_privileged_guard_unchanged_even_with_terms(
        client, mock_supabase):
    user = _make_user(user_type='doctor')
    mock_supabase['result'] = (_supa(user.email), None)
    res = client.post('/api/auth/supabase', headers=UA, json={
        'access_token': 'tok', 'terms_version': CURRENT_TERMS_VERSION})
    assert res.status_code == 403
    assert 'كلمة المرور' in res.get_json()['message']
    assert 'token' not in res.get_json()


# ── apply-role ───────────────────────────────────────────────────────

def test_apply_role_requires_current_terms(client, fake_storage):
    # بلا موافقة سابقة: البوابة ترفض قبل أي طلب دور.
    legacy = _make_user()
    headers = _headers(_login(client, legacy)['token'])
    res = client.post('/api/auth/apply-role', headers=headers, data={
        'role': 'doctor', 'terms_version': CURRENT_TERMS_VERSION,
        **_docs()}, content_type='multipart/form-data')
    assert res.status_code == 422, res.get_json()
    assert ProfessionalRoleRequest.query.filter_by(
        user_id=legacy.id).first() is None

    # موافق حاليًا لكن نسخة مرسلة قديمة: 422 ولا طلب.
    accepted = _make_user(accept=True)
    headers = _headers(_login(client, accepted)['token'])
    res = client.post('/api/auth/apply-role', headers=headers, data={
        'role': 'doctor', 'terms_version': '2026-12-11', **_docs()},
        content_type='multipart/form-data')
    assert res.status_code == 422, res.get_json()
    assert ProfessionalRoleRequest.query.filter_by(
        user_id=accepted.id).first() is None

    # صحيح: نسخة حالية + مستندات.
    res = client.post('/api/auth/apply-role', headers=headers, data={
        'role': 'doctor', 'full_name': 'طبيب اختبار',
        'specialization': 'باطنة',
        'terms_version': CURRENT_TERMS_VERSION, **_docs()},
        content_type='multipart/form-data')
    assert res.status_code == 201, res.get_json()
    assert len(_acceptances(accepted.id)) == 1


# ── إدارة ودليل: لا قفل + تسجيل داخلي ────────────────────────────────

@pytest.mark.parametrize('user_type', ['admin', 'super_admin'])
def test_admin_never_locked_and_recorded_internally(client, user_type):
    user = _make_user(user_type=user_type)
    data = _login(client, user)
    assert data['user']['terms_required'] is False
    rows = _acceptances(user.id)
    assert len(rows) == 1
    assert rows[0].source == 'admin_directory_internal'
    res = client.get('/api/auth/profile', headers=_headers(data['token']))
    assert res.status_code == 200


def test_directory_account_never_locked_and_recorded_internally(client):
    email = f'dir-{uuid.uuid4().hex[:8]}@sahty.directory'
    user = _make_user(user_type='doctor', email=email)
    db.session.add(Doctor(
        user_id=user.id, first_name='دليل', last_name='اختبار',
        email=email, phone='', license_number=f'DIR-{user.id}',
        specialization='باطنة', is_verified=False, is_active=True))
    db.session.commit()
    # Phase 5: الدليل معفى من قفل الشروط ومسجل داخليًا، لكنه
    # ممنوع من الدخول أصلًا (عرض/تواصل فقط).
    from src.models.terms import terms_required_for
    assert terms_required_for(user) is False
    res = client.post('/api/auth/login', json={
        'email': user.email, 'password': 'password123'})
    assert res.status_code == 403
    assert res.get_json()['code'] == 'DIRECTORY_ACCOUNT'
    rows = _acceptances(user.id)
    assert len(rows) == 1
    assert rows[0].source == 'admin_directory_internal'


# ── رفع النسخة مستقبلًا يعيد الطلب ───────────────────────────────────

def test_version_bump_reprompts_and_keeps_history(client, monkeypatch):
    user = _make_user(accept=True)
    headers = _headers(_login(client, user)['token'])
    assert client.get('/api/auth/doctors', headers=headers).status_code == 200

    monkeypatch.setattr(
        terms_module, 'CURRENT_TERMS_VERSION', '2099-01-01')
    monkeypatch.setattr(
        auth_module, 'CURRENT_TERMS_VERSION', '2099-01-01')
    blocked = client.get('/api/auth/doctors', headers=headers)
    assert blocked.status_code == 422
    assert blocked.get_json()['terms_version'] == '2099-01-01'

    # النسخة القديمة لم تعد تكفي.
    res = client.post('/api/auth/terms/accept', headers=headers, json={
        'terms_version': CURRENT_TERMS_VERSION})
    assert res.status_code == 422

    res = client.post('/api/auth/terms/accept', headers=headers, json={
        'terms_version': '2099-01-01', 'source': 'legacy_prompt'})
    assert res.status_code == 200, res.get_json()
    versions = sorted(row.version for row in _acceptances(user.id))
    assert versions == [CURRENT_TERMS_VERSION, '2099-01-01']
    assert client.get('/api/auth/doctors', headers=headers).status_code == 200
