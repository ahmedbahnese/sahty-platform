"""مصدر الحقيقة الواحد لحالة مقدّم الخدمة (Phase 2).

``provider_status_effective(user_id, provider_type)`` هي الدالة
الوحيدة التي تجيب عن: معتمد؟ ظاهر؟ يستقبل طلبات؟ ولماذا — لكل
الأنواع السبعة (طبيب، ممرض، صيدلية، معمل، أشعة، مستشفى، بنك دم)،
بسبب عربي واحد وكود سبب ثابت. القوائم العامة و``eligible_provider``
وإنشاء الطلبات وصفحة المزود/شارة الظهور والأدمن كلها تقرأ منها،
فلا يختلف سبب في مكان عن مكان.

بوابة الكتابة واحدة أيضًا: كل تغيير حالة اعتماد/ظهور/استقبال يمر
بدوال هذا الملف (``apply_provider_decision`` /
``set_accepting_orders`` / ``set_admin_role_published`` /
``transition_provider_to_pending``)، وكل قرار اعتماد وفتح/تحميل/رفع
مستند اعتماد يُدقَّق دائمًا في ``provider_audit_logs`` القائم
(من/متى/ماذا/نتيجة — بلا محتوى طبي وبلا حذف 24 ساعة؛ حذف
``audit_logs`` الإداري لا يمس هذا السجل).

قواعد محفوظة من المراحل السابقة:
- ``published`` يبقى متزامنًا للقراء القدماء وليس شرطًا مستقلًا؛
  سجل دور مدير المنصة غير المنشور وحده مخفي دائمًا.
- طبيب الدليل (DIR-* + بريد الدليل) ظاهر للتواصل فقط:
  ``visible=True`` و``approved=False`` و``accepting_orders=False``.
- المعتمدون القدماء بلا مستندات يعملون كما هم (تنبيه أدمن فقط).
- ``more_information`` يبقى الاسم الداخلي، وتسميته العربية الواحدة
  «مطلوب استكمال / إعادة رفع».
- موقوف الاستقبال لا يظهر في قوائم الطلب (سلوك Phase 1) وسببه واحد.
"""
import json
from datetime import datetime

PROVIDER_STATUS_TYPES = (
    'doctor', 'nurse', 'pharmacy', 'lab', 'radiology_center',
    'hospital', 'blood_bank',
)
_PROVIDER_TYPE_ALIASES = {
    'radiology': 'radiology_center',
    'laboratory': 'lab',
}
# تسمية عربية واحدة لكل حالة اعتماد داخلية — more_information داخليًا
# فقط، وما يراه الإنسان دائمًا «مطلوب استكمال / إعادة رفع».
APPROVAL_STATUS_LABELS_AR = {
    'pending': 'قيد مراجعة الإدارة',
    'approved': 'معتمد',
    'rejected': 'مرفوض',
    'more_information': 'مطلوب استكمال / إعادة رفع',
}
_DEMO_EMAIL_DOMAINS = ('@sahty.app', '@saheaty.app', '@sehaty.com', '@example.com')
_DEMO_DOCTOR_PHONES = {'01012345678'}


class ProviderStatusError(Exception):
    """خطأ بوابة حالة برسالة عربية وكود HTTP."""

    def __init__(self, message, status=400, missing=None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.missing = missing or []


def normalize_provider_type(provider_type):
    value = str(provider_type or '').strip()
    return _PROVIDER_TYPE_ALIASES.get(value, value)


def _registration(user_id, provider_type):
    from src.models.provider import ProviderRegistration
    return ProviderRegistration.query.filter_by(
        user_id=user_id, provider_type=provider_type).first()


def approval_state(user_id, provider_type):
    """(approved, reason_ar, registration) — الاعتماد من سجل الجهة
    إن وُجد؛ وإن لم يوجد (قدماء) فمن علم الدور الأصلي:
    طبيب is_verified، ممرض NurseProfile.is_active، غيرهما لا اعتماد."""
    provider_type = normalize_provider_type(provider_type)
    reg = _registration(user_id, provider_type)
    if reg is not None:
        if reg.status == 'approved':
            return True, 'معتمد من إدارة المنصة', reg
        reasons = {
            'pending': 'طلب الاعتماد قيد مراجعة الإدارة',
            'more_information': (
                'مطلوب استكمال / إعادة رفع مستندات الاعتماد'),
            'rejected': 'طلب الاعتماد مرفوض من الإدارة',
        }
        return False, reasons.get(
            reg.status, 'غير معتمد من إدارة المنصة بعد'), reg
    if provider_type == 'doctor':
        from src.models.doctor import Doctor
        doc = Doctor.query.filter_by(user_id=user_id).first()
        if doc and doc.is_verified and doc.is_active:
            return True, 'معتمد من إدارة المنصة', None
        return False, 'غير معتمد من إدارة المنصة بعد', None
    if provider_type == 'nurse':
        from src.models.professional import NurseProfile
        nurse = NurseProfile.query.filter_by(user_id=user_id).first()
        if nurse and nurse.is_active:
            return True, 'معتمد من إدارة المنصة', None
        return False, 'غير معتمد من إدارة المنصة بعد', None
    return False, 'لا يوجد سجل اعتماد لهذا المقدّم', None


def is_approved_provider(user_id, provider_type):
    return approval_state(user_id, provider_type)[0]


def _accepting_flag(user_id, provider_type, reg, nurse):
    """علم إيقاف الاستقبال الصريح إن وُجد: سجل الاعتماد أولًا، ثم
    credentials الممرض، ثم الملف المهني (طبيب قديم بلا سجل اعتماد).
    None = لم يُضبط (يستقبل إن كان معتمدًا ظاهرًا)."""
    details = reg.details if reg is not None and isinstance(
        reg.details, dict) else {}
    if isinstance(details.get('accepting_orders'), bool):
        return details['accepting_orders']
    creds = nurse.credentials if nurse is not None and isinstance(
        nurse.credentials, dict) else {}
    if isinstance(creds.get('accepting_orders'), bool):
        return creds['accepting_orders']
    try:
        from src.models.provider_foundation import (
            ProviderProfile, ensure_provider_foundation_tables)
        ensure_provider_foundation_tables()
        profile = ProviderProfile.query.filter_by(
            user_id=user_id, role=provider_type).first()
        prof = profile.professional_details if profile is not None \
            and isinstance(profile.professional_details, dict) else {}
        if isinstance(prof.get('accepting_orders'), bool):
            return prof['accepting_orders']
    except Exception:
        from src.models.user import db
        db.session.rollback()
    return None


def provider_status_effective(user_id, provider_type):
    """الحالة الفعلية الواحدة لمقدّم: approved/visible/accepting_orders
    + reason_ar واحد + reason_code ثابت (+ published/status للتوافق)."""
    provider_type = normalize_provider_type(provider_type)
    from src.models.user import User, db

    def result(approved, visible, accepting, reason_ar, reason_code,
               published=False, status=None):
        return {
            'provider_type': provider_type,
            'approved': bool(approved),
            'visible': bool(visible),
            'accepting_orders': bool(accepting),
            'reason_ar': reason_ar,
            'reason_code': reason_code,
            'published': bool(published),
            'status': status,
            'status_label_ar': APPROVAL_STATUS_LABELS_AR.get(status),
        }

    if provider_type not in PROVIDER_STATUS_TYPES:
        return result(False, False, False,
                      'نوع مقدّم الخدمة غير معروف',
                      'unknown_provider_type')
    try:
        user_id = int(user_id)
    except (TypeError, ValueError):
        return result(False, False, False,
                      'لا يوجد سجل لهذا المقدّم بعد', 'no_record')

    reg = _registration(user_id, provider_type)
    details = reg.details if reg is not None and isinstance(
        reg.details, dict) else {}
    raw_status = reg.status if reg is not None else None
    approved, approval_reason, _reg = approval_state(
        user_id, provider_type)
    owner = db.session.get(User, user_id)

    doctor = nurse = None
    if provider_type == 'doctor':
        from src.models.doctor import Doctor
        doctor = Doctor.query.filter_by(user_id=user_id).first()
        if doctor is None:
            return result(False, False, False,
                          'لا يوجد سجل طبيب لهذا الحساب بعد',
                          'no_record', status=raw_status)
        published = not (doctor.license_number or '').startswith(
            'ADMIN-ROLE-')
        # طبيب الدليل: ظاهر للتواصل فقط، لا اعتماد ولا حجز/طلب.
        if (doctor.license_number or '').startswith('DIR-') and (
                doctor.email or '').strip().lower().endswith(
                    '@sahty.directory'):
            if not doctor.is_active:
                return result(False, False, False,
                              'سجل الطبيب غير نشط', 'record_inactive',
                              published=published, status=raw_status)
            return result(
                False, True, False,
                'ظاهر في الدليل للتواصل فقط — الحجز الإلكتروني '
                'غير متاح لهذا الطبيب',
                'directory_contact_only',
                published=published, status=raw_status)
    elif provider_type == 'nurse':
        from src.models.professional import NurseProfile
        nurse = NurseProfile.query.filter_by(user_id=user_id).first()
        if nurse is None:
            return result(False, False, False,
                          'لا يوجد سجل تمريض لهذا الحساب بعد',
                          'no_record', status=raw_status)
        creds = nurse.credentials if isinstance(
            nurse.credentials, dict) else {}
        published = bool(creds.get('published', approved))
    else:
        if reg is None:
            return result(False, False, False, approval_reason,
                          'no_registration', status=None)
        published = bool(details.get('published', approved))

    # الاعتماد الفعلي يشمل سلامة سجل الدور نفسه (طبيب/ممرض).
    record_ok = True
    if doctor is not None:
        record_ok = bool(doctor.is_active and doctor.is_verified)
    elif nurse is not None:
        record_ok = bool(nurse.is_active)
    effective_approved = bool(approved and record_ok)

    if owner is None or not owner.is_active:
        return result(effective_approved, False, False,
                      'الحساب غير نشط — فعّل حسابك أولًا',
                      'account_inactive',
                      published=published, status=raw_status)
    # سجل دور مدير المنصة غير المنشور: يعمل داخليًا ولا يظهر أبدًا.
    creds = nurse.credentials if nurse is not None and isinstance(
        nurse.credentials, dict) else {}
    if (details.get('admin_role_account')
            and not details.get('published')) or (
            creds.get('admin_role_account')
            and not creds.get('published')) or (
            doctor is not None and (doctor.license_number or '')
            .startswith('ADMIN-ROLE-')):
        return result(effective_approved, False, False,
                      'سجل دور مدير المنصة غير منشور للعامة',
                      'admin_role_unpublished',
                      published=published, status=raw_status)
    email = (owner.email or '').strip().lower()
    name = ''
    if reg is not None:
        name = reg.legal_name or ''
    elif nurse is not None:
        name = nurse.full_name or ''
    if email.endswith(_DEMO_EMAIL_DOMAINS) or (
            doctor is not None and (
                (doctor.phone or '').strip() in _DEMO_DOCTOR_PHONES
                or (doctor.email or '').strip().lower().endswith(
                    _DEMO_EMAIL_DOMAINS))) or (
            'تجريبي' in name or 'demo' in name.lower()):
        return result(effective_approved, False, False,
                      'حساب تجريبي/داخلي لا يظهر للعامة',
                      'demo_account',
                      published=published, status=raw_status)
    try:
        from src.services.account_deletion import pending_deletion
        if pending_deletion(user_id):
            return result(effective_approved, False, False,
                          'الحساب في انتظار الحذف — مخفي من النشر',
                          'pending_deletion',
                          published=published, status=raw_status)
    except Exception:
        pass
    if not approved:
        code = {
            'pending': 'approval_pending',
            'more_information': 'more_information',
            'rejected': 'approval_rejected',
        }.get(raw_status, 'not_approved')
        return result(False, False, False, approval_reason, code,
                      published=published, status=raw_status)
    if not record_ok:
        return result(False, False, False,
                      'سجل المقدّم غير نشط أو غير موثّق بعد — '
                      'راجع إدارة المنصة',
                      'record_inactive',
                      published=published, status=raw_status)
    if _accepting_flag(user_id, provider_type, reg, nurse) is False:
        return result(True, False, False,
                      'معتمد لكن موقوف استقبال الطلبات حاليًا',
                      'accepting_stopped',
                      published=published, status=raw_status)
    reason = ('ظاهر للمرضى في البحث والحجز'
              if provider_type == 'doctor'
              else 'ظاهر للمرضى في البحث والطلبات')
    return result(True, True, True, reason, 'visible_accepting',
                  published=published, status=raw_status)


def provider_visibility(user_id, provider_type):
    """شارة الظهور لكل الأنواع — نفس مصدر الحقيقة حرفيًا."""
    return provider_status_effective(user_id, provider_type)


def nurse_visibility(user_id):
    return provider_status_effective(user_id, 'nurse')


def is_public_nurse(nurse):
    """نفس بوابة الأطباء: ظاهر فعليًا من مصدر الحقيقة الواحد."""
    if nurse is None:
        return False
    return provider_status_effective(
        nurse.user_id, 'nurse')['visible']


# ── التدقيق الدائم ───────────────────────────────────────────────────
# provider_audit_logs القائم: لا حذف 24 ساعة له (الحذف يخص
# audit_logs الإداري وحده)، والتفاصيل بلا محتوى طبي/مستند.

_AUDIT_FORBIDDEN_KEYS = {
    'note', 'review_note', 'content', 'filename', 'original_filename',
    'storage_key', 'url', 'password', 'license_number',
    'national_id',
}


def audit_provider_event(actor, owner_user_id, provider_type, action,
                         result='success', target_type='',
                         target_id=None, detail=None):
    """سجل تدقيق دائم: من/متى/ماذا/نتيجة. بلا commit — المستدعي يلتزم
    مع العملية نفسها فلا يُدقَّق نجاح لم يحدث ولا ينجح قرار بلا تدقيق."""
    from src.models.provider_foundation import (
        ProviderAuditLog, actor_name_of, actor_role_label_ar,
        ensure_provider_foundation_tables)
    from src.models.user import db
    ensure_provider_foundation_tables()
    safe = {}
    if isinstance(detail, dict):
        safe = {k: v for k, v in detail.items()
                if k not in _AUDIT_FORBIDDEN_KEYS}
    safe['result'] = result
    try:
        from flask import g
        actor_role = getattr(g, 'switched_role', None) or getattr(
            g, 'current_role', None) or getattr(
                actor, 'user_type', None)
    except Exception:
        actor_role = getattr(actor, 'user_type', None)
    safe['actor_role'] = actor_role
    safe['actor_role_label_ar'] = actor_role_label_ar(actor_role)
    row = ProviderAuditLog(
        owner_user_id=owner_user_id,
        role=normalize_provider_type(provider_type),
        actor_user_id=getattr(actor, 'id', None),
        actor_name=actor_name_of(actor, actor_role) if actor else '',
        action=str(action)[:80],
        target_type=str(target_type or '')[:60],
        target_id=target_id,
        detail=json.dumps(safe, ensure_ascii=False)[:1000],
    )
    db.session.add(row)
    return row


def sync_published(user_id, provider_type, approved):
    """مزامنة published مع الاعتماد — يبقى الحقل ولا يعود شرطًا.

    سجل دور المدير غير المنشور لا يُمسّ: نشره قرار صريح منفصل
    (``/auth/role-profile/publish``) كما عند الأطباء.
    بلا commit — المستدعي يلتزم.
    """
    provider_type = normalize_provider_type(provider_type)
    reg = _registration(user_id, provider_type)
    if reg is not None:
        details = dict(reg.details) if isinstance(reg.details, dict) else {}
        if not details.get('admin_role_account'):
            details['published'] = bool(approved)
            reg.details = details
    if provider_type == 'nurse':
        from src.models.professional import NurseProfile
        nurse = NurseProfile.query.filter_by(user_id=user_id).first()
        if nurse is not None:
            creds = dict(nurse.credentials) \
                if isinstance(nurse.credentials, dict) else {}
            if not creds.get('admin_role_account'):
                creds['published'] = bool(approved)
                nurse.credentials = creds


def backfill_published():
    """backfill مرة واحدة: published = الاعتماد لكل القدماء.

    إضافي وقابل للتكرار (idempotent) ولا يمس سجلات دور المدير.
    يلتزم بنفسه؛ فشله لا يكسر الطلبات (المستدعي يبتلع).
    """
    from src.models.professional import NurseProfile
    from src.models.provider import ProviderRegistration
    from src.models.user import db
    changed = 0
    for reg in ProviderRegistration.query.all():
        details = reg.details if isinstance(reg.details, dict) else {}
        if details.get('admin_role_account'):
            continue
        want = reg.status == 'approved'
        if details.get('published') is not want:
            details = dict(details)
            details['published'] = want
            reg.details = details
            changed += 1
    for nurse in NurseProfile.query.all():
        creds = nurse.credentials if isinstance(nurse.credentials, dict) \
            else {}
        if creds.get('admin_role_account'):
            continue
        approved, _reason, _reg = approval_state(nurse.user_id, 'nurse')
        want = bool(approved and nurse.is_active)
        if creds.get('published') is not want:
            creds = dict(creds)
            creds['published'] = want
            nurse.credentials = creds
            changed += 1
    if changed:
        db.session.commit()
    return changed


# ── بوابة الكتابة الواحدة ────────────────────────────────────────────

_DECISIONS = ('approved', 'rejected', 'more_information', 'pending')
_ROLE_REQUEST_STATUS = {
    'approved': 'APPROVED', 'rejected': 'REJECTED',
    'more_information': 'MORE_INFORMATION',
    'pending': 'PENDING_APPROVAL',
}
_USER_ROLE_STATUS = {
    'approved': 'ACTIVE', 'rejected': 'REJECTED',
    'more_information': 'PENDING_APPROVAL',
    'pending': 'PENDING_APPROVAL',
}


def _normalize_decision(decision):
    value = str(decision or '').strip()
    value = {'needs_info': 'more_information',
             'APPROVED': 'approved', 'REJECTED': 'rejected',
             'MORE_INFORMATION': 'more_information',
             'PENDING_APPROVAL': 'pending'}.get(value, value)
    return value if value in _DECISIONS else None


def _is_platform_admin(actor):
    return getattr(actor, 'user_type', None) in ('admin', 'super_admin')


def _sync_role_rows(user_id, provider_type, decision, actor,
                    review_note, role_request=None):
    """مزامنة UserRole وProfessionalRoleRequest مع قرار الاعتماد."""
    from src.models.professional import (
        ProfessionalRoleRequest, Role, UserRole)
    from src.models.user import db
    role = Role.query.filter_by(name=provider_type).first()
    if not role:
        role = Role(name=provider_type, label_ar=provider_type)
        db.session.add(role)
        db.session.flush()
    user_role = UserRole.query.filter_by(
        user_id=user_id, role_id=role.id).first()
    if not user_role:
        user_role = UserRole(user_id=user_id, role_id=role.id)
        db.session.add(user_role)
    user_role.status = _USER_ROLE_STATUS[decision]
    user_role.activated_at = (
        datetime.utcnow() if decision == 'approved' else None)
    item = role_request
    if item is None:
        item = ProfessionalRoleRequest.query.filter_by(
            user_id=user_id, requested_role=provider_type) \
            .order_by(ProfessionalRoleRequest.submitted_at.desc()).first()
    if item is not None:
        item.status = _ROLE_REQUEST_STATUS[decision]
        item.reviewed_at = datetime.utcnow()
        item.reviewed_by = getattr(actor, 'id', None)
        item.rejection_reason = (
            None if decision == 'approved' else review_note)
    return item


def apply_provider_decision(actor, user_id, provider_type, decision,
                            review_note=None, registration=None,
                            role_request=None, source='admin_review',
                            reactivate_owner=False):
    """قرار اعتماد واحد من بوابة واحدة + تدقيق دائم. بلا commit.

    يرفع ProviderStatusError برسالة عربية عند: غير مخول (403)،
    قرار غير صالح، استكمال بلا سبب، أو اعتماد قبل اكتمال المستندات.
    إنشاء سجل طبيب/ممرض مفقود وإشعار المقدّم يبقيان عند المستدعي.
    """
    provider_type = normalize_provider_type(provider_type)
    if not _is_platform_admin(actor):
        raise ProviderStatusError(
            'قرار الاعتماد متاح لإدارة المنصة فقط', status=403)
    decision = _normalize_decision(decision)
    if decision is None:
        raise ProviderStatusError('حالة الاعتماد غير صالحة', status=400)
    review_note = str(review_note or '').strip() or None
    if decision == 'more_information' and not review_note:
        raise ProviderStatusError(
            'اكتب سبب طلب الاستكمال / إعادة الرفع ليظهر للمقدّم',
            status=400)
    reg = registration or _registration(user_id, provider_type)
    if decision == 'approved':
        from src.services.provider_documents import (
            approval_documents_block)
        block = approval_documents_block(user_id, provider_type, reg)
        if block:
            raise ProviderStatusError(block, status=400)
    from_status = reg.status if reg is not None else (
        role_request.status if role_request is not None else None)
    if reg is not None:
        reg.status = decision
        reg.review_note = review_note
        reg.reviewed_by = actor.id
        reg.reviewed_at = datetime.utcnow()
        if reactivate_owner and reg.user is not None:
            # الاعتماد المهني لا يعطّل حساب المريض الأساسي أبدًا.
            reg.user.is_active = True
    if provider_type == 'doctor':
        from src.models.doctor import Doctor
        doctor = Doctor.query.filter_by(user_id=user_id).first()
        if doctor is not None:
            doctor.is_verified = decision == 'approved'
            doctor.is_active = decision == 'approved'
    if provider_type == 'nurse':
        from src.models.professional import NurseProfile
        nurse = NurseProfile.query.filter_by(user_id=user_id).first()
        if nurse is not None:
            nurse.is_active = decision == 'approved'
    sync_published(user_id, provider_type, decision == 'approved')
    from src.services.provider_documents import mark_documents_reviewed
    mark_documents_reviewed(
        user_id, provider_type,
        'needs_info' if decision == 'more_information' else decision,
        actor.id, review_note)
    _sync_role_rows(user_id, provider_type, decision, actor,
                    review_note, role_request=role_request)
    audit_provider_event(
        actor, user_id, provider_type, f'approval_{decision}',
        target_type='provider_registration',
        target_id=reg.id if reg is not None else None,
        detail={'from_status': from_status, 'to_status': decision,
                'source': source, 'note_present': bool(review_note)})
    return reg


def transition_provider_to_pending(actor, user_id, provider_type,
                                   registration=None, role_request=None,
                                   source='document_reupload'):
    """عودة طلب الاستكمال/الرفض للمراجعة بعد إعادة الرفع — صاحب
    الحساب فقط، مع تدقيق. بلا commit."""
    provider_type = normalize_provider_type(provider_type)
    if getattr(actor, 'id', None) != user_id:
        raise ProviderStatusError(
            'لا صلاحية لك على طلب اعتماد غيرك', status=403)
    reg = registration or _registration(user_id, provider_type)
    from_status = reg.status if reg is not None else None
    changed = False
    if reg is not None and reg.status in ('more_information', 'rejected'):
        reg.status = 'pending'
        reg.review_note = None
        changed = True
    if role_request is not None and role_request.status in (
            'MORE_INFORMATION', 'REJECTED'):
        role_request.status = 'PENDING_APPROVAL'
        role_request.rejection_reason = None
        changed = True
    if changed:
        audit_provider_event(
            actor, user_id, provider_type, 'approval_pending',
            target_type='provider_registration',
            target_id=reg.id if reg is not None else None,
            detail={'from_status': from_status,
                    'to_status': 'pending', 'source': source})
    return changed


def set_accepting_orders(actor, owner_user_id, provider_type, accepting,
                         source='provider_workspace'):
    """إيقاف/استئناف استقبال الطلبات: صاحب الحساب أو الإدارة فقط،
    مع تدقيق دائم. يعيد الحالة الفعلية بعد التغيير. بلا commit."""
    provider_type = normalize_provider_type(provider_type)
    if provider_type not in PROVIDER_STATUS_TYPES:
        raise ProviderStatusError(
            'نوع مقدّم الخدمة غير صالح', status=400)
    if not isinstance(accepting, bool):
        raise ProviderStatusError(
            'قيمة استقبال الطلبات غير صالحة', status=400)
    if getattr(actor, 'id', None) != owner_user_id \
            and not _is_platform_admin(actor):
        raise ProviderStatusError(
            'تغيير استقبال الطلبات لصاحب الحساب أو الإدارة فقط',
            status=403)
    reg = _registration(owner_user_id, provider_type)
    nurse = None
    if provider_type == 'nurse':
        from src.models.professional import NurseProfile
        nurse = NurseProfile.query.filter_by(
            user_id=owner_user_id).first()
    doctor = None
    if provider_type == 'doctor':
        from src.models.doctor import Doctor
        doctor = Doctor.query.filter_by(user_id=owner_user_id).first()
    if reg is None and nurse is None and doctor is None:
        raise ProviderStatusError(
            'لا يوجد سجل مقدّم لهذا الحساب بعد', status=404)
    before = _accepting_flag(owner_user_id, provider_type, reg, nurse)
    # الكتابة في كل المخازن القائمة حتى لا تتفرع الحقيقة.
    if reg is not None:
        details = dict(reg.details) if isinstance(
            reg.details, dict) else {}
        details['accepting_orders'] = accepting
        reg.details = details
    if nurse is not None:
        creds = dict(nurse.credentials) if isinstance(
            nurse.credentials, dict) else {}
        creds['accepting_orders'] = accepting
        nurse.credentials = creds
    if reg is None and nurse is None:
        from src.models.provider_foundation import (
            ProviderProfile, ensure_provider_foundation_tables)
        from src.models.user import db
        ensure_provider_foundation_tables()
        profile = ProviderProfile.query.filter_by(
            user_id=owner_user_id, role=provider_type).first()
        if profile is None:
            profile = ProviderProfile(
                user_id=owner_user_id, role=provider_type)
            db.session.add(profile)
        prof = dict(profile.professional_details) if isinstance(
            profile.professional_details, dict) else {}
        prof['accepting_orders'] = accepting
        profile.professional_details = prof
    audit_provider_event(
        actor, owner_user_id, provider_type,
        'accepting_orders_on' if accepting else 'accepting_orders_off',
        target_type='provider_registration',
        target_id=reg.id if reg is not None else None,
        detail={'from_accepting': before,
                'to_accepting': accepting, 'source': source})
    from src.models.user import db
    db.session.flush()
    return provider_status_effective(owner_user_id, provider_type)


def set_admin_role_published(actor, role, published,
                             license_number=None):
    """نشر/إيقاف نشر سجل دور مدير المنصة صراحة (خيار ب).

    النشر بوابة استكمال: بيانات حقيقية كاملة (اسم/هاتف/مدينة/
    عنوان + عناصر أو خدمة وتغطية أو جدول ورسوم بحسب النوع) وإلا
    400 بقائمة النواقص ولا يتغير شيء. إيقاف النشر متاح دائمًا.
    علامة دور المدير لا تُمحو بالنشر، وكل نشر/إيقاف مدقَّق دائمًا
    باسم الفاعل الفعلي. بلا commit — المستدعي يلتزم.
    يعيد dict الملف كما كان يعيده المسار."""
    role = normalize_provider_type(role)
    published = bool(published)
    if role not in PROVIDER_STATUS_TYPES:
        raise ProviderStatusError(
            'هذا الدور لا يحتاج نشرًا', status=400)
    # وجود السجل أولًا (404) قبل بوابة الاستكمال (400)
    if role == 'doctor':
        from src.models.doctor import Doctor
        record = Doctor.query.filter_by(user_id=actor.id).first()
        if not record:
            raise ProviderStatusError('لا يوجد سجل طبيب', status=404)
    elif role == 'nurse':
        from src.models.professional import NurseProfile
        record = NurseProfile.query.filter_by(
            user_id=actor.id).first()
        if not record:
            raise ProviderStatusError('لا يوجد سجل تمريض', status=404)
    else:
        record = _registration(actor.id, role)
        if not record:
            raise ProviderStatusError(
                'لا يوجد سجل منشأة لهذا الدور', status=404)
    if published:
        from src.services.orderable import admin_role_missing
        missing = admin_role_missing(
            actor.id, role, license_number=license_number)
        if missing:
            labels = '، '.join(m['label_ar'] for m in missing)
            raise ProviderStatusError(
                f'لا يمكن النشر قبل استكمال: {labels}',
                status=400, missing=missing)
    from src.services.orderable import mark_admin_role_record
    mark_admin_role_record(actor.id, role)
    if role == 'doctor':
        if published:
            license_value = (license_number or '').strip() \
                or record.license_number
            record.license_number = license_value
        else:
            record.license_number = f'ADMIN-ROLE-{actor.id}'
        profile = record.to_dict()
        target_id = record.id
    elif role == 'nurse':
        credentials = dict(record.credentials or {})
        credentials['admin_role_account'] = True
        credentials['published'] = published
        record.credentials = credentials
        profile = record.to_dict()
        target_id = record.id
    else:
        details = dict(record.details or {})
        details['admin_role_account'] = True
        details['published'] = published
        record.details = details
        profile = record.to_dict()
        target_id = record.id
    audit_provider_event(
        actor, actor.id, role,
        'admin_role_published' if published
        else 'admin_role_unpublished',
        target_type='admin_role_record', target_id=target_id,
        detail={'published': published, 'source': 'role_switch'})
    return profile
