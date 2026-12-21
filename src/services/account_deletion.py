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

    user.email = f'deleted-{user_id}@deleted.sahty.invalid'
    user.username = f'deleted-{user_id}'
    user.password_hash = generate_password_hash(secrets.token_urlsafe(32))
    user.is_active = False
    if hasattr(user, 'must_change_password'):
        user.must_change_password = False
