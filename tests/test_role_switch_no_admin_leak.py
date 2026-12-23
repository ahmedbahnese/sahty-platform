"""تبديل دور المدير لا يسرّب صلاحيات إدارة المنصة خارج /api/admin."""
import uuid

from werkzeug.security import generate_password_hash

from src.models.user import db, User


def _admin_headers(client):
    email = f"leak-{uuid.uuid4().hex[:10]}@test.com"
    user = User(username=email.split('@')[0], email=email,
                password_hash=generate_password_hash('Secure123!'),
                user_type='super_admin', is_active=True)
    db.session.add(user); db.session.commit()
    resp = client.post('/api/auth/login',
                       json={'identifier': email, 'password': 'Secure123!'})
    assert resp.status_code == 200, resp.get_json()
    return {'Authorization': f"Bearer {resp.get_json()['token']}"}


def test_switched_admin_loses_platform_admin_surfaces(client):
    headers = _admin_headers(client)
    # قبل التبديل: سطح إدارة المستندات متاح
    assert client.get('/api/admin/protection-status',
                      headers=headers).status_code == 200
    switched = client.post('/api/auth/switch-role', headers=headers,
                           json={'role': 'patient'})
    assert switched.status_code == 200, switched.get_json()
    sh = {'Authorization': f"Bearer {switched.get_json()['token']}"}
    # بعد التبديل لمريض: لا حماية/مستندات الكل/استيراد أدوية/مستشفيات/تقييمات
    assert client.get('/api/admin/protection-status',
                      headers=sh).status_code == 403
    assert client.post('/api/drugs/import', headers=sh,
                       json={}).status_code == 403
    assert client.post('/api/hospitals', headers=sh,
                       json={'name': 'x'}).status_code == 403
    assert client.get('/api/provider/reviews/reported',
                      headers=sh).status_code == 403
    docs = client.get('/api/medical-documents', headers=sh)
    assert docs.status_code == 200
    assert docs.get_json().get('documents') == []
