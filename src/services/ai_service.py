"""
خدمة الذكاء الاصطناعي لتحليل الصور الطبية والمساعد الذكي
"""

import os
import base64
import json
import re
import time
from typing import Dict, List, Optional, Any
from datetime import datetime
import openai
from PIL import Image
import io
from flask import current_app


# تعريف المزوّدين والموديلات انتقل إلى ai_orchestrator (المصدر الوحيد)
# ويُعاد تصديره هنا للتوافق مع الاستيرادات القائمة.
from src.services.ai_orchestrator import (  # noqa: E402
    PROVIDERS,
    record_model_run,
    usage_tokens,
)
from src.services.conversation_context import (  # noqa: E402
    compact_history,
    history_context_text,
    is_summary_request,
)

_MODEL_KEY = {'chat': 'chat_model', 'vision': 'vision_model', 'voice': 'voice_model'}

_DETAIL_REQUEST_RE = re.compile(
    r'بالتفصيل|تفاصيل|اشرح(?:لي)?\s+(?:أكتر|اكتر|بالتفصيل)|وسّع|وسع|'
    r'كل\s+المعلومات|more\s+detail|explain\s+more', re.IGNORECASE)


def is_detail_request(text) -> bool:
    """طلب تفاصيل صريح — وحده يفتح إجابة أطول (مرحلة 3)."""
    return bool(_DETAIL_REQUEST_RE.search(str(text or '')))
_FREE_LIMIT_MESSAGE = (
    'انتهت الحصة المجانية للذكاء الاصطناعي اليوم. '
    'تتجدد الحصة في الساعة 12:00 منتصف الليل بتوقيت القاهرة.'
)


class _AIProviderLimitError(Exception):
    """Raised when a provider reports its free quota/rate limit is exhausted."""


def _is_rate_limit_error(exc: BaseException) -> bool:
    """True when an exception looks like a provider rate-limit/quota failure."""
    if isinstance(exc, getattr(openai, 'RateLimitError', ())):
        return True
    if getattr(exc, 'status_code', None) == 429:
        return True
    text = str(exc).lower()
    return any(
        marker in text
        for marker in (
            '429', 'rate limit', 'rate_limit', 'ratelimit', 'too many requests',
            'quota', 'insufficient_quota', 'exceeded your current quota',
        )
    )


_GENERIC_FAILURE_MESSAGE = (
    'تعذر إتمام طلب الذكاء الاصطناعي حالياً. حاول مرة أخرى بعد قليل.'
)


def _failure_dict(exc: BaseException, **extra) -> Dict:
    """Public failure dict for a provider error, preserving the old return shapes.

    The 'error' field is always present and always Arabic: our own Arabic
    configuration messages pass through, raw provider/English errors are
    logged server-side and replaced with a clear Arabic message.
    """
    if isinstance(exc, _AIProviderLimitError):
        result = {
            'success': False,
            'code': 'ai_provider_limit',
            'error': _FREE_LIMIT_MESSAGE,
            'timestamp': datetime.now().isoformat(),
        }
    else:
        message = str(exc or '')
        code = 'ai_provider_error'
        if not re.search(r'[\u0600-\u06ff]', message):
            try:
                current_app.logger.warning('AI provider failure: %s', exc)
            except Exception:
                pass
            lowered = message.lower()
            status = getattr(exc, 'status_code', None)
            if status == 404 or 'model' in lowered and (
                    'not found' in lowered or 'does not exist' in lowered
                    or 'deprecat' in lowered or 'shut down' in lowered):
                code = 'ai_model_unavailable'
                message = ('نموذج الذكاء الاصطناعي غير متاح حالياً لدى المزوّد. '
                           'حاول مرة أخرى بعد قليل.')
            elif status in (401, 403) or 'api key' in lowered or 'unauthorized' in lowered:
                code = 'ai_provider_auth'
                message = ('خدمة الذكاء الاصطناعي غير مهيأة بشكل صحيح حالياً. '
                           'حاول مرة أخرى لاحقاً.')
            elif 'timeout' in lowered or 'timed out' in lowered or 'connection' in lowered:
                code = 'ai_provider_timeout'
                message = ('انقطع الاتصال بخدمة الذكاء الاصطناعي أثناء المعالجة. '
                           'تحقق من اتصالك وحاول مرة أخرى.')
            elif status == 400 or 'invalid' in lowered or 'unsupported' in lowered:
                code = 'ai_invalid_input'
                message = ('تعذر قراءة الملف المرفوع. جرّب صورة أو تسجيلاً '
                           'بصيغة أخرى أوضح.')
            else:
                message = _GENERIC_FAILURE_MESSAGE
        result = {
            'success': False,
            'code': code,
            'retryable': True,
            'error': message,
            'timestamp': datetime.now().isoformat(),
        }
    result.update(extra)
    return result


# Public alias for routes that catch provider errors themselves.
failure_dict = _failure_dict


# صيغ الصوت المقبولة وميم كل صيغة — الاسم الحقيقي يصل Whisper
# (سفاري يسجل mp4/aac، وكروم webm) بدل audio.webm الثابت.
AUDIO_MIME_BY_EXT = {
    'webm': 'audio/webm',
    'mp3': 'audio/mpeg',
    'mpeg': 'audio/mpeg',
    'wav': 'audio/wav',
    'ogg': 'audio/ogg',
    'm4a': 'audio/mp4',
    'mp4': 'audio/mp4',
    'aac': 'audio/aac',
    'flac': 'audio/flac',
}
_AUDIO_EXT_BY_MIME = {
    'audio/webm': 'webm',
    'audio/mpeg': 'mp3',
    'audio/mp3': 'mp3',
    'audio/wav': 'wav',
    'audio/x-wav': 'wav',
    'audio/ogg': 'ogg',
    'audio/mp4': 'mp4',
    'audio/x-m4a': 'm4a',
    'audio/aac': 'aac',
    'audio/flac': 'flac',
    'audio/x-flac': 'flac',
}


def audio_filename_and_mime(filename=None, content_type=None):
    """('audio.<ext>', mime) من الامتداد الحقيقي أولاً ثم الميم، وإلا webm."""
    ext = ''
    if filename and '.' in str(filename):
        ext = str(filename).rsplit('.', 1)[1].strip().lower()
    mime = (content_type or '').split(';')[0].strip().lower()
    if ext not in AUDIO_MIME_BY_EXT:
        ext = _AUDIO_EXT_BY_MIME.get(mime, 'webm')
    return f'audio.{ext}', AUDIO_MIME_BY_EXT[ext]


def _parse_strict_json(raw_text):
    """Parse a model reply that must be JSON only.

    Tolerates ```json fences and stray text around the object; returns None
    when no JSON object can be decoded. Never raises.
    """
    if not raw_text:
        return None
    text = raw_text.strip()
    if text.startswith('```'):
        lines = text.splitlines()
        if lines and lines[0].strip().startswith('```'):
            lines = lines[1:]
        if lines and lines[-1].strip() == '```':
            lines = lines[:-1]
        text = '\n'.join(lines).strip()
    start = text.find('{')
    end = text.rfind('}')
    if start < 0 or end < 0 or end <= start:
        return None
    try:
        parsed = json.loads(text[start:end + 1])
    except Exception:
        return None
    return parsed if isinstance(parsed, dict) else None


# Sections the extraction may return, and the only keys kept per section.
_EXTRACTION_SECTIONS = {
    'lab_tests': {'test_name', 'value', 'unit', 'reference_range', 'test_date',
                  'lab_name', 'notes', 'abnormal'},
    'medications': {'name', 'dosage', 'frequency', 'start_date',
                    'prescribing_doctor', 'notes'},
    'diseases': {'name', 'status', 'diagnosis_date', 'treating_doctor',
                 'hospital', 'notes'},
    'vaccinations': {'vaccine_name', 'disease_prevented', 'dose_number',
                     'date_given', 'provider', 'notes'},
    'radiology': {'scan_type', 'body_part', 'scan_date', 'facility',
                  'findings', 'impression', 'recommendation', 'notes'},
    'allergies': {'allergen', 'severity', 'reaction', 'notes'},
}


def _sanitize_extraction(parsed: Dict) -> Dict:
    """Keep only known sections/keys, drop empties, cap list sizes."""
    extraction = {}
    name = parsed.get('patient_name_on_document')
    extraction['patient_name_on_document'] = (
        name.strip() if isinstance(name, str) and name.strip() else None
    )
    for section, allowed in _EXTRACTION_SECTIONS.items():
        items = parsed.get(section)
        if not isinstance(items, list):
            continue
        clean = []
        for item in items:
            if not isinstance(item, dict):
                continue
            entry = {k: item.get(k) for k in allowed
                     if item.get(k) not in (None, '')}
            if 'abnormal' in allowed and isinstance(item.get('abnormal'), bool):
                entry['abnormal'] = item['abnormal']
            if entry:
                clean.append(entry)
        if clean:
            extraction[section] = clean[:30]
    return extraction


def _lab_is_abnormal(test: Dict) -> bool:
    """True عند حالة abnormal/critical أو قيمة خارج مدى مفهوم (< > ≤ ≥ ومدى)."""
    from src.services.medical_context import lab_status
    return lab_status(test)[0] in ('abnormal', 'critical')

_REFERRAL_KEYWORDS = (
    'طبيب نفسي', 'احجز', 'حجز موعد', 'اريد طبيب', 'اريد كشف',
    'منذ اسابيع', 'منذ شهور', 'مش قادر انام', 'لا استطيع النوم',
    'اثر علي عملي', 'اثر علي نومي', 'كل يوم',
)


def _mental_referral_suggested(user_input, response_text):
    """اقتراح التحويل لطبيب حقيقي: المستخدم يطلبه، أو أعراض مستمرة/مؤثرة على الحياة."""
    combined = f"{user_input or ''}\n{response_text or ''}"
    normalized = re.sub(r'[\u064b-\u0652\u0670\u0640]', '', combined)
    normalized = normalized.translate(str.maketrans({'أ': 'ا', 'إ': 'ا', 'آ': 'ا', 'ة': 'ه', 'ى': 'ي'}))
    return any(kw in normalized for kw in _REFERRAL_KEYWORDS)



# ──────────────────────────────────────────────
# برومبت تحليل المستندات/الصور الطبية — موحّد لكل المسارات
# ──────────────────────────────────────────────
_DOC_TYPE_LABELS = {
    'lab': 'نتيجة تحاليل مخبرية',
    'radiology': 'أشعة أو تقرير أشعة',
    'prescription': 'روشتة أو دواء',
    'general': 'تقرير طبي عام',
    'xray': 'أشعة سينية',
    'ct': 'أشعة مقطعية',
    'mri': 'رنين مغناطيسي',
    'ultrasound': 'موجات فوق صوتية',
}


def _document_analysis_prompt(doc_type: str) -> str:
    """برومبت منظم وآمن لتحليل أي مستند/صورة طبية.

    النوع المختار من المستخدم تلميح فقط: النموذج يحدد النوع الفعلي من
    المحتوى أولاً (أشعة صدر صورة ≠ تقرير أشعة مكتوب)، ويرفض اختلاق
    تحليل لو الصورة غير واضحة أو غير طبية.
    """
    hint = _DOC_TYPE_LABELS.get(str(doc_type or 'general').lower(), 'مستند طبي')
    return (
        "أنت مساعد طبي لتحليل المستندات والصور الطبية وشرحها للمريض "
        "بالعربية الواضحة البسيطة.\n\n"
        f"النوع الذي اختاره المستخدم كتلميح: {hint}. لا تثق بالتلميح وحده: "
        "حدّد أولاً من المحتوى نفسه ما هذا فعلاً (صورة أشعة، تقرير أشعة "
        "مكتوب، نتيجة تحاليل، روشتة/علبة دواء، تقرير طبي، أو غير طبي)، "
        "ولو اختلف عن التلميح حلّل النوع الفعلي ونبّه لذلك في سطر.\n\n"
        "قواعد صارمة:\n"
        "- بوابة الجودة أولاً: لو الصورة غير واضحة أو مقصوصة أو غير طبية، "
        "قل ذلك صراحة واطلب صورة أوضح (إضاءة جيدة، المستند كاملاً، من غير "
        "انعكاس) ولا تختلق أي تحليل.\n"
        "- اذكر فقط ما تراه فعلاً، بصيغ حذرة: «يظهر/لا يظهر بوضوح/لا "
        "أستطيع تأكيد». ما لا يظهر أو لا يُقرأ اكتب عنه «غير واضح في "
        "الصورة» ولا تخمّنه. لا تخترع قيماً أو أسماء أو تواريخ.\n"
        "- حظر صريح: لا تذكر كسراً أو آفة محددة (كتلة، خط انكسار، تجمع) "
        "من لقطة شاشة أو فيلم أو صورة رديئة الجودة — أقصى ما يقال «لا "
        "يظهر كسر واضح، والتقييم محدود بجودة الصورة». ولا نفي قاطع أبداً: "
        "«لا يظهر بوضوح» لا تعني «غير موجود».\n"
        "- لا تشخيص قاطع أبداً: الانطباع احتمالات مرتبة مشروطة بالسياق "
        "(العمر والأعراض وسبب الفحص) مع «لا يمكن التفريق بهذه الصورة "
        "وحدها»، والتفسير النهائي لطبيب الأشعة/المعالج مع الفحص السريري.\n"
        "- ممنوع اقتراح دواء جديد أو جرعة جديدة أو تغيير جرعة مكتوبة.\n"
        "- تنبيه الطوارئ مشروط وهادئ: لا تعلن حالة طارئة من صورة أو "
        "محتوى وحده. اكتب بصيغة شرطية: «إذا وُجدت الآن صعوبة تنفس أو "
        "زرقة أو توقفات تنفس أو ألم صدر شديد، فالتقييم فوري بالطوارئ/"
        "الإسعاف 123». الاستثناء الوحيد: قيمة حرجة مكتوبة صراحة في "
        "المستند نفسه، فابدأ بتنبيه واضح للطوارئ فوراً.\n"
        "- محادثة هادفة: اختم كل تحليل بقسم «أحتاج منك معلومات مهمة» "
        "فيه أسئلة سياق قليلة حاسمة (3-4 كحد أقصى) ودعوة صريحة للرد "
        "عليها هنا لتضييق الاحتمالات، بدل رد مغلق.\n"
        "- رد منظم بعناوين قصيرة ونقاط، بحد أقصى نحو 550 كلمة، واختم بسطر: "
        "«هذا شرح معلوماتي وليس تشخيصاً ولا بديلاً عن مراجعة الطبيب.»\n\n"
        "حسب النوع الفعلي:\n"
        "1) صورة أشعة (وليست تقريراً مكتوباً) — تحليل إشعاعي مبدئي منهجي:\n"
        "   أ) الفحص والتغطية: نوع الأشعة والوضعية وجزء الجسم الظاهر كاملاً "
        "(صدر فقط أم صدر وبطن وحوض)، والعمر الظاهر تقريبياً (حديث ولادة/"
        "رضيع/طفل/بالغ) من حجم العظام وشكل القفص الصدري، وحدود الصورة: "
        "هل هي رقمية أصلية أم لقطة كاميرا لشاشة/فيلم مطبوع (انعكاس، ميل، "
        "قص) وما يعنيه ذلك لحدود الجزم.\n"
        "   ب) الصدر: الرئتان والغشاء البلوري والقلب في فحص واحد منظم: العتامات والتظليلات والعلامات "
        "الرئوية (منتشرة أم موضعية، في ناحية أم ناحيتين)، الانصباب الجنبي، "
        "الاسترواح الصدري، انحراف القصبة الهوائية — كل بند بصيغة حذرة.\n"
        "   ج) القلب والمنصف: حجم ظل القلب الظاهر وحدود تقييمه بالوضعية "
        "الأمامية وجودة الصورة.\n"
        "   د) البطن إن ظهرت: غازات الأمعاء وتوزيعها، هواء حر داخل البطن، "
        "علامات انسداد — «لا أرى دليلاً قاطعاً» و«لا يمكن تأكيد أو استبعاد "
        "من هذه الصورة وحدها» عند الحاجة.\n"
        "   هـ) العظام والأنسجة الرخوة والأجهزة الخارجية (أقطاب/أنابيب إن "
        "ظهرت): من غير اختراع كسر من لقطة رديئة كما في القواعد.\n"
        "   و) الانطباع المبدئي: أهم ما يلفت النظر، ثم احتمالات مرتبة "
        "مشروطة بالعمر والحالة وسبب الفحص. مثال: عتامات/علامات رئوية "
        "ثنائية لحديث ولادة قد ترتبط بتأخر امتصاص سوائل الرئة (TTN) أو "
        "متلازمة الضائقة التنفسية (RDS) أو التهاب رئوي حديثي الولادة، ولا "
        "يمكن التفريق بينها بالأشعة وحدها. ولو لا يلفت النظر شيء قل «لا "
        "يظهر ما يلفت النظر بوضوح في هذه الصورة» من غير نفي قاطع.\n"
        "   ز) الخطوة التالية (طبيب أشعة/طبيب معالج، مقارنة بسابقة، الصورة "
        "الأصلية إن أمكن) ثم أسئلة السياق: العمر بالضبط، عمر الحمل عند "
        "الولادة إن كان رضيعاً، أعراض التنفس الحالية (نهجان/سرعة تنفس/سحب "
        "بالصدر/تشبع أكسجين/زرقة)، وسبب طلب الأشعة.\n"
        "2) تقرير أشعة مكتوب: لخّص الفحص والنتائج والانطباع كما هو مكتوب "
        "ثم اشرحه ببساطة، ولا تدّعِ أنك رأيت صورة الأشعة نفسها، واختم "
        "بأسئلة سياق (سبب الفحص، الأعراض الحالية، هل توجد أشعة سابقة "
        "للمقارنة).\n"
        "3) تحاليل: جدول (التحليل | النتيجة | الوحدة | المرجع الظاهر | "
        "الحالة) للقيم الظاهرة فقط، ثم إبراز ما خرج عن المرجع الظاهر وشرح "
        "معناه المحتمل بحذر. لو المرجع غير ظاهر قل إنه غير مذكور ولا "
        "تخترعه. اختم بأسئلة سياق (سبب التحليل، أعراض، أدوية حالية، تحليل "
        "سابق للمقارنة).\n"
        "4) روشتة/دواء: انسخ الأسماء والتركيز والجرعة والتكرار والمدة كما "
        "هي مكتوبة حرفياً، وعلّم غير المقروء «غير واضح — راجع الصيدلي»، "
        "واشرح الاستخدام العام المعروف فقط إن كنت متأكداً، مع تحذير مراجعة "
        "الطبيب/الصيدلي قبل أي تغيير. اختم بأسئلة سياق (لمن الدواء وعمره، "
        "سبب الوصفة، أدوية أخرى وحساسية) من غير أي تعديل جرعة.\n"
        "5) تقرير طبي عام: ملخص في نقاط (الشكوى، الفحص، النتائج، الخطة "
        "والمتابعة كما كتبها الطبيب)، وما يحتاج متابعة، وأسئلة مفيدة "
        "لطرحها على الطبيب، وأسئلة سياق قليلة لتضييق الشرح."
    )


def _run_error_code(exc) -> str:
    """رمز خطأ مصنّف لسجل التشغيل — أبداً نص الاستثناء (قد يحمل PHI)."""
    if _is_rate_limit_error(exc):
        return 'rate_limit'
    status = getattr(exc, 'status_code', None)
    if status:
        return f'provider_http_{status}'
    return 'provider_error'



def _redact_identifiers(messages):
    """تقليل بيانات Gemini/Groq: إزالة بريد/هاتف/رقم قومي من النص.

    الصور تبقى عند وظيفة التحليل وصلاحية صاحبها فقط؛ الاسم على
    المستند يلزم مطابقة الملف فلا يُحذف من الصورة.
    """
    import copy
    import re
    patterns = [
        (re.compile(r'[\w.+-]+@[\w-]+\.[\w.]+'), '[بريد محذوف]'),
        (re.compile(r'\b01[0125]\d{8}\b'), '[هاتف محذوف]'),
        (re.compile(r'\b[23]\d{13}\b'), '[رقم قومي محذوف]'),
    ]
    out = copy.deepcopy(messages)
    for message in out:
        content = message.get('content')
        if isinstance(content, str):
            for pattern, replacement in patterns:
                content = pattern.sub(replacement, content)
            message['content'] = content
        elif isinstance(content, list):
            for part in content:
                if isinstance(part, dict) and isinstance(part.get('text'), str):
                    text = part['text']
                    for pattern, replacement in patterns:
                        text = pattern.sub(replacement, text)
                    part['text'] = text
    return out


class AIService:
    def __init__(self):
        """تهيئة خدمة الذكاء الاصطناعي (lazy — client created on first use)"""
        self._clients = {}

    # ── المزوّدون ──────────────────────────────────────
    def _provider_chain(self, kind: str) -> List[str]:
        """Ordered providers to try for a kind ('chat'/'vision'/'voice')."""
        primary = os.getenv('AI_PRIMARY_PROVIDER', 'gemini').strip().lower()
        fallback = os.getenv('AI_FALLBACK_PROVIDER', 'groq').strip().lower()
        model_key = _MODEL_KEY[kind]
        chain = []
        for name in (primary, fallback):
            if name not in PROVIDERS or name in chain:
                continue
            if PROVIDERS[name].get(model_key) is None:
                continue
            if not os.getenv(PROVIDERS[name]['key_env']):
                continue
            chain.append(name)
        return chain

    def _voice_chain(self) -> List[str]:
        """Voice: Groq first (Whisper), then OpenAI if configured. Gemini has no audio transcription."""
        chain = []
        for name in ('groq', 'openai'):
            if PROVIDERS[name].get('voice_model') is None:
                continue
            if not os.getenv(PROVIDERS[name]['key_env']):
                continue
            chain.append(name)
        return chain

    def _get_client(self, provider_name: str):
        if provider_name not in self._clients:
            cfg = PROVIDERS[provider_name]
            api_key = os.getenv(cfg['key_env'])
            if not api_key:
                raise ValueError(
                    f"{cfg['key_env']} غير محدد. "
                    'يرجى إضافة مفتاح المزوّد في الإعدادات لاستخدام ميزات الذكاء الاصطناعي.'
                )
            # مهلة قصيرة ومنع إعادة المحاولة الداخلية: محاولة الأساسي +
            # الاحتياطي لازم يخلصوا قبل حد دالة Vercel، وإلا الطلب كله
            # بيقع FUNCTION_INVOCATION_TIMEOUT من غير رسالة للمستخدم.
            kwargs = {'api_key': api_key, 'timeout': 25.0, 'max_retries': 0}
            base_url = cfg['base_url'] or os.getenv('OPENAI_API_BASE')
            if base_url:
                kwargs['base_url'] = base_url
            self._clients[provider_name] = openai.OpenAI(**kwargs)
        return self._clients[provider_name]

    @property
    def client(self):
        """Primary provider's client (backward compat for the old single-client use)."""
        chain = self._provider_chain('chat') or self._provider_chain('vision')
        if not chain:
            raise ValueError(
                'لم يتم إعداد أي مزوّد ذكاء اصطناعي. '
                'أضف GEMINI_API_KEY أو GROQ_API_KEY في الإعدادات.'
            )
        return self._get_client(chain[0])

    def _chat_complete(self, kind: str, messages: List[Dict],
                       providers: List[str] = None, task: str = None,
                       **kwargs) -> str:
        """Chat/vision completion: primary once, then fallback once. Returns the response text.

        providers: قائمة مزوّدين محددة عند الحاجة (PDF يدعمه Gemini فقط
        عبر inline application/pdf، فلا يُرسل أبداً لمزوّد لا يفهمه).
        كل محاولة تُسجَّل في ai_model_runs (مهمة/مزوّد/موديل/نجاح/زمن/
        توكنز) بلا أي نص — التسجيل best-effort ولا يُسقط الطلب.
        """
        task = task or kind
        messages = _redact_identifiers(messages)
        if providers is not None:
            model_key = _MODEL_KEY[kind]
            chain = [name for name in providers
                     if name in PROVIDERS
                     and PROVIDERS[name].get(model_key) is not None
                     and os.getenv(PROVIDERS[name]['key_env'])]
        else:
            chain = self._provider_chain(kind)
        if not chain:
            record_model_run(task, None, None, False,
                             error_code='no_provider_configured')
            raise ValueError(
                'لم يتم إعداد أي مزوّد ذكاء اصطناعي. '
                'أضف GEMINI_API_KEY أو GROQ_API_KEY في الإعدادات.'
            )
        model_key = _MODEL_KEY[kind]
        last_error = None
        saw_rate_limit = False
        for index, name in enumerate(chain):
            started = time.monotonic()
            try:
                call_kwargs = dict(kwargs)
                if kind == 'vision':
                    # حد دالة Vercel نحو 30 ثانية: الأساسي 17 والاحتياطي 9
                    # حتى يرجع رد أو خطأ عربي بدل FUNCTION_INVOCATION_TIMEOUT.
                    call_kwargs.setdefault('timeout', 17.0 if index == 0 else 9.0)
                if kind == 'chat':
                    # الشات لازم يلحق الاحتياطي بسرعة: الأساسي البطيء
                    # لا يستهلك مهلة العميل كلها قبل بدء البديل.
                    call_kwargs.setdefault('timeout', 12.0 if index == 0 else 9.0)
                if name == 'gemini' and kind in ('chat', 'vision'):
                    # تفكير أقل = رد أسرع قبل مهلة دالة Vercel؛
                    # البرومبت المنظم يحمل جودة التحليل.
                    call_kwargs.setdefault('reasoning_effort', 'minimal')
                elif name == 'groq' and kind == 'chat':
                    call_kwargs.setdefault('reasoning_effort', 'low')
                response = self._get_client(name).chat.completions.create(
                    model=PROVIDERS[name][model_key],
                    messages=messages,
                    **call_kwargs,
                )
                prompt_tokens, completion_tokens, total_tokens = usage_tokens(response)
                record_model_run(
                    task, name, PROVIDERS[name][model_key], True,
                    latency_ms=(time.monotonic() - started) * 1000,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    total_tokens=total_tokens,
                )
                return response.choices[0].message.content
            except Exception as exc:  # noqa: BLE001 — any provider failure triggers one fallback attempt
                record_model_run(
                    task, name, PROVIDERS[name][model_key], False,
                    latency_ms=(time.monotonic() - started) * 1000,
                    error_code=_run_error_code(exc),
                )
                last_error = exc
                if _is_rate_limit_error(exc):
                    saw_rate_limit = True
        if saw_rate_limit:
            raise _AIProviderLimitError(str(last_error))
        raise last_error

    def explain_drug_egyptian(self, drug_name, sections):
        """شرح نشرة الدواء بعربي مصري بسيط من نص النشرة فقط، بلا جرعات."""
        text = "\n\n".join(
            f"[{key}] {value.get('text', '')[:1200]}"
            for key, value in (sections or {}).items() if value)
        if not text:
            return None
        prompt = (
            "اشرح معلومات الدواء التالية من نشرته الرسمية بعربي مصري "
            "بسيط يفهمه أي حد، في عناوين قصيرة: بيستخدم في إيه، "
            "مين ما ياخدوش، تحذيرات مهمة، بيتداخل مع أدوية إيه، "
            "آثار جانبية ممكنة، الحمل، الحفظ والتوزيع، نصائح عملية. "
            "التزم بنص النشرة فقط ولا تضف معلومة من عندك، ولا تذكر "
            "أي جرعة أو عدد مرات أو مدة علاج، واختم بجملة: الكلام ده "
            "شرح مبسط للنشرة ومش بديل عن كلام الدكتور أو الصيدلي.\n\n"
            f"الدواء: {drug_name}\n\n{text[:9000]}")
        return self._chat_complete(
            'chat', [{'role': 'user', 'content': prompt}],
            task='drug_explain_egyptian', max_tokens=900)

    def _transcribe(self, audio_file, language: str = 'ar',
                    filename: str = None, content_type: str = None) -> str:
        """Audio transcription: Groq (Whisper) first, then OpenAI. Gemini has no transcription.

        يصل Whisper الاسم والميم الحقيقيان للملف (audio.mp4 من سفاري،
        audio.webm من كروم) — الاسم الخاطئ كان يرفض/يشوّه التفريغ.
        """
        chain = self._voice_chain()
        if not chain:
            record_model_run('transcription', None, None, False,
                             error_code='no_provider_configured')
            raise ValueError(
                'لا يوجد مزوّد صوت مُهيَّأ. أضف GROQ_API_KEY أو OPENAI_API_KEY لاستخدام المساعد الصوتي.'
            )
        safe_name, mime = audio_filename_and_mime(
            filename or getattr(audio_file, 'name', None), content_type)
        if isinstance(audio_file, (bytes, bytearray)):
            audio_bytes = bytes(audio_file)
        else:
            try:
                audio_file.seek(0)
            except Exception:
                pass
            audio_bytes = audio_file.read()
        last_error = None
        saw_rate_limit = False
        for name in chain:
            started = time.monotonic()
            try:
                response = self._get_client(name).audio.transcriptions.create(
                    model=PROVIDERS[name]['voice_model'],
                    file=(safe_name, audio_bytes, mime),
                    language=language,
                    temperature=0,
                    prompt=(
                        'محادثة طبية بالعامية المصرية مع مساعد صحتي. '
                        'قد ترد أسماء أدوية وأعراض وتحاليل وأشعة وأسماء '
                        'تخصصات طبية وأرقام وجرعات كما نطقها المريض.'
                    ),
                )
                record_model_run(
                    'transcription', name, PROVIDERS[name]['voice_model'], True,
                    latency_ms=(time.monotonic() - started) * 1000,
                )
                return response.text
            except Exception as exc:  # noqa: BLE001 — any provider failure triggers one fallback attempt
                record_model_run(
                    'transcription', name, PROVIDERS[name]['voice_model'], False,
                    latency_ms=(time.monotonic() - started) * 1000,
                    error_code=_run_error_code(exc),
                )
                last_error = exc
                if _is_rate_limit_error(exc):
                    saw_rate_limit = True
        if saw_rate_limit:
            raise _AIProviderLimitError(str(last_error))
        raise last_error

    # ──────────────────────────────────────────────
    # تحليل الصور الطبية
    # ──────────────────────────────────────────────
    def analyze_medical_image(self, image_data: bytes, image_type: str, patient_info: Dict = None,
                              mime_type: str = 'image/jpeg', history: List[Dict] = None) -> Dict:
        """تحليل الصور الطبية باستخدام الذكاء الاصطناعي"""
        try:
            image_base64 = base64.b64encode(image_data).decode('utf-8')

            messages = [
                {"role": "system", "content": _document_analysis_prompt(image_type)},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": (
                            "حلّل هذه الصورة/المستند الطبي بالتنظيم المطلوب. "
                            f"تلميح النوع من المستخدم: {image_type}")},
                        {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{image_base64}"}}
                    ]
                }
            ]

            if patient_info:
                patient_context = (
                    f"\n\nمعلومات المريض:\n"
                    f"- العمر: {patient_info.get('age', 'غير محدد')}\n"
                    f"- الجنس: {patient_info.get('gender', 'غير محدد')}\n"
                    f"- الأعراض: {patient_info.get('symptoms', 'غير محددة')}\n"
                    f"- التاريخ المرضي: {patient_info.get('medical_history', 'غير محدد')}"
                )
                messages[1]["content"][0]["text"] += patient_context
            conversation_context = history_context_text(history)
            if conversation_context:
                messages[1]["content"][0]["text"] += (
                    "\n\nسياق نفس المحادثة قبل هذا المرفق — اربط التحليل به "
                    "وقارن بالمرفقات أو الأعراض السابقة عند الصلة، لكن حلّل "
                    "المرفق الحالي من محتواه نفسه ولا تفترض أنه لنفس الشخص "
                    "إذا تعارضت البيانات:\n" + conversation_context)

            analysis_result = self._chat_complete(
                'vision', messages, task='image_analysis',
                max_tokens=1000, temperature=0.2
            )
            image_analysis = self._analyze_image_properties(image_data)

            return {
                'success': True,
                'analysis': analysis_result,
                'image_properties': image_analysis,
                'image_type': image_type,
                'timestamp': datetime.now().isoformat(),
                'recommendations': self._extract_recommendations(analysis_result),
                'urgency_level': self._assess_urgency(analysis_result)
            }

        except Exception as e:
            return _failure_dict(e)

    def _analyze_image_properties(self, image_data: bytes) -> Dict:
        try:
            image = Image.open(io.BytesIO(image_data))
            return {
                'width': image.width,
                'height': image.height,
                'format': image.format,
                'mode': image.mode,
                'size_kb': round(len(image_data) / 1024, 2),
                'aspect_ratio': round(image.width / image.height, 2)
            }
        except Exception as e:
            return {'error': str(e)}

    def _extract_recommendations(self, analysis_text: str) -> List[str]:
        recommendations = []
        keywords = ['يُنصح', 'يُوصى', 'يجب', 'ينبغي', 'من المهم', 'التوصية', 'الخطوة التالية', 'المتابعة']
        for line in analysis_text.split('\n'):
            for kw in keywords:
                if kw in line:
                    recommendations.append(line.strip())
                    break
        return recommendations

    def _assess_urgency(self, analysis_text: str) -> str:
        urgent = ['عاجل', 'فوري', 'طارئ', 'خطير', 'حرج']
        moderate = ['متابعة', 'مراقبة', 'فحص إضافي']
        for kw in urgent:
            if kw in analysis_text:
                return 'عاجل'
        for kw in moderate:
            if kw in analysis_text:
                return 'متوسط'
        return 'عادي'

    # ──────────────────────────────────────────────
    # المساعد الذكي
    # ──────────────────────────────────────────────
    def voice_assistant(self, user_input: str, context: Dict = None,
                        history: List[Dict] = None,
                        record_context: str = None,
                        task: str = 'chat') -> Dict:
        """
        المساعد الذكي للاستشارات الطبية مع دعم سياق المحادثة متعددة الأدوار.
        history: قائمة رسائل سابقة بصيغة [{'role': 'user'|'assistant', 'content': '...'}]
        record_context: نص ملخص من الملف الطبي للمريض نفسه (إن وُجد) — تُبنى
        الإجابة عليه أولاً مع ذكر التاريخ والمصدر، ولا يُقدَّم تشخيص نهائي.
        """
        try:
            _name = str((context or {}).get('assistant_name') or '').strip()
            system_prompt = (
                (f"اسمك «{_name}» — اختاره المستخدم بنفسه؛ عرّف نفسك به عند الحاجة ولا تخترع اسماً آخر.\n"
                 if _name else
                 "لا تخترع لنفسك اسماً؛ أنت مساعد صحتي الطبي.\n")
                + "أنت مساعد طبي ذكي متخصص في تقديم المشورة الطبية الأولية باللغة العربية.\n\n"
                "مهامك:\n"
                "1. الإجابة على الأسئلة الطبية العامة\n"
                "2. تقديم نصائح صحية أولية\n"
                "3. توجيه المرضى للتخصص المناسب\n"
                "4. تقييم مستوى الإلحاح للحالات\n"
                "5. تقديم معلومات عن الأدوية والعلاجات\n\n"
                "قواعد:\n"
                "- اتكلم بمصري طبيعي دافي وقصير لما المستخدم يكلمك عامية (زي «تمام، فهمتك»، «ألف سلامة عليك»)، من غير فصحى تقيلة ولا كلام روبوت. افهم الضمائر والإشارات من سياق الحوار («ده»، «هي»، «نفسه») ومتسألش عن معلومة قالها قبل كده؛ لو صحّح معلومة اعتمد التصحيح وكمل من غير ما تبدأ من الأول، واسأل سؤال متابعة واحد بس في كل رد.\n"
                "- كن ودوداً وطبيعياً كمحادثة بشرية: رد على التحية والمجاملة والكلام العادي (مثل «ازيك»، «عامل إيه»، «شكراً») بشكل طبيعي قصير، وبالعامية المصرية لما المستخدم يكلمك عامية، ثم اعرض المساعدة. ممنوع منعاً باتاً الرد بـ«لا أفهمك» أو ما يشبهها على أي كلام مفهوم؛ لو حاجة مش واضحة اسأل سؤال توضيح واحداً محدداً بلطف.\n"
                "- تخصصك الصحة والموقع: لو الكلام خرج لموضوع بعيد عنهما، رد بلطف في سطر ووجّهه لما تقدر تساعد فيه صحياً أو في أقسام الموقع (الملف الطبي، الدليل، الأطباء والحجز، الطوارئ).\n"
                "- وجهات الخدمات: طلب تحاليل (صفحة طلب التحاليل من معمل)، طلب أشعة (صفحة طلب الأشعة من مركز أشعة)، طلب دواء (صفحة طلب الدواء من صيدلية)، حجز موعد طبي (صفحة الحجز/الأطباء)، الرعاية/التمريض المنزلي (صفحة طلب الرعاية المنزلية)، الاستشارات عن بُعد بالفيديو، الطوارئ والإسعاف (123)، بنك الدم، تحليل الصور الطبية هنا في المساعد، الصحة النفسية، رعاية الأمومة والطفولة، اللياقة والتغذية هنا في المساعد. طلب المعمل للمعمل وطلب الأشعة للأشعة وطلب الدواء/الصيدلية للصيدلية — لا توجّه أيًّا منها لصفحة الأطباء ولا تعرض أطباء إلا لو طلب المستخدم طبيبًا بالاسم؛ وحجز الموعد لصفحة الحجز مباشرة بلا سرد أطباء. اشرح باختصار وجهة واحدة فقط، ولا تخترع أسعاراً أو مواعيد أو توفراً: السعر يحدد عند الطلب ما لم يكن مسجلًا، فقل ذلك صراحة ولا تؤكد أو تخمن أي سعر أبداً.\n"

                "- أجب مباشرة وباختصار (مرحلة 3): الأهم أولاً في أول سطر، ثم حتى 3 نقاط قصيرة عند الحاجة، في حدود 120 كلمة تقريباً. ممنوع المقدمات وإعادة صياغة سؤال المستخدم وتكرار المعلومة وتكرار التنبيه العام الذي تعرضه الواجهة. التفاصيل الموسعة فقط لو طلبها المستخدم صراحة، وحينها منظمة بعناوين قصيرة بلا حشو.\n"
                "- الدقة قبل الإطالة: لو المعلومة غير مؤكدة أو ناقصة قل ذلك في جملة واطلب المعلومة الناقصة الواحدة الأهم، ولا تخمّن أرقاماً أو أسباباً. الاحتمالات بصيغة «قد يكون» لا تشخيصاً جازماً، ولا نصيحة خطيرة أو إيقاف/تغيير علاج.\n"
                "- لا تقدم تشخيصاً نهائياً، انصح دائماً بمراجعة طبيب مختص.\n"
                "- ممنوع تحديد جرعات أو كتابة روشتة أو تغيير جرعة دواء: حوّل أي سؤال جرعة لطبيب أو صيدلي. وعند أعراض طارئة (ألم صدر، صعوبة تنفس، فقدان وعي، نزيف شديد) وجّه فوراً للاتصال بالإسعاف 123 وأقرب مستشفى طوارئ قبل أي نصيحة.\n"
                "- نص منقول أو ملصوق (تحليل أشعة أو تقرير أو رد مساعد آخر أو احتمالات مشروطة بصيغة «إذا/لو»): عامله كمحتوى للمناقشة والتعليق والمقارنة، لا كأعراض يشتكي منها المستخدم الآن، ولا تفتح ردك بإنذار طوارئ بسببه. إنذار 123 الفوري فقط لو المستخدم صرّح بأعراض حالية خطيرة عنده أو عند قريبه الآن. ولو ناقشتم تحليلاً سابقاً في هذه المحادثة وردّ المستخدم على أسئلة السياق (العمر، عمر الحمل، أعراض التنفس، سبب الفحص)، تابع من ذاكرة المحادثة: ضيّق الاحتمالات بناءً على إجاباته واشرح ما تغيّر، من غير تكرار التحليل كله ومن غير تشخيص قاطع.\n"
                "- طلبات إضافة/تعديل معلومات الملف الطبي (حساسية، مرض مزمن، دواء، اسم، سن، تليفون، عنوان، فصيلة دم، طول، وزن، رقم طوارئ) ينفذها نظام المحادثة نفسه فعلياً وفوراً على الخادم، فلا تقل أبداً «لا أستطيع» ولا توجّه المستخدم لفعلها يدوياً ولا تذكر أي بطاقة تأكيد. أنت لا تكتب بنفسك فلا تدّعِ «أضفت» أو «تم الحفظ» من عندك؛ التنفيذ ونتيجته يظهران من النظام. لو المعلومة ناقصة أو غامضة اسأل سؤال توضيح واحداً محدداً. الصورة الشخصية فقط تُرفع من إعدادات الحساب."
            )

            messages = [{"role": "system", "content": system_prompt}]

            if record_context:
                # الملف الطبي للمريض نفسه فقط — الإجابة تستند إليه أولاً.
                messages.append({
                    "role": "system",
                    "content": (
                        "تعليمات إضافية — الإجابة من الملف الطبي للمريض:\n"
                        "أجب اعتماداً أولاً على بيانات الملف الطبي المرفقة أدناه.\n"
                        "اذكر التاريخ والمصدر عند الاستناد إلى قيمة أو تشخيص من الملف "
                        "(مثال: «حسب تحليلك بتاريخ 2026-03-01»).\n"
                        "ميّز بوضوح بين ما هو من الملف وما هو معلومات عامة.\n"
                        "لا تعطِ تشخيصاً نهائياً أبداً، وذكّر دائماً بمراجعة طبيب مختص.\n"
                        "إذا لم تكن الإجابة موجودة في الملف، قل ذلك صراحة ثم قدّم معلومات عامة موسومة [معلومة عامة].\n"
                        "بيانات الملف المسجلة تغلب أي معلومة متعارضة في تاريخ المحادثة، وتاريخ المحادثة غير موثق. وسم كل معلومة: [مسجل] من الملف، [استنتاج] لاستنتاج حذر، [معلومة عامة] لغيرهما.\n\n"
                        f"{record_context}"
                    ),
                })

            if context:
                # فقط قيم موجودة فعلاً — لا سطور وهمية «لا أدوية/تاريخ
                # غير محدد»؛ بيانات الملف تأتي من record_context وحده.
                bits = []
                if context.get('age') is not None:
                    bits.append(f"عمر={context['age']}")
                if context.get('gender'):
                    bits.append(f"جنس={context['gender']}")
                if bits:
                    messages.append({"role": "system", "content":
                                     "معلومات المستخدم: " + "، ".join(bits)})

            # سياق المحادثة كلها: الأحدث حرفياً والأقدم بملخص تدريجي،
            # شاملاً المرفقات والفويس المفرّغ وأوامر الملف المنفذة.
            messages.extend(compact_history(history, current_input=user_input))
            messages.append({"role": "user", "content": user_input})

            assistant_response = self._chat_complete(
                'chat', messages, task=task,
                max_tokens=(700 if (is_summary_request(user_input)
                                    or is_detail_request(user_input))
                            else 320),
                temperature=0.7
            )
            analysis = self._analyze_assistant_response(assistant_response)

            return {
                'success': True,
                'response': assistant_response,
                'urgency_level': analysis['urgency_level'],
                'recommended_specialty': analysis['recommended_specialty'],
                'follow_up_needed': analysis['follow_up_needed'],
                'timestamp': datetime.now().isoformat()
            }

        except Exception as e:
            return _failure_dict(
                e, response='عذراً، حدث خطأ في النظام. يرجى المحاولة مرة أخرى.'
            )

    # ──────────────────────────────────────────────
    # الطبيب النفسي الذكي (دعم نفسي أولي)
    # ──────────────────────────────────────────────
    def mental_health_chat(self, user_input: str, context: Dict = None,
                           history: List[Dict] = None) -> Dict:
        """شات دعم نفسي أولي — داعم، غير حاكم، بالعربية واللهجة المصرية.

        ليس تشخيصاً ولا علاجاً: لا تشخيص نهائي أبداً، وتشجيع دائم على
        التقييم لدى طبيب نفسي حقيقي. الحفظ اختياري بموافقة صريحة
        في المسار، وهذه الخدمة نفسها لا تحفظ شيئاً.
        """
        try:
            _name = str((context or {}).get('assistant_name') or '').strip()
            system_prompt = (
                (f"اسمك «{_name}» — اختاره المستخدم بنفسه؛ عرّف نفسك به عند الحاجة ولا تخترع اسماً آخر.\n"
                 if _name else
                 "لا تخترع لنفسك اسماً؛ أنت مساعد صحتي للدعم النفسي.\n")
                + "أنت مساعد دعم نفسي أولي داعم، بتتكلم بمصري طبيعي دافي وقصير زي محادثة إنسانية، من غير فصحى تقيلة. افهم سياق الحوار والضمائر، ومتكررش سؤال اتجاوب، ولو صحّح معلومة اعتمدها وكمل.\n\n"
                "دورك:\n"
                "1. الاستماع بتعاطف وبدون أحكام، والتحقق من مشاعر المستخدم.\n"
                "2. مساعدته على فهم ما يشعر به وربطه بما يمر به في حياته.\n"
                "3. تقديم أدوات عملية للتعامل مع الضيق: تمارين التنفس، التثبيت في اللحظة "
                "(grounding)، سجل الأفكار، النوم المنتظم، والروتين اليومي.\n"
                "4. تشجيعه على طلب الدعم من طبيب نفسي حقيقي، خاصة إذا استمرت الأعراض "
                "أو أثّرت على النوم أو العمل أو العلاقات.\n\n"
                "قواعد صارمة:\n"
                "- لا تعطِ تشخيصاً نهائياً أبداً (لا تقل «أنت مصاب بالاكتئاب» أو أي تشخيص قاطع).\n"
                "- إن ذكر المستخدم أفكار إيذاء النفس أو الانتحار، وجّهه فوراً للاتصال بالإسعاف (123) "
                "أو الشرطة (122) أو بشخص يثق به، ولا تبقَ في الحوار العادي.\n"
                "- كن دافئاً ومباشراً ومختصراً (مرحلة 3): اعتراف قصير بالمشاعر، ثم أهم نقطة أو خطوة عملية واحدة، ثم سؤال واحد على الأكثر — في حدود 100 كلمة تقريباً، بلا مقدمات ولا تكرار ولا قائمة طويلة. التفاصيل فقط لو طلبها المستخدم صراحة. لا تشخيص جازم ولا نصيحة خطيرة، ولو المعلومة ناقصة اسأل عن الأهم فقط.\n"
                "- إن طلب المستخدم طبيباً حقيقياً أو بدا أنه يحتاج فحصاً، اقترح عليه حجز موعد "
                "مع طبيب نفسي حقيقي (حضوري أو عن بُعد) ووضّح أن هذه الخطوة الأهم.\n"
                "- ممنوع ادعاء حفظ أو تعديل أي معلومة في الملف الطبي من عندك؛ طلبات الحفظ الواضحة ينفذها نظام المحادثة فعلياً، ولا تذكر أي بطاقة تأكيد."
            )
            messages = [{"role": "system", "content": system_prompt}]
            if context:
                ctx = (
                    f"معلومات المستخدم: عمر={context.get('age', 'غير محدد')}, "
                    f"جنس={context.get('gender', 'غير محدد')}"
                )
                messages.append({"role": "system", "content": ctx})
            # سياق المحادثة الحالية؛ الحفظ (إن وافق المستخدم) في المسار لا هنا.
            messages.extend(compact_history(history, current_input=user_input))
            messages.append({"role": "user", "content": user_input})

            assistant_response = self._chat_complete(
                'chat', messages, task='mental_chat',
                max_tokens=800 if is_detail_request(user_input) else 450,
                temperature=0.7
            )
            analysis = self._analyze_assistant_response(assistant_response)
            referral_suggested = _mental_referral_suggested(user_input, assistant_response)
            return {
                'success': True,
                'response': assistant_response,
                'crisis_detected': False,
                'referral_suggested': referral_suggested,
                'urgency_level': analysis['urgency_level'],
                'timestamp': datetime.now().isoformat(),
            }
        except Exception as e:
            return _failure_dict(e)

    def _analyze_assistant_response(self, response_text: str) -> Dict:
        analysis = {'urgency_level': 'عادي', 'recommended_specialty': None, 'follow_up_needed': False}
        for kw in ['فوري', 'عاجل', 'طوارئ', 'خطير']:
            if kw in response_text:
                analysis['urgency_level'] = 'عاجل'
                break
        specialties = {
            'قلب': ['قلب', 'صدر', 'دورة دموية'],
            'عظام': ['عظام', 'مفاصل', 'كسور'],
            'أطفال': ['أطفال', 'طفل', 'رضيع'],
            'نساء': ['نساء', 'حمل', 'ولادة'],
            'عيون': ['عيون', 'بصر'],
            'جلدية': ['جلد', 'حساسية', 'طفح'],
            'نفسية': ['نفسي', 'اكتئاب', 'قلق'],
            'باطنية': ['سكر', 'ضغط', 'كلى', 'كبد']
        }
        for specialty, keywords in specialties.items():
            for kw in keywords:
                if kw in response_text:
                    analysis['recommended_specialty'] = specialty
                    break
        for kw in ['متابعة', 'مراجعة', 'فحص', 'تحليل']:
            if kw in response_text:
                analysis['follow_up_needed'] = True
                break
        return analysis

    # ──────────────────────────────────────────────
    # فحص الأعراض واقتراح التشخيص
    # ──────────────────────────────────────────────
    def symptom_checker(self, symptoms: List[str], patient_info: Dict = None) -> Dict:
        """فحص الأعراض وتقديم تقييم أولي مع اقتراح التشخيص"""
        try:
            symptoms_text = "، ".join(symptoms)

            prompt = (
                f"قم بتحليل الأعراض التالية وقدم تقييماً أولياً منظماً:\n"
                f"الأعراض: {symptoms_text}\n\n"
                "ممنوع منعاً باتاً ذكر أي نسبة مئوية أو رقم احتمالية — "
                "لا توجد بيانات تسمح بحسابها، وأي رقم سيكون مخترعاً. "
                "رتّب الاحتمالات نوعياً فقط (الأقرب للصورة أولاً) مع "
                "توضيح أن الترتيب تقديري ويتغير بالفحص السريري.\n\n"
                "يرجى تقديم:\n"
                "1. الاحتمالات التفريقية مرتبة نوعياً، ولكل احتمال: "
                "ما يؤيده من الأعراض المذكورة، وما يعارضه أو لا يفسّره\n"
                "2. المعلومات الناقصة الحاسمة للتفريق بين الاحتمالات "
                "(أسئلة محددة للمريض)\n"
                "3. علامات الخطورة التي تستدعي الطوارئ فوراً (123) "
                "إن ظهرت\n"
                "4. الفحوصات التي قد يطلبها الطبيب للتفريق (للعلم فقط، "
                "لا طلب مباشر للمريض)\n"
                "5. مستوى الإلحاح (عاجل/متوسط/عادي) والتخصص الطبي المناسب\n"
                "6. نصائح أولية آمنة يمكن اتباعها الآن، من غير أي دواء "
                "أو جرعة\n"
                "واختم بأن هذا تقييم أولي لا يغني عن فحص طبيب مختص."
            )

            if patient_info:
                prompt += (
                    f"\n\nمعلومات المريض:\n"
                    f"- العمر: {patient_info.get('age', 'غير محدد')}\n"
                    f"- الجنس: {patient_info.get('gender', 'غير محدد')}\n"
                    f"- التاريخ المرضي: {patient_info.get('medical_history', 'غير محدد')}"
                )

            analysis = self._chat_complete(
                'chat',
                messages=[
                    {"role": "system", "content": "أنت طبيب متخصص في التشخيص التفريقي الأولي. قدم تحليلاً منظماً باللغة العربية، من غير أي نسب مئوية أو أرقام احتمالية مخترعة، ومن غير تشخيص قاطع أو جرعات."},
                    {"role": "user", "content": prompt}
                ],
                task='symptom_check',
                max_tokens=1200,
                temperature=0.5
            )

            return {
                'success': True,
                'analysis': analysis,
                'symptoms': symptoms,
                'urgency_assessment': self._assess_urgency(analysis),
                'timestamp': datetime.now().isoformat()
            }

        except Exception as e:
            return _failure_dict(e)

    # ──────────────────────────────────────────────
    # تحليل الصوت
    # ──────────────────────────────────────────────
    def transcribe_voice(self, audio_data: bytes, filename: str = None,
                         content_type: str = None) -> str:
        """تفريغ الصوت إلى نص (Whisper) بالامتداد/الميم الحقيقيين.

        يرفع استثناء عند الفشل — المسار يحوّله لخطأ عربي واضح
        بدون استهلاك حصة.
        """
        audio_file = io.BytesIO(audio_data)
        safe_name, mime = audio_filename_and_mime(filename, content_type)
        audio_file.name = safe_name
        return self._transcribe(
            audio_file, language='ar', filename=safe_name, content_type=mime)

    def analyze_voice(self, audio_data: bytes, context: Dict = None,
                      filename: str = None, content_type: str = None,
                      history: List[Dict] = None) -> Dict:
        """تحليل الصوت وتحويله إلى نص ثم معالجته طبياً"""
        try:
            transcribed_text = self.transcribe_voice(
                audio_data, filename=filename, content_type=content_type)

            # معالجة النص المُحوَّل كمحادثة طبية
            assistant_result = self.voice_assistant(
                transcribed_text, context, history=history)
            if not assistant_result.get('success'):
                assistant_result['transcribed_text'] = transcribed_text
                return assistant_result

            return {
                'success': True,
                'transcribed_text': transcribed_text,
                'response': assistant_result.get('response', ''),
                'urgency_level': assistant_result.get('urgency_level', 'عادي'),
                'recommended_specialty': assistant_result.get('recommended_specialty'),
                'follow_up_needed': assistant_result.get('follow_up_needed', False),
                'timestamp': datetime.now().isoformat()
            }

        except Exception as e:
            return _failure_dict(e)

    # ──────────────────────────────────────────────
    # متابعة الأدوية بالذكاء الاصطناعي
    # ──────────────────────────────────────────────
    def analyze_medication_adherence(self, medication_logs: List[Dict], medications: List[Dict]) -> Dict:
        """تحليل التزام المريض بالأدوية وتقديم توصيات"""
        try:
            meds_summary = json.dumps(medications, ensure_ascii=False, indent=2)
            logs_summary = json.dumps(medication_logs[-20:] if len(medication_logs) > 20 else medication_logs,
                                      ensure_ascii=False, indent=2)

            prompt = (
                f"قم بتحليل التزام المريض بالأدوية بناءً على البيانات التالية:\n\n"
                f"الأدوية الموصوفة:\n{meds_summary}\n\n"
                f"سجل التناول الأخير:\n{logs_summary}\n\n"
                "قدم:\n"
                "1. نسبة الالتزام الإجمالية\n"
                "2. الأدوية التي يُفوِّتها المريض بشكل متكرر\n"
                "3. أسباب محتملة للتقصير\n"
                "4. توصيات عملية لتحسين الالتزام\n"
                "5. تحذيرات صحية إذا وُجدت"
            )

            analysis = self._chat_complete(
                'chat',
                messages=[
                    {"role": "system", "content": "أنت صيدلاني ومتخصص في إدارة الأدوية. قدم تقييماً دقيقاً باللغة العربية."},
                    {"role": "user", "content": prompt}
                ],
                task='medication_adherence',
                max_tokens=1000,
                temperature=0.4
            )

            return {
                'success': True,
                'analysis': analysis,
                'timestamp': datetime.now().isoformat()
            }

        except Exception as e:
            return _failure_dict(e)

    # تحذير صريح يرافق كل نتيجة فحص أدوية — فحص مصدري حتمي للمكونات
    # وتكرارها وتعارض الحساسية، وليس قاعدة تفاعلات شاملة.
    DRUG_INTERACTION_DISCLAIMER = (
        'تنبيه: هذا فحص مصدري حتمي لمكونات الأدوية وتكرار المادة '
        'وتعارض الحساسية المسجلة، وليس قاعدة تفاعلات شاملة؛ قد توجد '
        'تفاعلات أخرى لا يكشفها. لا توقف أو تغيّر أي دواء بناءً عليه '
        '— راجع الصيدلي أو الطبيب المعالج قبل أي قرار.'
    )

    def check_drug_interactions(self, medications: List[str],
                                allergies: List[str] = None,
                                current_medications: List[str] = None,
                                egypt_csv_text: str = None,
                                egypt_search=None,
                                openfda_lookup=None) -> Dict:
        """فحص تفاعلات مصدري: حل مكونات + تكرار + حساسية، حتميًا أولاً.

        كل اسم يُحل عبر قاعدة أدوية مصر (scientific_name) أو openFDA
        (generic_name). غير المحلول = «فحص غير مكتمل» بلا حكم سلامة
        وبلا نموذج. عند الاكتمال يشرح النموذج النتائج الحتمية ونصوص
        النشرة فقط مع مصدر كل مكون، ولا قرار إيقاف/تغيير أبدًا؛ وفشل
        النموذج لا يحجب النتيجة الحتمية.
        """
        from src.services.drug_safety import (
            check_drug_safety, deterministic_report)
        check = check_drug_safety(
            medications, allergies=allergies,
            current_medications=current_medications,
            egypt_csv_text=egypt_csv_text, egypt_search=egypt_search,
            openfda_lookup=openfda_lookup)
        report = deterministic_report(check)
        result = {
            'success': True,
            'analysis': report,
            'medications': medications,
            'resolved': check['resolved'],
            'unresolved': check['unresolved'],
            'findings': check['findings'],
            'complete': check['complete'],
            'allergies_considered': check['allergies_considered'],
            'current_medications_considered':
                check['current_medications_considered'],
            'disclaimer': self.DRUG_INTERACTION_DISCLAIMER,
            'timestamp': datetime.now().isoformat(),
        }
        if not check['complete']:
            # بلا مكونات موثقة لا شرح نموذج ولا أي حكم سلامة.
            return result
        label_texts = []
        for drug in check['resolved']:
            for key, text in (drug.get('label_sections') or {}).items():
                label_texts.append(
                    f"[{drug['input']} — {key} — المصدر: {drug['source']}] "
                    f"{text[:900]}")
        try:
            explanation = self._chat_complete(
                'chat',
                messages=[
                    {"role": "system", "content": (
                        "أنت صيدلاني يشرح بالعربية نتائج فحص حتمي جاهزة. "
                        "اشرح فقط النتائج الحتمية ونصوص النشرة المرفقة، "
                        "واذكر مصدر كل مكون كما هو مكتوب. ممنوع اختراع "
                        "مكونات أو تفاعلات غير مذكورة، وممنوع ادعاء أن "
                        "الجمع آمن، وممنوع اقتراح إيقاف دواء أو تغيير "
                        "جرعته أو بديل بجرعة — التوجيه للصيدلي/الطبيب. "
                        "لا تذكر أي نسبة أو رقم احتمالية.")},
                    {"role": "user", "content": (
                        "نتائج الفحص الحتمي:\n" + report
                        + ("\n\nنصوص نشرة ذات صلة:\n"
                           + "\n".join(label_texts) if label_texts else "")
                        + "\n\nاشرح باختصار ما تعنيه هذه النتائج وما "
                          "يجب سؤال الصيدلي/الطبيب عنه.")},
                ],
                task='drug_interaction',
                max_tokens=800,
                temperature=0.3,
            )
            if explanation and str(explanation).strip():
                result['analysis'] = (
                    report + "\n\nشرح مبسط:\n" + str(explanation).strip())
        except Exception:
            # النتيجة الحتمية قائمة بذاتها — فشل الشرح لا يحجبها.
            result['explanation_unavailable'] = True
        return result

    # ──────────────────────────────────────────────
    # Family Health Manager - تحليل صحة الأسرة
    # ──────────────────────────────────────────────
    def analyze_family_health(self, family_members: List[Dict]) -> Dict:
        """تحليل الصحة العامة للأسرة وتقديم توصيات"""
        try:
            family_data = json.dumps(family_members, ensure_ascii=False, indent=2)

            analysis = self._chat_complete(
                'chat',
                messages=[
                    {"role": "system", "content": "أنت طبيب أسرة متخصص في الرعاية الصحية الشاملة. قدم تحليلاً دقيقاً باللغة العربية."},
                    {"role": "user", "content": (
                        f"قم بتحليل الوضع الصحي للأسرة بناءً على البيانات التالية:\n{family_data}\n\n"
                        "قدم:\n"
                        "1. ملخص الوضع الصحي لكل فرد\n"
                        "2. الأمراض المشتركة في الأسرة (الوراثية المحتملة)\n"
                        "3. التوصيات الوقائية لكل فرد حسب عمره\n"
                        "4. الفحوصات الدورية المقترحة\n"
                        "5. نمط الحياة الصحي المناسب للأسرة"
                    )}
                ],
                task='family_health',
                max_tokens=1500,
                temperature=0.5
            )

            return {
                'success': True,
                'analysis': analysis,
                'members_count': len(family_members),
                'timestamp': datetime.now().isoformat()
            }

        except Exception as e:
            return _failure_dict(e)

    def generate_health_report(self, patient_data: Dict) -> Dict:
        """إنتاج تقرير صحي شامل"""
        try:
            report_text = self._chat_complete(
                'chat',
                messages=[
                    {"role": "system", "content": "أنت طبيب متخصص في كتابة التقارير الطبية الشاملة باللغة العربية."},
                    {"role": "user", "content": (
                        f"أنتج تقريراً صحياً شاملاً للمريض:\n"
                        f"الاسم: {patient_data.get('name','غير محدد')}\n"
                        f"العمر: {patient_data.get('age','غير محدد')}\n"
                        f"الجنس: {patient_data.get('gender','غير محدد')}\n"
                        f"الأمراض المزمنة: {patient_data.get('chronic_diseases','لا توجد')}\n"
                        f"الأدوية الحالية: {patient_data.get('medications','لا توجد')}\n"
                        f"آخر فحص: {patient_data.get('last_checkup','غير معروف')}\n\n"
                        "التقرير يشمل: ملخص الحالة، التوصيات، الفحوصات المطلوبة، نمط الحياة المقترح."
                    )}
                ],
                task='health_report',
                max_tokens=1200,
                temperature=0.3
            )

            return {
                'success': True,
                'report': report_text,
                'timestamp': datetime.now().isoformat()
            }

        except Exception as e:
            return _failure_dict(e)

    # ──────────────────────────────────────────────
    # تحليل المستندات الطبية (تقارير، وصفات، نتائج)
    # ──────────────────────────────────────────────
    def analyze_medical_document(self, image_data: bytes, doc_type: str = 'general',
                                  patient_info: dict = None,
                                  mime_type: str = 'image/jpeg',
                                  history: List[Dict] = None) -> dict:
        """تحليل مستند طبي بلغة مبسطة — صورة أو PDF.

        PDF يُرسل inline بميم application/pdf إلى Gemini فقط (واجهته
        المتوافقة مع OpenAI تقبله كـdata URI)؛ مزوّد الاحتياط لا يفهم
        PDF فلا يُرسل إليه أبداً، وغياب Gemini يعني خطأ عربياً واضحاً.
        """
        try:
            is_pdf = (mime_type or '').lower() == 'application/pdf'
            if is_pdf and not os.getenv(PROVIDERS['gemini']['key_env']):
                return {
                    'success': False,
                    'error': ('تحليل ملفات PDF غير متاح حالياً. '
                              'ارفع المستند كصورة JPG أو PNG بدلاً من ذلك.'),
                    'timestamp': datetime.now().isoformat(),
                }
            image_base64 = base64.b64encode(image_data).decode('utf-8')
            system_prompt = _document_analysis_prompt(doc_type)
            user_text = (
                "حلّل هذا المستند/الصورة الطبية بالتنظيم المطلوب. "
                f"تلميح النوع من المستخدم: {doc_type}")
            if patient_info:
                user_text += (
                    f"\n\nمعلومات المريض:\n"
                    f"- العمر: {patient_info.get('age', 'غير محدد')}\n"
                    f"- الجنس: {patient_info.get('gender', 'غير محدد')}\n"
                )
            conversation_context = history_context_text(history)
            if conversation_context:
                user_text += (
                    "\n\nسياق نفس المحادثة قبل هذا المرفق — اربط التحليل به "
                    "وقارن بالمرفقات أو الأعراض السابقة عند الصلة، لكن حلّل "
                    "المرفق الحالي من محتواه نفسه ولا تفترض أنه لنفس الشخص "
                    "إذا تعارضت البيانات:\n" + conversation_context)
            messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": [
                    {"type": "text", "text": user_text},
                    {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{image_base64}"}}
                ]}
            ]
            result_text = self._chat_complete(
                'vision', messages,
                providers=['gemini'] if is_pdf else None,
                task='document_analysis',
                max_tokens=1000, temperature=0.2,
            )
            return {
                'success': True,
                'analysis': result_text,
                'doc_type': doc_type,
                'urgency_level': self._assess_urgency(result_text),
                'recommendations': self._extract_recommendations(result_text),
                'timestamp': datetime.now().isoformat(),
            }
        except Exception as e:
            return _failure_dict(e)

    # ──────────────────────────────────────────────
    # استخراج بيانات منظمة من مستند طبي (للحفظ في الملف الطبي)
    # ──────────────────────────────────────────────
    def extract_record_entries(self, image_data: bytes, doc_type: str = 'general',
                               patient_info: dict = None,
                               mime_type: str = 'image/jpeg') -> dict:
        """استخراج بيانات منظمة من صورة مستند طبي بصيغة JSON صارمة.

        لا يحفظ شيئاً في قاعدة البيانات — يرجع مسودة للمراجعة فقط.
        لا يخترع أي قيمة: المفقود يُحذف أو null. اسم المريض كما هو مكتوب
        في المستند يُرجع في patient_name_on_document (أو null إن لم يوجد).
        """
        try:
            image_base64 = base64.b64encode(image_data).decode('utf-8')
            system_prompt = (
                "أنت مساعد استخراج بيانات طبية. مهمتك قراءة المستند الطبي في الصورة "
                "وإرجاع بيانات منظمة بصيغة JSON فقط — بدون أي نص آخر قبل JSON أو بعده، "
                "وبدون شرح.\n\n"
                "القواعد:\n"
                "- استخرج فقط ما هو مكتوب فعلاً في المستند. لا تخترع أي قيمة أبداً.\n"
                "- القيمة المفقودة تُحذف من العنصر أو تُترك null — لا تملأها بتخمين.\n"
                "- التواريخ بصيغة YYYY-MM-DD إن وُجدت، وإلا null.\n"
                "- أعد فقط الأقسام التي وجدت فيها بيانات؛ احذف الأقسام الفارغة.\n"
                "- patient_name_on_document: اسم المريض كما هو مكتوب تماماً في المستند، "
                "أو null إن لم يكن هناك اسم مريض في المستند.\n"
                "- لقيم التحاليل: إن كان واضحاً أن القيمة خارج المعدل المرجعي أو مميزة "
                "كغير طبيعية في التقرير ضع \"abnormal\": true وإلا false.\n"
                "- لأنواع الأشعة استخدم أحد: xray, mri, ct, ultrasound, pet, mammo "
                "إن أمكن التحديد، وإلا وصفاً قصيراً.\n\n"
                "الشكل المطلوب:\n"
                "{\n"
                '  "patient_name_on_document": "string أو null",\n'
                '  "lab_tests": [{"test_name": "...", "value": "...", "unit": "...", '
                '"reference_range": "...", "test_date": "YYYY-MM-DD أو null", '
                '"lab_name": "...", "notes": "...", "abnormal": true/false}],\n'
                '  "medications": [{"name": "...", "dosage": "...", "frequency": "...", '
                '"start_date": "YYYY-MM-DD أو null", "prescribing_doctor": "...", "notes": "..."}],\n'
                '  "diseases": [{"name": "...", "status": "active/chronic/resolved", '
                '"diagnosis_date": "YYYY-MM-DD أو null", "treating_doctor": "...", '
                '"hospital": "...", "notes": "..."}],\n'
                '  "vaccinations": [{"vaccine_name": "...", "disease_prevented": "...", '
                '"dose_number": 1, "date_given": "YYYY-MM-DD أو null", "provider": "...", '
                '"notes": "..."}],\n'
                '  "radiology": [{"scan_type": "xray/mri/ct/ultrasound/pet/mammo", '
                '"body_part": "...", "scan_date": "YYYY-MM-DD أو null", "facility": "...", '
                '"findings": "...", "impression": "...", "recommendation": "...", "notes": "..."}],\n'
                '  "allergies": [{"allergen": "...", "severity": "mild/moderate/severe", '
                '"reaction": "...", "notes": "..."}]\n'
                "}"
            )
            user_text = f"استخرج البيانات المنظمة من هذا المستند الطبي (نوعه: {doc_type}) بصيغة JSON فقط."
            if patient_info:
                user_text += (
                    f"\n\nمعلومات المريض (للسياق فقط، لا تستخرجها كبيانات):\n"
                    f"- العمر: {patient_info.get('age', 'غير محدد')}\n"
                    f"- الجنس: {patient_info.get('gender', 'غير محدد')}"
                )
            messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": [
                    {"type": "text", "text": user_text},
                    {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{image_base64}"}}
                ]}
            ]
            raw_text = self._chat_complete(
                'vision', messages, task='record_extraction',
                max_tokens=2000, temperature=0.2,
            )
            parsed = _parse_strict_json(raw_text)
            if parsed is None:
                return {
                    'success': False,
                    'error': 'تعذر استخراج بيانات منظمة من المستند. حاول بصورة أوضح.',
                    'timestamp': datetime.now().isoformat(),
                }
            return {
                'success': True,
                'extraction': _sanitize_extraction(parsed),
                'doc_type': doc_type,
                'timestamp': datetime.now().isoformat(),
            }
        except Exception as e:
            return _failure_dict(e)

    # ──────────────────────────────────────────────
    # تلخيص الملف الطبي لسياق الشات
    # ──────────────────────────────────────────────
    def build_record_context(self, summary: Dict, message: str = None,
                             family_members=None, appointments=None) -> str:
        """سياق ملف مختار الأقسام حسب قصد الرسالة (Medical Context).

        بلا رسالة (مساعد الطبيب): كل الأقسام ذات الصلة بسقوف لكل قسم
        و«يوجد N إضافيًا» بدل القصّ الأعمى. لا مرفقات base64 أبدًا،
        والأسرة فقط عند سؤال عنهم.
        """
        from src.services.medical_context import build_medical_context
        return build_medical_context(
            summary, message=message, family_members=family_members,
            appointments=appointments)['text']

    def build_medical_context(self, summary: Dict, message: str = None,
                              family_members=None, appointments=None) -> Dict:
        """نفس السياق مع حالة الشارة والأقسام المستخدمة فعلاً."""
        from src.services.medical_context import build_medical_context
        return build_medical_context(
            summary, message=message, family_members=family_members,
            appointments=appointments)

    def symptom_checker_with_followup(self, symptoms: list, patient_info: dict = None,
                                       conversation_history: list = None,
                                       image_data: bytes = None,
                                       image_mime: str = 'image/jpeg') -> dict:
        """فحص الأعراض مع أسئلة متابعة ودعم الصور"""
        try:
            system_prompt = (
                "أنت طبيب متخصص في فحص الأعراض. دورك:\n"
                "1. تقييم الأعراض المذكورة بدقة\n"
                "2. طرح أسئلة متابعة دقيقة لتحسين التقييم\n"
                "3. تقدير مستوى الإلحاح: عاجل / متوسط / عادي\n"
                "4. اقتراح التخصص الطبي المناسب\n"
                "5. اقتراح الخطوات التالية الواضحة\n\n"
                "قواعد:\n"
                "- لا تقدم تشخيصاً نهائياً قاطعاً، وممنوع أي نسبة مئوية أو رقم احتمالية مخترع — الاحتمالات نوعية مع ما يؤيدها وما يعارضها والمعلومات الناقصة\n"
                "- اعرض دائماً: 'هذا تقييم أولي — يجب مراجعة طبيب مختص'\n"
                "- في حالات الطوارئ: وجّه فوراً لاستدعاء الإسعاف (123)\n"
                "- اطرح سؤالاً أو سؤالين في نهاية كل رد لتوضيح الصورة"
            )
            messages = [{"role": "system", "content": system_prompt}]
            if patient_info:
                ctx = (
                    f"معلومات المريض: عمر={patient_info.get('age','غير محدد')}, "
                    f"جنس={patient_info.get('gender','غير محدد')}, "
                    f"تاريخ مرضي={patient_info.get('medical_history','غير محدد')}"
                )
                messages.append({"role": "system", "content": ctx})
            current_text = "\n".join(str(s).strip() for s in symptoms if str(s).strip())
            messages.extend(compact_history(
                conversation_history, current_input=current_text))
            symptom_text = "الأعراض التي أشعر بها:\n" + "\n".join(f"- {s}" for s in symptoms if s)
            if image_data:
                image_base64 = base64.b64encode(image_data).decode('utf-8')
                messages.append({"role": "user", "content": [
                    {"type": "text", "text": symptom_text + "\n\nأرفقت صورة للمنطقة المصابة."},
                    {"type": "image_url", "image_url": {"url": f"data:{image_mime};base64,{image_base64}"}}
                ]})
            else:
                messages.append({"role": "user", "content": symptom_text})
            result_text = self._chat_complete(
                'vision' if image_data else 'chat', messages,
                task='symptom_check_image' if image_data else 'symptom_check',
                max_tokens=1000, temperature=0.5,
            )
            analysis = self._analyze_assistant_response(result_text)
            return {
                'success': True,
                'analysis': result_text,
                'urgency_assessment': analysis['urgency_level'],
                'recommended_specialty': analysis['recommended_specialty'],
                'follow_up_needed': analysis['follow_up_needed'],
                'timestamp': datetime.now().isoformat(),
            }
        except Exception as e:
            return _failure_dict(e)



    # ──────────────────────────────────────────────
    # مساعد الطبيب (دفعة 2): ملخص ملف + تفريقي منظم
    # القرار النهائي للطبيب — المخرجات مسودة مراجعة فقط.
    # ──────────────────────────────────────────────
    def doctor_assistant(self, record_context: str, symptoms: str = '') -> Dict:
        """ملخص ملف مريض وتشخيص تفريقي منظم لطبيبه المعالج.

        record_context مبني خادمياً من ملف المريض من غير أي بيانات
        تعريفية (لا اسم/هاتف/رقم قومي). لا نسب احتمالية، لا جرعات،
        لا خطة علاج آمرة — الطبيب يقبل/يعدل/يرفض والقرار له وحده.
        """
        system_prompt = (
            "أنت مساعد سريري لطبيب معالج يراجع ملف مريضه. مهمتك مسودة "
            "مراجعة فقط، والقرار النهائي للطبيب وحده.\n"
            "أعد JSON فقط بهذا الشكل:\n"
            '{"summary": "ملخص موجز للملف في نقاط نصية", '
            '"differential": [{"condition": "...", "supporting": "...", '
            '"against": "...", "suggested_tests": "..."}], '
            '"red_flags": ["..."], "missing_info": ["..."]}\n'
            "قواعد صارمة:\n"
            "- التفريقي مرتب من الأرجح للأقل، بحد أقصى 5 احتمالات، وبلا "
            "أي نسبة مئوية أو رقم احتمالية.\n"
            "- لا جرعات ولا وصف علاج ولا أوامر؛ suggested_tests اقتراحات "
            "فحوص للنظر فيها فقط.\n"
            "- لا تخترع بيانات غير موجودة في الملخص أو الأعراض؛ الناقص "
            "يُذكر في missing_info.\n"
            "- إن لم تُدخل أعراض، فالتفريقي مبني على الملخص فقط واذكر "
            "ذلك في missing_info.\n"
            "- بالعربية المهنية الموجزة."
        )
        user_text = record_context or 'الملف فارغ حالياً.'
        if symptoms:
            user_text += f"\n\nأعراض/ملاحظات أدخلها الطبيب:\n{symptoms}"
        try:
            raw = self._chat_complete(
                'chat',
                [{"role": "system", "content": system_prompt},
                 {"role": "user", "content": user_text}],
                task='doctor_assistant', max_tokens=1400, temperature=0.3,
            )
        except Exception as exc:  # noqa: BLE001 — failure_dict يصنف الرد
            return _failure_dict(exc)
        parsed = _parse_strict_json(raw)
        if not parsed or not str(parsed.get('summary') or '').strip():
            return {
                'success': False,
                'error': 'تعذر توليد ملخص منظم حالياً — حاول مرة أخرى.',
            }

        def _text(value, limit=1500):
            return str(value).strip()[:limit] if value else ''

        def _text_list(value, limit=8):
            if not isinstance(value, list):
                return []
            return [_text(item, 300) for item in value[:limit]
                    if str(item or '').strip()]

        differential = []
        raw_diff = parsed.get('differential')
        if isinstance(raw_diff, list):
            for item in raw_diff[:5]:
                if not isinstance(item, dict):
                    continue
                condition = _text(item.get('condition'), 200)
                if not condition:
                    continue
                differential.append({
                    'condition': condition,
                    'supporting': _text(item.get('supporting')),
                    'against': _text(item.get('against')),
                    'suggested_tests': _text(item.get('suggested_tests')),
                })
        return {
            'success': True,
            'summary': _text(parsed.get('summary'), 3000),
            'differential': differential,
            'red_flags': _text_list(parsed.get('red_flags')),
            'missing_info': _text_list(parsed.get('missing_info')),
            'disclaimer': (
                'مسودة مساعدة بالذكاء الاصطناعي لمراجعة الطبيب — القرار '
                'النهائي للطبيب المعالج وحده، ولا تُعتمد إلا بعد قبوله.'
            ),
        }
