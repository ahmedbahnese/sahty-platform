"""صحة الأسرة وطوارئ العائلة وSOS: منع التكرار، اختيار العائلة،
ربط جهة الطوارئ بفرد الأسرة، وإنشاء أسرة من الطوارئ، ورسالة SOS."""
import uuid

from src.models.user import db
from src.models.terms import CURRENT_TERMS_VERSION
from src.models.patient import Patient
from src.models.family_health import FamilyGroup, FamilyMember
from src.models.emergency import FamilyContact, EmergencyAlert
from src.models.notification import Notification


def _register(client, phone='01098765432'):
    email = f"fam-{uuid.uuid4().hex[:8]}@example.org"
    res = client.post('/api/auth/register', json={
        'email': email, 'password': 'password123', 'user_type': 'patient', 'terms_version': CURRENT_TERMS_VERSION,
        'first_name': 'اختبار', 'last_name': 'أسرة', 'phone': phone,
    })
    assert res.status_code == 201, res.get_json()
    patient = Patient.query.filter_by(email=email).first()
    return {'Authorization': f"Bearer {res.get_json()['token']}"}, patient


def _group(client, headers, name='عائلة الاختبار'):
    res = client.post('/api/family/groups', headers=headers, json={'name': name})
    assert res.status_code == 201, res.get_json()
    return res.get_json()['group']


def _add_member(client, headers, group_id, **over):
    body = {'first_name': 'منى', 'last_name': 'علي', 'relationship': 'أم',
            'phone': '01011112222'}
    body.update(over)
    return client.post(f'/api/family/groups/{group_id}/members',
                       headers=headers, json=body)


def test_member_not_added_twice_and_family_choice(client):
    headers, _patient = _register(client)
    g1 = _group(client, headers, 'عائلة أولى')
    g2 = _group(client, headers, 'عائلة ثانية')

    first = _add_member(client, headers, g1['id'])
    assert first.status_code == 201
    again = _add_member(client, headers, g1['id'])
    assert again.status_code == 200
    assert again.get_json()['duplicate'] is True
    assert again.get_json()['member']['id'] == first.get_json()['member']['id']
    assert FamilyMember.query.filter_by(group_id=g1['id'], is_active=True).count() == 1

    # نفس الاسم بهاتف مختلف فرد آخر فعلًا
    other = _add_member(client, headers, g1['id'], phone='01033334444')
    assert other.status_code == 201

    # إدخال فرد في عائلة أخرى مختارة
    in_g2 = _add_member(client, headers, g2['id'], first_name='سامي',
                        phone='01055556666')
    assert in_g2.status_code == 201
    assert in_g2.get_json()['member']['group_id'] == g2['id']

    # نقل فرد لأسرة أخرى
    moved = client.put(
        f"/api/family/members/{in_g2.get_json()['member']['id']}",
        headers=headers, json={'group_id': g1['id']})
    assert moved.status_code == 200
    assert moved.get_json()['member']['group_id'] == g1['id']


def test_emergency_contact_from_family_member_no_reentry_no_duplicate(client):
    headers, _patient = _register(client)
    group = _group(client, headers)
    member = _add_member(client, headers, group['id']).get_json()['member']

    listed = client.get('/api/emergency/family-members', headers=headers)
    assert listed.status_code == 200
    rows = listed.get_json()['members']
    assert len(rows) == 1 and rows[0]['group_name'] == 'عائلة الاختبار'
    assert rows[0]['already_contact'] is False

    added = client.post('/api/emergency/family-contacts', headers=headers,
                        json={'family_member_id': member['id']})
    assert added.status_code == 201, added.get_json()
    assert added.get_json()['name'] == 'منى علي'
    assert added.get_json()['family_member_id'] == member['id']

    again = client.post('/api/emergency/family-contacts', headers=headers,
                        json={'family_member_id': member['id']})
    assert again.status_code == 200 and again.get_json()['duplicate'] is True
    assert FamilyContact.query.filter_by(
        family_member_id=member['id']).count() == 1

    # تعديل الفرد ينعكس على جهة الطوارئ
    client.put(f"/api/family/members/{member['id']}", headers=headers,
               json={'phone': '01077778888'})
    contacts = client.get('/api/emergency/family-contacts',
                          headers=headers).get_json()
    assert contacts[0]['phone'] == '01077778888'

    rows = client.get('/api/emergency/family-members',
                      headers=headers).get_json()['members']
    assert rows[0]['already_contact'] is True


def test_manual_contact_can_create_family_and_member(client):
    headers, _patient = _register(client)
    res = client.post('/api/emergency/family-contacts', headers=headers, json={
        'name': 'خالد سمير', 'phone': '01099990000', 'relationship': 'أخ',
        'save_as_family_member': True, 'new_group_name': 'عائلة جديدة',
    })
    assert res.status_code == 201, res.get_json()
    group = FamilyGroup.query.filter_by(name='عائلة جديدة').first()
    assert group is not None
    member = FamilyMember.query.filter_by(group_id=group.id).first()
    assert member is not None and member.first_name == 'خالد'
    assert res.get_json()['family_member_id'] == member.id

    # نفس الهاتف يدويًا مرة أخرى لا يتكرر
    again = client.post('/api/emergency/family-contacts', headers=headers, json={
        'name': 'خالد سمير', 'phone': '+201099990000', 'relationship': 'أخ',
    })
    assert again.status_code == 200 and again.get_json()['duplicate'] is True


def test_sos_message_and_location_quality(client):
    headers, patient = _register(client)
    # جهة اتصال مشتركة في صحتي بنفس الهاتف
    contact_headers, _contact_patient = _register(client, phone='01011112222')
    group = _group(client, headers)
    member = _add_member(client, headers, group['id']).get_json()['member']
    client.post('/api/emergency/family-contacts', headers=headers,
                json={'family_member_id': member['id']})

    res = client.post('/api/emergency/sos', headers=headers, json={
        'latitude': 30.05, 'longitude': 31.25, 'accuracy_m': 12,
        'located_at': '19/12/2026 11:50', 'location_quality': 'fresh',
        'message': 'أنا في البيت ومحتاج مساعدة',
    })
    assert res.status_code == 201, res.get_json()
    data = res.get_json()
    assert data['notified'] == 1
    assert 'أنا في البيت ومحتاج مساعدة' in data['share_text']
    assert '±12 متر' in data['share_text']
    assert 'google.com/maps?q=30.05,31.25' in data['share_text']
    assert data['contact_phones'] == ['01011112222']
    note = Notification.query.filter(
        Notification.message.contains('أنا في البيت')).first()
    assert note is not None

    # موقع قديم يُصرَّح به ولا يُدّعى أنه الحالي
    stale = client.post('/api/emergency/sos', headers=headers, json={
        'latitude': 30.05, 'longitude': 31.25, 'accuracy_m': 800,
        'location_quality': 'stale',
    })
    assert stale.status_code == 201
    assert 'آخر موقع متاح' in stale.get_json()['share_text']
    assert 'موقع تقريبي' in stale.get_json()['share_text']

    # بلا موقع: تصريح صريح
    none = client.post('/api/emergency/sos', headers=headers,
                       json={'location_quality': 'unavailable'})
    assert none.status_code == 201
    assert 'الموقع غير متاح' in none.get_json()['share_text']

    # حد 3 إنذارات/ساعة يفضل
    fourth = client.post('/api/emergency/sos', headers=headers, json={})
    assert fourth.status_code == 429
    assert EmergencyAlert.query.filter_by(
        user_id=patient.user_id, alert_type='sos').count() == 3
