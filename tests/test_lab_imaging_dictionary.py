"""قاموس تحاليل/أشعة: بحث/اختيار/تعليمات/أسعار/أسئلة/صبغة/صلاحيات."""
import hashlib
import io
import uuid
from datetime import datetime, timedelta

from werkzeug.security import generate_password_hash

from src.models.egypt_healthcare import HealthcareDirectoryRecord
from src.models.lab_imaging import (
    ExamAnswer, ImagingExam, LabTestCatalog)
from src.models.notification import Notification
from src.models.patient import Patient
from src.models.provider import ProviderRegistration
from src.models.user import User, db
from src.routes.auth import _issue_session
from src.services.lab_imaging import seed_catalog

PNG = (b'\x89PNG\r\n\x1a\n' + b'\x00' * 64)


class FakeStorage:
    is_configured = True

    def __init__(self):
        self.files = {}

    def upload_file(self, data, filename=None, content_type=None,
                    prefix='uploads'):
        key = f'{prefix}/{uuid.uuid4().hex}'
        sha = hashlib.sha256(data).hexdigest()
        self.files[key] = sha
        return {'key': key, 'size': len(data),
                'content_type': content_type, 'sha256': sha}

    def head_file(self, key):
        return {'size': 1, 'sha256': self.files.get(key),
                'content_type': 'image/png'}


def _user(user_type):
    user = User(email=f'li-{uuid.uuid4().hex}@test.com',
                password_hash=generate_password_hash('x'),
                user_type=user_type, is_active=True)
    db.session.add(user)
    db.session.flush()
    token, _ = _issue_session(user)
    return user, {'Authorization': f'Bearer {token}'}


def _patient():
    user, headers = _user('patient')
    patient = Patient(
        user_id=user.id, first_name='أحمد', last_name='اختبار',
        gender='male', national_id='2' + uuid.uuid4().hex[:13],
        phone='01000000001', email=user.email)
    db.session.add(patient)
    db.session.commit()
    return user, patient, headers


def _provider(user_type, provider_type, center_name):
    user, headers = _user(user_type)
    reg = ProviderRegistration(
        user_id=user.id, provider_type=provider_type,
        legal_name=center_name, license_number='L1', phone='010',
        address='عنوان', city='القاهرة', status='approved')
    db.session.add(reg)
    facility_type = ('Laboratory' if provider_type == 'lab'
                     else 'Radiology Center')
    if not HealthcareDirectoryRecord.query.filter_by(
            facility_type=facility_type, name_ar=center_name).first():
        db.session.add(HealthcareDirectoryRecord(
            facility_type=facility_type, name_ar=center_name,
            name_en=center_name, governorate='القاهرة',
            city='القاهرة'))
    db.session.commit()
    return user, reg, headers


def test_catalog_counts_and_search_arabic_english(client):
    seed_catalog()
    assert LabTestCatalog.query.count() >= 200
    assert ImagingExam.query.count() >= 80
    # لا تحضير/مدد مخترعة في البذر
    assert LabTestCatalog.query.filter(
        LabTestCatalog.preparation.isnot(None)).count() == 0
    assert ImagingExam.query.filter(
        ImagingExam.duration_minutes.isnot(None)).count() == 0
    ar = client.get('/api/lab-tests/search?q=صورة دم').get_json()['tests']
    assert ar and 'دم' in ar[0]['name_ar'] and len(ar) <= 20
    en = client.get(
        '/api/lab-tests/search?q=complete blood').get_json()['tests']
    assert en and 'blood' in en[0]['name_en'].lower()
    typo = client.get('/api/lab-tests/search?q=creatinin').get_json()
    assert typo['tests']  # خطأ إملائي يجد نتيجة قريبة
    img = client.get('/api/imaging/search?q=رنين').get_json()['exams']
    assert img and img[0]['modality'] == 'mri'
    img_en = client.get('/api/imaging/search?q=mri brain').get_json()
    assert img_en['exams']


def test_lab_price_permissions_and_offers(client):
    seed_catalog()
    test = LabTestCatalog.query.first()
    _, _, patient_headers = _patient()
    denied = client.post('/api/lab-tests/prices',
                         headers=patient_headers,
                         json={'test_id': test.id, 'price_egp': 100})
    assert denied.status_code == 403
    _, _, lab_headers = _provider('lab', 'lab', 'معمل القاموس')
    ok = client.post('/api/lab-tests/prices', headers=lab_headers,
                     json={'test_id': test.id, 'price_egp': 120,
                           'in_stock': True})
    assert ok.status_code == 200, ok.get_json()
    found = client.get(
        f"/api/lab-tests/search?q={test.name_en}").get_json()['tests']
    offers = [o for row in found for o in row['provider_offers']]
    assert any(o['price_egp'] == 120 for o in offers)


def test_lab_request_catalog_free_text_instructions(client, monkeypatch):
    seed_catalog()
    _, patient, headers = _patient()
    _, _, lab_headers = _provider('lab', 'lab', 'معمل التعليمات')
    test = LabTestCatalog.query.filter(
        LabTestCatalog.name_en.ilike('%creatinine%')).first()
    created = client.post('/api/lab-requests', headers=headers, json={
        'tests': [{'name': test.name_ar, 'category': test.category,
                   'test_id': test.id},
                  {'name': 'تحليل مكتوب حرًا', 'category': 'other'}],
        'lab_center_name': 'معمل التعليمات'})
    assert created.status_code == 201, created.get_json()
    req = created.get_json()
    assert req['catalog_test_id'] == test.id
    assert req['tests'][0]['test_id'] == test.id
    assert req['tests'][1]['name'] == 'تحليل مكتوب حرًا'

    # تعليمات نهائية نص + صورة، والأحدث وحده مع تاريخ
    fake = FakeStorage()
    monkeypatch.setattr(
        'src.services.storage_service.get_storage_service',
        lambda: fake)
    sent = client.post(
        f"/api/lab-requests/{req['id']}/instructions",
        headers=lab_headers,
        data={'text': 'صيام حسب تعليمات المعمل',
              'file': (io.BytesIO(PNG), 'prep.png')},
        content_type='multipart/form-data')
    assert sent.status_code == 201, sent.get_json()
    assert sent.get_json()['instruction']['document_id']
    sent2 = client.post(
        f"/api/lab-requests/{req['id']}/instructions",
        headers=lab_headers, data={'text': 'تعليمات محدثة من المعمل'},
        content_type='multipart/form-data')
    assert sent2.status_code == 201
    detail = client.get(f"/api/lab-requests/{req['id']}",
                        headers=headers).get_json()
    assert detail['final_instruction']['text'] == \
        'تعليمات محدثة من المعمل'
    assert len(detail['instruction_history']) == 2
    assert Notification.query.filter_by(
        user_id=patient.user_id, type='lab_request').count() >= 2

    # اعتماد بسعر مؤكد
    approved = client.put(f"/api/lab-requests/{req['id']}/approve",
                          headers=lab_headers,
                          json={'price_egp': 150})
    assert approved.status_code == 200, approved.get_json()
    assert approved.get_json()['confirmed_price_egp'] == 150


def _contrast_exam():
    seed_catalog()
    return ImagingExam.query.filter_by(
        modality='ct', uses_contrast=True).first()


def _answers_for(exam_id, overrides=None):
    from src.services.lab_imaging import questions_for
    answers = []
    for q in questions_for('imaging', exam_id):
        value = 'لا'
        if q.answer_type == 'text':
            value = 'لا أدوية'
        elif q.answer_type == 'number':
            value = '70'
        if overrides and q.question_ar in overrides:
            value = overrides[q.question_ar]
        answers.append({'question_id': q.id, 'answer': value})
    return answers


def test_contrast_questions_kidney_block_and_review(client, monkeypatch):
    exam = _contrast_exam()
    assert exam is not None
    _, patient, headers = _patient()
    _, _, center_headers = _provider(
        'radiology_center', 'radiology_center', 'مركز الصبغة')

    questions = client.get(
        f'/api/exam-questions?kind=imaging&exam_id={exam.id}'
    ).get_json()['questions']
    assert questions and all(q['protocol_ref'] for q in questions)
    assert any('وظائف' in q['question_ar'] or 'الكلى' in q['question_ar']
               for q in questions)
    assert any('لا ينطبق' in (q['options'] or []) for q in questions)

    # سؤال مطلوب بلا إجابة يمنع الإرسال
    missing = client.post('/api/radiology-requests', headers=headers,
                          json={'scan_type': 'ct',
                                'body_part': exam.body_part,
                                'exam_id': exam.id,
                                'radiology_center_name': 'مركز الصبغة',
                                'answers': []})
    assert missing.status_code == 400

    created = client.post('/api/radiology-requests', headers=headers,
                          json={'scan_type': 'ct',
                                'body_part': exam.body_part,
                                'exam_id': exam.id,
                                'radiology_center_name': 'مركز الصبغة',
                                'answers': _answers_for(exam.id)})
    assert created.status_code == 201, created.get_json()
    req = created.get_json()
    assert req['exam_id'] == exam.id and req['uses_contrast'] is True
    saved = ExamAnswer.query.filter_by(request_id=req['id']).all()
    assert saved and all(a.question_text_snapshot for a in saved)
    assert all(a.protocol_ref for a in saved)

    # لا تأكيد قبل نتيجة كلى معتمدة
    blocked = client.put(f"/api/radiology-requests/{req['id']}/approve",
                         headers=center_headers, json={})
    assert blocked.status_code == 409
    assert 'وظائف الكلى' in blocked.get_json()['message']

    fake = FakeStorage()
    monkeypatch.setattr(
        'src.services.storage_service.get_storage_service',
        lambda: fake)
    uploaded = client.post(
        f"/api/radiology-requests/{req['id']}/kidney-result",
        headers=headers,
        data={'file': (io.BytesIO(PNG), 'kidney.png'),
              'test_date': '2026-12-20'},
        content_type='multipart/form-data')
    assert uploaded.status_code == 201, uploaded.get_json()
    result_id = uploaded.get_json()['kidney_result']['id']

    # رفع وحده لا يكفي، ورفض بلا سبب مرفوض
    still = client.put(f"/api/radiology-requests/{req['id']}/approve",
                       headers=center_headers, json={})
    assert still.status_code == 409
    no_reason = client.put(
        f"/api/radiology-requests/{req['id']}/kidney-result/"
        f"{result_id}/review", headers=center_headers,
        json={'decision': 'rejected'})
    assert no_reason.status_code == 400
    # قبول بلا valid_until مرفوض (صلاحية بروتوكول المركز)
    no_valid = client.put(
        f"/api/radiology-requests/{req['id']}/kidney-result/"
        f"{result_id}/review", headers=center_headers,
        json={'decision': 'accepted'})
    assert no_valid.status_code == 400
    valid_until = (datetime.utcnow() + timedelta(days=30)).isoformat()
    accepted = client.put(
        f"/api/radiology-requests/{req['id']}/kidney-result/"
        f"{result_id}/review", headers=center_headers,
        json={'decision': 'accepted', 'valid_until': valid_until,
              'protocol_ref': 'مركز الصبغة', 'protocol_version': '1'})
    assert accepted.status_code == 200, accepted.get_json()
    approved = client.put(f"/api/radiology-requests/{req['id']}/approve",
                          headers=center_headers,
                          json={'price_egp': 900})
    assert approved.status_code == 200, approved.get_json()
    assert approved.get_json()['confirmed_price_egp'] == 900


def test_blocking_answer_center_review_and_privacy(client):
    exam = _contrast_exam()
    _, patient, headers = _patient()
    _, _, center_headers = _provider(
        'radiology_center', 'radiology_center', 'مركز المراجعة')
    _, _, other_headers = _patient()
    answers = _answers_for(
        exam.id, {'هل سبق أن حدثت لك حساسية من صبغة أشعة؟': 'نعم'})
    created = client.post('/api/radiology-requests', headers=headers,
                          json={'scan_type': 'ct',
                                'body_part': exam.body_part,
                                'exam_id': exam.id,
                                'radiology_center_name': 'مركز المراجعة',
                                'answers': answers})
    assert created.status_code == 201, created.get_json()
    req = created.get_json()
    assert req['review_state'] == 'needs_center_review'

    # مريض آخر لا يرى الطلب ولا إجاباته
    denied = client.get(f"/api/radiology-requests/{req['id']}",
                        headers=other_headers)
    assert denied.status_code == 403
    # مركز آخر لا يراجع
    _, _, stranger_headers = _provider(
        'radiology_center', 'radiology_center', 'مركز غريب')
    denied2 = client.put(
        f"/api/radiology-requests/{req['id']}/answers/review",
        headers=stranger_headers, json={'decision': 'accepted'})
    assert denied2.status_code == 403

    blocked = client.put(f"/api/radiology-requests/{req['id']}/approve",
                         headers=center_headers, json={})
    assert blocked.status_code == 409
    reviewed = client.put(
        f"/api/radiology-requests/{req['id']}/answers/review",
        headers=center_headers,
        json={'decision': 'accepted', 'note': 'راجعها المختص'})
    assert reviewed.status_code == 200, reviewed.get_json()
    detail = client.get(f"/api/radiology-requests/{req['id']}",
                        headers=headers).get_json()
    assert detail['review_state'] == 'none'
    assert any(a['review_status'] == 'accepted'
               for a in detail['exam_answers'])


def test_request_info_flow_and_imaging_price(client):
    seed_catalog()
    exam = ImagingExam.query.filter_by(modality='ultrasound').first()
    _, _, headers = _patient()
    _, _, center_headers = _provider(
        'radiology_center', 'radiology_center', 'مركز الاستكمال')
    priced = client.post('/api/imaging/prices', headers=center_headers,
                         json={'exam_id': exam.id, 'price_egp': 300,
                               'available': True})
    assert priced.status_code == 200, priced.get_json()
    created = client.post('/api/radiology-requests', headers=headers,
                          json={'scan_type': 'ultrasound',
                                'body_part': exam.body_part,
                                'exam_id': exam.id,
                                'radiology_center_name': 'مركز الاستكمال',
                                'answers': _answers_for(exam.id)})
    assert created.status_code == 201, created.get_json()
    req = created.get_json()
    info = client.post(f"/api/radiology-requests/{req['id']}/request-info",
                       headers=center_headers,
                       json={'note': 'ارفع الروشتة'})
    assert info.status_code == 200
    blocked = client.put(f"/api/radiology-requests/{req['id']}/approve",
                         headers=center_headers, json={})
    assert blocked.status_code == 409
    done = client.post(
        f"/api/radiology-requests/{req['id']}/complete-info",
        headers=headers)
    assert done.status_code == 200
    assert done.get_json()['review_state'] == 'needs_center_review'
