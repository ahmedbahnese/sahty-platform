"""صوت مسجل محفوظ لردود المساعد — Groq Orpheus العربي المجاني.

أصوات مميزة فعلياً: امرأة (noura) ورجل (fahad) من نموذج
canopylabs/orpheus-arabic-saudi على الخطة المجانية الحالية، بمفتاح
GROQ_API_KEY الموجود أصلاً. لا خدمة مدفوعة جديدة.

الخصوصية: الصوت يُخزَّن مؤقتاً في ذاكرة العملية فقط بمفتاح بصمة
(hash) بلا نص، وTTL قصير، ويُسلَّم بترويسات private/no-store.
لا يُكتب على قرص ولا قاعدة بيانات ولا رابط عام. عند أي فشل يرجع
العميل لصوت المتصفح.
"""
import base64
import hashlib
import io
import json
import os
import re
import time
import urllib.error
import urllib.request
import wave
from collections import OrderedDict
from threading import Lock

GROQ_TTS_URL = 'https://api.groq.com/openai/v1/audio/speech'
GROQ_TTS_MODEL = os.getenv('SAHTY_TTS_MODEL', 'canopylabs/orpheus-arabic-saudi')
VOICES = {'female': 'noura', 'male': 'fahad'}
# بديل مجاني فعلي عند فشل Groq (شروط نموذج Orpheus قد لا تكون مقبولة):
# Gemini TTS بمفتاح GEMINI_API_KEY الموجود، صوت امرأة/رجل مميزان.
GEMINI_TTS_MODEL = os.getenv(
    'SAHTY_GEMINI_TTS_MODEL', 'gemini-2.5-flash-preview-tts')
GEMINI_VOICES = {'female': 'Kore', 'male': 'Charon'}
# الأساسي الآن: أصوات مصرية عصبية مجانية بلا مفتاح ولا حصة يومية
# (حصة Gemini TTS المجانية نفدت فكان الرد يرجع لصوت متصفح رجل
# متقطع وبطيء واختيار «امرأة» لا يعمل). نص كامل في طلب واحد
# فلا تقطيع بين المقاطع. Groq/Gemini بديلان عند أي فشل.
EDGE_VOICES = {'female': 'ar-EG-SalmaNeural', 'male': 'ar-EG-ShakirNeural'}
MAX_TEXT_CHARS = 700
CHUNK_CHARS = 190  # حد Orpheus لكل طلب 200 حرف
CACHE_MAX = 32
CACHE_TTL_SECONDS = 15 * 60

_cache = OrderedDict()
_lock = Lock()


class TTSError(Exception):
    def __init__(self, message, status=503, code='tts_unavailable'):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code


def clean_tts_text(text):
    """نفس قاعدة الواجهة: إيموجي/رموز/روابط/ماركداون لا تُنطق أبداً."""
    value = str(text or '')
    value = re.sub(r'!\[[^\]]*\]\([^)]*\)', ' ', value)
    value = re.sub(r'\[([^\]]+)\]\([^)]*\)', r'\1', value)
    value = re.sub(r'https?://\S+|www\.\S+', ' ', value, flags=re.I)
    value = re.sub(
        r'[\U0001F000-\U0001FAFF\u2600-\u27BF\u2190-\u21FF'
        r'\u2B00-\u2BFF\uFE0F\u200D\u20E3]', ' ', value)
    value = re.sub(r'[#*_`>~|\\]', ' ', value)
    value = value.replace('°', ' درجة ').replace('%', ' في المية ')
    value = re.sub(r'\s+', ' ', value).strip()
    return value


def chunk_tts_text(text, max_chars=CHUNK_CHARS):
    sentences = re.findall(r'[^.!؟?]+[.!؟?]?', text)
    chunks, current = [], ''
    for sentence in (s.strip() for s in sentences):
        if not sentence:
            continue
        pieces = [sentence]
        while len(pieces[-1]) > max_chars:
            head, tail = pieces[-1][:max_chars], pieces[-1][max_chars:]
            cut = head.rfind(' ')
            if cut > 40:
                head, tail = head[:cut], head[cut + 1:] + tail
            pieces[-1], pieces = head, pieces + [tail.strip()]
        for piece in pieces:
            if current and len(current) + len(piece) + 1 > max_chars:
                chunks.append(current)
                current = piece
            else:
                current = f'{current} {piece}'.strip()
    if current:
        chunks.append(current)
    return chunks


def _concat_wav(parts):
    if len(parts) == 1:
        return parts[0]
    frames, params = [], None
    for part in parts:
        with wave.open(io.BytesIO(part), 'rb') as wav:
            current = wav.getparams()
            if params is None:
                params = current
            elif (current.nchannels, current.sampwidth, current.framerate) != (
                    params.nchannels, params.sampwidth, params.framerate):
                raise TTSError('تعذر تجهيز الصوت المسجل الآن.')
            frames.append(wav.readframes(wav.getnframes()))
    out = io.BytesIO()
    with wave.open(out, 'wb') as wav:
        wav.setnchannels(params.nchannels)
        wav.setsampwidth(params.sampwidth)
        wav.setframerate(params.framerate)
        for frame in frames:
            wav.writeframes(frame)
    return out.getvalue()


def _groq_speech(chunk, voice, opener=None):
    key = os.getenv('GROQ_API_KEY', '').strip()
    if not key:
        raise TTSError('الصوت المسجل غير مهيأ على الخادم.')
    payload = json.dumps({
        'model': GROQ_TTS_MODEL, 'voice': voice,
        'input': chunk, 'response_format': 'wav',
    }).encode('utf-8')
    request = urllib.request.Request(
        GROQ_TTS_URL, data=payload, method='POST',
        headers={'Authorization': f'Bearer {key}',
                 'Content-Type': 'application/json'})
    open_fn = opener or urllib.request.urlopen
    try:
        with open_fn(request, timeout=25) as response:
            audio = response.read()
    except urllib.error.HTTPError as exc:
        status = 429 if exc.code == 429 else 503
        raise TTSError('الصوت المسجل غير متاح الآن.', status=status) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise TTSError('الصوت المسجل غير متاح الآن.') from exc
    if not audio.startswith(b'RIFF'):
        raise TTSError('الصوت المسجل غير متاح الآن.')
    return audio


def _gemini_speech(chunk, gender, opener=None):
    key = os.getenv('GEMINI_API_KEY', '').strip()
    if not key:
        raise TTSError('الصوت المسجل غير مهيأ على الخادم.')
    payload = json.dumps({
        'contents': [{'parts': [{'text':
            'اقرأ النص التالي بالعربية المصرية بصوت طبيعي واضح: '
            + chunk}]}],
        'generationConfig': {
            'responseModalities': ['AUDIO'],
            'speechConfig': {'voiceConfig': {'prebuiltVoiceConfig': {
                'voiceName': GEMINI_VOICES[gender]}}},
        },
    }).encode('utf-8')
    request = urllib.request.Request(
        'https://generativelanguage.googleapis.com/v1beta/models/'
        f'{GEMINI_TTS_MODEL}:generateContent',
        data=payload, method='POST',
        headers={'x-goog-api-key': key,
                 'Content-Type': 'application/json'})
    open_fn = opener or urllib.request.urlopen
    try:
        with open_fn(request, timeout=25) as response:
            data = json.loads(response.read().decode('utf-8'))
    except urllib.error.HTTPError as exc:
        status = 429 if exc.code == 429 else 503
        raise TTSError('الصوت المسجل غير متاح الآن.', status=status) from exc
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise TTSError('الصوت المسجل غير متاح الآن.') from exc
    try:
        inline = (data['candidates'][0]['content']['parts'][0]
                  ['inlineData']['data'])
        pcm = base64.b64decode(inline)
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise TTSError('الصوت المسجل غير متاح الآن.') from exc
    if not pcm:
        raise TTSError('الصوت المسجل غير متاح الآن.')
    out = io.BytesIO()
    with wave.open(out, 'wb') as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(24000)
        wav.writeframes(pcm)
    return out.getvalue()


def _edge_speech(text, gender):
    try:
        import asyncio
        import edge_tts
    except Exception as exc:
        raise TTSError('الصوت المسجل غير متاح الآن.') from exc

    async def collect():
        data = b''
        communicate = edge_tts.Communicate(
            text, EDGE_VOICES[gender], rate='+8%')
        async for chunk in communicate.stream():
            if chunk.get('type') == 'audio':
                data += chunk.get('data') or b''
        return data

    try:
        audio = asyncio.run(asyncio.wait_for(collect(), timeout=25))
    except Exception as exc:
        raise TTSError('الصوت المسجل غير متاح الآن.') from exc
    if len(audio) < 1000:
        raise TTSError('الصوت المسجل غير متاح الآن.')
    return audio


def _google_speech(text):
    # بديل مجاني مجرّب: صوت عربي واحد طبيعي (امرأة)، وللرجل
    # تخفض الواجهة درجة الصوت عند التشغيل. مقاطع MP3 متصلة.
    import urllib.parse
    parts = []
    for chunk in chunk_tts_text(text):
        url = ('https://translate.google.com/translate_tts?ie=UTF-8'
               '&client=tw-ob&tl=ar&q=' + urllib.parse.quote(chunk))
        request = urllib.request.Request(
            url, headers={'User-Agent': 'Mozilla/5.0'})
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                data = response.read()
        except Exception as exc:
            raise TTSError('الصوت المسجل غير متاح الآن.') from exc
        if len(data) < 500:
            raise TTSError('الصوت المسجل غير متاح الآن.')
        parts.append(data)
    return b''.join(parts)


def _speech(chunk, gender, opener=None):
    try:
        return _groq_speech(chunk, VOICES[gender], opener=opener), VOICES[gender]
    except TTSError:
        return (_gemini_speech(chunk, gender, opener=opener),
                GEMINI_VOICES[gender])


def synthesize_saved_voice(text, gender='female', opener=None):
    """يرجع (wav_bytes, voice_name, from_cache)."""
    gender = gender if gender in VOICES else 'female'
    clean = clean_tts_text(text)[:MAX_TEXT_CHARS].strip()
    if not clean:
        raise TTSError('لا يوجد نص لنطقه.', status=400, code='tts_empty')
    cache_key = hashlib.sha256(
        f'{GROQ_TTS_MODEL}|{VOICES[gender]}|{clean}'.encode('utf-8')
    ).hexdigest()
    now = time.monotonic()
    with _lock:
        hit = _cache.get(cache_key)
        if hit and hit[0] > now:
            _cache.move_to_end(cache_key)
            return hit[1][0], hit[1][1], True
        _cache.pop(cache_key, None)
    if opener is None:
        try:
            audio = _edge_speech(clean, gender)
            voice = EDGE_VOICES[gender]
        except TTSError:
            audio = voice = None
    else:
        audio = voice = None
    if audio is None and opener is None:
        try:
            audio = _google_speech(clean)
            voice = f'google-ar-{gender}'
        except TTSError:
            audio = voice = None
    if audio is None:
        results = [_speech(chunk, gender, opener=opener)
                   for chunk in chunk_tts_text(clean)]
        audio = _concat_wav([part for part, _voice in results])
        voice = results[0][1] if results else VOICES[gender]
    with _lock:
        _cache[cache_key] = (now + CACHE_TTL_SECONDS, (audio, voice))
        _cache.move_to_end(cache_key)
        while len(_cache) > CACHE_MAX:
            _cache.popitem(last=False)
    return audio, voice, False
