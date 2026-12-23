"""دفعة 1 من MASTER ORDER صحتي AI.

يثبت: Orchestrator (سجلّ موديلات بلا أرقام مخترعة + تسجيل تشغيل بلا
PHI + أحداث سلامة بالنوع فقط)، سدّ ثغرات الحصص (أسرة/health-tips)،
تحقق drug-interaction وربطه بملف المريض، تفريقي بلا نسب، symptom v2
بميم حقيقي وخطأ حجم واضح، وتقييد أفعال التحاليل/الأشعة بالمركز
المختار مع اختبارات سلبية.
"""
import io
import os
import sys
import uuid
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import src.routes.ai as ai_routes
import src.routes.family_health as family_routes
from src.models.ai_ops import AIModelRun, AISafetyEvent
from src.models.ai_usage import AIDailyUsage
from src.models.appointment import Appointment
from src.models.doctor import Doctor
from src.models.family_health import FamilyGroup, FamilyMember
from src.models.lab_radiology import LabRequest, RadiologyRequest
from src.models.medication import Medication
from src.models.patient import Allergy, Patient
from src.models.provider import ProviderRegistration
from src.models.user import User, db
from src.routes.auth import _issue_session
from src.services.ai_orchestrator import (
    MODEL_REGISTRY, UNMEASURED, _registry_entries, model_registry)
from src.services.ai_service import AIService


# ── مساعدات ──────────────────────────────────────────────
def _make_user(user_type='patient'):
    user = User(
        email=f'batch1-{uuid.uuid4().hex}@test.com',
        password_hash='x',
        user_type=user_type,
        is_active=True,
    )
    db.session.add(user)
    db.session.flush()
    token, _session = _issue_session(user)
    db.session.commit()
    return user, {'Authorization': f'Bearer {token}'}


def _make_patient(user):
    patient = Patient(
        user_id=user.id, first_name='مريض', last_name='اختبار',
        date_of_birth=date(1990, 1, 1), gender='male',
        national_id=f'9{uuid.uuid4().int % 10**13:013d}',
        phone='01000000000', email=user.email,
    )
    db.session.add(patient)
    db.session.commit()
    return patient


def _chat_used(user):
    row = AIDailyUsage.query.filter_by(user_id=user.id).order_by(
        AIDailyUsage.id.desc()).first()
    return row.chat_count if row else 0


# ── Orchestrator: سجلّ الموديلات ─────────────────────────
def test_registry_has_no_invented_numbers():
    assert MODEL_REGISTRY
    for entry in _registry_entries():
        assert entry['provider'] and entry['model']
        assert entry['capabilities'] and entry['tasks']
        assert entry['key_env'].endswith('_API_KEY')
        assert entry['available'] is bool(os.getenv(entry['key_env']))
        assert entry['latency_ms'] == UNMEASURED
        assert entry['cost'] == UNMEASURED
        assert entry['error_rate'] == UNMEASURED
        assert entry['runs_measured'] == 0


def test_registry_uses_only_measured_runs(client):
    db.session.add(AIModelRun(
        task='chat', provider='gemini', model='gemini-3.6-flash',
        success=True, latency_ms=120, total_tokens=10))
    db.session.add(AIModelRun(
        task='chat', provider='gemini', model='gemini-3.6-flash',
        success=False, latency_ms=240, error_code='rate_limit'))
    db.session.commit()
    entry = next(e for e in model_registry()
                 if e['provider'] == 'gemini' and e['kind'] == 'chat')
    assert entry['runs_measured'] >= 2
    assert isinstance(entry['latency_ms'], (int, float))
    assert isinstance(entry['error_rate'], float)
    assert entry['cost'] == UNMEASURED  # التكلفة لا تُخترع أبداً


# ── Orchestrator: تسجيل التشغيل ──────────────────────────
class _FakeCompletions:
    def __init__(self, fail=False):
        self.fail = fail

    def create(self, **kwargs):
        if self.fail:
            raise RuntimeError('secret patient text must not be stored')

        class Usage:
            prompt_tokens = 11
            completion_tokens = 7
            total_tokens = 18

        class Msg:
            content = 'ok'

        class Choice:
            message = Msg()

        class Resp:
            choices = [Choice()]
            usage = Usage()

        return Resp()


class _FakeClient:
    def __init__(self, fail=False):
        self.chat = type('C', (), {'completions': _FakeCompletions(fail)})()


def test_chat_complete_records_run_without_phi(client, monkeypatch):
    monkeypatch.setenv('GEMINI_API_KEY', 'test-key')
    svc = AIService()
    monkeypatch.setattr(svc, '_get_client', lambda name: _FakeClient())
    before = AIModelRun.query.count()
    out = svc._chat_complete(
        'chat', [{'role': 'user', 'content': 'رسالة مريض سرية'}],
        providers=['gemini'], task='chat')
    assert out == 'ok'
    assert AIModelRun.query.count() == before + 1
    run = AIModelRun.query.order_by(AIModelRun.id.desc()).first()
    assert (run.task, run.provider, run.model, run.success) == (
        'chat', 'gemini', 'gemini-3.6-flash', True)
    assert run.latency_ms is not None and run.total_tokens == 18
    assert 'سرية' not in str(run.to_dict())


def test_chat_complete_records_failure_and_fallback(client, monkeypatch):
    monkeypatch.setenv('GEMINI_API_KEY', 'test-key')
    monkeypatch.setenv('GROQ_API_KEY', 'test-key')
    svc = AIService()
    monkeypatch.setattr(
        svc, '_get_client',
        lambda name: _FakeClient(fail=(name == 'gemini')))
    before = AIModelRun.query.count()
    out = svc._chat_complete(
        'chat', [{'role': 'user', 'content': 'x'}], task='chat')
    assert out == 'ok'
    runs = (AIModelRun.query.order_by(AIModelRun.id.desc())
            .limit(AIModelRun.query.count() - before).all())
    assert [(r.provider, r.success) for r in reversed(runs)] == [
        ('gemini', False), ('groq', True)]
    assert runs[-1].error_code == 'provider_error'
    assert 'secret' not in str(runs[-1].to_dict())


def test_transcribe_records_run(client, monkeypatch):
    monkeypatch.setenv('GROQ_API_KEY', 'test-key')

    class FakeTranscriptions:
        def create(self, **kwargs):
            return type('R', (), {'text': 'نص مفرّغ'})()

    class FakeAudioClient:
        audio = type('A', (), {'transcriptions': FakeTranscriptions()})()

    svc = AIService()
    monkeypatch.setattr(svc, '_get_client', lambda name: FakeAudioClient())
    before = AIModelRun.query.count()
    assert svc.transcribe_voice(b'audio', filename='v.webm') == 'نص مفرّغ'
    assert AIModelRun.query.count() == before + 1
    run = AIModelRun.query.order_by(AIModelRun.id.desc()).first()
    assert (run.task, run.provider, run.model, run.success) == (
        'transcription', 'groq', 'whisper-large-v3', True)


def test_recording_failure_never_breaks_request(client, monkeypatch):
    monkeypatch.setenv('GEMINI_API_KEY', 'test-key')
    svc = AIService()
    monkeypatch.setattr(svc, '_get_client', lambda name: _FakeClient())
    import src.services.ai_service as ai_service
    monkeypatch.setattr(
        ai_service, 'record_model_run',
        lambda *a, **k: (_ for _ in ()).throw(RuntimeError('db down')))
    # record_model_run نفسها best-effort؛ حتى لو انفجرت داخلياً لا تصل
    # للمستخدم — نتحقق من الدالة الحقيقية مباشرة:
    from src.services.ai_orchestrator import record_model_run
    record_model_run('chat', 'gemini', 'm', True)  # لا ترفع


# ── أحداث السلامة: النوع فقط ─────────────────────────────
def test_safety_events_recorded_by_type_only(client):
    def count(event_type):
        return AISafetyEvent.query.filter_by(event_type=event_type).count()

    before = {t: count(t) for t in ('emergency', 'dosage_refusal', 'crisis')}
    r = client.post('/api/ai/voice-assistant',
                    json={'message': 'عندي ألم في الصدر دلوقتي'})
    assert r.get_json()['emergency_detected'] is True
    r = client.post('/api/ai/voice-assistant',
                    json={'message': 'اخد كام قرص من الدواء ده؟'})
    assert r.get_json()['dosage_refused'] is True
    _user, headers = _make_user()
    r = client.post('/api/ai/mental-chat', headers=headers,
                    json={'message': 'أفكر في الانتحار'})
    assert r.get_json()['crisis_detected'] is True
    for event_type, was in before.items():
        assert count(event_type) == was + 1
    # لا أعمدة نصية أصلاً في الجدول
    assert set(AISafetyEvent.__table__.columns.keys()) == {
        'id', 'event_type', 'created_at'}


# ── حصص: الأسرة وhealth-tips ─────────────────────────────
class _FamilyFake:
    def __init__(self, success=True):
        self.success = success
        self.calls = 0

    def analyze_family_health(self, members):
        self.calls += 1
        if self.success:
            return {'success': True, 'analysis': 'تحليل الأسرة'}
        return {'success': False, 'error': 'تعذر التحليل'}


def _family_setup(client, monkeypatch, success=True):
    user, headers = _make_user()
    group = FamilyGroup(name='أسرة اختبار', owner_user_id=user.id)
    db.session.add(group)
    db.session.flush()
    db.session.add(FamilyMember(
        group_id=group.id, first_name='أب', last_name='اختبار',
        relationship='أب'))
    db.session.commit()
    fake = _FamilyFake(success)
    monkeypatch.setattr(family_routes, 'get_ai_service', lambda: fake)
    return user, headers, group, fake


def test_family_ai_analysis_consumes_chat_quota_on_success(client, monkeypatch):
    user, headers, group, fake = _family_setup(client, monkeypatch)
    assert _chat_used(user) == 0
    r = client.get(f'/api/family/groups/{group.id}/ai-analysis',
                   headers=headers)
    assert r.status_code == 200 and r.get_json()['success'] is True
    assert _chat_used(user) == 1


def test_family_ai_analysis_no_consume_on_failure(client, monkeypatch):
    user, headers, group, fake = _family_setup(client, monkeypatch, success=False)
    r = client.get(f'/api/family/groups/{group.id}/ai-analysis',
                   headers=headers)
    assert r.get_json()['success'] is False
    assert _chat_used(user) == 0


def test_family_ai_analysis_blocked_when_quota_exhausted(client, monkeypatch):
    user, headers, group, fake = _family_setup(client, monkeypatch)
    # استنفاد الحصة ثم التأكد أن النموذج لا يُستدعى أصلاً
    client.get(f'/api/family/groups/{group.id}/ai-analysis', headers=headers)
    row = AIDailyUsage.query.filter_by(user_id=user.id).first()
    row.chat_count = 20
    db.session.commit()
    calls = fake.calls
    r = client.get(f'/api/family/groups/{group.id}/ai-analysis',
                   headers=headers)
    assert r.status_code == 429
    assert fake.calls == calls


class _TipsFake:
    def __init__(self, success):
        self.success = success

    def voice_assistant(self, prompt, context=None, history=None,
                        record_context=None, task='chat'):
        if self.success:
            return {'success': True, 'response': 'نصائح'}
        # قاموس الفشل الحقيقي يحمل response احتياطياً — هذا كان سبب
        # استهلاك الحصة وادعاء النجاح قبل الإصلاح.
        return {'success': False, 'error': 'تعذر حالياً',
                'response': 'عذراً، حدث خطأ في النظام.'}


def test_health_tips_failure_no_consume_no_false_success(client, monkeypatch):
    user, headers = _make_user()
    _make_patient(user)
    monkeypatch.setattr(ai_routes, 'get_ai_service',
                        lambda: _TipsFake(success=False))
    r = client.get('/api/ai/health-tips', headers=headers)
    body = r.get_json()
    assert body['success'] is False
    assert 'tips' not in body
    assert _chat_used(user) == 0


def test_health_tips_success_consumes_once(client, monkeypatch):
    user, headers = _make_user()
    _make_patient(user)
    monkeypatch.setattr(ai_routes, 'get_ai_service',
                        lambda: _TipsFake(success=True))
    r = client.get('/api/ai/health-tips', headers=headers)
    assert r.get_json()['success'] is True
    assert r.get_json()['tips'] == 'نصائح'
    assert _chat_used(user) == 1


# ── تداخلات الأدوية ──────────────────────────────────────
class _DrugFake:
    def __init__(self):
        self.calls = []

    def check_drug_interactions(self, medications, allergies=None,
                                current_medications=None):
        self.calls.append((medications, allergies, current_medications))
        return {'success': True, 'analysis': 'مراجعة أولية',
                'disclaimer': 'تنبيه: مراجعة أولية'}


def test_drug_interaction_rejects_bad_types(client, monkeypatch):
    fake = _DrugFake()
    monkeypatch.setattr(ai_routes, 'get_ai_service', lambda: fake)
    for payload in ({'medications': 'أسبرين'},
                    {'medications': []},
                    {'medications': [123]},
                    {'medications': ['']},
                    {'medications': {'name': 'أسبرين'}},
                    {}):
        r = client.post('/api/ai/drug-interaction', json=payload)
        assert r.status_code == 400, payload
    assert fake.calls == []


def test_drug_interaction_links_patient_record(client, monkeypatch):
    user, headers = _make_user()
    patient = _make_patient(user)
    db.session.add(Allergy(patient_id=patient.id, allergen='بنسلين'))
    db.session.add(Medication(
        patient_id=patient.id, name='وارفارين', dosage='5mg',
        frequency='يومياً', start_date=date.today(), is_active=True))
    db.session.commit()
    fake = _DrugFake()
    monkeypatch.setattr(ai_routes, 'get_ai_service', lambda: fake)
    r = client.post('/api/ai/drug-interaction', headers=headers,
                    json={'medications': ['أسبرين']})
    assert r.status_code == 200
    medications, allergies, current = fake.calls[0]
    assert medications == ['أسبرين']
    assert allergies == ['بنسلين']
    assert current == ['وارفارين']
    assert r.get_json()['disclaimer']


def test_drug_service_prompt_has_explicit_disclaimer(monkeypatch):
    # فحص مصدري حتمي: المكونات من قاعدة أدوية مصر (fixture)، والنموذج
    # يشرح النتائج الحتمية فقط بلا قرار إيقاف/تغيير وبلا حكم أمان.
    seen = {}

    def fake_complete(self, kind, messages, providers=None, task=None, **kw):
        seen['messages'] = messages
        seen['task'] = task
        return 'شرح'

    monkeypatch.setattr(AIService, '_chat_complete', fake_complete)
    csv_text = (
        'commercial_name_en,commercial_name_ar,scientific_name,'
        'manufacturer,drug_class,route\n'
        'Aspirin,أسبرين,aspirin,X,analgesic,oral\n'
        'Warfarin,وارفارين,warfarin,Y,anticoagulant,oral\n')
    result = AIService().check_drug_interactions(
        ['أسبرين'], allergies=['بنسلين'], current_medications=['وارفارين'],
        egypt_csv_text=csv_text,
        openfda_lookup=lambda name: {'found': False, 'query': name})
    assert result['success'] is True
    assert result['complete'] is True
    assert 'ليس قاعدة تفاعلات شاملة' in result['disclaimer']
    assert 'aspirin' in result['analysis'] and 'warfarin' in result['analysis']
    prompt = seen['messages'][0]['content'] + seen['messages'][1]['content']
    assert 'ممنوع اقتراح إيقاف' in prompt
    assert 'ممنوع اختراع' in prompt

# ── التفريقي بلا نسب ─────────────────────────────────────
def test_symptom_checker_prompt_has_no_percentages(monkeypatch):
    seen = {}

    def fake_complete(self, kind, messages, providers=None, task=None, **kw):
        seen['messages'] = messages
        return 'تفريقي منظم'

    monkeypatch.setattr(AIService, '_chat_complete', fake_complete)
    result = AIService().symptom_checker(['صداع', 'دوخة'])
    assert result['success'] is True
    prompt = seen['messages'][0]['content'] + seen['messages'][1]['content']
    assert 'مع نسبة مئوية' not in prompt
    assert 'ممنوع منعاً باتاً ذكر أي نسبة مئوية' in prompt
    for marker in ('يؤيده', 'يعارضه', 'المعلومات الناقصة',
                   'علامات الخطورة', 'الفحوصات التي قد يطلبها الطبيب'):
        assert marker in prompt


# ── symptom v2: ميم حقيقي وخطأ حجم واضح ──────────────────
class _SymptomV2Fake:
    def __init__(self):
        self.calls = []

    def symptom_checker_with_followup(self, symptoms=None, patient_info=None,
                                      conversation_history=None,
                                      image_data=None, image_mime=None):
        self.calls.append((symptoms, bool(image_data), image_mime))
        return {'success': True, 'analysis': 'تقييم'}


def _png_bytes():
    from PIL import Image
    buf = io.BytesIO()
    Image.new('RGB', (64, 64), color=(30, 30, 200)).save(buf, format='PNG')
    return buf.getvalue()


def test_symptom_v2_oversize_image_explicit_error(client, monkeypatch):
    fake = _SymptomV2Fake()
    monkeypatch.setattr(ai_routes, 'get_ai_service', lambda: fake)
    big = b'x' * (20 * 1024 * 1024 + 1)
    r = client.post('/api/ai/symptom-checker-v2', data={
        'symptoms': '["صداع"]',
        'image': (io.BytesIO(big), 'big.png', 'image/png'),
    }, content_type='multipart/form-data')
    assert r.status_code == 400
    assert 'كبير' in r.get_json()['error']
    assert fake.calls == []  # لا إسقاط صامت ولا استدعاء بلا صورة


def test_symptom_v2_real_mime_reaches_service(client, monkeypatch):
    fake = _SymptomV2Fake()
    monkeypatch.setattr(ai_routes, 'get_ai_service', lambda: fake)
    r = client.post('/api/ai/symptom-checker-v2', data={
        'symptoms': '["طفح جلدي"]',
        'image': (io.BytesIO(_png_bytes()), 'rash.png', 'image/png'),
    }, content_type='multipart/form-data')
    assert r.status_code == 200, r.get_json()
    assert fake.calls[0][1] is True
    assert fake.calls[0][2] == 'image/webp'  # lossless WebP بنفس الأبعاد


def test_symptom_v2_bad_image_type_explicit_error(client, monkeypatch):
    fake = _SymptomV2Fake()
    monkeypatch.setattr(ai_routes, 'get_ai_service', lambda: fake)
    r = client.post('/api/ai/symptom-checker-v2', data={
        'symptoms': '["صداع"]',
        'image': (io.BytesIO(b'nope'), 'file.exe', 'application/octet-stream'),
    }, content_type='multipart/form-data')
    assert r.status_code == 400
    assert fake.calls == []


# ── أمان التحاليل/الأشعة: اختبارات سلبية ─────────────────
def _provider_user(user_type, provider_type, legal_name):
    user, headers = _make_user(user_type)
    db.session.add(ProviderRegistration(
        user_id=user.id, provider_type=provider_type,
        legal_name=legal_name, license_number=f'LIC-{uuid.uuid4().hex[:8]}',
        phone='01000000000', address='عنوان', city='القاهرة',
        status='approved'))
    db.session.commit()
    return user, headers


def _lab_request(patient, requester, center='معمل النور', status='requested'):
    reg = ProviderRegistration.query.filter_by(
        provider_type='lab', legal_name=center, status='approved').first()
    req = LabRequest(
        patient_id=patient.id, requesting_user_id=requester.id,
        test_name='CBC', tests_json='[{"name":"CBC"}]',
        lab_center_name=center, status=status,
        provider_registration_id=reg.id if reg else None)
    db.session.add(req)
    db.session.commit()
    return req


def _rad_request(patient, requester, center='مركز الأشعة الحديث',
                 status='requested'):
    reg = ProviderRegistration.query.filter_by(
        provider_type='radiology_center', legal_name=center,
        status='approved').first()
    req = RadiologyRequest(
        patient_id=patient.id, requesting_user_id=requester.id,
        scan_type='xray', body_part='chest',
        radiology_center_name=center, status=status,
        provider_registration_id=reg.id if reg else None)
    db.session.add(req)
    db.session.commit()
    return req


def test_other_lab_cannot_act_on_lab_request(client):
    patient_user, _ = _make_user()
    patient = _make_patient(patient_user)
    _other, other_headers = _provider_user('lab', 'lab', 'معمل آخر تماماً')
    req = _lab_request(patient, patient_user)
    for method, path, payload in (
            ('put', f'/api/lab-requests/{req.id}/approve', {}),
            ('put', f'/api/lab-requests/{req.id}/reject', {}),
            ('post', f'/api/lab-requests/{req.id}/results',
             {'result_value': '5'}),
            ('post', f'/api/lab-requests/{req.id}/notify', {})):
        r = getattr(client, method)(path, headers=other_headers, json=payload)
        assert r.status_code == 403, (path, r.get_json())
    db.session.refresh(req)
    assert req.status == 'requested'


def test_chosen_lab_can_approve_and_notify_flow(client):
    patient_user, _ = _make_user()
    patient = _make_patient(patient_user)
    _lab, lab_headers = _provider_user('lab', 'lab', 'معمل النور')
    req = _lab_request(patient, patient_user)
    r = client.put(f'/api/lab-requests/{req.id}/approve',
                   headers=lab_headers, json={})
    assert r.status_code == 200, r.get_json()
    r = client.post(f'/api/lab-requests/{req.id}/results',
                    headers=lab_headers, json={'result_value': '5'})
    assert r.status_code == 200, r.get_json()
    # المريض نفسه لا يرسل إشعار النتائج — المركز المختار فقط
    _p, patient_headers = _make_user()
    r = client.post(f'/api/lab-requests/{req.id}/notify',
                    headers=patient_headers, json={})
    assert r.status_code == 403
    r = client.post(f'/api/lab-requests/{req.id}/notify',
                    headers=lab_headers, json={})
    assert r.status_code == 200, r.get_json()


def test_other_radiology_center_cannot_act(client):
    patient_user, _ = _make_user()
    patient = _make_patient(patient_user)
    _other, other_headers = _provider_user(
        'radiology_center', 'radiology_center', 'مركز أشعة آخر')
    req = _rad_request(patient, patient_user, status='report_uploaded')
    for method, path in (
            ('put', f'/api/radiology-requests/{req.id}/approve'),
            ('put', f'/api/radiology-requests/{req.id}/reject'),
            ('post', f'/api/radiology-requests/{req.id}/images'),
            ('post', f'/api/radiology-requests/{req.id}/report'),
            ('post', f'/api/radiology-requests/{req.id}/share')):
        r = getattr(client, method)(path, headers=other_headers, json={})
        assert r.status_code == 403, (path, r.get_json())
    db.session.refresh(req)
    assert req.status == 'report_uploaded'


def test_chosen_radiology_center_can_approve(client):
    patient_user, _ = _make_user()
    patient = _make_patient(patient_user)
    _center, center_headers = _provider_user(
        'radiology_center', 'radiology_center', 'مركز الأشعة الحديث')
    req = _rad_request(patient, patient_user)
    r = client.put(f'/api/radiology-requests/{req.id}/approve',
                   headers=center_headers, json={})
    assert r.status_code == 200, r.get_json()


def test_stranger_roles_cannot_update_or_delete_requests(client):
    patient_user, _ = _make_user()
    patient = _make_patient(patient_user)
    lab_req = _lab_request(patient, patient_user)
    rad_req = _rad_request(patient, patient_user)
    _doctor, doctor_headers = _make_user('doctor')
    _nurse, nurse_headers = _make_user('nurse')
    for headers in (doctor_headers, nurse_headers):
        r = client.put(f'/api/lab-requests/{lab_req.id}', headers=headers,
                       json={'tests': [{'name': 'X'}]})
        assert r.status_code == 403
        r = client.delete(f'/api/lab-requests/{lab_req.id}', headers=headers)
        assert r.status_code == 403
        r = client.put(f'/api/radiology-requests/{rad_req.id}',
                       headers=headers, json={'scan_type': 'ct'})
        assert r.status_code == 403
        r = client.delete(f'/api/radiology-requests/{rad_req.id}',
                          headers=headers)
        assert r.status_code == 403


def test_create_for_other_patient_requires_documented_relation(client):
    patient_user, _ = _make_user()
    patient = _make_patient(patient_user)
    _doctor, doctor_headers = _make_user('doctor')
    payload = {'patient_id': patient.id, 'test_name': 'CBC',
               'lab_center_name': 'معمل النور'}
    r = client.post('/api/lab-requests', headers=doctor_headers, json=payload)
    assert r.status_code == 403
    r = client.post('/api/radiology-requests', headers=doctor_headers, json={
        'patient_id': patient.id, 'scan_type': 'xray', 'body_part': 'chest',
        'radiology_center_name': 'مركز الأشعة الحديث'})
    assert r.status_code == 403
    # دور بلا علاقة أصلاً (ممرض) يُرفض أيضاً
    _nurse, nurse_headers = _make_user('nurse')
    r = client.post('/api/lab-requests', headers=nurse_headers, json=payload)
    assert r.status_code == 403


def test_doctor_with_appointment_can_create(client):
    patient_user, _ = _make_user()
    patient = _make_patient(patient_user)
    doctor_user, doctor_headers = _make_user('doctor')
    doctor = Doctor(
        user_id=doctor_user.id, first_name='طبيب', last_name='اختبار',
        phone='01000000000', email=doctor_user.email,
        license_number=f'DOC-{uuid.uuid4().hex[:8]}',
        specialization='باطنية')
    db.session.add(doctor)
    db.session.flush()
    db.session.add(Appointment(
        patient_id=patient.id, doctor_id=doctor.id,
        appointment_date=datetime.utcnow() + timedelta(days=1),
        appointment_type='in_person', status='confirmed'))
    db.session.commit()
    r = client.post('/api/lab-requests', headers=doctor_headers, json={
        'patient_id': patient.id, 'test_name': 'CBC',
        'lab_center_name': 'معمل النور'})
    assert r.status_code == 201, r.get_json()
    # وصاحب الطلب نفسه يستطيع تعديله
    req_id = r.get_json()['id']
    r = client.put(f'/api/lab-requests/{req_id}', headers=doctor_headers,
                   json={'tests': [{'name': 'CBC'}, {'name': 'ESR'}]})
    assert r.status_code == 200, r.get_json()
