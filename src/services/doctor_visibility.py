"""رؤية الطبيب للعامة وقابليته للحجز — مصدر واحد للحقيقة.

القواعد (تدقيق 2026-12-21):
- الطبيب المسجّل ذاتيًا لا يظهر للعامة قبل اعتماد الإدارة
  (is_verified) — سجلّه يُنشأ عند التسجيل لكنه يبقى مخفيًا.
- أطباء الدليل المزروعون من مصادر عامة موثقة (ترخيص DIR-* وبريد
  @sahty.directory) مدرجون للعرض والتواصل فقط: يظهرون في الدليل
  وصفحة الطبيب، لكنهم غير قابلين للحجز أبدًا («تواصل مع العيادة»).
- سجل دور مدير المنصة غير المنشور (ADMIN-ROLE-*) والحسابات
  التجريبية لا تظهر أبدًا.
- الحجز لا يُفتح إلا لطبيب معتمد فعّل بنفسه (أو المدير) جدول
  توفر ورسومًا معلنة — بلا جدول أو بلا رسوم: «تواصل مع العيادة».
"""
from sqlalchemy import or_

from src.models.doctor import Doctor, DoctorAvailability

DEMO_DOCTOR_PHONES = {'01012345678'}
DEMO_EMAIL_DOMAINS = ('@sahty.app', '@sehaty.com', '@example.com')

CONTACT_CLINIC_MESSAGE = (
    'الحجز الإلكتروني غير متاح لهذا الطبيب حاليًا — '
    'تواصل مع العيادة مباشرة للحجز.')


def is_demo_doctor(doctor):
    email = (doctor.email or '').strip().lower()
    return ((doctor.phone or '').strip() in DEMO_DOCTOR_PHONES
            or email.endswith(DEMO_EMAIL_DOMAINS))


def is_directory_doctor(doctor):
    """طبيب دليل مزروع للعرض فقط (لا حساب حقيقي ولا حجز)."""
    return ((doctor.license_number or '').startswith('DIR-')
            and (doctor.email or '').strip().lower()
            .endswith('@sahty.directory'))


def is_unpublished_admin_role(doctor):
    return (doctor.license_number or '').startswith('ADMIN-ROLE-')


def is_public_doctor(doctor):
    """يظهر في الدليل العام وصفحة الطبيب وsitemap."""
    if doctor is None or not doctor.is_active:
        return False
    if is_demo_doctor(doctor) or is_unpublished_admin_role(doctor):
        return False
    try:
        from src.services.account_deletion import pending_deletion
        if doctor.user_id and pending_deletion(doctor.user_id):
            return False
    except Exception:
        pass
    if is_directory_doctor(doctor):
        return True
    if not doctor.is_verified:
        return False
    # سجل اعتماد قائم غير معتمد يمنع الظهور/الحجز ولو is_verified
    # قديمًا — لا استقبال قبل approved. بلا سجل: قدماء يعملون.
    try:
        from src.services.provider_approval import approval_state
        approved, _reason, reg = approval_state(doctor.user_id, 'doctor')
        if reg is not None and not approved:
            return False
    except Exception:
        pass
    return True


def public_doctors_query():
    """استعلام الأطباء الظاهرين للعامة فقط."""
    query = Doctor.query.filter_by(is_active=True)
    query = query.filter(~Doctor.license_number.like('ADMIN-ROLE-%'))
    query = query.filter(~Doctor.phone.in_(DEMO_DOCTOR_PHONES))
    for domain in DEMO_EMAIL_DOMAINS:
        query = query.filter(~Doctor.email.ilike(f'%{domain}'))
    # معتمد من الإدارة، أو طبيب دليل مزروع (DIR-* + بريد الدليل معًا
    # حتى لا ينتحل مسجّل ذاتي صفة الدليل بأحدهما وحده).
    # حساب في انتظار الحذف: مخفي من النشر فورًا حتى الاستعادة
    try:
        from src.models.protection import (
            AccountDeletionRequest, ensure_protection_tables)
        ensure_protection_tables()
        pending_ids = [r.user_id for r in AccountDeletionRequest.query.filter(
            AccountDeletionRequest.status.in_(('pending', 'purging'))).all()]
        if pending_ids:
            query = query.filter(~Doctor.user_id.in_(pending_ids))
    except Exception:
        from src.models.user import db
        db.session.rollback()
    # سجل اعتماد طبيب قائم غير معتمد: مخفي ولو is_verified قديمًا.
    try:
        from src.models.provider import ProviderRegistration
        blocked_ids = [r.user_id for r in ProviderRegistration.query.filter(
            ProviderRegistration.provider_type == 'doctor',
            ProviderRegistration.status != 'approved').all()]
        if blocked_ids:
            query = query.filter(~Doctor.user_id.in_(blocked_ids))
    except Exception:
        from src.models.user import db
        db.session.rollback()
    query = query.filter(or_(
        Doctor.is_verified.is_(True),
        (Doctor.license_number.like('DIR-%'))
        & (Doctor.email.ilike('%@sahty.directory')),
    ))
    return query


def _ensure_foundation_tables():
    try:
        from src.models.provider_foundation import (
            ensure_provider_foundation_tables)
        ensure_provider_foundation_tables()
    except Exception:
        pass


def has_availability_schedule(doctor):
    """جدول توفر مفعّل: أيام الطبيب أو ساعات العمل أو ساعات عيادة."""
    if DoctorAvailability.query.filter_by(
            doctor_id=doctor.id, is_available=True).first():
        return True
    _ensure_foundation_tables()
    try:
        from src.models.provider_foundation import ProviderWorkingHours
        if ProviderWorkingHours.query.filter_by(
                user_id=doctor.user_id, role='doctor',
                is_open=True).first():
            return True
    except Exception:
        pass
    for clinic in doctor.clinic_locations or []:
        if not isinstance(clinic, dict) or not clinic.get('is_active', True):
            continue
        for row in clinic.get('working_hours') or []:
            if isinstance(row, dict) and row.get('is_open'):
                return True
    return False


def has_enabled_fee(doctor, service=None):
    """رسوم معلنة مفعّلة: أجر الكشف أو سعر الخدمة المختارة/المفعّلة."""
    if doctor.consultation_fee is not None:
        return True
    if service is not None:
        return service.price is not None
    _ensure_foundation_tables()
    try:
        from src.models.provider_foundation import ProviderService
        return ProviderService.query.filter(
            ProviderService.user_id == doctor.user_id,
            ProviderService.role == 'doctor',
            ProviderService.is_active.is_(True),
            ProviderService.price.isnot(None),
        ).first() is not None
    except Exception:
        return False


def is_bookable_doctor(doctor):
    """قابل للحجز الإلكتروني: معتمد + جدول توفر + رسوم مفعّلة."""
    if not is_public_doctor(doctor) or is_directory_doctor(doctor):
        return False
    if not doctor.is_verified:
        return False
    return has_availability_schedule(doctor) and has_enabled_fee(doctor)
