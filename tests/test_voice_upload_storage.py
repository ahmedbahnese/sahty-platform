"""فويس + رفع صور/مستندات + تخزين B2 (إصلاح 2026-12-15).

يثبت: mp4 مقبول في analyze-voice والضيف مسموح بحصة chat حسب IP،
اسم ملف Whisper بالامتداد/الميم الحقيقيين، التحية وطلب الملف من
الصوت بنفس منطق voice-assistant، فشل التفريغ خطأ عربي بدون حصة،
analyze-image للضيف، PDF مقبول في analyze-document (Gemini inline)
بسقف حجم، HEIC رسالة عربية محددة، B2 غير مهيأ = رجوع آمن،
وحارس 9GB يرفض قبل الرفع.
"""
import io
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import src.routes.ai as ai_routes
from src.models.terms import CURRENT_TERMS_VERSION
from src.services.ai_service import AIService, audio_filename_and_mime
from src.services.storage_service import (
    B2Storage, MAX_BUCKET_BYTES, StorageFullError)


# ── مساعدات ──────────────────────────────────────────────
def _guest_headers():
    ip = f"10.{random.randint(0, 250)}.{random.randint(0, 250)}.{random.randint(1, 250)}"
    return {'X-Real-IP': ip}


class FakeAIService:
    """بديل خدمة الذكاء — يسجل الاستدعاءات ولا ينادي أي مزوّد."""

    def __init__(self, transcript='عندي صداع من امبارح', fail_transcribe=False):
        self.transcript = transcript
        self.fail_transcribe = fail_transcribe
        self.calls = []

    def transcribe_voice(self, audio_data, filename=None, content_type=None):
        self.calls.append(('transcribe', filename, content_type))
        if self.fail_transcribe:
            raise RuntimeError('provider exploded in english')
        return self.transcript

    def voice_assistant(self, message, context=None, history=None,
                        record_context=None):
        self.calls.append(('voice_assistant', message, history))
        return {'success': True, 'response': 'رد المساعد على: ' + message,
                'actions': [], 'open_record': False}

    def build_record_context(self, summary):
        return ''

    def analyze_medical_image(self, data, image_type, patient_info,
                              mime_type=None, history=None):
        self.calls.append(('image', mime_type, history))
        return {'success': True, 'analysis': 'تحليل صورة'}

    def analyze_medical_document(self, data, doc_type, patient_info,
                                 mime_type=None, history=None):
        self.calls.append(('document', mime_type, len(data), history))
        return {'success': True, 'analysis': 'تحليل مستند'}

    def extract_record_entries(self, data, doc_type, patient_info,
                               mime_type=None):
        self.calls.append(('extract', mime_type))
        return {'success': True,
                'extraction': {'patient_name_on_document': None}}


def _install_fake(monkeypatch, fake):
    monkeypatch.setattr(ai_routes, 'get_ai_service', lambda: fake)
    return fake


def _png_bytes():
    from PIL import Image
    buf = io.BytesIO()
    Image.new('RGB', (64, 64), color=(200, 30, 30)).save(buf, format='PNG')
    return buf.getvalue()


def _register_patient(client):
    suffix = random.randint(100000, 999999)
    reg = client.post('/api/auth/register', json={
        'username': f'voice{suffix}', 'email': f'voice{suffix}@test.com',
        'password': 'TestPass123!', 'user_type': 'patient', 'terms_version': CURRENT_TERMS_VERSION,
        'first_name': 'أحمد', 'last_name': 'الاختبار',
        'date_of_birth': '1990-01-01', 'gender': 'male',
        'national_id': '2' + ''.join(str(random.randint(0, 9)) for _ in range(13)),
        'phone': '01098761234',
    })
    assert reg.status_code in (200, 201), reg.get_json()
    token = reg.get_json().get('token') or reg.get_json().get('access_token')
    assert token
    return {'Authorization': f'Bearer {token}'}


def _chat_used(client, headers):
    # الحدود والعدادات لا تخرج في /usage — نقرأ العداد من قاعدة البيانات.
    from src.models.ai_usage import AIDailyUsage
    from src.models.user import db
    db.session.expire_all()
    ip = headers.get('X-Real-IP') if headers else None
    row = AIDailyUsage.query.filter_by(guest_key=f'ip:{ip}').first()
    return row.chat_count if row else 0


# ── analyze-voice ────────────────────────────────────────
def test_guest_voice_mp4_accepted_with_transcript_and_actions(client, monkeypatch):
    fake = _install_fake(monkeypatch, FakeAIService())
    headers = _guest_headers()
    r = client.post(
        '/api/ai/analyze-voice', headers=headers,
        data={'audio': (io.BytesIO(b'fake-mp4-audio'), 'recording.mp4',
                        'audio/mp4'),
              'history': '[{"role":"user","content":"سلام"}]'},
        content_type='multipart/form-data')
    assert r.status_code == 200, r.get_json()
    data = r.get_json()
    assert data['success'] is True
    assert data['transcribed_text'] == 'عندي صداع من امبارح'
    assert 'رد المساعد' in data['response']
    assert data['actions'] == []
    assert data['open_record'] is False
    # الامتداد/الميم الحقيقيان وصلا الخدمة، والتاريخ اتمرر
    assert fake.calls[0] == ('transcribe', 'recording.mp4', 'audio/mp4')
    assert fake.calls[1][2] == [{'role': 'user', 'content': 'سلام'}]
    # نجاح واحد = وحدة chat واحدة للضيف حسب IP
    assert _chat_used(client, headers) == 1


def test_guest_voice_aac_and_mpeg_accepted(client, monkeypatch):
    _install_fake(monkeypatch, FakeAIService())
    for filename, mime in [('rec.aac', 'audio/aac'),
                           ('rec.mpeg', 'audio/mpeg'),
                           ('rec.webm', 'audio/webm')]:
        r = client.post(
            '/api/ai/analyze-voice', headers=_guest_headers(),
            data={'audio': (io.BytesIO(b'x' * 100), filename, mime)},
            content_type='multipart/form-data')
        assert r.status_code == 200, (filename, r.get_json())
        assert r.get_json()['success'] is True


def test_voice_greeting_no_model_no_quota(client, monkeypatch):
    fake = _install_fake(monkeypatch, FakeAIService(transcript='ازيك'))
    headers = _guest_headers()
    r = client.post(
        '/api/ai/analyze-voice', headers=headers,
        data={'audio': (io.BytesIO(b'x' * 100), 'rec.mp4', 'audio/mp4')},
        content_type='multipart/form-data')
    data = r.get_json()
    assert r.status_code == 200 and data['success'] is True
    assert data['transcribed_text'] == 'ازيك'
    assert data['actions'] == [] and data['open_record'] is False
    assert not any(c[0] == 'voice_assistant' for c in fake.calls)
    assert _chat_used(client, headers) == 0


def test_voice_record_request_guest_gets_login_action(client, monkeypatch):
    _install_fake(monkeypatch,
                  FakeAIService(transcript='عندي حساسية من البنسلين'))
    r = client.post(
        '/api/ai/analyze-voice', headers=_guest_headers(),
        data={'audio': (io.BytesIO(b'x' * 100), 'rec.m4a', 'audio/mp4')},
        content_type='multipart/form-data')
    data = r.get_json()
    assert r.status_code == 200 and data['success'] is True
    assert data['transcribed_text'] == 'عندي حساسية من البنسلين'
    assert [a['key'] for a in data['actions']] == ['login']


def test_voice_transcription_failure_arabic_no_quota(client, monkeypatch):
    _install_fake(monkeypatch, FakeAIService(fail_transcribe=True))
    headers = _guest_headers()
    r = client.post(
        '/api/ai/analyze-voice', headers=headers,
        data={'audio': (io.BytesIO(b'x' * 100), 'rec.mp4', 'audio/mp4')},
        content_type='multipart/form-data')
    data = r.get_json()
    assert data['success'] is False
    assert 'تعذر تفريغ التسجيل الصوتي' in data['error']
    assert 'english' not in data['error']
    assert _chat_used(client, headers) == 0


def test_voice_rejects_missing_and_unsupported(client, monkeypatch):
    _install_fake(monkeypatch, FakeAIService())
    r = client.post('/api/ai/analyze-voice', headers=_guest_headers(),
                    data={}, content_type='multipart/form-data')
    assert r.status_code == 400 and r.get_json()['error']
    r = client.post(
        '/api/ai/analyze-voice', headers=_guest_headers(),
        data={'audio': (io.BytesIO(b'x'), 'notes.txt', 'text/plain')},
        content_type='multipart/form-data')
    assert r.status_code == 400
    assert 'صيغة الصوت غير مدعومة' in r.get_json()['error']


def test_voice_quota_429_includes_transcribed_text(client, monkeypatch):
    _install_fake(monkeypatch, FakeAIService())
    headers = _guest_headers()
    for _ in range(20):  # حصة chat اليومية كاملة
        r = client.post(
            '/api/ai/analyze-voice', headers=headers,
            data={'audio': (io.BytesIO(b'x' * 100), 'rec.webm',
                            'audio/webm')},
            content_type='multipart/form-data')
        assert r.status_code == 200
    r = client.post(
        '/api/ai/analyze-voice', headers=headers,
        data={'audio': (io.BytesIO(b'x' * 100), 'rec.webm', 'audio/webm')},
        content_type='multipart/form-data')
    assert r.status_code == 429
    data = r.get_json()
    assert data['success'] is False and data['error']
    assert data['transcribed_text'] == 'عندي صداع من امبارح'
    assert data['resets_at']


def test_whisper_filename_uses_real_extension():
    assert audio_filename_and_mime('recording.mp4', 'audio/mp4') == (
        'audio.mp4', 'audio/mp4')
    assert audio_filename_and_mime('rec.aac', None) == ('audio.aac', 'audio/aac')
    assert audio_filename_and_mime(None, 'audio/webm;codecs=opus') == (
        'audio.webm', 'audio/webm')
    assert audio_filename_and_mime('rec.mpeg', 'audio/mpeg') == (
        'audio.mpeg', 'audio/mpeg')

    captured = {}

    class FakeTranscriptions:
        def create(self, model, file, language, **kwargs):
            captured['file'] = file
            captured['model'] = model
            captured['kwargs'] = kwargs

            class R:
                text = 'نص مفرغ'
            return R()

    class FakeClient:
        class audio:
            transcriptions = FakeTranscriptions()

    svc = AIService()
    svc._voice_chain = lambda: ['groq']
    svc._get_client = lambda name: FakeClient()
    text = svc.transcribe_voice(b'bytes', filename='safari.mp4',
                                content_type='audio/mp4')
    assert text == 'نص مفرغ'
    assert captured['file'][0] == 'audio.mp4'
    assert captured['file'][2] == 'audio/mp4'
    # موديل التفريغ الأدق + سياق طبي مصري + حرارة صفر
    assert captured['model'] == 'whisper-large-v3'
    assert captured['kwargs']['temperature'] == 0
    assert 'العامية المصرية' in captured['kwargs']['prompt']


# ── analyze-image / analyze-document ─────────────────────
def test_guest_analyze_image_allowed(client, monkeypatch):
    fake = _install_fake(monkeypatch, FakeAIService())
    r = client.post(
        '/api/ai/analyze-image', headers=_guest_headers(),
        data={'image': (io.BytesIO(_png_bytes()), 'scan.png', 'image/png')},
        content_type='multipart/form-data')
    assert r.status_code == 200, r.get_json()
    assert r.get_json()['success'] is True
    assert fake.calls[0][:2] == ('image', 'image/webp')


def test_heic_specific_arabic_message(client, monkeypatch):
    _install_fake(monkeypatch, FakeAIService())
    for path, field in [('/api/ai/analyze-image', 'image'),
                        ('/api/ai/analyze-document', 'file')]:
        r = client.post(
            path, headers=_guest_headers(),
            data={field: (io.BytesIO(b'x' * 100), 'IMG_0001.heic',
                          'image/heic')},
            content_type='multipart/form-data')
        assert r.status_code == 400, (path, r.get_json())
        error = r.get_json()['error']
        assert 'HEIC' in error and 'JPG' in error and 'PNG' in error


def test_guest_analyze_document_pdf_accepted(client, monkeypatch):
    fake = _install_fake(monkeypatch, FakeAIService())
    r = client.post(
        '/api/ai/analyze-document', headers=_guest_headers(),
        data={'file': (io.BytesIO(b'%PDF-1.4 fake pdf body'),
                       'report.pdf', 'application/pdf'),
              'doc_type': 'lab'},
        content_type='multipart/form-data')
    assert r.status_code == 200, r.get_json()
    assert r.get_json()['success'] is True
    assert fake.calls[0][0] == 'document'
    assert fake.calls[0][1] == 'application/pdf'


def test_analyze_document_pdf_size_cap_and_fake_pdf(client, monkeypatch):
    _install_fake(monkeypatch, FakeAIService())
    big = b'%PDF-' + b'x' * (4 * 1024 * 1024)
    r = client.post(
        '/api/ai/analyze-document', headers=_guest_headers(),
        data={'file': (io.BytesIO(big), 'report.pdf', 'application/pdf')},
        content_type='multipart/form-data')
    assert r.status_code == 400
    assert 'PDF' in r.get_json()['error'] and '4 MB' in r.get_json()['error']

    r = client.post(
        '/api/ai/analyze-document', headers=_guest_headers(),
        data={'file': (io.BytesIO(b'not a pdf'), 'report.pdf',
                       'application/pdf')},
        content_type='multipart/form-data')
    assert r.status_code == 400
    assert 'PDF صالحاً' in r.get_json()['error']


def test_analyze_document_image_compressed_with_real_mime(client, monkeypatch):
    fake = _install_fake(monkeypatch, FakeAIService())
    r = client.post(
        '/api/ai/analyze-document', headers=_guest_headers(),
        data={'file': (io.BytesIO(_png_bytes()), 'lab.png', 'image/png')},
        content_type='multipart/form-data')
    assert r.status_code == 200, r.get_json()
    assert fake.calls[0][1] == 'image/webp'
    assert 'compression' in r.get_json()


def test_pdf_service_uses_gemini_inline_only(monkeypatch):
    monkeypatch.setenv('GEMINI_API_KEY', 'test-only-not-a-real-key')
    captured = {}
    svc = AIService()

    def fake_chat_complete(kind, messages, providers=None, **kwargs):
        captured['providers'] = providers
        captured['messages'] = messages
        return 'شرح التقرير'

    svc._chat_complete = fake_chat_complete
    result = svc.analyze_medical_document(
        b'%PDF-1.4 body', 'lab', None, mime_type='application/pdf')
    assert result['success'] is True
    assert captured['providers'] == ['gemini']
    content = captured['messages'][1]['content']
    assert content[1]['image_url']['url'].startswith(
        'data:application/pdf;base64,')


def test_pdf_service_without_gemini_arabic_error(monkeypatch):
    monkeypatch.delenv('GEMINI_API_KEY', raising=False)
    result = AIService().analyze_medical_document(
        b'%PDF-1.4 body', 'lab', None, mime_type='application/pdf')
    assert result['success'] is False
    assert 'PDF' in result['error'] and 'JPG' in result['error']


def test_extract_record_still_requires_login(client, monkeypatch):
    _install_fake(monkeypatch, FakeAIService())
    r = client.post(
        '/api/ai/extract-record', headers=_guest_headers(),
        data={'file': (io.BytesIO(_png_bytes()), 'lab.png', 'image/png')},
        content_type='multipart/form-data')
    assert r.status_code == 401


# ── تخزين B2 ─────────────────────────────────────────────
_B2_ENV = {
    'B2_ENDPOINT_URL': 'https://s3.example.invalid',
    'B2_REGION': 'eu-central-003',
    'B2_BUCKET_NAME': 'sahty-test',
    'B2_KEY_ID': 'test-key-id',
    'B2_APPLICATION_KEY': 'test-application-key',
}


class FakeS3Client:
    def __init__(self, usage_bytes=0):
        self.usage_bytes = usage_bytes
        self.put_calls = []
        self.deleted = []

    def get_paginator(self, name):
        assert name == 'list_objects_v2'
        usage = self.usage_bytes

        class Paginator:
            def paginate(self, Bucket):
                yield {'Contents': [{'Size': usage}] if usage else []}
        return Paginator()

    def put_object(self, **kwargs):
        self.put_calls.append(kwargs)
        return {}

    def head_object(self, Bucket, Key):
        call = self.put_calls[-1]
        return {'ContentLength': len(call['Body']),
                'ContentType': call['ContentType'],
                'Metadata': call.get('Metadata') or {}}

    def generate_presigned_url(self, operation, Params, ExpiresIn):
        return f"https://example.invalid/{Params['Key']}?exp={ExpiresIn}"

    def delete_object(self, Bucket, Key):
        self.deleted.append(Key)
        return {}


def test_b2_unconfigured_safe_fallback():
    for env in ({}, {'B2_BUCKET_NAME': 'only-this'}):
        storage = B2Storage(environ=env)
        assert storage.is_configured is False
        assert storage.upload_file(b'data', filename='a.png') is None
        assert storage.presigned_download_url('some/key') is None
        assert storage.delete_file('some/key') is False
        assert storage.bucket_usage_bytes() is None


def test_b2_upload_random_safe_key_and_presigned_url():
    client = FakeS3Client(usage_bytes=1024)
    storage = B2Storage(environ=_B2_ENV, client=client)
    assert storage.is_configured is True
    stored = storage.upload_file(
        b'image-bytes', filename='../../evil name.PNG',
        content_type='image/png', prefix='medical-documents/user-7')
    assert stored['key'].startswith('medical-documents/user-7/')
    assert stored['key'].endswith('.png')
    assert '..' not in stored['key'] and ' ' not in stored['key']
    assert client.put_calls[0]['ContentType'] == 'image/png'
    assert client.put_calls[0]['Bucket'] == 'sahty-test'
    url = storage.presigned_download_url(stored['key'], expires_in=600)
    assert stored['key'] in url and 'exp=600' in url
    assert storage.delete_file(stored['key']) is True
    assert client.deleted == [stored['key']]


def test_b2_nine_gb_guard_refuses_before_upload():
    client = FakeS3Client(usage_bytes=MAX_BUCKET_BYTES - 10)
    storage = B2Storage(environ=_B2_ENV, client=client)
    try:
        storage.upload_file(b'x' * 100, filename='big.png',
                            content_type='image/png')
        raise AssertionError('expected StorageFullError')
    except StorageFullError as exc:
        assert 'مساحة التخزين' in str(exc)
    assert client.put_calls == []


def test_extract_record_stores_to_b2_only_when_configured(client, monkeypatch):
    _install_fake(monkeypatch, FakeAIService())
    headers = _register_patient(client)

    # غير مهيأ: السلوك الحالي بالظبط — لا حقل stored_file
    monkeypatch.setattr(ai_routes, 'get_storage_service',
                        lambda: B2Storage(environ={}))
    r = client.post(
        '/api/ai/extract-record', headers=headers,
        data={'file': (io.BytesIO(_png_bytes()), 'lab.png', 'image/png')},
        content_type='multipart/form-data')
    assert r.status_code == 200, r.get_json()
    assert 'stored_file' not in r.get_json()

    # مهيأ: يخزن ويرجع مرجعاً ورابطاً مؤقتاً
    fake_s3 = FakeS3Client()
    monkeypatch.setattr(
        ai_routes, 'get_storage_service',
        lambda: B2Storage(environ=_B2_ENV, client=fake_s3))
    r = client.post(
        '/api/ai/extract-record', headers=headers,
        data={'file': (io.BytesIO(_png_bytes()), 'lab.png', 'image/png')},
        content_type='multipart/form-data')
    assert r.status_code == 200, r.get_json()
    stored = r.get_json()['stored_file']
    assert stored['provider'] == 'b2'
    assert stored['key'].startswith('medical-documents/')
    assert 'user-' not in stored['key']  # لا معرف مريض بالمسار
    assert 'download_url' not in stored  # رابط بعد صلاحية فقط
    assert stored['sha256']
    assert len(fake_s3.put_calls) == 1


def test_provider_models_are_current_free_replacements():
    from src.services.ai_service import PROVIDERS
    assert PROVIDERS['gemini']['chat_model'] == 'gemini-3.6-flash'
    assert PROVIDERS['gemini']['vision_model'] == 'gemini-3.6-flash'
    assert PROVIDERS['groq']['vision_model'] == 'qwen/qwen3.8-27b'
    assert PROVIDERS['groq']['voice_model'] == 'whisper-large-v3'


def test_failure_dict_specific_arabic_messages():
    from src.services.ai_service import failure_dict

    class ModelGone(Exception):
        status_code = 404

    result = failure_dict(ModelGone('model gemini-2.0-flash not found'))
    assert result['success'] is False
    assert result['code'] == 'ai_model_unavailable'
    assert result['retryable'] is True
    assert 'غير متاح' in result['error']
    assert 'gemini' not in result['error']

    result = failure_dict(Exception('Connection timed out'))
    assert result['code'] == 'ai_provider_timeout'
    assert 'الاتصال' in result['error']
