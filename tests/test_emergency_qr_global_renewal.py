"""التجديد الشامل لرموز QR: روابط الجيل الأول تبطل فورًا لكل المرضى،
ومن يفتح بطاقته يحصل على رمز جديد محلي التوليد وإشعار واحد داخل
الموقع بطباعة كارت جديد، بلا كشف أي بيانات."""
import base64
import hashlib
import hmac
import os
import uuid

from src.models.user import db
from src.models.terms import CURRENT_TERMS_VERSION
from src.models.patient import Patient
from src.models.emergency import EmergencyShareToken
from src.models.notification import Notification
from src.services.emergency_share import (
    RENEWAL_NOTICE_TITLE, derive_token, token_hash)


def _register_patient(client):
    email = f"qr-renew-{uuid.uuid4().hex[:8]}@example.org"
    res = client.post('/api/auth/register', json={
        'email': email, 'password': 'password123', 'user_type': 'patient', 'terms_version': CURRENT_TERMS_VERSION,
        'first_name': 'تجديد', 'last_name': 'شامل', 'phone': '01098765432',
    })
    assert res.status_code == 201, res.get_json()
    patient = Patient.query.filter_by(email=email).first()
    assert patient is not None
    return {'Authorization': f"Bearer {res.get_json()['token']}"}, patient


def _legacy_token(patient_id, version):
    """رمز الجيل الأول كما كان يُشتق قبل التجديد الشامل."""
    secret = (os.environ.get('JWT_SECRET')
              or os.environ.get('SESSION_SECRET') or '').encode('utf-8')
    digest = hmac.new(
        secret,
        f'sahty-emergency-share:{patient_id}:{version}'.encode('utf-8'),
        hashlib.sha256,
    ).digest()
    return base64.urlsafe_b64encode(digest).decode('ascii').rstrip('=')


def _token_from_url(url):
    return url.rstrip('/').rsplit('/', 1)[-1]


def test_global_renewal_invalidates_legacy_and_issues_new(client):
    headers, patient = _register_patient(client)
    first = client.get('/api/emergency/qr', headers=headers)
    assert first.status_code == 200, first.get_json()

    # محاكاة سجل صادر قبل التجديد الشامل: تجزئة رمز الجيل الأول.
    row = EmergencyShareToken.query.filter_by(patient_id=patient.id).first()
    legacy = _legacy_token(patient.id, row.version)
    assert legacy != derive_token(patient.id, row.version)
    row.token_hash = token_hash(legacy)
    db.session.commit()

    # الرابط القديم باطل فورًا ويرجع الرسالة الآمنة بلا أي بيانات،
    # حتى قبل أن يفتح صاحبه بطاقته.
    old = client.get(f'/api/medical-record/public/{legacy}')
    assert old.status_code == 404
    assert old.get_json() == {'message': 'هذا الرابط غير صالح أو تم إلغاؤه'}

    # فتح البطاقة يرحّل السجل لرمز جديد يعمل، والقديم يبقى باطلًا.
    renewed = client.get('/api/emergency/qr', headers=headers)
    assert renewed.status_code == 200, renewed.get_json()
    new = _token_from_url(renewed.get_json()['share']['public_url'])
    assert new != legacy
    assert client.get(f'/api/medical-record/public/{new}').status_code == 200
    assert client.get(f'/api/medical-record/public/{legacy}').status_code == 404

    # إشعار واحد داخل الموقع بطباعة كارت جديد، بلا رمز ولا بيانات.
    notes = Notification.query.filter_by(
        user_id=patient.user_id, title=RENEWAL_NOTICE_TITLE).all()
    assert len(notes) == 1
    assert 'اطبع كارتًا جديدًا' in notes[0].message
    assert legacy not in notes[0].message and new not in notes[0].message
    assert notes[0].target_url == '/emergency'

    # فتح البطاقة مرة أخرى لا يكرر الإشعار ولا يغيّر الرمز الجديد.
    again = client.get('/api/emergency/qr', headers=headers)
    assert _token_from_url(again.get_json()['share']['public_url']) == new
    assert Notification.query.filter_by(
        user_id=patient.user_id, title=RENEWAL_NOTICE_TITLE).count() == 1


def test_global_renewal_keeps_revoked_share_revoked(client):
    headers, patient = _register_patient(client)
    client.get('/api/emergency/qr', headers=headers)
    client.post('/api/emergency/share-token/revoke', headers=headers)

    row = EmergencyShareToken.query.filter_by(patient_id=patient.id).first()
    legacy = _legacy_token(patient.id, row.version)
    row.token_hash = token_hash(legacy)
    db.session.commit()

    # من ألغى المشاركة لا تُفعَّل له من جديد ولا يصله إشعار طباعة.
    res = client.get('/api/emergency/share-token', headers=headers)
    assert res.status_code == 200
    assert res.get_json()['share']['enabled'] is False
    assert client.get(f'/api/medical-record/public/{legacy}').status_code == 404
    assert Notification.query.filter_by(
        user_id=patient.user_id, title=RENEWAL_NOTICE_TITLE).count() == 0
