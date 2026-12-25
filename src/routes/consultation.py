import os
import uuid
from datetime import datetime, timedelta

from flask import Blueprint, g, jsonify, request
from sqlalchemy import inspect, text
from werkzeug.utils import secure_filename

from src.models.user import db, User
from src.models.consultation import Consultation, ConsultationMessage, ConsultationAttachment
from src.models.notification import Notification
from src.models.doctor import Doctor
from src.routes.auth import token_required, role_required

consultation_bp = Blueprint("consultation", __name__, url_prefix="/api/consultations")

ALLOWED_EXTENSIONS = {"pdf", "png", "jpg", "jpeg", "webp", "dcm", "tif", "tiff"}
MAX_ATTACHMENT_BYTES = 25 * 1024 * 1024
CONSULTATION_UPLOAD_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "static", "uploads", "consultations")
)


_ensured_delete_columns = False


def _ensure_delete_columns():
    """إضافة أعمدة حذف القائمة في الإنتاج دون migration يدوية."""
    global _ensured_delete_columns
    if _ensured_delete_columns:
        return
    try:
        columns = {c['name'] for c in inspect(db.engine).get_columns('consultations')}
        for name in ('deleted_by_patient_at', 'deleted_by_doctor_at'):
            if name not in columns:
                ddl = f'ALTER TABLE consultations ADD COLUMN {name} TIMESTAMP'
                if db.engine.dialect.name != 'sqlite':
                    ddl = ddl.replace('ADD COLUMN', 'ADD COLUMN IF NOT EXISTS')
                db.session.execute(text(ddl))
        db.session.commit()
        _ensured_delete_columns = True
    except Exception:
        db.session.rollback()


def _deleted_for(row, user):
    if user.id == row.patient_id:
        return bool(getattr(row, 'deleted_by_patient_at', None))
    if user.id == row.doctor_id:
        return bool(getattr(row, 'deleted_by_doctor_at', None))
    return False


def _is_participant(item, user):
    # أثناء معاينة المدير لدور آخر لا يفتح استشارات غيره بصلاحية الإدارة.
    is_admin = user.user_type in ("admin", "super_admin") and not getattr(g, "role_switched", False)
    return is_admin or (user.id in (item.patient_id, item.doctor_id) and not _deleted_for(item, user))


def _meeting_url(room):
    base = os.environ.get("VIDEO_MEETING_BASE_URL", "https://meet.jit.si").rstrip("/")
    return f"{base}/{room}"


def _notify(user_id, title, message, consultation_id):
    db.session.add(Notification(
        user_id=user_id,
        title=title,
        message=message,
        type="consultation",
        reference_id=consultation_id,
        reference_type="consultation",
    ))


def _save_attachment(file_storage, consultation_id):
    original = secure_filename(file_storage.filename or "")
    if not original or "." not in original:
        return None, "اسم الملف غير صالح"
    extension = original.rsplit(".", 1)[1].lower()
    if extension not in ALLOWED_EXTENSIONS:
        return None, "نوع الملف غير مدعوم"
    from src.services.legacy_upload import save_legacy_upload
    from src.services.storage_service import StorageError
    try:
        stored_ref, url = save_legacy_upload(
            file_storage, 'consultations', ALLOWED_EXTENSIONS,
            os.path.dirname(CONSULTATION_UPLOAD_DIR),
            max_bytes=MAX_ATTACHMENT_BYTES,
            local_dir=CONSULTATION_UPLOAD_DIR)
    except StorageError as exc:
        return None, str(exc)
    if not stored_ref:
        return None, "محتوى الملف لا يطابق نوعه أو حجمه غير صالح"
    stored_name = url.rsplit('/', 1)[-1]
    size = file_storage.stream.tell()
    return (stored_name, original, file_storage.mimetype, size), None


@consultation_bp.route("", methods=["GET", "POST"])
@token_required
def consultations(current_user):
    if request.method == "GET":
        _ensure_delete_columns()
        rows = Consultation.query.filter(
            (Consultation.patient_id == current_user.id) |
            (Consultation.doctor_id == current_user.id)
        ).order_by(Consultation.created_at.desc()).all()
        if current_user.user_type in ("admin", "super_admin") and not getattr(g, "role_switched", False):
            rows = Consultation.query.order_by(Consultation.created_at.desc()).limit(100).all()
        else:
            rows = [row for row in rows if not _deleted_for(row, current_user)]
        return jsonify({"consultations": [row.to_dict() for row in rows]})

    data = request.get_json(silent=True) or {}
    doctor_id = data.get("doctor_id")
    if not doctor_id or not data.get("scheduled_at"):
        return jsonify({"message": "الطبيب وموعد الاستشارة مطلوبان"}), 400
    doctor = db.session.get(User, doctor_id)
    if not doctor or not doctor.is_active:
        return jsonify({"message": "الطبيب غير متاح"}), 400
    # Registered doctors keep user_type='patient' in the DB (the role lives in
    # UserRole / the JWT claim) — accept when a Doctor row exists and is active.
    doctor_profile = Doctor.query.filter_by(user_id=doctor.id).first()
    from src.services.doctor_visibility import (
        CONTACT_CLINIC_MESSAGE, has_availability_schedule, has_enabled_fee,
        is_directory_doctor, is_public_doctor)
    if not doctor_profile or not is_public_doctor(doctor_profile):
        if doctor_profile:
            from src.services.provider_approval import (
                provider_status_effective)
            _status = provider_status_effective(doctor.id, 'doctor')
            if _status['reason_code'] == 'accepting_stopped':
                return jsonify({
                    "code": "ORDER_NO_PROVIDER",
                    "message": _status['reason_ar'],
                    "reason_code": _status['reason_code'],
                    "bookable": False}), 409
        return jsonify({"message": "الطبيب غير متاح"}), 400
    if is_directory_doctor(doctor_profile) or not doctor_profile.is_verified:
        return jsonify({"message": CONTACT_CLINIC_MESSAGE,
                        "bookable": False}), 400
    from src.services.orderable import orderable_state
    if not orderable_state(doctor.id, 'doctor')['orderable']:
        return jsonify({"message": CONTACT_CLINIC_MESSAGE,
                        "bookable": False}), 400
    try:
        scheduled_at = datetime.fromisoformat(str(data["scheduled_at"]).replace("Z", "+00:00"))
    except ValueError:
        return jsonify({"message": "موعد الاستشارة غير صالح"}), 400

    scheduled_naive = (scheduled_at.replace(tzinfo=None)
                       if scheduled_at.tzinfo else scheduled_at)
    if scheduled_naive < datetime.utcnow() - timedelta(minutes=15):
        return jsonify({"message": "لا يمكن طلب استشارة في الماضي"}), 400
    # خدمة فيديو مفعّلة من الطبيب (مرحلة 3): مدتها كما أدخلها.
    service = None
    duration_minutes = (doctor_profile.consultation_duration
                        if doctor_profile else None) or 60
    if data.get("provider_service_id"):
        from src.models.provider_foundation import (
            ProviderService, ensure_provider_foundation_tables)
        ensure_provider_foundation_tables()
        try:
            service_id = int(data["provider_service_id"])
        except (TypeError, ValueError):
            return jsonify({"message": "معرف الخدمة غير صالح"}), 400
        service = ProviderService.query.filter_by(
            id=service_id, user_id=doctor.id, role="doctor",
            is_active=True).first()
        if not service or service.category not in (
                "video_consultation", "other", "", None):
            return jsonify({
                "message": "خدمة الفيديو المختارة غير مفعّلة أو غير متاحة"}), 400
        if service.duration_minutes:
            duration_minutes = service.duration_minutes
    if not has_availability_schedule(doctor_profile) or \
            not has_enabled_fee(doctor_profile, service):
        return jsonify({"message": CONTACT_CLINIC_MESSAGE,
                        "bookable": False}), 400
    # ساعات عمل الطبيب وإغلاقاته تُفحص خادميًا (الأساس المشترك).
    from src.models.provider_foundation import booking_block_reason
    block = booking_block_reason(
        doctor.id, 'doctor', scheduled_naive, duration_minutes)
    if block:
        return jsonify({"message": block}), 400

    room = f"sehaty-consultation-{uuid.uuid4().hex}"
    row = Consultation(
        patient_id=current_user.id,
        doctor_id=doctor.id,
        status="requested",
        scheduled_at=scheduled_at,
        meeting_provider=os.environ.get("VIDEO_MEETING_PROVIDER", "jitsi"),
        meeting_room=room,
        meeting_url=_meeting_url(room),
        duration_minutes=duration_minutes,
        provider_service_id=service.id if service else None,
    )
    db.session.add(row)
    db.session.flush()
    from src.models.provider_foundation import record_request_event
    record_request_event("consultation", row.id, "requested", changed_by=current_user, provider_user_id=doctor.id, provider_role="doctor")
    _notify(doctor.id, "طلب استشارة مرئية جديد", "لديك طلب استشارة مرئية جديد من مريض.", row.id)
    db.session.commit()
    return jsonify({"message": "تم إرسال طلب الاستشارة", "consultation": row.to_dict()}), 201


@consultation_bp.route("/<int:consultation_id>", methods=["GET"])
@token_required
def get_consultation(current_user, consultation_id):
    _ensure_delete_columns()
    row = db.session.get(Consultation, consultation_id)
    if not row or not _is_participant(row, current_user):
        return jsonify({"message": "الاستشارة غير موجودة أو غير مصرح بها"}), 404
    return jsonify({"consultation": row.to_dict()})


@consultation_bp.route("/<int:consultation_id>/messages", methods=["POST"])
@token_required
def send_message(current_user, consultation_id):
    row = db.session.get(Consultation, consultation_id)
    if not row or not _is_participant(row, current_user):
        return jsonify({"message": "غير مصرح"}), 403
    if row.status in ("cancelled", "declined"):
        return jsonify({"message": "هذه الاستشارة ملغاة/معتذر عنها"}), 400
    body = (request.get_json(silent=True) or {}).get("body", "").strip()
    if not body or len(body) > 5000:
        return jsonify({"message": "نص الرسالة مطلوب وبحد أقصى 5000 حرف"}), 400
    message = ConsultationMessage(consultation_id=row.id, sender_user_id=current_user.id, body=body)
    db.session.add(message)
    target_id = row.doctor_id if current_user.id == row.patient_id else row.patient_id
    _notify(target_id, "رسالة جديدة في الاستشارة", "لديك رسالة جديدة من الطرف الآخر.", row.id)
    db.session.commit()
    return jsonify({"message": message.to_dict()}), 201


@consultation_bp.route("/<int:consultation_id>/attachments", methods=["POST"])
@token_required
def upload_attachment(current_user, consultation_id):
    row = db.session.get(Consultation, consultation_id)
    if not row or not _is_participant(row, current_user):
        return jsonify({"message": "غير مصرح"}), 403
    if row.status in ("cancelled", "declined"):
        return jsonify({"message": "هذه الاستشارة ملغاة/معتذر عنها"}), 400
    file_storage = request.files.get("file")
    if not file_storage:
        return jsonify({"message": "الملف الطبي مطلوب"}), 400
    saved, error = _save_attachment(file_storage, row.id)
    if error:
        return jsonify({"message": error}), 400
    stored_name, original, mimetype, size = saved
    attachment = ConsultationAttachment(
        consultation_id=row.id,
        uploaded_by_user_id=current_user.id,
        file_path=f"/api/uploads/consultations/{stored_name}",
        file_name=original,
        mime_type=mimetype,
        file_size=size,
        kind=request.form.get("kind", "medical_report"),
    )
    db.session.add(attachment)
    db.session.commit()
    return jsonify({"attachment": attachment.to_dict()}), 201


@consultation_bp.route("/<int:consultation_id>/accept", methods=["PATCH"])
@token_required
@role_required("doctor")
def accept_consultation(current_user, consultation_id):
    row = db.session.get(Consultation, consultation_id)
    if not row or row.doctor_id != current_user.id:
        return jsonify({"message": "الاستشارة غير موجودة أو غير مسندة إليك"}), 404
    if row.status != "requested":
        return jsonify({"message": "لا يمكن تأكيد هذه الاستشارة في حالتها الحالية"}), 400
    from src.services.provider_approval import approval_state
    _approved, _reason, _reg = approval_state(current_user.id, 'doctor')
    _profile = Doctor.query.filter_by(user_id=current_user.id).first()
    if not _profile or not _profile.is_verified or (
            _reg is not None and not _approved):
        return jsonify({"message": (
            f'لا يمكن قبول الاستشارات قبل الاعتماد — {_reason}')}), 403
    row.status = "accepted"
    from src.models.provider_foundation import record_request_event
    record_request_event("consultation", row.id, "accepted", changed_by=current_user, from_status="requested", provider_user_id=current_user.id, provider_role="doctor")
    _notify(row.patient_id, "تم تأكيد استشارتك", "أكّد الطبيب موعد الاستشارة المرئية.", row.id)
    db.session.commit()
    return jsonify({"consultation": row.to_dict()}), 200


@consultation_bp.route("/<int:consultation_id>/decline", methods=["PATCH"])
@token_required
@role_required("doctor")
def decline_consultation(current_user, consultation_id):
    row = db.session.get(Consultation, consultation_id)
    if not row or row.doctor_id != current_user.id:
        return jsonify({"message": "الاستشارة غير موجودة أو غير مسندة إليك"}), 404
    if row.status != "requested":
        return jsonify({"message": "لا يمكن رفض هذه الاستشارة في حالتها الحالية"}), 400
    row.status = "declined"
    from src.models.provider_foundation import record_request_event
    record_request_event("consultation", row.id, "declined", changed_by=current_user, from_status="requested", provider_user_id=current_user.id, provider_role="doctor")
    _notify(row.patient_id, "تم الاعتذار عن الاستشارة", "اعتذر الطبيب عن موعد الاستشارة المرئية.", row.id)
    db.session.commit()
    return jsonify({"consultation": row.to_dict()}), 200


@consultation_bp.route("/<int:consultation_id>/complete", methods=["POST"])
@token_required
@role_required("doctor")
def complete_consultation(current_user, consultation_id):
    row = db.session.get(Consultation, consultation_id)
    if not row or row.doctor_id != current_user.id:
        return jsonify({"message": "الاستشارة غير موجودة أو غير مسندة إليك"}), 404
    if row.status != "accepted":
        return jsonify({
            "message": "لا تُوثَّق إلا استشارة مقبولة — اقبل الطلب أولًا"}), 400
    data = request.get_json(silent=True) or {}
    _previous = row.status
    row.status = "completed"
    from src.models.provider_foundation import record_request_event
    record_request_event("consultation", row.id, "completed", changed_by=current_user, from_status=_previous, provider_user_id=current_user.id, provider_role="doctor")
    row.diagnosis = data.get("diagnosis")
    row.treatment_plan = data.get("treatment_plan")
    row.prescription_data = data.get("prescription") or {}
    row.referral_type = data.get("referral_type")
    row.referral_note = data.get("referral_note")
    row.emergency_requested = bool(data.get("emergency_requested", False))
    _notify(row.patient_id, "اكتملت الاستشارة الطبية", "تمت إضافة التشخيص وخطة العلاج إلى الاستشارة.", row.id)
    db.session.commit()
    return jsonify({"consultation": row.to_dict()}), 200


# ── قواعد جلسة الفيديو (مرحلة 3) ─────────────────────────────────────
# لا جلسة إلا مصادق عليها (طرفا الاستشارة فقط) وبموعد مقبول وفي
# وقته: يفتح الرابط قبل الموعد بـ15 دقيقة ويغلق بعد المدة +30 دقيقة
# سماح. انقطاع الاتصال: إعادة الدخول بنفس الرابط داخل النافذة،
# وكل دخول يُسجَّل في سجل الطلب الموحّد.

@consultation_bp.route("/<int:consultation_id>/join", methods=["POST"])
@token_required
def join_consultation(current_user, consultation_id):
    row = db.session.get(Consultation, consultation_id)
    if not row or current_user.id not in (row.patient_id, row.doctor_id):
        return jsonify({"message": "الاستشارة غير موجودة أو غير مصرح بها"}), 404
    available, reason = row.join_state()
    opens, closes = row.session_window()
    if not available:
        messages = {
            "not_accepted": "الجلسة غير مقبولة بعد — بانتظار تأكيد الطبيب.",
            "too_early": "لم يحن وقت الجلسة بعد — يفتح الرابط قبل الموعد بـ15 دقيقة.",
            "ended": "انتهى وقت الجلسة.",
            "no_schedule": "لا موعد محدد لهذه الجلسة.",
        }
        return jsonify({
            "message": messages.get(reason, "الجلسة غير متاحة الآن."),
            "join_reason": reason,
            "join_opens_at": opens.isoformat() if opens else None,
            "join_closes_at": closes.isoformat() if closes else None,
        }), 403
    from src.models.provider_foundation import record_request_event
    record_request_event(
        "consultation", row.id, row.status, changed_by=current_user,
        from_status=row.status, provider_user_id=row.doctor_id,
        provider_role="doctor", note="دخول جلسة الفيديو")
    db.session.commit()
    return jsonify({
        "meeting_url": row.meeting_url,
        "join_closes_at": closes.isoformat() if closes else None,
        "message": "إن انقطع الاتصال، ارجع لنفس الرابط من هذه الصفحة "
                   "طالما أنت داخل وقت الجلسة.",
    }), 200


@consultation_bp.route("/<int:consultation_id>/cancel", methods=["POST"])
@token_required
def cancel_consultation(current_user, consultation_id):
    """إلغاء من المريض أو الطبيب قبل اكتمال الجلسة، بإشعار الطرف الآخر."""
    row = db.session.get(Consultation, consultation_id)
    if not row or current_user.id not in (row.patient_id, row.doctor_id):
        return jsonify({"message": "الاستشارة غير موجودة أو غير مصرح بها"}), 404
    if row.status not in ("requested", "accepted"):
        return jsonify({
            "message": "لا يمكن إلغاء استشارة بحالتها الحالية"}), 400
    reason = str((request.get_json(silent=True) or {}).get("reason")
                 or "").strip()[:500]
    previous = row.status
    row.status = "cancelled"
    from src.models.provider_foundation import record_request_event
    record_request_event(
        "consultation", row.id, "cancelled", changed_by=current_user,
        from_status=previous, provider_user_id=row.doctor_id,
        provider_role="doctor", note=reason or "إلغاء الاستشارة")
    other_id = row.doctor_id if current_user.id == row.patient_id \
        else row.patient_id
    _notify(other_id, "تم إلغاء الاستشارة",
            reason or "أُلغيت الاستشارة المرئية قبل موعدها.", row.id)
    db.session.commit()
    return jsonify({"message": "تم إلغاء الاستشارة",
                    "consultation": row.to_dict()}), 200


@consultation_bp.route("/<int:consultation_id>", methods=["DELETE"])
@token_required
def delete_consultation(current_user, consultation_id):
    """حذف استشارة منتهية من قائمة صاحب الطلب فقط، مع تدقيق.

    لا حذف لجارية أو قادمة (requested/accepted)، ولا يختفي السجل
    من قائمة الطرف الآخر.
    """
    _ensure_delete_columns()
    row = db.session.get(Consultation, consultation_id)
    if not row or current_user.id not in (row.patient_id, row.doctor_id):
        return jsonify({"message": "الاستشارة غير موجودة أو غير مصرح بها"}), 404
    if row.status not in ("cancelled", "completed", "declined"):
        return jsonify({
            "message": "لا يمكن حذف استشارة جارية أو قادمة — ألغها أولًا"}), 400
    if current_user.id == row.patient_id:
        row.deleted_by_patient_at = datetime.utcnow()
    else:
        row.deleted_by_doctor_at = datetime.utcnow()
    from src.models.provider_foundation import record_request_event
    record_request_event(
        "consultation", row.id, "deleted", changed_by=current_user,
        from_status=row.status, provider_user_id=row.doctor_id,
        provider_role="doctor", note="حذف الاستشارة من قائمة صاحب الطلب")
    db.session.commit()
    return jsonify({"message": "تم حذف الاستشارة من قائمتك"}), 200
