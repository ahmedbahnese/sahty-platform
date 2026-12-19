"""جودة تحليل المستندات الطبية: برومبت منظم موحّد لكل الأنواع."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.services.ai_service import AIService, _document_analysis_prompt


def _capture(monkeypatch):
    seen = {}

    def fake_complete(self, kind, messages, providers=None, **kwargs):
        seen['kind'] = kind
        seen['messages'] = messages
        seen['kwargs'] = kwargs
        return 'تحليل منظم'

    monkeypatch.setattr(AIService, '_chat_complete', fake_complete)
    return seen


def test_prompt_covers_all_document_types_safely():
    prompt = _document_analysis_prompt('radiology')
    for marker in (
        'صورة أشعة', 'تقرير أشعة مكتوب', 'تحاليل', 'روشتة/دواء',
        'تقرير طبي عام', 'بوابة الجودة', 'غير واضح في الصورة',
        'لا تشخيص قاطع', 'ممنوع اقتراح دواء جديد أو جرعة جديدة',
        '123', 'ليس تشخيصاً ولا بديلاً عن مراجعة الطبيب',
        'الرئتان والغشاء البلوري والقلب',
    ):
        assert marker in prompt


def test_document_analysis_uses_structured_prompt(monkeypatch):
    seen = _capture(monkeypatch)
    result = AIService().analyze_medical_document(
        b'fake-image', 'radiology', None, mime_type='image/jpeg')
    assert result['success'] is True
    system = seen['messages'][0]['content']
    assert 'حدّد أولاً من المحتوى نفسه' in system
    assert 'أشعة أو تقرير أشعة' in system
    assert seen['kwargs']['max_tokens'] == 1000
    assert seen['kwargs']['temperature'] == 0.2


def test_image_analysis_same_prompt_no_fake_confidence(monkeypatch):
    seen = _capture(monkeypatch)
    result = AIService().analyze_medical_image(
        b'not-an-image', 'general', None, mime_type='image/jpeg')
    assert result['success'] is True
    assert 'بوابة الجودة' in seen['messages'][0]['content']
    assert 'confidence_score' not in result


def test_gemini_vision_uses_minimal_reasoning(monkeypatch):
    monkeypatch.setenv('GEMINI_API_KEY', 'test-key')
    calls = {}

    class FakeCompletions:
        def create(self, **kwargs):
            calls.update(kwargs)

            class Msg:
                content = 'ok'

            class Choice:
                message = Msg()

            class Resp:
                choices = [Choice()]

            return Resp()

    class FakeClient:
        class chat:
            completions = FakeCompletions()

    svc = AIService()
    monkeypatch.setattr(svc, '_get_client', lambda name: FakeClient())
    out = svc._chat_complete('vision', [{'role': 'user', 'content': 'x'}],
                             providers=['gemini'], max_tokens=1200)
    assert out == 'ok'
    assert calls['reasoning_effort'] == 'minimal'
    assert calls['timeout'] == 17.0
    assert calls['model'] == 'gemini-3.6-flash'
