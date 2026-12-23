"""Push: جلسة صالحة + allowlist endpoint + لا إعادة ربط/حذف لغير المالك."""
import uuid

from werkzeug.security import generate_password_hash

from src.models.push_subscription import PushSubscription
from src.models.user import db, User

EP = 'https://fcm.googleapis.com/fcm/send/abc123'
KEYS = {'p256dh': 'BExampleKey_123-abc', 'auth': 'authSecret_123'}


def _user_headers(client):
    email = f"push-{uuid.uuid4().hex[:10]}@test.com"
    user = User(username=email.split('@')[0], email=email,
                password_hash=generate_password_hash('Secure123!'),
                user_type='patient', is_active=True)
    db.session.add(user); db.session.commit()
    resp = client.post('/api/auth/login',
                       json={'identifier': email, 'password': 'Secure123!'})
    assert resp.status_code == 200, resp.get_json()
    return user, {'Authorization': f"Bearer {resp.get_json()['token']}"}


def _sub(endpoint=EP):
    return {'subscription': {'endpoint': endpoint, 'keys': dict(KEYS)}}


def test_push_subscribe_requires_session_and_allowlist(client):
    assert client.post('/api/notifications/push-subscribe',
                       json=_sub()).status_code == 401
    user, headers = _user_headers(client)
    bad = client.post('/api/notifications/push-subscribe', headers=headers,
                      json=_sub('https://evil.example.com/hook'))
    assert bad.status_code == 400
    bad2 = client.post('/api/notifications/push-subscribe', headers=headers,
                       json=_sub('http://fcm.googleapis.com/fcm/send/x'))
    assert bad2.status_code == 400
    ok = client.post('/api/notifications/push-subscribe', headers=headers,
                     json=_sub())
    assert ok.status_code == 200, ok.get_json()
    row = PushSubscription.query.filter_by(endpoint=EP).first()
    assert row is not None and row.user_id == user.id


def test_push_endpoint_not_rebound_or_deleted_by_other_user(client):
    owner, owner_h = _user_headers(client)
    ep = 'https://updates.push.services.mozilla.com/wpush/v2/xyz'
    assert client.post('/api/notifications/push-subscribe',
                       headers=owner_h, json=_sub(ep)).status_code == 200
    other, other_h = _user_headers(client)
    steal = client.post('/api/notifications/push-subscribe',
                        headers=other_h, json=_sub(ep))
    assert steal.status_code == 409
    client.delete('/api/notifications/push-subscribe',
                  headers=other_h, json={'endpoint': ep})
    row = PushSubscription.query.filter_by(endpoint=ep).first()
    assert row is not None and row.user_id == owner.id
    # المالك نفسه يستطيع الإلغاء
    assert client.delete('/api/notifications/push-subscribe',
                         headers=owner_h,
                         json={'endpoint': ep}).status_code == 200
    assert PushSubscription.query.filter_by(endpoint=ep).first() is None
    assert client.delete('/api/notifications/push-subscribe',
                         json={'endpoint': ep}).status_code == 401
