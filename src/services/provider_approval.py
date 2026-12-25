"""اعتماد مقدّم الخدمة وظهور الممرض — مصدر واحد للحقيقة (بند 1).

قاعدة الظهور للممرض هي نفس بوابة الأطباء حرفيًا
(``src/services/doctor_visibility.is_public_doctor``):
حساب نشط + معتمد إن وُجد سجل اعتماد — و``published`` ليس شرطًا
مستقلًا بعد اليوم؛ يبقى الحقل ويتزامن مع الاعتماد (backfill
للقدماء) حتى لا تنكسر أي قارئات قديمة.

استثناء وحيد مقصود كما عند الأطباء: سجل دور مدير المنصة غير
المنشور (admin_role_account + published=False) لا يظهر أبدًا —
هذا حساب تجريبي داخلي، لا ممرض حقيقي حُجب بخطأ published.

المعتمدون القدماء بلا مستندات (قبل بند 4) يعملون كما هم؛
تنبيه الأدمن عليهم من ``documents_summary`` لا من هنا.
"""


def _registration(user_id, provider_type):
    from src.models.provider import ProviderRegistration
    return ProviderRegistration.query.filter_by(
        user_id=user_id, provider_type=provider_type).first()


def approval_state(user_id, provider_type):
    """(approved, reason_ar, registration) — الاعتماد من سجل الجهة
    إن وُجد؛ وإن لم يوجد (قدماء) فمن علم الدور الأصلي:
    طبيب is_verified، ممرض NurseProfile.is_active، غيرهما لا اعتماد."""
    reg = _registration(user_id, provider_type)
    if reg is not None:
        if reg.status == 'approved':
            return True, 'معتمد من إدارة المنصة', reg
        reasons = {
            'pending': 'طلب الاعتماد قيد مراجعة الإدارة',
            'more_information': 'مطلوب استكمال مستندات/معلومات الاعتماد',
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


def sync_published(user_id, provider_type, approved):
    """مزامنة published مع الاعتماد — يبقى الحقل ولا يعود شرطًا.

    سجل دور المدير غير المنشور لا يُمسّ: نشره قرار صريح منفصل
    (``/auth/role-profile/publish``) كما عند الأطباء.
    بلا commit — المستدعي يلتزم.
    """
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


def nurse_visibility(user_id):
    """شارة الظهور للوحة الممرض: ظاهر/مش ظاهر + سبب صريح دائمًا."""
    from src.models.professional import NurseProfile
    from src.models.user import User, db
    nurse = NurseProfile.query.filter_by(user_id=user_id).first()
    if nurse is None:
        return {'visible': False, 'approved': False, 'published': False,
                'reason_ar': 'لا يوجد سجل تمريض لهذا الحساب بعد'}
    creds = nurse.credentials if isinstance(nurse.credentials, dict) else {}
    approved, reason, _reg = approval_state(user_id, 'nurse')
    published = bool(creds.get('published', approved))
    base = {'approved': bool(approved), 'published': published}
    owner = db.session.get(User, user_id)
    if owner is None or not owner.is_active:
        return {**base, 'visible': False,
                'reason_ar': 'الحساب غير نشط — فعّل حسابك أولًا'}
    if creds.get('admin_role_account') and not creds.get('published'):
        return {**base, 'visible': False,
                'reason_ar': 'سجل دور مدير المنصة غير منشور للعامة'}
    email = (owner.email or '').strip().lower()
    if email.endswith(('@sahty.app', '@sehaty.com', '@example.com')) \
            or (nurse.license_number or '').startswith('ADMIN-ROLE-') \
            and not creds.get('published'):
        return {**base, 'visible': False,
                'reason_ar': 'حساب تجريبي/داخلي لا يظهر للعامة'}
    try:
        from src.services.account_deletion import pending_deletion
        if pending_deletion(user_id):
            return {**base, 'visible': False,
                    'reason_ar': 'الحساب في انتظار الحذف — مخفي من النشر'}
    except Exception:
        pass
    if not nurse.is_active or not approved:
        return {**base, 'visible': False, 'reason_ar': reason}
    return {**base, 'visible': True,
            'reason_ar': 'ظاهر للمرضى في البحث والطلبات'}


def is_public_nurse(nurse):
    """نفس بوابة is_public_doctor: نشط + معتمد إن وُجد، بلا published."""
    if nurse is None:
        return False
    return nurse_visibility(nurse.user_id)['visible']


def provider_visibility(user_id, provider_type):
    """شارة ظهور موحدة لكل أنواع المقدمين بسبب واحد صريح.

    الطبيب/الممرض يبقيان على بوابتهما القائمة حرفيًا؛ بقية الأنواع
    (صيدلية/معمل/أشعة/مستشفى/بنك دم) من سجل الاعتماد وحده:
    معتمد + حساب نشط + غير تجريبي/دور مدير غير منشور + غير موقوف
    استقبال + لا حذف معلق. سبب واحد فقط يظهر في اللوحة.
    """
    if provider_type == 'nurse':
        return nurse_visibility(user_id)
    if provider_type == 'doctor':
        from src.models.doctor import Doctor
        from src.services.doctor_visibility import is_public_doctor
        doc = Doctor.query.filter_by(user_id=user_id).first()
        if doc is None:
            return {'visible': False, 'approved': False,
                    'published': False,
                    'reason_ar': 'لا يوجد سجل طبيب لهذا الحساب بعد'}
        approved, reason, _reg = approval_state(user_id, 'doctor')
        visible = is_public_doctor(doc)
        return {'visible': bool(visible), 'approved': bool(approved),
                'published': bool(visible),
                'reason_ar': ('ظاهر للمرضى في البحث والحجز' if visible
                              else reason if not approved else
                              'مش ظاهر للعامة — راجع حالة الاعتماد/الحساب')}
    from src.models.user import User, db
    approved, reason, reg = approval_state(user_id, provider_type)
    if reg is None:
        return {'visible': False, 'approved': False, 'published': False,
                'reason_ar': reason}
    details = reg.details if isinstance(reg.details, dict) else {}
    published = bool(details.get('published', approved))
    base = {'approved': bool(approved), 'published': published}
    owner = db.session.get(User, user_id)
    if owner is None or not owner.is_active:
        return {**base, 'visible': False,
                'reason_ar': 'الحساب غير نشط — فعّل حسابك أولًا'}
    if details.get('admin_role_account') and not details.get('published'):
        return {**base, 'visible': False,
                'reason_ar': 'سجل دور مدير المنصة غير منشور للعامة'}
    email = (owner.email or '').strip().lower()
    if email.endswith(('@sahty.app', '@sehaty.com', '@example.com')):
        return {**base, 'visible': False,
                'reason_ar': 'حساب تجريبي/داخلي لا يظهر للعامة'}
    try:
        from src.services.account_deletion import pending_deletion
        if pending_deletion(user_id):
            return {**base, 'visible': False,
                    'reason_ar': 'الحساب في انتظار الحذف — مخفي من النشر'}
    except Exception:
        pass
    if not approved:
        return {**base, 'visible': False, 'reason_ar': reason}
    if details.get('accepting_orders') is False:
        return {**base, 'visible': False,
                'reason_ar': 'معتمد لكن موقوف استقبال الطلبات حاليًا'}
    return {**base, 'visible': True,
            'reason_ar': 'ظاهر للمرضى في البحث والطلبات'}
