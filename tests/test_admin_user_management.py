"""إدارة مستخدمي المدير العام: إضافة بأي دور، حذف، تغيير كلمة سر."""
import uuid
from datetime import date

from werkzeug.security import generate_password_hash

from src.models.admin import Admin, AuditLog
from src.models.consultation import Consultation
from src.models.doctor import Doctor
from src.models.patient import Patient
from src.models.professional import NurseProfile, Role, UserRole
from src.models.provider import ProviderRegistration
from src.models.user import User, db

PASSWORD = 'AdminTest123'


def _suffix():
    return uuid.uuid4().hex[:10]


def _make_actor(super_admin=False):
    suffix = _suffix()
    user = User(
        username=f'actor-{suffix}',
        email=f'actor-{suffix}@example.org',
        password_hash=generate_password_hash(PASSWORD),
        user_type='admin',
        is_active=True,
    )
    db.session.add(user)
    db.session.flush()
    db.session.add(Admin(
        user_id=user.id,
        first_name='مدير',
        last_name='اختبار',
        phone=f"010{int(suffix, 16) % 100000000:08d}",
        email=user.email,
        admin_type='super_admin' if super_admin else 'system_admin',
        is_active=True,
        is_super_admin=super_admin,
        can_manage_users=True,
    ))
    db.session.commit()
    return user


def _login(client, email, password=PASSWORD):
    res = client.post('/api/auth/login', json={'email': email, 'password': password})
    assert res.status_code == 200, res.get_json()
    return {'Authorization': f"Bearer {res.get_json()['token']}"}, res.get_json()


def _headers(client, user):
    headers, _ = _login(client, user.email)
    return headers


def test_regular_admin_cannot_manage_users(client):
    regular = _make_actor(super_admin=False)
    target = _make_actor(super_admin=False)
    headers = _headers(client, regular)
    assert client.post('/api/admin/users', headers=headers, json={
        'name': 'مستخدم', 'email': f'x-{_suffix()}@example.org', 'role': 'patient',
    }).status_code == 403
    assert client.patch(f'/api/admin/users/{target.id}/password', headers=headers, json={
        'new_password': 'NewPassword123', 'confirm_password': 'NewPassword123',
    }).status_code == 403
    assert client.get(
        f'/api/admin/users/{target.id}/deletion-impact', headers=headers,
    ).status_code == 403
    assert client.delete(f'/api/admin/users/{target.id}', headers=headers, json={
        'confirmation': 'حذف', 'acknowledge_linked_data': True,
    }).status_code == 403


def test_super_admin_creates_doctor_with_generated_password(client):
    # نوع الحساب admin وسجل admins هو super_admin كما حساب المنصة القائم.
    actor = _make_actor(super_admin=True)
    headers = _headers(client, actor)
    suffix = _suffix()
    email = f'doctor-{suffix}@example.org'
    phone = f"011{int(suffix, 16) % 100000000:08d}"
    res = client.post('/api/admin/users', headers=headers, json={
        'name': 'طبيب اختبار', 'email': email, 'phone': phone, 'role': 'doctor',
    })
    assert res.status_code == 201, res.get_json()
    data = res.get_json()
    temporary = data['temporary_password']
    assert len(temporary) >= 16
    user = User.query.filter_by(email=email).first()
    assert user.user_type == 'doctor'
    assert user.must_change_password is True
    doctor = Doctor.query.filter_by(user_id=user.id).first()
    assert doctor.is_verified is True and doctor.is_active is True
    provider = ProviderRegistration.query.filter_by(user_id=user.id).first()
    assert provider.status == 'approved'
    role = Role.query.filter_by(name='doctor').first()
    assert UserRole.query.filter_by(
        user_id=user.id, role_id=role.id, status='ACTIVE').first()
    audit = AuditLog.query.filter_by(
        action='admin_user_created', resource_id=user.id).first()
    assert audit and temporary not in (audit.description or '')

    duplicate_email = client.post('/api/admin/users', headers=headers, json={
        'name': 'آخر', 'email': email, 'role': 'patient',
    })
    assert duplicate_email.status_code == 409
    duplicate_phone = client.post('/api/admin/users', headers=headers, json={
        'name': 'آخر', 'email': f'other-{suffix}@example.org',
        'phone': phone, 'role': 'patient',
    })
    assert duplicate_phone.status_code == 409

    user_headers, login_data = _login(client, email, temporary)
    assert login_data['user']['must_change_password'] is True
    blocked = client.get('/api/admin/users', headers=user_headers)
    assert blocked.status_code == 403
    assert blocked.get_json()['must_change_password'] is True
    assert client.get('/api/auth/profile', headers=user_headers).status_code == 200
    changed = client.post('/api/auth/change-password', headers=user_headers, json={
        'current_password': temporary,
        'new_password': 'ChangedPass123',
    })
    assert changed.status_code == 200, changed.get_json()
    db.session.expire_all()
    assert db.session.get(User, user.id).must_change_password is False
    # تغيير كلمة السر يبطل الجلسة الحالية أيضًا.
    assert client.get('/api/auth/profile', headers=user_headers).status_code == 401
    _login(client, email, 'ChangedPass123')


def test_super_admin_creates_provider_nurse_and_admin_roles(client):
    actor = _make_actor(super_admin=True)
    headers = _headers(client, actor)
    for role in ('pharmacy', 'lab', 'radiology_center', 'hospital',
                 'blood_bank', 'nurse', 'admin', 'super_admin', 'patient'):
        suffix = _suffix()
        email = f'{role}-{suffix}@example.org'
        res = client.post('/api/admin/users', headers=headers, json={
            'name': f'حساب {role}', 'email': email,
            'phone': f"012{int(suffix, 16) % 100000000:08d}", 'role': role,
            'password': 'Temporary123',
        })
        assert res.status_code == 201, (role, res.get_json())
        assert 'temporary_password' not in res.get_json()
        user = User.query.filter_by(email=email).first()
        assert user.user_type == role and user.must_change_password is True
        if role in ('pharmacy', 'lab', 'radiology_center', 'hospital', 'blood_bank', 'nurse'):
            provider = ProviderRegistration.query.filter_by(user_id=user.id).first()
            assert provider.provider_type == role and provider.status == 'approved'
        if role == 'nurse':
            assert NurseProfile.query.filter_by(user_id=user.id, is_active=True).first()
        if role in ('admin', 'super_admin'):
            admin = Admin.query.filter_by(user_id=user.id).first()
            assert admin.admin_type == role
            assert admin.is_super_admin is (role == 'super_admin')


def test_super_admin_resets_password_and_revokes_sessions(client):
    actor = _make_actor(super_admin=True)
    headers = _headers(client, actor)
    suffix = _suffix()
    email = f'reset-{suffix}@example.org'
    created = client.post('/api/admin/users', headers=headers, json={
        'name': 'مستخدم إعادة', 'email': email, 'role': 'patient',
        'password': 'Temporary123',
    })
    assert created.status_code == 201
    user_id = created.get_json()['user']['id']
    user_headers, _ = _login(client, email, 'Temporary123')

    weak = client.patch(f'/api/admin/users/{user_id}/password', headers=headers, json={
        'new_password': 'short1', 'confirm_password': 'short1',
    })
    assert weak.status_code == 400
    mismatch = client.patch(f'/api/admin/users/{user_id}/password', headers=headers, json={
        'new_password': 'NewPassword123', 'confirm_password': 'OtherPassword123',
    })
    assert mismatch.status_code == 400
    reset = client.patch(f'/api/admin/users/{user_id}/password', headers=headers, json={
        'new_password': 'NewPassword123', 'confirm_password': 'NewPassword123',
    })
    assert reset.status_code == 200, reset.get_json()
    assert reset.get_json()['revoked_sessions'] >= 1
    assert client.get('/api/auth/profile', headers=user_headers).status_code == 401
    _, login_data = _login(client, email, 'NewPassword123')
    assert login_data['user']['must_change_password'] is True
    audit = AuditLog.query.filter_by(
        action='admin_user_password_reset', resource_id=user_id).first()
    assert audit and 'NewPassword123' not in (audit.description or '')


def test_super_admin_delete_anonymizes_and_preserves_linked_records(client):
    actor = _make_actor(super_admin=True)
    headers = _headers(client, actor)
    suffix = _suffix()
    email = f'delete-{suffix}@example.org'
    created = client.post('/api/admin/users', headers=headers, json={
        'name': 'مستخدم حذف', 'email': email, 'phone': f"015{int(suffix, 16) % 100000000:08d}",
        'role': 'patient', 'password': 'Temporary123',
    })
    assert created.status_code == 201
    user_id = created.get_json()['user']['id']
    consultation = Consultation(
        patient_id=user_id,
        doctor_id=actor.id,
        meeting_room=f'room-{suffix}',
        meeting_url='https://example.org/room',
    )
    db.session.add(consultation)
    db.session.commit()

    impact = client.get(
        f'/api/admin/users/{user_id}/deletion-impact', headers=headers)
    assert impact.status_code == 200
    assert impact.get_json()['impact']['consultations'] == 1
    assert impact.get_json()['mode'] == 'anonymize'

    no_ack = client.delete(f'/api/admin/users/{user_id}', headers=headers, json={
        'confirmation': 'حذف',
    })
    assert no_ack.status_code == 400
    wrong = client.delete(f'/api/admin/users/{user_id}', headers=headers, json={
        'confirmation': 'غلط', 'acknowledge_linked_data': True,
    })
    assert wrong.status_code == 400
    self_delete = client.delete(f'/api/admin/users/{actor.id}', headers=headers, json={
        'confirmation': 'حذف', 'acknowledge_linked_data': True,
    })
    assert self_delete.status_code == 400

    deleted = client.delete(f'/api/admin/users/{user_id}', headers=headers, json={
        'confirmation': email, 'acknowledge_linked_data': True,
    })
    assert deleted.status_code == 200, deleted.get_json()
    db.session.expire_all()
    user = db.session.get(User, user_id)
    patient = Patient.query.filter_by(user_id=user_id).first()
    assert user.is_active is False
    assert user.email == f'deleted-{user_id}@deleted.sahty.invalid'
    assert patient.first_name == 'حساب' and patient.email == '' and patient.phone == ''
    assert db.session.get(Consultation, consultation.id) is not None
    login = client.post('/api/auth/login', json={
        'email': email, 'password': 'Temporary123',
    })
    assert login.status_code == 401
    assert AuditLog.query.filter_by(
        action='admin_user_deleted', resource_id=user_id).first()
