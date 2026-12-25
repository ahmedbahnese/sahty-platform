"""انتهاء QR قابل للتمديد من المالك + مهلة معلنة + سجل وصول خاص.

السجل وقت ونوع حدث فقط: لا بيانات طبية ولا رمز ولا IP كامل، والرد
العام للمنتهي/الملغي/الغلط واحد آمن بلا أي بيانات.
"""
import uuid
from datetime import datetime, timedelta

from src.models.user import db
from src.models.terms import CURRENT_TERMS_VERSION
from src.models.patient import Patient
from src.models.emergency import EmergencyShareAccessLog, EmergencyShareToken
from src.models.notification import Notification
from src.services.emergency_share import LEGACY_GRACE_UNTIL, SHARE_VALIDITY_DAYS


def _register_patient(client, first='انتهاء'):
    email = f"emg-exp-{uuid.uuid4().hex[:8]}@example.org"
    res = client.post('/api/auth/register', json={
        'email': email, 'password': 'password123', 'user_type': 'patient', 'terms_version': CURRENT_TERMS_VERSION,
        'first_name': first, 'last_name': 'طوارئ', 'phone': '01098765432',
    })
    assert res.status_code == 201, res.get_json()
    patient = Patient.query.filter_by(email=email).first()
    assert patient is not None
    return {'Authorization': f"Bearer {res.get_json()['token']}"}, patient


def _token_from_url(url):
    return url.rstrip('/').rsplit('/', 1)[-1]


def _share(client, headers):
    res = client.get('/api/emergency/share-token', headers=headers)
    assert res.status_code == 200, res.get_json()
    return res.get_json()['share']


def test_new_share_has_expiry_and_expired_card_is_blocked_then_renewed(client):
    headers, patient = _register_patient(client)
    share = _share(client, headers)
    assert share['enabled'] is True and share['expired'] is False
    expires = datetime.fromisoformat(share['expires_at'].rstrip('Z'))
    expected = datetime.utcnow() + timedelta(days=SHARE_VALIDITY_DAYS)
    assert abs((expires - expected).total_seconds()) < 3600
    token = _token_from_url(share['public_url'])
    assert client.get(f'/api/medical-record/public/{token}').status_code == 200

    # انتهاء الصلاحية: نفس الرد الآمن، بلا أي بيانات
    row = EmergencyShareToken.query.filter_by(patient_id=patient.id).first()
    row.expires_at = datetime.utcnow() - timedelta(minutes=1)
    db.session.commit()
    gone = client.get(f'/api/medical-record/public/{token}')
    assert gone.status_code == 404
    assert gone.get_json() == {'message': 'هذا الرابط غير صالح أو تم إلغاؤه'}
    owner = _share(client, headers)
    assert owner['enabled'] is False and owner['expired'] is True
    assert owner['public_url'] is None
    mine = client.get('/api/medical-record/public-token', headers=headers)
    assert mine.get_json()['expired'] is True and 'token' not in mine.get_json()

    # التمديد من المالك: نفس الرمز/الكارت يعود للعمل بصلاحية جديدة
    res = client.post('/api/emergency/share-token/renew', headers=headers)
    assert res.status_code == 200, res.get_json()
    renewed = res.get_json()['share']
    assert renewed['enabled'] is True and renewed['expired'] is False
    assert _token_from_url(renewed['public_url']) == token
    assert client.get(f'/api/medical-record/public/{token}').status_code == 200


def test_legacy_card_gets_announced_grace_and_one_notice(client):
    headers, patient = _register_patient(client, first='قديم')
    share = _share(client, headers)
    token = _token_from_url(share['public_url'])
    # محاكاة بطاقة قائمة قبل ميزة الانتهاء
    row = EmergencyShareToken.query.filter_by(patient_id=patient.id).first()
    row.expires_at = None
    row.expiry_notice_sent = False
    db.session.commit()
    before = Notification.query.filter_by(user_id=patient.user_id).count()

    owner = _share(client, headers)
    assert owner['enabled'] is True
    assert owner['expires_at'] == LEGACY_GRACE_UNTIL.isoformat() + 'Z'
    # الكارت القائم يعمل طوال المهلة المعلنة
    assert client.get(f'/api/medical-record/public/{token}').status_code == 200
    notices = Notification.query.filter_by(user_id=patient.user_id).all()
    assert len(notices) == before + 1
    assert '2027-03-24' in notices[-1].message
    assert token not in notices[-1].message
    # لا إشعار ثانٍ عند الفتح مجددًا
    _share(client, headers)
    assert Notification.query.filter_by(
        user_id=patient.user_id).count() == before + 1


def test_access_log_time_and_event_only_owner_only(client):
    headers, patient = _register_patient(client, first='سجل')
    other_headers, _other = _register_patient(client, first='غيره')
    share = _share(client, headers)
    token = _token_from_url(share['public_url'])
    assert client.get(f'/api/medical-record/public/{token}').status_code == 200
    row = EmergencyShareToken.query.filter_by(patient_id=patient.id).first()
    row.expires_at = datetime.utcnow() - timedelta(minutes=1)
    db.session.commit()
    assert client.get(f'/api/medical-record/public/{token}').status_code == 404

    # أعمدة السجل نفسها: وقت ونوع حدث ومعرف مريض فقط
    columns = {c.name for c in EmergencyShareAccessLog.__table__.columns}
    assert columns == {'id', 'patient_id', 'event_type', 'created_at'}

    res = client.get('/api/emergency/share-token/access-log', headers=headers)
    assert res.status_code == 200, res.get_json()
    log = res.get_json()['access_log']
    assert [e['event_type'] for e in log[:2]] == ['denied_expired', 'viewed']
    assert all(set(e) == {'event_type', 'created_at'} for e in log)
    assert token not in str(log)

    # مريض آخر لا يرى سجل غيره، وغير المسجل لا يرى شيئًا
    other = client.get('/api/emergency/share-token/access-log',
                       headers=other_headers)
    assert other.get_json()['access_log'] == []
    assert client.get('/api/emergency/share-token/access-log').status_code in (401, 403)


def test_renew_revoked_fails_and_rotate_resets_expiry(client):
    headers, patient = _register_patient(client, first='إلغاء')
    share = _share(client, headers)
    token = _token_from_url(share['public_url'])
    assert client.post('/api/emergency/share-token/revoke',
                       headers=headers).status_code == 200
    # التمديد لا يفعّل الملغاة
    res = client.post('/api/emergency/share-token/renew', headers=headers)
    assert res.status_code == 400
    assert client.get(f'/api/medical-record/public/{token}').status_code == 404
    assert _share(client, headers)['revoked'] is True

    # التجديد القائم يبقى: رمز جديد + صلاحية جديدة، والقديم ميت
    row = EmergencyShareToken.query.filter_by(patient_id=patient.id).first()
    row.expires_at = datetime.utcnow() - timedelta(days=1)
    db.session.commit()
    res = client.post('/api/emergency/share-token/rotate', headers=headers)
    assert res.status_code == 200
    rotated = res.get_json()['share']
    assert rotated['enabled'] is True and rotated['expired'] is False
    assert _token_from_url(rotated['public_url']) != token
    assert client.get(f'/api/medical-record/public/{token}').status_code == 404
