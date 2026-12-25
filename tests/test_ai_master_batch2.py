"""دفعة 2 من MASTER ORDER صحتي AI.

يثبت: لوحة إدارة AI (أدمن فقط، بلا قيمة مفتاح، أرقام مقاسة و«غير
مقاس»)، مساعد الطبيب (موعد غير ملغي فقط، سياق بلا بيانات تعريفية،
قرار قبول/تعديل/رفض محفوظ ومعزول)، سجل محادثات اختياري (افتراضياً
لا حفظ، لا ضيف، وصحة نفسية بموافقة صريحة فقط (مرحلة 3)، عزل وحذف)، معلومات دواء openFDA
(تحذيرات/موانع باستشهاد، بلا جرعات، لا نتيجة صريحة)، وقاعدة معرفة
روابط موثقة مع تصريح أن RAG الكامل غير منفذ.
"""
import os
import sys
import uuid
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import src.routes.ai as ai_routes
from src.models.ai_ops import (
    AIConversation, AIMessage, AIModelRun, AIReviewRecord, AISafetyEvent,
    MedicalKnowledgeSource)
from src.models.ai_usage import AIDailyUsage
from src.models.appointment import Appointment
from src.models.doctor import Doctor
from src.models.patient import Patient
from src.models.user import User, db
from src.routes.auth import _issue_session
from src.services.ai_knowledge import (
    DrugInfoError, lookup_drug_info, seed_knowledge_sources)
from src.services.ai_service import AIService


def _make_user(user_type='patient'):
    user = User(
        email=f'batch2-{uuid.uuid4().hex}@test.com',
        password_hash='x', user_type=user_type, is_active=True)
    db.session.add(user)
    db.session.flush()
    token, _session = _issue_session(user)
    db.session.commit()
    return user, {'Authorization': f'Bearer {token}'}


def _make_patient(user, first_name='مريض'):
    patient = Patient(
        user_id=user.id, first_name=first_name, last_name='اختبار',
        date_of_birth=date(1990, 1, 1), gender='male',
        national_id=f'9{uuid.uuid4().int % 10**13:013d}',
        phone='01099998888', email=user.email, blood_type='O+')
    db.session.add(patient)
    db.session.commit()
    return patient


def _make_doctor(user):
    doctor = Doctor(
        user_id=user.id, first_name='طبيب', last_name='اختبار',
        phone='01000000001', email=user.email,
        license_number=f'LIC-{uuid.uuid4().hex[:12]}',
        specialization='باطنة', is_verified=True, is_active=True)
    db.session.add(doctor)
    db.session.commit()
    return doctor


def _appointment(patient, doctor, status='scheduled'):
    appt = Appointment(
        patient_id=patient.id, doctor_id=doctor.id,
        appointment_date=datetime.utcnow() + timedelta(days=1),
        appointment_type='in_person', status=status)
    db.session.add(appt)
    db.session.commit()
    return appt


# ── 1) لوحة إدارة AI ─────────────────────────────────
def test_admin_ai_overview_admin_only(client):
    _user, headers = _make_user('patient')
    assert client.get('/api/admin/ai/overview', headers=headers).status_code == 403
    assert client.get('/api/admin/ai/overview').status_code == 401


def test_admin_ai_overview_measured_and_no_secrets(client, monkeypatch):
    monkeypatch.setenv('GEMINI_API_KEY', 'super-secret-key-value')
    task = f'batch2_{uuid.uuid4().hex[:8]}'
    db.session.add(AIModelRun(
        task=task, provider='gemini', model='gemini-3.6-flash',
        success=True, latency_ms=100))
    db.session.add(AIModelRun(
        task=task, provider='gemini', model='gemini-3.6-flash',
        success=False, latency_ms=300, error_code='rate_limit'))
    db.session.add(AIModelRun(
        task=task, provider='gemini', model='gemini-3.6-flash',
        success=True, latency_ms=9999,
        created_at=datetime.utcnow() - timedelta(days=30)))
    db.session.add(AISafetyEvent(event_type='emergency'))
    usage_user, _headers = _make_user('patient')
    db.session.add(AIDailyUsage(
        user_id=usage_user.id, usage_date=date.today(),
        chat_count=3, image_count=1, symptom_count=2, mental_count=4))
    db.session.add(AIDailyUsage(
        guest_key='ip:203.0.113.77', usage_date=date.today(), chat_count=5))
    db.session.commit()

    _admin, headers = _make_user('admin')
    response = client.get('/api/admin/ai/overview', headers=headers)
    assert response.status_code == 200
    body = response.get_json()
    assert 'super-secret-key-value' not in response.get_data(as_text=True)
    assert '203.0.113.77' not in response.get_data(as_text=True)
    gemini = next(e for e in body['engines']
                  if e['provider'] == 'gemini' and e['kind'] == 'chat')
    assert gemini['key_configured'] is True
    assert gemini['cost'] == 'غير مقاس'
    grouped = next(r for r in body['runs']['by_provider_task']
                   if r['task'] == task)
    # آخر 7 أيام فقط: التشغيل القديم (30 يوماً) خارج الحساب.
    assert (grouped['total'], grouped['success'], grouped['failure']) == (2, 1, 1)
    assert grouped['avg_latency_ms'] == 200.0
    assert body['safety_events']['by_type']['emergency'] >= 1
    assert body['quota_usage']['totals']['chat'] >= 8
    assert body['quota_usage']['active_users'] >= 1
    assert body['quota_usage']['guest_rows'] >= 1
    assert 'user_id' not in str(body['quota_usage'])
    assert 'guest_key' not in str(body['quota_usage'])


# ── 2) مساعد الطبيب ──────────────────────────────────
class _FakeDoctorService:
    def __init__(self):
        self.context = None
        self.symptoms = None
        self._real = AIService()

    def build_record_context(self, summary):
        return self._real.build_record_context(summary)

    def doctor_assistant(self, record_context, symptoms=''):
        self.context = record_context
        self.symptoms = symptoms
        return {
            'success': True,
            'summary': 'ملخص ملف تجريبي',
            'differential': [{
                'condition': 'احتمال أول', 'supporting': 'يؤيده كذا',
                'against': 'يعارضه كذا', 'suggested_tests': 'تحليل كذا'}],
            'red_flags': ['علامة خطر'],
            'missing_info': ['معلومة ناقصة'],
            'disclaimer': 'القرار النهائي للطبيب المعالج وحده',
        }


def test_doctor_assistant_access_and_decision(client, monkeypatch):
    fake = _FakeDoctorService()
    monkeypatch.setattr(ai_routes, 'get_ai_service', lambda: fake)

    patient_user, patient_headers = _make_user('patient')
    patient = _make_patient(patient_user, first_name='اسمسرّي')
    doctor_user, doctor_headers = _make_user('doctor')
    doctor = _make_doctor(doctor_user)
    url = f'/api/ai/doctor/patients/{patient.id}/assistant'

    # مريض لا يستخدم مساعد الطبيب، وطبيب بلا موعد مرفوض.
    assert client.post(url, json={}, headers=patient_headers).status_code == 403
    assert client.post(url, json={}, headers=doctor_headers).status_code == 403
    # موعد ملغي وحده لا يكفي.
    _appointment(patient, doctor, status='cancelled')
    assert client.post(url, json={}, headers=doctor_headers).status_code == 403
    # موعد غير ملغي يفتح المساعد.
    _appointment(patient, doctor, status='scheduled')
    response = client.post(
        url, json={'symptoms': 'صداع منذ يومين'}, headers=doctor_headers)
    assert response.status_code == 200
    body = response.get_json()
    assert body['summary'] == 'ملخص ملف تجريبي'
    assert body['differential'][0]['condition'] == 'احتمال أول'
    assert 'القرار النهائي للطبيب' in body['disclaimer']
    # السياق المرسل للنموذج بلا بيانات تعريفية.
    assert 'اسمسرّي' not in fake.context
    assert patient.national_id not in fake.context
    assert patient.phone not in fake.context
    assert patient.email not in fake.context

    record_id = body['review_record_id']
    assert record_id
    record = db.session.get(AIReviewRecord, record_id)
    assert record.decision == 'pending'
    assert record.doctor_id == doctor.id and record.patient_id == patient.id

    # طبيب آخر لا يرى السجل ولا يقرر عليه.
    other_user, other_headers = _make_user('doctor')
    _make_doctor(other_user)
    assert client.patch(
        f'/api/ai/doctor/review-records/{record_id}',
        json={'decision': 'accepted'}, headers=other_headers).status_code == 404
    # تعديل بلا نص مرفوض، ثم تعديل بنص يُحفظ، ولا قرار ثانٍ.
    assert client.patch(
        f'/api/ai/doctor/review-records/{record_id}',
        json={'decision': 'edited'}, headers=doctor_headers).status_code == 400
    decided = client.patch(
        f'/api/ai/doctor/review-records/{record_id}',
        json={'decision': 'edited', 'edited_text': 'نص الطبيب المعدل'},
        headers=doctor_headers)
    assert decided.status_code == 200
    assert decided.get_json()['review_record']['decision'] == 'edited'
    assert decided.get_json()['review_record']['edited_text'] == 'نص الطبيب المعدل'
    assert client.patch(
        f'/api/ai/doctor/review-records/{record_id}',
        json={'decision': 'accepted'}, headers=doctor_headers).status_code == 409
    # قائمة سجلات الطبيب لهذا المريض.
    listed = client.get(
        f'/api/ai/doctor/patients/{patient.id}/review-records',
        headers=doctor_headers)
    assert listed.status_code == 200
    assert any(r['id'] == record_id
               for r in listed.get_json()['review_records'])


def test_doctor_assistant_accept_and_reject(client, monkeypatch):
    fake = _FakeDoctorService()
    monkeypatch.setattr(ai_routes, 'get_ai_service', lambda: fake)
    patient_user, _ph = _make_user('patient')
    patient = _make_patient(patient_user)
    doctor_user, doctor_headers = _make_user('doctor')
    doctor = _make_doctor(doctor_user)
    _appointment(patient, doctor, status='completed')
    for decision in ('accepted', 'rejected'):
        body = client.post(
            f'/api/ai/doctor/patients/{patient.id}/assistant',
            json={}, headers=doctor_headers).get_json()
        response = client.patch(
            f"/api/ai/doctor/review-records/{body['review_record_id']}",
            json={'decision': decision}, headers=doctor_headers)
        assert response.status_code == 200
        assert response.get_json()['review_record']['decision'] == decision


# ── 3) سجل المحادثات الاختياري ───────────────────────
def test_conversations_opt_in_isolation_and_delete(client):
    user, headers = _make_user('patient')
    other, other_headers = _make_user('patient')
    payload = {'messages': [
        {'role': 'user', 'content': 'عندي صداع'},
        {'role': 'assistant', 'content': 'رد المساعد'}]}

    # ضيف لا يحفظ، وصحة نفسية لا تُحفظ حتى لمسجل.
    assert client.post('/api/ai/conversations', json=payload).status_code == 401
    assert client.post(
        '/api/ai/conversations', json={**payload, 'kind': 'mental'},
        headers=headers).status_code == 400

    created = client.post('/api/ai/conversations', json=payload, headers=headers)
    assert created.status_code == 201
    conversation_id = created.get_json()['conversation']['id']

    listed = client.get('/api/ai/conversations', headers=headers).get_json()
    assert any(c['id'] == conversation_id and c['message_count'] == 2
               for c in listed['conversations'])
    # عزل: مستخدم آخر لا يرى ولا يحذف.
    assert client.get(f'/api/ai/conversations/{conversation_id}',
                      headers=other_headers).status_code == 404
    assert client.delete(f'/api/ai/conversations/{conversation_id}',
                         headers=other_headers).status_code == 404

    fetched = client.get(f'/api/ai/conversations/{conversation_id}',
                         headers=headers).get_json()
    assert [m['content'] for m in fetched['messages']] == [
        'عندي صداع', 'رد المساعد']

    appended = client.post(
        f'/api/ai/conversations/{conversation_id}/messages',
        json={'messages': [{'role': 'user', 'content': 'سؤال ثانٍ'}]},
        headers=headers)
    assert appended.get_json()['conversation']['message_count'] == 3

    assert client.delete(f'/api/ai/conversations/{conversation_id}',
                         headers=headers).status_code == 200
    assert client.get(f'/api/ai/conversations/{conversation_id}',
                      headers=headers).status_code == 404
    assert AIMessage.query.filter_by(
        conversation_id=conversation_id).count() == 0


def test_chat_saves_only_on_explicit_opt_in(client):
    user, headers = _make_user('patient')
    before = AIConversation.query.filter_by(user_id=user.id).count()
    # افتراضياً لا حفظ.
    response = client.post(
        '/api/ai/voice-assistant', json={'message': 'ازيك'}, headers=headers)
    assert response.status_code == 200
    assert AIConversation.query.filter_by(user_id=user.id).count() == before
    # اختيار صريح يحفظ الرسالة والرد.
    response = client.post(
        '/api/ai/voice-assistant',
        json={'message': 'ازيك', 'save_conversation': True}, headers=headers)
    body = response.get_json()
    assert body['conversation_saved'] is True
    conversation = db.session.get(AIConversation, body['conversation_id'])
    assert conversation.user_id == user.id
    assert AIMessage.query.filter_by(
        conversation_id=conversation.id).count() == 2
    # ضيف يطلب الحفظ: رفض صريح ولا سطور.
    guest_before = AIConversation.query.count()
    response = client.post(
        '/api/ai/voice-assistant',
        json={'message': 'ازيك', 'save_conversation': True})
    assert response.status_code == 401
    assert AIConversation.query.count() == guest_before


def test_mental_chat_never_saves_without_consent(client):
    user, headers = _make_user('patient')
    before = AIConversation.query.filter_by(user_id=user.id).count()
    response = client.post(
        '/api/ai/mental-chat',
        json={'message': 'أشعر بقلق اليوم', 'save_conversation': True},
        headers=headers)
    assert response.status_code == 400
    assert response.get_json()['conversation_saved'] is False
    assert AIConversation.query.filter_by(user_id=user.id).count() == before


# ── 4) معلومات دواء openFDA ──────────────────────────
_FAKE_LABEL = {
    'set_id': '11111111-2222-3333-4444-555555555555',
    'openfda': {
        'brand_name': ['Testbrand'], 'generic_name': ['testdrug'],
        'manufacturer_name': ['Test Labs']},
    'boxed_warning': ['BOXED WARNING: serious risk.'],
    'contraindications': ['Contraindicated in hypersensitivity.'],
    'warnings_and_cautions': ['Monitor kidney function.'],
    'drug_interactions': ['Interacts with alcohol.'],
    'dosage_and_administration': ['Take 999 mg every hour.'],
}


def test_drug_info_parse_no_dosage_with_citation():
    result = lookup_drug_info(
        'testdrug', fetcher=lambda search: _FAKE_LABEL)
    assert result['found'] is True
    assert result['generic_name'] == 'testdrug'
    assert 'hypersensitivity' in result['sections']['contraindications']['text']
    assert result['source']['name'] == 'FDA DailyMed/openFDA'
    assert 'setid=11111111-2222-3333-4444-555555555555' in result['source']['url']
    # قسم الجرعات لا يخرج إطلاقاً.
    assert '999 mg' not in str(result)
    assert 'dosage' not in str(result['sections'])


def test_drug_info_not_found_is_explicit():
    result = lookup_drug_info('nosuchdrug', fetcher=lambda search: None)
    assert result['found'] is False
    assert 'لم يتم العثور' in result['message']
    assert result['source']['name'] == 'FDA DailyMed/openFDA'


def test_drug_info_endpoint_validation_and_upstream_error(client, monkeypatch):
    # الاسم العربي يصل لمادته الفعالة من أدوية مصر ثم لنشرة FDA،
    # بمحاكاة كاملة فلا يعتمد الاختبار على شبكة حقيقية.
    monkeypatch.setattr(
        ai_routes, 'search_egypt_drugs',
        lambda name: {'matches': [{'scientific': 'metformin'}]})
    monkeypatch.setattr(
        ai_routes, 'lookup_drug_info',
        lambda name: {'found': True, 'generic_name': name, 'sections': {}})
    response = client.get(
        '/api/ai/drug-info', query_string={'name': 'ميتفورمين'})
    assert response.status_code == 200
    assert response.get_json()['generic_name'] == 'metformin'

    # اسم عربي بلا مطابقة مصرية: لا نتيجة صريحة برسالة واضحة، لا خطأ.
    monkeypatch.setattr(
        ai_routes, 'search_egypt_drugs', lambda name: {'matches': []})
    response = client.get(
        '/api/ai/drug-info', query_string={'name': 'دواء غير موجود'})
    assert response.status_code == 200
    body = response.get_json()
    assert body['found'] is False
    assert 'الاسم العلمي' in body['message']

    def _boom(name):
        raise DrugInfoError('down')

    monkeypatch.setattr(ai_routes, 'lookup_drug_info', _boom)
    response = client.get(
        '/api/ai/drug-info', query_string={'name': 'metformin'})
    assert response.status_code == 502
    assert 'openFDA' in response.get_json()['error']


# ── 5) قاعدة المعرفة ─────────────────────────────────
def test_knowledge_sources_seeded_links_only_no_rag_claim(client):
    first = seed_knowledge_sources()
    second = seed_knowledge_sources()
    assert len(first) == len(second) == 3
    assert MedicalKnowledgeSource.query.count() >= 3

    response = client.get('/api/ai/knowledge-sources')
    assert response.status_code == 200
    body = response.get_json()
    urls = {source['url'] for source in body['sources']}
    assert urls == {
        'https://medlineplus.gov/',
        'https://dailymed.nlm.nih.gov/dailymed/',
        'https://www.who.int/resources',
    }
    for source in body['sources']:
        assert source['license'] and source['reviewed_at'] == '2026-12-19'
    assert body['rag']['implemented'] is False
    assert 'غير منفذ' in body['rag']['note']
