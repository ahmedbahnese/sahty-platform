"""سجل نشاط الإدارة 24 ساعة + دقة الإشعارات وروابطها ووقتها."""
import uuid
from datetime import datetime, timedelta

from werkzeug.security import generate_password_hash

from src.models.admin import AuditLog
from src.models.notification import Notification
from src.models.provider_foundation import ProviderAuditLog
from src.models.user import User, db

PASSWORD = 'TestPass123'


def _user(user_type='patient'):
    suffix = uuid.uuid4().hex[:10]
    user = User(
        username=f'u-{suffix}', email=f'u-{suffix}@example.org',
        password_hash=generate_password_hash(PASSWORD),
        user_type=user_type, is_active=True,
    )
    db.session.add(user)
    db.session.commit()
    return user


def _headers(client, user):
    res = client.post('/api/auth/login', json={
        'email': user.email, 'password': PASSWORD})
    assert res.status_code == 200, res.get_json()
    return {'Authorization': f"Bearer {res.get_json()['token']}"}


def test_admin_audit_log_purges_only_older_than_24_hours(client):
    admin = _user('admin')
    now = datetime.utcnow()
    old = AuditLog(user_id=admin.id, action='old_action',
                   description='قديم', created_at=now - timedelta(hours=24, minutes=1))
    fresh = AuditLog(user_id=admin.id, action='fresh_action',
                     description='جديد', created_at=now - timedelta(hours=23, minutes=59))
    provider_old = ProviderAuditLog(
        owner_user_id=admin.id, role='hospital', actor_user_id=admin.id,
        action='hospital_old', created_at=now - timedelta(days=3))
    db.session.add_all([old, fresh, provider_old])
    db.session.commit()
    old_id, fresh_id, provider_id = old.id, fresh.id, provider_old.id

    res = client.get('/api/admin/audit-logs', headers=_headers(client, admin))
    assert res.status_code == 200, res.get_json()
    ids = [row['id'] for row in res.get_json()]
    assert fresh_id in ids
    assert old_id not in ids
    assert db.session.get(AuditLog, old_id) is None
    # تدقيق مقدّم الخدمة ليس سجل نشاط الإدارة ولا يُحذف معه.
    assert db.session.get(ProviderAuditLog, provider_id) is not None
    fresh_row = next(row for row in res.get_json() if row['id'] == fresh_id)
    assert fresh_row['created_at'].endswith('Z')


def test_notification_targets_and_utc_time(client):
    patient = _user('patient')
    lab = _user('lab')
    pharmacy = _user('pharmacy')
    cases = [
        (patient, 'appointment', 11, '/appointments?appointment=11'),
        (patient, 'consultation', 12, '/consultations/12'),
        (patient, 'lab_request', 13, '/lab-requests?request=13'),
        (lab, 'lab_request', 13, '/provider?tab=inbox&request=lab:13'),
        (patient, 'radiology_request', 14, '/radiology?request=14'),
        (patient, 'pharmacy_order', 15, '/medication-orders?order=15'),
        (pharmacy, 'pharmacy_order', 15, '/provider?tab=inbox&order=15'),
        (patient, 'prescription', 16, '/prescriptions?prescription=16'),
        (patient, 'emergency', 17, '/emergency?alert=17'),
        (patient, 'family_link', None, '/family-health'),
        (patient, 'vaccination', None, '/vaccinations'),
        (patient, 'medication', 18, '/medications?medication=18'),
    ]
    for owner, ref_type, ref_id, _expected in cases:
        db.session.add(Notification(
            user_id=owner.id, title=f'حدث {ref_type}', message='نص دقيق',
            type=ref_type, reference_type=ref_type, reference_id=ref_id))
    db.session.commit()

    for owner, ref_type, ref_id, expected in cases:
        row = Notification.query.filter_by(
            user_id=owner.id, reference_type=ref_type,
            reference_id=ref_id).order_by(Notification.id.desc()).first()
        data = row.to_dict()
        assert data['target_url'] == expected, (ref_type, data)
        assert data['created_at'].endswith('Z')

    res = client.get('/api/notifications', headers=_headers(client, patient))
    assert res.status_code == 200
    assert all(n['target_url'].startswith('/')
               for n in res.get_json()['notifications'])


def test_exact_duplicate_notifications_fold_and_mark_together(client):
    patient = _user('patient')
    now = datetime.utcnow()
    for offset in (0, 30):
        db.session.add(Notification(
            user_id=patient.id, title='تم قبول طلبك', message='طلب تحليل رقم #9',
            type='lab_request', reference_type='lab_request', reference_id=9,
            created_at=now - timedelta(seconds=offset)))
    db.session.add(Notification(
        user_id=patient.id, title='تم قبول طلبك', message='طلب تحليل رقم #9',
        type='lab_request', reference_type='lab_request', reference_id=9,
        created_at=now - timedelta(hours=3)))
    db.session.commit()

    headers = _headers(client, patient)
    res = client.get('/api/notifications', headers=headers)
    mine = [n for n in res.get_json()['notifications']
            if n['reference_id'] == 9]
    # المتقاربان حدث واحد، والمتباعد بثلاث ساعات حدث مستقل.
    assert len(mine) == 2
    unread = client.get('/api/notifications/unread-count', headers=headers)
    assert unread.get_json()['unread_count'] >= 2

    newest = mine[0]
    marked = client.post('/api/notifications/mark-read', headers=headers,
                         json={'ids': [newest['id']]})
    assert marked.status_code == 200
    rows = Notification.query.filter_by(
        user_id=patient.id, reference_id=9).all()
    assert sum(1 for row in rows if row.is_read) == 2
    assert sum(1 for row in rows if not row.is_read) == 1


def test_admin_broadcast_rejects_external_notification_url(client):
    admin = _user('admin')
    res = client.post('/api/admin/emergency-broadcast',
                      headers=_headers(client, admin),
                      json={'body': 'تنبيه', 'url': 'https://example.org'})
    assert res.status_code == 400
