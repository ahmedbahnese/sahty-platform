"""بطاقات الخدمات كالرئيسية، تطعيمات الأسرة، سجلات فرد الأسرة كملف المستخدم."""
import pathlib
import uuid

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _register(client):
    email = f"cv-{uuid.uuid4().hex[:8]}@example.org"
    res = client.post('/api/auth/register', json={
        'email': email, 'password': 'password123', 'user_type': 'patient',
        'first_name': 'اختبار', 'last_name': 'بطاقات', 'phone': '01098765434'})
    assert res.status_code == 201, res.get_json()
    return {'Authorization': f"Bearer {res.get_json()['token']}"}


def test_vaccinations_list_without_trailing_slash(client):
    headers = _register(client)
    res = client.get('/api/vaccinations', headers=headers)
    assert res.status_code == 200 and res.get_json()['success']


def test_family_member_ecg_record_like_user_file(client):
    headers = _register(client)
    group = client.post('/api/family/groups', headers=headers,
                        json={'name': 'عائلة رسم القلب'}).get_json()['group']
    member = client.post(f"/api/family/groups/{group['id']}/members",
                         headers=headers, json={
                             'first_name': 'ليلى', 'last_name': 'علي',
                             'relationship': 'بنت', 'phone': '01011113333'}
                         ).get_json()['member']
    for record_type, title in [('disease', 'سكر'), ('surgery', 'زائدة'),
                               ('vaccination', 'MMR'), ('test', 'صورة دم'),
                               ('ecg', 'رسم قلب'), ('radiology', 'أشعة صدر')]:
        res = client.post(f"/api/family/members/{member['id']}/records",
                          headers=headers, json={
                              'record_type': record_type, 'title': title,
                              'date': '2026-12-01'})
        assert res.status_code == 201, res.get_json()
    records = client.get(f"/api/family/members/{member['id']}/records",
                         headers=headers).get_json()['records']
    assert {r['record_type'] for r in records} >= {
        'disease', 'surgery', 'vaccination', 'test', 'ecg', 'radiology'}


def test_services_cards_home_style_and_floating_page():
    src = (ROOT / 'src/pages/ServicesPage.jsx').read_text()
    assert 'DetailDrawer' in src and 'تعرف أكثر' in src
    assert 'tones' in src
    vacc = (ROOT / 'src/pages/VaccinationPage.jsx').read_text()
    assert "API('/')" not in vacc
    assert "getJson('/family-members')" in vacc
