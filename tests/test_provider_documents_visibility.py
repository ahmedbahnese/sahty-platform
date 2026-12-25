"""بندا 1 و4: ظهور الممرض ببوابة الأطباء + مستندات اعتماد إلزامية."""
import io
import uuid

import pytest
from werkzeug.security import generate_password_hash

from src.models.doctor import Doctor
from src.models.terms import CURRENT_TERMS_VERSION
from src.models.patient import Patient
from src.models.professional import NurseProfile, ProfessionalRoleRequest
from src.models.provider import ProviderRegistration
from src.models.provider_document import ProviderDocument
from src.models.user import User, db

JPG = b'\xff\xd8\xff\xe0' + b'x' * 100
PNG = b'\x89PNG\r\n\x1a\n' + b'x' * 100
PDF = b'%PDF-1.4\n' + b'x' * 100


class FakeStorage:
    is_configured = True

    def upload_file(self, data, filename=None, content_type=None,
                    prefix='uploads'):
        return {'key': f'{prefix}/{uuid.uuid4().hex}.{filename.rsplit(".", 1)[-1]}',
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


def _email(prefix):
    return f'{prefix}-{uuid.uuid4().hex[:10]}@test.com'


def _docs(license_data=JPG, front=PNG, back=PDF):
    return {
        'doc_license': (io.BytesIO(license_data), 'license.jpg'),
        'doc_id_front': (io.BytesIO(front), 'front.png'),
        'doc_id_back': (io.BytesIO(back), 'back.pdf'),
    }


def _register_payload(user_type, email):
    return {
        'email': email, 'password': 'password123', 'user_type': user_type, 'terms_version': CURRENT_TERMS_VERSION,
        'first_name': 'مقدّم', 'last_name': 'اختبار', 'phone': '01098765432',
        'legal_name': 'جهة اختبار', 'license_number': f'LIC-{uuid.uuid4().hex[:6]}',
        'address': 'شارع مثال', 'city': 'القاهرة',
        'specialization': 'باطنة', 'qualification': 'بكالوريوس تمريض',
    }


def _make_user(user_type='patient', email=None):
    email = email or _email(user_type)
    user = User(username=email.split('@')[0], email=email,
                password_hash=generate_password_hash('password123'),
                user_type=user_type, is_active=True)
    db.session.add(user)
    db.session.flush()
    db.session.add(Patient(
        user_id=user.id, first_name='مريض', last_name='اختبار',
        email=email, phone='01098765432', gender='other',
        national_id=f'9{uuid.uuid4().int % 10**13:013d}'))
    db.session.commit()
    return user


def _token(client, user):
    res = client.post('/api/auth/login', json={
        'email': user.email, 'password': 'password123'})
    assert res.status_code == 200, res.get_json()
    return res.get_json()['token']


def _headers(token):
    return {'Authorization': f'Bearer {token}'}


def test_register_provider_without_or_partial_documents_400(client, fake_storage):
    for files in ({}, {'doc_license': (io.BytesIO(JPG), 'license.jpg')}):
        res = client.post(
            '/api/auth/register',
            data={**_register_payload('doctor', _email('doc')), **files},
            content_type='multipart/form-data')
        assert res.status_code == 400, res.get_json()
        assert 'مطلوب' in res.get_json()['message']


def test_register_provider_bad_type_and_oversize_400(client, fake_storage):
    res = client.post(
        '/api/auth/register',
        data={**_register_payload('nurse', _email('nurse')),
              **_docs(license_data=b'not-an-image')},
        content_type='multipart/form-data')
    assert res.status_code == 400
    big = b'\xff\xd8\xff' + b'x' * (5 * 1024 * 1024)
    res = client.post(
        '/api/auth/register',
        data={**_register_payload('nurse', _email('nurse')),
              **_docs(license_data=big)},
        content_type='multipart/form-data')
    assert res.status_code == 400
    assert '5 ميجابايت' in res.get_json()['message']


def test_three_documents_pending_private_and_access_rules(client, fake_storage):
    email = _email('doctor')
    res = client.post(
        '/api/auth/register',
        data={**_register_payload('doctor', email), **_docs()},
        content_type='multipart/form-data')
    assert res.status_code == 201, res.get_json()
    user = User.query.filter_by(email=email).one()
    reg = ProviderRegistration.query.filter_by(
        user_id=user.id, provider_type='doctor').one()
    assert reg.status == 'pending'
    docs = ProviderDocument.query.filter_by(provider_user_id=user.id).all()
    assert {d.doc_type for d in docs} == {'license', 'id_front', 'id_back'}
    assert all(d.status == 'pending' for d in docs)
    assert all(d.storage_key.startswith(
        f'provider-documents/{reg.id}/{d.doc_type}/') for d in docs)
    assert all(d.role_request_id for d in docs)

    patient = _make_user()
    denied = client.post(
        f'/api/provider-documents/{docs[0].id}/access',
        json={'action': 'preview'}, headers=_headers(_token(client, patient)))
    assert denied.status_code == 404

    owner = client.post(
        f'/api/provider-documents/{docs[0].id}/access',
        json={'action': 'preview'}, headers=_headers(_token(client, user)))
    assert owner.status_code == 200
    assert owner.get_json()['expires_in_seconds'] == 300

    admin = _make_user('admin')
    reviewer = client.post(
        f'/api/provider-documents/{docs[0].id}/access',
        json={'action': 'download'}, headers=_headers(_token(client, admin)))
    assert reviewer.status_code == 200


def test_needs_info_reupload_then_approval(client, fake_storage):
    email = _email('pharmacy')
    res = client.post(
        '/api/auth/register',
        data={**_register_payload('pharmacy', email), **_docs()},
        content_type='multipart/form-data')
    assert res.status_code == 201, res.get_json()
    user = User.query.filter_by(email=email).one()
    reg = ProviderRegistration.query.filter_by(user_id=user.id).one()
    admin_headers = _headers(_token(client, _make_user('admin')))

    no_reason = client.patch(
        f'/api/admin/providers/{reg.id}/review',
        json={'status': 'needs_info'}, headers=admin_headers)
    assert no_reason.status_code == 400

    needs = client.patch(
        f'/api/admin/providers/{reg.id}/review',
        json={'status': 'needs_info', 'review_note': 'صورة الترخيص غير واضحة'},
        headers=admin_headers)
    assert needs.status_code == 200, needs.get_json()
    assert needs.get_json()['needs_info'] is True
    assert needs.get_json()['status'] == 'more_information'
    assert {d.status for d in ProviderDocument.query.filter_by(
        provider_user_id=user.id).all()} == {'needs_reupload'}

    owner_headers = _headers(_token(client, user))
    mine = client.get('/api/provider-documents/mine?provider_type=pharmacy',
                      headers=owner_headers)
    assert mine.get_json()['needs_info'] is True
    assert mine.get_json()['review_note'] == 'صورة الترخيص غير واضحة'
    auto = client.get('/api/provider-documents/mine', headers=owner_headers)
    assert auto.get_json()['registrations'][0]['needs_info'] is True

    reupload = client.post(
        '/api/provider-documents',
        data={'provider_type': 'pharmacy', **_docs()},
        content_type='multipart/form-data', headers=owner_headers)
    assert reupload.status_code == 201, reupload.get_json()
    db.session.expire_all()
    assert db.session.get(ProviderRegistration, reg.id).status == 'pending'
    assert {d.status for d in ProviderDocument.query.filter_by(
        provider_user_id=user.id).all()} == {'pending'}

    approved = client.patch(
        f'/api/admin/providers/{reg.id}/review',
        json={'status': 'approved'}, headers=admin_headers)
    assert approved.status_code == 200, approved.get_json()
    assert approved.get_json()['documents_complete'] is True
    db.session.expire_all()
    reg = db.session.get(ProviderRegistration, reg.id)
    assert reg.status == 'approved'
    assert reg.details['published'] is True
    assert {d.status for d in ProviderDocument.query.filter_by(
        provider_user_id=user.id).all()} == {'approved'}


def test_no_receiving_before_approval_and_approved_nurse_searchable(
        client, fake_storage):
    # ممرض قيد الاعتماد: لا يظهر ولا يستقبل طلبًا موجّهًا.
    email = _email('nurse')
    res = client.post(
        '/api/auth/register',
        data={**_register_payload('nurse', email), **_docs()},
        content_type='multipart/form-data')
    assert res.status_code == 201, res.get_json()
    nurse_user = User.query.filter_by(email=email).one()
    reg = ProviderRegistration.query.filter_by(user_id=nurse_user.id).one()

    listed = client.get('/api/nursing/nurses').get_json()['nurses']
    assert nurse_user.id not in [n['user_id'] for n in listed]

    patient = _make_user()
    directed = client.post('/api/nursing/requests', json={
        'service_type': 'زيارة تمريض منزلية', 'address': 'عنوان مثال',
        'nurse_id': nurse_user.id,
    }, headers=_headers(_token(client, patient)))
    assert directed.status_code == 404

    from src.services.provider_approval import nurse_visibility
    vis = nurse_visibility(nurse_user.id)
    assert vis['visible'] is False and vis['reason_ar']

    admin_headers = _headers(_token(client, _make_user('admin')))
    # nurse ظاهر في أنواع اعتماد الأدمن
    admin_list = client.get(
        '/api/admin/providers?status=pending&provider_type=nurse',
        headers=admin_headers)
    assert reg.id in [r['id'] for r in admin_list.get_json()]

    approved = client.patch(
        f'/api/admin/providers/{reg.id}/review',
        json={'status': 'approved'}, headers=admin_headers)
    assert approved.status_code == 200, approved.get_json()
    db.session.expire_all()
    nurse = NurseProfile.query.filter_by(user_id=nurse_user.id).one()
    assert nurse.is_active is True
    assert nurse.credentials['published'] is True

    # published=False قديم لا يحجب معتمدًا (بوابة الأطباء حرفيًا)،
    # والـbackfill يعيد مزامنته.
    creds = dict(nurse.credentials)
    creds['published'] = False
    nurse.credentials = creds
    db.session.commit()
    listed = client.get('/api/nursing/nurses').get_json()['nurses']
    assert nurse_user.id in [n['user_id'] for n in listed]
    assert nurse_visibility(nurse_user.id)['visible'] is True
    from src.services.provider_approval import backfill_published
    backfill_published()
    db.session.expire_all()
    nurse = NurseProfile.query.filter_by(user_id=nurse_user.id).one()
    assert nurse.credentials['published'] is True


def test_legacy_approved_without_documents_works_with_admin_warning(client):
    nurse_user = _make_user()
    db.session.add(NurseProfile(
        user_id=nurse_user.id, full_name='ممرض قديم معتمد',
        qualification='بكالوريوس تمريض', license_number='LEGACY-1',
        credentials={}, is_active=True))
    reg = ProviderRegistration(
        user_id=nurse_user.id, provider_type='nurse',
        legal_name='ممرض قديم معتمد', license_number='LEGACY-1',
        phone='01098765432', address='عنوان', city='القاهرة',
        details={}, status='approved')
    db.session.add(reg)
    db.session.commit()

    listed = client.get('/api/nursing/nurses').get_json()['nurses']
    assert nurse_user.id in [n['user_id'] for n in listed]

    admin_headers = _headers(_token(client, _make_user('admin')))
    rows = client.get(
        '/api/admin/providers?status=approved&provider_type=nurse',
        headers=admin_headers).get_json()
    row = next(r for r in rows if r['id'] == reg.id)
    assert row['legacy_approved_without_documents'] is True
    assert row['admin_warning_ar']


def test_apply_role_nurse_documents_and_role_review_activates(
        client, fake_storage):
    patient = _make_user()
    headers = _headers(_token(client, patient))
    missing = client.post('/api/auth/apply-role', json={
        'role': 'nurse', 'full_name': 'ممرض', 'license_number': 'N-1',
        'qualification': 'بكالوريوس'}, headers=headers)
    assert missing.status_code == 400

    res = client.post(
        '/api/auth/apply-role',
        data={'role': 'nurse', 'full_name': 'ممرض جديد',
              'license_number': 'N-1', 'qualification': 'بكالوريوس',
              **_docs()},
        content_type='multipart/form-data', headers=headers)
    assert res.status_code == 201, res.get_json()
    request_row = ProfessionalRoleRequest.query.filter_by(
        user_id=patient.id, requested_role='nurse').one()
    assert request_row.status == 'PENDING_APPROVAL'
    # سجل تمريض غير نشط قائم قبل الاعتماد (مسار لوحة التمريض)
    db.session.add(NurseProfile(
        user_id=patient.id, full_name='ممرض جديد',
        qualification='بكالوريوس', license_number='N-1',
        credentials={'published': False}, is_active=False))
    db.session.commit()

    admin_headers = _headers(_token(client, _make_user('admin')))
    reviewed = client.patch(
        f'/api/admin/role-requests/{request_row.id}/review',
        json={'status': 'APPROVED'}, headers=admin_headers)
    assert reviewed.status_code == 200, reviewed.get_json()
    db.session.expire_all()
    nurse = NurseProfile.query.filter_by(user_id=patient.id).one()
    assert nurse.is_active is True
    assert nurse.credentials['published'] is True
    listed = client.get('/api/nursing/nurses').get_json()['nurses']
    assert patient.id in [n['user_id'] for n in listed]


def test_pending_doctor_and_pharmacy_cannot_receive(client, fake_storage):
    patient = _make_user()
    patient_headers = _headers(_token(client, patient))

    doctor_user = _make_user()
    doctor = Doctor(
        user_id=doctor_user.id, first_name='طبيب', last_name='قيد الاعتماد',
        email=doctor_user.email, phone='01098765432',
        license_number='DOC-PENDING', specialization='باطنة',
        is_verified=False, is_active=False)
    db.session.add(doctor)
    pharmacy_reg = ProviderRegistration(
        user_id=_make_user().id, provider_type='pharmacy',
        legal_name='صيدلية قيد الاعتماد', license_number='PH-PENDING',
        phone='01098765432', address='عنوان', city='القاهرة',
        details={'documents_required': True}, status='pending')
    db.session.add(pharmacy_reg)
    db.session.commit()

    booking = client.post('/api/appointments', json={
        'doctor_id': doctor.id,
        'appointment_date': '2030-01-01T10:00:00',
        'appointment_type': 'in_person',
    }, headers=patient_headers)
    assert booking.status_code in (400, 404)

    order = client.post('/api/pharmacy-orders', json={
        'order_type': 'manual',
        'medications_json': '[{"name": "دواء مثال"}]',
        'preferred_pharmacy_id': pharmacy_reg.id,
    }, headers=patient_headers)
    # Phase 2: جهة قيد الاعتماد لا تستقبل — رفض موحّد 409
    assert order.status_code == 409
    assert order.get_json()['code'] == 'ORDER_NO_PROVIDER'


def test_home_care_nurse_apply_without_manual_license_number(
        client, fake_storage):
    # نموذج الزيارات المنزلية: الاسم + المؤهل + المستندات فقط.
    patient = _make_user()
    headers = _headers(_token(client, patient))
    missing_docs = client.post(
        '/api/nursing/role-request',
        data={'full_name': 'ممرض الزيارات', 'qualification': 'بكالوريوس تمريض'},
        content_type='multipart/form-data', headers=headers)
    assert missing_docs.status_code == 400
    assert ProfessionalRoleRequest.query.filter_by(
        user_id=patient.id).count() == 0

    res = client.post(
        '/api/nursing/role-request',
        data={'full_name': 'ممرض الزيارات',
              'qualification': 'بكالوريوس تمريض', **_docs()},
        content_type='multipart/form-data', headers=headers)
    assert res.status_code == 201, res.get_json()
    request_row = ProfessionalRoleRequest.query.filter_by(
        user_id=patient.id, requested_role='nurse').one()
    assert request_row.status == 'PENDING_APPROVAL'
    assert not request_row.credentials.get('license_number')
    reg = ProviderRegistration.query.filter_by(
        user_id=patient.id, provider_type='nurse').one()
    assert reg.status == 'pending'
    docs = ProviderDocument.query.filter_by(
        provider_user_id=patient.id).all()
    assert {d.doc_type for d in docs} == {'license', 'id_front', 'id_back'}
    assert all(d.storage_key.startswith(
        f'provider-documents/{reg.id}/') for d in docs)
    nurse = NurseProfile.query.filter_by(user_id=patient.id).one()
    assert nurse.is_active is False


@pytest.mark.parametrize('user_type', ['doctor', 'nurse'])
def test_register_doctor_nurse_without_manual_license_number(
        client, fake_storage, user_type):
    # صحيح: بلا رقم يدوي + مستندات إلزامية = طلب قيد المراجعة.
    payload = _register_payload(user_type, _email(user_type))
    payload.pop('license_number')
    res = client.post('/api/auth/register', data={**payload, **_docs()},
                      content_type='multipart/form-data')
    assert res.status_code == 201, res.get_json()
    user = User.query.filter_by(email=payload['email']).one()
    request_row = ProfessionalRoleRequest.query.filter_by(
        user_id=user.id, requested_role=user_type).one()
    assert 'license_number' not in (request_row.credentials or {})
    reg = ProviderRegistration.query.filter_by(
        user_id=user.id, provider_type=user_type).one()
    assert reg.to_dict()['license_number'] == ''
    assert {d.doc_type for d in ProviderDocument.query.filter_by(
        provider_user_id=user.id)} == {'license', 'id_front', 'id_back'}


@pytest.mark.parametrize('user_type', ['doctor', 'nurse'])
def test_direct_api_manual_license_number_is_ignored(
        client, fake_storage, user_type):
    # مباشر للـAPI برقم يدوي: لا يُحفظ ولا يظهر (المستند فقط).
    payload = _register_payload(user_type, _email(user_type))
    payload['license_number'] = 'MANUAL-SHOULD-NOT-STORE'
    res = client.post('/api/auth/register', data={**payload, **_docs()},
                      content_type='multipart/form-data')
    assert res.status_code == 201, res.get_json()
    user = User.query.filter_by(email=payload['email']).one()
    request_row = ProfessionalRoleRequest.query.filter_by(
        user_id=user.id, requested_role=user_type).one()
    assert 'MANUAL-SHOULD-NOT-STORE' not in str(request_row.credentials)
    reg = ProviderRegistration.query.filter_by(
        user_id=user.id, provider_type=user_type).one()
    assert reg.license_number != 'MANUAL-SHOULD-NOT-STORE'
    assert reg.to_dict()['license_number'] == ''


def test_facility_still_requires_written_license_number(
        client, fake_storage):
    # مرفوض: المرافق تبقى برقم ترخيص مكتوب إلزامي.
    payload = _register_payload('pharmacy', _email('pharmacy'))
    payload.pop('license_number')
    res = client.post('/api/auth/register', data={**payload, **_docs()},
                      content_type='multipart/form-data')
    assert res.status_code == 400
    assert User.query.filter_by(email=payload['email']).first() is None
