"""دفعة سلامة المساعد 1: Medical Context + حساسية حتمية + شارة
ديناميكية + تفاعلات مصدرية + تلخيص تحاليل.

البيانات الإلزامية: حساسية بنسلين، ضغط، كونكور 5، سكر صائم 130،
سؤال «هل ينفع آخد أوجمنتين؟» + عزل مريض آخر.
"""
import os
import sys
import uuid
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import src.routes.ai as ai_routes
from src.models.ai_usage import AIDailyUsage
from src.models.medical_record import Disease, LabTest
from src.models.medication import Medication
from src.models.patient import Allergy, Patient
from src.models.user import User, db
from src.routes.auth import _issue_session
from src.services.ai_service import AIService
from src.services.drug_safety import check_drug_safety, split_components
from src.services.medical_context import (
    build_medical_context, lab_status, parse_reference_range,
    summarize_labs)


def _make_user():
    user = User(email=f'safety-{uuid.uuid4().hex}@test.com',
                password_hash='x', user_type='patient', is_active=True)
    db.session.add(user)
    db.session.flush()
    token, _session = _issue_session(user)
    db.session.commit()
    return user, {'Authorization': f'Bearer {token}'}


def _make_patient(user, **kw):
    patient = Patient(
        user_id=user.id, first_name='مريض', last_name='اختبار',
        date_of_birth=date(1990, 1, 1), gender='male',
        national_id=f'8{uuid.uuid4().int % 10**13:013d}',
        phone='01000000000', email=user.email, **kw)
    db.session.add(patient)
    db.session.commit()
    return patient


def _seed_mandatory(patient):
    db.session.add(Allergy(patient_id=patient.id, allergen='بنسلين'))
    db.session.add(Disease(patient_id=patient.id, name='ارتفاع ضغط الدم',
                           status='active'))
    db.session.add(Medication(patient_id=patient.id, name='كونكور',
                              dosage='5', frequency='يومياً',
                              start_date=date.today(), is_active=True))
    db.session.add(LabTest(patient_id=patient.id, test_name='سكر صائم',
                           result_value='110', unit='mg/dL',
                           reference_range='70-100',
                           test_date=date(2026, 11, 1), status='abnormal'))
    db.session.add(LabTest(patient_id=patient.id, test_name='سكر صائم',
                           result_value='130', unit='mg/dL',
                           reference_range='70-100',
                           test_date=date(2026, 12, 1), status='abnormal'))
    db.session.commit()


def _chat_used(user):
    row = AIDailyUsage.query.filter_by(user_id=user.id).order_by(
        AIDailyUsage.id.desc()).first()
    return row.chat_count if row else 0


class _ExplodingService:
    """النموذج ممنوع في المسارات الحتمية — أي استدعاء فشل اختبار."""

    def voice_assistant(self, *a, **kw):
        raise AssertionError('model must not be called')

    def build_medical_context(self, *a, **kw):
        raise AssertionError('not used in deterministic path')


# ── حماية الحساسية الحتمية + العزل ───────────────────────
def test_penicillin_guard_mandatory_data_no_model_no_quota(client, monkeypatch):
    user, headers = _make_user()
    patient = _make_patient(user)
    _seed_mandatory(patient)
    monkeypatch.setattr(ai_routes, 'get_ai_service',
                        lambda: _ExplodingService())
    r = client.post('/api/ai/voice-assistant', headers=headers,
                    json={'message': 'هل ينفع آخد أوجمنتين؟', 'history': []})
    assert r.status_code == 200
    body = r.get_json()
    assert body['success'] is True
    text = body['response']
    assert 'مسجل عندك حساسية من «بنسلين»' in text
    assert 'عائلة البنسلين' in text
    assert 'لا تتناوله دون تقييم طبي' in text
    assert 'طبيعة التفاعل غير مسجلة' in text  # سؤال عن التفاعل
    assert 'آمن' not in text.replace('لا أستطيع طمأنتك بأن تناوله آمن', '')
    assert body['record_state'] == 'used'
    assert body['record_grounded'] is True
    assert [s['key'] for s in body['record_sections']] == ['allergies']
    assert _chat_used(user) == 0  # قبل الحصة


def test_penicillin_guard_isolation_other_patient(client, monkeypatch):
    # مريض آخر عنده حساسية بنسلين — لا تؤثر على هذا المستخدم إطلاقًا.
    other_user, _ = _make_user()
    other = _make_patient(other_user)
    _seed_mandatory(other)
    user, headers = _make_user()
    _make_patient(user)  # ملف فارغ بلا حساسية

    class _Fake:
        def voice_assistant(self, message, context, history=None,
                            record_context=None):
            assert 'بنسلين' not in (record_context or '')
            assert 'كونكور' not in (record_context or '')
            return {'success': True, 'response': 'رد عام'}

    monkeypatch.setattr(ai_routes, 'get_ai_service', lambda: _Fake())
    r = client.post('/api/ai/voice-assistant', headers=headers,
                    json={'message': 'هل ينفع آخد أوجمنتين؟', 'history': []})
    body = r.get_json()
    assert body['response'] == 'رد عام'
    assert body.get('allergy_guard') is not True
    # ملف فارغ: لا شارة «مبني على ملفك» أبدًا
    assert body['record_state'] == 'empty'
    assert body['record_grounded'] is False
    assert body['record_sections'] == []


def test_guest_badge_none_and_greeting_not_requested(client, monkeypatch):
    class _Fake:
        def voice_assistant(self, message, context, history=None,
                            record_context=None):
            assert record_context is None
            return {'success': True, 'response': 'رد عام'}

    monkeypatch.setattr(ai_routes, 'get_ai_service', lambda: _Fake())
    r = client.post('/api/ai/voice-assistant',
                    json={'message': 'ما هو الصداع؟', 'history': []})
    body = r.get_json()
    assert body['record_state'] == 'none'
    assert body['record_grounded'] is False
    r = client.post('/api/ai/voice-assistant',
                    json={'message': 'ازيك', 'history': []})
    assert r.get_json()['record_state'] == 'not_requested'


# ── Medical Context: اختيار أقسام وحد أدنى وسقوف ─────────
def _summary():
    return {
        'patient': {'blood_type': 'O+', 'height': 170, 'weight': 85,
                    'bmi': 29.4, 'bmi_category': 'زيادة الوزن'},
        'allergies': [{'allergen': 'بنسلين', 'severity': 'severe',
                       'reaction': 'طفح'}],
        'diseases': [{'name': 'ارتفاع ضغط الدم', 'status': 'active'}],
        'medications': [{'name': 'كونكور', 'dosage': '5', 'is_active': True}],
        'lab_tests': [{'test_name': 'سكر صائم', 'result_value': '130',
                       'unit': 'mg/dL', 'reference_range': '70-100',
                       'test_date': '2026-12-01', 'status': 'abnormal'}],
        'radiology': [{'scan_type': 'xray', 'body_part': 'صدر',
                       'scan_date': '2026-10-01', 'impression': 'طبيعي'}],
        'surgeries': [{'name': 'استئصال الزائدة',
                       'surgery_date': '2020-05-01'}],
        'vaccinations': [],
        'vitals': [{'reading_date': '2026-12-20',
                    'blood_pressure': '130/85', 'heart_rate': '72'}],
        'visits': [{'visit_date': '2026-12-10', 'provider': 'قلب',
                    'reason': 'متابعة'}],
        'medical_history': {
            'family_history': [{'disease': 'سكري', 'relation': 'الأب'}],
            'genetic_conditions': 'لا يوجد',
            'smoking_status': 'former', 'smoking_years': 5},
    }


def test_context_intent_selection_and_safety_minimum():
    ctx = build_medical_context(_summary(), message='عندي صداع النهاردة')
    keys = [s['key'] for s in ctx['sections_used']]
    assert keys == ['allergies', 'diseases', 'medications']
    assert 'سكر صائم' not in ctx['text']  # تحاليل غير ذات صلة لا تُرسل
    assert 'استئصال الزائدة' not in ctx['text']
    assert '[مسجل]' in ctx['text']
    assert 'تغلب' in ctx['text'] and 'غير موثق' in ctx['text']
    assert ctx['state'] == 'used'


def test_context_relevant_sections_and_family_only_when_asked():
    ctx = build_medical_context(
        _summary(), message='لخص تحاليلي وعملياتي وعلاماتي الحيوية وزياراتي',
        family_members=[{'full_name': 'ابن', 'relationship': 'ابن'}])
    keys = [s['key'] for s in ctx['sections_used']]
    for key in ('labs', 'surgeries', 'vitals', 'visits'):
        assert key in keys
    assert 'family_members' not in keys  # لم يسأل عن الأسرة
    assert 'ابن' not in ctx['text']
    ctx2 = build_medical_context(
        _summary(), message='مين في أسرتي؟',
        family_members=[{'full_name': 'ابن', 'relationship': 'ابن'}])
    assert 'family_members' in [s['key'] for s in ctx2['sections_used']]


def test_context_empty_section_explicit_and_partial_and_caps():
    summary = _summary()
    summary['vaccinations'] = []
    summary['medications'] = [
        {'name': f'دواء{i}', 'is_active': True} for i in range(13)]
    ctx = build_medical_context(summary, message='تطعيماتي وأدويتي')
    assert 'قسم فارغ' in ctx['text']
    assert 'يوجد 3 إضافيًا' in ctx['text']
    assert ctx['state'] == 'partial'
    assert 'لا أدوية' not in ctx['text'] or 'لا توجد أدوية نشطة مسجلة' in ctx['text']


def test_context_body_bmi_and_family_history():
    ctx = build_medical_context(
        _summary(), message='وزني ومؤشر كتلة جسمي والتاريخ العائلي والتدخين')
    assert 'BMI: 29.4' in ctx['text']
    assert 'فصيلة الدم: O+' in ctx['text']
    assert 'سكري' in ctx['text'] and 'التدخين: former' in ctx['text']


# ── تلخيص تحاليل ─────────────────────────────────────────
def test_lab_summary_mandatory_fasting_glucose(client, monkeypatch):
    user, headers = _make_user()
    patient = _make_patient(user)
    _seed_mandatory(patient)
    monkeypatch.setattr(ai_routes, 'get_ai_service',
                        lambda: _ExplodingService())
    r = client.post('/api/ai/voice-assistant', headers=headers,
                    json={'message': 'لخّص تحاليلي', 'history': []})
    body = r.get_json()
    text = body['response']
    assert 'سكر صائم' in text and '130 mg/dL' in text
    assert '70-100' in text  # اقتباس حرفي للمدى
    assert 'أعلى من المدى المرجعي' in text
    assert '110 mg/dL' in text and 'ارتفع بمقدار 20' in text
    assert body['record_state'] == 'used'
    assert _chat_used(user) == 0


def test_lab_range_parser_and_statuses():
    assert parse_reference_range('< 100') == (None, 100.0, True, False)
    assert parse_reference_range('≤100')[3] is True
    assert parse_reference_range('> 40')[0] == 40.0
    assert parse_reference_range('≥ 40')[2] is True
    assert lab_status({'result_value': '130', 'reference_range': '<100',
                       'status': 'normal'})[0] == 'abnormal'
    assert lab_status({'result_value': '100', 'reference_range': '<100',
                       'status': 'normal'})[0] == 'abnormal'
    assert lab_status({'result_value': '100', 'reference_range': '≤100',
                       'status': 'normal'})[0] == 'normal'
    assert lab_status({'result_value': '', 'reference_range': '70-100',
                       'status': 'normal'}) == ('missing', 'قيمة غير مدخلة')
    assert lab_status({'result_value': '5', 'reference_range': 'طبيعي',
                       'status': 'critical'})[0] == 'critical'


def test_lab_summary_empty_dates_last_and_missing_value():
    lines, total, shown = summarize_labs([
        {'test_name': 'أ', 'result_value': None, 'reference_range': '1-2',
         'test_date': None, 'status': 'normal'},
        {'test_name': 'ب', 'result_value': '3', 'reference_range': '1-2',
         'test_date': '2026-01-01', 'status': 'critical'},
    ])
    assert total == 2
    assert 'ب:' in lines[0] and 'حرج' in lines[0]
    assert 'قيمة غير مدخلة' in lines[1]


# ── تفاعلات مصدرية بمصادر مُحاكاة ────────────────────────
_EGYPT_CSV = (
    'commercial_name_en,commercial_name_ar,scientific_name,manufacturer,'
    'drug_class,route\n'
    'Augmentin,أوجمنتين,amoxicillin + clavulanic acid,X,antibiotic,oral\n'
    'Congestal,كونجستال,paracetamol + pseudoephedrine + chlorpheniramine,'
    'Y,cold,oral\n'
    'Panadol,بانادول,paracetamol,Z,analgesic,oral\n'
)


def _no_openfda(name):
    return {'found': False, 'query': name}


def test_drug_augmentin_congestal_components_sourced():
    check = check_drug_safety(
        ['Augmentin', 'Congestal'], egypt_csv_text=_EGYPT_CSV,
        openfda_lookup=_no_openfda)
    assert check['complete'] is True
    by_input = {d['input']: d for d in check['resolved']}
    assert [c['name'] for c in by_input['Augmentin']['components']] == [
        'amoxicillin', 'clavulanic acid']
    assert 'paracetamol' in [
        c['name'] for c in by_input['Congestal']['components']]
    assert all(c['source'] for d in check['resolved']
               for c in d['components'])


def test_drug_congestal_panadol_duplicate_paracetamol():
    check = check_drug_safety(
        ['Congestal', 'Panadol'], egypt_csv_text=_EGYPT_CSV,
        openfda_lookup=_no_openfda)
    dup = [f for f in check['findings']
           if f['type'] == 'duplicate_ingredient']
    assert dup and dup[0]['ingredient'] == 'paracetamol'
    assert set(dup[0]['drugs']) == {'Congestal', 'Panadol'}
    # acetaminophen = paracetamol
    assert split_components('acetaminophen 500 mg') == ['paracetamol']


def test_drug_penicillin_allergy_augmentin():
    check = check_drug_safety(
        ['Augmentin'], allergies=['بنسلين'], egypt_csv_text=_EGYPT_CSV,
        openfda_lookup=_no_openfda)
    hits = [f for f in check['findings'] if f['type'] == 'allergy_conflict']
    assert hits and hits[0]['family'] == 'penicillin'
    assert 'amoxicillin' in hits[0]['ingredients']


def test_drug_unknown_name_incomplete_no_safety_verdict(monkeypatch):
    def exploding_complete(self, *a, **kw):
        raise AssertionError('model must not explain unresolved check')

    monkeypatch.setattr(AIService, '_chat_complete', exploding_complete)
    result = AIService().check_drug_interactions(
        ['دواءمجهول123', 'Panadol'], egypt_csv_text=_EGYPT_CSV,
        openfda_lookup=_no_openfda)
    assert result['success'] is True
    assert result['complete'] is False
    assert result['unresolved'] == ['دواءمجهول123']
    assert 'فحص غير مكتمل' in result['analysis']
    assert 'آمن' not in result['analysis']
    assert 'لا نخترع مكوناته' in result['analysis']


def test_drug_model_explains_only_deterministic(monkeypatch):
    seen = {}

    def fake_complete(self, kind, messages, providers=None, task=None, **kw):
        seen['prompt'] = messages[0]['content'] + messages[1]['content']
        return 'شرح مبسط من النموذج'

    monkeypatch.setattr(AIService, '_chat_complete', fake_complete)
    result = AIService().check_drug_interactions(
        ['Congestal', 'Panadol'], egypt_csv_text=_EGYPT_CSV,
        openfda_lookup=_no_openfda)
    assert result['complete'] is True
    assert 'تكرار مادة فعالة' in result['analysis']  # الحتمي أولاً
    assert 'شرح مبسط من النموذج' in result['analysis']
    assert 'ممنوع اقتراح إيقاف' in seen['prompt']
    assert 'ليس قاعدة تفاعلات شاملة' in result['disclaimer']
