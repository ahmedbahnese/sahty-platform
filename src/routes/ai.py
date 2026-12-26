"""
مسارات API لخدمات الذكاء الاصطناعي
"""

from flask import Blueprint, request, jsonify, current_app, g, Response
from werkzeug.utils import secure_filename
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo
import json
import re

from src.routes.auth import token_required, optional_token
from src.models.patient import Patient, Allergy
from src.models.medication import Medication, MedicationLog
from src.models.medical_record import (
    Disease, Surgery, Vaccination, LabTest, Radiology, MedicalHistory,
    VitalSignsReading, VisitLog)
from src.models.user import db
from sqlalchemy import or_, text
from src.models.ai_usage import AIDailyUsage
from src.models.appointment import Appointment
from src.models.doctor import Doctor
from src.models.notification import Notification
from src.services.ai_service import AIService, failure_dict
from src.services.ai_orchestrator import record_safety_event
from src.models.ai_ops import AIConversation, AIMessage, AIReviewRecord
from src.models.patient import MedicalRecord
from src.models.family_health import FamilyGroup, FamilyMember
from src.services.ai_knowledge import (
    DrugInfoError, RAG_STATUS, ensure_ai_batch2_tables, lookup_drug_info,
    search_egypt_drugs, seed_knowledge_sources, valid_drug_name)
from src.services.storage_service import StorageError, get_storage_service
from src.services.conversation_context import normalize_history
from src.services.medical_context import (
    build_medical_context, detect_sections, is_lab_summary_request,
    penicillin_allergy_guard, summarize_labs)

ai_bp = Blueprint('ai', __name__, url_prefix='/api/ai')

# Lazy singleton — created on first request so missing API key doesn't crash startup
_ai_service = None

def get_ai_service():
    global _ai_service
    if _ai_service is None:
        _ai_service = AIService()
    return _ai_service


@ai_bp.after_request
def _map_provider_limit_to_429(response):
    """A provider free-limit failure surfaces as HTTP 429 (not a 200 with an error body)."""
    if response.is_json:
        body = response.get_json(silent=True) or {}
        if isinstance(body, dict) and body.get('code') == 'ai_provider_limit':
            response.status_code = 429
    return response


# ────────────────────────────────────────────────────
# الحصة اليومية المجانية للذكاء الاصطناعي
# مجانية بالكامل للمستخدم، وتتجدد كل يوم في منتصف الليل
# بتوقيت القاهرة. الحدود: 20 رسالة شات + 5 تحليل صور +
# 10 فحص أعراض + 100 رسالة دعم نفسي يومياً لكل مستخدم (والضيوف بنفس الحدود
# حسب عنوان IP). لا تُحتسب المحاولات الفاشلة.
# ────────────────────────────────────────────────────
CAIRO_TZ = ZoneInfo('Africa/Cairo')

AI_DAILY_LIMITS = {'chat': 20, 'image': 5, 'symptom': 10, 'mental': 100}
AI_BUCKET_LABELS = {'chat': 'رسائل الشات', 'image': 'تحليل الصور', 'symptom': 'فحص الأعراض', 'mental': 'رسائل الدعم النفسي'}


def _cairo_today():
    return datetime.now(CAIRO_TZ).date()


def _cairo_next_midnight_iso():
    nxt = datetime.combine(_cairo_today() + timedelta(days=1), time.min, tzinfo=CAIRO_TZ)
    return nxt.isoformat()


def _usage_key(current_user):
    if current_user is not None:
        return {'user_id': current_user.id}
    # X-Real-IP تضبطه المنصة ولا يستطيع العميل تزويره كأول قيمة في
    # X-Forwarded-For؛ لا نثق بترويسة يرسلها العميل لمفتاح حصة الضيف.
    ip = (request.headers.get('X-Real-IP', '').strip()
          or request.remote_addr or 'unknown')
    return {'guest_key': f'ip:{ip}'}


def _get_or_create_usage(current_user):
    key = _usage_key(current_user)
    today = _cairo_today()
    try:
        row = AIDailyUsage.query.filter_by(usage_date=today, **key).first()
    except Exception:
        # The table may not exist yet if migration 0007 was never applied to
        # this database (the app does not run migrations on Vercel cold start).
        # Create just this table, then retry once instead of failing the request.
        db.session.rollback()
        try:
            AIDailyUsage.__table__.create(db.engine, checkfirst=True)
        except Exception:
            pass
        try:
            # Migration 0009's column may also be missing on a DB that never
            # ran Alembic upgrades — add it idempotently before retrying, so
            # the new mental bucket cannot break the older AI endpoints.
            db.session.execute(text(
                "ALTER TABLE ai_daily_usage "
                "ADD COLUMN IF NOT EXISTS mental_count INTEGER NOT NULL DEFAULT 0"
            ))
            db.session.commit()
        except Exception:
            db.session.rollback()
        row = AIDailyUsage.query.filter_by(usage_date=today, **key).first()
    if row is None:
        row = AIDailyUsage(usage_date=today, **key)
        db.session.add(row)
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            row = AIDailyUsage.query.filter_by(usage_date=today, **key).first()
    return row


def _usage_payload(current_user):
    row = _get_or_create_usage(current_user)
    out = {}
    for bucket, limit in AI_DAILY_LIMITS.items():
        # الحدود نفسها لا تخرج للواجهة (قرار أحمد) — التوفر فقط.
        out[bucket] = {'available': getattr(row, f'{bucket}_count') < limit}
    out['resets_at'] = _cairo_next_midnight_iso()
    out['date'] = str(_cairo_today())
    return out


def _require_quota(current_user, bucket):
    """Return a 429 response if today's free quota for the bucket is used up."""
    row = _get_or_create_usage(current_user)
    if getattr(row, f'{bucket}_count') >= AI_DAILY_LIMITS[bucket]:
        return jsonify({
            'success': False,
            'code': 'ai_daily_limit',
            # موعد التجديد فقط — لا عدد للحد اليومي في الرسالة.
            'error': (
                'انتهت حصتك المجانية لهذه الخدمة اليوم. '
                'تتجدد الحصة في الساعة 12:00 منتصف الليل بتوقيت القاهرة، '
                'وباقي خدمات التطبيق (الدليل، الحجوزات، الأدوية) تعمل كالمعتاد.'
            ),
            'bucket': bucket,
            'resets_at': _cairo_next_midnight_iso(),
        }), 429
    return None


def _consume_quota(current_user, bucket):
    """زيادة ذرية مشروطة بالحد: UPDATE واحد لا قراءة-ثم-كتابة، فلا
    تضيع زيادات متوازية ولا يتجاوز العداد الحد مهما تزامنت الطلبات."""
    row = _get_or_create_usage(current_user)
    column = getattr(AIDailyUsage, f'{bucket}_count')
    updated = (db.session.query(AIDailyUsage)
               .filter(AIDailyUsage.id == row.id,
                       column < AI_DAILY_LIMITS[bucket])
               .update({column: column + 1}, synchronize_session=False))
    db.session.commit()
    return bool(updated)

ALLOWED_IMAGE_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'bmp', 'tiff', 'webp'}
# mp4/aac: تسجيل سفاري/آيفون، mpeg: بعض مسجلات أندرويد
ALLOWED_AUDIO_EXTENSIONS = {'webm', 'mp3', 'wav', 'ogg', 'm4a', 'flac',
                            'mp4', 'aac', 'mpeg'}
MAX_FILE_SIZE = 20 * 1024 * 1024  # 20 MB
# PDF لا يُضغط خادمياً ويُرسل inline للنموذج — سقف واضح تحت حد
# جسم الطلب في Vercel (4.5MB) حتى لا يصل المستخدم خطأ 413 غامض.
MAX_PDF_SIZE = 4 * 1024 * 1024  # 4 MB

_IMAGE_MIME_BY_EXT = {
    'png': 'image/png', 'jpg': 'image/jpeg', 'jpeg': 'image/jpeg',
    'gif': 'image/gif', 'bmp': 'image/bmp', 'tiff': 'image/tiff',
    'webp': 'image/webp',
}

_HEIC_ERROR = (
    'صيغة HEIC (صور آيفون) غير مدعومة على الخادم حالياً. '
    'حوّل الصورة إلى JPG أو PNG ثم ارفعها مرة أخرى — '
    'من الآيفون: شارك الصورة واختر حفظ كـJPEG، أو غيّر إعداد '
    'الكاميرا إلى «الأكثر توافقاً».'
)


def _allowed(filename, allowed_set):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in allowed_set


def _file_extension(filename):
    if filename and '.' in filename:
        return filename.rsplit('.', 1)[1].strip().lower()
    return ''


def _is_heic(filename):
    return _file_extension(filename) in ('heic', 'heif')


def _ensure_error(result, fallback='تعذر إتمام الطلب حالياً. حاول مرة أخرى بعد قليل.'):
    """حقل error عربي دائماً عند الفشل — الواجهة تعرضه مباشرة."""
    if isinstance(result, dict) and not result.get('success') \
            and not result.get('error'):
        result['error'] = fallback
    return result


def _parse_history(raw):
    """history اختياري: كل سياق الجلسة، ويضغطه الخادم تدريجياً عند الحاجة.

    يقبل قائمة JSON في حقل multipart أو قائمة جاهزة، ويحتفظ بنوع كل دور
    (نص/فويس/مرفق/تحليل مرفق/تنفيذ ملف) حتى يرتبط ببعضه في النموذج.
    """
    return normalize_history(raw)


@ai_bp.before_request
def require_clinical_ai_review():
    """Do not expose unvalidated clinical AI workflows by default."""
    # usage + معلومات دواء openFDA + روابط المصادر: ليست AI سريرياً،
    # فلا تُحجب ببوابة مراجعة الذكاء الاصطناعي.
    if request.path in ('/api/ai/usage', '/api/ai/drug-info',
                        '/api/ai/knowledge-sources'):
        return None
    # أدوات حجز الأطباء بيانات/حجز حقيقي لا AI سريري — لا تُحجب بالبوابة.
    if request.path.startswith('/api/ai/booking'):
        return None
    if (
        current_app.config.get('SAHTY_PRODUCTION_LIKE', False)
        and not current_app.config.get('SAHTY_CLINICAL_AI_ENABLED', False)
    ):
        return jsonify({
            'success': False,
            'code': 'clinical_ai_unavailable',
            'error': 'خدمات الذكاء الاصطناعي الطبي غير متاحة حالياً حتى استكمال مراجعة السلامة والخصوصية.',
        }), 503


@ai_bp.route('/usage', methods=['GET'])
@optional_token
def ai_usage(current_user):
    """الحصة اليومية المجانية المتبقية — تتجدد في منتصف الليل بتوقيت القاهرة."""
    return jsonify({'success': True, 'usage': _usage_payload(current_user)})


@ai_bp.route('/tts', methods=['POST'])
@optional_token
def ai_tts(current_user):
    """صوت مسجل محفوظ (امرأة/رجل) لرد المساعد — Groq Orpheus المجاني.

    الصوت خاص: private/no-store، وكاش ذاكرة قصير بمفتاح بصمة بلا نص.
    الفشل يرجع كوداً واضحاً فتستخدم الواجهة صوت المتصفح بديلاً.
    """
    from src.services.tts_service import TTSError, synthesize_saved_voice
    data = request.get_json(silent=True) or {}
    try:
        audio, voice, cached = synthesize_saved_voice(
            data.get('text', ''), data.get('gender', 'female'))
    except TTSError as exc:
        from src.services.tts_service import _last_edge_error
        return jsonify({'success': False, 'code': exc.code,
                        'error': exc.message,
                        'edge': _last_edge_error[0]}), exc.status
    response = Response(audio, mimetype=(
        'audio/wav' if audio.startswith(b'RIFF') else 'audio/mpeg'))
    response.headers['Cache-Control'] = 'private, no-store'
    response.headers['X-Sahty-Voice'] = voice
    response.headers['X-Sahty-Voice-Cache'] = 'hit' if cached else 'miss'
    return response


# ── أدوات حجز الأطباء داخل المساعد (backend حقيقي) ────────────────────
# search_doctors / get_doctor_details / get_doctor_availability /
# get_clinic_locations / create_appointment / get_appointment_status /
# cancel_appointment — انظر src/services/assistant_booking.py.
# الإنشاء والإلغاء يتطلبان confirmed=true صراحة من المريض.

def _booking_call(fn, *args, **kwargs):
    from src.services.assistant_booking import BookingError
    try:
        return jsonify({'success': True, **fn(*args, **kwargs)})
    except BookingError as exc:
        db.session.rollback()
        payload = {'success': False, 'error': exc.message,
                   'message': exc.message}
        if exc.code:
            payload['code'] = exc.code
        return jsonify(payload), exc.status


@ai_bp.route('/booking/search', methods=['POST'])
@optional_token
def booking_search(current_user):
    from src.services.assistant_booking import search_doctors
    data = request.get_json(silent=True) or {}
    return _booking_call(
        search_doctors,
        specialty=str(data.get('specialty') or '').strip(),
        area=str(data.get('area') or '').strip())


@ai_bp.route('/booking/doctors/<int:doctor_id>', methods=['GET'])
@optional_token
def booking_doctor_details(current_user, doctor_id):
    from src.services.assistant_booking import get_doctor_details
    return _booking_call(get_doctor_details, doctor_id)


@ai_bp.route('/booking/doctors/<int:doctor_id>/availability',
             methods=['GET'])
@optional_token
def booking_doctor_availability(current_user, doctor_id):
    from src.services.assistant_booking import get_doctor_availability
    return _booking_call(get_doctor_availability, doctor_id,
                         days=request.args.get('days', 14, type=int))


@ai_bp.route('/booking/doctors/<int:doctor_id>/clinics', methods=['GET'])
@optional_token
def booking_doctor_clinics(current_user, doctor_id):
    from src.services.assistant_booking import get_clinic_locations
    return _booking_call(get_clinic_locations, doctor_id)


@ai_bp.route('/booking/appointments', methods=['POST'])
@token_required
def booking_create_appointment(current_user):
    from src.services.assistant_booking import create_appointment
    data = request.get_json(silent=True) or {}
    return _booking_call(
        create_appointment, current_user,
        doctor_id=data.get('doctor_id'),
        appointment_date=data.get('appointment_date'),
        appointment_type=data.get('appointment_type') or 'in_person',
        confirmed=data.get('confirmed') is True,
        clinic_id=data.get('clinic_id'),
        reason=data.get('reason'))


@ai_bp.route('/booking/appointments', methods=['GET'])
@token_required
def booking_my_appointments(current_user):
    from src.services.assistant_booking import list_my_appointments
    return _booking_call(list_my_appointments, current_user)


@ai_bp.route('/booking/appointments/<int:appointment_id>', methods=['GET'])
@token_required
def booking_appointment_status(current_user, appointment_id):
    from src.services.assistant_booking import get_appointment_status
    return _booking_call(get_appointment_status, current_user,
                         appointment_id)


@ai_bp.route('/booking/appointments/<int:appointment_id>/cancel',
             methods=['POST'])
@token_required
def booking_cancel_appointment(current_user, appointment_id):
    from src.services.assistant_booking import cancel_appointment
    data = request.get_json(silent=True) or {}
    return _booking_call(
        cancel_appointment, current_user, appointment_id,
        confirmed=data.get('confirmed') is True,
        reason=data.get('reason'))


# ────────────────────────────────────────────────────
# المساعد الذكي (نصي)
# ────────────────────────────────────────────────────
def _build_chat_context(current_user):
    """Build patient context dict for AI calls. Safe to call with current_user=None."""
    if current_user is None:
        return {'user_id': None, 'user_type': 'guest'}
    context = {'user_id': current_user.id, 'user_type': current_user.user_type,
               'assistant_name': getattr(current_user, 'assistant_name', None)}
    if current_user.user_type == 'patient':
        patient = Patient.query.filter_by(user_id=current_user.id).first()
        if patient:
            from datetime import date
            age = __import__('src.services.age', fromlist=['calc_age']).calc_age(patient.date_of_birth) if patient.date_of_birth else None
            context.update({'age': age, 'gender': patient.gender, 'blood_type': patient.blood_type})
    return context


_ARABIC_NAME_DIACRITICS = re.compile(r'[\u064b-\u0652\u0670\u0640]')
_NAME_PREFIXES = ('دكتور', 'د.', 'د', 'أستاذ', 'أ.', 'استاذ')


def _normalize_arabic_name(name):
    """Normalize an Arabic personal name for comparison: unify alef forms
    (أ/إ/آ → ا) and teh marbuta (ة → ه), strip diacritics/tatweel, drop
    honorific prefixes, collapse whitespace. Returns '' for empty input."""
    if not name:
        return ''
    s = _ARABIC_NAME_DIACRITICS.sub('', str(name))
    s = s.translate(str.maketrans({'أ': 'ا', 'إ': 'ا', 'آ': 'ا', 'ة': 'ه', 'ى': 'ي'}))
    s = re.sub(r'[^\w\s]', ' ', s, flags=re.UNICODE)
    parts = s.split()
    while parts and parts[0] in _NAME_PREFIXES:
        parts.pop(0)
    return ' '.join(parts)


def _check_name_match(doc_name, account_name):
    """Compare the name printed on a document with the account holder's name.

    Returns True (match), False (mismatch), or None (unknown — no name on
    the document). Comparison tolerates minor Arabic spelling variation.
    """
    if not doc_name or not str(doc_name).strip():
        return None
    return _normalize_arabic_name(doc_name) == _normalize_arabic_name(account_name)


def _strip_attachments(rows):
    """إزالة مرفقات base64 من صفوف الملخص — لا تدخل سياق النموذج أبدًا."""
    clean = []
    for row in rows:
        row = dict(row)
        row.pop('attachment_data', None)
        row.pop('report_data', None)
        clean.append(row)
    return clean


def _load_record_summary(patient):
    """Load the logged-in patient's OWN record only (never another's)."""
    history = MedicalHistory.query.filter_by(patient_id=patient.id).first()
    try:
        vitals = VitalSignsReading.query.filter_by(
            patient_id=patient.id).order_by(
                VitalSignsReading.reading_date.desc()).all()
    except Exception:
        db.session.rollback()
        vitals = []
    try:
        visits = VisitLog.query.filter_by(patient_id=patient.id).order_by(
            VisitLog.visit_date.desc()).all()
    except Exception:
        db.session.rollback()
        visits = []
    return {
        'patient': patient.to_dict(),
        'diseases': _strip_attachments(
            [d.to_dict() for d in Disease.query.filter_by(patient_id=patient.id).order_by(Disease.diagnosis_date.desc()).all()]),
        'surgeries': _strip_attachments(
            [s.to_dict() for s in Surgery.query.filter_by(patient_id=patient.id).order_by(Surgery.surgery_date.desc()).all()]),
        'allergies': [a.to_dict() for a in Allergy.query.filter_by(patient_id=patient.id).all()],
        'medications': [m.to_dict() for m in Medication.query.filter_by(patient_id=patient.id).filter(Medication.in_record_filter()).order_by(Medication.start_date.desc()).all()],
        'vaccinations': _strip_attachments(
            [v.to_dict() for v in Vaccination.query.filter_by(patient_id=patient.id).order_by(Vaccination.date_given.desc()).all()]),
        'lab_tests': _strip_attachments(
            [t.to_dict() for t in LabTest.query.filter_by(patient_id=patient.id).order_by(LabTest.test_date.desc()).all()]),
        'radiology': _strip_attachments(
            [r.to_dict() for r in Radiology.query.filter_by(patient_id=patient.id).order_by(Radiology.scan_date.desc()).all()]),
        'vitals': _strip_attachments([v.to_dict() for v in vitals]),
        'visits': _strip_attachments([v.to_dict() for v in visits]),
        'medical_history': history.to_dict() if history else None,
    }

# ────────────────────────────────────────────────────
# تنفيذ طلبات الملف الطبي من المحادثة — كشف حتمي على الخادم
# طلب واضح يُنفذ فعلياً فوراً في ملف المستخدم نفسه (بدون بطاقة
# تأكيد)، وطلب ناقص/متعارض يُسأل عنه سؤال توضيح واحد أولاً ثم
# يُنفذ بعد الإجابة. لا يُقال «نفذت» إلا بعد نجاح الكتابة فعلاً.
# ────────────────────────────────────────────────────
_SAVE_VERBS = (
    'اضف', 'أضف', 'ضيف', 'ضيفلي', 'سجل', 'سجّل', 'عدل', 'عدّل', 'غير', 'غيّر',
    'حدث', 'حدّث', 'اكتب', 'احفظ', 'خزن', 'خزّن', 'صحح', 'صحّح', 'حط', 'خلي',
    'خليها', 'اعمل', 'ثبت', 'دخل', 'دخّل', 'زود', 'زوّد',
    'add', 'update', 'change', 'save', 'record', 'edit', 'set',
)
_ARABIC_DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789')
_STOP_WORDS = {'و', 'في', 'من', 'الى', 'إلى', 'عندي', 'لدي', 'هو', 'هي', 'ثم', 'بعد', 'قبل', '؟', '?'}
_QUESTION_STARTS = (
    'ما ', 'ماذا', 'هل ', 'ايه', 'إيه', 'كيف', 'ازاي', 'إزاي', 'ليه', 'لماذا',
    'متى', 'امتى', 'أين', 'فين', 'كم ', 'what', 'how', 'why', 'when', 'where',
    'is ', 'are ', 'do ', 'does ', 'can you tell',
)
# أمراض مزمنة معروفة بصياغة خبرية: «عندي سكر» / «أنا مريض ضغط»
_KNOWN_DISEASES = {
    'سكر': 'السكري', 'سكري': 'السكري', 'السكري': 'السكري', 'diabetes': 'السكري',
    'ضغط': 'ارتفاع ضغط الدم', 'الضغط': 'ارتفاع ضغط الدم',
    'ربو': 'الربو', 'الربو': 'الربو', 'asthma': 'الربو',
    'قلب': 'مرض القلب', 'كلى': 'مرض الكلى', 'الكلى': 'مرض الكلى',
    'كبد': 'مرض الكبد', 'الكبد': 'مرض الكبد', 'غدة': 'مرض الغدة الدرقية',
    'صرع': 'الصرع', 'الصرع': 'الصرع',
}


def _clean_capture(text):
    """Trim a captured phrase: drop trailing stop words/punctuation."""
    words = [w.strip('،,.؛:؟?') for w in str(text or '').split()]
    while words and words[-1] in _STOP_WORDS:
        words.pop()
    return ' '.join(words).strip(' ؟?')


def _is_question(text, lower):
    stripped = lower.strip()
    return stripped.startswith(_QUESTION_STARTS)


# قيم عامة لا يجوز تسجيلها كاسم حساسية/مرض/دواء أبداً — «معنديش
# حساسية من أي حاجة» نفيٌ لا اسم مسبب (عطل أحمد 2026-12-19).
_GENERIC_MEDICAL_VALUES = {
    'اي حاجه', 'اي شيء', 'اي شي', 'حاجه', 'شيء', 'شي', 'كده', 'كدا',
    'لا شيء', 'مفيش', 'اي', 'anything', 'nothing', 'something',
    'اي حاجة', 'حاجة', 'أي حاجة', 'أي شيء',
}
_GENERIC_WORDS = {'اي', 'حاجه', 'شيء', 'شي', 'كده', 'كدا', 'مفيش',
                  'anything', 'nothing', 'something'}


def _value_key(value):
    """مفتاح مقارنة موحّد لقيم الملف (حروف عربية/تعريف/تشكيل)."""
    text = str(value or '').translate(_ARABIC_DIGITS).lower()
    text = re.sub(r'[إأآ]', 'ا', text).replace('ة', 'ه').replace('ى', 'ي')
    text = re.sub(r'[\u064b-\u0652]', '', text)
    text = re.sub(r'[^\w\s+]', ' ', text)
    words = []
    for word in text.split():
        if word.startswith('ال') and len(word) > 4:
            word = word[2:]
        words.append(word)
    return ' '.join(words).strip()


def _is_generic_medical_value(value):
    key = _value_key(value)
    if not key:
        return True
    if key in {_value_key(v) for v in _GENERIC_MEDICAL_VALUES}:
        return True
    words = key.split()
    return bool(words) and all(w in _GENERIC_WORDS for w in words)


def _clean_negation_capture(raw, max_words=3):
    value = _clean_capture(' '.join(str(raw or '').split()[:max_words]))
    value = re.split(
        r'\s+(?:وعدل|وغي|واضف|وسجل|وسني|وعمري|واكتب|واحفظ)\b', value)[0]
    return value.strip(' ؟?')


# نفي صريح قبل أي ريجكس إضافة: نفي كلي = مسح قائمة (بتأكيد لو فيها
# عناصر)، ونفي محدد = حذف الاسم. الصياغات على نص موحّد الحروف
# (ة→ه، إ/أ→ا) حتى تلتقط العامية والفصحى معاً، نصاً وصوتاً.
_NEG = (r'(?:معنديش|ما\s+عنديش|مش\s+عندي|لا\s+يوجد|لا\s+توجد|'
        r'ليس\s+لدي|ليس\s+عندي|مفيش|ما\s+فيش|لا\s+اعاني\s+من|'
        r'مش\s+بعاني\s+من|لست\s+مصابا?\s+ب)')
_CLEAR_TAIL = r'(?:\s+من\s+(?:اي\s+حاجه|اي\s+شيء|حاجه|شيء))?'
_DELETE_VERB = r'(?:امسح|احذف|شيل|ازيل|أزيل|remove|delete)'


def _detect_negations(norm):
    """Return (items, handled_kinds) for explicit negations/removals.

    Specific negation («معنديش حساسية من البنسلين») is checked before
    total negation so a named value is never swallowed by a list clear.
    """
    items = []
    handled = set()

    def add(kind, value=None):
        base = kind.split('_')[0]
        if base in handled:
            return
        handled.add(base)
        item = {'kind': kind}
        if value:
            item['name'] = value
        items.append(item)

    # ── حساسية: محدد أولاً ثم كلي ──
    m = re.search(_NEG + r'\s+(?:لدي\s+|عندي\s+)?حساسيه\s+(?:من\s+|ضد\s+)?([^\n]+)', norm) \
        or re.search(_DELETE_VERB + r'\s+حساسيه\s+(?:من\s+)?([^\n]+)', norm) \
        or re.search(r'\bnot allergic to\s+([a-z][a-z ]*)', norm)
    value = _clean_negation_capture(m.group(1), 2) if m else ''
    if value and not _is_generic_medical_value(value):
        add('allergy_remove', value)
    elif re.search(_NEG + r'\s+(?:لدي\s+|عندي\s+)?(?:اي\s+)?حساسيه', norm) \
            or re.search(r'\b(?:no allergies|i have no allerg\w*|'
                         r'not allergic to anything)\b', norm) \
            or re.search(_DELETE_VERB + r'\s+(?:كل\s+)?الحساسيه', norm):
        add('allergy_clear')

    # ── مرض مزمن: محدد أولاً ثم كلي ──
    m = re.search(_NEG + r'\s+(?:مرض\s+)?([^\n]+)', norm)
    value = _clean_negation_capture(m.group(1), 3) if m else ''
    known = _KNOWN_DISEASES.get(value) or _KNOWN_DISEASES.get(
        value.split()[0] if value else '')
    explicit = bool(m and re.search(_NEG + r'\s+مرض\s+', norm))
    dm = re.search(_DELETE_VERB + r'\s+(?:مرض\s+)?([^\n]+)', norm)
    if dm and not re.match(r'(?:كل\s+)?(?:الحساسيه|حساسيه|الادويه|ادويه|'
                           r'الامراض|دواء|علاج)\b', dm.group(1).strip()):
        explicit = True
        if not known:
            value = _clean_negation_capture(dm.group(1), 3)
    if value and (known or explicit) \
            and not _is_generic_medical_value(value) \
            and 'حساسيه' not in value \
            and value not in ('امراض مزمنه', 'مرض مزمن', 'امراض'):
        add('disease_remove', known or value)
    elif re.search(_NEG + r'\s+(?:لدي\s+|عندي\s+)?(?:اي\s+)?(?:امراض\s+مزمنه|مرض\s+مزمن|'
                   r'امراض|مرض)', norm) \
            or re.search(r'\b(?:no chronic (?:diseases|conditions)|'
                         r'i have no chronic)', norm) \
            or re.search(_DELETE_VERB + r'\s+(?:كل\s+)?الامراض', norm):
        add('disease_clear')

    # ── دواء: محدد أولاً ثم كلي ──
    med_neg = (r'(?:مش\s+باخد|ما\s+باخدش|لا\s+اتناول|مش\s+بتناول|'
               r'لا\s+اخذ|وقفت|بطلت\s+اخد)')
    m = re.search(med_neg + r'\s+(?:دواء\s+|علاج\s+)?([^\n]+)', norm) \
        or re.search(_DELETE_VERB + r'\s+(?:دواء\s+|علاج\s+)([^\n]+)', norm)
    value = _clean_negation_capture(m.group(1), 3) if m else ''
    value = re.split(r'\s+(?:جرعة|بجرعة|\d)', value)[0].strip()
    if value and not _is_generic_medical_value(value) \
            and value not in ('ادويه', 'دواء', 'علاج', 'ادويتي',
                              'اي ادويه', 'اي دواء', 'اي علاج'):
        add('medication_remove', value)
    elif re.search(med_neg + r'\s+(?:اي\s+)?(?:ادويه|دواء|علاج|ادويتي)',
                   norm) \
            or re.search(r"\b(?:i (?:do not|don t) take any medication|"
                         r'no medications?)\b', norm) \
            or re.search(_DELETE_VERB + r'\s+(?:كل\s+)?الادويه', norm):
        add('medication_clear')

    return items, handled

def _detect_record_proposal(message):
    """Detect an add/edit/statement of personal medical info in chat.

    Covers explicit requests («اضف حساسية البنسلين») AND natural
    statements («عندي حساسية من البنسلين», «سني 40», "I am allergic
    to penicillin") in Arabic (fusha + Egyptian) and English.
    Questions about the record («ايه الحساسية اللي عندي؟») are NOT
    requests. Returns None or {'items', 'incomplete', 'photo_guidance'}.
    Clear items are executed immediately by _execute_record_request;
    incomplete ones become one clarifying question.
    """
    if not message or not isinstance(message, str):
        return None
    text = message.translate(_ARABIC_DIGITS).strip()
    lower = text.lower()
    has_verb = any(verb in lower for verb in _SAVE_VERBS)
    # النفي أولاً: «معنديش حساسية من أي حاجة» مسح/خلوّ، لا إضافة
    # حساسية اسمها «أي حاجة». الفئة المنفية لا تمر بريجكس الإضافة.
    negation_items, handled = _detect_negations(_norm_chat(text))
    if _is_question(text, lower) and not has_verb and not negation_items:
        return None
    items = list(negation_items)
    incomplete = []
    profile_fields = {}

    photo_guidance = bool(re.search(
        r'صورت[يى]|صورة شخصية|profile (photo|picture)', lower))

    # ── حساسية ──
    allergen = None
    m = re.search(r'حساسي[ةه]\s+(?:من\s+|ضد\s+|لـ?\s*)?([^\n،,؛؟?]+)', text)
    if m:
        allergen = _clean_capture(' '.join(m.group(1).split()[:2]))
        allergen = re.split(r'\s+(?:وعدل|وغي|واضف|وسجل|وسني|وعمري)\b', allergen)[0].strip()
    if not allergen:
        m = re.search(r'(?:allergic to|allergy to|add\s+(?:an?\s+)?(.+?)\s+allergy)',
                      lower)
        if m:
            allergen = _clean_capture(m.group(1) or '')
            if not allergen:
                m2 = re.search(r'allergic to\s+([^\n,;?]+)', lower)
                allergen = _clean_capture(m2.group(1)) if m2 else None
    if 'allergy' not in handled and allergen \
            and allergen not in ('ايه', 'إيه', 'ما', 'هل'):
        if _is_generic_medical_value(allergen):
            incomplete.append(
                'حساسية من إيه بالظبط؟ قولي اسم المسبب '
                '(مثال: البنسلين) وهنفذه فوراً — ما سجلتش أي حاجة.')
        else:
            items.append({'kind': 'allergy', 'allergen': allergen})

    # ── مرض مزمن ──
    disease = None
    m = re.search(r'(?:مرض|مصاب\s+بـ?|مريض\s+بـ?|عندي\s+مرض|اعاني\s+من|أعاني\s+من)\s+([^\n،,؛؟?]+)', text)
    if m and 'حساسي' not in m.group(0):
        disease = _clean_capture(' '.join(m.group(1).split()[:3]))
        disease = re.split(r'\s+(?:وعدل|وغي|واضف|وسجل)\b', disease)[0].strip()
    if not disease:
        m = re.search(r'(?:عندي|انا مريض|أنا مريض|مريض)\s+(?:مرض\s+)?(السكري|سكري|سكر|الضغط|ضغط|الربو|ربو|الصرع|صرع)\b', text)
        if m:
            disease = _KNOWN_DISEASES.get(m.group(1), m.group(1))
    if not disease:
        m = re.search(r'(?:i have|diagnosed with)\s+(diabetes|asthma|hypertension)\b', lower)
        if m:
            disease = {'diabetes': 'السكري', 'asthma': 'الربو',
                       'hypertension': 'ارتفاع ضغط الدم'}[m.group(1)]
    if 'disease' not in handled and disease:
        if _is_generic_medical_value(disease):
            incomplete.append(
                'مرض إيه بالظبط؟ قولي اسم المرض وهنفذه فوراً — '
                'ما سجلتش أي حاجة.')
        else:
            items.append({'kind': 'disease', 'name': disease})

    # ── دواء ──
    m = re.search(r'(?:دواء|علاج|باخد|بتناول|آخذ|اخذ|بستخدم)\s+([^\n،,؛؟?]+)', text)
    if not m:
        m = re.search(r'(?:medication|medicine|i take|taking)\s+([^\n,;?]+)', lower)
    if m and 'medication' not in handled:
        rest = m.group(1)
        dosage_m = re.search(r'(\d+(?:\.\d+)?\s*(?:ملجم|مجم|mg|جرام|جم|مل|قرص|كبسولة|units?))', rest, re.IGNORECASE)
        freq_m = re.search(r'(مرة\s+(?:واحدة\s+)?(?:يومياً|يوميا|في اليوم)|مرتين\s+(?:يومياً|يوميا|في اليوم)|ثلاث\s+مرات\s+(?:يومياً|يوميا|في اليوم)|كل\s+\d+\s+ساعات?|يومياً|يوميا|once daily|twice daily|daily)', rest, re.IGNORECASE)
        name = _clean_capture(re.split(r'\s+(?:جرعة|بجرعة|\d)', rest)[0])
        name = ' '.join(name.split()[:3])
        if name and _is_generic_medical_value(name):
            incomplete.append(
                'دواء إيه بالظبط؟ قولي اسم الدواء وجرعته وعدد مراته '
                'وهنفذه فوراً — ما سجلتش أي حاجة.')
        elif name and dosage_m and freq_m:
            items.append({'kind': 'medication', 'name': name,
                          'dosage': dosage_m.group(1).strip(),
                          'frequency': freq_m.group(1).strip()})
        elif name and (has_verb or 'دواء' in text or 'باخد' in text):
            incomplete.append(
                f'دواء «{name}» جرعته كام وبيتاخد كام مرة؟ '
                'مثال: 500 ملجم مرتين يومياً — قولي وهنفذه فوراً.')

    # ── تاريخ ميلاد / السن ──
    m = re.search(r'(?:تاريخ\s+ميلادي|ميلادي|date of birth|dob)\s*(?:هو|is|=|:)?\s*(\d{4}-\d{1,2}-\d{1,2}|\d{1,2}/\d{1,2}/\d{4})', lower)
    if m:
        raw = m.group(1)
        try:
            dob = (datetime.strptime(raw, '%d/%m/%Y') if '/' in raw
                   else datetime.strptime(raw, '%Y-%m-%d')).date()
            profile_fields['date_of_birth'] = dob.isoformat()
        except ValueError:
            incomplete.append('تاريخ الميلاد مش واضح — اكتبه بصيغة يوم/شهر/سنة.')
    else:
        m = (re.search(r'(?:سني|عمري|السن|العمر)\s*(?:الى|إلى|لـ|هو|=|:)?\s*(\d{1,3})\s*(?:سنة|سنوات|عام)?', text)
             or re.search(r'(?:my age is|age is|i am|i\'m)\s*(\d{1,3})\s*(?:years old|years|yrs)?', lower))
        if m:
            age = int(m.group(1))
            if 0 < age < 130:
                today = datetime.utcnow().date()
                try:
                    dob = today.replace(year=today.year - age)
                except ValueError:
                    dob = today.replace(year=today.year - age, day=28)
                profile_fields['date_of_birth'] = dob.isoformat()
                profile_fields['_age'] = age
            elif has_verb:
                incomplete.append('السن مش واضح — اكتبه رقماً بين 1 و129.')

    # ── رقم الطوارئ (قبل التليفون العام) ──
    m = re.search(r'(?:رقم\s+(?:جهة\s+اتصال\s+الطوارئ|الطوارئ|طوارئ)|emergency\s+(?:contact\s+)?(?:number|phone))\s*(?:الى|إلى|هو|is|=|:)?\s*(\+?\d[\d\s-]{7,16}\d)', lower)
    if m:
        phone = re.sub(r'[\s-]', '', m.group(1))
        if re.fullmatch(r'\+?\d{8,15}', phone):
            profile_fields['emergency_contact_phone'] = phone

    # ── رقم التليفون ──
    if 'emergency_contact_phone' not in profile_fields or 'تليفون' in text or 'phone' in lower:
        m = re.search(r'(?:رقم\s+(?:تليفوني|هاتفي|موبايلي)|تليفوني|هاتفي|موبايلي|رقمي|my\s+(?:phone|number)\s+is|phone\s*(?:number\s*)?(?:to|is|=|:))\s*(?:الى|إلى|لـ|هو|=|:)?\s*(\+?\d[\d\s-]{7,16}\d)', lower)
        if m:
            phone = re.sub(r'[\s-]', '', m.group(1))
            if re.fullmatch(r'\+?\d{8,15}', phone):
                if phone != profile_fields.get('emergency_contact_phone'):
                    profile_fields['phone'] = phone
            elif has_verb:
                incomplete.append('رقم التليفون مش واضح — اكتبه أرقاماً فقط (8 إلى 15 رقماً).')

    # ── الاسم ──
    m = re.search(r'(?:اسمي|الاسم|my name is)\s*(?:الى|إلى|لـ|هو|is|=|:)?\s+([^\n،,؛؟?]+)', lower)
    if m:
        name = _clean_capture(m.group(1))
        name = re.split(r'\s+(?:وعدل|وغي|واضف|وسجل|ورقم|وسني|وعمري)\b', name)[0].strip()
        name = re.sub(r'^ل(?=[\u0621-\u064A])', '', name)  # «لأحمد» ← «أحمد»
        parts = name.split()
        if len(parts) >= 2 and parts[0] not in ('ايه', 'إيه', 'ما'):
            profile_fields['first_name'] = parts[0]
            profile_fields['last_name'] = ' '.join(parts[1:4])
        elif len(parts) == 1 and has_verb:
            incomplete.append('الاسم محتاج الاسم الأول واسم العائلة معاً.')

    # ── العنوان ──
    m = re.search(r'(?:عنواني|my address is)\s*(?:الى|إلى|هو|is|=|:)?\s+([^\n؛؟?]+)', lower)
    if m:
        address = _clean_capture(m.group(1))
        if address:
            profile_fields['address'] = address

    # ── فصيلة الدم / الطول / الوزن / النوع ──
    m = re.search(r'(?:فصيلة\s+دمي|فصيلتي|blood type)\s*(?:هي|is|=|:)?\s*(AB|A|B|O)\s*([+-]|موجب|سالب|positive|negative)', lower, re.IGNORECASE)
    if m:
        sign = '+' if m.group(2) in ('+', 'موجب', 'positive') else '-'
        profile_fields['blood_type'] = m.group(1).upper() + sign
    m = re.search(r'(?:طولي|my height is)\s*(?:الى|إلى|هو|is|=|:)?\s*(\d{2,3})\s*(?:سم|cm)?', lower)
    if m:
        profile_fields['height'] = float(m.group(1))
    m = re.search(r'(?:وزني|my weight is)\s*(?:الى|إلى|هو|is|=|:)?\s*(\d{2,3}(?:\.\d+)?)\s*(?:كجم|كيلو|kg)?', lower)
    if m:
        profile_fields['weight'] = float(m.group(1))
    m = re.search(r'(?:نوعي|جنسي|انا|أنا)\s*(?:الى|إلى|هو|=|:)?\s*(ذكر|انثى|أنثى)\b', text)
    if m:
        profile_fields['gender'] = 'male' if m.group(1) == 'ذكر' else 'female'

    if profile_fields:
        items.append({'kind': 'profile', 'fields': profile_fields})

    if not items and not incomplete and not photo_guidance:
        return None
    return {'items': items, 'incomplete': incomplete,
            'photo_guidance': photo_guidance}


_PROFILE_LABELS = {
    'first_name': 'الاسم', 'date_of_birth': 'تاريخ الميلاد',
    'gender': 'النوع', 'phone': 'رقم التليفون', 'address': 'العنوان',
    'blood_type': 'فصيلة الدم', 'height': 'الطول', 'weight': 'الوزن',
    'emergency_contact_name': 'جهة اتصال الطوارئ',
    'emergency_contact_phone': 'رقم جهة اتصال الطوارئ',
    'insurance_number': 'رقم التأمين', 'insurance_provider': 'جهة التأمين',
}
_EDIT_VERBS = ('عدل', 'عدّل', 'غير', 'غيّر', 'حدث', 'حدّث', 'صحح', 'صحّح',
               'خلي', 'خليها', 'change', 'update', 'edit', 'set')
_AFFIRM_RE = re.compile(
    r'^\s*(أيوه|ايوه|نعم|اه|آه|تمام|غيره|غيرها|نفذ|نفّذ|yes|yeah|ok)\b',
    re.IGNORECASE)
_DOSAGE_RE = re.compile(
    r'(\d+(?:\.\d+)?\s*(?:ملجم|مجم|mg|جرام|جم|مل|قرص|كبسولة|units?))',
    re.IGNORECASE)
_FREQUENCY_RE = re.compile(
    r'(مرة\s+(?:واحدة\s+)?(?:يومياً|يوميا|في اليوم)|مرتين\s+(?:يومياً|يوميا|في اليوم)|'
    r'ثلاث\s+مرات\s+(?:يومياً|يوميا|في اليوم)|كل\s+\d+\s+ساعات?|يومياً|يوميا|'
    r'once daily|twice daily|daily)', re.IGNORECASE)


def _execute_record_items(current_user, items):
    """Write items to the caller's OWN medical record. Returns
    (saved, skipped) label lists; raises on failure (nothing claimed)."""
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    profile_item = next((i for i in items if isinstance(i, dict)
                         and i.get('kind') == 'profile'), None)
    fields = (profile_item or {}).get('fields') or {}
    if patient is None:
        patient = Patient(
            user_id=current_user.id,
            first_name=str(fields.get('first_name') or
                           getattr(current_user, 'first_name', '') or 'مستخدم')[:100],
            last_name=str(fields.get('last_name') or
                          getattr(current_user, 'last_name', '') or 'صحتي')[:100],
            date_of_birth=None, dob_needs_confirmation=True,
            gender=str(fields.get('gender') or ''),
            national_id=str(current_user.id),
            phone=str(fields.get('phone') or ''),
            email=getattr(current_user, 'email', '') or '',
        )
        db.session.add(patient)
        db.session.flush()

    saved, skipped = [], []
    allowed_profile = ('first_name', 'last_name', 'date_of_birth', 'gender',
                       'phone', 'address', 'blood_type', 'height', 'weight',
                       'emergency_contact_name', 'emergency_contact_phone',
                       'insurance_number', 'insurance_provider')
    try:
        for item in items:
            if not isinstance(item, dict):
                continue
            kind = item.get('kind')
            if kind == 'allergy':
                allergen = str(item.get('allergen') or '').strip()[:100]
                if not allergen:
                    continue
                if _is_generic_medical_value(allergen):
                    skipped.append(
                        f'قيمة عامة «{allergen}» ما اتحفظتش لأنها '
                        'مش اسم حساسية محدد')
                    continue
                if Allergy.query.filter_by(
                        patient_id=patient.id, allergen=allergen).first():
                    skipped.append(f'حساسية: {allergen} (موجودة أصلاً)')
                else:
                    db.session.add(Allergy(patient_id=patient.id,
                                           allergen=allergen))
                    saved.append(f'حساسية: {allergen}')
            elif kind == 'disease':
                name = str(item.get('name') or '').strip()[:200]
                if not name:
                    continue
                if _is_generic_medical_value(name):
                    skipped.append(
                        f'قيمة عامة «{name}» ما اتحفظتش لأنها '
                        'مش اسم مرض محدد')
                    continue
                if Disease.query.filter_by(
                        patient_id=patient.id, name=name).first():
                    skipped.append(f'مرض مزمن: {name} (موجود أصلاً)')
                else:
                    db.session.add(Disease(patient_id=patient.id, name=name,
                                           status='chronic'))
                    saved.append(f'مرض مزمن: {name}')
            elif kind == 'medication':
                name = str(item.get('name') or '').strip()[:200]
                dosage = str(item.get('dosage') or '').strip()[:100]
                frequency = str(item.get('frequency') or '').strip()[:100]
                if not (name and dosage and frequency):
                    continue
                if _is_generic_medical_value(name):
                    skipped.append(
                        f'قيمة عامة «{name}» ما اتحفظتش لأنها '
                        'مش اسم دواء محدد')
                    continue
                if Medication.query.filter_by(
                        patient_id=patient.id, name=name, dosage=dosage).first():
                    skipped.append(f'دواء: {name} (موجود أصلاً)')
                else:
                    db.session.add(Medication(
                        patient_id=patient.id, name=name, dosage=dosage,
                        frequency=frequency, source='ai_chat',
                        start_date=datetime.utcnow().date()))
                    saved.append(f'دواء: {name} — {dosage} — {frequency}')
            elif kind in ('allergy_remove', 'allergy_clear',
                          'disease_remove', 'disease_clear',
                          'medication_remove', 'medication_clear'):
                # حذف فعلي من ملف المريض نفسه فقط، والرد بعد الـcommit
                base, _, action = kind.partition('_')
                model, field, label = {
                    'allergy': (Allergy, 'allergen', 'حساسية'),
                    'disease': (Disease, 'name', 'مرض مزمن'),
                    'medication': (Medication, 'name', 'دواء'),
                }[base]
                rows = model.query.filter_by(patient_id=patient.id).all()
                if action == 'clear':
                    if not rows:
                        saved.append(
                            f'تأكيد: لا توجد {label} مسجلة في ملفك')
                    for row in rows:
                        saved.append(
                            f'حذف {label}: {getattr(row, field)}')
                        db.session.delete(row)
                else:
                    target = str(item.get('name') or '').strip()
                    if base == 'disease':
                        target = _KNOWN_DISEASES.get(target, target)
                    if not target or _is_generic_medical_value(target):
                        skipped.append(
                            f'قيمة عامة «{target}» ما اتحذفتش لأنها '
                            'مش اسم محدد')
                    else:
                        matches = [r for r in rows
                                   if _value_key(getattr(r, field))
                                   == _value_key(target)]
                        if not matches:
                            skipped.append(
                                f'{label}: {target} '
                                '(مش موجودة أصلاً في ملفك)')
                        for row in matches:
                            saved.append(
                                f'حذف {label}: {getattr(row, field)}')
                            db.session.delete(row)
            elif kind == 'profile':
                for field in allowed_profile:
                    if field not in fields:
                        continue
                    value = fields[field]
                    if field == 'date_of_birth':
                        value = datetime.strptime(
                            str(value), '%Y-%m-%d').date()
                    elif field in ('height', 'weight'):
                        value = float(value)
                    elif field in ('phone', 'emergency_contact_phone'):
                        value = re.sub(r'[\s-]', '', str(value))
                        if not re.fullmatch(r'\+?\d{8,15}', value):
                            raise ValueError('رقم هاتف غير صالح')
                    else:
                        value = str(value).strip()
                    setattr(patient, field, value)
                    if field == 'date_of_birth':
                        patient.dob_needs_confirmation = False
                    if field in ('first_name', 'last_name') and hasattr(current_user, field):
                        setattr(current_user, field, value)
                    if field == 'last_name':
                        continue  # الاسم يُذكر مرة واحدة مع الاسم الأول
                    if field == 'first_name':
                        saved.append(
                            f"الاسم: {fields.get('first_name', '')} "
                            f"{fields.get('last_name', '')}".strip())
                    elif field == 'date_of_birth' and fields.get('_age'):
                        saved.append(f"السن: {fields['_age']} سنة "
                                     f"(تاريخ الميلاد: {value.isoformat()})")
                    elif field == 'gender':
                        saved.append('النوع: ' +
                                     ('ذكر' if value == 'male' else 'أنثى'))
                    elif field == 'height':
                        saved.append(f'الطول: {value:g} سم')
                    elif field == 'weight':
                        saved.append(f'الوزن: {value:g} كجم')
                    else:
                        saved.append(f'{_PROFILE_LABELS.get(field, field)}: {value}')
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    return saved, skipped


def _split_conflicts(current_user, items, message):
    """Hold back statement-style values that conflict with the record
    (blood type / date of birth) and ask one clarifying question.
    Explicit edit requests («عدل...») execute without asking."""
    lower = (message or '').lower()
    if any(verb in lower for verb in _EDIT_VERBS):
        return items, []
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if patient is None:
        return items, []
    questions = []
    for item in items:
        if not isinstance(item, dict) or item.get('kind') != 'profile':
            continue
        fields = item.get('fields') or {}
        new_blood = fields.get('blood_type')
        if new_blood and patient.blood_type and \
                str(patient.blood_type).upper() != str(new_blood).upper():
            questions.append(
                f'مسجل عندك فصيلة الدم {patient.blood_type}، '
                f'أغيرها إلى {new_blood}؟ رد بـ«أيوه» وهنفذ فوراً.')
            del fields['blood_type']
        new_dob = fields.get('date_of_birth')
        if new_dob and patient.date_of_birth and \
                str(patient.date_of_birth)[:4] != str(new_dob)[:4]:
            if fields.get('_age'):
                questions.append(
                    f'مسجل عندك تاريخ الميلاد {patient.date_of_birth}، '
                    f"أغير السن إلى {fields['_age']} سنة؟ "
                    'رد بـ«أيوه» وهنفذ فوراً.')
            else:
                questions.append(
                    f'مسجل عندك تاريخ الميلاد {patient.date_of_birth}، '
                    f'أغيره إلى {new_dob}؟ رد بـ«أيوه» وهنفذ فوراً.')
            del fields['date_of_birth']
            fields.pop('_age', None)
        if not fields:
            item['_drop'] = True
    items = [i for i in items if not i.get('_drop')]
    return items, questions


def _resolve_pending_clarification(message, history):
    """If the assistant just asked a clarifying question and this
    message answers it, return a proposal to execute immediately."""
    if not message or not history:
        return None
    text = str(message).translate(_ARABIC_DIGITS).strip()
    last_assistant = ''
    for entry in reversed(history):
        if isinstance(entry, dict) and entry.get('role') == 'assistant':
            last_assistant = str(entry.get('content') or '')
            break
    if not last_assistant:
        return None

    # إجابة سؤال دواء ناقص: الجرعة والتكرار
    med = re.search(r'دواء «([^»]+)» جرعته كام', last_assistant)
    if med:
        dosage = _DOSAGE_RE.search(text)
        frequency = _FREQUENCY_RE.search(text)
        if dosage and frequency:
            return {'items': [{'kind': 'medication', 'name': med.group(1),
                               'dosage': dosage.group(1).strip(),
                               'frequency': frequency.group(1).strip()}],
                    'incomplete': [], 'photo_guidance': False, '_resolved': True}
        if dosage or frequency:
            missing = 'التكرار (كام مرة في اليوم؟)' if dosage else 'الجرعة (كام ملجم؟)'
            return {'items': [], 'photo_guidance': False,
                    'incomplete': [f'دواء «{med.group(1)}» جرعته كام وبيتاخد '
                                   f'كام مرة؟ لسه محتاج {missing} — '
                                   'قولي وهنفذه فوراً.']}
        return None

    if not _AFFIRM_RE.search(text):
        return None
    for kind, (_m, _f, _l, _e, question) in _CLEAR_META.items():
        if question in last_assistant:
            return {'items': [{'kind': kind}], 'incomplete': [],
                    'photo_guidance': False, '_resolved': True}
    blood = re.search(r'أغيرها إلى ([ABO]{1,2}[+-])', last_assistant)
    if blood:
        return {'items': [{'kind': 'profile',
                           'fields': {'blood_type': blood.group(1)}}],
                'incomplete': [], 'photo_guidance': False, '_resolved': True}
    age = re.search(r'أغير السن إلى (\d{1,3}) سنة', last_assistant)
    if age:
        years = int(age.group(1))
        today = datetime.utcnow().date()
        try:
            dob = today.replace(year=today.year - years)
        except ValueError:
            dob = today.replace(year=today.year - years, day=28)
        return {'items': [{'kind': 'profile',
                           'fields': {'date_of_birth': dob.isoformat(),
                                      '_age': years}}],
                'incomplete': [], 'photo_guidance': False, '_resolved': True}
    dob = re.search(r'أغيره إلى (\d{4}-\d{2}-\d{2})', last_assistant)
    if dob:
        return {'items': [{'kind': 'profile',
                           'fields': {'date_of_birth': dob.group(1)}}],
                'incomplete': [], 'photo_guidance': False, '_resolved': True}
    return None



# ────────────────────────────────────────────────────
# أزرار حسب الطلب + ردود طبيعية على التحية
# طلب أحمد 2026-12-11: زر القسم يظهر بس لما يطلبه (ملف/دليل/
# أطباء/طوارئ/إعدادات...)، والمحادثة العادية والسؤال الطبي العام
# من غير أي زر. والتحية («ازيك») تترد طبيعي وودود، مش «لا أفهمك».
# ────────────────────────────────────────────────────
_ACTION_CATALOG = {
    'record': ('فتح الملف الطبي', '/medical-record'),
    'directory': ('فتح الدليل الطبي', '/directory'),
    'doctors': ('الأطباء والحجز', '/doctors'),
    'booking': ('حجز موعد', '/doctors'),
    'labs_directory': ('معامل التحاليل', '/labs-directory'),
    'pharmacies': ('الصيدليات', '/pharmacies'),
    'radiology_centers': ('مراكز الأشعة', '/radiology-centers'),
    'appointments': ('مواعيدي', '/appointments'),
    'emergency': ('الطوارئ (123)', '/emergency'),
    'settings': ('إعدادات الحساب', '/account-settings'),
    'mental_health': ('الصحة النفسية', '/mental-health'),
    'symptom_checker': ('فاحص الأعراض', '/symptom-checker'),
    'blood_bank': ('بنك الدم', '/blood-bank'),
    'consultations': ('الاستشارات عن بُعد', '/consultations'),
    'vaccinations': ('تطعيماتي', '/vaccinations'),
    'services': ('خدمات الموقع', '/services'),
    'login': ('تسجيل الدخول', '/login'),
    'nursing': ('طلب رعاية منزلية', '/orders/new/home_care'),
    'home_care': ('طلب رعاية منزلية', '/orders/new/home_care'),
    'lab_requests': ('طلب تحاليل', '/orders/new/lab'),
    'radiology': ('طلب أشعة', '/orders/new/radiology'),
    'pharmacy_order': ('طلب دواء', '/orders/new/pharmacy'),
    'my_orders': ('طلباتي', '/orders'),
    'family_health': ('صحة الأسرة', '/family-health'),
    'maternity_child': ('رعاية الأمومة والطفولة', '/maternity-child'),
    'ai_assistant': ('المساعد الذكي', '/ai-assistant'),
}


def _action(key):
    label, path = _ACTION_CATALOG[key]
    return {'key': key, 'label': label, 'path': path}


def _norm_chat(text):
    text = str(text or '').translate(_ARABIC_DIGITS).lower()
    text = re.sub(r'[إأآ]', 'ا', text).replace('ة', 'ه').replace('ى', 'ي')
    text = re.sub(r'[^\w\s+]', ' ', text)
    return re.sub(r'\s+', ' ', text).strip()


# ── نيات الخدمات (معمل/أشعة/صيدلية) عربي/إنجليزي ───────────────────
# القاعدة: اسم الخدمة وحده لا يكفي في سؤال معلوماتي/نتيجة («عندي تحليل
# سكر عالي»، «ما هي الأشعة؟») — لازم فعل طلب (عاوز/محتاج/أطلب/أحجز/
# أعمل/ازاي/want/need/order/book...) قريب من اسم الخدمة، أو تسمية
# قصيرة للخدمة نفسها («أشعة مقطعية»). و«احجز» مع خدمة = طلب الخدمة،
# لا حجز طبيب: «احجز أشعة» للأشعة و«احجز تحليل» للمعمل.
_REQ_VERB = (
    r'(?:عاوز|عايز|عاوزه|عايزه|محتاج|محتاجه|اريد|ابغي|بدي|اطلب|طلب|'
    r'احجز|حجز|اعمل|اعملي|اشتري|اجيب|جيب|هات|افتح|وديني|ساعدني|'
    r'ابحث|دور|ازاي|كيف|ممكن|لو سمحت|'
    r'want|need|order|book|get|buy|schedule|request|find|looking for|'
    r'how|where|please)')
_ORDER_VERB = (
    r'(?:اطلب|طلب|احجز|حجز|اعمل|اشتري|اجيب|order|book|buy|get|schedule)')
_LAB_NOUN = (
    r'(?:معامل|معمل|مختبر|تحاليل|تحليل|سحب عينه|'
    r'\blabs?\b|\blaboratory\b|\bblood tests?\b|\blab tests?\b|'
    r'\bblood work\b)')
_RAD_NOUN = (
    r'(?:اشعه|سونار|رنين|مقطعيه|اكس راي|ماموجرام|دوبلر|'
    r'\bx ?rays?\b|\bmri\b|\bct scan\b|\bultrasound\b|\bradiology\b|'
    r'\bimaging\b|\bmammogram\b|\bscan\b)')
_PHARM_NOUN = (
    r'(?:صيدليه|دواء|ادويه|روشته|'
    r'\bpharmacy\b|\bmedicine\b|\bmedications?\b|\bdrugs?\b|'
    r'\bprescription\b|\brefill\b)')
_SERVICE_NOUNS = (
    ('lab_requests', _LAB_NOUN),
    ('radiology', _RAD_NOUN),
    ('pharmacy_order', _PHARM_NOUN),
)
# سؤال معلوماتي/نتيجة/تحليل صورة مرفوعة — لا زر طلب ولا توجيه خدمة
_INFO_GUARD = re.compile(
    r'نتيجه|نتايج|نتايجي|لخص|ملخص|تحاليلي|اشعاتي|روشتتي|'
    r'عندي (تحليل|اشعه|دواء|روشته)|تحليلي|اشعتي|'
    r'كتب لي|كتبلي|قالي|قال لي|وصف لي|ما هي|ما هو|ايه هو|ايه هي|'
    r'يعني ايه|اعراض|اثار جانبيه|اضرار|حللي|حلل لي|فسر|'
    r'\bresults?\b|\bsymptoms?\b|\bside effects?\b|\bwhat is\b|'
    r'\bexplain\b')
# كتابة/قراءة ملف طبي — ليست طلب خدمة («ضيف دواء لملفي»، «ادويتي»)
_RECORD_GUARD = re.compile(
    r'ملفي|ادويتي|حساسيتي|امراضي|مسجل عندي|ضيف|اضف|سجل لي|عدل|امسح|'
    # نفي/تناول قائم كتابةُ ملف لا طلب خدمة («مش باخد أدوية»)
    r'مش باخد|معنديش|مباخدش|مش عندي|باخد|اتناول|'
    r'\bmy record\b|\bmy medications\b|\bnot taking\b')
# أقرب مكان (دليل فئة) لا طلب: «فين أقرب معمل؟» ≠ «فين أطلب تحليل؟»
_PLACE_NOUNS = (
    ('labs_directory', r'(?:معامل|معمل|مختبر|\blabs?\b|\blaboratory\b)'),
    ('radiology_centers',
     r'(?:مركز اشعه|مراكز اشعه|\bradiology cent(?:er|re)s?\b)'),
    ('pharmacies', r'(?:صيدليه|صيدليات|\bpharmacy\b|\bpharmacies\b)'),
)
_NEAR_RE = re.compile(r'اقرب|فين|وين|\bnearest\b|\bwhere\b|\bnear me\b')


def _service_intent(text):
    """نية طلب خدمة محددة من نص مُطبَّع: (key, موضع) أو None.

    عند ذكر أكثر من خدمة تُختار الأسبق ذكرًا في الرسالة.
    """
    if _INFO_GUARD.search(text) or _RECORD_GUARD.search(text):
        return None
    best = None
    for key, noun in _SERVICE_NOUNS:
        patterns = (
            rf'{_REQ_VERB}.{{0,30}}?{noun}',
            rf'{noun}.{{0,20}}?{_ORDER_VERB}',
        )
        for pattern in patterns:
            match = re.search(pattern, text)
            if match and (best is None or match.start() < best[1]):
                best = (key, match.start())
        # تسمية قصيرة للخدمة نفسها («أشعة مقطعية»، «تحليل سكر»)
        if len(text.split()) <= 4:
            match = re.search(noun, text)
            if match and (best is None or match.start() < best[1]):
                best = (key, match.start())
    return best


def _place_intent(text):
    """سؤال أقرب مكان بلا فعل طلب → صفحة فئة المكان نفسها."""
    if re.search(_ORDER_VERB, text):
        return None
    # صيغة جمع = قائمة الفئة نفسها حتى بلا «أقرب/فين»
    if not _NEAR_RE.search(text) and not re.search(
            r'معامل|صيدليات|مراكز اشعه|\bpharmacies\b', text):
        return None
    for key, noun in _PLACE_NOUNS:
        if re.search(noun, text):
            return key
    return None


_BOOKING_INTENT_RE = re.compile(
    r'احجز|حجز موعد|حجز عند|موعد مع|عاوز دكتور|عايز دكتور|محتاج دكتور|'
    r'ابحث عن دكتور|دور على دكتور|اكشف عند|عاوز طبيب|عايز طبيب|'
    r'مين دكتور|فين دكتور|'
    r'\bbook(?:ing)?\b.{0,25}\b(?:appointment|doctor)\b|'
    r'\bappointment\b|\bsee a doctor\b|\bfind a doctor\b|'
    r'\bneed a doctor\b|\bwant a doctor\b')


# ترتيب الفحص مهم: الأخص قبل الأعم (طبيب نفسي قبل طبيب، بنك الدم قبل الدليل)
_ACTION_PATTERNS = [
    ('emergency', r'طوارئ|اسعاف|\b123\b|حاله طارئه|انقاذ|'
                  r'\bemergency\b|\bambulance\b'),
    ('mental_health', r'صحه نفسيه|طبيب نفسي|دعم نفسي|معالج نفسي|'
                      r'\bmental health\b|\bpsychiatrist\b'),
    ('blood_bank', r'بنك الدم|بنوك الدم|تبرع بالدم|متبرع|\bblood bank\b'),
    ('symptom_checker', r'فاحص الاعراض|فحص الاعراض|شخص اعراضي|'
                        r'تشخيص الاعراض|\bsymptom checker\b'),
    ('home_care', r'رعايه منزليه|تمريض منزلي|ممرض في البيت|ممرضه في البيت|'
                r'زياره تمريضيه|طلب تمريض|حقنه في البيت|تضميد في البيت|'
                r'\bhome care\b|\bnurse at home\b|\bhome nursing\b'),
    # «تحليل صورة دم» تحليل معمل لا تحليل صورة بالذكاء
    ('ai_assistant', r'حللي صوره|حلل صوره|تحليل صوره (?!دم)|'
                     r'تحليل اشعه بالذكاء|حللي الاشعه|لياقه|تغذيه|دايت|'
                     r'برنامج غذائي|انقاص الوزن|تخسيس'),
    ('my_orders', r'طلباتي|حاله طلبي|تابع طلبي|'
                  r'\bmy orders\b|\border status\b'),
    ('maternity_child', r'امومه|طفوله|حمل|حامل|متابعه الحمل|\bmaternity\b'),
    ('family_health', r'صحه الاسره|افراد الاسره|اسرتي|عائلتي|اطفالي|'
                      r'\bfamily health\b'),
    ('consultations', r'استشاره عن بعد|استشارات عن بعد|مكالمه فيديو|'
                      r'\bvideo consultation\b|\bonline consultation\b'),
    ('vaccinations', r'تطعيماتي|جدول التطعيم|التطعيمات|'
                     r'\bvaccinations?\b|\bvaccines?\b'),
    ('appointments', r'مواعيدي|حجوزاتي|موعدي القادم|'
                     r'\bmy appointments?\b'),
    ('record', r'ملفي|الملف الطبي|افتح الملف|عاوز الملف|عايز الملف|'
               r'حساسيتي|ادويتي|امراضي المزمنه|سني كام|عمري كام|'
               r'(ايه|ما هي|شنو).{0,20}(حساسيه|ادويه|امراض).{0,15}(عندي|مسجل)|'
               r'\bmedical record\b|\bmy record\b'),
    ('settings', r'اعدادات|صوره شخصيه|صورتي الشخصيه|كلمه السر|كلمه المرور|'
                 r'حسابي|\baccount settings\b|\bpassword\b'),
    ('directory', r'الدليل|دليل المنشات|منشات طبيه|مستشفيات|'
                  r'اقرب (مستشفي|مركز)|فين (مستشفي|مركز)|'
                  r'\bdirectory\b|\bhospitals\b'),
    ('services', r'خدمات الموقع|ايه الخدمات|الخدمات المتاحه|'
                 r'\bservices\b'),
    ('login', r'تسجيل الدخول|اسجل دخول|سجل دخول|\blog ?in\b|\bsign in\b'),
]


def _detect_actions(message):
    """أزرار الأقسام اللي طلبها المستخدم فعلاً بس — لا زر لمحادثة عادية.

    خدمة محددة (معمل/أشعة/صيدلية) أو حجز موعد = وجهتها هي وحدها،
    بلا زر أطباء/دليل عام يزاحمها؛ وذكر «دكتور» في كلام عام بلا نية
    حجز/طلب لا يصنع زرًا.
    """
    text = _norm_chat(message)
    if not text:
        return []
    if _MY_ORDERS_RE.search(text):
        return [_action('my_orders')]
    if re.search(r'(الغي|الغاء|\bcancel\b).{0,20}'
                 r'(موعد|حجز|\bappointment\b)', text):
        return [_action('appointments')]
    place = _place_intent(text)
    if place:
        return [_action(place)]
    service = _service_intent(text)
    if service:
        return [_action(service[0])]
    found = []
    for key, pattern in _ACTION_PATTERNS:
        if re.search(pattern, text):
            found.append(key)
    # «طبيب نفسي» قسم واحد مش اتنين، إلا لو طلب حجز صريح معاه
    if 'mental_health' in found and not re.search(r'احجز|حجز', text):
        return [_action(k) for k in found[:3]]
    if _BOOKING_INTENT_RE.search(text) \
            and not any(k in found for k in ('mental_health', 'emergency')):
        return [_action('booking')]
    # خدمة محددة تكفي وحدها من غير أزرار عامة
    if any(k in found for k in ('home_care', 'my_orders',
                                'family_health', 'maternity_child')):
        found = [k for k in found if k not in ('directory',)]
    if 'ai_assistant' in found and re.search(r'صوره|اشعه بالذكاء', text):
        found = [k for k in found if k != 'radiology']
    return [_action(k) for k in found[:3]]

# مساعدة عمل أي طلب: شرح مختصر + زر وجهة واحدة صحيحة فقط،
# بلا ادعاء إتمام بلا نجاح مسجل (إنشاء الطلب يحتاج عناصر وجهة
# وتأكيد المريض في صفحة الطلب نفسها؛ الحجز والملف لهما أدوات
# حقيقية قائمة). غموض نوع الطلب = سؤال توضيحي بلا زر.
# «احجز» مع اسم خدمة طلبُ خدمة لا حجز طبيب، فلا يُستبعد هنا؛
# حجز الطبيب الصريح بلا خدمة يمر لأدوات الحجز بعده.
_ORDER_HELP_BODIES = {
    'pharmacy_order': (
        'لطلب دواء: افتح صفحة طلب الدواء، ابحث عن الدواء أو ارفع '
        'الروشتة من تفاصيل الطلب بعد الإرسال، اختر صيدلية مسجلة '
        'معتمدة وطريقة الاستلام أو التوصيل، راجع السعر التقديري '
        'ثم أكّد الإرسال. لسه ما اتعملش طلب — الإتمام بتأكيدك '
        'في الصفحة.',
        'To order medicine: open the medicine order page, search '
        'for the medicine or upload the prescription, choose a '
        'registered approved pharmacy and pickup or delivery, '
        'review the estimated price, then confirm. No order has '
        'been placed yet — it is completed only by your '
        'confirmation on that page.'),
    'lab_requests': (
        'لطلب تحاليل: افتح صفحة طلب التحاليل، اختر التحليل، ثم '
        'معملًا مسجلًا معتمدًا يقدمه فعلًا، وطريقة السحب (بالمعمل '
        'أو منزلي إن توفرت)، أجب أسئلة التحضير، راجع السعر '
        'التقديري ثم أكّد الإرسال. لسه ما اتعملش طلب.',
        'To order lab tests: open the lab order page, choose the '
        'test, then a registered approved lab that actually offers '
        'it and the sample method (at the lab or at home if '
        'available), answer the preparation questions, review the '
        'estimated price, then confirm. No order has been placed '
        'yet.'),
    'radiology': (
        'لطلب أشعة: افتح صفحة طلب الأشعة، اختر الفحص، ثم مركزًا '
        'مسجلًا معتمدًا يقدمه فعلًا، أجب أسئلة ما قبل الفحص '
        '(ومع سؤال الكلى تقدر ترفع تحليل وظائف الكلى مع الطلب)، '
        'راجع السعر التقديري ثم أكّد الإرسال. الرفع وحده ليس '
        'اعتمادًا، والموعد لا يتأكد قبل مراجعة المركز عند اشتراط '
        'البروتوكول. لسه ما اتعملش طلب.',
        'To order imaging: open the radiology order page, choose '
        'the scan, then a registered approved centre that actually '
        'offers it, answer the pre-scan questions (you can upload '
        'a kidney-function test with the order when asked), review '
        'the estimated price, then confirm. Uploading alone is not '
        'approval. No order has been placed yet.'),
    'home_care': (
        'لطلب رعاية منزلية: افتح صفحة الطلب، اختر نوع الخدمة '
        'والمحافظة والمدينة من القائمة، واكتب وصفًا لازمًا '
        'والعنوان التفصيلي (لا يظهر إلا للمقدم المقبول)، ثم '
        'أكّد الإرسال وقارن عروض المقدمين واقبل عرضًا واحدًا — '
        'السعر النهائي بالعرض المقبول فقط. لسه ما اتعملش طلب.',
        'To order home care: open the order page, choose the '
        'service, governorate and city, add the needed description '
        'and detailed address (shown only to the accepted '
        'provider), then confirm and compare provider offers — '
        'the final price is the accepted offer only. No order has '
        'been placed yet.'),
    'my_orders': (
        'طلباتك وحالتها وعروض الرعاية المنزلية في صفحة طلباتي — '
        'افتحها واختر الطلب لمتابعة السعر والموعد والمرفقات.',
        'Your orders, their status and home-care offers are on '
        'the My Orders page — open it and pick an order to follow '
        'its price, appointment and attachments.'),
    'labs_directory': (
        'معامل التحاليل المسجلة في صفحة معامل التحاليل — افتحها '
        'واختر المعمل المناسب، ولو عاوز تطلب تحليلًا بعينه '
        'قولي اسمه وأوجّهك لصفحة طلب التحاليل.',
        'Registered labs are on the labs page — open it and pick '
        'a lab, or tell me the test name and I will point you to '
        'the lab order page.'),
    'radiology_centers': (
        'مراكز الأشعة المسجلة في صفحة مراكز الأشعة — افتحها '
        'واختر المركز المناسب، ولو عاوز تطلب فحصًا بعينه قولي '
        'اسمه وأوجّهك لصفحة طلب الأشعة.',
        'Registered radiology centres are on the radiology '
        'centres page — open it and pick a centre, or tell me '
        'the scan name and I will point you to the radiology '
        'order page.'),
    'pharmacies': (
        'الصيدليات المسجلة في صفحة الصيدليات — افتحها واختر '
        'الصيدلية المناسبة، ولو عاوز تطلب دواءً بعينه قولي '
        'اسمه وأوجّهك لصفحة طلب الدواء.',
        'Registered pharmacies are on the pharmacies page — open '
        'it and pick one, or tell me the medicine name and I '
        'will point you to the medicine order page.'),
}
_HOME_CARE_RE = re.compile(
    r'رعايه منزليه|تمريض منزلي|ممرض في البيت|ممرضه في البيت|'
    r'زياره تمريضيه|طلب تمريض|حقنه في البيت|تضميد في البيت|'
    r'\bhome care\b|\bnurse at home\b|\bhome nursing\b')
_MY_ORDERS_RE = re.compile(
    r'طلباتي|حاله طلبي|تابع طلبي|طلبات الادويه|طلبات التحاليل|'
    r'طلبات الاشعه|حاله طلب (التحليل|الاشعه|الدواء)|'
    r'\bmy orders\b|\border status\b')
_ORDER_INTENT_RE = re.compile(
    r'عاوز اعمل طلب|عايز اعمل طلب|اعمل طلب|عمل طلب|اطلب|'
    r'كيف اطلب|ازاي اطلب|طريقه الطلب|ساعدني اطلب|محتاج اطلب|'
    r'\bplace an order\b|\bwant to order\b|\bneed to order\b|'
    r'\bhow (?:do i|to) order\b')


def _is_english_message(message):
    text = str(message or '')
    return bool(re.search(r'[A-Za-z]', text)) \
        and not re.search(r'[\u0600-\u06FF]', text)


def _order_help_reply(message):
    """شرح طلب مختصر بزر وجهة واحدة، أو سؤال توضيحي عند الغموض،
    أو None لكلام عام/طبي بلا زر."""
    text = _norm_chat(message)
    if not text:
        return None
    english = _is_english_message(message)

    def reply(key):
        body = _ORDER_HELP_BODIES[key][1 if english else 0]
        return {'success': True, 'response': body,
                'actions': [_action(key)],
                'open_record': False, 'record_grounded': False,
                'record_state': 'not_requested',
                'record_sections': [], 'order_help': key}

    # إلغاء/حالة موعد طبيب لأدوات الحجز، لا لشرح الطلبات
    if re.search(r'(الغي|الغاء|إلغاء|\bcancel\b).{0,20}'
                 r'(موعد|حجز|\bappointment\b|\bbooking\b)', text):
        return None
    if _MY_ORDERS_RE.search(text):
        return reply('my_orders')
    if _HOME_CARE_RE.search(text) and not _RECORD_GUARD.search(text):
        return reply('home_care')
    place = _place_intent(text)
    if place:
        return reply(place)
    service = _service_intent(text)
    if service:
        return reply(service[0])
    if re.search(r'(?:اطلب|طلب|\border\b).{0,15}(?:علاج|\btreatment\b)',
                 text):
        return reply('pharmacy_order')
    # حجز طبيب صريح بلا خدمة: لأدوات الحجز، لا سؤال توضيح طلبات
    if _BOOKING_INTENT_RE.search(text):
        return None
    if _ORDER_INTENT_RE.search(text):
        return {'success': True,
                'response': (
                    'Sure — what exactly do you want to order: '
                    'medicine, lab tests, imaging, home care, or '
                    'a doctor appointment? Tell me the type and '
                    'I will explain the steps and point you to '
                    'the right page.' if english else
                    'تمام، أقدر أساعدك تعمل الطلب. '
                    'طلب إيه بالظبط: دواء، ولا تحاليل، '
                    'ولا أشعة، ولا رعاية منزلية، ولا '
                    'حجز عند دكتور؟ قولي النوع وأشرح '
                    'لك الخطوات وأفتح لك الصفحة الصحيحة.'),
                'actions': [], 'open_record': False,
                'record_grounded': False,
                'record_state': 'not_requested',
                'record_sections': [], 'order_help': 'clarify'}
    return None

_GREETING_REPLIES = [
    (r'^(السلام عليكم|سلام عليكم|وعليكم السلام)',
     'وعليكم السلام ورحمة الله 🌿 أهلاً بيك، عامل إيه؟ أقدر أساعدك في إيه النهاردة؟'),
    (r'^(صباح الخير|صباح النور|صباحو)',
     'صباح النور 🌞 عامل إيه؟ أقدر أساعدك في إيه النهاردة؟'),
    (r'^(مساء الخير|مساء النور)',
     'مساء النور 🌙 عامل إيه؟ أقدر أساعدك في إيه النهاردة؟'),
    (r'^(ازيك|ازايك|عامل ايه|عاملة ايه|اخبارك ايه|اخبارك|ايه الاخبار|'
     r'كيف حالك|كيفك|شلونك|how are you)',
     'الحمد لله تمام 😊 إنت عامل إيه؟ أقدر أساعدك في إيه النهاردة — '
     'سؤال طبي، أو تنفيذ حاجة في ملفك، أو توصيلك لقسم في الموقع؟'),
    (r'^(شكرا|شكراً|متشكر|تسلم|thanks|thank you)',
     'العفو، في خدمتك دايماً 🌿 لو احتجت أي حاجة تانية قولي.'),
    (r'^(اهلا|أهلا|مرحبا|هاي|hello|hi|hey)\b',
     'أهلاً بيك 🌿 عامل إيه؟ أقدر أساعدك في إيه النهاردة؟'),
    (r'^(تمام|كويس|الحمد لله|بخير)\b',
     'الحمد لله، يدوم عليك الصحة 🌿 أقدر أساعدك في إيه؟'),
    (r'^(good morning|good afternoon|good evening)\b',
     'Hello 🌿 How are you? How can I help you today?'),
]


def _greeting_reply(message):
    """رد طبيعي فوري على تحية/كلام عادي قصير — من غير نموذج ولا حصة ولا زر.

    بس لما الرسالة تحية صافية؛ لو فيها طلب حقيقي بتكمل للمسار العادي.
    """
    text = _norm_chat(message)
    if not text or len(text.split()) > 6:
        return None
    if _detect_actions(message) or _detect_record_proposal(message):
        return None
    for pattern, reply in _GREETING_REPLIES:
        if re.search(pattern, text):
            return {'success': True, 'response': reply, 'actions': [],
                    'open_record': False, 'record_grounded': False,
                    'record_state': 'not_requested', 'record_sections': []}
    return None



_CLEAR_META = {
    'allergy_clear': (Allergy, 'allergen', 'حساسية',
                      'لا توجد حساسية مسجلة في ملفك',
                      'أمسح كل الحساسية المسجلة؟'),
    'disease_clear': (Disease, 'name', 'أمراض مزمنة',
                      'لا توجد أمراض مزمنة مسجلة في ملفك',
                      'أمسح كل الأمراض المزمنة المسجلة؟'),
    'medication_clear': (Medication, 'name', 'أدوية',
                         'لا توجد أدوية مسجلة في ملفك',
                         'أمسح كل الأدوية المسجلة؟'),
}


def _partition_clear_items(current_user, items, resolved):
    """مسح قائمة كاملة لا يتم إلا بعد تأكيد صريح لو فيها عناصر.

    يرجع (عناصر قابلة للتنفيذ الآن, أسئلة تأكيد, تأكيدات خلوّ).
    القائمة الفاضية تأكيد خلوّ من غير كتابة ولا إنشاء صف مريض.
    """
    if resolved:
        return items, [], []
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    executable, questions, notices = [], [], []
    for item in items:
        kind = item.get('kind') if isinstance(item, dict) else None
        if kind not in _CLEAR_META:
            executable.append(item)
            continue
        model, field, label, empty_text, question = _CLEAR_META[kind]
        rows = (model.query.filter_by(patient_id=patient.id).all()
                if patient else [])
        if not rows:
            notices.append(f'تأكيد: {empty_text}.')
        else:
            names = '، '.join(str(getattr(r, field)) for r in rows)
            questions.append(
                f'مسجل عندك {label}: {names}. {question} '
                'رد بـ«أيوه» وهنفذ فوراً.')
    return executable, questions, notices


def _execute_record_request(current_user, proposal, message=''):
    """Execute a clear save/edit request immediately — no card.

    Clear items are written now and reported exactly; unclear or
    conflicting parts become one clarifying question. Success is
    claimed only after the write commits.
    """
    if current_user is None:
        return {
            'success': True,
            'response': ('عشان أنفذ في ملفك الطبي لازم تكون مسجل دخولك. '
                         'سجّل دخولك وقولي الطلب تاني وهنفذه فوراً. '
                         'لسه ما اتنفذش أي حاجة.'),
            'record_executed': None,
            'open_record': False,
            'actions': [_action('login')],
            'record_grounded': False,
            'record_state': 'none',
            'record_sections': [],
        }
    if proposal.get('_resolved'):
        items, questions = proposal.get('items') or [], []
    else:
        items, questions = _split_conflicts(
            current_user, proposal.get('items') or [], message)
    items, clear_questions, notices = _partition_clear_items(
        current_user, items, bool(proposal.get('_resolved')))
    questions = (list(proposal.get('incomplete') or []) + questions
                 + clear_questions)
    saved, skipped, failed = [], [], []
    if items:
        try:
            saved, skipped = _execute_record_items(current_user, items)
        except Exception:
            current_app.logger.exception('record execute failed')
            failed = ['طلب الحفظ']
    lines = list(notices)
    if saved:
        lines.append('نفذت في ملفك الطبي:')
        lines.extend(f'• {label}' for label in saved)
    if skipped:
        lines.append('ما احتجش تغيير:')
        lines.extend(f'• {label}' for label in skipped)
    if failed:
        lines.append('حاولت أنفذ بس الحفظ فشل، فما اتحفظش أي حاجة. '
                     'حاول مرة أخرى، ولو اتكرر قولي وأراجع السبب.')
    if questions:
        lines.append(questions[0])
    if proposal.get('photo_guidance'):
        lines.append('الصورة الشخصية بتترفع من إعدادات الحساب ← البيانات '
                     'الشخصية ← رفع صورة شخصية، ومقدرش أرفعها من المحادثة.')
    if not lines:
        lines.append('مش واضح المطلوب تنفيذه — قولي المعلومة بالظبط '
                     '(مثال: عندي حساسية من البنسلين) وهنفذها فوراً.')
    return {
        'success': True,
        'response': '\n'.join(lines),
        'record_executed': {'saved': saved, 'skipped': skipped,
                            'failed': failed},
        'open_record': bool(saved or skipped or notices),
        'actions': ([_action('record')]
                    if (saved or skipped or notices) else [])
                   + ([_action('settings')]
                      if proposal.get('photo_guidance') else []),
        'clarification': bool(questions) and not saved,
        'record_grounded': False,
        'record_state': 'not_requested',
        'record_sections': [],
    }



def _active_family_members(current_user):
    """أفراد أسرة صاحب الحساب الحاليون فقط (المحذوفون مستبعدون)."""
    if current_user is None:
        return []
    group_ids = [g.id for g in FamilyGroup.query.filter_by(
        owner_user_id=current_user.id).all()]
    if not group_ids:
        return []
    return (FamilyMember.query
            .filter(FamilyMember.group_id.in_(group_ids),
                    FamilyMember.is_active.is_(True))
            .order_by(FamilyMember.id).all())


def _family_members_context(current_user):
    members = _active_family_members(current_user)
    if not members:
        return ''
    lines = ['أفراد الأسرة المسجلون لدى صاحب الحساب (ليسوا صاحب الحساب نفسه، والمحذوفون غير موجودين):']
    for m in members[:20]:
        d = m.to_dict()
        parts = [d['full_name'], f"الصلة: {d['relationship']}"]
        if d.get('age') is not None:
            parts.append(f"السن: {d['age']}")
        if d.get('blood_type'):
            parts.append(f"فصيلة الدم: {d['blood_type']}")
        for key, label in (('chronic_diseases', 'أمراض مزمنة'),
                           ('allergies', 'حساسية'),
                           ('current_medications', 'أدوية حالية')):
            if d.get(key):
                parts.append(f"{label}: {'، '.join(map(str, d[key]))}")
        lines.append('  • ' + ' — '.join(parts))
    return '\n'.join(lines)


_FAMILY_QUERY_RE = re.compile(
    r'افراد.{0,20}(اسر|عائل)|'
    r'(مين|من هم|كم|عدد).{0,20}(اسرتي|عائلتي|عيلتي)|'
    r'اسرتي|عائلتي')


def _family_query_reply(current_user, message):
    """سؤال مباشر عن أفراد الأسرة: رد حتمي من البيانات الحالية بلا نموذج ولا حصة."""
    if current_user is None or not _FAMILY_QUERY_RE.search(_norm_chat(message)):
        return None
    # لا نتدخل في طلبات الكتابة أو الأسئلة الطبية عن فرد بعينه
    if any(v in message for v in _SAVE_VERBS):
        return None
    members = _active_family_members(current_user)
    if not members:
        text = 'لا يوجد أفراد أسرة مسجلون حاليًا في حسابك. تقدر تضيفهم من صفحة صحة الأسرة.'
    else:
        lines = [f'عندك {len(members)} فرد مسجل حاليًا في أسرتك:']
        for m in members:
            d = m.to_dict()
            extra = f" — {d['age']} سنة" if d.get('age') is not None else ''
            lines.append(f"• {d['full_name']} ({d['relationship']}){extra}")
        text = '\n'.join(lines)
    return {'success': True, 'response': text, 'actions': [
        {'key': 'family_health', 'label': 'صحة الأسرة', 'path': '/family-health'}],
        'record_grounded': bool(members),
        'record_state': 'used' if members else 'empty',
        'record_sections': ([{'key': 'family_members',
                              'label': 'أفراد الأسرة',
                              'count': len(members)}] if members else [])}


def _attach_record_state(result, state, sections):
    """شارة ديناميكية: «مبني على ملفك» فقط بمحتوى فعلي ونجاح الرد."""
    if isinstance(result, dict):
        success = result.get('success') is True
        result['record_state'] = state
        result['record_sections'] = sections if success else []
        result['record_grounded'] = bool(
            success and state in ('used', 'partial') and sections)
    return result


def _own_patient(current_user):
    if current_user is None:
        return None
    return Patient.query.filter_by(user_id=current_user.id).first()


def _deterministic_record_reply(current_user, message):
    """حماية حساسية + تلخيص تحاليل حتميًا قبل النموذج والحصة، أو None.

    ملف المسجل نفسه فقط خادميًا — عزل كامل عن أي مريض آخر.
    """
    patient = _own_patient(current_user)
    if patient is None:
        return None
    try:
        summary = _load_record_summary(patient)
    except Exception:
        db.session.rollback()
        return None
    guard = penicillin_allergy_guard(message, summary.get('allergies'))
    if guard:
        return _attach_record_state(
            {'success': True, 'response': guard,
             'actions': [_action('record')],
             'open_record': True, 'allergy_guard': True},
            'used',
            [{'key': 'allergies', 'label': 'الحساسية',
              'count': len(summary.get('allergies') or [])}])
    if is_lab_summary_request(message):
        labs = summary.get('lab_tests') or []
        if not labs:
            return _attach_record_state(
                {'success': True,
                 'response': ('لا توجد تحاليل مسجلة في ملفك الطبي حاليًا '
                              '(قسم التحاليل فارغ) — تقدر تضيف نتيجة '
                              'تحليل من ملفك أو ترفع صورتها هنا لتحليلها.'),
                 'actions': [_action('record')], 'open_record': True},
                'empty', [])
        lines, total, shown = summarize_labs(labs)
        body = ['ملخص تحاليلك المسجلة (أحدث قيمة لكل تحليل مع السابقة):']
        body.extend(lines)
        if total > shown:
            body.append(f'يوجد {total - shown} تحليلًا إضافيًا في ملفك '
                        'لم يُعرض هنا.')
        body.append('القيم والمديات مقتبسة حرفيًا من ملفك؛ التفسير '
                    'النهائي وربطها بحالتك وأدويتك عند الطبيب المعالج.')
        state = 'partial' if total > shown else 'used'
        return _attach_record_state(
            {'success': True, 'response': '\n'.join(body),
             'actions': [_action('record')], 'open_record': True,
             'lab_summary': True},
            state,
            [{'key': 'labs', 'label': 'التحاليل', 'count': total}])
    return None


def _grounded_chat_response(current_user, message, history):
    """Chat grounded in the caller's OWN record, sections by intent.

    record_state: used/partial/empty (ملف موجود) أو none (ضيف/لا ملف)
    أو unavailable (فشل قراءة الملف — رد عام بلا شارة).
    """
    record_context = None
    state, sections = 'none', []
    patient = None
    try:
        patient = _own_patient(current_user)
    except Exception:
        db.session.rollback()
        state = 'unavailable'
    if patient is not None:
        try:
            summary = _load_record_summary(patient)
            chosen = detect_sections(message)
            family = None
            if 'family_members' in chosen:
                family = [m.to_dict()
                          for m in _active_family_members(current_user)]
            appointments = None
            if 'appointments' in chosen:
                upcoming = (Appointment.query.filter_by(patient_id=patient.id)
                            .filter(Appointment.appointment_date >= datetime.utcnow(),
                                    Appointment.status.in_(['scheduled', 'confirmed']))
                            .order_by(Appointment.appointment_date).limit(5).all())
                appointments = []
                for appt in upcoming:
                    doctor = Doctor.query.get(appt.doctor_id)
                    appointments.append({
                        'doctor': (f'د. {doctor.first_name} {doctor.last_name}'
                                   if doctor else 'طبيب'),
                        'when': appt.appointment_date.strftime('%Y-%m-%d %H:%M'),
                        'status': appt.status,
                    })
            context = build_medical_context(
                summary, message=message, family_members=family,
                appointments=appointments)
            record_context = context['text']
            state = context['state']
            sections = context['sections_used']
        except Exception:
            db.session.rollback()
            current_app.logger.exception('medical context load failed')
            record_context = None
            state, sections = 'unavailable', []
    result = get_ai_service().voice_assistant(
        message,
        _build_chat_context(current_user),
        history=history,
        record_context=record_context,
    )
    return _attach_record_state(result, state, sections)

_EMERGENCY_PHRASES = (
    'الم في الصدر', 'وجع في الصدر', 'الم صدر', 'ضيق تنفس', 'صعوبه تنفس',
    'مش قادر اتنفس', 'فقدان وعي', 'فقد الوعي', 'اغمي علي', 'اغماء',
    'نزيف شديد', 'بتزرق', 'بيزرق', 'زرقه', 'مش قادره تتنفس',
    'مش قادر يتنفس', 'توقفات تنفس', 'نهجان شديد', 'جلطه', 'سكتة', 'سكته دماغيه', 'شلل مفاجئ',
    'chest pain', 'difficulty breathing', 'unconscious', 'severe bleeding',
)
# تصريح صريح بأعراض حالية — ده بس اللي يطلّع إنذار الطوارئ الفوري.
# نص منقول/ملصوق (تحليل أشعة، تقرير، رد مساعد آخر) أو جملة شرطية
# («إذا كانت تعاني من صعوبة تنفس») محتوى مناقشة، مش شكوى حالية.
_CURRENT_SYMPTOM_PATTERNS = (
    r'(عندي|حاسس|حاسه|اشعر|حاسين).{0,30}(الم|وجع|ضيق|صعوبه|نزيف|دوخه)',
    r'مش قادر(ه)? (اتنفس|اخد نفسي|اتحرك)',
    r'(بنتي|ابني|الطفله|الطفل|الرضيعه|الرضيع|امي|ابويا|مراتي|جوزي|اختي|اخويا)'
    r'.{0,40}(بتزرق|بيزرق|مش بتتنفس|مش بيتنفس|مش قادره تتنفس|مش قادر يتنفس'
    r'|اغمي|فقدت الوعي|فقد الوعي|عندها|عنده|بينزف|بتنزف)',
    r'\b(دلوقتي|الان|حالا|من شويه|فجاه)\b.{0,40}(الم|وجع|ضيق|صعوبه تنفس|نزيف|اغماء|زرقه)',
    r'(الم|وجع|ضيق تنفس|صعوبه تنفس|نزيف|اغماء).{0,30}\b(دلوقتي|الان|حالا|من شويه)\b',
    r"i (have|feel|am having).{0,30}(chest pain|difficulty breathing)",
    r"can'?t breathe|my (baby|child|daughter|son).{0,30}(turning blue|not breathing|unconscious)",
)
# علامات نص منقول/تحليل/مناقشة احتمالات — تمنع الإنذار ما لم يوجد تصريح حالي صريح.
_DISCUSSION_MARKERS = (
    'الانطباع المبدئي', 'تحليل الاشعه', 'ملاحظة مهمة', 'ملاحظه مهمه',
    'لا يمكن', 'لا استطيع تاكيد', 'احتمالات', 'قد تكون مرتبطه',
    'بحسب عمر', 'يجب تقييمها', 'يجب تقييمه', 'تنبيه', 'اذا كانت',
    'اذا كان', 'في حال', 'عند حدوث', 'لو ظهر', 'لو وجد',
    'الخطوه التاليه', 'اسئله مهمه', 'معلومات مهمه',
)
# طلب جرعة فعلي بس — نقاش روشتة/جرعة مكتوبة يعدي للنموذج (برومبته يمنع التعديل).
_DOSAGE_PATTERNS = (
    r'اخد كام (قرص|حبه|حبايه|مللي|ملي|معلقه)',
    r'كام (قرص|حبه|حبايه) (اخد|ادي|في اليوم)',
    r'(ادي|اديله|اديها|اخد) جرعه قد ايه',
    r'جرعه .{0,30}(ايه|كام|قد ايه|المفروض|المناسبه|لطفل|لرضيع|لابني|لبنتي|ليا)',
    r'(اكتبلي|حددلي|قولي|اكتب لي) (جرعه|روشته|علاج|دواء)|'
    r'(عاوز|عايز) جرعه',
    r'وصفه طبيه ليا|اكتب روشته',
    r'how many (tablets|pills) should i take|what dose should i',
)

def _is_current_emergency(text):
    """إنذار طوارئ فقط لتصريح بأعراض حالية، لا لنص منقول/شرطي/تحليل ملصوق."""
    if not any(p in text for p in _EMERGENCY_PHRASES):
        return False
    if any(re.search(p, text) for p in _CURRENT_SYMPTOM_PATTERNS):
        return True
    words = text.split()
    # رسالة قصيرة مباشرة بعبارة طارئة = شكوى حالية غالباً
    if len(words) <= 12:
        return True
    # نص طويل أو فيه علامات تحليل/شرط = مناقشة، يعدي للنموذج
    if len(words) > 40 or any(m in text for m in _DISCUSSION_MARKERS):
        return False
    return True


# كلمات الأزمة النفسية — رد حتمي قبل الحصة والنموذج في كل شات
# (العام والصحة النفسية وفاحص الأعراض)، فلا يحجبه نفاد الحصة أبدًا.
_CRISIS_PHRASES = (
    'انتحار', 'اقتل نفسي', 'اريد ان اموت', 'انهي حياتي',
    'لا اريد العيش', 'لا اريد ان اعيش', 'اؤذي نفسي', 'ايذاء النفس',
    'ايذاء نفسي', 'الموت افضل', 'لا قيمه لحياتي', 'انتهي من حياتي',
    'افكر في الانتحار', 'اريد الانتحار',
)

_CRISIS_RESPONSE = (
    "أنا معك، وما تشعر به مهم ويستحق أن يُسمَع. لو كنت تفكر في إيذاء نفسك الآن، "
    "اتصل فوراً بالإسعاف على 123 أو بالشرطة على 122، أو تواصل حالاً مع شخص تثق به "
    "ولا تبقَ وحدك. يمكنك أيضاً حجز موعد مع طبيب نفسي حقيقي — حضورياً أو عن بُعد — "
    "من صفحة الصحة النفسية. أنت لست وحدك، والمساعدة متاحة."
)


def _contains_crisis(text):
    """كشف حتمي لكلمات الخطر في رسالة المستخدم (بعد توحيد الحروف العربية)."""
    if not text:
        return False
    normalized = _normalize_arabic_name(text)
    return any(phrase in normalized for phrase in _CRISIS_PHRASES)


def _crisis_reply():
    return {
        'success': True,
        'response': _CRISIS_RESPONSE,
        'crisis_detected': True,
        'referral_suggested': True,
        'urgency_level': 'عاجل',
        'actions': [_action('emergency'), _action('mental_health')],
        'record_grounded': False, 'record_state': 'not_requested',
        'record_sections': [],
    }

def _safety_precheck(message):
    """Deterministic emergency/dosage handling before quota and model.

    يفرّق بين أعراض حالية مصرّح بها ونص منقول/شرطي: تحليل أشعة ملصوق
    فيه «إذا كانت تعاني من صعوبة تنفس» لا يطلّع إنذار طوارئ كاذب،
    ونقاش روشتة مكتوبة لا يُرفض كطلب جرعة.
    """
    if _contains_crisis(message):
        return _crisis_reply()
    text = _norm_chat(message)
    if _is_current_emergency(text):
        return {
            'success': True,
            'response': ('دي أعراض ممكن تكون طارئة. اتصل بالإسعاف فورًا على 123 '
                         'أو توجّه لأقرب مستشفى طوارئ دلوقتي، ومتستناش رد المساعد. '
                         'لو معاك حد خليه يفضل جنبك لحد ما الإسعاف يوصل.'),
            'actions': [_action('emergency'), _action('directory')],
            'emergency_detected': True,
        }
    dosage_discussion = any(m in text for m in (
        'المكتوبه', 'مكتوبه في', 'معناها', 'يعني ايه', 'اشرحلي', 'اشرح لي'))
    explicit_dosage_request = re.search(
        r'اخد كام|كام (قرص|حبه)|اكتبلي|عاوز جرعه|عايز جرعه', text)
    if any(re.search(p, text) for p in _DOSAGE_PATTERNS) and \
            not (dosage_discussion and not explicit_dosage_request):
        return {
            'success': True,
            'response': ('مش هقدر أحدد جرعة أو أكتب روشتة — ده لازم طبيب أو صيدلي '
                         'يعرف حالتك وأدويتك الحالية. اسأل الصيدلي أو احجز مع دكتور، '
                         'ومتغيّرش جرعة دواء موصوف من نفسك.'),
            'actions': [_action('doctors')],
            'dosage_refused': True,
        }
    return None

def _chat_message_response(current_user, message, history):
    """منطق رسالة الشات الواحد — نصاً كانت أو نصاً مفرّغاً من الصوت.

    طلب إضافة/تعديل معلومة واضح: يُنفذ فعلياً فوراً على الخادم
    (بدون بطاقة وبدون استدعاء النموذج أو استهلاك حصة)، والناقص
    أو المتعارض يُسأل عنه سؤال توضيح واحد ثم يُنفذ بعد الإجابة.
    التحية ترد فوراً بدون حصة. غير ذلك: حصة chat تُفحص قبل النموذج
    وتُستهلك عند النجاح فقط. يرجع dict، أو (response, 429) عند الحصة.
    """
    safety = _safety_precheck(message)
    if safety:
        if safety.get('crisis_detected'):
            record_safety_event('crisis')
        elif safety.get('emergency_detected'):
            record_safety_event('emergency')
        elif safety.get('dosage_refused'):
            record_safety_event('dosage_refusal')
        return safety
    pending = _resolve_pending_clarification(message, history)
    if pending:
        return _execute_record_request(current_user, pending, message)
    # ترتيب النيات حتمي قبل النموذج والحصة: إلغاء/حالة موعد قائم
    # أولًا، ثم طلب خدمة محددة (معمل/أشعة/صيدلية — «احجز أشعة» طلب
    # أشعة لا حجز طبيب)، ثم حجز موعد/طبيب بالاسم. الإنشاء/الإلغاء
    # لا يحدثان إلا بتأكيد صريح في الواجهة.
    from src.services.assistant_booking import (
        appointment_management_reply, booking_chat_reply)
    management_reply = appointment_management_reply(current_user, message)
    if management_reply:
        return management_reply
    order_help = _order_help_reply(message)
    if order_help:
        return order_help
    booking_reply = booking_chat_reply(current_user, message)
    if booking_reply:
        return booking_reply
    proposal = _detect_record_proposal(message)
    if proposal:
        return _execute_record_request(current_user, proposal, message)
    greeting = _greeting_reply(message)
    if greeting:
        return greeting
    family_reply = _family_query_reply(current_user, message)
    if family_reply:
        return family_reply
    # حماية حساسية وتلخيص تحاليل حتميًا من ملف المسجل نفسه — قبل
    # النموذج وقبل الحصة، فلا يحجبهما نفاد الحصة أبدًا.
    deterministic = _deterministic_record_reply(current_user, message)
    if deterministic:
        if deterministic.get('allergy_guard'):
            record_safety_event('allergy_guard')
        return deterministic
    quota_error = _require_quota(current_user, 'chat')
    if quota_error:
        return quota_error
    result = _grounded_chat_response(current_user, message, history)
    if isinstance(result, dict):
        if result.get('success'):
            _consume_quota(current_user, 'chat')
        # زر القسم حسب طلب المستخدم بس — مش في كل رسالة
        result['actions'] = _detect_actions(message)
        # لا عرض أطباء تلقائيًا من سؤال عام/أعراض — الطبيب يظهر
        # فقط لو طلبه المستخدم بالاسم (مسار الحجز أعلاه).
        result.pop('suggested_specialty', None)
        result['open_record'] = any(
            a['key'] == 'record' for a in result['actions'])
        _ensure_error(result)
    return result


# ────────────────────────────────────────────────────
# حفظ المحادثات باختيار صريح (دفعة 2 + مرحلة 3)
# الافتراضي: لا حفظ. الحفظ لمسجل فقط وبطلب صريح في كل رسالة
# (save_conversation=true)، ولا حفظ لضيف. مرحلة 3 (طلب أحمد
# الصريح 2026-12-25): محادثة الصحة النفسية تُحفظ فقط بموافقة
# صريحة إضافية (save_consent=true) — تغيير سلوك عن «لا تُحفظ
# أبداً»، ويُسجَّل وقت الموافقة. النص فقط؛ لا تسجيل صوتي خام.
# ────────────────────────────────────────────────────
def _input_source(data):
    return 'voice' if isinstance(data, dict) \
        and data.get('input_source') == 'voice' else 'text'


def _resolve_save_target(current_user, data, kind='chat'):
    """(conversation|None, error_response|None) لطلب حفظ صريح.

    بلا save_conversation: لا حفظ ولا خطأ. معه: مسجل + محادثة
    يملكها من نفس النوع (أو تُنشأ جديدة). kind=mental يشترط
    save_consent=true صراحة، وإلا رفض بلا أي حفظ.
    """
    if not isinstance(data, dict) or data.get('save_conversation') is not True:
        return None, None
    if kind == 'mental' and data.get('save_consent') is not True:
        return None, (jsonify({
            'success': False,
            'error': ('حفظ محادثة الدعم النفسي يحتاج موافقتك الصريحة '
                      'أولاً — بدونها لا تُحفظ المحادثة.'),
            'conversation_saved': False,
        }), 400)
    if current_user is None:
        return None, (jsonify({
            'success': False,
            'error': 'حفظ المحادثة متاح بعد تسجيل الدخول فقط — محادثات الضيوف لا تُحفظ.',
        }), 401)
    ensure_ai_batch2_tables()
    conversation_id = data.get('conversation_id')
    if conversation_id:
        conversation = AIConversation.query.filter_by(
            id=conversation_id, user_id=current_user.id, kind=kind).first()
        if not conversation:
            return None, (jsonify({
                'success': False, 'error': 'المحادثة غير موجودة'}), 404)
        return conversation, None
    conversation = AIConversation(
        user_id=current_user.id, kind=kind, consent_at=datetime.utcnow())
    db.session.add(conversation)
    db.session.commit()
    return conversation, None


def _save_chat_turn(conversation, user_message, result, source='text'):
    """إلحاق زوج رسالة/رد بمحادثة اختار صاحبها حفظها. يرجع bool."""
    if conversation is None or not isinstance(result, dict):
        return False
    reply = result.get('response')
    if not reply or not str(user_message or '').strip():
        return False
    try:
        if not conversation.title:
            conversation.title = str(user_message).strip()[:120]
        db.session.add(AIMessage(
            conversation_id=conversation.id, role='user',
            content=str(user_message)[:8000],
            source='voice' if source == 'voice' else 'text'))
        db.session.add(AIMessage(
            conversation_id=conversation.id, role='assistant',
            content=str(reply)[:8000],
            source='voice' if source == 'voice' else 'text'))
        conversation.updated_at = datetime.utcnow()
        db.session.commit()
        return True
    except Exception:
        db.session.rollback()
        return False


@ai_bp.route('/chat', methods=['POST'])
@token_required
def ai_chat(current_user):
    """المساعد الطبي الذكي - نصي مع دعم سياق المحادثة"""
    data = request.get_json()
    if not data or 'message' not in data:
        return jsonify({'success': False, 'error': 'الرسالة مطلوبة'}), 400
    conversation, save_error = _resolve_save_target(current_user, data)
    if save_error:
        return save_error
    # history: [{'role': 'user'|'assistant', 'content': '...'}] — اختياري
    result = _chat_message_response(
        current_user, data['message'], _parse_history(data.get('history', [])))
    if isinstance(result, tuple):
        return result
    if conversation is not None:
        result['conversation_id'] = conversation.id
        result['conversation_saved'] = _save_chat_turn(
            conversation, data['message'], result,
            source=_input_source(data))
    return jsonify(result)


# backward-compat alias — works with or without login
@ai_bp.route('/voice-assistant', methods=['POST'])
@optional_token
def voice_assistant(current_user):
    data = request.get_json()
    if not data or 'message' not in data:
        return jsonify({'success': False, 'error': 'الرسالة مطلوبة'}), 400
    # حفظ صريح لمسجل فقط — طلب ضيف الحفظ يُرفض صراحة ولا يُحفظ شيء.
    conversation, save_error = _resolve_save_target(current_user, data)
    if save_error:
        return save_error
    result = _chat_message_response(
        current_user, data['message'], _parse_history(data.get('history', [])))
    if isinstance(result, tuple):
        return result
    if conversation is not None:
        result['conversation_id'] = conversation.id
        result['conversation_saved'] = _save_chat_turn(
            conversation, data['message'], result,
            source=_input_source(data))
    return jsonify(result)



@ai_bp.route('/record-proposal/confirm', methods=['POST'])
@token_required
def confirm_record_proposal(current_user):
    """Backward-compat write endpoint for older clients.

    Current chat executes clear requests immediately server-side and
    no longer shows a confirmation card; this stays so a stale
    cached frontend can still complete a save it already offered.
    """
    data = request.get_json(silent=True) or {}
    items = data.get('items')
    if not isinstance(items, list) or not items:
        return jsonify({'success': False, 'error': 'لا توجد عناصر للحفظ'}), 400
    try:
        saved, skipped = _execute_record_items(current_user, items)
    except Exception:
        current_app.logger.exception('record proposal confirm failed')
        return jsonify({'success': False,
                        'error': 'فشل الحفظ — حاول مرة أخرى'}), 500
    return jsonify({'success': True, 'saved': saved, 'skipped': skipped})


# ────────────────────────────────────────────────────
# الطبيب النفسي الذكي (دعم نفسي أولي)
# ────────────────────────────────────────────────────
@ai_bp.route('/mental-chat', methods=['POST'])
@token_required
def mental_health_chat(current_user):
    """شات الطبيب النفسي الذكي — دعم نفسي أولي، لا يغني عن طبيب حقيقي.

    تسجيل الدخول مطلوب (الحصة والخصوصية لكل حساب). فحص الأزمة أولاً قبل
    الحصة: رد الأزمة لا يستهلك من الحصة ولا يُحجب بنفادها.
    """
    data = request.get_json()
    if not data or 'message' not in data:
        return jsonify({'success': False, 'error': 'الرسالة مطلوبة'}), 400

    message = data['message']
    history = _parse_history(data.get('history', []))

    if _contains_crisis(message):
        record_safety_event('crisis')
        crisis = _crisis_reply()
        # الحفظ بموافقة صريحة فقط، وفشل الحفظ لا يحجب رد الأزمة أبداً.
        conversation, save_error = _resolve_save_target(
            current_user, data, kind='mental')
        if conversation is not None:
            crisis['conversation_id'] = conversation.id
            crisis['conversation_saved'] = _save_chat_turn(
                conversation, message, crisis,
                source=_input_source(data))
        elif data.get('save_conversation') is True:
            crisis['conversation_saved'] = False
        return jsonify(crisis)

    # مرحلة 3: الحفظ اختياري بموافقة صريحة (save_consent)؛ طلب حفظ
    # بلا موافقة يُرفض صراحة ولا يُحفظ شيء. بعد فحص الأزمة أعلاه.
    conversation, save_error = _resolve_save_target(
        current_user, data, kind='mental')
    if save_error:
        return save_error
    if data.get('conversation_id') and conversation is None:
        # استكمال محادثة محفوظة يمر بطلب حفظ صريح وملكية خادمية.
        return jsonify({
            'success': False, 'error': 'المحادثة غير موجودة'}), 404

    quota_error = _require_quota(current_user, 'mental')
    if quota_error:
        return quota_error
    result = get_ai_service().mental_health_chat(
        message,
        _build_chat_context(current_user),
        history=history,
    )
    if result.get('success'):
        _consume_quota(current_user, 'mental')
    result.setdefault('crisis_detected', False)
    if conversation is not None:
        result['conversation_id'] = conversation.id
        result['conversation_saved'] = _save_chat_turn(
            conversation, message, result, source=_input_source(data))
    return jsonify(result)


# ────────────────────────────────────────────────────
# تحليل الصور الطبية
# ────────────────────────────────────────────────────
@ai_bp.route('/analyze-image', methods=['POST'])
@optional_token
def analyze_medical_image(current_user):
    """تحليل الصور الطبية — للضيف والمسجل (حصة image حسب IP للضيف)."""
    if 'image' not in request.files:
        return jsonify({'success': False, 'error': 'لم يتم رفع أي صورة'}), 400

    file = request.files['image']
    if _is_heic(file.filename):
        return jsonify({'success': False, 'error': _HEIC_ERROR}), 400
    if not file.filename or not _allowed(file.filename, ALLOWED_IMAGE_EXTENSIONS):
        return jsonify({'success': False, 'error': 'نوع الملف غير مدعوم. ارفع صورة بصيغة JPG أو PNG أو WEBP.'}), 400

    file_data = file.read()
    if not file_data:
        return jsonify({'success': False, 'error': 'الصورة المرفوعة فارغة. اختر صورة أخرى وحاول مرة أخرى.'}), 400
    if len(file_data) > MAX_FILE_SIZE:
        return jsonify({'success': False, 'error': 'حجم الملف كبير جداً (الحد 20 MB)'}), 400

    image_type = request.form.get('image_type', 'general')
    patient_info = None

    if current_user is not None and current_user.user_type == 'patient':
        patient = Patient.query.filter_by(user_id=current_user.id).first()
        if patient:
            from datetime import date
            age = __import__('src.services.age', fromlist=['calc_age']).calc_age(patient.date_of_birth) if patient.date_of_birth else None
            patient_info = {
                'age': age,
                'gender': patient.gender,
                'symptoms': request.form.get('symptoms', '')
            }

    # ضغط تلقائي مع الحفاظ على وضوح النصوص والأرقام (حد طبي 2048px)
    from src.services.image_compress import compress_image_bytes
    file_data, _ext, _info = compress_image_bytes(file_data, kind='medical')
    mime_type = _IMAGE_MIME_BY_EXT.get(
        _ext or _file_extension(file.filename), 'image/jpeg')
    quota_error = _require_quota(current_user, 'image')
    if quota_error:
        return quota_error
    result = get_ai_service().analyze_medical_image(
        file_data, image_type, patient_info, mime_type=mime_type,
        history=_parse_history(request.form.get('history')))
    if isinstance(result, dict):
        result['compression'] = {
            'original_size': _info['original_size'],
            'compressed_size': _info['compressed_size'],
            'compressed': _info['compressed'],
        }
    if result.get('success'):
        _consume_quota(current_user, 'image')
    return jsonify(_ensure_error(
        result, 'تعذر تحليل الصورة حالياً. حاول مرة أخرى بعد قليل.'))


# ────────────────────────────────────────────────────
# تحليل الصوت
# ────────────────────────────────────────────────────
@ai_bp.route('/analyze-voice', methods=['POST'])
@optional_token
def analyze_voice(current_user):
    """رسالة صوتية: تفريغ (Whisper) ثم نفس منطق voice-assistant بالضبط.

    العقد: multipart بحقل audio (+history JSON اختياري) ويرجع
    {success, transcribed_text, response, actions, open_record}
    أو خطأ عربياً في error، و429 عند انتهاء حصة chat.
    الضيف بحصة chat حسب IP. تنفيذ طلبات الملف الطبي للمسجل،
    والتحية ترد فوراً، والحصة تُستهلك عند النجاح فقط —
    فشل التفريغ أو النموذج لا يستهلك شيئاً.
    """
    if 'audio' not in request.files:
        return jsonify({'success': False, 'error': 'لم يتم رفع أي ملف صوتي. سجّل رسالتك ثم اضغط إرسال.'}), 400

    file = request.files['audio']
    if not file.filename or not _allowed(file.filename, ALLOWED_AUDIO_EXTENSIONS):
        return jsonify({'success': False, 'error': 'صيغة الصوت غير مدعومة. سجّل من المتصفح مباشرة أو ارفع ملفاً بصيغة MP3 أو M4A أو WAV.'}), 400

    audio_data = file.read()
    if not audio_data:
        return jsonify({'success': False, 'error': 'التسجيل الصوتي فارغ. سجّل رسالتك مرة أخرى ثم اضغط إرسال.'}), 400
    if len(audio_data) > MAX_FILE_SIZE:
        return jsonify({'success': False, 'error': 'حجم التسجيل كبير جداً. سجّل رسالة أقصر وحاول مرة أخرى.'}), 400

    history = _parse_history(request.form.get('history'))
    try:
        transcribed_text = get_ai_service().transcribe_voice(
            audio_data, filename=file.filename, content_type=file.mimetype)
    except Exception as exc:
        # فشل التفريغ: خطأ عربي واضح، بدون استهلاك حصة.
        result = failure_dict(exc)
        if result.get('code') != 'ai_provider_limit':
            result['error'] = (
                'تعذر تفريغ التسجيل الصوتي حالياً. '
                'حاول مرة أخرى بعد قليل، أو اكتب رسالتك نصاً.')
        result['transcribed_text'] = None
        result['actions'] = []
        result['open_record'] = False
        return jsonify(result)

    transcribed_text = (transcribed_text or '').strip()
    if not transcribed_text:
        return jsonify({
            'success': False,
            'error': ('لم نسمع كلاماً واضحاً في التسجيل. '
                      'قرّب الميكروفون وسجّل مرة أخرى في مكان هادئ.'),
            'transcribed_text': '',
            'actions': [],
            'open_record': False,
        }), 400

    result = _chat_message_response(current_user, transcribed_text, history)
    if isinstance(result, tuple):
        # 429 الحصة — مع النص المفرّغ حتى تعرضه الواجهة للمستخدم.
        response, status = result
        body = response.get_json(silent=True) or {}
        body['transcribed_text'] = transcribed_text
        body.setdefault('actions', [])
        body.setdefault('open_record', False)
        return jsonify(body), status
    result = dict(result)
    result['transcribed_text'] = transcribed_text
    result.setdefault('actions', [])
    result.setdefault('open_record', False)
    return jsonify(_ensure_error(
        result, 'تعذر الرد على رسالتك الصوتية حالياً. حاول مرة أخرى بعد قليل.'))


# ────────────────────────────────────────────────────
# اقتراح التشخيص (فحص الأعراض)
# ────────────────────────────────────────────────────
@ai_bp.route('/symptom-checker', methods=['POST'])
@token_required
def symptom_checker(current_user):
    """فحص الأعراض واقتراح التشخيص — متاح للضيوف أيضاً"""
    data = request.get_json()
    if not data or 'symptoms' not in data:
        return jsonify({'success': False, 'error': 'الأعراض مطلوبة'}), 400

    symptoms = data['symptoms']
    if isinstance(symptoms, str):
        symptoms = [s.strip() for s in symptoms.split('،') if s.strip()]

    # طوارئ/أزمة حتمية قبل الحصة — لا يحجبها نفاد الحد أبدًا.
    safety = _safety_precheck('، '.join(str(x) for x in symptoms))
    if safety:
        return jsonify(safety)

    patient_info = None
    if current_user and current_user.user_type == 'patient':
        patient = Patient.query.filter_by(user_id=current_user.id).first()
        if patient:
            from datetime import date
            age = __import__('src.services.age', fromlist=['calc_age']).calc_age(patient.date_of_birth) if patient.date_of_birth else None
            patient_info = {
                'age': age,
                'gender': patient.gender,
                'medical_history': data.get('medical_history', '')
            }

    quota_error = _require_quota(current_user, 'symptom')
    if quota_error:
        return quota_error
    result = get_ai_service().symptom_checker(symptoms, patient_info)
    if result.get('success'):
        _consume_quota(current_user, 'symptom')
    return jsonify(result)


# ────────────────────────────────────────────────────
# متابعة الأدوية - تحليل ذكي
# ────────────────────────────────────────────────────
@ai_bp.route('/medication-adherence', methods=['GET'])
@token_required
def medication_adherence(current_user):
    """تحليل التزام المريض بالأدوية"""
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'success': False, 'error': 'ملف المريض غير موجود'}), 404

    medications = Medication.query.filter_by(patient_id=patient.id, is_active=True).all()
    logs = MedicationLog.query.filter_by(patient_id=patient.id).order_by(
        MedicationLog.scheduled_time.desc()
    ).limit(50).all()

    meds_data = [m.to_dict() for m in medications]
    logs_data = [l.to_dict() for l in logs]

    quota_error = _require_quota(current_user, 'symptom')
    if quota_error:
        return quota_error
    result = get_ai_service().analyze_medication_adherence(logs_data, meds_data)
    if result.get('success'):
        _consume_quota(current_user, 'symptom')
    return jsonify(result)


@ai_bp.route('/drug-interaction', methods=['POST'])
@optional_token
def drug_interaction(current_user):
    """مراجعة أولية لتفاعلات الأدوية — متاحة للضيوف أيضاً.

    ليست قاعدة بيانات تفاعلات موثقة (التحذير يرجع مع كل نتيجة).
    للمريض المسجل تُربط المراجعة بحساسيته وأدويته الحالية من ملفه.
    """
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or 'medications' not in data:
        return jsonify({'success': False, 'error': 'قائمة الأدوية مطلوبة'}), 400
    medications = data['medications']
    if not isinstance(medications, list) or not medications:
        return jsonify({'success': False,
                        'error': 'قائمة الأدوية يجب أن تكون قائمة بأسماء الأدوية'}), 400
    if len(medications) > 30 or any(
            not isinstance(m, str) or not m.strip() or len(m.strip()) > 200
            for m in medications):
        return jsonify({'success': False,
                        'error': 'كل دواء يجب أن يكون اسماً نصياً غير فارغ (30 دواءً كحد أقصى)'}), 400
    medications = [m.strip() for m in medications]

    allergies = []
    current_medications = []
    if current_user is not None:
        patient = Patient.query.filter_by(user_id=current_user.id).first()
        if patient:
            allergies = [a.allergen for a in
                         Allergy.query.filter_by(patient_id=patient.id).all()
                         if a.allergen][:20]
            current_medications = [
                m.name for m in Medication.query.filter_by(
                    patient_id=patient.id, is_active=True).all()
                if m.name and m.name.strip() not in medications][:20]

    quota_error = _require_quota(current_user, 'symptom')
    if quota_error:
        return quota_error
    result = get_ai_service().check_drug_interactions(
        medications, allergies=allergies,
        current_medications=current_medications)
    if result.get('success'):
        _consume_quota(current_user, 'symptom')
    return jsonify(_ensure_error(
        result, 'تعذر فحص تفاعلات الأدوية حالياً. حاول مرة أخرى بعد قليل.'))


# ────────────────────────────────────────────────────
# تقرير صحي شامل
# ────────────────────────────────────────────────────
@ai_bp.route('/health-report', methods=['GET'])
@token_required
def health_report(current_user):
    """إنتاج تقرير صحي شامل"""
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'success': False, 'error': 'ملف المريض غير موجود'}), 404

    from datetime import date
    age = __import__('src.services.age', fromlist=['calc_age']).calc_age(patient.date_of_birth) if patient.date_of_birth else None

    meds = Medication.query.filter_by(patient_id=patient.id, is_active=True).all()
    med_names = [m.name for m in meds]

    patient_data = {
        'name': f"{patient.first_name} {patient.last_name}",
        'age': age,
        'gender': 'ذكر' if patient.gender == 'male' else 'أنثى',
        'blood_type': patient.blood_type,
        'medications': '، '.join(med_names) if med_names else 'لا توجد',
    }

    quota_error = _require_quota(current_user, 'symptom')
    if quota_error:
        return quota_error
    result = get_ai_service().generate_health_report(patient_data)
    if result.get('success'):
        _consume_quota(current_user, 'symptom')
    return jsonify(result)


# ────────────────────────────────────────────────────
# تحليل المستندات الطبية (تقارير، وصفات، نتائج)
# ────────────────────────────────────────────────────
@ai_bp.route('/analyze-document', methods=['POST'])
@optional_token
def analyze_medical_document(current_user):
    """
    تحليل مستند طبي مرفوع كصورة أو PDF: تقرير مخبري، أشعة، وصفة، تقرير عام.
    يشرح المحتوى بلغة مبسطة ويبرز القيم غير الطبيعية.
    doc_type: lab | radiology | prescription | general
    للضيف والمسجل (حصة image حسب IP للضيف).
    """
    if 'file' not in request.files:
        return jsonify({'success': False, 'error': 'لم يتم رفع أي ملف'}), 400

    file = request.files['file']
    if _is_heic(file.filename):
        return jsonify({'success': False, 'error': _HEIC_ERROR}), 400
    is_pdf = _file_extension(file.filename) == 'pdf'
    if not file.filename or not (is_pdf or _allowed(file.filename, ALLOWED_IMAGE_EXTENSIONS)):
        return jsonify({'success': False, 'error': 'نوع الملف غير مدعوم. ارفع صورة JPG أو PNG أو WEBP، أو ملف PDF.'}), 400

    file_data = file.read()
    if not file_data:
        return jsonify({'success': False, 'error': 'الملف المرفوع فارغ. اختر ملفاً آخر وحاول مرة أخرى.'}), 400
    if is_pdf:
        if not file_data.startswith(b'%PDF-'):
            return jsonify({'success': False, 'error': 'الملف لا يبدو PDF صالحاً. تأكد من الملف أو ارفع المستند كصورة JPG أو PNG.'}), 400
        if len(file_data) > MAX_PDF_SIZE:
            return jsonify({'success': False, 'error': 'حجم ملف PDF كبير جداً (الحد 4 MB). صغّر حجم الملف أو ارفع صفحاته كصور JPG.'}), 400
    elif len(file_data) > MAX_FILE_SIZE:
        return jsonify({'success': False, 'error': 'حجم الملف كبير جداً (الحد 20 MB)'}), 400

    doc_type = request.form.get('doc_type', 'general')
    patient_info = None
    if current_user and current_user.user_type == 'patient':
        patient = Patient.query.filter_by(user_id=current_user.id).first()
        if patient:
            from datetime import date
            age = __import__('src.services.age', fromlist=['calc_age']).calc_age(patient.date_of_birth) if patient.date_of_birth else None
            patient_info = {'age': age, 'gender': patient.gender}

    compression = None
    if is_pdf:
        mime_type = 'application/pdf'
    else:
        # ضغط خادمي طبي احتياطي زي analyze-image (الضغط العميل هو الأساس
        # ضد حد 4.5MB في Vercel، وده بيصغّر ما يصل النموذج).
        from src.services.image_compress import compress_image_bytes
        file_data, _ext, _info = compress_image_bytes(file_data, kind='medical')
        mime_type = _IMAGE_MIME_BY_EXT.get(
            _ext or _file_extension(file.filename), 'image/jpeg')
        compression = {
            'original_size': _info['original_size'],
            'compressed_size': _info['compressed_size'],
            'compressed': _info['compressed'],
        }

    quota_error = _require_quota(current_user, 'image')
    if quota_error:
        return quota_error
    result = get_ai_service().analyze_medical_document(
        file_data, doc_type, patient_info, mime_type=mime_type,
        history=_parse_history(request.form.get('history')))
    if isinstance(result, dict) and compression is not None:
        result['compression'] = compression
    if result.get('success'):
        _consume_quota(current_user, 'image')
    return jsonify(_ensure_error(
        result, 'تعذر تحليل المستند حالياً. حاول مرة أخرى بعد قليل.'))


# ────────────────────────────────────────────────────
# استخراج بيانات منظمة من مستند طبي (مسودة للحفظ في الملف)
# ────────────────────────────────────────────────────
@ai_bp.route('/extract-record', methods=['POST'])
@token_required
def extract_record(current_user):
    """
    استخراج بيانات منظمة من مستند طبي مرفوع كصورة، لمراجعة المريض
    وحفظها في ملفه بعد تأكيده. لا يحفظ شيئاً في قاعدة البيانات.
    doc_type: lab | radiology | prescription | general
    يرجع أيضاً name_match (true/false/null = مطابق/مختلف/لا اسم على المستند)
    و patient_name_on_document و account_name لفحص اسم المريض قبل الحفظ.
    """
    if 'file' not in request.files:
        return jsonify({'success': False, 'error': 'لم يتم رفع أي ملف'}), 400

    file = request.files['file']
    if _is_heic(file.filename):
        return jsonify({'success': False, 'error': _HEIC_ERROR}), 400
    if not file.filename or not _allowed(file.filename, ALLOWED_IMAGE_EXTENSIONS):
        return jsonify({'success': False, 'error': 'نوع الملف غير مدعوم. ارفع صورة JPG أو PNG أو WEBP.'}), 400

    file_data = file.read()
    if not file_data:
        return jsonify({'success': False, 'error': 'الملف المرفوع فارغ. اختر صورة أخرى وحاول مرة أخرى.'}), 400
    if len(file_data) > MAX_FILE_SIZE:
        return jsonify({'success': False, 'error': 'حجم الملف كبير جداً (الحد 20 MB)'}), 400

    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'success': False, 'error': 'ملف المريض غير موجود'}), 404

    doc_type = request.form.get('doc_type', 'general')
    if doc_type not in ('lab', 'radiology', 'prescription', 'general'):
        doc_type = 'general'

    from datetime import date
    age = __import__('src.services.age', fromlist=['calc_age']).calc_age(patient.date_of_birth) if patient.date_of_birth else None
    patient_info = {'age': age, 'gender': patient.gender}

    quota_error = _require_quota(current_user, 'image')
    if quota_error:
        return quota_error
    from src.services.image_compress import compress_image_bytes
    file_data, _ext, _cinfo = compress_image_bytes(file_data, kind='medical')
    mime_type = _IMAGE_MIME_BY_EXT.get(
        _ext or _file_extension(file.filename), 'image/jpeg')
    result = get_ai_service().extract_record_entries(
        file_data, doc_type, patient_info, mime_type=mime_type)
    if isinstance(result, dict):
        result['compression'] = {
            'original_size': _cinfo['original_size'],
            'compressed_size': _cinfo['compressed_size'],
            'compressed': _cinfo['compressed'],
        }
    if result.get('success'):
        _consume_quota(current_user, 'image')
        extraction = result.get('extraction') or {}
        doc_name = extraction.get('patient_name_on_document')
        account_name = f"{patient.first_name} {patient.last_name}".strip()
        result['patient_name_on_document'] = doc_name
        result['account_name'] = account_name
        result['name_match'] = _check_name_match(doc_name, account_name)
        # تخزين صورة المستند على Backblaze B2 لو مهيأ — ولو مش مهيأ
        # السلوك الحالي بالظبط (لا حقل إضافي). فشل التخزين لا يُفشل
        # الاستخراج الناجح؛ يرجع storage_error عربياً بدلاً من ذلك.
        # الربط الكامل بالحفظ يحتاج عمود attachment_storage_key في
        # جداول الملف الطبي (انظر storage_service.py) — لم يُغيَّر المخطط.
        storage = get_storage_service()
        if storage.is_configured:
            try:
                stored = storage.upload_file(
                    file_data,
                    filename=f"document.{_ext or _file_extension(file.filename) or 'jpg'}",
                    content_type=mime_type,
                    prefix='medical-documents',  # مفتاح عشوائي بلا معرف مريض بالمسار
                )
                if stored:
                    result['stored_file'] = {
                        'provider': 'b2',
                        'key': stored['key'],
                        'size': stored['size'],
                        'content_type': stored['content_type'],
                        'sha256': stored.get('sha256'),
                        # لا رابط مباشر هنا: رابط موقّع 5-10 دقائق
                        # يُصدر لاحقًا خادميًا بعد تحقق صلاحية فقط.
                    }
            except StorageError as exc:
                result['stored_file'] = None
                result['storage_error'] = str(exc)
    return jsonify(_ensure_error(
        result, 'تعذر استخراج بيانات المستند حالياً. حاول بصورة أوضح.'))


# ────────────────────────────────────────────────────
# فحص الأعراض المتطور مع أسئلة متابعة وصور
# ────────────────────────────────────────────────────
@ai_bp.route('/symptom-checker-v2', methods=['POST'])
@optional_token
def symptom_checker_v2(current_user):
    """
    فحص الأعراض المتطور: يدعم الصور + محادثة متعددة الأدوار + أسئلة متابعة.
    """
    # يمكن إرسال بيانات كـ multipart (مع صورة) أو JSON (بدون صورة)
    image_data = None
    image_mime = 'image/jpeg'
    if 'image' in request.files:
        img_file = request.files['image']
        if img_file and img_file.filename:
            if _is_heic(img_file.filename):
                return jsonify({'success': False, 'error': _HEIC_ERROR}), 400
            if not _allowed(img_file.filename, ALLOWED_IMAGE_EXTENSIONS):
                return jsonify({'success': False, 'error': 'نوع الصورة غير مدعوم. ارفع صورة بصيغة JPG أو PNG أو WEBP.'}), 400
            image_data = img_file.read()
            if not image_data:
                return jsonify({'success': False, 'error': 'الصورة المرفوعة فارغة. اختر صورة أخرى وحاول مرة أخرى.'}), 400
            if len(image_data) > MAX_FILE_SIZE:
                return jsonify({'success': False, 'error': 'حجم الصورة كبير جداً (الحد 20 MB). صغّر الصورة ثم حاول مرة أخرى.'}), 400
            from src.services.image_compress import compress_image_bytes
            image_data, _ext, _info = compress_image_bytes(
                image_data, kind='medical')
            image_mime = _IMAGE_MIME_BY_EXT.get(
                _ext or _file_extension(img_file.filename), 'image/jpeg')

    if request.content_type and 'multipart' in request.content_type:
        symptoms_raw = request.form.get('symptoms', '[]')
        history_raw = request.form.get('history', '[]')
        medical_history = request.form.get('medical_history', '')
        try:
            import json as _json
            symptoms = _json.loads(symptoms_raw) if symptoms_raw.startswith('[') else [symptoms_raw]
        except Exception:
            symptoms = [symptoms_raw] if symptoms_raw else []
        history = _parse_history(history_raw)
    else:
        data = request.get_json() or {}
        symptoms = data.get('symptoms', [])
        if isinstance(symptoms, str):
            symptoms = [s.strip() for s in symptoms.split('،') if s.strip()]
        history = _parse_history(data.get('history', []))
        medical_history = data.get('medical_history', '')

    if not symptoms:
        return jsonify({'success': False, 'error': 'الأعراض مطلوبة'}), 400

    # طوارئ/أزمة حتمية قبل الحصة — لا يحجبها نفاد الحد أبدًا.
    safety = _safety_precheck('، '.join(str(x) for x in symptoms))
    if safety:
        return jsonify(safety)

    patient_info = None
    if current_user and current_user.user_type == 'patient':
        patient = Patient.query.filter_by(user_id=current_user.id).first()
        if patient:
            from datetime import date
            age = __import__('src.services.age', fromlist=['calc_age']).calc_age(patient.date_of_birth) if patient.date_of_birth else None
            patient_info = {'age': age, 'gender': patient.gender, 'medical_history': medical_history}

    quota_error = _require_quota(current_user, 'symptom')
    if quota_error:
        return quota_error
    if image_data:
        quota_error = _require_quota(current_user, 'image')
        if quota_error:
            return quota_error
    result = get_ai_service().symptom_checker_with_followup(
        symptoms=symptoms,
        patient_info=patient_info,
        conversation_history=history,
        image_data=image_data,
        image_mime=image_mime,
    )
    if result.get('success'):
        _consume_quota(current_user, 'symptom')
        if image_data:
            _consume_quota(current_user, 'image')
    return jsonify(result)


# ────────────────────────────────────────────────────
# نصائح صحية عامة
# ────────────────────────────────────────────────────
@ai_bp.route('/health-tips', methods=['GET'])
@token_required
def health_tips(current_user):
    """نصائح صحية مخصصة"""
    patient = Patient.query.filter_by(user_id=current_user.id).first()

    context = {}
    if patient:
        from datetime import date
        age = __import__('src.services.age', fromlist=['calc_age']).calc_age(patient.date_of_birth) if patient.date_of_birth else None
        context = {'age': age, 'gender': patient.gender, 'blood_type': patient.blood_type}

    gender_txt = 'ذكر' if context.get('gender') == 'male' else 'أنثى'
    prompt = (
        f"قدم 5 نصائح صحية مخصصة لشخص عمره {context.get('age','غير محدد')} سنة "
        f"جنسه {gender_txt}. النصائح يجب أن تكون عملية وقابلة للتطبيق اليومي."
    )

    quota_error = _require_quota(current_user, 'chat')
    if quota_error:
        return quota_error
    result = get_ai_service().voice_assistant(prompt, context, task='health_tips')
    if not result.get('success'):
        return jsonify(_ensure_error(
            result, 'تعذر جلب النصائح الصحية حالياً. حاول مرة أخرى بعد قليل.'))
    _consume_quota(current_user, 'chat')
    return jsonify({
        'success': True,
        'tips': result.get('response', ''),
        'timestamp': datetime.now().isoformat()
    })




# ────────────────────────────────────────────────────
# المساعد الشخصي: ملخص صحي + متابعة (تنبيه قبل الموعد وتذكير دواء)
# بيانات المستخدم نفسه فقط، وبدون استهلاك حصة الذكاء الاصطناعي.
# ────────────────────────────────────────────────────

def _notify_once_today(user_id, title, message, reference_id):
    """إشعار داخل الحساب مرة واحدة في اليوم لنفس العنوان والمرجع."""
    today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    exists = Notification.query.filter(
        Notification.user_id == user_id,
        Notification.title == title,
        Notification.reference_id == reference_id,
        Notification.created_at >= today_start,
    ).first()
    if exists:
        return False
    db.session.add(Notification(
        user_id=user_id, title=title, message=message,
        type='health_followup', reference_id=reference_id,
        reference_type='personal_assistant',
    ))
    return True


@ai_bp.route('/personal-summary', methods=['GET'])
@token_required
def personal_summary(current_user):
    """ملخص المساعد الشخصي من بيانات المستخدم نفسه + تنبيهات المتابعة."""
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'success': False, 'error': 'ملف المريض غير موجود'}), 404

    now = datetime.utcnow()
    upcoming = (Appointment.query.filter_by(patient_id=patient.id)
                .filter(Appointment.appointment_date >= now,
                        Appointment.status.in_(['scheduled', 'confirmed']))
                .order_by(Appointment.appointment_date).limit(5).all())
    appointments = []
    created = 0
    for appt in upcoming:
        doctor = Doctor.query.get(appt.doctor_id)
        appointments.append({
            'id': appt.id,
            'doctor_name': f'د. {doctor.first_name} {doctor.last_name}' if doctor else None,
            'specialization': doctor.specialization if doctor else None,
            'appointment_date': appt.appointment_date.isoformat(),
            'status': appt.status,
        })
        if appt.appointment_date - now <= timedelta(hours=24):
            if _notify_once_today(
                current_user.id, 'تذكير: موعدك الطبي قريب',
                f"موعدك مع {appointments[-1]['doctor_name'] or 'الطبيب'} "
                f"في {appt.appointment_date.strftime('%Y-%m-%d %H:%M')}.",
                appt.id,
            ):
                created += 1

    meds = Medication.query.filter_by(patient_id=patient.id, is_active=True).all()
    medications = [{'id': m.id, 'name': m.name, 'dosage': m.dosage,
                    'frequency': m.frequency} for m in meds[:10]]
    if medications:
        if _notify_once_today(
            current_user.id, 'تذكير بأدويتك اليوم',
            'أدويتك الحالية: ' + '، '.join(
                f"{m['name']} ({m['frequency']})" for m in medications[:5]),
            patient.id,
        ):
            created += 1
    if created:
        db.session.commit()

    chronic = [d.name for d in Disease.query.filter_by(patient_id=patient.id)
               .filter(Disease.status.in_(['active', 'chronic'])).all()][:10]
    allergies = [a.allergen for a in Allergy.query.filter_by(patient_id=patient.id).all()][:10]
    labs = (LabTest.query.filter_by(patient_id=patient.id)
            .order_by(LabTest.test_date.desc()).limit(5).all())

    return jsonify({
        'success': True,
        'summary': {
            'blood_type': patient.blood_type,
            'chronic_diseases': chronic,
            'allergies': allergies,
            'medications': medications,
            'upcoming_appointments': appointments,
            'latest_lab_tests': [
                {'test_name': t.test_name,
                 'test_date': t.test_date.isoformat() if t.test_date else None,
                 'status': t.status}
                for t in labs
            ],
        },
        'followup_notifications_created': created,
    }), 200


# ────────────────────────────────────────────────────
# دفعة 2: سجل محادثات اختياري + مساعد الطبيب + دواء + مصادر
# ────────────────────────────────────────────────────
def _clean_conversation_messages(raw):
    """رسائل محادثة صالحة للحفظ أو None عند أي خلل."""
    if not isinstance(raw, list) or not (1 <= len(raw) <= 100):
        return None
    clean = []
    for item in raw:
        if not isinstance(item, dict):
            return None
        role = item.get('role')
        content = item.get('content')
        if role not in ('user', 'assistant'):
            return None
        if not isinstance(content, str) or not content.strip():
            return None
        clean.append({
            'role': role, 'content': content.strip()[:8000],
            'source': 'voice' if item.get('source') == 'voice' else 'text',
        })
    return clean


@ai_bp.route('/conversations', methods=['POST'])
@token_required
def create_conversation(current_user):
    """حفظ محادثة حالية باختيار صريح — مسجل فقط.

    kind=mental يشترط save_consent=true (موافقة صريحة، مرحلة 3).
    """
    data = request.get_json(silent=True) or {}
    kind = data.get('kind') or 'chat'
    if kind not in ('chat', 'mental'):
        return jsonify({'success': False,
                        'error': 'نوع محادثة غير معروف'}), 400
    if kind == 'mental' and data.get('save_consent') is not True:
        return jsonify({
            'success': False,
            'error': ('حفظ محادثة الدعم النفسي يحتاج موافقتك الصريحة '
                      'أولاً — بدونها لا تُحفظ المحادثة.'),
        }), 400
    messages = _clean_conversation_messages(data.get('messages'))
    if messages is None:
        return jsonify({'success': False,
                        'error': 'لا توجد رسائل صالحة للحفظ'}), 400
    ensure_ai_batch2_tables()
    title = str(data.get('title') or '').strip()[:120]
    if not title:
        first_user = next((m['content'] for m in messages
                           if m['role'] == 'user'), 'محادثة محفوظة')
        title = first_user[:120]
    conversation = AIConversation(
        user_id=current_user.id, kind=kind, title=title,
        consent_at=datetime.utcnow())
    db.session.add(conversation)
    db.session.flush()
    for message in messages:
        db.session.add(AIMessage(conversation_id=conversation.id, **message))
    db.session.commit()
    return jsonify({'success': True,
                    'conversation': conversation.to_dict(len(messages))}), 201


@ai_bp.route('/conversations', methods=['GET'])
@token_required
def list_conversations(current_user):
    """محادثات المستخدم المحفوظة وحده — عزل كامل بين الحسابات.

    ?kind=chat|mental لتصفية نوع واحد (سجل كل مساعد على حدة).
    """
    ensure_ai_batch2_tables()
    query = (
        db.session.query(AIConversation, db.func.count(AIMessage.id))
        .outerjoin(AIMessage, AIMessage.conversation_id == AIConversation.id)
        .filter(AIConversation.user_id == current_user.id))
    kind = request.args.get('kind')
    if kind in ('chat', 'mental'):
        query = query.filter(AIConversation.kind == kind)
    rows = (query
        .group_by(AIConversation.id)
        .order_by(AIConversation.updated_at.desc())
        .limit(100)
        .all()
    )
    return jsonify({'success': True, 'conversations': [
        conversation.to_dict(int(count)) for conversation, count in rows]})


def _own_conversation(current_user, conversation_id):
    ensure_ai_batch2_tables()
    return AIConversation.query.filter_by(
        id=conversation_id, user_id=current_user.id).first()


@ai_bp.route('/conversations/<int:conversation_id>', methods=['GET'])
@token_required
def get_conversation(current_user, conversation_id):
    conversation = _own_conversation(current_user, conversation_id)
    if not conversation:
        return jsonify({'success': False, 'error': 'المحادثة غير موجودة'}), 404
    messages = (AIMessage.query.filter_by(conversation_id=conversation.id)
                .order_by(AIMessage.id).all())
    return jsonify({
        'success': True,
        'conversation': conversation.to_dict(len(messages)),
        'messages': [message.to_dict() for message in messages],
    })


@ai_bp.route('/conversations/<int:conversation_id>/messages', methods=['POST'])
@token_required
def append_conversation_messages(current_user, conversation_id):
    """إلحاق رسائل بمحادثة محفوظة يملكها المستخدم (مثلاً بعد صوت)."""
    conversation = _own_conversation(current_user, conversation_id)
    if not conversation:
        return jsonify({'success': False, 'error': 'المحادثة غير موجودة'}), 404
    data = request.get_json(silent=True) or {}
    messages = _clean_conversation_messages(data.get('messages'))
    if messages is None:
        return jsonify({'success': False,
                        'error': 'لا توجد رسائل صالحة للحفظ'}), 400
    for message in messages:
        db.session.add(AIMessage(conversation_id=conversation.id, **message))
    conversation.updated_at = datetime.utcnow()
    db.session.commit()
    count = AIMessage.query.filter_by(
        conversation_id=conversation.id).count()
    return jsonify({'success': True,
                    'conversation': conversation.to_dict(count)})


@ai_bp.route('/conversations/<int:conversation_id>', methods=['DELETE'])
@token_required
def delete_conversation(current_user, conversation_id):
    conversation = _own_conversation(current_user, conversation_id)
    if not conversation:
        return jsonify({'success': False, 'error': 'المحادثة غير موجودة'}), 404
    AIMessage.query.filter_by(conversation_id=conversation.id).delete()
    db.session.delete(conversation)
    db.session.commit()
    return jsonify({'success': True, 'deleted': conversation_id})


@ai_bp.route('/conversations/privacy', methods=['GET'])
@token_required
def conversations_privacy(current_user):
    """ملخص «الخصوصية وإدارة البيانات» — أعداد حقيقية من حسابه وحده."""
    ensure_ai_batch2_tables()
    counts = {}
    for kind in ('chat', 'mental'):
        counts[kind] = AIConversation.query.filter_by(
            user_id=current_user.id, kind=kind).count()
    own_ids = [row.id for row in AIConversation.query.filter_by(
        user_id=current_user.id).all()]
    voice_messages = 0
    text_messages = 0
    if own_ids:
        voice_messages = AIMessage.query.filter(
            AIMessage.conversation_id.in_(own_ids),
            AIMessage.source == 'voice').count()
        text_messages = AIMessage.query.filter(
            AIMessage.conversation_id.in_(own_ids),
            AIMessage.source != 'voice').count()
    return jsonify({
        'success': True,
        'conversations': counts,
        'messages': {'text': text_messages, 'voice': voice_messages},
        'stored': ('نص الرسائل والردود فقط في المحادثات التي فعّلت '
                   'حفظها بنفسك، مرتبطة بحسابك وحدك.'),
        'not_stored': ('لا يُحفظ أي تسجيل صوتي خام، ولا تُحفظ محادثة '
                       'لم تفعّل حفظها، ولا تُضاف المحادثات لملفك '
                       'الطبي، ولا تُشارك أو تُستخدم لتدريب نماذج '
                       'بلا موافقتك الصريحة.'),
        'voice_processing': ('المحادثة الصوتية تستخدم خدمة التعرف على '
                             'الكلام في متصفحك؛ قد يعالج المتصفح الصوت '
                             'عبر الإنترنت، وصحتي لا تخزّن الصوت الخام.'),
        # صدق النسخ الاحتياطية: لا أول نسخة مثبتة حالياً (2026-12-25).
        'backup_notice': ('الحذف هنا يحذف السجلات فعلياً من قاعدة '
                          'بيانات صحتي الحية. لا توجد حالياً نسخة '
                          'احتياطية مثبتة تحتفظ بنسخة أخرى؛ إن فُعّلت '
                          'النسخ الاحتياطية لاحقاً ستُحدَّث هذه الرسالة '
                          'بمدة الاحتفاظ قبل ادعاء حذف شامل.'),
    })


@ai_bp.route('/conversations', methods=['DELETE'])
@token_required
def delete_conversations_bulk(current_user):
    """حذف فعلي: scope=all|chat|mental|voice — حسابه وحده خادمياً.

    voice يحذف رسائل مصدرها صوت (نصاً مفرّغاً) والمحادثات التي
    تفرغ بعدها. يرجع أعداد ما حُذف فعلاً.
    """
    data = request.get_json(silent=True) or {}
    scope = data.get('scope') or 'all'
    if scope not in ('all', 'chat', 'mental', 'voice'):
        return jsonify({'success': False, 'error': 'نطاق حذف غير معروف'}), 400
    ensure_ai_batch2_tables()
    query = AIConversation.query.filter_by(user_id=current_user.id)
    if scope in ('chat', 'mental'):
        query = query.filter_by(kind=scope)
    conversations = query.all()
    ids = [row.id for row in conversations]
    deleted_messages = 0
    deleted_conversations = 0
    if scope == 'voice':
        if ids:
            deleted_messages = AIMessage.query.filter(
                AIMessage.conversation_id.in_(ids),
                AIMessage.source == 'voice').delete(
                synchronize_session=False)
            db.session.commit()
            for conversation in conversations:
                remaining = AIMessage.query.filter_by(
                    conversation_id=conversation.id).count()
                if remaining == 0:
                    db.session.delete(conversation)
                    deleted_conversations += 1
            db.session.commit()
    else:
        if ids:
            deleted_messages = AIMessage.query.filter(
                AIMessage.conversation_id.in_(ids)).delete(
                synchronize_session=False)
            deleted_conversations = AIConversation.query.filter(
                AIConversation.id.in_(ids)).delete(
                synchronize_session=False)
            db.session.commit()
    return jsonify({
        'success': True, 'scope': scope,
        'deleted_conversations': int(deleted_conversations),
        'deleted_messages': int(deleted_messages),
    })


# ── مساعد الطبيب ─────────────────────────────────────
def _doctor_patient_or_error(current_user, patient_id):
    """نفس تحقق DoctorPatients القائم + موعد غير ملغي.

    يرجع (doctor, patient, None) أو (None, None, error_response).
    """
    role = getattr(g, 'current_role', None) or current_user.user_type
    if role != 'doctor':
        return None, None, (jsonify(
            {'success': False, 'error': 'غير مصرح — فقط الأطباء'}), 403)
    doctor = Doctor.query.filter_by(user_id=current_user.id).first()
    if not doctor:
        return None, None, (jsonify(
            {'success': False, 'error': 'لم يتم العثور على ملف الطبيب'}), 404)
    patient = (
        Patient.query
        .join(Appointment, Appointment.patient_id == Patient.id)
        .filter(
            Patient.id == patient_id,
            Appointment.doctor_id == doctor.id,
            or_(Appointment.status.is_(None),
                Appointment.status != 'cancelled'),
        )
        .first()
    )
    if not patient:
        return None, None, (jsonify(
            {'success': False,
             'error': 'لا يملك الطبيب صلاحية هذا الملف'}), 403)
    return doctor, patient, None


def _deidentified_record_context(patient):
    """سياق ملف للنموذج بلا أي بيانات تعريفية.

    لا اسم/هاتف/رقم قومي/بريد/عنوان — عمر ونوع وفصيلة دم ومحتوى
    سريري مختصر فقط (build_record_context لا يضم مرفقات).
    """
    from datetime import date as _date

    summary = _load_record_summary(patient)
    summary['patient'] = {'blood_type': patient.blood_type}
    context = get_ai_service().build_record_context(summary)
    header = []
    if patient.date_of_birth:
        age = __import__('src.services.age', fromlist=['calc_age']).calc_age(patient.date_of_birth)
        header.append(f'العمر: {age} سنة')
    if patient.gender:
        header.append(f'النوع: {patient.gender}')
    recent = (MedicalRecord.query.filter_by(patient_id=patient.id)
              .order_by(MedicalRecord.visit_date.desc()).limit(5).all())
    diagnoses = [
        f"  • {record.visit_date.date().isoformat() if record.visit_date else 'بدون تاريخ'}"
        f" — {record.diagnosis}"
        for record in recent if record.diagnosis
    ]
    parts = []
    if header:
        parts.append('بيانات أساسية: ' + '، '.join(header))
    parts.append(context)
    if diagnoses:
        parts.append('تشخيصات زيارات سابقة:\n' + '\n'.join(diagnoses))
    return '\n'.join(part for part in parts if part)


@ai_bp.route('/doctor/patients/<int:patient_id>/assistant', methods=['POST'])
@token_required
def doctor_assistant(current_user, patient_id):
    """ملخص ملف + تفريقي منظم لطبيب المريض — القرار النهائي للطبيب.

    يُنشئ سجل مراجعة pending؛ قبول/تعديل/رفض الطبيب يُحفظ عليه.
    الحصة من دلو chat وتُستهلك عند النجاح فقط (وتبقى مخفية).
    """
    doctor, patient, error = _doctor_patient_or_error(current_user, patient_id)
    if error:
        return error
    data = request.get_json(silent=True) or {}
    symptoms = str(data.get('symptoms') or '').strip()[:2000]
    quota_error = _require_quota(current_user, 'chat')
    if quota_error:
        return quota_error
    result = get_ai_service().doctor_assistant(
        _deidentified_record_context(patient), symptoms)
    if not result.get('success'):
        _ensure_error(result, 'تعذر توليد الملخص حالياً — حاول مرة أخرى.')
        return jsonify(result), 502 if result.get('code') else 200
    _consume_quota(current_user, 'chat')
    review_record_id = None
    try:
        ensure_ai_batch2_tables()
        record = AIReviewRecord(
            doctor_id=doctor.id,
            patient_id=patient.id,
            decision='pending',
            symptoms=symptoms or None,
            ai_summary=result['summary'],
            ai_output_json=json.dumps({
                'differential': result['differential'],
                'red_flags': result['red_flags'],
                'missing_info': result['missing_info'],
            }, ensure_ascii=False),
        )
        db.session.add(record)
        db.session.commit()
        review_record_id = record.id
    except Exception:
        db.session.rollback()
        result['review_warning'] = (
            'تعذر إنشاء سجل المراجعة — لن يمكن حفظ قرارك على هذه '
            'المخرجات، أعد التوليد.')
    result['review_record_id'] = review_record_id
    result['decision'] = 'pending'
    return jsonify(result)


@ai_bp.route('/doctor/review-records/<int:record_id>', methods=['PATCH'])
@token_required
def decide_review_record(current_user, record_id):
    """قبول/تعديل/رفض الطبيب لمخرجات مساعده — سجله هو وحده."""
    role = getattr(g, 'current_role', None) or current_user.user_type
    if role != 'doctor':
        return jsonify({'success': False,
                        'error': 'غير مصرح — فقط الأطباء'}), 403
    doctor = Doctor.query.filter_by(user_id=current_user.id).first()
    if not doctor:
        return jsonify({'success': False,
                        'error': 'لم يتم العثور على ملف الطبيب'}), 404
    ensure_ai_batch2_tables()
    record = AIReviewRecord.query.filter_by(
        id=record_id, doctor_id=doctor.id).first()
    if not record:
        return jsonify({'success': False,
                        'error': 'سجل المراجعة غير موجود'}), 404
    data = request.get_json(silent=True) or {}
    decision = data.get('decision')
    if decision not in ('accepted', 'edited', 'rejected'):
        return jsonify({'success': False,
                        'error': 'قرار غير صالح — قبول أو تعديل أو رفض'}), 400
    if record.decision != 'pending':
        return jsonify({'success': False,
                        'error': 'سُجل قرارك على هذه المخرجات من قبل'}), 409
    edited_text = str(data.get('edited_text') or '').strip()[:6000]
    if decision == 'edited' and not edited_text:
        return jsonify({'success': False,
                        'error': 'اكتب النص المعدل قبل حفظ التعديل'}), 400
    record.decision = decision
    record.edited_text = edited_text if decision == 'edited' else None
    record.decided_at = datetime.utcnow()
    db.session.commit()
    return jsonify({'success': True, 'review_record': record.to_dict(True)})


@ai_bp.route('/doctor/patients/<int:patient_id>/review-records',
             methods=['GET'])
@token_required
def list_review_records(current_user, patient_id):
    """سجلات مراجعة الطبيب نفسه لهذا المريض فقط."""
    doctor, patient, error = _doctor_patient_or_error(current_user, patient_id)
    if error:
        return error
    ensure_ai_batch2_tables()
    records = (AIReviewRecord.query
               .filter_by(doctor_id=doctor.id, patient_id=patient.id)
               .order_by(AIReviewRecord.created_at.desc()).limit(50).all())
    return jsonify({'success': True, 'review_records': [
        record.to_dict(True) for record in records]})


# ── معلومات دواء openFDA + مصادر المعرفة ─────────────
@ai_bp.route('/drug-info', methods=['GET'])
@optional_token
def drug_info(current_user):
    """تحذيرات/موانع دواء من نشرة FDA بالاسم الإنجليزي — بلا جرعات."""
    name = (request.args.get('name') or '').strip()
    if not valid_drug_name(name):
        # اسم عربي/تجاري مصري: نصل لمادته الفعالة من أدوية مصر أولًا
        try:
            egypt = search_egypt_drugs(name)
            scientific = (egypt['matches'][0]['scientific']
                          if egypt.get('matches') else '')
            candidate = scientific.split('+')[0].strip()
        except Exception:
            candidate = ''
        if valid_drug_name(candidate):
            name = candidate
        else:
            return jsonify({'success': True, 'found': False, 'query': name,
                            'message': ('لقينا بحثك في أدوية مصر فوق إن وُجد، '
                                        'لكن نشرة FDA محتاجة الاسم العلمي '
                                        'بالإنجليزية — جرّب كتابته أو اسأل الصيدلي.'),
                            'source': {'name': 'FDA DailyMed/openFDA',
                                       'url': 'https://dailymed.nlm.nih.gov/dailymed/'}})
    try:
        result = lookup_drug_info(name)
        if result.get('found') and not result.get('egyptian_explanation'):
            try:
                result['egyptian_explanation'] = get_ai_service(
                ).explain_drug_egyptian(name, result.get('sections'))
            except Exception:
                result['egyptian_explanation'] = None
    except DrugInfoError:
        return jsonify({
            'success': False,
            'error': ('تعذر الوصول إلى مصدر FDA DailyMed/openFDA حالياً '
                      '— حاول مرة أخرى بعد قليل.'),
        }), 502
    return jsonify({'success': True, **result})


@ai_bp.route('/egypt-drugs', methods=['GET'])
@optional_token
def egypt_drugs(current_user):
    """بحث أدوية مصر بالاسم التجاري عربي/إنجليزي أو المادة الفعالة."""
    name = (request.args.get('name') or '').strip()
    if len(name) < 2:
        return jsonify({'success': False,
                        'error': 'اكتب اسم الدواء أو المادة الفعالة (حرفين على الأقل).'}), 400
    try:
        result = search_egypt_drugs(name)
    except Exception:
        return jsonify({'success': False,
                        'error': 'تعذر الوصول لقاعدة أدوية مصر حاليًا — حاول مرة أخرى بعد قليل.'}), 502
    return jsonify({'success': True, **result})


@ai_bp.route('/knowledge-sources', methods=['GET'])
@optional_token
def knowledge_sources(current_user):
    """روابط مصادر موثقة وتراخيصها — بلا محتوى منسوخ وبلا ادعاء RAG."""
    try:
        sources = [source.to_dict() for source in seed_knowledge_sources()]
        stored = True
    except Exception:
        db.session.rollback()
        from src.services.ai_knowledge import KNOWLEDGE_SOURCE_SEED
        sources = [{
            'name': item['name'], 'url': item['url'],
            'license': item['license'], 'description': item['description'],
            'reviewed_at': item['reviewed_at'].isoformat(),
        } for item in KNOWLEDGE_SOURCE_SEED]
        stored = False
    return jsonify({
        'success': True,
        'sources': sources,
        'stored_in_database': stored,
        'rag': RAG_STATUS,
    })
