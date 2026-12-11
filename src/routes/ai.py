"""
مسارات API لخدمات الذكاء الاصطناعي
"""

from flask import Blueprint, request, jsonify, current_app
from werkzeug.utils import secure_filename
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo
import json
import re

from src.routes.auth import token_required, optional_token
from src.models.patient import Patient, Allergy
from src.models.medication import Medication, MedicationLog
from src.models.medical_record import (
    Disease, Surgery, Vaccination, LabTest, Radiology, MedicalHistory)
from src.models.user import db
from sqlalchemy import text
from src.models.ai_usage import AIDailyUsage
from src.models.appointment import Appointment
from src.models.doctor import Doctor
from src.models.notification import Notification
from src.services.ai_service import AIService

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
    forwarded = request.headers.get('X-Forwarded-For', '')
    ip = forwarded.split(',')[0].strip() or request.remote_addr or 'unknown'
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
        used = getattr(row, f'{bucket}_count')
        out[bucket] = {'used': used, 'limit': limit, 'remaining': max(0, limit - used)}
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
            'error': (
                f"وصلت إلى حدك اليومي المجاني من {AI_BUCKET_LABELS[bucket]} "
                f"({AI_DAILY_LIMITS[bucket]} يومياً). ستتجدد حصتك في الساعة 12:00 منتصف الليل بتوقيت القاهرة، "
                f"وباقي خدمات التطبيق (الدليل، الحجوزات، الأدوية) تعمل بدون حدود."
            ),
            'bucket': bucket,
            'limit': AI_DAILY_LIMITS[bucket],
            'used': getattr(row, f'{bucket}_count'),
            'resets_at': _cairo_next_midnight_iso(),
        }), 429
    return None


def _consume_quota(current_user, bucket):
    row = _get_or_create_usage(current_user)
    setattr(row, f'{bucket}_count', getattr(row, f'{bucket}_count') + 1)
    db.session.commit()

ALLOWED_IMAGE_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'bmp', 'tiff', 'webp'}
ALLOWED_AUDIO_EXTENSIONS = {'webm', 'mp3', 'wav', 'ogg', 'm4a', 'flac'}
MAX_FILE_SIZE = 20 * 1024 * 1024  # 20 MB


def _allowed(filename, allowed_set):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in allowed_set


@ai_bp.before_request
def require_clinical_ai_review():
    """Do not expose unvalidated clinical AI workflows by default."""
    if request.path == '/api/ai/usage':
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


# ────────────────────────────────────────────────────
# المساعد الذكي (نصي)
# ────────────────────────────────────────────────────
def _build_chat_context(current_user):
    """Build patient context dict for AI calls. Safe to call with current_user=None."""
    if current_user is None:
        return {'user_id': None, 'user_type': 'guest'}
    context = {'user_id': current_user.id, 'user_type': current_user.user_type}
    if current_user.user_type == 'patient':
        patient = Patient.query.filter_by(user_id=current_user.id).first()
        if patient:
            from datetime import date
            age = (date.today() - patient.date_of_birth).days // 365 if patient.date_of_birth else None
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


def _load_record_summary(patient):
    """Load the logged-in patient's OWN record — the same queries as
    medical_record.get_full_summary, with the models imported directly."""
    history = MedicalHistory.query.filter_by(patient_id=patient.id).first()
    return {
        'patient': patient.to_dict(),
        'diseases': [d.to_dict() for d in Disease.query.filter_by(patient_id=patient.id).order_by(Disease.diagnosis_date.desc()).all()],
        'surgeries': [s.to_dict() for s in Surgery.query.filter_by(patient_id=patient.id).order_by(Surgery.surgery_date.desc()).all()],
        'allergies': [a.to_dict() for a in Allergy.query.filter_by(patient_id=patient.id).all()],
        'medications': [m.to_dict() for m in Medication.query.filter_by(patient_id=patient.id).order_by(Medication.start_date.desc()).all()],
        'vaccinations': [v.to_dict() for v in Vaccination.query.filter_by(patient_id=patient.id).order_by(Vaccination.date_given.desc()).all()],
        'lab_tests': [t.to_dict() for t in LabTest.query.filter_by(patient_id=patient.id).order_by(LabTest.test_date.desc()).all()],
        'radiology': [r.to_dict() for r in Radiology.query.filter_by(patient_id=patient.id).order_by(Radiology.scan_date.desc()).all()],
        'medical_history': history.to_dict() if history else None,
    }


def _grounded_chat_response(current_user, message, history):
    """Chat grounded in the caller's OWN medical record when one exists.

    Returns the service result dict with an added 'record_grounded' flag
    (True only when a patient row was found and its summary loaded).
    Guests and users without a patient row get the plain assistant.
    """
    record_context = None
    record_grounded = False
    if current_user is not None and current_user.user_type == 'patient':
        patient = Patient.query.filter_by(user_id=current_user.id).first()
        if patient:
            record_context = get_ai_service().build_record_context(
                _load_record_summary(patient))
            upcoming = (Appointment.query.filter_by(patient_id=patient.id)
                        .filter(Appointment.appointment_date >= datetime.utcnow(),
                                Appointment.status.in_(['scheduled', 'confirmed']))
                        .order_by(Appointment.appointment_date).limit(5).all())
            if upcoming:
                lines = ['المواعيد القادمة:']
                for appt in upcoming:
                    doctor = Doctor.query.get(appt.doctor_id)
                    name = f'د. {doctor.first_name} {doctor.last_name}' if doctor else 'طبيب'
                    lines.append(f"  • {name} — {appt.appointment_date.strftime('%Y-%m-%d %H:%M')} ({appt.status})")
                record_context = (record_context or '') + '\n' + '\n'.join(lines)
            record_grounded = True
    result = get_ai_service().voice_assistant(
        message,
        _build_chat_context(current_user),
        history=history,
        record_context=record_context,
    )
    if isinstance(result, dict):
        result['record_grounded'] = record_grounded
    return result


@ai_bp.route('/chat', methods=['POST'])
@token_required
def ai_chat(current_user):
    """المساعد الطبي الذكي - نصي مع دعم سياق المحادثة"""
    data = request.get_json()
    if not data or 'message' not in data:
        return jsonify({'success': False, 'error': 'الرسالة مطلوبة'}), 400

    # history: [{'role': 'user'|'assistant', 'content': '...'}] — اختياري
    history = data.get('history', [])
    if not isinstance(history, list):
        history = []

    quota_error = _require_quota(current_user, 'chat')
    if quota_error:
        return quota_error
    result = _grounded_chat_response(current_user, data['message'], history)
    if result.get('success'):
        _consume_quota(current_user, 'chat')
    return jsonify(result)


# backward-compat alias — works with or without login
@ai_bp.route('/voice-assistant', methods=['POST'])
@optional_token
def voice_assistant(current_user):
    data = request.get_json()
    if not data or 'message' not in data:
        return jsonify({'success': False, 'error': 'الرسالة مطلوبة'}), 400
    history = data.get('history', [])
    if not isinstance(history, list):
        history = []
    quota_error = _require_quota(current_user, 'chat')
    if quota_error:
        return quota_error
    result = _grounded_chat_response(current_user, data['message'], history)
    if result.get('success'):
        _consume_quota(current_user, 'chat')
    return jsonify(result)


# ────────────────────────────────────────────────────
# الطبيب النفسي الذكي (دعم نفسي أولي)
# ────────────────────────────────────────────────────
# كلمات الأزمة — فحص حتمي على الخادم قبل أي استدعاء للذكاء الاصطناعي
# وقبل الحصة: رد الأزمة لا يُحجب أبداً بسبب نفاد الحصة ولا يستهلك منها.
# كل العبارات هنا بصيغة موحّدة (أ/إ/آ → ا، ة → ه، ى → ي، بلا تشكيل).
_CRISIS_PHRASES = (
    'انتحار', 'اقتل نفسي', 'اريد ان اموت', 'انهي حياتي',
    'لا اريد العيش', 'لا اريد ان اعيش', 'اؤذي نفسي', 'ايذاء النفس',
    'ايذاء نفسي', 'الموت افضل', 'لا قيمه لحياتي', 'انتهي من حياتي',
    'افكر في الانتحار', 'اريد الانتحار',
)


def _contains_crisis(text):
    """كشف حتمي لكلمات الخطر في رسالة المستخدم (بعد توحيد الحروف العربية)."""
    if not text:
        return False
    normalized = _normalize_arabic_name(text)
    return any(phrase in normalized for phrase in _CRISIS_PHRASES)


_CRISIS_RESPONSE = (
    "أنا معك، وما تشعر به مهم ويستحق أن يُسمَع. لو كنت تفكر في إيذاء نفسك الآن، "
    "اتصل فوراً بالإسعاف على 123 أو بالشرطة على 122، أو تواصل حالاً مع شخص تثق به "
    "ولا تبقَ وحدك. يمكنك أيضاً حجز موعد مع طبيب نفسي حقيقي — حضورياً أو عن بُعد — "
    "من صفحة الصحة النفسية. أنت لست وحدك، والمساعدة متاحة."
)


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
    history = data.get('history', [])
    if not isinstance(history, list):
        history = []

    if _contains_crisis(message):
        return jsonify({
            'success': True,
            'response': _CRISIS_RESPONSE,
            'crisis_detected': True,
            'referral_suggested': True,
            'urgency_level': 'عاجل',
        })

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
    return jsonify(result)


# ────────────────────────────────────────────────────
# تحليل الصور الطبية
# ────────────────────────────────────────────────────
@ai_bp.route('/analyze-image', methods=['POST'])
@token_required
def analyze_medical_image(current_user):
    """تحليل الصور الطبية"""
    if 'image' not in request.files:
        return jsonify({'success': False, 'error': 'لم يتم رفع أي صورة'}), 400

    file = request.files['image']
    if not file.filename or not _allowed(file.filename, ALLOWED_IMAGE_EXTENSIONS):
        return jsonify({'success': False, 'error': 'نوع الملف غير مدعوم'}), 400

    file_data = file.read()
    if len(file_data) > MAX_FILE_SIZE:
        return jsonify({'success': False, 'error': 'حجم الملف كبير جداً (الحد 20 MB)'}), 400

    image_type = request.form.get('image_type', 'general')
    patient_info = None

    if current_user.user_type == 'patient':
        patient = Patient.query.filter_by(user_id=current_user.id).first()
        if patient:
            from datetime import date
            age = (date.today() - patient.date_of_birth).days // 365 if patient.date_of_birth else None
            patient_info = {
                'age': age,
                'gender': patient.gender,
                'symptoms': request.form.get('symptoms', '')
            }

    quota_error = _require_quota(current_user, 'image')
    if quota_error:
        return quota_error
    result = get_ai_service().analyze_medical_image(file_data, image_type, patient_info)
    if result.get('success'):
        _consume_quota(current_user, 'image')
    return jsonify(result)


# ────────────────────────────────────────────────────
# تحليل الصوت
# ────────────────────────────────────────────────────
@ai_bp.route('/analyze-voice', methods=['POST'])
@token_required
def analyze_voice(current_user):
    """تحليل الصوت وتحويله إلى نص ثم معالجته طبياً"""
    if 'audio' not in request.files:
        return jsonify({'success': False, 'error': 'لم يتم رفع أي ملف صوتي'}), 400

    file = request.files['audio']
    if not file.filename or not _allowed(file.filename, ALLOWED_AUDIO_EXTENSIONS):
        return jsonify({'success': False, 'error': 'صيغة الصوت غير مدعومة'}), 400

    audio_data = file.read()
    if len(audio_data) > MAX_FILE_SIZE:
        return jsonify({'success': False, 'error': 'حجم الملف كبير جداً'}), 400

    context = {}
    if current_user.user_type == 'patient':
        patient = Patient.query.filter_by(user_id=current_user.id).first()
        if patient:
            from datetime import date
            age = (date.today() - patient.date_of_birth).days // 365 if patient.date_of_birth else None
            context = {'age': age, 'gender': patient.gender}

    quota_error = _require_quota(current_user, 'chat')
    if quota_error:
        return quota_error
    result = get_ai_service().analyze_voice(audio_data, context)
    if result.get('success'):
        _consume_quota(current_user, 'chat')
    return jsonify(result)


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

    patient_info = None
    if current_user and current_user.user_type == 'patient':
        patient = Patient.query.filter_by(user_id=current_user.id).first()
        if patient:
            from datetime import date
            age = (date.today() - patient.date_of_birth).days // 365 if patient.date_of_birth else None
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
    """فحص تفاعلات الأدوية — متاح للضيوف أيضاً"""
    data = request.get_json()
    if not data or 'medications' not in data:
        return jsonify({'success': False, 'error': 'قائمة الأدوية مطلوبة'}), 400

    quota_error = _require_quota(current_user, 'symptom')
    if quota_error:
        return quota_error
    result = get_ai_service().check_drug_interactions(data['medications'])
    if result.get('success'):
        _consume_quota(current_user, 'symptom')
    return jsonify(result)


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
    age = (date.today() - patient.date_of_birth).days // 365 if patient.date_of_birth else None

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
    تحليل مستند طبي مرفوع كصورة: تقرير مخبري، أشعة، وصفة، تقرير عام.
    يشرح المحتوى بلغة مبسطة ويبرز القيم غير الطبيعية.
    doc_type: lab | radiology | prescription | general
    """
    if 'file' not in request.files:
        return jsonify({'success': False, 'error': 'لم يتم رفع أي ملف'}), 400

    file = request.files['file']
    if not file.filename or not _allowed(file.filename, ALLOWED_IMAGE_EXTENSIONS):
        return jsonify({'success': False, 'error': 'نوع الملف غير مدعوم (PNG, JPG, JPEG, WEBP)'}), 400

    file_data = file.read()
    if len(file_data) > MAX_FILE_SIZE:
        return jsonify({'success': False, 'error': 'حجم الملف كبير جداً (الحد 20 MB)'}), 400

    doc_type = request.form.get('doc_type', 'general')
    patient_info = None
    if current_user and current_user.user_type == 'patient':
        patient = Patient.query.filter_by(user_id=current_user.id).first()
        if patient:
            from datetime import date
            age = (date.today() - patient.date_of_birth).days // 365 if patient.date_of_birth else None
            patient_info = {'age': age, 'gender': patient.gender}

    quota_error = _require_quota(current_user, 'image')
    if quota_error:
        return quota_error
    result = get_ai_service().analyze_medical_document(file_data, doc_type, patient_info)
    if result.get('success'):
        _consume_quota(current_user, 'image')
    return jsonify(result)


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
    if not file.filename or not _allowed(file.filename, ALLOWED_IMAGE_EXTENSIONS):
        return jsonify({'success': False, 'error': 'نوع الملف غير مدعوم (PNG, JPG, JPEG, WEBP)'}), 400

    file_data = file.read()
    if len(file_data) > MAX_FILE_SIZE:
        return jsonify({'success': False, 'error': 'حجم الملف كبير جداً (الحد 20 MB)'}), 400

    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return jsonify({'success': False, 'error': 'ملف المريض غير موجود'}), 404

    doc_type = request.form.get('doc_type', 'general')
    if doc_type not in ('lab', 'radiology', 'prescription', 'general'):
        doc_type = 'general'

    from datetime import date
    age = (date.today() - patient.date_of_birth).days // 365 if patient.date_of_birth else None
    patient_info = {'age': age, 'gender': patient.gender}

    quota_error = _require_quota(current_user, 'image')
    if quota_error:
        return quota_error
    result = get_ai_service().extract_record_entries(file_data, doc_type, patient_info)
    if result.get('success'):
        _consume_quota(current_user, 'image')
        extraction = result.get('extraction') or {}
        doc_name = extraction.get('patient_name_on_document')
        account_name = f"{patient.first_name} {patient.last_name}".strip()
        result['patient_name_on_document'] = doc_name
        result['account_name'] = account_name
        result['name_match'] = _check_name_match(doc_name, account_name)
    return jsonify(result)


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
    if 'image' in request.files:
        img_file = request.files['image']
        if img_file and _allowed(img_file.filename or '', ALLOWED_IMAGE_EXTENSIONS):
            image_data = img_file.read()
            if len(image_data) > MAX_FILE_SIZE:
                image_data = None

    if request.content_type and 'multipart' in request.content_type:
        symptoms_raw = request.form.get('symptoms', '[]')
        history_raw = request.form.get('history', '[]')
        medical_history = request.form.get('medical_history', '')
        try:
            import json as _json
            symptoms = _json.loads(symptoms_raw) if symptoms_raw.startswith('[') else [symptoms_raw]
            history = _json.loads(history_raw) if history_raw.startswith('[') else []
        except Exception:
            symptoms = [symptoms_raw] if symptoms_raw else []
            history = []
    else:
        data = request.get_json() or {}
        symptoms = data.get('symptoms', [])
        if isinstance(symptoms, str):
            symptoms = [s.strip() for s in symptoms.split('،') if s.strip()]
        history = data.get('history', [])
        medical_history = data.get('medical_history', '')

    if not symptoms:
        return jsonify({'success': False, 'error': 'الأعراض مطلوبة'}), 400

    patient_info = None
    if current_user and current_user.user_type == 'patient':
        patient = Patient.query.filter_by(user_id=current_user.id).first()
        if patient:
            from datetime import date
            age = (date.today() - patient.date_of_birth).days // 365 if patient.date_of_birth else None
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
        age = (date.today() - patient.date_of_birth).days // 365 if patient.date_of_birth else None
        context = {'age': age, 'gender': patient.gender, 'blood_type': patient.blood_type}

    gender_txt = 'ذكر' if context.get('gender') == 'male' else 'أنثى'
    prompt = (
        f"قدم 5 نصائح صحية مخصصة لشخص عمره {context.get('age','غير محدد')} سنة "
        f"جنسه {gender_txt}. النصائح يجب أن تكون عملية وقابلة للتطبيق اليومي."
    )

    quota_error = _require_quota(current_user, 'chat')
    if quota_error:
        return quota_error
    result = get_ai_service().voice_assistant(prompt, context)
    if result.get('response'):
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
