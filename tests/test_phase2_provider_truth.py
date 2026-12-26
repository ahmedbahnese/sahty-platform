"""Phase 2: مصدر حقيقة حالة المقدّم + بوابة كتابة + تدقيق دائم.

اختبار ثلاثي لكل بند: صحيح (مسار مقبول) / مرفوض (رسالة عربية) /
API مباشر يتجاوز الواجهة فيرفضه الخادم.
"""
import io
import json
import uuid
from datetime import datetime, timedelta

import pytest
from werkzeug.security import generate_password_hash

from src.models.admin import AuditLog, purge_expired_admin_audit_logs
from src.models.doctor import Doctor
from src.models.patient import Patient
from src.models.professional import NurseProfile
from src.models.provider import ProviderRegistration
from src.models.provider_document import ProviderDocument
from src.models.provider_foundation import HospitalProviderDepartment, ProviderAuditLog
from src.models.user import User, db
from src.services.provider_approval import (
    ProviderStatusError, provider_status_effective, set_accepting_orders)

JPG = b'\xff\xd8\xff\xe0' + b'x' * 100
PNG = b'\x89PNG\r\n\x1a\n' + b'x' * 100
PDF = b'%PDF-1.4\n' + b'x' * 100
FACILITIES = ('pharmacy', 'lab', 'radiology_center', 'hospital',
              'blood_bank')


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
    email = f'p2-{uuid.uuid4().hex[:10]}@test.com'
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


def _reg(provider_type, status='approved', details=None, name=None):
    owner = _user(provider_type)
    reg = ProviderRegistration(
        user_id=owner.id, provider_type=provider_type,
        legal_name=name or f'جهة {uuid.uuid4().hex[:6]}',
        license_number=f'LIC-{uuid.uuid4().hex[:6]}',
        phone='01098765432', address='شارع مثال', city='القاهرة',
        status=status,
        details=details if details is not None
        else {'published': status == 'approved'})
    db.session.add(reg)
    db.session.commit()
    return reg


def _doctor(status='approved', details=None, verified=True, active=True,
            license_number=None, email=None):
    owner = _user('doctor')
    doc = Doctor(
        user_id=owner.id, first_name='طبيب', last_name='اختبار',
        email=email or owner.email, phone='01098765432',
        license_number=license_number or f'LIC-{uuid.uuid4().hex[:8]}',
        specialization='باطنة', is_verified=verified, is_active=active)
    db.session.add(doc)
    reg = None
    if status is not None:
        reg = ProviderRegistration(
            user_id=owner.id, provider_type='doctor',
            legal_name='طبيب اختبار', license_number=doc.license_number,
            phone='01098765432', address='شارع مثال', city='القاهرة',
            status=status,
            details=details if details is not None
            else {'published': status == 'approved'})
        db.session.add(reg)
    db.session.commit()
    return owner, doc, reg


def _nurse(status='approved', details=None, active=True, creds=None):
    owner = _user('nurse')
    nurse = NurseProfile(
        user_id=owner.id, full_name='ممرض اختبار',
        qualification='بكالوريوس تمريض',
        license_number=f'LIC-{uuid.uuid4().hex[:8]}',
        credentials=creds if creds is not None
        else {'published': status == 'approved'},
        is_active=active)
    db.session.add(nurse)
    reg = None
    if status is not None:
        reg = ProviderRegistration(
            user_id=owner.id, provider_type='nurse',
            legal_name='ممرض اختبار',
            license_number=nurse.license_number,
            phone='01098765432', address='شارع مثال', city='القاهرة',
            status=status,
            details=details if details is not None
            else {'published': status == 'approved'})
        db.session.add(reg)
    db.session.commit()
    return owner, nurse, reg


def _audit_rows(owner_id, action=None):
    query = ProviderAuditLog.query.filter_by(owner_user_id=owner_id)
    if action:
        query = query.filter_by(action=action)
    return query.order_by(ProviderAuditLog.id).all()


# ── مصدر الحقيقة: الأنواع السبعة ─────────────────────────────────────

def test_effective_status_all_seven_types(client):
    # صحيح: معتمد ظاهر يستقبل — لكل نوع
    owner, _doc, _r = _doctor()
    cases = [(owner.id, 'doctor')]
    owner, _n, _r = _nurse()
    cases.append((owner.id, 'nurse'))
    for provider_type in FACILITIES:
        reg = _reg(provider_type)
        cases.append((reg.user_id, provider_type))
    for user_id, provider_type in cases:
        status = provider_status_effective(user_id, provider_type)
        assert status['approved'] is True, (provider_type, status)
        assert status['visible'] is True, (provider_type, status)
        assert status['accepting_orders'] is True, (provider_type, status)
        assert status['reason_code'] == 'visible_accepting'
        assert status['reason_ar']
    # alias الأشعة
    reg = _reg('radiology_center')
    assert provider_status_effective(
        reg.user_id, 'radiology')['visible'] is True

    # مرفوض بأسباب محددة: قيد مراجعة / استكمال / مرفوض / موقوف استقبال
    for raw, code in (('pending', 'approval_pending'),
                      ('more_information', 'more_information'),
                      ('rejected', 'approval_rejected')):
        reg = _reg('lab', status=raw)
        status = provider_status_effective(reg.user_id, 'lab')
        assert status['visible'] is False
        assert status['accepting_orders'] is False
        assert status['reason_code'] == code
    # تسمية more_information العربية الواحدة حرفيًا
    reg = _reg('pharmacy', status='more_information')
    status = provider_status_effective(reg.user_id, 'pharmacy')
    assert status['status_label_ar'] == 'مطلوب استكمال / إعادة رفع'
    assert 'مطلوب استكمال / إعادة رفع' in status['reason_ar']
    # موقوف الاستقبال: معتمد، غير ظاهر، سبب واحد
    reg = _reg('hospital', details={'published': True,
                                    'accepting_orders': False})
    status = provider_status_effective(reg.user_id, 'hospital')
    assert status['approved'] is True
    assert status['visible'] is False
    assert status['accepting_orders'] is False
    assert status['reason_code'] == 'accepting_stopped'
    assert 'موقوف استقبال' in status['reason_ar']
    # طبيب/ممرض موقوفا استقبال بنفس السبب
    owner, _d, _r = _doctor(details={'published': True,
                                     'accepting_orders': False})
    assert provider_status_effective(
        owner.id, 'doctor')['reason_code'] == 'accepting_stopped'
    owner, _n, _r = _nurse(creds={'published': True,
                                  'accepting_orders': False})
    assert provider_status_effective(
        owner.id, 'nurse')['reason_code'] == 'accepting_stopped'


def test_directory_doctor_visible_contact_only(client):
    owner, doc, _r = _doctor(
        status=None, verified=False,
        license_number=f'DIR-{uuid.uuid4().hex[:8]}',
        email=f'dir-{uuid.uuid4().hex[:6]}@sahty.directory')
    status = provider_status_effective(owner.id, 'doctor')
    assert status['visible'] is True
    assert status['approved'] is False
    assert status['accepting_orders'] is False
    assert status['reason_code'] == 'directory_contact_only'


# ── القوائم العامة وإنشاء الطلبات ────────────────────────────────────

def test_pharmacy_stopped_excluded_and_direct_order_409(client):
    patient = _user()
    headers = _headers(client, patient)
    stopped = _reg('pharmacy', details={'published': True,
                                        'accepting_orders': False},
                   name=f'صيدلية موقوفة {uuid.uuid4().hex[:6]}')
    # القائمة العامة لا تعرض موقوف الاستقبال
    res = client.get(
        f'/api/pharmacies/providers?q={stopped.legal_name}',
        headers=headers)
    assert res.status_code == 200
    assert all(r['id'] != stopped.id for r in res.get_json())
    # API مباشر يتجاوز الواجهة: الخادم يرفض 409 برسالة عربية
    res = client.post('/api/pharmacy-orders', headers=headers, json={
        'order_type': 'manual',
        'medications_json': '[{"name": "دواء مثال"}]',
        'preferred_pharmacy_id': stopped.id,
        'fulfillment_method': 'pickup'})
    assert res.status_code == 409, res.get_json()
    assert res.get_json()['code'] == 'ORDER_NO_PROVIDER'
    assert 'موقوف استقبال' in res.get_json()['message']
    # صحيح: صيدلية معتمدة تستقبل
    ok = _reg('pharmacy')
    res = client.post('/api/pharmacy-orders', headers=headers, json={
        'order_type': 'manual',
        'medications_json': '[{"name": "دواء مثال"}]',
        'preferred_pharmacy_id': ok.id,
        'fulfillment_method': 'pickup'})
    assert res.status_code in (200, 201), res.get_json()


def test_lab_and_hospital_stopped_direct_order_409(client):
    patient = _user()
    headers = _headers(client, patient)
    lab = _reg('lab', details={'published': True,
                               'accepting_orders': False})
    res = client.post('/api/lab-requests', headers=headers, json={
        'test_name': 'صورة دم', 'provider_registration_id': lab.id})
    assert res.status_code == 409, res.get_json()
    hospital = _reg('hospital', details={'published': True,
                                         'accepting_orders': False})
    res = client.post('/api/provider/hospital/requests',
                      headers=headers, json={
                          'hospital_user_id': hospital.user_id,
                          'request_type': 'lab',
                          'patient_name': 'مريض',
                          'contact_phone': '01098765432'})
    assert res.status_code == 409, res.get_json()
    assert 'موقوف استقبال' in res.get_json()['message']
    # صحيح: مستشفى يستقبل
    ok = _reg('hospital')
    dept = HospitalProviderDepartment(hospital_user_id=ok.user_id,
        provider_registration_id=ok.id, department_type='lab',
        name='معمل المستشفى', accepting_orders=True)
    db.session.add(dept); db.session.commit()
    res = client.post('/api/provider/hospital/requests',
                      headers=headers, json={
                          'hospital_user_id': ok.user_id,
                          'request_type': 'lab', 'department_id': dept.id,
                          'patient_name': 'مريض',
                          'contact_phone': '01098765432'})
    assert res.status_code == 201, res.get_json()


def test_doctor_stopped_appointment_409(client):
    patient = _user()
    headers = _headers(client, patient)
    _owner, doc, _r = _doctor(details={'published': True,
                                       'accepting_orders': False})
    res = client.post('/api/appointments', headers=headers, json={
        'doctor_id': doc.id,
        'appointment_date': '2027-01-10T10:00:00',
        'appointment_type': 'in_person'})
    assert res.status_code == 409, res.get_json()
    assert 'موقوف استقبال' in res.get_json()['message']


# ── بوابة الكتابة ────────────────────────────────────────────────────

def test_owner_toggle_accepting_badge_and_audit(client):
    reg = _reg('lab')
    owner = db.session.get(User, reg.user_id)
    headers = _headers(client, owner)
    # صحيح: إيقاف ثم استئناف، والشارة تتغير بنفس السبب
    res = client.put('/api/provider/status/accepting', headers=headers,
                     json={'accepting_orders': False})
    assert res.status_code == 200, res.get_json()
    status = res.get_json()['effective_status']
    assert status['reason_code'] == 'accepting_stopped'
    res = client.get('/api/provider/profile?role=lab', headers=headers)
    vis = res.get_json()['profile']['visibility']
    assert vis['reason_code'] == 'accepting_stopped'
    assert vis['reason_ar'] == status['reason_ar']
    res = client.put('/api/provider/status/accepting', headers=headers,
                     json={'accepting_orders': True})
    assert res.status_code == 200
    assert res.get_json()['effective_status']['visible'] is True
    # تدقيق دائم للإيقاف والاستئناف: من/متى/ماذا/نتيجة
    rows = _audit_rows(owner.id)
    actions = [r.action for r in rows]
    assert 'accepting_orders_off' in actions
    assert 'accepting_orders_on' in actions
    for row in rows:
        assert row.actor_user_id == owner.id
        assert row.created_at is not None
        assert json.loads(row.detail)['result'] == 'success'
    # مرفوض: قيمة غير منطقية برسالة عربية
    res = client.put('/api/provider/status/accepting', headers=headers,
                     json={'accepting_orders': 'yes'})
    assert res.status_code == 400
    assert 'غير صالحة' in res.get_json()['message']


def test_write_gate_unauthorized_403(client):
    reg = _reg('pharmacy')
    stranger = _user('pharmacy')
    # API مباشر: كتابة حالة غيرك من الخدمة نفسها ترفض 403
    with pytest.raises(ProviderStatusError) as exc:
        set_accepting_orders(stranger, reg.user_id, 'pharmacy', False)
    assert exc.value.status == 403
    assert provider_status_effective(
        reg.user_id, 'pharmacy')['accepting_orders'] is True
    # API مباشر: مريض يحاول قرار اعتماد من مسار الأدمن
    patient = _user()
    headers = _headers(client, patient)
    res = client.patch(f'/api/admin/providers/{reg.id}/review',
                       headers=headers, json={'status': 'rejected'})
    assert res.status_code == 403, res.get_json()
    db.session.refresh(reg)
    assert reg.status == 'approved'


def test_admin_decision_gate_audit_and_label(client):
    admin = _user('super_admin')
    headers = _headers(client, admin)
    reg = _reg('radiology_center', status='pending')
    # مرفوض: استكمال بلا سبب
    res = client.patch(f'/api/admin/providers/{reg.id}/review',
                       headers=headers,
                       json={'status': 'more_information'})
    assert res.status_code == 400
    assert 'الاستكمال / إعادة الرفع' in res.get_json()['message']
    # صحيح: استكمال بسبب ثم اعتماد — وتدقيق دائم للقرارين
    res = client.patch(f'/api/admin/providers/{reg.id}/review',
                       headers=headers, json={
                           'status': 'more_information',
                           'review_note': 'صورة الترخيص غير واضحة'})
    assert res.status_code == 200, res.get_json()
    assert res.get_json()['status_label_ar'] == \
        'مطلوب استكمال / إعادة رفع'
    assert res.get_json()['effective_status']['reason_code'] == \
        'more_information'
    res = client.patch(f'/api/admin/providers/{reg.id}/review',
                       headers=headers, json={'status': 'approved'})
    assert res.status_code == 200, res.get_json()
    assert res.get_json()['effective_status']['visible'] is True
    rows = _audit_rows(reg.user_id)
    assert [r.action for r in rows] == [
        'approval_more_information', 'approval_approved']
    assert all(r.actor_user_id == admin.id for r in rows)
    # بلا محتوى ملاحظة المراجعة في سجل التدقيق
    assert all('غير واضحة' not in (r.detail or '') for r in rows)
    # قائمة الأدمن تحمل نفس سبب الشارة
    res = client.get('/api/admin/providers?provider_type=radiology_center',
                     headers=headers)
    mine = [r for r in res.get_json() if r['id'] == reg.id]
    assert mine and mine[0]['effective_status']['reason_ar'] == \
        provider_status_effective(
            reg.user_id, 'radiology_center')['reason_ar']


def test_audit_permanent_not_purged_after_24h(client):
    reg = _reg('blood_bank')
    owner = db.session.get(User, reg.user_id)
    headers = _headers(client, owner)
    res = client.put('/api/provider/status/accepting', headers=headers,
                     json={'accepting_orders': False})
    assert res.status_code == 200
    row = _audit_rows(owner.id, 'accepting_orders_off')[0]
    row.created_at = datetime.utcnow() - timedelta(days=3)
    old_admin = AuditLog(user_id=owner.id, action='old_admin_action',
                         resource='test',
                         created_at=datetime.utcnow() - timedelta(days=3))
    db.session.add(old_admin)
    db.session.commit()
    old_admin_id, audit_id = old_admin.id, row.id
    purge_expired_admin_audit_logs()
    db.session.commit()
    db.session.expire_all()
    # سجل الإدارة القديم يُحذف، وتدقيق الاعتماد الدائم يبقى
    assert db.session.get(AuditLog, old_admin_id) is None
    assert db.session.get(ProviderAuditLog, audit_id) is not None


# ── مستندات الاعتماد: رفع/فتح/تحميل وتدقيق ───────────────────────────

def test_document_upload_access_audit_and_denied(client, fake_storage):
    reg = _reg('lab', status='more_information',
               details={'documents_required': True})
    owner = db.session.get(User, reg.user_id)
    headers = _headers(client, owner)
    # صحيح: إعادة رفع كاملة ترجع الطلب للمراجعة وتُدقَّق
    res = client.post('/api/provider-documents', headers=headers, data={
        'provider_type': 'lab',
        'doc_license': (io.BytesIO(JPG), 'license.jpg'),
        'doc_id_front': (io.BytesIO(PNG), 'front.png'),
        'doc_id_back': (io.BytesIO(PDF), 'back.pdf'),
    }, content_type='multipart/form-data')
    assert res.status_code == 201, res.get_json()
    db.session.refresh(reg)
    assert reg.status == 'pending'
    actions = [r.action for r in _audit_rows(owner.id)]
    assert 'provider_document_upload' in actions
    assert 'approval_pending' in actions
    doc = ProviderDocument.query.filter_by(
        provider_user_id=owner.id, doc_type='license').first()
    assert doc is not None
    # صحيح: المالك يفتح ويحمّل — تدقيق نجاح لكل منهما
    for action in ('preview', 'download'):
        res = client.post(
            f'/api/provider-documents/{doc.id}/access',
            headers=headers, json={'action': action})
        assert res.status_code == 200, res.get_json()
        assert res.get_json()['url']
    rows = _audit_rows(owner.id, 'provider_document_preview')
    assert json.loads(rows[-1].detail)['result'] == 'success'
    rows = _audit_rows(owner.id, 'provider_document_download')
    assert json.loads(rows[-1].detail)['result'] == 'success'
    # صحيح: مراجع الإدارة يفتح ويُدقَّق باسمه
    admin = _user('super_admin')
    res = client.post(f'/api/provider-documents/{doc.id}/access',
                      headers=_headers(client, admin),
                      json={'action': 'preview'})
    assert res.status_code == 200
    rows = _audit_rows(owner.id, 'provider_document_preview')
    assert rows[-1].actor_user_id == admin.id
    # API مباشر: غريب يفتح مستند غيره — 404 وتدقيق رفض، بلا رابط
    stranger = _user()
    res = client.post(f'/api/provider-documents/{doc.id}/access',
                      headers=_headers(client, stranger),
                      json={'action': 'download'})
    assert res.status_code == 404, res.get_json()
    assert 'url' not in res.get_json()
    rows = _audit_rows(owner.id, 'provider_document_download')
    assert rows[-1].actor_user_id == stranger.id
    assert json.loads(rows[-1].detail)['result'] == 'denied'
    # بلا اسم ملف/مسار تخزين في أي سجل تدقيق
    for row in _audit_rows(owner.id):
        assert 'license.jpg' not in (row.detail or '')
        assert 'provider-documents/' not in (row.detail or '')
