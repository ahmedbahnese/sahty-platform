"""تدقيق شامل 2026-12-21 — دفعة السلامة الثانية.

يثبت: حذف الحساب يلغي QR واشتراكات Push ويخفي الهوية المهنية
من النشر والطلبات مع بقاء سجلات الطرف الآخر بلا هوية، وsitemap
يكمل الأقسام العامة، وrobots يحجب المسارات المحمية بحد مسار،
وترويسات الأمان وعنوان/canonical الرئيسية موجودة.
"""
import json
import os
import uuid
from datetime import date

from werkzeug.security import generate_password_hash

from src.models.doctor import Doctor
from src.models.patient import Patient
from src.models.professional import NurseProfile
from src.models.provider import ProviderRegistration
from src.models.provider_foundation import (
    ProviderProfile, ProviderService, ensure_provider_foundation_tables)
from src.models.push_subscription import PushSubscription
from src.models.user import User, db
from src.routes.auth import _issue_session
from src.services.emergency_share import current_token, get_or_create_share

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _user(user_type='patient', password=None):
    user = User(
        email=f'audit2-{uuid.uuid4().hex}@test.com',
        password_hash=generate_password_hash(password or 'Secure123!'),
        user_type=user_type, is_active=True)
    db.session.add(user)
    db.session.flush()
    token, _ = _issue_session(user)
    db.session.commit()
    return user, {'Authorization': f'Bearer {token}'}


def _patient(user):
    patient = Patient(
        user_id=user.id, first_name='مريض', last_name='تدقيق',
        date_of_birth=date(1990, 1, 1), gender='male',
        national_id=f'7{uuid.uuid4().int % 10**13:013d}',
        phone='01044443333', email=user.email,
        emergency_contact_name='قريب', emergency_contact_phone='01044443334')
    db.session.add(patient)
    db.session.commit()
    return patient


def test_self_delete_revokes_qr_push_and_professional_identity(client):
    user, headers = _user('doctor')
    patient = _patient(user)
    doctor = Doctor(
        user_id=user.id, first_name='طبيب', last_name='معلن',
        phone='01044443333', email=user.email,
        license_number=f'LIC-{uuid.uuid4().hex[:8]}',
        specialization='باطنة', clinic_name='عيادة معلنة',
        clinic_address='شارع معلن', consultation_fee=300,
        is_verified=True, is_active=True)
    db.session.add(doctor)
    db.session.add(NurseProfile(
        user_id=user.id, full_name='ممرض معلن', qualification='تمريض',
        license_number='NURSE-1', credentials={'phone': '01044443333'},
        is_active=True))
    db.session.add(ProviderRegistration(
        user_id=user.id, provider_type='pharmacy',
        legal_name='صيدلية معلنة', license_number='PH-1',
        phone='01044443333', address='شارع معلن', city='القاهرة',
        details={'published': True}, status='approved'))
    db.session.add(PushSubscription(
        user_id=user.id, endpoint=f'https://push.example/{uuid.uuid4().hex}',
        p256dh='key', auth='auth'))
    ensure_provider_foundation_tables()
    db.session.add(ProviderProfile(
        user_id=user.id, role='doctor', display_name='طبيب معلن',
        address='شارع معلن', phones=['01044443333']))
    db.session.add(ProviderService(
        user_id=user.id, role='doctor', name='كشف', price=300,
        is_active=True))
    db.session.commit()

    share = get_or_create_share(patient.id)
    old_token = current_token(share)
    assert old_token
    assert client.get(
        f'/api/medical-record/public/{old_token}').status_code == 200

    res = client.delete('/api/auth/account', headers=headers,
                        json={'password': 'Secure123!'})
    assert res.status_code == 200, res.get_json()
    assert 'طرف آخر' in res.get_json()['message']

    # QR المطبوع بطل فورًا وPush اتمسحت
    assert client.get(
        f'/api/medical-record/public/{old_token}').status_code == 404
    assert PushSubscription.query.filter_by(user_id=user.id).count() == 0

    db.session.expire_all()
    doctor = Doctor.query.filter_by(user_id=user.id).first()
    assert (doctor.first_name, doctor.last_name) == ('حساب', 'محذوف')
    assert doctor.is_active is False and doctor.is_verified is False
    assert doctor.clinic_name is None and doctor.consultation_fee is None
    assert 'LIC-' not in doctor.license_number
    nurse = NurseProfile.query.filter_by(user_id=user.id).first()
    assert nurse.full_name == 'حساب محذوف' and nurse.is_active is False
    assert nurse.credentials == {}
    provider = ProviderRegistration.query.filter_by(
        user_id=user.id).first()
    assert provider.legal_name == 'حساب محذوف'
    assert provider.status == 'rejected' and provider.details == {}
    profile = ProviderProfile.query.filter_by(user_id=user.id).first()
    assert profile.display_name == 'حساب محذوف' and profile.phones == []
    service = ProviderService.query.filter_by(user_id=user.id).first()
    assert service.is_active is False
    # سجل المريض نفسه باقٍ بلا هوية (لا حذف لسجلات الطرف الآخر)
    patient = Patient.query.filter_by(user_id=user.id).first()
    assert patient is not None
    assert patient.first_name == 'حساب' and patient.phone == ''
    assert patient.emergency_contact_phone == ''
    # لا ظهور عام بعد الحذف
    assert client.get(f'/api/doctors/{doctor.id}').status_code == 404
    assert client.get(
        f'/api/provider/public/doctor/{user.id}').status_code == 404


def test_sitemap_includes_public_sections(client):
    sitemap = client.get('/sitemap.xml').get_data(as_text=True)
    for path in ('/pharmacies', '/labs-directory', '/radiology-centers',
                 '/fitness-nutrition', '/maternity-child'):
        assert f'https://sahty-platform.vercel.app{path}<' in sitemap, path


def test_robots_and_security_headers_and_home_meta():
    robots = open(os.path.join(ROOT, 'public/robots.txt'),
                  encoding='utf-8').read()
    assert 'Disallow: /nursing$' in robots
    assert 'Disallow: /provider$' in robots
    assert 'Disallow: /radiology$' in robots
    assert '/radiology-orders' not in robots
    assert 'Disallow: /providers' not in robots
    assert 'Disallow: /radiology-centers' not in robots

    vercel = json.load(open(os.path.join(ROOT, 'vercel.json'),
                            encoding='utf-8'))
    security = next(h for h in vercel['headers']
                    if h['source'] == '/(.*)')
    headers = {h['key']: h['value'] for h in security['headers']}
    csp = headers['Content-Security-Policy']
    assert "frame-ancestors 'self'" in csp
    assert 'https://*.supabase.co' in csp
    assert 'https://www.openstreetmap.org' in csp
    assert 'fonts.googleapis.com' not in csp  # خط Cairo محلي
    assert headers['X-Content-Type-Options'] == 'nosniff'
    assert headers['X-Frame-Options'] == 'SAMEORIGIN'
    assert 'microphone=(self)' in headers['Permissions-Policy']
    assert 'geolocation=(self)' in headers['Permissions-Policy']

    index = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
    assert '<link rel="canonical" href="https://sahty-platform.vercel.app/" />' in index
    assert '<title>صحتي - منصة طبية شاملة للرعاية الصحية</title>' in index
