"""Chat speed settings: low reasoning, short attempt timeouts, lean context."""
import os
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.services.ai_service import AIService
from src.services.conversation_context import (
    DEFAULT_CONTEXT_CHARS, RECENT_VERBATIM, compact_history)


class _FakeCompletions:
    def __init__(self, calls, fail=False):
        self.calls = calls
        self.fail = fail

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.fail:
            raise TimeoutError('timed out')
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content='رد سريع'))],
            usage=None,
        )


def _service(monkeypatch, primary_fails=False):
    monkeypatch.setenv('GEMINI_API_KEY', 'test')
    monkeypatch.setenv('GROQ_API_KEY', 'test')
    service = AIService()
    calls = {'gemini': [], 'groq': []}
    clients = {
        name: SimpleNamespace(chat=SimpleNamespace(
            completions=_FakeCompletions(calls[name], fail=(primary_fails and name == 'gemini'))))
        for name in calls
    }
    monkeypatch.setattr(service, '_get_client', lambda name: clients[name])
    return service, calls


def test_chat_primary_uses_minimal_reasoning_and_12s_timeout(monkeypatch):
    service, calls = _service(monkeypatch)
    assert service._chat_complete('chat', [{'role': 'user', 'content': 'ازيك'}]) == 'رد سريع'
    assert calls['gemini'][0]['timeout'] == 12.0
    assert calls['gemini'][0]['reasoning_effort'] == 'minimal'
    assert calls['groq'] == []


def test_chat_fallback_uses_low_reasoning_and_9s_timeout(monkeypatch):
    service, calls = _service(monkeypatch, primary_fails=True)
    assert service._chat_complete('chat', [{'role': 'user', 'content': 'ازيك'}]) == 'رد سريع'
    assert calls['groq'][0]['timeout'] == 9.0
    assert calls['groq'][0]['reasoning_effort'] == 'low'


def test_context_budget_is_lean_but_keeps_linking_summary():
    assert DEFAULT_CONTEXT_CHARS == 9000
    assert RECENT_VERBATIM == 12
    history = [
        {'role': 'user', 'content': 'عندي سكر وباخد ميتفورمين', 'kind': 'voice'},
        {'role': 'assistant', 'content': 'الهيموغلوبين 9.5 والسكر 210', 'kind': 'attachment_analysis'},
    ]
    for i in range(35):
        history.append({'role': 'user', 'content': f'متابعة {i} ' + 'تفاصيل ' * 80})
        history.append({'role': 'assistant', 'content': f'رد {i} ' + 'شرح ' * 80})
    messages = compact_history(history, current_input='طب والتحليل؟')
    text = '\n'.join(m['content'] for m in messages)
    assert 'ميتفورمين' in text
    assert 'الهيموغلوبين 9.5' in text
    assert len(text) < 11000
