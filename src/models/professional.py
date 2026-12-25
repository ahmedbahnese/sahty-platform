from datetime import datetime

from src.models.user import db


class Role(db.Model):
    __tablename__ = "roles"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(40), unique=True, nullable=False)
    label_ar = db.Column(db.String(80), nullable=False)


class UserRole(db.Model):
    __tablename__ = "user_roles"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    role_id = db.Column(db.Integer, db.ForeignKey("roles.id"), nullable=False)
    status = db.Column(db.String(30), nullable=False, default="ACTIVE")
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    activated_at = db.Column(db.DateTime)
    __table_args__ = (db.UniqueConstraint("user_id", "role_id", name="uq_user_role"),)
    role = db.relationship("Role")


class ProfessionalRoleRequest(db.Model):
    __tablename__ = "professional_role_requests"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    requested_role = db.Column(db.String(40), nullable=False)
    status = db.Column(db.String(30), nullable=False, default="PENDING_APPROVAL")
    submitted_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    reviewed_at = db.Column(db.DateTime)
    reviewed_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    rejection_reason = db.Column(db.Text)
    documents = db.Column(db.JSON)
    credentials = db.Column(db.JSON)
    user = db.relationship("User", foreign_keys=[user_id])

    def to_dict(self):
        credentials = dict(self.credentials or {})
        if self.requested_role in ("doctor", "nurse"):
            credentials.pop("license_number", None)  # قيمة قديمة مخفية
        return {
            "id": self.id,
            "user_id": self.user_id,
            "requested_role": self.requested_role,
            "status": self.status,
            "submitted_at": self.submitted_at.isoformat() if self.submitted_at else None,
            "reviewed_at": self.reviewed_at.isoformat() if self.reviewed_at else None,
            "reviewed_by": self.reviewed_by,
            "rejection_reason": self.rejection_reason,
            "documents": self.documents or {},
            "credentials": credentials,
            "applicant": {
                "email": self.user.email,
                "username": self.user.username,
            } if self.user else None,
        }


class NurseProfile(db.Model):
    __tablename__ = "nurse_profiles"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, unique=True)
    full_name = db.Column(db.String(200), nullable=False)
    qualification = db.Column(db.String(200), nullable=False)
    license_number = db.Column(db.String(100), nullable=True)  # Phase 4: بالمستند
    credentials = db.Column(db.JSON)
    availability = db.Column(db.JSON)
    is_active = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "full_name": self.full_name,
            "qualification": self.qualification,
            "license_number": "",  # مخفي؛ الاعتماد بالمستند
            "credentials": self.credentials or {},
            "availability": self.availability or {},
            "is_active": self.is_active,
        }


NURSING_STATUSES = (
    "PENDING", "UNDER_REVIEW", "ACCEPTED", "REJECTED", "SCHEDULED",
    "IN_PROGRESS", "COMPLETED", "CANCELLED",
)


class NursingServiceRequest(db.Model):
    __tablename__ = "nursing_service_requests"
    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    nurse_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    # مرحلة 2: طلب موجّه لممرض/خدمة بعينها — لا يراه غيره في الصندوق،
    # والسعر لقطة وقت الطلب كما أعلنه المزود (None = يحدد عند الطلب).
    requested_nurse_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    provider_service_id = db.Column(db.Integer)
    price_snapshot = db.Column(db.Float)
    requested_by_user_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    doctor_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    requester_role = db.Column(db.String(30), nullable=False, default="patient")
    provider_role = db.Column(db.String(30), nullable=False, default="nurse")
    request_type = db.Column(db.String(30), nullable=False, default="home_visit")
    service_type = db.Column(db.String(80), nullable=False)
    description = db.Column(db.Text)
    address = db.Column(db.Text, nullable=False)
    scheduled_at = db.Column(db.DateTime)
    status = db.Column(db.String(30), nullable=False, default="PENDING")
    rejection_reason = db.Column(db.Text)
    visit_notes = db.Column(db.Text)
    # home_care مرحلة 1 (OrderFlow فئة رابعة، إضافات آمنة قابلة
    # للتراجع): طلبات قديمة dispatch_mode=NULL بمسارها القائم.
    flow_status = db.Column(db.String(30))
    price_state = db.Column(db.String(30), default="estimated")
    price_breakdown_json = db.Column(db.Text)
    total_egp = db.Column(db.Float)  # نهائي فقط بعرض مقبول (locked)
    appointment_state = db.Column(db.String(20), default="none")
    proposed_datetime = db.Column(db.DateTime)
    address_snapshot_json = db.Column(db.Text)
    manual_review = db.Column(db.Boolean, default=False)
    expires_at = db.Column(db.DateTime)  # صلاحية استقبال العروض
    idempotency_key = db.Column(db.String(120))
    submitted_at = db.Column(db.DateTime)
    dispatch_mode = db.Column(db.String(20))  # direct|open|NULL قديم
    area_label = db.Column(db.String(200))  # منطقة عامة قبل القبول
    service_category = db.Column(db.String(60))
    accepted_offer_id = db.Column(db.Integer)
    # home_care مرحلة 2 (إضافات آمنة nullable/افتراضية)
    patient_price_egp = db.Column(db.Float)
    price_raise_count = db.Column(db.Integer, default=0)
    last_price_raise_at = db.Column(db.DateTime)
    cancellation_policy_json = db.Column(db.Text)
    cancellation_fee_egp = db.Column(db.Float)
    cancellation_fee_percent = db.Column(db.Integer)
    cancelled_by_role = db.Column(db.String(20))
    dispatch_batch = db.Column(db.Integer, default=0)
    dispatch_status = db.Column(db.String(30))
    dispatch_next_at = db.Column(db.DateTime)
    dispatch_recipients_json = db.Column(db.Text)
    arrived_at = db.Column(db.DateTime)
    visit_report_json = db.Column(db.Text)
    change_request_json = db.Column(db.Text)
    # تغطية هندسية home_care: محافظة/مدينة من قائمة مغلقة موحدة
    governorate = db.Column(db.String(100))
    city = db.Column(db.String(150))
    # بند 3: سعر حدده المريض اختياريًا — patient_price_egp أعلاه
    # مرآة توافق للرفع القديم، وهذه الحقول هي العرض الرسمي.
    patient_price_amount = db.Column(db.Float)
    patient_price_currency = db.Column(db.String(3), default="EGP")
    patient_price_note = db.Column(db.Text)
    patient_price_set_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    def to_dict(self):
        patient_price = getattr(self, "patient_price_amount", None)
        if patient_price is None:
            patient_price = getattr(self, "patient_price_egp", None)
        return {
            "id": self.id,
            "patient_id": self.patient_id,
            "nurse_id": self.nurse_id,
            "requested_nurse_id": self.requested_nurse_id,
            "provider_service_id": self.provider_service_id,
            "price_snapshot": self.price_snapshot,
            # سعر مريض مكتوب أولًا — لا «يحدد عند الطلب» معه أبدًا
            "patient_price_amount": patient_price,
            "patient_price_label_ar": (
                f"سعر حدده المريض: {patient_price:g} جنيه"
                if patient_price is not None
                else "المريض لم يحدد سعرًا"),
            "price_label": (
                f"سعر حدده المريض: {patient_price:g} جنيه"
                if patient_price is not None
                else f"{self.price_snapshot:g} جنيه"
                if self.price_snapshot is not None
                else "السعر يحدد عند الطلب"),
            "status_label_ar": {
                "PENDING": "جديد", "UNDER_REVIEW": "قيد المراجعة",
                "ACCEPTED": "مقبول", "SCHEDULED": "الموعد مؤكد",
                "IN_PROGRESS": "قيد التنفيذ", "COMPLETED": "مكتمل",
                "REJECTED": "مرفوض", "CANCELLED": "ملغي",
            }.get(self.status, "حالة غير معروفة"),
            "detail_url": f"/orders/home_care/{self.id}",
            "requested_by_user_id": self.requested_by_user_id,
            "doctor_id": self.doctor_id,
            "requester_role": self.requester_role,
            "provider_role": self.provider_role,
            "request_type": self.request_type,
            "service_type": self.service_type,
            "description": self.description,
            "address": self.address,
            "scheduled_at": self.scheduled_at.isoformat() if self.scheduled_at else None,
            "status": self.status,
            "rejection_reason": self.rejection_reason,
            "visit_notes": self.visit_notes,
            "dispatch_mode": getattr(self, "dispatch_mode", None),
            "area_label": getattr(self, "area_label", None),
            "service_category": getattr(self, "service_category", None),
            "governorate": getattr(self, "governorate", None),
            "city": getattr(self, "city", None),
            "flow_status": getattr(self, "flow_status", None),
            "price_state": getattr(self, "price_state", None),
            "total_egp": getattr(self, "total_egp", None),
            "accepted_offer_id": getattr(self, "accepted_offer_id", None),
            "expires_at": (self.expires_at.isoformat()
                           if getattr(self, "expires_at", None) else None),
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class NursingRequestStatusHistory(db.Model):
    __tablename__ = "nursing_request_status_history"
    id = db.Column(db.Integer, primary_key=True)
    request_id = db.Column(db.Integer, db.ForeignKey("nursing_service_requests.id"), nullable=False)
    status = db.Column(db.String(30), nullable=False)
    changed_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    note = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)