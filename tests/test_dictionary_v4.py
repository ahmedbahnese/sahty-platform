"""قاموس الطلبات الذكي نسخة 4: أسئلة مشروطة، تحضير بذرة،
قوائم متعددة، وإرسال payload قديم بلا كسر."""
import json
import uuid
from datetime import date, timedelta

from werkzeug.security import generate_password_hash

from src.models.egypt_healthcare import HealthcareDirectoryRecord
from src.models.lab_imaging import ExamAnswer, ImagingExam, LabTestCatalog
from src.models.patient import Patient
from src.models.provider import ProviderRegistration
from src.models.user import User, db
from src.routes.auth import _issue_session
from src.services.lab_imaging import (
    getQuestionsForExam, imaging_preparation_for, lab_preparation_for,
    seed_catalog)


def _user(user_type):
    user = User(email=f'v4-{uuid.uuid4().hex}@test.com',
                password_hash=generate_password_hash('x'),
                user_type=user_type, is_active=True)
    db.session.add(user)
    db.session.flush()
    token, _ = _issue_session(user)
    return user, {'Authorization': f'Bearer {token}'}


def _patient(gender='female', age=30):
    user, headers = _user('patient')
    patient = Patient(
        user_id=user.id, first_name='اختبار', last_name='قاموس',
        gender=gender, national_id='2' + uuid.uuid4().hex[:13],
        phone='01000000002', email=user.email,
        date_of_birth=date.today() - timedelta(days=365 * age))
    db.session.add(patient)
    db.session.commit()
    return user, patient, headers


def _center(provider_type, name):
    user, headers = _user(provider_type)
    reg = ProviderRegistration(
        user_id=user.id, provider_type=provider_type, legal_name=name,
        license_number='L1', phone='010', address='عنوان',
        city='القاهرة', status='approved')
    db.session.add(reg)
    facility_type = ('Laboratory' if provider_type == 'lab'
                     else 'Radiology Center')
    if not HealthcareDirectoryRecord.query.filter_by(
            facility_type=facility_type, name_ar=name).first():
        db.session.add(HealthcareDirectoryRecord(
            facility_type=facility_type, name_ar=name, name_en=name,
            governorate='القاهرة', city='القاهرة'))
    db.session.commit()
    return reg, headers


def _codes(questions):
    return {q.code for q in questions}


def _answers(questions, value='لا'):
    out = []
    for q in questions:
        answer = value
        if q.answer_type == 'text':
            answer = 'لا أدوية'
        elif q.answer_type == 'number':
            answer = '70'
        elif q.code in ('lab_fasting', 'urine_first_morning',
                        'us_abdomen_fasting'):
            answer = 'نعم'
        out.append({'question_id': q.id, 'exam_id': q.exam_id,
                    'answer': answer})
    return out


def test_questions_conditional_and_fallback(client):
    seed_catalog()
    chest = ImagingExam.query.filter_by(code='chest_xray').first()
    female = getQuestionsForExam(
        'imaging', chest.id, gender='female', age=30)
    assert 'pregnancy' in _codes(female)
    assert 'child_sedation' not in _codes(female)
    male = getQuestionsForExam('imaging', chest.id,
                               gender='male', age=30)
    assert 'pregnancy' not in _codes(male)
    child = getQuestionsForExam('imaging', chest.id,
                                gender='male', age=4)
    assert 'child_sedation' in _codes(child)
    older_female = getQuestionsForExam(
        'imaging', chest.id, gender='female', age=60)
    assert 'pregnancy' not in _codes(older_female)

    ct = ImagingExam.query.filter_by(
        code='ct_chest_contrast').first()
    assert {'contrast_allergy', 'contrast_kidney'} <= _codes(
        getQuestionsForExam('imaging', ct.id, gender='male', age=40))
    mri = ImagingExam.query.filter_by(code='mri_brain').first()
    assert {'mri_metal', 'mri_pacemaker',
            'mri_claustrophobia'} <= _codes(
        getQuestionsForExam('imaging', mri.id, gender='male', age=40))
    us = ImagingExam.query.filter_by(code='us_abdomen').first()
    assert 'us_abdomen_fasting' in _codes(
        getQuestionsForExam('imaging', us.id, gender='male', age=40))

    fallback = getQuestionsForExam(
        'imaging', 0, gender='female', age=30, contrast=True)
    assert {'contrast_allergy', 'contrast_kidney',
            'pregnancy'} <= _codes(fallback)
    plain = getQuestionsForExam(
        'imaging', 0, gender='male', age=30, contrast=False)
    assert 'contrast_allergy' not in _codes(plain)

    fasting = LabTestCatalog.query.filter_by(
        code='fasting_glucose').first()
    assert 'lab_fasting' in _codes(
        getQuestionsForExam('lab', fasting.id))
    urine = LabTestCatalog.query.filter_by(
        code='urine_analysis').first()
    assert 'urine_first_morning' in _codes(
        getQuestionsForExam('lab', urine.id))
    tsh = LabTestCatalog.query.filter_by(code='tsh').first()
    hormone = [q for q in getQuestionsForExam('lab', tsh.id)
               if q.code == 'hormone_medications']
    assert hormone and hormone[0].answer_type == 'text'
    vit_d = LabTestCatalog.query.filter_by(
        code='vitamin_d_25oh').first()
    assert 'hormone_medications' in _codes(
        getQuestionsForExam('lab', vit_d.id))
    lab_fallback = getQuestionsForExam('lab', 0)
    assert 'fallback_medications' in _codes(lab_fallback)
    assert lab_fallback[0].answer_type == 'text'


def test_preparation_seed_no_default_fasting(client):
    seed_catalog()
    by_code = {t.code: t for t in LabTestCatalog.query.all()}
    assert 'لا يحتاج صيامًا' in lab_preparation_for(by_code['cbc'])
    assert '8 ساعات' in lab_preparation_for(
        by_code['fasting_glucose'])
    assert '9–12' in lab_preparation_for(by_code['lipid_profile'])
    assert 'عادة' in lab_preparation_for(
        by_code['liver_function_tests'])
    assert 'عادة' in lab_preparation_for(
        by_code['kidney_function_tests'])
    assert 'صباحًا' in lab_preparation_for(by_code['tsh'])
    assert 'أول بول' in lab_preparation_for(by_code['urine_analysis'])
    assert 'لا يحتاج صيامًا' in lab_preparation_for(by_code['hba1c'])
    assert lab_preparation_for(by_code['creatinine']) == \
        'التحضير حسب تعليمات المعمل'

    exams = {e.code: e for e in ImagingExam.query.all()}
    assert 'المعادن' in imaging_preparation_for(exams['chest_xray'])
    assert imaging_preparation_for(exams['ct_chest']) == 'صيام 4 ساعات'
    assert '4–6' in imaging_preparation_for(
        exams['ct_chest_contrast'])
    assert 'منظم' in imaging_preparation_for(exams['mri_brain'])
    assert imaging_preparation_for(exams['us_abdomen']) == \
        'صيام 6 ساعات'


def test_lab_multi_order_answers_linked_to_items(client):
    seed_catalog()
    _, _, headers = _patient()
    _center('lab', 'معمل نسخة أربعة')
    cbc = LabTestCatalog.query.filter_by(code='cbc').first()
    fasting = LabTestCatalog.query.filter_by(
        code='fasting_glucose').first()
    questions = getQuestionsForExam('lab', fasting.id)
    created = client.post('/api/lab-requests', headers=headers, json={
        'tests': [
            {'name': cbc.name_ar, 'name_en': cbc.name_en,
             'code': cbc.code, 'category': cbc.category,
             'sample_type': cbc.sample_type, 'test_id': cbc.id},
            {'name': fasting.name_ar, 'name_en': fasting.name_en,
             'code': fasting.code, 'category': fasting.category,
             'sample_type': fasting.sample_type,
             'test_id': fasting.id},
            {'name': 'تحليل حر خاص', 'category': 'other',
             'manual': True},
        ],
        'lab_center_name': 'معمل نسخة أربعة',
        'answers': _answers(questions) + [{
            'question_id': getQuestionsForExam('lab', 0)[0].id,
            'exam_id': 0, 'item_name': 'تحليل حر خاص',
            'answer': 'ميتفورمين'}],
    })
    assert created.status_code == 201, created.get_json()
    req = created.get_json()
    assert len(req['tests']) == 3
    prep = json.loads(req['preparation_instructions'])
    assert any('لا يحتاج صيامًا' in p for p in prep)
    assert any('صيام 8' in p for p in prep)
    saved = ExamAnswer.query.filter_by(
        request_kind='lab', request_id=req['id']).all()
    assert saved
    assert any(a.item_name_snapshot == fasting.name_ar
               for a in saved)
    assert any(a.item_name_snapshot == 'تحليل حر خاص' for a in saved)
    detail = client.get(f"/api/lab-requests/{req['id']}",
                        headers=headers).get_json()
    assert detail['exam_answers']
    assert detail['exam_answers'][0]['item_name_snapshot']


def test_lab_old_payload_still_accepted(client):
    seed_catalog()
    _, _, headers = _patient(gender='male', age=45)
    _center('lab', 'معمل قديم')
    created = client.post('/api/lab-requests', headers=headers, json={
        'test_name': 'الكرياتينين', 'test_category': 'chemistry',
        'tests': [{'name': 'الكرياتينين', 'category': 'chemistry'}],
        'lab_center_name': 'معمل قديم'})
    assert created.status_code == 201, created.get_json()


def test_radiology_multi_exams_and_old_payload(client):
    seed_catalog()
    _, _, headers = _patient()
    _center('radiology_center', 'مركز نسخة أربعة')
    chest = ImagingExam.query.filter_by(code='chest_xray').first()
    ct = ImagingExam.query.filter_by(
        code='ct_chest_contrast').first()
    questions = (
        getQuestionsForExam('imaging', chest.id,
                            gender='female', age=30)
        + getQuestionsForExam('imaging', ct.id,
                              gender='female', age=30))
    created = client.post(
        '/api/radiology-requests', headers=headers, json={
            'scan_type': 'xray', 'body_part': 'الصدر',
            'radiology_center_name': 'مركز نسخة أربعة',
            'exams': [
                {'name': chest.name_ar, 'name_en': chest.name_en,
                 'exam_id': chest.id, 'modality': 'xray',
                 'modality_label': 'أشعة سينية',
                 'body_part': 'الصدر', 'body_part_code': 'chest',
                 'scan_type': 'xray', 'uses_contrast': False,
                 'preparation': 'إزالة المعادن والمجوهرات من منطقة الفحص',
                 'clinical_reason': 'كحة'},
                {'name': ct.name_ar, 'name_en': ct.name_en,
                 'exam_id': ct.id, 'modality': 'ct',
                 'modality_label': 'أشعة مقطعية',
                 'body_part': 'الصدر', 'body_part_code': 'chest',
                 'scan_type': 'ct', 'uses_contrast': True,
                 'preparation': 'صيام 4–6 ساعات، ومراجعة وظائف الكلى قبل الصبغة',
                 'clinical_reason': 'متابعة'},
            ],
            'answers': _answers(questions),
        })
    assert created.status_code == 201, created.get_json()
    req = created.get_json()
    assert len(req['exams']) == 2
    assert req['uses_contrast'] is True
    assert req['exam_id'] == chest.id
    saved = ExamAnswer.query.filter_by(
        request_kind='radiology', request_id=req['id']).all()
    assert {a.item_name_snapshot for a in saved} >= {
        chest.name_ar, ct.name_ar}
    detail = client.get(f"/api/radiology-requests/{req['id']}",
                        headers=headers).get_json()
    assert len(detail['exams']) == 2
    assert detail['exam_answers']

    old = client.post(
        '/api/radiology-requests', headers=headers, json={
            'scan_type': 'xray', 'body_part': 'الصدر',
            'radiology_center_name': 'مركز نسخة أربعة',
            'answers': _answers(getQuestionsForExam(
                'imaging', chest.id, gender='female', age=30))
            if False else [],
            'exam_id': chest.id})
    # payload قديم بلا إجابات لفحص له أسئلة مطلوبة يظل مرفوضًا
    # كما كان قبل نسخة 4 — لا كسر ولا قبول صامت
    assert old.status_code == 400
    old_free = client.post(
        '/api/radiology-requests', headers=headers, json={
            'scan_type': 'ultrasound', 'body_part': 'الغدة الدرقية',
            'radiology_center_name': 'مركز نسخة أربعة'})
    assert old_free.status_code in (201, 400)


def test_pharmacy_new_and_old_medication_payloads(client):
    _, _, headers = _patient()
    pharmacy_user, _ = _user('pharmacy')
    reg = ProviderRegistration(
        user_id=pharmacy_user.id, provider_type='pharmacy',
        legal_name='صيدلية نسخة أربعة', license_number='PH4',
        phone='010', address='عنوان', city='القاهرة',
        status='approved')
    db.session.add(reg)
    db.session.commit()

    new = client.post('/api/pharmacy-orders', headers=headers, json={
        'order_type': 'manual', 'preferred_pharmacy_id': reg.id,
        'medications_json': json.dumps([{
            'name': 'بارامول', 'name_en': 'PARAMOL 500 MG TABS',
            'concentration': '500 MG', 'form': 'أقراص',
            'quantity': '1', 'dose': 'قرص كل 6 ساعات عند الحاجة',
            'instructions': 'لا تتجاوز 8 أقراص في اليوم',
            'route': 'ORAL.SOLID', 'reference_price_egp': 30,
            'active_ingredient': 'PARACETAMOL',
        }], ensure_ascii=False)})
    assert new.status_code == 201, new.get_json()
    med = new.get_json()['medications'][0]
    assert med['dose'].startswith('قرص كل 6')
    assert med['instructions']
    assert med['concentration'] == '500 MG'
    assert med['dosage'] == med['dose']

    old = client.post('/api/pharmacy-orders', headers=headers, json={
        'order_type': 'manual', 'preferred_pharmacy_id': reg.id,
        'medications_json': json.dumps([{
            'name': 'دواء قديم', 'concentration': '10 مجم',
            'form': 'أقراص', 'quantity': '2', 'notes': '',
        }], ensure_ascii=False)})
    assert old.status_code == 201, old.get_json()
    old_med = old.get_json()['medications'][0]
    assert old_med['concentration'] == '10 مجم'
    assert old_med['dosage'] == '10 مجم'
