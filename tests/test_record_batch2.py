"""دفعة 4-9: ميلاد منفصل، أدوية بتذكير، فرد أسرة، كارت مرض، تحاليل."""
import uuid
from datetime import date, datetime, timedelta

from src.models.medical_record import LabTest
from src.models.terms import CURRENT_TERMS_VERSION
from src.models.medication import Medication
from src.models.patient import Patient
from src.models.user import db
from src.services.age import calc_age, parse_dob
from src.services.record_batch2 import ensure_batch2_columns


def _register(client, dob=None):
    email = f"b2{uuid.uuid4().hex[:8]}@example.org"
    body = {'first_name': 'أحمد', 'last_name': 'تجربة', 'email': email,
            'password': 'password123', 'phone': '01098765432',
            'gender': 'male', 'user_type': 'patient',
        'terms_version': CURRENT_TERMS_VERSION}
    if dob:
        body['date_of_birth'] = dob
    r = client.post('/api/auth/register', json=body)
    assert r.status_code in (200, 201), r.get_json()
    return {'Authorization': f"Bearer {r.get_json()['token']}"}, email


# ── 4) تاريخ الميلاد ─────────────────────────────────────────────────
def test_register_without_dob_has_no_age_zero(client):
    h, _ = _register(client)
    profile = client.get('/api/medical-record/patient-profile', headers=h).get_json()
    assert profile['date_of_birth'] is None
    assert profile['age'] is None
    assert profile['dob_needs_confirmation'] is True
    report = client.get('/api/medical-record/report', headers=h).get_json()
    assert report['patient']['age'] is None
    # تصحيح المستخدم يثبت ويزيل علامة التأكيد
    r = client.put('/api/medical-record/patient-vitals', headers=h,
                   json={'date_of_birth': '1990-05-01'})
    assert r.status_code == 200, r.get_json()
    profile = client.get('/api/medical-record/patient-profile', headers=h).get_json()
    assert profile['date_of_birth'] == '1990-05-01'
    assert profile['age'] == calc_age(date(1990, 5, 1))
    assert profile['dob_needs_confirmation'] is False


def test_register_invalid_or_future_dob_clear_error(client):
    for dob in ('2099-01-01', 'not-a-date', '1800-01-01'):
        email = f"b2{uuid.uuid4().hex[:8]}@example.org"
        r = client.post('/api/auth/register', json={
            'first_name': 'أ', 'last_name': 'ب', 'email': email,
            'password': 'password123', 'phone': '01098765432',
            'user_type': 'patient', 'terms_version': CURRENT_TERMS_VERSION, 'date_of_birth': dob})
        assert r.status_code == 400, (dob, r.get_json())
        assert 'ميلاد' in r.get_json()['message']


def test_parse_dob_empty_is_unknown_not_today():
    assert parse_dob('') == (None, None)
    assert parse_dob(None) == (None, None)
    assert calc_age(None) is None


def test_old_account_registration_day_dob_cleared_once(client, app):
    h, email = _register(client, dob='1990-05-01')
    with app.app_context():
        patient = Patient.query.filter_by(email=email).first()
        # محاكاة الحساب القديم: ميلاد = يوم الإنشاء وعلامة لم تُعالج
        patient.date_of_birth = patient.created_at.date()
        patient.dob_needs_confirmation = None
        db.session.commit()
        ensure_batch2_columns(force=True)
        db.session.expire_all()
        patient = Patient.query.filter_by(email=email).first()
        assert patient.date_of_birth is None
        assert patient.dob_needs_confirmation is True
        # مولود حقيقي أكّده المستخدم بعدها لا يُمسح في الإقلاع التالي
        patient.date_of_birth = date.today()
        patient.dob_needs_confirmation = False
        db.session.commit()
        ensure_batch2_columns(force=True)
        db.session.expire_all()
        assert Patient.query.filter_by(email=email).first().date_of_birth == date.today()


# ── 5) أدوية الملف + تذكير ────────────────────────────────────────────
def test_medication_full_fields_reminder_and_taken_missed(client):
    h, _ = _register(client, dob='1990-05-01')
    today = date.today().isoformat()
    r = client.post('/api/medical-record/medications', headers=h, json={
        'name': 'أوجمنتين', 'generic_name': 'أموكسيسيلين/كلافولانات',
        'strength': '625mg', 'form': 'tablet', 'route': 'بالفم',
        'dosage': 'قرص واحد كما وصف الطبيب', 'frequency': 'مرتين يوميًا',
        'prescriber_name': 'د. تجربة', 'start_date': today,
        'end_date': (date.today() + timedelta(days=6)).isoformat(),
        'reminder_enabled': True, 'schedule_times': ['08:00', '20:00']})
    assert r.status_code == 201, r.get_json()
    med = r.get_json()
    assert med['generic_name'] and med['strength'] == '625mg'
    assert med['route'] == 'بالفم' and med['prescriber_name']
    assert med['schedule_times'] == ['08:00', '20:00']
    assert med['reminder_enabled'] is True and med['status'] == 'active'
    # نفس الدواء ظاهر في صفحة المتابعة بنفس الجدول (مساران، سجل واحد)
    tracking = client.get('/api/medications?status=all', headers=h).get_json()
    same = [m for m in tracking['medications'] if m['id'] == med['id']]
    assert same and same[0]['schedule_times'] == ['08:00', '20:00']
    for status in ('taken', 'missed'):
        log = client.post(f"/api/medications/{med['id']}/log", headers=h,
                          json={'status': status})
        assert log.status_code == 201, log.get_json()


def test_medication_no_invented_dose_and_reminder_needs_time(client):
    h, _ = _register(client)
    r = client.post('/api/medical-record/medications', headers=h,
                    json={'name': 'دواء بلا جرعة معروفة'})
    assert r.status_code == 201, r.get_json()
    assert r.get_json()['dosage'] is None
    assert r.get_json()['frequency'] is None
    assert r.get_json()['reminder_enabled'] is False
    bad = client.post('/api/medical-record/medications', headers=h, json={
        'name': 'دواء', 'reminder_enabled': True, 'schedule_times': []})
    assert bad.status_code == 400 and 'تذكير' in bad.get_json()['message']
    bad_time = client.post('/api/medications', headers=h, json={
        'name': 'دواء', 'schedule_times': ['25:99']})
    assert bad_time.status_code == 400
    bad_dates = client.post('/api/medications', headers=h, json={
        'name': 'دواء', 'start_date': '2026-02-01', 'end_date': '2026-01-01'})
    assert bad_dates.status_code == 400


def test_medication_auto_stops_after_end_date(client, app):
    h, email = _register(client)
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    r = client.post('/api/medical-record/medications', headers=h, json={
        'name': 'دواء منتهٍ', 'dosage': 'قرص', 'frequency': 'مرة يوميًا',
        'start_date': (date.today() - timedelta(days=7)).isoformat(),
        'end_date': yesterday, 'reminder_enabled': True,
        'schedule_times': ['08:00']})
    med = r.get_json()
    assert med['status'] == 'completed' and med['is_active'] is False
    assert med['reminder_enabled'] is False
    log = client.post(f"/api/medications/{med['id']}/log", headers=h,
                      json={'status': 'taken'})
    assert log.status_code == 400
    due = client.get('/api/medications/due-reminders', headers=h).get_json()
    assert all(d['medication_id'] != med['id'] for d in due['due'])


def test_due_reminder_lists_dose_until_logged(client):
    # مرحلة تذكير الأدوية: القائمة للعرض داخل التطبيق بمعرّف الجرعة،
    # والإرسال الفعلي من مسار pg_cron لا من فتح الصفحة؛ تسجيل
    # الحالة يزيل الجرعة من المستحق.
    h, _ = _register(client)
    r = client.post('/api/medications', headers=h, json={
        'name': 'دواء تذكير', 'dosage': 'قرص', 'frequency': 'مرة يوميًا',
        'start_date': date.today().isoformat(),
        'schedule_times': ['00:01'], 'reminder_enabled': True,
        'timezone': 'Africa/Cairo'})
    assert r.status_code == 201, r.get_json()
    med_id = r.get_json()['medication']['id']
    first = client.get('/api/medications/due-reminders', headers=h).get_json()
    mine = [d for d in first['due'] if d['name'] == 'دواء تذكير']
    assert mine and mine[0]['dose_at'].endswith('Z')
    logged = client.post(f'/api/medications/{med_id}/log', headers=h,
                         json={'status': 'taken',
                               'dose_at': mine[0]['dose_at']})
    assert logged.status_code == 201, logged.get_json()
    second = client.get('/api/medications/due-reminders', headers=h).get_json()
    assert all(d['medication_id'] != med_id for d in second['due'])


# ── 6) فرد الأسرة ─────────────────────────────────────────────────────
def _family_group(client, h):
    r = client.post('/api/family/groups', headers=h, json={'name': 'أسرة تجربة'})
    assert r.status_code in (200, 201), r.get_json()
    return r.get_json()['group']['id']


def test_family_member_child_and_adult(client):
    h, _ = _register(client)
    gid = _family_group(client, h)
    child = client.post(f'/api/family/groups/{gid}/members', headers=h, json={
        'first_name': 'طفل', 'last_name': 'تجربة', 'relationship': 'ابن',
        'date_of_birth': date.today().replace(year=date.today().year - 5).isoformat(),
        'gender': 'male', 'height': 45, 'weight': 1.8})
    # طول/وزن رضيع/طفل صغير لا يرفضهما مدى البالغين
    assert child.status_code == 201, child.get_json()
    assert child.get_json()['member']['age'] == 5
    adult = client.post(f'/api/family/groups/{gid}/members', headers=h, json={
        'first_name': 'بالغ', 'last_name': 'تجربة', 'relationship': 'أخ',
        'date_of_birth': '1990-01-01', 'height': 170, 'weight': 70})
    assert adult.status_code == 201, adult.get_json()
    assert adult.get_json()['member']['age'] == calc_age(date(1990, 1, 1))


def test_family_member_errors_clear_and_nothing_saved(client):
    h, _ = _register(client)
    gid = _family_group(client, h)
    cases = [
        ({'first_name': '', 'last_name': 'ب', 'relationship': 'ابن'}, 'الاسم الأول'),
        ({'first_name': 'أ', 'last_name': 'ب', 'relationship': 'صديق'}, 'صلة'),
        ({'first_name': 'أ', 'last_name': 'ب', 'relationship': 'ابن',
          'date_of_birth': '2099-01-01'}, 'ميلاد'),
        ({'first_name': 'أ', 'last_name': 'ب', 'relationship': 'ابن',
          'phone': '123'}, 'هاتف'),
        ({'first_name': 'أ', 'last_name': 'ب', 'relationship': 'ابن',
          'height': 10}, 'طول'),
    ]
    for body, word in cases:
        r = client.post(f'/api/family/groups/{gid}/members', headers=h, json=body)
        assert r.status_code == 400, (body, r.get_json())
        assert word in r.get_json()['error']
    members = client.get(f'/api/family/groups/{gid}/members', headers=h).get_json()
    assert members['members'] == []
    # تعديل بتاريخ فاسد: خطأ واضح والقيمة القديمة باقية
    ok = client.post(f'/api/family/groups/{gid}/members', headers=h, json={
        'first_name': 'أ', 'last_name': 'ب', 'relationship': 'ابن',
        'date_of_birth': '2015-01-01'})
    mid = ok.get_json()['member']['id']
    bad = client.put(f'/api/family/members/{mid}', headers=h,
                     json={'date_of_birth': '2099-01-01'})
    assert bad.status_code == 400
    got = client.get(f'/api/family/members/{mid}', headers=h).get_json()
    assert got['member']['date_of_birth'] == '2015-01-01'


# ── 7) كارت مرض/مستشفى/ملخص علاج ─────────────────────────────────────
def test_disease_card_fields_persist_and_isolated(client):
    h, _ = _register(client)
    r = client.post('/api/medical-record/diseases', headers=h, json={
        'name': 'سكر', 'status': 'chronic', 'hospital': 'مستشفى تجربة',
        'treatment_summary': 'إنسولين ومتابعة دورية',
        'treating_doctor': 'د. تجربة', 'diagnosis_date': '2024-01-01'})
    assert r.status_code == 201, r.get_json()
    disease_id = r.get_json()['id']
    # يظهر بعد الحفظ مباشرة وفي الملخص السريري والتقرير (خروج ودخول = GET جديد)
    listed = client.get('/api/medical-record/diseases', headers=h).get_json()
    mine = [d for d in listed if d['id'] == disease_id][0]
    assert mine['hospital'] == 'مستشفى تجربة'
    assert mine['treatment_summary'] == 'إنسولين ومتابعة دورية'
    summary = client.get('/api/medical-record/clinical-summary', headers=h).get_json()
    assert summary['diseases'][0]['hospital'] == 'مستشفى تجربة'
    assert summary['diseases'][0]['treatment_summary']
    # مريض آخر لا يراه ولا يعدّله
    other, _ = _register(client)
    assert client.get('/api/medical-record/diseases', headers=other).get_json() == []
    put = client.put(f'/api/medical-record/diseases/{disease_id}',
                     headers=other, json={'hospital': 'غيره'})
    assert put.status_code == 404


# ── 9) حالات وتواريخ التحاليل ─────────────────────────────────────────
def test_lab_workflow_dates_history_permissions(client):
    h, _ = _register(client)
    r = client.post('/api/medical-record/lab-tests', headers=h, json={
        'test_name': 'CBC', 'workflow_status': 'pending',
        'requested_date': '2026-12-01'})
    assert r.status_code == 201, r.get_json()
    lab = r.get_json()
    assert lab['workflow_status'] == 'pending'
    assert lab['requested_date'] == '2026-12-01'
    assert lab['sample_date'] is None and lab['result_date'] is None
    assert lab['status_history'] and lab['status_history'][0]['changes']
    r = client.put(f"/api/medical-record/lab-tests/{lab['id']}", headers=h, json={
        'workflow_status': 'in_progress', 'sample_date': '2026-12-02'})
    assert r.status_code == 200, r.get_json()
    r = client.put(f"/api/medical-record/lab-tests/{lab['id']}", headers=h, json={
        'workflow_status': 'completed', 'result_date': '2026-12-03',
        'result_value': '13.5', 'unit': 'g/dL', 'status': 'normal'})
    assert r.status_code == 200, r.get_json()
    history = r.get_json()['status_history']
    assert len(history) == 3
    assert history[-1]['changes']['workflow_status'] == ['in_progress', 'completed']
    # تواريخ متناقضة وحالة غير صالحة ومكتمل بلا نتيجة: أخطاء واضحة
    bad = client.post('/api/medical-record/lab-tests', headers=h, json={
        'test_name': 'X', 'requested_date': '2026-12-05',
        'sample_date': '2026-12-01'})
    assert bad.status_code == 400 and 'عينة' in bad.get_json()['message']
    bad = client.post('/api/medical-record/lab-tests', headers=h, json={
        'test_name': 'X', 'workflow_status': 'done'})
    assert bad.status_code == 400
    bad = client.post('/api/medical-record/lab-tests', headers=h, json={
        'test_name': 'X', 'workflow_status': 'completed'})
    assert bad.status_code == 400
    # إلغاء ثم إعادة فتح مسجلة، ومريض آخر ممنوع
    r = client.post('/api/medical-record/lab-tests', headers=h, json={
        'test_name': 'سكر صائم', 'workflow_status': 'cancelled',
        'requested_date': '2026-12-01'})
    cancelled = r.get_json()
    assert cancelled['workflow_status'] == 'cancelled'
    other, _ = _register(client)
    assert client.get('/api/medical-record/lab-tests', headers=other).get_json() == []
    put = client.put(f"/api/medical-record/lab-tests/{cancelled['id']}",
                     headers=other, json={'workflow_status': 'pending'})
    assert put.status_code == 404
