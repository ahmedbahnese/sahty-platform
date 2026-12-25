"""تسجيل تطعيمات متتالية للمريض ولفرد أسرة — أول واحد فقط كان ينجح."""
import uuid


from src.models.terms import CURRENT_TERMS_VERSION
def _register(client):
    email = f"vs-{uuid.uuid4().hex[:8]}@example.org"
    res = client.post('/api/auth/register', json={
        'email': email, 'password': 'password123', 'user_type': 'patient', 'terms_version': CURRENT_TERMS_VERSION,
        'first_name': 'اختبار', 'last_name': 'تطعيمات', 'phone': '01098765435'})
    assert res.status_code == 201, res.get_json()
    return {'Authorization': f"Bearer {res.get_json()['token']}"}


NAMES = [('الدرن BCG', 'الدرن'), ('التهاب الكبد B — جرعة الولادة', 'التهاب الكبد B'),
         ('شلل الأطفال الفموي — الجرعة الصفرية', 'شلل الأطفال')]


def test_three_sequential_patient_vaccinations_medical_record(client):
    headers = _register(client)
    for name, disease in NAMES:
        # نفس حمولة نموذج تبويب التطعيمات في الملف الطبي
        res = client.post('/api/medical-record/vaccinations', headers=headers, json={
            'vaccine_name': name, 'disease_prevented': disease,
            'dose_number': 1, 'total_doses': None,
            'date_given': '2026-12-01'})
        assert res.status_code == 201, (name, res.status_code, res.get_json())
    given = client.get('/api/medical-record/vaccinations', headers=headers).get_json()
    assert {g['vaccine_name'] for g in given} >= {n for n, _ in NAMES}


def test_three_sequential_patient_vaccinations_page_api(client):
    headers = _register(client)
    for name, disease in NAMES:
        # نفس حمولة نموذج صفحة إدارة التطعيمات: إجمالي الجرعات فارغ كما هو
        res = client.post('/api/vaccinations', headers=headers, json={
            'vaccine_name': name, 'disease_prevented': disease,
            'dose_number': 1, 'total_doses': '', 'date_given': '',
            'next_due_date': '', 'provider': '', 'batch_number': '',
            'administration_site': '', 'reaction': '', 'notes': ''})
        assert res.status_code == 201, (name, res.status_code, res.get_json())
    data = client.get('/api/vaccinations', headers=headers).get_json()
    assert {v['vaccine_name'] for v in data['vaccinations']} >= {n for n, _ in NAMES}
    # '' لا تصل عمودًا رقميًا: PostgreSQL يرفضها فيفشل الحفظ كله
    assert all(v['total_doses'] is None for v in data['vaccinations']
               if v['vaccine_name'] in {n for n, _ in NAMES})


def test_three_sequential_family_member_vaccinations(client):
    headers = _register(client)
    group = client.post('/api/family/groups', headers=headers,
                        json={'name': 'عائلة التطعيمات'}).get_json()['group']
    member = client.post(f"/api/family/groups/{group['id']}/members",
                         headers=headers, json={
                             'first_name': 'طفل', 'last_name': 'اختبار',
                             'relationship': 'ابن', 'phone': '01011114444'}
                         ).get_json()['member']
    for name, disease in NAMES:
        # تبويب ملف الفرد (نفس مكوّنات ملف المريض)
        res = client.post(f"/api/family/members/{member['id']}/record/vaccinations",
                          headers=headers, json={
                              'vaccine_name': name, 'disease_prevented': disease,
                              'dose_number': 1, 'total_doses': None,
                              'date_given': '2026-12-01'})
        assert res.status_code == 201, (name, res.status_code, res.get_json())
    given = client.get(f"/api/family/members/{member['id']}/record/vaccinations",
                       headers=headers).get_json()
    assert len(given) >= 3
    # صفحة إدارة التطعيمات — تبويب الأسرة
    for name, disease in NAMES:
        res = client.post(f"/api/vaccinations/family-member/{member['id']}",
                          headers=headers, json={
                              'vaccine_name': name, 'disease_prevented': disease,
                              'date': '2026-12-01', 'next_due_date': '',
                              'provider': '', 'hospital_name': '', 'reaction': ''})
        assert res.status_code == 201, (name, res.status_code, res.get_json())
