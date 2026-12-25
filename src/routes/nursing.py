from datetime import datetime

from flask import Blueprint, jsonify, request, g

from src.models.user import db, User
from src.models.notification import Notification
from src.models.professional import (
    NurseProfile,
    NursingRequestStatusHistory,
    NursingServiceRequest,
    ProfessionalRoleRequest,
)
from src.routes.auth import role_required, token_required

nursing_bp = Blueprint("nursing", __name__, url_prefix="/api/nursing")


@nursing_bp.before_request
def _ensure_nursing_tables():
    from src.models.home_care import ensure_home_care_tables
    from src.models.provider_foundation import (
        ensure_provider_foundation_tables)
    ensure_provider_foundation_tables()
    ensure_home_care_tables()
    return None


def _notify(user_id, title, message, reference_id=None):
    db.session.add(Notification(
        user_id=user_id, title=title, message=message, type="nursing",
        reference_id=reference_id, reference_type="nursing_request",
    ))


def _change_status(item, status, user_id, note=None):
    previous = item.status
    item.status = status
    db.session.add(NursingRequestStatusHistory(
        request_id=item.id, status=status, changed_by=user_id, note=note,
    ))
    from src.models.provider_foundation import record_request_event
    record_request_event(
        "nursing_request", item.id, status,
        changed_by=db.session.get(User, user_id) if user_id else None,
        from_status=previous if previous != status else None,
        provider_user_id=item.nurse_id, provider_role="nurse", note=note)


def _request_dict(item, viewer_id=None, viewer_role=None):
    """خصوصية صارمة: ممرض غير مسند وغير موجَّه له الطلب لا يرى
    تفاصيل الحالة ولا ملاحظات الزيارة قبل القبول."""
    data = item.to_dict()
    from src.models.patient import Patient
    from src.services.home_care import (
        description_without_contact, short_patient_name)
    patient = Patient.query.filter_by(user_id=item.patient_id).first()
    full_name = (f"{patient.first_name} {patient.last_name}".strip()
                 if patient else "")
    assigned = item.nurse_id == viewer_id or item.patient_id == viewer_id
    data["inbox_card"] = {
        "patient_name": full_name if assigned else
        short_patient_name(full_name),
        "area_label": (getattr(item, "area_label", None)
                       or " — ".join(x for x in (
                           getattr(item, "city", None),
                           getattr(item, "governorate", None)) if x)
                       or "غير محدد"),
        "scheduled_at": data["scheduled_at"] if assigned else None,
        "approx_time": None,
        "description": (item.description if assigned else
                        description_without_contact(item.description))
                       or "غير محدد",
        "patient_price_label_ar": data["patient_price_label_ar"],
        "service_type": item.service_type,
        "detail_url": f"/orders/home_care/{item.id}",
    }
    if viewer_role == "nurse" and item.nurse_id != viewer_id \
            and item.patient_id != viewer_id:
        # خصوصية مراحل: قبل الإسناد لا عنوان تفصيلي ولا ملاحظات
        # زيارة لأي مقدم — حتى الموجّه له. الوصف اللازم يظهر فقط
        # لطلب home_care كتبه المريض لهذا الغرض أو موجّه لهذا
        # الممرض بمسار قديم؛ طلب عام قديم يبقى وصفه مخفيًا.
        data["visit_notes"] = None
        data["address"] = ""
        if not (getattr(item, "dispatch_mode", None)
                or item.requested_nurse_id == viewer_id):
            data["description"] = None
        elif data.get("description"):
            from src.services.home_care import (
                description_without_contact)
            data["description"] = description_without_contact(
                data["description"])
    return data


@nursing_bp.route("/nurses", methods=["GET"])
def public_nurses():
    """ممرضون بنفس بوابة الأطباء (نشط + معتمد إن وُجد، بلا شرط
    published مستقل) + خدماتهم المفعّلة فقط + تقييماتهم.

    بلا رقم ترخيص ولا بيانات حساسة؛ حساب المدير التجريبي غير
    المنشور لا يظهر. السعر كما أدخله المزود أو «يحدد عند الطلب».
    """
    from src.models.provider_foundation import ProviderService
    from src.routes.provider_foundation import (
        _merged_profile, _public_reviews, _rating_summary)
    nurses = []
    from src.services.provider_approval import is_public_nurse
    for nurse in NurseProfile.query.filter_by(is_active=True).all():
        if not is_public_nurse(nurse):
            continue
        profile = _merged_profile(nurse.user_id, "nurse")
        services = ProviderService.query.filter_by(
            user_id=nurse.user_id, role="nurse", is_active=True) \
            .order_by(ProviderService.name).all()
        nurses.append({
            "user_id": nurse.user_id,
            "display_name": profile["display_name"],
            "qualification": profile["specialty"],
            "description": profile["description"],
            "image_url": profile["image_url"],
            "city": profile["city"],
            "service_areas": profile["service_areas"],
            "phones": profile["phones"],
            "contact_methods": profile["contact_methods"],
            "professional_details": profile["professional_details"],
            "services": [svc.to_dict() for svc in services],
            "rating_summary": _rating_summary(nurse.user_id, "nurse"),
            "reviews": _public_reviews(nurse.user_id, "nurse"),
        })
    return jsonify({"nurses": nurses})


@nursing_bp.route("/role-request", methods=["POST"])
@token_required
def request_nurse_role(current_user):
    data = request.form.to_dict() if (request.files or request.form) \
        else (request.get_json(silent=True) or {})
    # لا رقم ترخيص يدوي للممرض (قرار أحمد): الاعتماد على مستند
    # الترخيص المرفوع، والقيمة القديمة إن وُجدت تبقى مخفية.
    required = ("full_name", "qualification")
    if any(not str(data.get(field) or "").strip() for field in required):
        return jsonify({"message": "الاسم الكامل والمؤهل التمريضي مطلوبان"}), 400
    # مستندات إلزامية (بند 4) قبل أي إنشاء — 400 عند النقص/الصيغة/الحجم.
    from src.services.provider_documents import (
        ProviderDocumentError, read_document_files, store_documents)
    from src.services.storage_service import get_storage_service
    try:
        provider_documents = read_document_files(request.files)
    except ProviderDocumentError as exc:
        return jsonify({"message": exc.message}), exc.status
    if not get_storage_service().is_configured:
        return jsonify({"message": (
            "تخزين المستندات الخاص غير مهيأ حاليًا — لم يُرسل الطلب. "
            "حاول لاحقًا أو تواصل مع الإدارة.")}), 503
    existing = ProfessionalRoleRequest.query.filter(
        ProfessionalRoleRequest.user_id == current_user.id,
        ProfessionalRoleRequest.requested_role == "nurse",
        ProfessionalRoleRequest.status.in_(
            ("PENDING_APPROVAL", "MORE_INFORMATION")),
    ).first()
    if existing:
        return jsonify({"message": (
            "يوجد طلب تمريض قيد المراجعة — لاستكمال المستندات استخدم "
            "إعادة الرفع"), "request": existing.to_dict(),
            "needs_info": existing.status == "MORE_INFORMATION"}), 409
    request_row = ProfessionalRoleRequest(
        user_id=current_user.id,
        requested_role="nurse",
        documents={"provider_documents": True},
        credentials={
            "full_name": data["full_name"],
            "qualification": data["qualification"],
        },
    )
    db.session.add(request_row)
    db.session.flush()
    nurse_profile = NurseProfile.query.filter_by(user_id=current_user.id).first()
    if nurse_profile:
        if nurse_profile.is_active:
            db.session.rollback()
            return jsonify({"message": "أنت ممرض معتمد بالفعل"}), 409
        nurse_profile.full_name = data["full_name"]
        nurse_profile.qualification = data["qualification"]
        nurse_profile.license_number = nurse_profile.license_number or f"PENDING-{current_user.id}"
        creds = dict(nurse_profile.credentials or {})
        creds["published"] = False
        nurse_profile.credentials = creds
        nurse_profile.is_active = False
    else:
        db.session.add(NurseProfile(
            user_id=current_user.id, full_name=data["full_name"],
            qualification=data["qualification"],
            license_number=f"PENDING-{current_user.id}",
            credentials={"published": False}, is_active=False,
        ))
    # تسجيل جهة nurse حتى يظهر في تبويب «اعتماد الجهات» كغيره.
    from src.models.patient import Patient
    from src.models.provider import ProviderRegistration
    registration = ProviderRegistration.query.filter_by(
        user_id=current_user.id, provider_type="nurse").first()
    if registration is None:
        patient = Patient.query.filter_by(user_id=current_user.id).first()
        registration = ProviderRegistration(
            user_id=current_user.id, provider_type="nurse",
            legal_name=data["full_name"],
            license_number=f"PENDING-{current_user.id}",
            phone=patient.phone if patient else "",
            address=data.get("address") or "", city=data.get("city") or "",
            details={"qualification": data["qualification"],
                     "documents_required": True, "published": False},
            status="pending")
        db.session.add(registration)
    else:
        details = dict(registration.details or {})
        details.update(documents_required=True, published=False)
        registration.details = details
        registration.status = "pending"
        registration.review_note = None
    db.session.flush()
    try:
        store_documents(current_user.id, "nurse", provider_documents,
                        registration=registration, role_request=request_row)
    except ProviderDocumentError as exc:
        db.session.rollback()
        return jsonify({"message": exc.message}), exc.status
    _notify(current_user.id, "تم إرسال طلب التسجيل كممرض", "سيتم مراجعة مؤهلاتك ومستنداتك وإخطارك بالنتيجة.")
    db.session.commit()
    return jsonify({"message": "تم إرسال طلب التسجيل كممرض بنجاح", "request": request_row.to_dict()}), 201


@nursing_bp.route("/requests", methods=["GET", "POST"])
@token_required
def nursing_requests(current_user):
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        if not data.get("service_type") or not data.get("address"):
            return jsonify({"message": "نوع الخدمة والعنوان مطلوبان"}), 400
        requester_role = getattr(g, "current_role", current_user.user_type)
        target_patient_id = current_user.id
        if requester_role in ("doctor", "nurse"):
            try:
                target_patient_id = int(data.get("patient_id"))
            except (TypeError, ValueError):
                return jsonify({"message": "رقم المريض مطلوب لطلب الزيارة من الطبيب أو التمريض"}), 400
            patient = db.session.get(User, target_patient_id)
            if not patient or patient.user_type not in ("patient", "doctor", "nurse"):
                return jsonify({"message": "المريض المطلوب غير موجود"}), 404
        scheduled_at = None
        if data.get("scheduled_at"):
            try:
                scheduled_at = datetime.fromisoformat(data["scheduled_at"].replace("Z", "+00:00"))
            except ValueError:
                return jsonify({"message": "موعد الزيارة غير صالح"}), 400
        # طلب موجّه لممرض/خدمة بعينها (مرحلة 2) — اختياري؛ بدونه
        # يبقى الطلب العام في الصندوق كما كان.
        requested_nurse_id = None
        provider_service_id = None
        price_snapshot = None
        service_type = data["service_type"]
        if data.get("nurse_id") or data.get("provider_service_id"):
            from src.models.provider_foundation import (
                ProviderService, booking_block_reason)
            try:
                requested_nurse_id = int(data.get("nurse_id"))
            except (TypeError, ValueError):
                return jsonify({"message": "الممرض المطلوب غير صالح"}), 400
            nurse = NurseProfile.query.filter_by(
                user_id=requested_nurse_id, is_active=True).first()
            from src.services.provider_approval import is_public_nurse
            if not nurse or not is_public_nurse(nurse):
                return jsonify({
                    "message": "الممرض غير متاح للطلبات — غير معتمد بعد"}), 404
            if requested_nurse_id == current_user.id:
                return jsonify({"message": "لا يمكنك طلب خدمة من نفسك"}), 400
            duration = None
            if data.get("provider_service_id"):
                try:
                    provider_service_id = int(data["provider_service_id"])
                except (TypeError, ValueError):
                    return jsonify({"message": "الخدمة غير صالحة"}), 400
                service = ProviderService.query.filter_by(
                    id=provider_service_id, user_id=requested_nurse_id,
                    role="nurse", is_active=True).first()
                if not service:
                    return jsonify({
                        "message": "الخدمة غير مفعّلة أو لا تخص هذا الممرض"}), 404
                service_type = service.name
                price_snapshot = service.price
                duration = service.duration_minutes
            if scheduled_at:
                # ساعات/إغلاقات الممرض تُفحص خادميًا (أساس مرحلة 1)
                naive = scheduled_at.replace(tzinfo=None)
                reason = booking_block_reason(
                    requested_nurse_id, "nurse", naive, duration)
                if reason:
                    return jsonify({"message": reason}), 400
        item = NursingServiceRequest(
            patient_id=target_patient_id,
            nurse_id=None,
            requested_by_user_id=current_user.id,
            doctor_id=current_user.id if requester_role == "doctor" else data.get("doctor_id"),
            requester_role=requester_role,
            provider_role=data.get("provider_role", "nurse"),
            request_type=data.get("request_type", "home_visit"),
            service_type=service_type,
            requested_nurse_id=requested_nurse_id,
            provider_service_id=provider_service_id,
            price_snapshot=price_snapshot,
            description=data.get("description"), address=data["address"],
            scheduled_at=scheduled_at,
        )
        db.session.add(item)
        db.session.flush()
        _change_status(item, "PENDING", current_user.id)
        if target_patient_id != current_user.id:
            _notify(target_patient_id, "طلب زيارة منزلية جديد", "تم إنشاء طلب زيارة منزلية لحسابك من مقدم رعاية.", item.id)
        if requested_nurse_id:
            _notify(requested_nurse_id, "طلب تمريض جديد موجّه إليك",
                    f"وصلك طلب {service_type} — راجعه من صندوق الطلبات.",
                    item.id)
        db.session.commit()
        return jsonify({"message": "تم إرسال طلب الزيارة المنزلية", "request": item.to_dict()}), 201

    role = getattr(g, 'current_role', None) or current_user.user_type
    if role == "nurse":
        rows = NursingServiceRequest.query.filter(
            (NursingServiceRequest.patient_id == current_user.id) |
            (NursingServiceRequest.nurse_id == current_user.id) |
            (NursingServiceRequest.requested_nurse_id == current_user.id) |
            (NursingServiceRequest.status.in_(("PENDING", "UNDER_REVIEW")))
        ).order_by(NursingServiceRequest.created_at.desc()).all()
        # طلب موجّه لممرض آخر لا يظهر عندي إطلاقًا.
        rows = [r for r in rows if not (
            r.requested_nurse_id
            and r.requested_nurse_id != current_user.id
            and r.nurse_id != current_user.id
            and r.patient_id != current_user.id)]
    else:
        rows = NursingServiceRequest.query.filter_by(
            patient_id=current_user.id
        ).order_by(NursingServiceRequest.created_at.desc()).all()
    # هل قيّمتُ كل طلب مكتمل؟ (لإظهار نموذج التقييم مرة واحدة)
    from src.models.provider_foundation import ProviderReview
    reviewed = {r.entity_id for r in ProviderReview.query.filter_by(
        entity_type="nursing_request",
        patient_user_id=current_user.id).all()}
    result = []
    for row in rows:
        data = _request_dict(row, current_user.id, role)
        data["has_review"] = row.id in reviewed
        result.append(data)
    return jsonify({"requests": result})


@nursing_bp.route("/requests/<int:request_id>/accept", methods=["POST"])
@token_required
@role_required("nurse")
def accept_request(current_user, request_id):
    nurse = NurseProfile.query.filter_by(user_id=current_user.id, is_active=True).first()
    from src.services.provider_approval import is_public_nurse
    if not nurse or not is_public_nurse(nurse):
        return jsonify({"message": "لا يمكن إلا للممرض المعتمد قبول الطلبات"}), 403
    item = db.session.get(NursingServiceRequest, request_id)
    if not item or item.status not in ("PENDING", "UNDER_REVIEW") or (
            item.requested_nurse_id
            and item.requested_nurse_id != current_user.id):
        return jsonify({"message": "الطلب غير متاح للقبول"}), 404
    if getattr(item, "dispatch_mode", None):
        return jsonify({
            "message": "طلب رعاية منزلية بعروض: قدّم عرضك من "
                       "صفحة الطلب ويقبله المريض — لا قبول مباشر"}), 409
    item.nurse_id = current_user.id
    _change_status(item, "ACCEPTED", current_user.id)
    _notify(item.patient_id, "تم قبول طلب التمريض", "تم قبول طلبك وسيتم جدولة الزيارة.", item.id)
    db.session.commit()
    return jsonify({"request": item.to_dict()})


@nursing_bp.route("/requests/<int:request_id>/reject", methods=["POST"])
@token_required
@role_required("nurse")
def reject_request(current_user, request_id):
    nurse = NurseProfile.query.filter_by(user_id=current_user.id, is_active=True).first()
    from src.services.provider_approval import is_public_nurse
    if not nurse or not is_public_nurse(nurse):
        return jsonify({"message": "الممرض غير معتمد"}), 403
    item = db.session.get(NursingServiceRequest, request_id)
    if not item or item.status not in ("PENDING", "UNDER_REVIEW") or (
            item.requested_nurse_id
            and item.requested_nurse_id != current_user.id):
        return jsonify({"message": "الطلب غير متاح للرفض"}), 404
    if getattr(item, "dispatch_mode", None) in ("open", "direct"):
        # بند 2: اعتذار مقدم home_care يرفض عرضه وحده بسبب من
        # قائمة إلزامية — الطلب يبقى مفتوحًا، لا REJECTED أبدًا
        # بسبب اعتذار واحد (مباشر أو مفتوح).
        from src.services import order_flow as of
        from src.services.home_care import (
            decline_offer, provider_rejections_of)
        data = request.get_json(silent=True) or {}
        offer, error = decline_offer(
            item, current_user.id, data.get("reason_code"),
            note=data.get("note"))
        if error:
            db.session.rollback()
            return jsonify({"message": error}), 400
        of.record_event(
            "home_care", item, of.flow_status_of("home_care", item),
            of.flow_status_of("home_care", item), current_user,
            reason="مقدم خدمة اعتذر عن الطلب — عرضه وحده مرفوض "
                   "والطلب يبقى مفتوحًا")
        db.session.commit()
        rejections = provider_rejections_of(item)
        of.notify_order(
            "home_care", item, "offer_rejected", [item.patient_id],
            "مقدم خدمة اعتذر عن الطلب",
            f"{rejections['message_ar']}"
            + (f" — السبب: {rejections['reason_ar']}"
               if rejections.get('reason_ar') else '')
            + f" — طلبك لسه مفتوح "
            "لباقي مقدمي الخدمة. ابعت لحد تاني أو زوّد السعر "
            "من صفحة الطلب.",
            dedupe_suffix=f"decline{offer.id}")
        return jsonify({
            "message": "اتسجل اعتذارك — الطلب يفضل مفتوحًا "
                       "لباقي مقدمي الخدمة.",
            "request": item.to_dict()})
    note = str((request.get_json(silent=True) or {}).get(
        "reason") or "").strip()
    if not note:
        return jsonify({"message": (
            "اكتب سبب الرفض — سيصل للمريض كما كتبته حرفيًا")}), 400
    _change_status(item, "REJECTED", current_user.id, note)
    item.rejection_reason = note
    _notify(item.patient_id, "تم رفض طلب التمريض", note, item.id)
    db.session.commit()
    return jsonify({"request": item.to_dict()})


@nursing_bp.route("/requests/<int:request_id>/complete", methods=["POST"])
@token_required
@role_required("nurse")
def complete_request(current_user, request_id):
    item = db.session.get(NursingServiceRequest, request_id)
    if item is not None and getattr(item, "dispatch_mode", None):
        return jsonify({"message": (
            "طلب رعاية منزلية بعروض: الإتمام من صفحة الطلب "
            "بعد قبول العرض والوصول وتقرير الزيارة وتأكيد "
            "المريض — لا إتمام مباشر")}), 409
    if not item or item.nurse_id != current_user.id or item.status not in (
            "ACCEPTED", "SCHEDULED", "IN_PROGRESS"):
        return jsonify({"message": "الطلب غير موجود أو غير مسند إليك"}), 404
    item.visit_notes = (request.get_json(silent=True) or {}).get("visit_notes")
    _change_status(item, "COMPLETED", current_user.id, item.visit_notes)
    _notify(item.patient_id, "اكتملت زيارة التمريض", "تم توثيق زيارة التمريض بنجاح.", item.id)
    db.session.commit()
    return jsonify({"request": item.to_dict()})

@nursing_bp.route("/requests/<int:request_id>/review", methods=["POST"])
@token_required
def review_request(current_user, request_id):
    """تقييم المريض لخدمة تمريض مكتملة — مرة واحدة لكل طلب."""
    from src.models.provider_foundation import ProviderReview
    item = db.session.get(NursingServiceRequest, request_id)
    if not item or item.patient_id != current_user.id:
        return jsonify({"message": "الطلب غير موجود"}), 404
    if item.status != "COMPLETED" or not item.nurse_id:
        return jsonify({
            "message": "التقييم متاح بعد اكتمال الخدمة فقط"}), 400
    data = request.get_json(silent=True) or {}
    try:
        rating = int(data.get("rating"))
    except (TypeError, ValueError):
        return jsonify({"message": "اختر تقييمًا من 1 إلى 5"}), 400
    if rating < 1 or rating > 5:
        return jsonify({"message": "اختر تقييمًا من 1 إلى 5"}), 400
    existing = ProviderReview.query.filter_by(
        entity_type="nursing_request", entity_id=item.id).first()
    if existing:
        return jsonify({"message": "قيّمت هذا الطلب من قبل"}), 409
    review = ProviderReview(
        provider_user_id=item.nurse_id, provider_role="nurse",
        patient_user_id=current_user.id,
        entity_type="nursing_request", entity_id=item.id,
        service_name=item.service_type, rating=rating,
        comment=str(data.get("comment") or "").strip()[:2000])
    db.session.add(review)
    db.session.flush()
    _notify(item.nurse_id, "تقييم جديد لخدمتك",
            f"قيّم مريض خدمة {item.service_type} بـ{rating} من 5.",
            item.id)
    db.session.commit()
    from src.routes.provider_foundation import _review_dict
    return jsonify({"message": "شكرًا، تم نشر تقييمك",
                    "review": _review_dict(review)}), 201
