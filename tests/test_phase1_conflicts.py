"""Phase1 جدول التعارضات: اختبار ثلاثي لكل بند.

صحيح (مسار مقبول) / مرفوض (رسالة عربية) / API مباشر (تجاوز الواجهة).
"""
import uuid

from werkzeug.security import generate_password_hash

from src.models.egypt_healthcare import HealthcareDirectoryRecord
from src.models.lab_radiology import LabRequest, RadiologyRequest
from src.models.patient import Patient
from src.models.provider import ProviderRegistration
from src.models.user import User, db
from src.services.provider_approval import provider_visibility
from src.services.provider_documents import documents_summary


def _user(user_type='patient'):
    email = f'p1-{uuid.uuid4().hex[:10]}@test.com'
    user = User(username=email.split('@')[0], email=email,
                password_hash=generate_password_hash('password123'),
                user_type=user_type, is_active=True)
    db.session.add(user)
    db.session.flush()
    if user_type == 'patient':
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


def _reg(provider_type, status='approved', name=None, details=None):
    owner = _user(provider_type)
    reg = ProviderRegistration(
        user_id=owner.id, provider_type=provider_type,
        legal_name=name or f'جهة {uuid.uuid4().hex[:6]}',
        license_number=f'LIC-{uuid.uuid4().hex[:6]}',
        phone='01098765432', address='شارع مثال', city='القاهرة',
        status=status, details=details or {'published': status == 'approved'})
    db.session.add(reg)
    db.session.commit()
    return reg


# ── بند1: مسار المعمل/الأشعة القديم ──────────────────────────────

def test_lab_approved_provider_ok_directory_name_rejected(client):
    patient = _user()
    headers = _headers(client, patient)
    approved = _reg('lab')
    before = LabRequest.query.count()
    # صحيح: جهة معتمدة بالمعرف
    res = client.post('/api/lab-requests', headers=headers, json={
        'test_name': 'صورة دم', 'provider_registration_id': approved.id})
    assert res.status_code == 201, res.get_json()
    assert res.get_json()['provider_registration_id'] == approved.id
    # مرفوض/API مباشر: اسم دليل فقط بلا حساب معتمد
    directory_name = f'معمل دليل بلا حساب {uuid.uuid4().hex[:8]}'
    db.session.add(HealthcareDirectoryRecord(
        name_ar=directory_name, name_en='Directory Lab',
        facility_type='Laboratory', governorate='القاهرة', city='القاهرة'))
    db.session.commit()
    res = client.post('/api/lab-requests', headers=headers, json={
        'test_name': 'صورة دم', 'lab_center_name': directory_name})
    assert res.status_code == 409, res.get_json()
    assert res.get_json()['code'] == 'ORDER_NO_PROVIDER'
    assert 'الدليل الطبي للتواصل فقط' in res.get_json()['message']
    # API مباشر: معرف قيد اعتماد ومعرف نوع آخر
    pending = _reg('lab', status='pending')
    pharmacy = _reg('pharmacy')
    for reg_id in (pending.id, pharmacy.id):
        res = client.post('/api/lab-requests', headers=headers, json={
            'test_name': 'صورة دم', 'provider_registration_id': reg_id})
        assert res.status_code == 409, res.get_json()
    assert LabRequest.query.count() == before + 1


def test_radiology_approved_ok_directory_name_rejected(client):
    patient = _user()
    headers = _headers(client, patient)
    approved = _reg('radiology_center')
    before = RadiologyRequest.query.count()
    res = client.post('/api/radiology-requests', headers=headers, json={
        'scan_type': 'xray', 'body_part': 'الصدر',
        'provider_registration_id': approved.id})
    assert res.status_code == 201, res.get_json()
    directory_name = f'مركز أشعة دليل بلا حساب {uuid.uuid4().hex[:8]}'
    db.session.add(HealthcareDirectoryRecord(
        name_ar=directory_name, name_en='Directory Radiology',
        facility_type='Radiology Center', governorate='القاهرة',
        city='القاهرة'))
    db.session.commit()
    res = client.post('/api/radiology-requests', headers=headers, json={
        'scan_type': 'xray', 'body_part': 'الصدر',
        'radiology_center_name': directory_name})
    assert res.status_code == 409, res.get_json()
    assert 'الدليل الطبي للتواصل فقط' in res.get_json()['message']
    pending = _reg('radiology_center', status='more_information')
    res = client.post('/api/radiology-requests', headers=headers, json={
        'scan_type': 'xray', 'body_part': 'الصدر',
        'provider_registration_id': pending.id})
    assert res.status_code == 409
    assert RadiologyRequest.query.count() == before + 1


def test_old_directory_order_stays_readable(client):
    """بيانات قديمة: طلب دليل قديم يبقى مقروءًا، لا حذف ولا إسناد."""
    patient = _user()
    headers = _headers(client, patient)
    profile = Patient.query.filter_by(user_id=patient.id).first()
    old = LabRequest(patient_id=profile.id,
                     requesting_user_id=patient.id,
                     test_name='تحليل قديم',
                     lab_center_name='جهة دليل قديمة',
                     provider_registration_id=None, status='requested')
    db.session.add(old)
    db.session.commit()
    res = client.get(f'/api/lab-requests/{old.id}', headers=headers)
    assert res.status_code == 200, res.get_json()
    assert res.get_json()['provider_registration_id'] is None


# ── بند3: ظهور كل الأنواع بسبب واحد ─────────────────────────────

def test_visibility_badge_all_facility_types(client):
    for provider_type in ('pharmacy', 'lab', 'radiology_center',
                          'hospital', 'blood_bank'):
        approved = _reg(provider_type)
        vis = provider_visibility(approved.user_id, provider_type)
        assert vis['visible'] is True, (provider_type, vis)
        assert vis['reason_ar']
        pending = _reg(provider_type, status='pending')
        vis = provider_visibility(pending.user_id, provider_type)
        assert vis['visible'] is False
        assert 'قيد مراجعة' in vis['reason_ar']
        stopped = _reg(provider_type, details={
            'published': True, 'accepting_orders': False})
        vis = provider_visibility(stopped.user_id, provider_type)
        assert vis['visible'] is False
        assert 'موقوف استقبال' in vis['reason_ar']


def test_provider_profile_visibility_not_none(client):
    reg = _reg('pharmacy')
    owner = db.session.get(User, reg.user_id)
    headers = _headers(client, owner)
    res = client.get('/api/provider/profile?role=pharmacy',
                     headers=headers)
    assert res.status_code == 200, res.get_json()
    vis = (res.get_json().get('profile') or {}).get('visibility')
    assert vis and vis['visible'] is True and vis['reason_ar']


# ── بند9: أرقام الاعتماد = القائمة = DB ─────────────────────────

def test_admin_stats_pending_approvals_matches_db(client):
    admin = _user('super_admin')
    headers = _headers(client, admin)
    _reg('lab', status='pending')
    _reg('lab', status='more_information')
    _reg('pharmacy', status='approved')
    expected_pending = ProviderRegistration.query.filter(
        ProviderRegistration.status.in_(
            ('pending', 'more_information'))).count()
    expected_approved = ProviderRegistration.query.filter_by(
        status='approved').count()
    res = client.get('/api/admin/stats', headers=headers)
    assert res.status_code == 200, res.get_json()
    data = res.get_json()
    assert data['pending_approvals'] == expected_pending
    assert data['approved_providers'] == expected_approved
    assert data['providers']['lab']['more_information'] >= 1


# ── إخفاء إعادة الرفع بلا مستند ─────────────────────────────────

def test_reupload_required_only_with_actionable_document(client):
    # معتمد قديم بلا مستندات: لا إعادة رفع
    legacy = _reg('lab', details={'published': True})
    summary = documents_summary(legacy.user_id, 'lab', legacy)
    assert summary['reupload_required'] is False
    # مطلوب مستندات وناقصة: إعادة رفع ظاهرة
    pending = _reg('lab', status='more_information',
                   details={'documents_required': True})
    summary = documents_summary(pending.user_id, 'lab', pending)
    assert summary['reupload_required'] is True
