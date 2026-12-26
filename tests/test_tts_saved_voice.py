import io, json, os, wave
os.environ.setdefault('GROQ_API_KEY', 'test-key')
from src.services import tts_service as tts

def wav_bytes(frames=b'\x01\x00' * 100):
    out = io.BytesIO()
    with wave.open(out, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000)
        w.writeframes(frames)
    return out.getvalue()

class Resp:
    def __init__(self, data): self.data = data
    def read(self): return self.data
    def __enter__(self): return self
    def __exit__(self, *a): return False

def test_female_male_distinct_voices_and_cache():
    calls = []
    def opener(req, timeout=None):
        calls.append(json.loads(req.data.decode()))
        return Resp(wav_bytes())
    tts._cache.clear()
    a, va, ca = tts.synthesize_saved_voice('أهلًا 👋 **بيك** https://x.com', 'female', opener=opener)
    b, vb, cb = tts.synthesize_saved_voice('أهلًا 👋 **بيك** https://x.com', 'female', opener=opener)
    c, vc, cc = tts.synthesize_saved_voice('أهلًا بيك', 'male', opener=opener)
    assert (va, vb, vc) == ('noura', 'noura', 'fahad')
    assert ca is False and cb is True and cc is False
    assert len(calls) == 2  # second female from cache
    assert '👋' not in calls[0]['input'] and 'http' not in calls[0]['input']
    assert a.startswith(b'RIFF') and c.startswith(b'RIFF')

def test_chunking_under_provider_limit_and_concat():
    chunks = tts.chunk_tts_text('جملة طويلة للاختبار هنا. ' * 30)
    assert chunks and all(len(c) <= 190 for c in chunks)
    joined = tts._concat_wav([wav_bytes(), wav_bytes()])
    with wave.open(io.BytesIO(joined), 'rb') as w:
        assert w.getnframes() == 200

def test_empty_rejected():
    try:
        tts.synthesize_saved_voice('👋🌿', 'female', opener=lambda *a, **k: Resp(wav_bytes()))
        assert False
    except tts.TTSError as exc:
        assert exc.status == 400

def test_gemini_fallback_when_groq_fails(monkeypatch=None):
    import base64, urllib.error
    os.environ['GEMINI_API_KEY'] = 'test-gemini'
    seen = []
    def opener(req, timeout=None):
        seen.append(req.full_url)
        if 'groq.com' in req.full_url:
            raise urllib.error.HTTPError(req.full_url, 400, 'terms', {}, None)
        payload = {'candidates': [{'content': {'parts': [
            {'inlineData': {'data': base64.b64encode(b'\x02\x00' * 50).decode()}}]}}]}
        return Resp(json.dumps(payload).encode())
    tts._cache.clear()
    audio, voice, cached = tts.synthesize_saved_voice('أهلا بيك', 'female', opener=opener)
    assert voice == 'Kore' and audio.startswith(b'RIFF')
    assert any('generativelanguage' in u for u in seen)
