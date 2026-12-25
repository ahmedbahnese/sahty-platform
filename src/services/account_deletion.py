"""حذف الحساب بإخفاء الهوية — مصدر واحد لمسارَي الحذف الذاتي
وحذف المدير العام.

يُلغي فورًا: رمز QR الطبي (أي كارت مطبوع يبطل)، اشتراكات Push،
الجلسات، والهوية المهنية من النشر والطلبات (طبيب/تمريض/منشأة:
الاسم والترخيص والعيادة والخدمات والساعات تُخفى أو تُعطَّل).

الحد الصريح: السجلات الطبية والطلبات والمواعيد المرتبطة بطرف
آخر لا تُحذف — تبقى من دون بيانات تعريفية لصاحب الحساب، حفاظًا
على سلامة بيانات الطرف الآخر والسجل الطبي.
"""
import secrets
from datetime import datetime

from werkzeug.security import generate_password_hash

from src.models.user import db, UserSession

DELETION_LIMIT_NOTE = (
    'حُذف الحساب وأُخفيت هوية صاحبه، وأُلغي رمز QR واشتراكات '
    'الإشعارات. السجلات الطبية والطلبات المرتبطة بطرف آخر تبقى '
    'من دون بيانات تعريفية، حفاظًا على سلامة بيانات الطرف الآخر.')


def _revoke_emergency_qr(patient):
    if patient is None:
        return
    try:
        from src.models.emergency import EmergencyShareToken
        from src.services.emergency_share import ensure_share_table
        ensure_share_table()
        row = EmergencyShareToken.query.filter_by(
            patient_id=patient.id).first()
        if row is not None:
            # رفع النسخة + الإلغاء: الرمز المطبوع يبطل فورًا ولا يعود.
            from src.services.emergency_share import derive_token, token_hash
            row.version += 1
            row.token_hash = token_hash(derive_token(patient.id, row.version))
            row.revoked_at = datetime.utcnow()
    except Exception:
        # جدول الرموز قد لا يوجد بعد في قاعدة لم تُستخدم فيها الميزة.
        db.session.rollback()
        raise


def anonymize_account(user):
    """إخفاء هوية الحساب وإلغاء وصوله ونشره. لا commit هنا —
    المستدعي يضيف سجل التدقيق ثم يحفظ مرة واحدة."""
    from src.models.admin import Admin
    from src.models.doctor import Doctor
    from src.models.patient import Patient
    from src.models.professional import (
        NurseProfile, ProfessionalRoleRequest, UserRole)
    from src.models.provider import ProviderRegistration
    from src.models.push_subscription import PushSubscription

    user_id = user.id
    UserSession.query.filter_by(user_id=user_id).delete()
    PushSubscription.query.filter_by(user_id=user_id).delete()
    # لا تنبيهات أدوية بعد حذف الحساب.
    from src.models.medication_reminder import (
        MedicationReminderEvent, ensure_medication_reminder_tables)
    ensure_medication_reminder_tables()
    MedicationReminderEvent.query.filter_by(user_id=user_id).update(
        {'status': 'cancelled'}, synchronize_session=False)

    patient = Patient.query.filter_by(user_id=user_id).first()
    if patient:
        _revoke_emergency_qr(patient)
        patient.first_name = 'حساب'
        patient.last_name = 'محذوف'
        patient.email = ''
        patient.phone = ''
        patient.national_id = f'deleted-{user_id}'
        patient.address = ''
        patient.emergency_contact_name = ''
        patient.emergency_contact_phone = ''

    doctor = Doctor.query.filter_by(user_id=user_id).first()
    if doctor:
        doctor.first_name = 'حساب'
        doctor.last_name = 'محذوف'
        doctor.email = ''
        doctor.phone = ''
        doctor.license_number = f'DELETED-{user_id}'
        doctor.clinic_name = None
        doctor.clinic_address = None
        doctor.clinic_locations = []
        doctor.profile_image_url = None
        doctor.hospital_affiliation = None
        doctor.consultation_fee = None
        doctor.available_for_telemedicine = False
        doctor.is_active = False
        doctor.is_verified = False

    nurse = NurseProfile.query.filter_by(user_id=user_id).first()
    if nurse:
        nurse.full_name = 'حساب محذوف'
        nurse.license_number = f'DELETED-{user_id}'
        nurse.credentials = {}
        nurse.availability = {}
        nurse.is_active = False

    # كل سجلات المنشآت (قد يملك المدير سجلًا لكل دور) لا الأول فقط.
    for provider in ProviderRegistration.query.filter_by(
            user_id=user_id).all():
        provider.legal_name = 'حساب محذوف'
        provider.license_number = f'DELETED-{user_id}-{provider.provider_type}'
        provider.phone = ''
        provider.address = ''
        provider.city = ''
        provider.latitude = None
        provider.longitude = None
        provider.location_accuracy_m = None
        provider.details = {}
        provider.status = 'rejected'
        provider.review_note = None

    admin = Admin.query.filter_by(user_id=user_id).first()
    if admin:
        admin.first_name = 'حساب'
        admin.last_name = 'محذوف'
        admin.email = ''
        admin.phone = ''
        admin.is_active = False
        admin.is_super_admin = False

    # الملف المهني الموحد وخدماته وساعاته: إخفاء وتعطيل من النشر.
    try:
        from src.models.provider_foundation import (
            ProviderProfile, ProviderService, ProviderWorkingHours,
            ensure_provider_foundation_tables)
        ensure_provider_foundation_tables()
        for profile in ProviderProfile.query.filter_by(
                user_id=user_id).all():
            profile.display_name = 'حساب محذوف'
            profile.description = ''
            profile.image_url = None
            profile.address = ''
            profile.city = ''
            profile.latitude = None
            profile.longitude = None
            profile.location_accuracy_m = None
            profile.phones = []
            profile.service_areas = []
            profile.contact_methods = {}
            profile.professional_details = {}
        ProviderService.query.filter_by(user_id=user_id).update(
            {'is_active': False}, synchronize_session=False)
        ProviderWorkingHours.query.filter_by(user_id=user_id).update(
            {'is_open': False}, synchronize_session=False)
    except Exception:
        db.session.rollback()
        raise

    for user_role in UserRole.query.filter_by(user_id=user_id).all():
        user_role.status = 'REJECTED'
        user_role.activated_at = None
    for role_request in ProfessionalRoleRequest.query.filter_by(
            user_id=user_id).all():
        role_request.credentials = {}
        role_request.documents = {}

    # OrderFlow: مسودة/موقع/مفاتيح تكرار شخصية تُحذف، ولقطات عناوين
    # طلبات المريض تُفرَّغ؛ سجلات سعر/إشعار/تدقيق بلا بيانات شخصية تبقى
    try:
        from src.models.order_flow import (
            OrderDraft, OrderIdempotencyKey, UserSavedLocation,
            ensure_order_flow_tables)
        ensure_order_flow_tables()
        OrderDraft.query.filter_by(user_id=user_id).delete()
        UserSavedLocation.query.filter_by(user_id=user_id).delete()
        OrderIdempotencyKey.query.filter_by(user_id=user_id).delete()
        if patient:
            from src.models.lab_radiology import (
                LabRequest, RadiologyRequest)
            from src.models.medication import PharmacyOrder
            for _model in (LabRequest, RadiologyRequest, PharmacyOrder):
                _model.query.filter_by(patient_id=patient.id).update(
                    {'address_snapshot_json': None},
                    synchronize_session=False)
        # home_care: عنوان/وصف طلباتي يُفرَّغ، عروضي المعلقة تُسحب
        # وتُفرَّغ ملاحظاتها — سجل وصول/عروض بلا بيانات طبية يبقى
        # للتدقيق ولا يعطّل purge (SET NULL عند حذف المستخدم).
        from src.models.home_care import (
            OrderOffer, ProviderCoverage, ensure_home_care_tables)
        from src.models.professional import NursingServiceRequest
        ensure_home_care_tables()
        NursingServiceRequest.query.filter_by(
            patient_id=user_id).update(
                {'address_snapshot_json': None, 'address': '',
                 'description': None,
                 # مرحلة 2: تقرير/تغيير/مستلمو توزيع بلا بقاء شخصي
                 'visit_report_json': None,
                 'patient_price_note': None,
                 'change_request_json': None,
                 'dispatch_recipients_json': None,
                 'governorate': None, 'city': None},
                synchronize_session=False)
        # تغطية هندسية: تعطيل وتفريغ مركز — FK SET NULL عند
        # purge فلا يعطّل pending/purging/purged
        ProviderCoverage.query.filter_by(
            provider_user_id=user_id).update(
                {'is_active': False, 'center_lat': None,
                 'center_lng': None, 'radius_km': None},
                synchronize_session=False)
        for offer in OrderOffer.query.filter_by(
                provider_user_id=user_id, status='pending').all():
            offer.status = 'withdrawn'
            offer.note = None
            offer.decision_reason = 'حُذف حساب المقدم'
    except Exception:
        db.session.rollback()
        raise

    user.email = f'deleted-{user_id}@deleted.sahty.invalid'
    user.username = f'deleted-{user_id}'
    user.password_hash = generate_password_hash(secrets.token_urlsafe(32))
    user.is_active = False
    if hasattr(user, 'must_change_password'):
        user.must_change_password = False


# ── حذف بمهلة 30 يومًا (سياسة أحمد) ─────────────────────────────
DELETION_GRACE_DAYS = 30


def pending_deletion(user_id):
    """طلب حذف معلق/جارٍ إن وجد — الداشبورد والخدمات تقف فورًا."""
    try:
        from src.models.protection import (
            AccountDeletionRequest, ensure_protection_tables)
        ensure_protection_tables()
        return AccountDeletionRequest.query.filter(
            AccountDeletionRequest.user_id == user_id,
            AccountDeletionRequest.status.in_(
                ('pending', 'purging'))).first()
    except Exception:
        db.session.rollback()
        return None


def request_account_deletion(user):
    """تسجيل pending وإيقاف فوري مع سماح دخول للاستعادة فقط."""
    from datetime import timedelta
    from src.models.protection import (
        AccountDeletionRequest, ensure_protection_tables)
    ensure_protection_tables()
    row = AccountDeletionRequest.query.filter_by(user_id=user.id).first()
    now = datetime.utcnow()
    if row is None:
        row = AccountDeletionRequest(user_id=user.id)
        db.session.add(row)
    row.status = 'pending'
    row.requested_at = now
    row.purge_after = now + timedelta(days=DELETION_GRACE_DAYS)
    row.restored_at = None
    row.purged_at = None
    row.deletion_attempts = 0
    row.last_error = None
    row.purging_step = None
    # إيقاف فوري قابل للعكس: QR مؤقتًا وPush تُحذف (تُعاد بالاشتراك)
    try:
        from src.models.patient import Patient
        from src.models.push_subscription import PushSubscription
        PushSubscription.query.filter_by(user_id=user.id).delete()
        from src.models.medication_reminder import (
            MedicationReminderEvent, ensure_medication_reminder_tables)
        ensure_medication_reminder_tables()
        MedicationReminderEvent.query.filter(
            MedicationReminderEvent.user_id == user.id,
            MedicationReminderEvent.status.in_(('pending', 'failed')),
        ).update({'status': 'cancelled'}, synchronize_session=False)
        patient = Patient.query.filter_by(user_id=user.id).first()
        if patient:
            from src.models.emergency import EmergencyShareToken
            from src.services.emergency_share import ensure_share_table
            ensure_share_table()
            token_row = EmergencyShareToken.query.filter_by(
                patient_id=patient.id).first()
            if token_row is not None and token_row.revoked_at is None:
                token_row.revoked_at = now
    except Exception:
        db.session.rollback()
        raise
    return row


def restore_account(user):
    """إلغاء الطلب وإعادة كل شيء كما كان — لم يُحذف شيء بعد."""
    row = pending_deletion(user.id)
    if row is None or row.status != 'pending':
        return None
    row.status = 'restored'
    row.restored_at = datetime.utcnow()
    row.purging_step = None
    row.last_error = None
    # QR يعود كما كان (نفس الرمز المطبوع) ما لم يُلغَ لسبب آخر قبل الطلب
    try:
        from src.models.emergency import EmergencyShareToken
        from src.models.patient import Patient
        patient = Patient.query.filter_by(user_id=user.id).first()
        if patient:
            token_row = EmergencyShareToken.query.filter_by(
                patient_id=patient.id).first()
            if token_row is not None and row.requested_at and \
                    token_row.revoked_at and \
                    token_row.revoked_at >= row.requested_at:
                token_row.revoked_at = None
    except Exception:
        db.session.rollback()
    return row
