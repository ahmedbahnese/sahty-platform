"""Website CMS: مسودة لا تظهر للزوار، نشر وتراجع، صلاحيات، إعلانات وقوالب."""
import uuid

from src.models.notification import Notification
from src.models.user import User, db
from src.routes.auth import _issue_session
from src.routes.cms import sanitize_document


def _user(user_type):
    email = f"cms-{user_type}-{uuid.uuid4().hex[:8]}@example.org"
    user = User(email=email, user_type=user_type, is_active=True,
                password_hash='test-hash')
    db.session.add(user)
    db.session.commit()
    token, _session = _issue_session(user)
    db.session.commit()
    return {'Authorization': f'Bearer {token}'}, user


def test_draft_hidden_publish_and_revert(client):
    headers, _admin = _user('admin')
    data = client.get('/api/admin/cms', headers=headers).get_json()
    doc = data['draft']
    doc['home']['hero_title_line1'] = 'عنوان مسودة'
    doc['announcements'] = [{'id': 'ann1', 'text': 'إعلان اختبار', 'link': '/services',
                              'level': 'warning', 'audience': 'all', 'enabled': True,
                              'starts_at': '', 'ends_at': ''}]
    res = client.put('/api/admin/cms/draft', headers=headers, json={'document': doc})
    assert res.status_code == 200, res.get_json()
    public = client.get('/api/public/cms').get_json()['cms']
    assert public['home']['hero_title_line1'] != 'عنوان مسودة'
    assert 'templates' not in public

    res = client.post('/api/admin/cms/publish', headers=headers, json={})
    assert res.status_code == 200, res.get_json()
    version = res.get_json()['version']
    public = client.get('/api/public/cms').get_json()['cms']
    assert public['home']['hero_title_line1'] == 'عنوان مسودة'
    assert public['announcements'][0]['text'] == 'إعلان اختبار'

    # إيقاف فوري من المنشور
    res = client.post('/api/admin/cms/announcements/ann1/stop', headers=headers)
    assert res.status_code == 200
    assert client.get('/api/public/cms').get_json()['cms']['announcements'] == []

    # تراجع للنسخة المنشورة يعيد الإعلان مفعّلًا كنسخة جديدة
    res = client.post('/api/admin/cms/revert', headers=headers, json={'version': version})
    assert res.status_code == 200, res.get_json()
    assert res.get_json()['version'] > version
    public = client.get('/api/public/cms').get_json()['cms']
    assert public['announcements'][0]['text'] == 'إعلان اختبار'


def test_admin_only_and_preview(client):
    patient_headers, _patient = _user('patient')
    assert client.get('/api/admin/cms', headers=patient_headers).status_code == 403
    assert client.get('/api/admin/cms/preview', headers=patient_headers).status_code == 403
    assert client.get('/api/admin/cms').status_code in (401, 403)


def test_template_send_requires_confirm_and_count(client):
    headers, _admin = _user('super_admin')
    _patient_headers, patient = _user('patient')
    data = client.get('/api/admin/cms', headers=headers).get_json()
    count = data['audience_counts']['patients']
    assert count >= 1
    # بلا تأكيد
    res = client.post('/api/admin/cms/templates/welcome/send', headers=headers,
                      json={'audience': 'patients', 'expected_count': count})
    assert res.status_code == 400
    # عدد غلط
    res = client.post('/api/admin/cms/templates/welcome/send', headers=headers,
                      json={'confirm': True, 'audience': 'patients',
                            'expected_count': count + 999})
    assert res.status_code == 409
    before = Notification.query.filter_by(user_id=patient.id, type='announcement').count()
    res = client.post('/api/admin/cms/templates/welcome/send', headers=headers,
                      json={'confirm': True, 'audience': 'patients',
                            'expected_count': count})
    assert res.status_code == 200, res.get_json()
    after = Notification.query.filter_by(user_id=patient.id, type='announcement').count()
    assert after == before + 1


def test_sanitize_rejects_dangerous_links_and_claims():
    doc = sanitize_document({
        'home': {'hero_badge': 'منصة الرعاية الصحية الشاملة رقم #1',
                 'hero_primary_link': 'javascript:alert(1)'},
        'nav': {'links': [{'label': 'شر', 'link': 'javascript:alert(1)', 'visible': True}]},
        'identity': {'theme_primary': 'red; background:url(x)'},
        'seo': {'pages': [{'path': '/dashboard', 'title': 'خاص', 'index': True}]},
    })
    assert 'رقم #1' not in doc['home']['hero_badge']
    assert doc['home']['hero_primary_link'] == '/register'
    assert all(not link['link'].startswith('javascript') for link in doc['nav']['links'])
    assert 'url(' not in doc['identity']['theme_primary']
    assert all(not page['path'].startswith('/dashboard') for page in doc['seo']['pages'])
    # كل الأقسام موجودة حتى لو حذفتها المسودة
    assert {s['id'] for s in doc['home']['sections']} == {
        'specialties', 'features', 'services', 'doctors', 'contact', 'cta'}


def test_partial_draft_preserves_existing_footer_and_sections(client):
    headers, _admin = _user('admin')
    doc = client.get('/api/admin/cms', headers=headers).get_json()['draft']
    doc['footer']['about'] = 'نبذة محفوظة'
    doc['footer']['contact_phone'] = '01000000001'
    doc['home']['sections'][0]['subtitle'] = 'عنوان فرعي محفوظ'
    assert client.put('/api/admin/cms/draft', headers=headers,
                      json={'document': doc}).status_code == 200
    # مسودة جزئية: حقل واحد فقط — الباقي لا يُصفّر
    res = client.put('/api/admin/cms/draft', headers=headers,
                     json={'document': {'home': {'hero_title_line1': 'جزئي'}}})
    assert res.status_code == 200, res.get_json()
    draft = res.get_json()['draft']
    assert draft['home']['hero_title_line1'] == 'جزئي'
    assert draft['footer']['about'] == 'نبذة محفوظة'
    assert draft['footer']['contact_phone'] == '01000000001'
    assert draft['home']['sections'][0]['subtitle'] == 'عنوان فرعي محفوظ'
    # نشر جزئي مباشر يحفظ الباقي أيضًا
    res = client.post('/api/admin/cms/publish', headers=headers,
                      json={'document': {'identity': {'site_name': 'صحتي'}}})
    assert res.status_code == 200, res.get_json()
    public = client.get('/api/public/cms').get_json()['cms']
    assert public['footer']['about'] == 'نبذة محفوظة'
