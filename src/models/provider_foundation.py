"""الأساس المشترك للوحات مقدّمي الخدمات — مرحلة 1.

طبقة واحدة فوق السجلات القائمة (Doctor / NurseProfile /
ProviderRegistration) من غير تكرار أو حذف:
- ProviderProfile: الملف المهني الموحّد لكل (مستخدم، دور).
- ProviderService: خدمة بسعر/متطلبات/مدة/أماكن تقديم، لا تظهر
  للمرضى إلا بعد تفعيل المزود لها (is_active) واعتماد/نشر حسابه.
- ProviderWorkingHours + ProviderClosure: أيام وساعات العمل
  وفترات الإغلاق/الإجازات؛ تُفحص خادميًا عند الحجز.
- ProviderRequestEvent: سجل موحّد لمن غيّر حالة أي طلب ومتى،
  فوق جداول الطلبات القائمة (لا تُنقل ولا تُكرَّر بياناتها).

الجداول تُنشأ ذاتيًا (checkfirst) عند أول استخدام بنفس نمط
المشروع، لأن التطبيق لا يشغّل Alembic عند الإقلاع في الإنتاج.
"""
from datetime import datetime

from src.models.user import db
from src.services.acceptance import default_mode, payload as acceptance_payload

PROVIDER_FOUNDATION_ROLES = (
    'doctor', 'nurse', 'hospital', 'lab',
    'radiology_center', 'pharmacy', 'blood_bank',
)

# الحالات الموحّدة لصندوق الطلبات (عربي في الواجهة)
UNIFIED_STATUSES = (
    'new', 'under_review', 'accepted', 'rejected', 'completed', 'cancelled',
)

# خريطة حالة كل كيان قائم → الحالة الموحّدة. لا تُغيَّر قيم
# الحالات الأصلية في جداولها؛ الترجمة للعرض والفلترة فقط.
STATUS_MAP = {
    'appointment': {
        'scheduled': 'new', 'confirmed': 'accepted',
        'completed': 'completed', 'cancelled': 'cancelled',
        'no_show': 'cancelled',
    },
    'consultation': {
        'requested': 'new', 'accepted': 'accepted',
        'declined': 'rejected', 'completed': 'completed',
        'cancelled': 'cancelled',
    },
    'nursing_request': {
        'PENDING': 'new', 'UNDER_REVIEW': 'under_review',
        'ACCEPTED': 'accepted', 'SCHEDULED': 'accepted',
        'IN_PROGRESS': 'under_review', 'REJECTED': 'rejected',
        'COMPLETED': 'completed', 'CANCELLED': 'cancelled',
    },
    'lab_request': {
        'requested': 'new', 'approved': 'accepted',
        'sample_collected': 'under_review',
        'results_uploaded': 'under_review', 'completed': 'completed',
        'rejected': 'rejected', 'cancelled': 'cancelled',
    },
    'radiology_request': {
        'requested': 'new', 'approved': 'accepted',
        'images_uploaded': 'under_review',
        'report_uploaded': 'under_review', 'shared': 'completed',
        'rejected': 'rejected', 'cancelled': 'cancelled',
    },
    'pharmacy_order': {
        'pending': 'new', 'confirmed': 'accepted',
        'dispensed': 'completed', 'out_for_delivery': 'under_review',
        'delivered': 'completed', 'cancelled': 'cancelled',
        'rejected': 'rejected',
    },
    'blood_request': {
        'active': 'new', 'fulfilled': 'completed',
        'cancelled': 'cancelled', 'expired': 'cancelled',
    },
    # مرحلة 4 — طلبات استقبال المستشفى المنفصلة حسب القسم
    'hospital_request': {
        'new': 'new', 'under_review': 'under_review',
        'accepted': 'accepted', 'rejected': 'rejected',
        'completed': 'completed', 'cancelled': 'cancelled',
        'escalated': 'under_review',
    },
}


def unified_status(entity_type, raw_status):
    return STATUS_MAP.get(entity_type, {}).get(raw_status, 'under_review')


# تسميات موحدة واحدة (مرحلة 4): حالة الصندوق + دور الفاعل.
UNIFIED_STATUS_LABELS_AR = {
    'new': 'جديد', 'under_review': 'قيد المراجعة',
    'accepted': 'مقبول', 'rejected': 'مرفوض',
    'completed': 'مكتمل', 'cancelled': 'ملغي',
}
ACTOR_ROLE_LABELS_AR = {
    'patient': 'مريض', 'doctor': 'طبيب', 'nurse': 'ممرض',
    'pharmacy': 'صيدلية', 'lab': 'معمل',
    'radiology_center': 'مركز أشعة', 'hospital': 'مستشفى',
    'blood_bank': 'بنك دم', 'admin': 'إدارة المنصة',
    'super_admin': 'إدارة المنصة',
}


def actor_role_label_ar(role):
    return ACTOR_ROLE_LABELS_AR.get(role, 'غير مسجل' if not role
                                    else 'مستخدم')


def actor_name_of(user, role=None):
    """اسم الفاعل الفعلي: اسم الشخص من ملفه، لا username/email
    ولا «admin» عام. دور مدير مبدّل: اسم الشخص نفسه (الجهة في
    الدور). بلا اسم حقيقي = «غير مسجل» صراحة، لا اختراع."""
    if user is None:
        return 'غير مسجل'
    uid = getattr(user, 'id', user)
    try:
        from src.models.patient import Patient
        patient = Patient.query.filter_by(user_id=uid).first()
        if patient:
            name = f'{patient.first_name} {patient.last_name}'.strip()
            if name:
                return name
    except Exception:
        db.session.rollback()
    try:
        if role in ('doctor', 'nurse'):
            profile = ProviderProfile.query.filter_by(
                user_id=uid, role=role).first()
            if profile and (profile.display_name or '').strip():
                return profile.display_name.strip()
    except Exception:
        db.session.rollback()
    username = (getattr(user, 'username', None) or '').strip()
    if username and username.lower() not in ('admin', 'super_admin') \
            and '@' not in username:
        return username
    return 'غير مسجل'


def actor_label_of(user, role=None, stored_name=None):
    name = actor_name_of(user, role) if user is not None else None
    if (not name or name == 'غير مسجل') and stored_name and \
            str(stored_name).strip().lower() not in (
                'admin', 'super_admin') and '@' not in str(stored_name):
        name = str(stored_name).strip()
    name = name or 'غير مسجل'
    return f'{name} — {actor_role_label_ar(role)}'


class ProviderProfile(db.Model):
    """الملف المهني الموحّد: صورة/شعار، اسم، وصف، تخصص/نوع منشأة،
    عنوان وموقع خريطة دقيق، أرقام تواصل — لكل دور على حدة حتى
    يعمل تبديل دور المدير بسجل خاص لكل دور."""

    __tablename__ = 'provider_profiles'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    role = db.Column(db.String(40), nullable=False)
    display_name = db.Column(db.String(200), default='')
    description = db.Column(db.Text, default='')
    specialty = db.Column(db.String(200), default='')  # تخصص أو نوع منشأة
    image_url = db.Column(db.Text)  # رابط أو data URL مضغوطة (شعار/صورة)
    address = db.Column(db.Text, default='')
    city = db.Column(db.String(100), default='')
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    location_accuracy_m = db.Column(db.Float)
    phones = db.Column(db.JSON, default=list)  # أرقام تواصل كما كتبها المزود
    # مرحلة 2 (التمريض): مناطق الخدمة وطرق تواصل إضافية وبيانات
    # مهنية (خبرة/لغات...) — كلها بإدخال المزود نفسه، لا اختراع.
    service_areas = db.Column(db.JSON, default=list)
    contact_methods = db.Column(db.JSON, default=dict)
    professional_details = db.Column(db.JSON, default=dict)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow,
        nullable=False)

    __table_args__ = (
        db.UniqueConstraint('user_id', 'role', name='uq_provider_profile_user_role'),
    )

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'role': self.role,
            'display_name': self.display_name or '',
            'description': self.description or '',
            'specialty': self.specialty or '',
            'image_url': self.image_url,
            'address': self.address or '',
            'city': self.city or '',
            'latitude': self.latitude,
            'longitude': self.longitude,
            'has_precise_location': self.latitude is not None and self.longitude is not None,
            'location_accuracy_m': self.location_accuracy_m,
            'phones': self.phones or [],
            'service_areas': self.service_areas or [],
            'contact_methods': self.contact_methods or {},
            'professional_details': self.professional_details or {},
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


class ProviderService(db.Model):
    """خدمة يقدّمها المزود. السعر من المزود نفسه فقط؛ الفارغ يعني
    «السعر يحدد عند الطلب» — لا سعر مخترع أبدًا. لا تظهر للمرضى
    إلا مفعّلة (is_active) ومن حساب معتمد/منشور."""

    __tablename__ = 'provider_services'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    role = db.Column(db.String(40), nullable=False)
    name = db.Column(db.String(200), nullable=False)
    category = db.Column(db.String(60), default='')  # تصنيف الخدمة (تمريض...)
    description = db.Column(db.Text, default='')
    price = db.Column(db.Float)  # None = السعر يحدد عند الطلب
    requirements = db.Column(db.Text, default='')
    duration_minutes = db.Column(db.Integer)
    delivery_places = db.Column(db.JSON, default=list)  # clinic/home/online/...
    acceptance_mode = db.Column(db.String(20))  # Phase 8
    # تفاصيل تخصصية بإدخال المزود (مرحلة 5+): صيام/عينة/مدة نتيجة/
    # سحب منزلي ورسومه/مناطق/قيود/مخزون... لا قيمة مخترعة أبدًا.
    details = db.Column(db.JSON, default=dict)
    is_active = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow,
        nullable=False)

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'role': self.role,
            'name': self.name,
            'category': self.category or '',
            'description': self.description or '',
            'price': self.price,
            'price_label': (
                f'{self.price:g} جنيه' if self.price is not None
                else 'السعر يحدد عند الطلب'),
            'requirements': self.requirements or '',
            'duration_minutes': self.duration_minutes,
            'delivery_places': self.delivery_places or [],
            **acceptance_payload(self.acceptance_mode or default_mode(self.role)),
            'details': self.details or {},
            'is_active': bool(self.is_active),
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


class ProviderWorkingHours(db.Model):
    """يوم عمل واحد (0=الاثنين … 6=الأحد، نفس اتفاق DoctorAvailability)."""

    __tablename__ = 'provider_working_hours'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    role = db.Column(db.String(40), nullable=False)
    day_of_week = db.Column(db.Integer, nullable=False)
    start_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time, nullable=False)
    is_open = db.Column(db.Boolean, default=True, nullable=False)

    __table_args__ = (
        db.UniqueConstraint(
            'user_id', 'role', 'day_of_week', name='uq_provider_hours_day'),
    )

    def to_dict(self):
        return {
            'day_of_week': self.day_of_week,
            'start_time': self.start_time.strftime('%H:%M') if self.start_time else None,
            'end_time': self.end_time.strftime('%H:%M') if self.end_time else None,
            'is_open': bool(self.is_open),
        }


class ProviderClosure(db.Model):
    """فترة إغلاق/إجازة بتاريخين ميلاديين (شاملة الطرفين)."""

    __tablename__ = 'provider_closures'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    role = db.Column(db.String(40), nullable=False)
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date, nullable=False)
    reason = db.Column(db.String(300), default='')
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    def to_dict(self):
        return {
            'id': self.id,
            'start_date': self.start_date.isoformat() if self.start_date else None,
            'end_date': self.end_date.isoformat() if self.end_date else None,
            'reason': self.reason or '',
        }


class ProviderRequestEvent(db.Model):
    """سجل تغيير حالة طلب: من غيّر ومتى، بالحالة الأصلية والموحّدة."""

    __tablename__ = 'provider_request_events'

    id = db.Column(db.Integer, primary_key=True)
    entity_type = db.Column(db.String(40), nullable=False, index=True)
    entity_id = db.Column(db.Integer, nullable=False, index=True)
    provider_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), index=True)
    provider_role = db.Column(db.String(40))
    from_status = db.Column(db.String(40))
    to_status = db.Column(db.String(40), nullable=False)
    unified_status = db.Column(db.String(30), nullable=False)
    unified_from_status = db.Column(db.String(30))
    reason = db.Column(db.Text)
    metadata_json = db.Column(db.Text)
    changed_by_user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    changed_by_name = db.Column(db.String(200), default='')
    note = db.Column(db.Text, default='')
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    def to_dict(self):
        return {
            'id': self.id,
            'entity_type': self.entity_type,
            'entity_id': self.entity_id,
            'from_status': self.from_status,
            'to_status': self.to_status,
            'unified_status': self.unified_status,
            'status_label_ar': UNIFIED_STATUS_LABELS_AR.get(
                self.unified_status, 'حالة غير معروفة'),
            'unified_from_status': getattr(self, 'unified_from_status', None),
            'from_status_label_ar': UNIFIED_STATUS_LABELS_AR.get(
                getattr(self, 'unified_from_status', None),
                'حالة غير معروفة'
                if getattr(self, 'unified_from_status', None) else None),
            'actor_role': self.provider_role,
            'actor_role_label_ar': actor_role_label_ar(
                self.provider_role),
            'reason': getattr(self, 'reason', None),
            'changed_by_user_id': self.changed_by_user_id,
            'changed_by_name': self.changed_by_name or '',
            'note': self.note or '',
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class OrderReceiptLog(db.Model):
    """Phase 8: من استلم/فتح/تصرف ومتى — صف واحد لكل مقدم وطلب."""
    __tablename__ = 'order_receipt_log'
    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(40), nullable=False, index=True)
    order_id = db.Column(db.Integer, nullable=False, index=True)
    provider_user_id = db.Column(
        db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    received_at = db.Column(db.DateTime, default=datetime.utcnow,
                            nullable=False)
    first_opened_at = db.Column(db.DateTime)
    acted_at = db.Column(db.DateTime)
    last_action = db.Column(db.String(60), default='')
    __table_args__ = (db.UniqueConstraint(
        'kind', 'order_id', 'provider_user_id',
        name='uq_order_receipt_provider'),)
    def to_dict(self):
        return {'received_at': self.received_at.isoformat() + 'Z'
                if self.received_at else None,
                'first_opened_at': self.first_opened_at.isoformat() + 'Z'
                if self.first_opened_at else None,
                'acted_at': self.acted_at.isoformat() + 'Z'
                if self.acted_at else None,
                'last_action': self.last_action or ''}


class ProviderReview(db.Model):
    """تقييم خدمة من مريض بعد اكتمال طلبه (مرحلة 2: التمريض).

    الخصوصية صارمة: لا يُعرض للعامة إلا الاسم الأول وحرف من الأخير
    والتقييم والتعليق ورد المزود — لا عنوان ولا تفاصيل حالة ولا
    وسيلة تواصل. المزود يرد أو يُبلّغ عن تقييم مخالف؛ المُبلَّغ عنه
    يختفي من العرض العام حتى تراجعه الإدارة (restore/hide).
    """

    __tablename__ = 'provider_reviews'

    id = db.Column(db.Integer, primary_key=True)
    provider_user_id = db.Column(
        db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    provider_role = db.Column(db.String(40), nullable=False, default='nurse')
    patient_user_id = db.Column(
        db.Integer, db.ForeignKey('users.id'), nullable=False)
    entity_type = db.Column(db.String(40), nullable=False)
    entity_id = db.Column(db.Integer, nullable=False)
    service_name = db.Column(db.String(200), default='')
    rating = db.Column(db.Integer, nullable=False)  # 1..5
    comment = db.Column(db.Text, default='')
    reply = db.Column(db.Text, default='')
    replied_at = db.Column(db.DateTime)
    # visible | reported | hidden
    status = db.Column(db.String(20), nullable=False, default='visible')
    report_reason = db.Column(db.Text, default='')
    reported_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow,
        nullable=False)

    __table_args__ = (
        db.UniqueConstraint(
            'entity_type', 'entity_id', name='uq_provider_review_entity'),
    )




# ── مرحلة 4: المستشفى ───────────────────────────────────────────────
# صلاحيات مستخدمي المستشفى الفرعيين (خادمية، لا واجهة فقط)
HOSPITAL_PERMISSIONS = ('manager', 'reception', 'lab', 'pharmacy', 'radiology')
HOSPITAL_REQUEST_TYPES = ('ambulance', 'emergency', 'lab', 'radiology', 'pharmacy')
# كل نوع طلب يصل لقسمه فقط؛ الريسبشن والمدير يريان الكل
HOSPITAL_REQUEST_PERMISSION = {
    'ambulance': 'reception', 'emergency': 'reception',
    'lab': 'lab', 'radiology': 'radiology', 'pharmacy': 'pharmacy',
}


class ProviderStaffMember(db.Model):
    """مستخدم فرعي تابع لحساب منشأة (المستشفى مرحلة 4).

    الحساب الفرعي مستخدم حقيقي بكلمة سر مؤقتة وإجبار تغيير أول
    دخول (must_change_password القائم)، وصلاحيته هنا تُفحص خادميًا
    في كل مسار — لا يرى إلا قسمه، والمدير/الريسبشن حسب القاعدة.
    """

    __tablename__ = 'provider_staff_members'

    id = db.Column(db.Integer, primary_key=True)
    owner_user_id = db.Column(
        db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    member_user_id = db.Column(
        db.Integer, db.ForeignKey('users.id'), nullable=False,
        unique=True, index=True)
    role = db.Column(db.String(40), nullable=False, default='hospital')
    permission = db.Column(db.String(30), nullable=False, default='reception')
    display_name = db.Column(db.String(200), default='')
    department_id = db.Column(db.Integer, index=True)  # Phase 9
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_by_user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow,
        nullable=False)

    def to_dict(self, member=None):
        return {
            'id': self.id,
            'owner_user_id': self.owner_user_id,
            'member_user_id': self.member_user_id,
            'permission': self.permission,
            'department_id': self.department_id,
            'display_name': self.display_name or '',
            'is_active': bool(self.is_active),
            'email': getattr(member, 'email', None),
            'username': getattr(member, 'username', None),
            'must_change_password': bool(
                getattr(member, 'must_change_password', False)),
            'last_login': (member.last_login.isoformat()
                           if member is not None and member.last_login
                           else None),
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class ProviderAuditLog(db.Model):
    """تدقيق إجراءات المنشأة الحساسة: من فعل ماذا ومتى (بلا أسرار)."""

    __tablename__ = 'provider_audit_logs'

    id = db.Column(db.Integer, primary_key=True)
    owner_user_id = db.Column(
        db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    role = db.Column(db.String(40), nullable=False, default='hospital')
    actor_user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    actor_name = db.Column(db.String(200), default='')
    action = db.Column(db.String(80), nullable=False)
    target_type = db.Column(db.String(60), default='')
    target_id = db.Column(db.Integer)
    detail = db.Column(db.Text, default='')
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    def to_dict(self):
        return {
            'id': self.id, 'action': self.action,
            'actor_user_id': self.actor_user_id,
            'actor_name': self.actor_name or '',
            'target_type': self.target_type or '',
            'target_id': self.target_id,
            'detail': self.detail or '',
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class HospitalSettings(db.Model):
    """ضبط الإسعاف/الطوارئ قبل التفعيل: أولوية ومسار إشعار وتصعيد.

    لا يُفعَّل استقبال الإسعاف/الطوارئ إلا بعد ضبط الأولوية ومسار
    الإشعار — وهو ليس بديلًا عن الطوارئ الرسمية 123 أبدًا.
    """

    __tablename__ = 'hospital_settings'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey('users.id'), nullable=False, unique=True)
    ambulance_enabled = db.Column(db.Boolean, default=False, nullable=False)
    emergency_enabled = db.Column(db.Boolean, default=False, nullable=False)
    # أولويات يقبلها المستشفى كما ضبطها بنفسه: critical/urgent/routine
    priority_levels = db.Column(db.JSON, default=list)
    # مسار الإشعار: reception/manager/both + رقم/ملحوظة داخلية
    notification_path = db.Column(db.String(30), default='')
    notification_note = db.Column(db.Text, default='')
    escalation_minutes = db.Column(db.Integer)
    updated_by_user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow,
        nullable=False)

    def to_dict(self):
        return {
            'ambulance_enabled': bool(self.ambulance_enabled),
            'emergency_enabled': bool(self.emergency_enabled),
            'priority_levels': self.priority_levels or [],
            'notification_path': self.notification_path or '',
            'notification_note': self.notification_note or '',
            'escalation_minutes': self.escalation_minutes,
            'configured': bool(self.priority_levels and self.notification_path),
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


class HospitalRequest(db.Model):
    """طلب استقبال مستشفى منفصل حسب القسم، بحد أدنى من البيانات.

    إسعاف/طوارئ: اسم ورقم تواصل ووصف قصير وأولوية فقط — لا رقم
    قومي ولا عنوان تفصيلي ولا ملف طبي، وليس بديل طوارئ رسمية.
    """

    __tablename__ = 'hospital_requests'

    id = db.Column(db.Integer, primary_key=True)
    hospital_user_id = db.Column(
        db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    request_type = db.Column(db.String(30), nullable=False, index=True)
    patient_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), index=True)
    patient_name = db.Column(db.String(200), nullable=False, default='')
    contact_phone = db.Column(db.String(30), nullable=False, default='')
    priority = db.Column(db.String(20), default='routine')
    description = db.Column(db.Text, default='')
    location_note = db.Column(db.Text, default='')  # وصف مكان عام اختياري
    status = db.Column(db.String(30), nullable=False, default='new', index=True)
    escalation_level = db.Column(db.Integer, default=0, nullable=False)
    rejection_reason = db.Column(db.Text, default='')
    handled_by_user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    department_id = db.Column(db.Integer, index=True)  # Phase 9
    items_snapshot = db.Column(db.JSON, default=list)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow,
        nullable=False)

    def to_dict(self):
        return {
            'id': self.id,
            'hospital_user_id': self.hospital_user_id,
            'department_id': self.department_id,
            'department_label_ar': ('قسم محدد' if self.department_id
                                    else 'غير مصنف'),
            'items_snapshot': self.items_snapshot or [],
            'request_type': self.request_type,
            'patient_user_id': self.patient_user_id,
            'patient_name': self.patient_name or '',
            'contact_phone': self.contact_phone or '',
            'priority': self.priority or 'routine',
            'description': self.description or '',
            'location_note': self.location_note or '',
            'status': self.status,
            'unified_status': unified_status('hospital_request', self.status),
            'escalation_level': self.escalation_level or 0,
            'rejection_reason': self.rejection_reason or '',
            'handled_by_user_id': self.handled_by_user_id,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }



# ── Phase 9: أقسام المستشفى ككيان طلب ─────────────────────────────
HOSPITAL_DEPARTMENT_TYPES = ('pharmacy', 'lab', 'radiology', 'other')
HOSPITAL_DEPARTMENT_LABELS_AR = {
    'pharmacy': 'صيدلية المستشفى', 'lab': 'معمل المستشفى',
    'radiology': 'أشعة المستشفى', 'other': 'قسم آخر'}


class HospitalProviderDepartment(db.Model):
    """قسم طلب تابع لحساب مستشفى معتمد، بقائمة واستقبال مستقلين."""
    __tablename__ = 'hospital_provider_departments'
    id = db.Column(db.Integer, primary_key=True)
    hospital_user_id = db.Column(db.Integer, db.ForeignKey('users.id'),
                                 nullable=False, index=True)
    provider_registration_id = db.Column(db.Integer, index=True)
    department_type = db.Column(db.String(20), nullable=False, index=True)
    name = db.Column(db.String(200), nullable=False, default='')
    accepting_orders = db.Column(db.Boolean, default=True, nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow,
                           onupdate=datetime.utcnow, nullable=False)
    __table_args__ = (db.UniqueConstraint(
        'hospital_user_id', 'department_type', 'name',
        name='uq_hospital_department_name'),)

    def to_dict(self, items=None):
        return {'id': self.id, 'hospital_user_id': self.hospital_user_id,
                'provider_registration_id': self.provider_registration_id,
                'department_type': self.department_type,
                'department_type_label_ar': HOSPITAL_DEPARTMENT_LABELS_AR.get(
                    self.department_type, 'قسم'),
                'name': self.name or '',
                'accepting_orders': bool(self.accepting_orders),
                'is_active': bool(self.is_active),
                'acceptance_mode': 'instant',
                'items': items or []}


class DepartmentCatalogItem(db.Model):
    """عنصر قاموس يعلنه القسم نفسه بسعره/مدته/تحضيره فقط."""
    __tablename__ = 'department_catalog_items'
    id = db.Column(db.Integer, primary_key=True)
    department_id = db.Column(
        db.Integer, db.ForeignKey('hospital_provider_departments.id'),
        nullable=False, index=True)
    catalog_kind = db.Column(db.String(20), nullable=False)
    catalog_item_id = db.Column(db.Integer, nullable=False, index=True)
    name_snapshot = db.Column(db.String(300), default='')
    code_snapshot = db.Column(db.String(100), default='')
    price_egp = db.Column(db.Float)
    duration_minutes = db.Column(db.Integer)
    preparation_note = db.Column(db.Text, default='')
    is_available = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow,
                           onupdate=datetime.utcnow, nullable=False)
    __table_args__ = (db.UniqueConstraint(
        'department_id', 'catalog_item_id',
        name='uq_department_catalog_item'),)

    def to_dict(self):
        return {'id': self.id, 'department_id': self.department_id,
                'catalog_kind': self.catalog_kind,
                'catalog_item_id': self.catalog_item_id,
                'name_snapshot': self.name_snapshot or '',
                'code_snapshot': self.code_snapshot or '',
                'price_egp': self.price_egp,
                'price_label': (f'{self.price_egp:g} جنيه'
                                if self.price_egp is not None
                                else 'السعر يحدد عند الطلب'),
                'duration_minutes': self.duration_minutes,
                'preparation_note': self.preparation_note or '',
                'is_available': bool(self.is_available)}


# ── مرحلة 8: المخزون والفصائل (بنك الدم) ─────────────────────────────
BLOOD_TYPES = ('A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-')
BLOOD_COMPONENTS = (
    'whole_blood', 'red_cells', 'plasma', 'platelets', 'cryoprecipitate')
BLOOD_UNIT_STATUSES = (
    'available', 'reserved', 'dispensed', 'rejected', 'expired',
    'under_testing')


class BloodUnit(db.Model):
    """وحدة دم واحدة برقم كيس فريد لدى صاحب المخزون.

    لا صرف لوحدة منتهية أو محجوزة لطلب آخر، ولا قبول طلب بلا فحص
    توافق مسجل — تشابه الفصيلة وحده لا يكفي أبدًا.
    """

    __tablename__ = 'blood_units'

    id = db.Column(db.Integer, primary_key=True)
    owner_user_id = db.Column(
        db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    bag_number = db.Column(db.String(80), nullable=False)
    blood_type = db.Column(db.String(5), nullable=False)
    component = db.Column(db.String(30), nullable=False, default='whole_blood')
    donation_date = db.Column(db.Date)
    expiry_date = db.Column(db.Date, nullable=False)
    storage_location = db.Column(db.String(200), default='')
    status = db.Column(db.String(20), nullable=False, default='under_testing',
                       index=True)
    reserved_request_id = db.Column(db.Integer, index=True)
    screening_result = db.Column(db.String(30), default='')  # passed/failed
    screened_at = db.Column(db.DateTime)
    screened_by_user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow,
        nullable=False)

    __table_args__ = (
        db.UniqueConstraint('owner_user_id', 'bag_number',
                            name='uq_blood_unit_owner_bag'),
    )

    def is_expired(self, today=None):
        from datetime import date as _date
        return bool(self.expiry_date and self.expiry_date < (today or _date.today()))

    def to_dict(self):
        return {
            'id': self.id, 'bag_number': self.bag_number,
            'blood_type': self.blood_type, 'component': self.component,
            'donation_date': self.donation_date.isoformat()
            if self.donation_date else None,
            'expiry_date': self.expiry_date.isoformat()
            if self.expiry_date else None,
            'storage_location': self.storage_location or '',
            'status': 'expired' if self.is_expired()
            and self.status not in ('dispensed', 'rejected') else self.status,
            'reserved_request_id': self.reserved_request_id,
            'screening_result': self.screening_result or '',
            'screened_at': self.screened_at.isoformat()
            if self.screened_at else None,
            'created_at': self.created_at.isoformat()
            if self.created_at else None,
        }


class BloodCompatibilityCheck(db.Model):
    """فحص توافق وحدة مع طلب: نتيجة ووقت ومن أجراه وبروتوكول معتمد."""

    __tablename__ = 'blood_compatibility_checks'

    id = db.Column(db.Integer, primary_key=True)
    owner_user_id = db.Column(
        db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    blood_request_id = db.Column(db.Integer, nullable=False, index=True)
    blood_unit_id = db.Column(
        db.Integer, db.ForeignKey('blood_units.id'), nullable=False)
    result = db.Column(db.String(20), nullable=False)  # compatible/incompatible
    protocol = db.Column(db.Text, default='')
    performed_by_user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    performed_by_name = db.Column(db.String(200), default='')
    performed_at = db.Column(db.DateTime, default=datetime.utcnow,
                             nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    def to_dict(self):
        return {
            'id': self.id, 'blood_request_id': self.blood_request_id,
            'blood_unit_id': self.blood_unit_id, 'result': self.result,
            'protocol': self.protocol or '',
            'performed_by_user_id': self.performed_by_user_id,
            'performed_by_name': self.performed_by_name or '',
            'performed_at': self.performed_at.isoformat()
            if self.performed_at else None,
        }


class BloodDonationOffer(db.Model):
    """طلب/عرض تبرع من متبرع لبنك محدد — صندوق طلبات المتبرعين.

    خصوصية: لا بيانات اتصال للبنك إلا بموافقة المتبرع الصريحة أو
    بعد ربطه بطلب مقبول؛ قبل ذلك الاسم الأول والفصيلة والمدينة فقط.
    """

    __tablename__ = 'blood_donation_offers'

    id = db.Column(db.Integer, primary_key=True)
    blood_bank_user_id = db.Column(
        db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    donor_user_id = db.Column(
        db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    blood_type = db.Column(db.String(5), nullable=False)
    city = db.Column(db.String(100), default='')
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    available_date = db.Column(db.Date)
    contact_phone = db.Column(db.String(30), default='')
    consent_contact = db.Column(db.Boolean, default=False, nullable=False)
    status = db.Column(db.String(20), nullable=False, default='new')
    linked_request_id = db.Column(db.Integer)
    note = db.Column(db.Text, default='')
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow,
        nullable=False)

    def to_dict(self, donor_name='', include_contact=False, distance_km=None):
        first = (donor_name or '').split(' ')[0] if donor_name else ''
        payload = {
            'id': self.id, 'blood_type': self.blood_type,
            'city': self.city or '',
            'available_date': self.available_date.isoformat()
            if self.available_date else None,
            'status': self.status,
            'consent_contact': bool(self.consent_contact),
            'donor_first_name': first,
            'distance_km': distance_km,
            'created_at': self.created_at.isoformat()
            if self.created_at else None,
        }
        if include_contact:
            payload['donor_name'] = donor_name
            payload['contact_phone'] = self.contact_phone or ''
        return payload


_MODELS = (
    ProviderProfile, ProviderService, ProviderWorkingHours,
    ProviderClosure, ProviderRequestEvent, OrderReceiptLog, ProviderReview,
    ProviderStaffMember, ProviderAuditLog, HospitalSettings, HospitalRequest,
    HospitalProviderDepartment, DepartmentCatalogItem,
    BloodUnit, BloodCompatibilityCheck, BloodDonationOffer,
)
_ensured_engines = set()


# أعمدة أُضيفت بعد إنشاء الجداول في الإنتاج (مرحلة 2): تُضاف ذاتيًا
# بنفس نمط المشروع لأن التطبيق لا يشغّل Alembic عند الإقلاع.
_EXTRA_COLUMNS = {
    'provider_profiles': {
        'service_areas': 'JSON', 'contact_methods': 'JSON',
        'professional_details': 'JSON',
    },
    'provider_services': {'category': "VARCHAR(60) DEFAULT ''",
                          'details': 'JSON',
                          'acceptance_mode': 'VARCHAR(20)'},
    'nursing_service_requests': {
        'requested_nurse_id': 'INTEGER',
        'provider_service_id': 'INTEGER',
        'price_snapshot': 'FLOAT',
    },
    # مرحلة 3 (الطبيب): عيادة وخدمة الحجز، ومدة/خدمة الاستشارة.
    'appointments': {
        'clinic_id': 'VARCHAR(60)',
        'provider_service_id': 'INTEGER',
        'alternative_date': 'TIMESTAMP',
        'alternative_note': 'TEXT',
        'alternative_status': 'VARCHAR(20)',
    },
    'consultations': {
        'duration_minutes': 'INTEGER',
        'provider_service_id': 'INTEGER',
    },
    # مرحلة 7 (الأشعة): أشعة منزلية
    'provider_staff_members': {'department_id': 'INTEGER'},
    'hospital_requests': {'department_id': 'INTEGER',
                          'items_snapshot': 'JSON'},
    'radiology_requests': {
        'home_service': 'BOOLEAN DEFAULT FALSE',
        'home_address': 'TEXT',
    },
}


def _ensure_extra_columns():
    from sqlalchemy import inspect, text
    inspector = inspect(db.engine)
    is_sqlite = db.engine.dialect.name == 'sqlite'
    for table, columns in _EXTRA_COLUMNS.items():
        if not inspector.has_table(table):
            continue
        existing = {c['name'] for c in inspector.get_columns(table)}
        missing = {k: v for k, v in columns.items() if k not in existing}
        if not missing:
            continue
        with db.engine.begin() as conn:
            for name, ddl in missing.items():
                if is_sqlite:
                    sqlite_ddl = ddl.replace('DEFAULT FALSE', 'DEFAULT 0')
                    conn.execute(text(
                        f'ALTER TABLE {table} ADD COLUMN {name} {sqlite_ddl}'))
                else:
                    conn.execute(text(
                        f'ALTER TABLE {table} '
                        f'ADD COLUMN IF NOT EXISTS {name} {ddl}'))


def _ensure_audit_rls():
    """تدقيق الاعتماد الدائم (Phase 2): RLS مفعّل وبلا منح
    anon/authenticated على provider_audit_logs في Postgres —
    الوصول عبر التطبيق الخادمي فقط. إضافي وآمن للتكرار، وفشله
    (أدوار غير موجودة محليًا) لا يكسر الطلبات."""
    if db.engine.dialect.name != 'postgresql':
        return
    from sqlalchemy import text
    statements = (
        'ALTER TABLE public.provider_audit_logs '
        'ENABLE ROW LEVEL SECURITY',
        'REVOKE ALL ON TABLE public.provider_audit_logs FROM anon',
        'REVOKE ALL ON TABLE public.provider_audit_logs '
        'FROM authenticated',
    )
    for statement in statements:
        try:
            with db.engine.begin() as conn:
                conn.execute(text(statement))
        except Exception:
            pass


def _backfill_acceptance_modes():
    from sqlalchemy import text
    try:
        with db.engine.begin() as conn:
            conn.execute(text(
                "UPDATE provider_services SET acceptance_mode = CASE "
                "WHEN role='doctor' THEN 'appointment' "
                "WHEN role='nurse' THEN 'offer' ELSE 'instant' END "
                "WHERE acceptance_mode IS NULL OR acceptance_mode=''"))
            if db.engine.dialect.name == 'postgresql':
                for stmt in (
                    'ALTER TABLE public.order_receipt_log ENABLE ROW LEVEL SECURITY',
                    'REVOKE ALL ON TABLE public.order_receipt_log FROM anon',
                    'REVOKE ALL ON TABLE public.order_receipt_log FROM authenticated',
                    'ALTER TABLE public.hospital_provider_departments ENABLE ROW LEVEL SECURITY',
                    'REVOKE ALL ON TABLE public.hospital_provider_departments FROM anon',
                    'REVOKE ALL ON TABLE public.hospital_provider_departments FROM authenticated',
                    'ALTER TABLE public.department_catalog_items ENABLE ROW LEVEL SECURITY',
                    'REVOKE ALL ON TABLE public.department_catalog_items FROM anon',
                    'REVOKE ALL ON TABLE public.department_catalog_items FROM authenticated'):
                    try: conn.execute(text(stmt))
                    except Exception: pass
    except Exception:
        try: db.session.rollback()
        except Exception: pass


def record_receipt(kind, order_id, provider_user_id, event='received',
                   action=''):
    """Idempotent receipt; caller commits. Never breaks main flow."""
    if not provider_user_id:
        return None
    try:
        ensure_provider_foundation_tables()
        with db.session.begin_nested():
            row = OrderReceiptLog.query.filter_by(
                kind=kind, order_id=order_id,
                provider_user_id=provider_user_id).first()
            if row is None:
                row = OrderReceiptLog(kind=kind, order_id=order_id,
                                      provider_user_id=provider_user_id)
                db.session.add(row)
            now = datetime.utcnow()
            if event == 'opened' and not row.first_opened_at:
                row.first_opened_at = now
            if event == 'acted':
                row.acted_at = now
                row.last_action = (action or '')[:60]
                if not row.first_opened_at:
                    row.first_opened_at = now
            db.session.flush()
            return row
    except Exception:
        try: db.session.rollback()
        except Exception: pass
        return None


def ensure_provider_foundation_tables():
    """إنشاء ذاتي آمن (checkfirst) بنفس نمط المشروع في الإنتاج."""
    try:
        engine_key = id(db.engine)
    except Exception:
        return
    if engine_key in _ensured_engines:
        return
    try:
        for model in _MODELS:
            model.__table__.create(db.engine, checkfirst=True)
        _ensure_extra_columns()
        _ensure_audit_rls()
        _backfill_acceptance_modes()
        _ensured_engines.add(engine_key)
    except Exception:
        try:
            db.session.rollback()
        except Exception:
            pass


def record_request_event(entity_type, entity_id, to_status, changed_by=None,
                         from_status=None, provider_user_id=None,
                         provider_role=None, note=None,
                         unified_from_status=None, unified_to_status=None,
                         reason=None, metadata_json=None):
    """تسجيل تغيير حالة في السجل الموحّد دون commit (المستدعي يلتزم).

    فشل التسجيل لا يكسر العملية الأصلية أبدًا: يُبتلع الخطأ بعد
    rollback لنقطة الحفظ حتى لا تتلوث معاملة الطلب.
    """
    try:
        ensure_provider_foundation_tables()
        # فاعل فعلي + دوره وقت الحدث من الجلسة (تبديل دور المدير
        # يظهر بدور الجهة واسم الشخص، لا «admin» لكل شيء).
        try:
            from flask import g
            session_role = getattr(g, 'current_role', None)
            switched = getattr(g, 'switched_role', None)
        except Exception:
            session_role = switched = None
        if switched:
            provider_role = switched
        elif session_role and changed_by is not None:
            # دور الفاعل الفعلي وقت الحدث، لا نوع جهة الطلب
            provider_role = session_role
        name = actor_name_of(changed_by, provider_role) \
            if changed_by is not None else ''
        with db.session.begin_nested():
            db.session.add(ProviderRequestEvent(
                entity_type=entity_type,
                entity_id=entity_id,
                provider_user_id=provider_user_id,
                provider_role=provider_role,
                from_status=from_status,
                to_status=to_status,
                unified_status=(unified_to_status
                                or unified_status(entity_type, to_status)),
                unified_from_status=unified_from_status,
                reason=(reason or '')[:1000] or None,
                metadata_json=metadata_json,
                changed_by_user_id=getattr(changed_by, 'id', None),
                changed_by_name=name,
                note=(note or '')[:1000],
            ))
    except Exception:
        try:
            db.session.rollback()
        except Exception:
            pass


def booking_block_reason(user_id, role, when, duration_minutes=None):
    """سبب منع حجز في وقت معيّن، أو None إن كان مسموحًا.

    - فترة إغلاق/إجازة تشمل التاريخ → منع دائمًا.
    - إن حدّد المزود ساعات عمل: يجب أن يقع الموعد (وبدايته+مدته)
      داخل يوم مفتوح. إن لم يحدّد ساعات بعد فلا منع من الساعات
      (سلوك قائم: لا نكسر حجزًا لم يعلن صاحبه جدولًا).
    `when` datetime ميلادي كما أرسله العميل.
    """
    if when is None:
        return None
    ensure_provider_foundation_tables()
    day = when.date()
    closure = ProviderClosure.query.filter(
        ProviderClosure.user_id == user_id,
        ProviderClosure.role == role,
        ProviderClosure.start_date <= day,
        ProviderClosure.end_date >= day,
    ).first()
    if closure:
        reason = f' ({closure.reason})' if closure.reason else ''
        return (f'المقدّم في إجازة/إغلاق من {closure.start_date.isoformat()} '
                f'إلى {closure.end_date.isoformat()}{reason}. اختر تاريخًا آخر.')
    hours = ProviderWorkingHours.query.filter_by(
        user_id=user_id, role=role).all()
    if not hours:
        return None
    start_t = when.time()
    end_minutes = when.hour * 60 + when.minute + int(duration_minutes or 0)
    for row in hours:
        if not row.is_open or row.day_of_week != when.weekday():
            continue
        if row.start_time <= start_t and (
                end_minutes <= row.end_time.hour * 60 + row.end_time.minute):
            return None
    return 'الموعد خارج أيام/ساعات العمل المعلنة للمقدّم. اختر وقتًا من الأوقات المتاحة.'
