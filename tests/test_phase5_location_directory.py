"""Phase 5: موقع حساب واحد (7) + حسابات دليل لا تدخل (8).

ثلاثي لكل بند: صحيح / مرفوض عربي / API مباشر.
"""
import json
import uuid

from werkzeug.security import generate_password_hash

from src.models.doctor import Doctor
from src.models.lab_radiology import LabRequest
from src.models.order_flow import UserSavedLocation
from src.models.patient import Patient
from src.models.user import User, UserSession, db
from src.routes.auth import _issue_session
from tests.test_order_flow import _lab_with_price, _patient


def _directory_doctor():
    email = f'dir-{uuid.uuid4().hex[:8]}@sahty.directory'
    user = User(username=email.split('@')[0], email=email,
                password_hash=generate_password_hash('password123'),
                user_type='doctor', is_active=True,
                account_kind='directory')
    db.session.add(user)
    db.session.flush()
    doctor = Doctor(
        user_id=user.id, first_name='طبيب', last_name='دليل',
        email=email, phone='01098765432',
        license_number=f'DIR-{uuid.uuid4().hex[:8]}',
        specialization='باطنة', is_verified=False, is_active=True)
    db.session.add(doctor)
    db.session.commit()
    return user, doctor


def test_directory_doctor_visible_but_cannot_login(client):
    """صحيح: يظهر للتواصل. مرفوض/API: دخول وجلسة قديمة وتسجيل."""
    user, doctor = _directory_doctor()
    # العرض العام باقٍ
    from src.services.doctor_visibility import public_doctors_query
    assert doctor.id in [d.id for d in public_doctors_query().all()]
    # دخول بكلمة صحيحة = 403 عربي، لا جلسة
    before = UserSession.query.filter_by(user_id=user.id).count()
    res = client.post('/api/auth/login', json={
        'email': user.email, 'password': 'password123'})
    assert res.status_code == 403, res.get_json()
    assert res.get_json()['code'] == 'DIRECTORY_ACCOUNT'
    assert 'والتواصل فقط' in res.get_json()['message']
    assert UserSession.query.filter_by(user_id=user.id).count() == before
    # جلسة قديمة مزروعة لا تصل لأي endpoint محمي
    token, _ = _issue_session(user)
    db.session.commit()
    res = client.get('/api/auth/profile', headers={
        'Authorization': f'Bearer {token}'})
    assert res.status_code == 403
    assert res.get_json()['code'] == 'DIRECTORY_ACCOUNT'
    # تسجيل جديد ببريد دليل مرفوض ولا حساب يُنشأ
    email = f'new-{uuid.uuid4().hex[:8]}@sahty.directory'
    res = client.post('/api/auth/register', json={
        'email': email, 'password': 'password123',
        'user_type': 'patient', 'first_name': 'أ', 'last_name': 'ب'})
    assert res.status_code == 403
    assert User.query.filter_by(email=email).first() is None


def test_directory_oauth_and_reset_rejected(client, monkeypatch):
    """API مباشر: OAuth واستعادة لحساب دليل = 403 قبل أي تغيير."""
    user, _ = _directory_doctor()
    old_hash = user.password_hash
    monkeypatch.setattr(
        'src.routes.auth._supabase_user',
        lambda token: ({'email': user.email,
                        'email_confirmed_at': '2026-12-26T00:00:00Z',
                        'app_metadata': {'provider': 'google'}}, None))
    res = client.post('/api/auth/supabase', json={
        'access_token': 'fake'})
    assert res.status_code == 403
    assert res.get_json()['code'] == 'DIRECTORY_ACCOUNT'
    res = client.post('/api/auth/reset-password', json={
        'access_token': 'fake', 'new_password': 'newpassword123'})
    assert res.status_code == 403
    db.session.expire_all()
    assert db.session.get(User, user.id).password_hash == old_hash


def _save_location(client, headers):
    res = client.put('/api/orders/location', headers=headers, json={
        'address': 'عنوان الحساب المحفوظ', 'governorate': 'البحيرة',
        'city': 'دمنهور'})
    assert res.status_code == 200, res.get_json()


def _order_payload(reg, test, **extra):
    payload = {
        'confirmed': True,
        'idempotency_key': 'p5-' + uuid.uuid4().hex,
        'provider_registration_id': reg.id,
        'fulfillment': 'home',
        'items': [{'item_id': test.id, 'quantity': 1}],
    }
    payload.update(extra)
    return payload


def test_account_location_default_and_this_order_exception(client):
    """صحيح: افتراضي محفوظ + استثناء صريح. مرفوض: مختلف بلا تأكيد."""
    user, patient, headers = _patient()
    _save_location(client, headers)
    _, reg, _, test = _lab_with_price()
    # بلا عنوان في الطلب: موقع الحساب لقطةً
    res = client.post('/api/orders/lab', headers=headers,
                      json=_order_payload(reg, test))
    assert res.status_code == 201, res.get_json()
    snap = res.get_json()['order']['address_snapshot']
    assert snap['address'] == 'عنوان الحساب المحفوظ'
    assert snap['location_mode'] == 'account'
    # عنوان مختلف بلا تأكيد صريح: 400 عربي ولا طلب يُنشأ
    before = LabRequest.query.count()
    res = client.post('/api/orders/lab', headers=headers,
                      json=_order_payload(reg, test, address_snapshot={
                          'address': 'عنوان تاني خالص',
                          'governorate': 'القاهرة', 'city': 'مدينة نصر'}))
    assert res.status_code == 400, res.get_json()
    assert 'لهذا الطلب فقط' in res.get_json()['message']
    assert LabRequest.query.count() == before
    # API مباشر باستثناء صريح: يمر ولا يغيّر موقع الحساب
    res = client.post('/api/orders/lab', headers=headers,
                      json=_order_payload(
                          reg, test, location_mode='this_order',
                          address_snapshot={
                              'address': 'عنوان تاني خالص',
                              'governorate': 'القاهرة',
                              'city': 'مدينة نصر'}))
    assert res.status_code == 201, res.get_json()
    snap = res.get_json()['order']['address_snapshot']
    assert snap['address'] == 'عنوان تاني خالص'
    assert snap['location_mode'] == 'this_order'
    row = UserSavedLocation.query.filter_by(user_id=user.id).first()
    assert row.address == 'عنوان الحساب المحفوظ'
    assert row.city == 'دمنهور'


def test_no_saved_location_and_legacy_suggestion(client):
    """مرفوض: وضع حساب بلا محفوظ. قديم: اقتراح مراجعة لا نسخ صامت."""
    user, patient, headers = _patient()
    patient.address = 'عنوان ملف قديم'
    db.session.commit()
    res = client.get('/api/orders/location', headers=headers)
    body = res.get_json()
    assert body['location'] is None
    suggestion = body['legacy_address_suggestion']
    assert suggestion['address'] == 'عنوان ملف قديم'
    assert suggestion['requires_confirmation'] is True
    # لم يُنسخ صامتًا لموقع محفوظ
    assert UserSavedLocation.query.filter_by(
        user_id=user.id).first() is None
    _, reg, _, test = _lab_with_price()
    res = client.post('/api/orders/lab', headers=headers,
                      json=_order_payload(
                          reg, test, location_mode='account'))
    assert res.status_code == 400
    assert 'مفيش موقع محفوظ' in res.get_json()['message']
    # حذف المحفوظ ثم طلب منزلي بلا عنوان = رفض خادمي
    _save_location(client, headers)
    assert client.delete(
        '/api/orders/location', headers=headers).status_code == 200
    res = client.post('/api/orders/lab', headers=headers,
                      json=_order_payload(reg, test))
    assert res.status_code == 400
