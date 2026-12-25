"""Phase 4: حذف الأرقام اليدوية طبيب/ممرض + أرقام موثقة للمراجع.

ثلاثي: صحيح / مرفوض / API مباشر.
"""
import io
import uuid

import pytest
from werkzeug.security import generate_password_hash

from src.models.doctor import Doctor
from src.models.patient import Patient
from src.models.professional import NurseProfile
from src.models.provider import ProviderRegistration
from src.models.provider_foundation import ProviderAuditLog
from src.models.terms import CURRENT_TERMS_VERSION
from src.models.user import User, db
from src.services.doctor_visibility import public_doctors_query

JPG = b'\xff\xd8\xff\xe0' + b'x' * 100
PNG = b'\x89PNG\r\n\x1a\n' + b'x' * 100
PDF = b'%PDF-1.4\n' + b'x' * 100


class FakeStorage:
    is_configured = True

    def upload_file(self, data, filename=None, content_type=None,
                    prefix='uploads'):
        return {'key': f'{prefix}/{uuid.uuid4().hex}.bin',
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


def _user(user_type='patient'):
    email = f'p4-{uuid.uuid4().hex[:10]}@test.com'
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


def _headers(client, user):
    res = client.post('/api/auth/login', json={
        'email': user.email, 'password': 'password123'})
    assert res.status_code == 200, res.get_json()
    return {'Authorization': f"Bearer {res.get_json()['token']}"}


def _docs():
    return {
        'doc_license': (io.BytesIO(JPG), 'license.jpg'),
        'doc_id_front': (io.BytesIO(PNG), 'front.png'),
        'doc_id_back': (io.BytesIO(PDF), 'back.pdf'),
    }


def test_doctor_register_no_manual_number_no_fake(client, fake_storage):
    """صحيح+API مباشر: تسجيل طبيب بالمستندات فقط، ورقم مزروع يُتجاهل."""
    email = f'p4doc-{uuid.uuid4().hex[:8]}@test.com'
    res = client.post('/api/auth/register', data={
        'email': email, 'password': 'password123', 'user_type': 'doctor',
        'terms_version': CURRENT_TERMS_VERSION,
        'first_name': 'طبيب', 'last_name': 'اختبار',
        'phone': '01098765432', 'legal_name': 'عيادة اختبار',
        'license_number': 'PLANTED-123', 'syndicate_number': 'SYN-9',
        'address': 'شارع', 'city': 'القاهرة', 'specialization': 'باطنة',
        **_docs()}, content_type='multipart/form-data')
    assert res.status_code in (200, 201), res.get_json()
    doctor = Doctor.query.join(User).filter(User.email == email).first()
    reg = ProviderRegistration.query.filter_by(
        user_id=doctor.user_id, provider_type='doctor').first()
    assert doctor.license_number is None
    assert reg.license_number is None
    assert reg.verified_license_number is None
    assert 'PLANTED' not in str(reg.to_dict())


def test_nurse_and_doctor_null_license_rows_and_visibility(client):
    """صحيح: صفوف برقم NULL تعمل، والطبيب المعتمد بلا رقم يظهر."""
    owner = _user('doctor')
    doctor = Doctor(user_id=owner.id, first_name='طبيب', last_name='بلا رقم',
                    email=owner.email, phone='01011112222',
                    license_number=None, specialization='باطنة',
                    is_verified=True, is_active=True)
    db.session.add(doctor)
    nurse_owner = _user('nurse')
    db.session.add(NurseProfile(
        user_id=nurse_owner.id, full_name='ممرضة بلا رقم',
        qualification='بكالوريوس', license_number=None,
        credentials={'published': True}, is_active=True))
    db.session.add(ProviderRegistration(
        user_id=owner.id, provider_type='doctor', legal_name='عيادة',
        license_number=None, phone='01011112222', address='شارع',
        city='القاهرة', status='approved',
        details={'published': True}))
    db.session.commit()
    assert doctor.id in [d.id for d in public_doctors_query().all()]


def test_facility_still_requires_written_license(client, fake_storage):
    """مرفوض: منشأة بلا رقم ترخيص مكتوب تُرفض ولا حساب يُنشأ."""
    email = f'p4ph-{uuid.uuid4().hex[:8]}@test.com'
    res = client.post('/api/auth/register', data={
        'email': email, 'password': 'password123', 'user_type': 'pharmacy',
        'terms_version': CURRENT_TERMS_VERSION,
        'first_name': 'صيدلي', 'last_name': 'اختبار',
        'phone': '01098765432', 'legal_name': 'صيدلية اختبار',
        'address': 'شارع', 'city': 'القاهرة', **_docs()},
        content_type='multipart/form-data')
    assert res.status_code == 400, res.get_json()
    assert User.query.filter_by(email=email).first() is None


def test_reviewer_writes_verified_numbers_admin_only(client):
    """صحيح: المراجع يكتب أرقامًا موثقة، مدققة، ولا تظهر للعامة.
    API مباشر: غير الأدمن 403 ولا كتابة."""
    applicant = _user('doctor')
    reg = ProviderRegistration(
        user_id=applicant.id, provider_type='doctor', legal_name='عيادة',
        license_number=None, phone='01011112222', address='شارع',
        city='القاهرة', status='pending', details={'published': False})
    db.session.add(reg)
    db.session.commit()

    # غير أدمن مباشرة
    res = client.patch(f'/api/admin/providers/{reg.id}/review',
                       headers=_headers(client, applicant),
                       json={'status': 'approved',
                             'verified_license_number': 'SELF-1'})
    assert res.status_code == 403
    db.session.expire_all()
    assert db.session.get(
        ProviderRegistration, reg.id).verified_license_number is None

    admin = _user('admin')
    res = client.patch(f'/api/admin/providers/{reg.id}/review',
                       headers=_headers(client, admin),
                       json={'status': 'approved',
                             'verified_license_number': 'VER-100',
                             'verified_syndicate_number': 'SYN-200',
                             'verified_national_id': '29001011234567'})
    assert res.status_code == 200, res.get_json()
    body = res.get_json()
    assert body['verified_license_number'] == 'VER-100'
    db.session.expire_all()
    reg = db.session.get(ProviderRegistration, reg.id)
    assert reg.verified_syndicate_number == 'SYN-200'
    assert reg.verified_numbers_by == admin.id
    assert reg.verified_numbers_at is not None
    # لا تظهر في القاموس العام
    assert 'VER-100' not in str(reg.to_dict())
    assert '29001011234567' not in str(reg.to_dict())
    audit = ProviderAuditLog.query.filter_by(
        action='verified_numbers_written').all()
    assert audit and 'VER-100' not in str(audit[-1].detail)
