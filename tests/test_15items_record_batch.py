"""بنود 4-9 و12-13: متابعة الأدوية داخل الصيدلية، تقرير بلغة مختارة،
تطعيمات أطفال فقط في التقرير، BMI قيمة فقط وميلاد+سن، تحديد تطعيمات
بتاريخ واحد، أدوية/تحاليل متعددة من القاموس، وجدول تاريخ rowspan
بوقت 12 ساعة مرتب."""
import pathlib
import uuid

ROOT = pathlib.Path(__file__).resolve().parents[1]


from src.models.terms import CURRENT_TERMS_VERSION
def _register(client, dob='1990-05-01'):
    email = f"b15-{uuid.uuid4().hex[:8]}@example.org"
    res = client.post('/api/auth/register', json={
        'email': email, 'password': 'password123', 'user_type': 'patient', 'terms_version': CURRENT_TERMS_VERSION,
        'first_name': 'اختبار', 'last_name': 'بنود', 'phone': '01098765435',
        'date_of_birth': dob, 'gender': 'male'})
    assert res.status_code in (200, 201), res.get_json()
    return {'Authorization': f"Bearer {res.get_json()['token']}"}


def _member(client, headers, dob='2020-01-01'):
    group = client.post('/api/family/groups', headers=headers,
                        json={'name': 'عائلة البنود'}).get_json()['group']
    member = client.post(f"/api/family/groups/{group['id']}/members",
                         headers=headers, json={
                             'first_name': 'طفل', 'last_name': 'اختبار',
                             'relationship': 'ابن', 'date_of_birth': dob,
                         }).get_json()['member']
    return member


def test_bulk_medications_and_labs_patient(client):
    h = _register(client)
    res = client.post('/api/medical-record/medications/bulk', headers=h, json={
        'items': [
            {'name': 'بانادول', 'generic_name': 'Paracetamol',
             'strength': '500mg', 'dosage': 'قرص واحد',
             'frequency': 'عند الحاجة', 'start_date': '2026-12-01'},
            {'name': 'سيتيريزين', 'strength': '10mg',
             'dosage': 'قرص', 'frequency': 'مرة يومياً',
             'start_date': '2026-12-01'},
        ]})
    assert res.status_code == 201, res.get_json()
    assert res.get_json()['count'] == 2
    meds = client.get('/api/medical-record/medications', headers=h).get_json()
    assert {m['name'] for m in meds} >= {'بانادول', 'سيتيريزين'}

    # عنصر فاسد: لا يُحفظ شيء من الدفعة (الكل أو لا شيء).
    res = client.post('/api/medical-record/medications/bulk', headers=h, json={
        'items': [{'name': 'دواء سليم'}, {'name': ''}]})
    assert res.status_code == 400
    meds = client.get('/api/medical-record/medications', headers=h).get_json()
    assert 'دواء سليم' not in {m['name'] for m in meds}

    res = client.post('/api/medical-record/lab-tests/bulk', headers=h, json={
        'items': [
            {'test_name': 'صورة دم كاملة', 'result_value': '13.5',
             'unit': 'g/dL', 'status': 'normal',
             'result_date': '2026-12-20', 'test_date': '2026-12-20'},
            {'test_name': 'سكر صائم', 'result_value': '95',
             'unit': 'mg/dL', 'status': 'normal',
             'result_date': '2026-12-20', 'test_date': '2026-12-20'},
        ]})
    assert res.status_code == 201, res.get_json()
    assert res.get_json()['count'] == 2
    labs = client.get('/api/medical-record/lab-tests', headers=h).get_json()
    by_name = {row['test_name']: row for row in labs}
    assert by_name['صورة دم كاملة']['result_value'] == '13.5'
    assert by_name['سكر صائم']['result_value'] == '95'


def test_bulk_vaccinations_one_date_and_skip_duplicates(client):
    h = _register(client, dob='2022-01-01')
    payload = {'date_given': '2026-12-10', 'items': [
        {'vaccine_name': 'BCG (السل)', 'disease_prevented': 'السل',
         'date_given': '2020-01-01'},
        {'vaccine_name': 'الخماسي (1)', 'disease_prevented': 'دفتيريا'},
    ]}
    res = client.post('/api/medical-record/vaccinations/bulk',
                      headers=h, json=payload)
    assert res.status_code == 201, res.get_json()
    assert res.get_json()['count'] == 2
    rows = client.get('/api/medical-record/vaccinations',
                      headers=h).get_json()
    # تاريخ واحد للكل رغم تاريخ مختلف داخل عنصر.
    assert {r['date_given'] for r in rows} == {'2026-12-10'}
    # إعادة الإرسال لا تكرر: تُتخطى كلها ويُبلَّغ عنها.
    res = client.post('/api/medical-record/vaccinations/bulk',
                      headers=h, json=payload)
    assert res.get_json()['count'] == 0
    assert len(res.get_json()['skipped']) == 2
    rows = client.get('/api/medical-record/vaccinations',
                      headers=h).get_json()
    assert len(rows) == 2
    # بلا تاريخ: رفض واضح.
    res = client.post('/api/medical-record/vaccinations/bulk', headers=h,
                      json={'items': [{'vaccine_name': 'x'}]})
    assert res.status_code == 400


def test_bulk_vaccinations_vaccination_page_and_family(client):
    h = _register(client)
    res = client.post('/api/vaccinations/bulk', headers=h, json={
        'date_given': '2026-12-11',
        'items': [{'vaccine_name': 'لقاح الإنفلونزا الموسمي'},
                  {'vaccine_name': 'لقاح التهاب الكبد B'}]})
    assert res.status_code == 201, res.get_json()
    assert res.get_json()['count'] == 2

    member = _member(client, h)
    res = client.post(f"/api/vaccinations/family-member/{member['id']}/bulk",
                      headers=h, json={
                          'date_given': '2026-12-12',
                          'items': [{'vaccine_name': 'BCG'},
                                    {'vaccine_name': 'شلل الأطفال (0)'}]})
    assert res.status_code == 201, res.get_json()
    assert res.get_json()['count'] == 2
    data = client.get(f"/api/vaccinations/family-member/{member['id']}",
                      headers=h).get_json()
    assert {r['date'] for r in data['vaccinations']} == {'2026-12-12'}


def test_bulk_family_record_sections(client):
    h = _register(client)
    member = _member(client, h)
    base = f"/api/family/members/{member['id']}/record"
    res = client.post(f'{base}/medications/bulk', headers=h, json={
        'items': [{'name': 'فيتامين د', 'dosage': 'نقطة'},
                  {'name': 'حديد', 'dosage': 'شراب'}]})
    assert res.status_code == 201, res.get_json()
    assert res.get_json()['count'] == 2
    res = client.post(f'{base}/lab-tests/bulk', headers=h, json={
        'items': [{'test_name': 'هيموجلوبين', 'result_value': '11'},
                  {'test_name': 'فيريتين', 'result_value': '30'}]})
    assert res.status_code == 201, res.get_json()
    assert res.get_json()['count'] == 2
    res = client.post(f'{base}/vaccinations/bulk', headers=h, json={
        'date_given': '2026-12-13',
        'items': [{'vaccine_name': 'الخماسي (2)'},
                  {'vaccine_name': 'روتا فيروس (2)'}]})
    assert res.status_code == 201, res.get_json()
    assert res.get_json()['count'] == 2
    rows = client.get(f'{base}/vaccinations', headers=h).get_json()
    assert {r['date_given'] for r in rows} == {'2026-12-13'}
    # قسم غير مسموح به للإضافة المتعددة.
    res = client.post(f'{base}/diseases/bulk', headers=h,
                      json={'items': [{'name': 'x'}]})
    assert res.status_code == 404


def test_medication_tracking_inside_pharmacy_old_link():
    app = (ROOT / 'src/App.jsx').read_text()
    assert '<Route path="/medications" element={<RoleRoute' in app
    assert "roles={['patient', 'doctor', 'pharmacy']}><PharmacyServicesPage />" in app
    pharmacy = (ROOT / 'src/pages/PharmacyServicesPage.jsx').read_text()
    assert 'data-medication-tracking-tab' in pharmacy
    assert "t('تذكير ومتابعة الأدوية')" in pharmacy
    assert '<MedicationTrackingPage embedded />' in pharmacy
    tracking = (ROOT / 'src/pages/MedicationTrackingPage.jsx').read_text()
    # بلا فقد وظيفة: إضافة واستيراد وإحصائيات وتذكير وتسجيل جرعات.
    for marker in ('handleAddMedication', 'handleImportFromPrescription',
                   'fetchStats', 'dueReminders', 'logMedication'):
        assert marker in tracking


def test_report_language_children_vaccines_bmi_dob():
    record = (ROOT / 'src/pages/MedicalRecordPage.jsx').read_text()
    assert 'ReportLanguageDialog' in record
    assert "data-report-lang=\"ar\"" in record
    assert "data-report-lang=\"en\"" in record
    assert 'loadTranslator' in record
    assert 'lang: reportLang' in record
    # تطعيمات التقرير للأطفال فقط.
    assert 'const isChild = age !== null && age < 18' in record
    assert '...(isChild ? [{ title: rt(' in record
    # BMI قيمة فقط، والميلاد معه السن بلا مربع عمر منفصل.
    assert "return b.bmi === null ? '—' : String(b.bmi)" in record
    assert "[rt('العمر')" not in record
    family = (ROOT / 'src/pages/FamilyHealthPage.jsx').read_text()
    assert 'ReportLanguageDialog' in family
    assert 'lang: reportLang' in family
    assert "m.bmi ? String(m.bmi) : '—'" in family
    assert "[rt('العمر')" not in family


def test_vaccination_selection_and_bulk_ui():
    for name in ('src/pages/MedicalRecordPage.jsx',
                 'src/pages/VaccinationPage.jsx'):
        src = (ROOT / name).read_text()
        assert 'data-select-all-vaccines' in src, name
        assert 'data-select-vaccine' in src, name
        assert 'data-register-selected-vaccines' in src, name
        assert 'data-confirm-register-selected' in src, name
        assert "t('تحديد الكل')" in src, name
        assert "'تاريخ التطعيم للكل'" in src, name
    record = (ROOT / 'src/pages/MedicalRecordPage.jsx').read_text()
    assert "api.post('/vaccinations/bulk'" in record
    assert "api.post('/medications/bulk'" in record
    assert "api.post('/lab-tests/bulk'" in record
    assert '/api/drugs/search' in record
    assert '/api/lab-tests/search' in record
    assert "t('إضافة أدوية متعددة')" in record
    assert "t('إضافة تحاليل متعددة')" in record
    assert "'قيمة النتيجة *'" in record


def test_vital_table_rowspan_and_12h():
    section = (ROOT / 'src/components/ReadingTable.jsx').read_text()
    assert 'rowSpan={g.readings.length}' in section
    assert 'formatTime12h(r.reading_time)' in section
    assert 'whitespace-nowrap' in section
    vitals = (ROOT / 'src/components/VitalSignsSection.jsx').read_text()
    for header in ("shortLabel: 'T'", "shortLabel: 'RR'", "shortLabel: 'HR'",
                   "shortLabel: 'BP'", "shortLabel: 'SPO2'", "shortLabel: 'RBS'"):
        assert header in vitals
    lib = (ROOT / 'src/lib/vitalSigns.js').read_text()
    assert "'AM'" in lib and "'PM'" in lib
    assert 'timeMinutes' in lib
    record = (ROOT / 'src/pages/MedicalRecordPage.jsx').read_text()
    assert 'rowSpan: g.readings.length' in record
    assert 'formatTime12h(r.reading_time)' in record
    print_doc = (ROOT / 'src/lib/printDocument.js').read_text()
    assert 'rowspan=' in print_doc
