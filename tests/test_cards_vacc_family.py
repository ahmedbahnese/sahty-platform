"""بطاقات الخدمات كالرئيسية، تطعيمات الأسرة، سجلات فرد الأسرة كملف المستخدم."""
import pathlib
import uuid

ROOT = pathlib.Path(__file__).resolve().parents[1]


from src.models.terms import CURRENT_TERMS_VERSION
def _register(client):
    email = f"cv-{uuid.uuid4().hex[:8]}@example.org"
    res = client.post('/api/auth/register', json={
        'email': email, 'password': 'password123', 'user_type': 'patient', 'terms_version': CURRENT_TERMS_VERSION,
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


def test_egypt_drugs_search_same_scientific_no_price():
    from src.services.ai_knowledge import search_egypt_drugs
    csv_text = (
        'commercial_name_en,commercial_name_ar,scientific_name,manufacturer,drug_class,route,price_egp\n'
        'Panadol Extra,بنادول اكسترا,Paracetamol + Caffeine,GSK,Analgesic,Oral,50\n'
        'Adol,أدول,Paracetamol,Julphar,Analgesic,Oral,20\n'
        'Paramol,بارامول,Paracetamol,Memphis,Analgesic,Oral,15\n')
    result = search_egypt_drugs('أدول', csv_text=csv_text)
    assert result['found'] and result['matches'][0]['name_en'] == 'Adol'
    assert {m['name_en'] for m in result['same_scientific']} == {'Paramol'}
    assert 'price' not in str(result).lower().replace('price status', '')
    assert 'edaegypt' in result['source']['eda_registered_url']


def test_schedule_egypt_mandatory_optional_split(client):
    headers = _register(client)
    data = client.get('/api/vaccinations/schedule', headers=headers).get_json()
    child = data['child_schedule']; adult = data['adult_schedule']
    names = ' '.join(i['vaccine_name'] for i in child)
    assert 'السحائي الثنائي' in names and 'الثنائي كبار' in names
    assert any(i['category'] == 'mandatory' for i in child)
    assert any(i['category'] == 'additional' for i in child)
    pregnant = [i for i in adult if 'حوامل' in i['vaccine_name']]
    assert pregnant and pregnant[0]['category'] == 'mandatory'
