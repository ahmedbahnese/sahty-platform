"""تعريف «قابل للطلب» الواحد (أدوار المدير — مرحلتا 1-2، خيار ب).

مصدر واحد تستهلكه نماذج الطلب الأربعة (دواء/تحليل/أشعة/زيارة)
والطبيب والمستشفى وأرقام الإدارة وشارة النشر، فلا يقول النظام
«11 معتمدة» و«لا توجد جهة» دون تفسير:

جهة قابلة للطلب = حساب نشط + اعتماد approved + ظاهر للعامة
(منشور صراحة إن كان دور مدير) + يستقبل الطلبات + نوع مطابق +
تقدم الخدمة فعلًا:
- صيدلية/معمل/أشعة: عند تحديد عناصر بعينها يجب أن تقدمها كلها
  من قائمتها؛ بلا عناصر محددة تكفي أهلية الاستقبال (طلب روشتة/
  عنصر يدوي قائم لا يُكسر)، و«بلا عناصر» تُحسب منفصلة للإدارة.
- ممرض: خدمة منزلية مفعّلة + تغطية هندسية مكتملة (+ مطابقة
  محافظة/مدينة عند تمريرها).
- طبيب: جدول توفر مفعّل + رسوم معلنة (قاعدة الحجز القائمة).
- مستشفى: استقبال طلبات الأقسام العامة؛ الإسعاف/الطوارئ يبقيان
  ببوابة إعداداتهما القائمة فوق هذا التعريف.
الدليل للتواصل فقط أبدًا مصدر طلب، والتجريبي/الحذف المعلق خارج.
"""
from src.models.user import db

LOCK_MESSAGE_AR = (
    'لا توجد جهة مسجلة معتمدة تستقبل هذا الطلب حاليًا')
DIRECTORY_CONTACT_ONLY_AR = (
    'الدليل الطبي للتواصل المباشر فقط — لا يستقبل طلبات على صحتي')
REGISTERED_ORDERABLE_AR = 'جهات مسجلة تستقبل الطلب على صحتي'

# kind (نموذج الطلب) -> provider_type (سجل الاعتماد)
KIND_PROVIDER_TYPE = {
    'pharmacy': 'pharmacy',
    'lab': 'lab',
    'radiology': 'radiology_center',
    'home_care': 'nurse',
    'doctor': 'doctor',
    'hospital': 'hospital',
    'blood_bank': 'blood_bank',
}
PROVIDER_TYPE_KIND = {v: k for k, v in KIND_PROVIDER_TYPE.items()}
ADMIN_ROLE_TYPES = (
    'doctor', 'nurse', 'pharmacy', 'lab', 'radiology_center',
    'hospital', 'blood_bank',
)
ROLE_LABELS_AR = {
    'doctor': 'طبيب', 'nurse': 'ممرض', 'pharmacy': 'صيدلية',
    'lab': 'معمل', 'radiology_center': 'مركز أشعة',
    'hospital': 'مستشفى', 'blood_bank': 'بنك دم',
}


def normalize_kind(kind):
    value = str(kind or '').strip()
    if value in KIND_PROVIDER_TYPE:
        return value
    return PROVIDER_TYPE_KIND.get(value)


def _registration(user_id, provider_type):
    from src.models.provider import ProviderRegistration
    return ProviderRegistration.query.filter_by(
        user_id=user_id, provider_type=provider_type).first()


def _profile(user_id, provider_type):
    try:
        from src.models.provider_foundation import (
            ProviderProfile, ensure_provider_foundation_tables)
        ensure_provider_foundation_tables()
        return ProviderProfile.query.filter_by(
            user_id=user_id, role=provider_type).first()
    except Exception:
        db.session.rollback()
        return None


def is_admin_role_record(user_id, provider_type, reg=None):
    """سجل دور مدير المنصة نفسه — علامته محفوظة في details/
    credentials/الملف المهني، والطبيب غير المنشور بترخيصه الداخلي.
    النشر لا يمحو العلامة: يبقى «دور مدير منشور» منفصلًا عن الخارجي."""
    if reg is None:
        reg = _registration(user_id, provider_type)
    details = reg.details if reg is not None and isinstance(
        reg.details, dict) else {}
    if details.get('admin_role_account'):
        return True
    if provider_type == 'nurse':
        from src.models.professional import NurseProfile
        nurse = NurseProfile.query.filter_by(user_id=user_id).first()
        creds = nurse.credentials if nurse is not None and isinstance(
            nurse.credentials, dict) else {}
        if creds.get('admin_role_account'):
            return True
    if provider_type == 'doctor':
        from src.models.doctor import Doctor
        doctor = Doctor.query.filter_by(user_id=user_id).first()
        if doctor is not None and (doctor.license_number or '') \
                .startswith('ADMIN-ROLE-'):
            return True
    profile = _profile(user_id, provider_type)
    prof = profile.professional_details if profile is not None \
        and isinstance(profile.professional_details, dict) else {}
    return bool(prof.get('admin_role_account'))


def mark_admin_role_record(user_id, provider_type):
    """حفظ علامة دور المدير في الملف المهني (إضافي، بلا commit) —
    يلزم الطبيب لأن نشره يستبدل ترخيصه الداخلي برقمه الحقيقي."""
    try:
        from src.models.provider_foundation import (
            ProviderProfile, ensure_provider_foundation_tables)
        ensure_provider_foundation_tables()
        profile = ProviderProfile.query.filter_by(
            user_id=user_id, role=provider_type).first()
        if profile is None:
            profile = ProviderProfile(
                user_id=user_id, role=provider_type)
            db.session.add(profile)
        prof = dict(profile.professional_details) if isinstance(
            profile.professional_details, dict) else {}
        if not prof.get('admin_role_account'):
            prof['admin_role_account'] = True
            profile.professional_details = prof
    except Exception:
        db.session.rollback()


def item_prices_of(kind, reg, item_ids):
    """أسعار/توافر الجهة لعناصرها فقط؛ None إن لا تقدم عنصرًا مطلوبًا.
    (نفس منطق _provider_offers القائم، في المصدر الواحد.)"""
    prices = {}
    if not item_ids:
        return prices
    if kind == 'lab':
        from src.models.lab_imaging import LabTestPrice
        rows = LabTestPrice.query.filter(
            LabTestPrice.lab_id == reg.id,
            LabTestPrice.test_id.in_(item_ids),
            LabTestPrice.in_stock.is_(True)).all()
        prices = {r.test_id: r.price_egp for r in rows}
    elif kind == 'radiology':
        from src.models.lab_imaging import ImagingPrice
        rows = ImagingPrice.query.filter(
            ImagingPrice.center_id == reg.id,
            ImagingPrice.exam_id.in_(item_ids),
            ImagingPrice.available.is_(True)).all()
        prices = {r.exam_id: r.price_egp for r in rows}
    elif kind == 'pharmacy':
        from sqlalchemy import or_
        from src.models.drugs import PharmacyDrug
        rows = PharmacyDrug.query.filter(
            or_(PharmacyDrug.provider_registration_id == reg.id,
                PharmacyDrug.pharmacy_user_id == reg.user_id),
            PharmacyDrug.drug_id.in_(item_ids),
            PharmacyDrug.is_available.is_(True)).all()
        prices = {r.drug_id: r.price_egp for r in rows}
    else:
        return None
    if set(item_ids) - set(prices):
        return None
    return prices


def item_offers_of(kind, reg, item_ids):
    """Phase 6: عرض الجهة كاملًا لكل عنصر (سعر/مدة/تحضير معلن
    منها) أو None إن لا تقدم عنصرًا مطلوبًا — لقطة الطلب منه."""
    if not item_ids:
        return {}
    rows = []
    if kind == 'lab':
        from src.models.lab_imaging import LabTestPrice
        rows = [(r.test_id, r) for r in LabTestPrice.query.filter(
            LabTestPrice.lab_id == reg.id,
            LabTestPrice.test_id.in_(item_ids),
            LabTestPrice.in_stock.is_(True)).all()]
    elif kind == 'radiology':
        from src.models.lab_imaging import ImagingPrice
        rows = [(r.exam_id, r) for r in ImagingPrice.query.filter(
            ImagingPrice.center_id == reg.id,
            ImagingPrice.exam_id.in_(item_ids),
            ImagingPrice.available.is_(True)).all()]
    elif kind == 'pharmacy':
        from sqlalchemy import or_
        from src.models.drugs import PharmacyDrug
        rows = [(r.drug_id, r) for r in PharmacyDrug.query.filter(
            or_(PharmacyDrug.provider_registration_id == reg.id,
                PharmacyDrug.pharmacy_user_id == reg.user_id),
            PharmacyDrug.drug_id.in_(item_ids),
            PharmacyDrug.is_available.is_(True)).all()]
    else:
        return None
    offers = {item_id: {
        'price_egp': row.price_egp,
        'duration_minutes': getattr(row, 'duration_minutes', None),
        'preparation_note': getattr(row, 'preparation_note', None),
    } for item_id, row in rows}
    if set(item_ids) - set(offers):
        return None
    return offers


def has_offering(user_id, provider_type, reg=None):
    """تقدم شيئًا فعلًا؟ عنصر قائمة متاح / خدمة مفعّلة / تغطية /
    جدول+رسوم — بحسب النوع. للمستشفى: خدمة مفعّلة أو إعدادات
    إسعاف/طوارئ مضبوطة (بوابة نشر دور المدير؛ الاستقبال العام
    للخارجي لا يُكسر — انظر orderable_state)."""
    if reg is None:
        reg = _registration(user_id, provider_type)
    if provider_type == 'pharmacy':
        from sqlalchemy import or_
        from src.models.drugs import PharmacyDrug
        query = PharmacyDrug.query.filter(
            PharmacyDrug.is_available.is_(True))
        if reg is not None:
            query = query.filter(or_(
                PharmacyDrug.provider_registration_id == reg.id,
                PharmacyDrug.pharmacy_user_id == user_id))
        else:
            query = query.filter(
                PharmacyDrug.pharmacy_user_id == user_id)
        return query.first() is not None
    if provider_type == 'lab':
        if reg is None:
            return False
        from src.models.lab_imaging import LabTestPrice
        return LabTestPrice.query.filter_by(
            lab_id=reg.id, in_stock=True).first() is not None
    if provider_type == 'radiology_center':
        if reg is None:
            return False
        from src.models.lab_imaging import ImagingPrice
        return ImagingPrice.query.filter_by(
            center_id=reg.id, available=True).first() is not None
    if provider_type == 'nurse':
        from src.services.home_care import (
            active_services_of, coverage_complete)
        return bool(active_services_of(user_id)) \
            and coverage_complete(user_id)
    if provider_type == 'doctor':
        from src.models.doctor import Doctor
        from src.services.doctor_visibility import (
            has_availability_schedule, has_enabled_fee)
        doctor = Doctor.query.filter_by(user_id=user_id).first()
        return bool(doctor and has_availability_schedule(doctor)
                    and has_enabled_fee(doctor))
    # hospital / blood_bank: خدمة مفعّلة من ملفها المهني،
    # والمستشفى أيضًا بإعدادات إسعاف/طوارئ مضبوطة فعلًا.
    try:
        from src.models.provider_foundation import (
            ProviderService, ensure_provider_foundation_tables)
        ensure_provider_foundation_tables()
        if ProviderService.query.filter_by(
                user_id=user_id, role=provider_type,
                is_active=True).first() is not None:
            return True
    except Exception:
        db.session.rollback()
    if provider_type == 'hospital':
        try:
            from src.models.provider_foundation import HospitalSettings
            settings = HospitalSettings.query.filter_by(
                user_id=user_id).first()
            return bool(settings and settings.priority_levels
                        and settings.notification_path)
        except Exception:
            db.session.rollback()
    return False


def orderable_state(user_id, provider_type, item_ids=None,
                    category=None, governorate=None, city=None,
                    patient_coords=None):
    """حالة «قابل للطلب» لجهة واحدة: orderable + سبب عربي واحد +
    كود ثابت + هل هي دور مدير/منشورة/بلا عناصر (للإدارة)."""
    from src.services.provider_approval import (
        normalize_provider_type, provider_status_effective)
    provider_type = normalize_provider_type(provider_type)
    kind = PROVIDER_TYPE_KIND.get(provider_type)
    reg = _registration(user_id, provider_type) \
        if isinstance(user_id, int) else None
    status = provider_status_effective(user_id, provider_type)
    admin_role = bool(isinstance(user_id, int)
                      and is_admin_role_record(
                          user_id, provider_type, reg))
    offering = bool(isinstance(user_id, int)
                    and has_offering(user_id, provider_type, reg))
    state = {
        'provider_type': provider_type,
        'kind': kind,
        'user_id': user_id if isinstance(user_id, int) else None,
        'registration_id': reg.id if reg is not None else None,
        'approved': status['approved'],
        'visible': status['visible'],
        'accepting_orders': status['accepting_orders'],
        'published': status['published'],
        'is_admin_role': admin_role,
        'has_offering': offering,
        'orderable': False,
        'reason_ar': status['reason_ar'],
        'reason_code': status['reason_code'],
        'effective_status': status,
    }
    if not (status['approved'] and status['visible']
            and status['accepting_orders']):
        return state
    # تقدم الخدمة فعلًا بحسب النوع
    if provider_type == 'nurse':
        from src.services.home_care import (
            active_services_of, coverage_complete, match_coverage)
        if not active_services_of(user_id, category):
            state.update(
                reason_ar='لا خدمة منزلية مفعّلة بعد',
                reason_code='no_offering')
            return state
        if not coverage_complete(user_id):
            state.update(
                reason_ar='تغطية المنطقة غير مكتملة بعد',
                reason_code='coverage_incomplete')
            return state
        if governorate and city and not match_coverage(
                user_id, governorate, city,
                patient_coords)['matched']:
            state.update(
                reason_ar='خارج منطقة تغطية المقدم',
                reason_code='outside_coverage')
            return state
    elif provider_type == 'doctor':
        from src.models.doctor import Doctor
        from src.services.doctor_visibility import (
            has_availability_schedule, has_enabled_fee)
        doctor = Doctor.query.filter_by(user_id=user_id).first()
        if doctor is None or not has_availability_schedule(doctor):
            state.update(
                reason_ar='لا جدول مواعيد مفعّل بعد — تواصل مع العيادة',
                reason_code='no_schedule')
            return state
        if not has_enabled_fee(doctor):
            state.update(
                reason_ar='لا رسوم كشف معلنة بعد — تواصل مع العيادة',
                reason_code='no_fee')
            return state
    elif item_ids:
        if reg is None or item_prices_of(
                kind, reg, list(item_ids)) is None:
            state.update(
                reason_ar='لا تقدم العنصر المطلوب فعلًا',
                reason_code='no_offering')
            return state
    state.update(orderable=True, reason_code='orderable',
                 reason_ar='قابلة للطلب الآن')
    return state


def _candidates(provider_type):
    """(user_id, reg) لكل سجل قد يكون قابلًا — معتمد فقط من
    التسجيلات، وطبيب/ممرض من سجليهما (قدماء بلا تسجيل)."""
    from src.models.provider import ProviderRegistration
    rows = ProviderRegistration.query.filter_by(
        provider_type=provider_type, status='approved').all()
    seen = {r.user_id for r in rows}
    out = [(r.user_id, r) for r in rows]
    if provider_type == 'doctor':
        from src.models.doctor import Doctor
        for doc in Doctor.query.filter_by(
                is_active=True, is_verified=True).all():
            if doc.user_id not in seen:
                out.append((doc.user_id, None))
    elif provider_type == 'nurse':
        from src.models.professional import NurseProfile
        for nurse in NurseProfile.query.filter_by(
                is_active=True).all():
            if nurse.user_id not in seen:
                out.append((nurse.user_id, None))
    return out


def orderable_providers(kind, item_ids=None, category=None,
                        governorate=None, city=None,
                        patient_coords=None):
    """المؤهلون لنموذج طلب + عدّ المستبعدين بأسباب مجمعة
    (التفصيل للإدارة فقط؛ المريض يرى رسالة القفل الواحدة)."""
    kind = normalize_kind(kind)
    if kind is None:
        return {'kind': None, 'providers': [], 'excluded': {},
                'available': False, 'message': LOCK_MESSAGE_AR,
                'directory_note_ar': DIRECTORY_CONTACT_ONLY_AR}
    provider_type = KIND_PROVIDER_TYPE[kind]
    providers, excluded = [], {}
    for user_id, reg in _candidates(provider_type):
        state = orderable_state(
            user_id, provider_type, item_ids=item_ids,
            category=category, governorate=governorate, city=city,
            patient_coords=patient_coords)
        if state['orderable']:
            providers.append(state)
        else:
            code = state['reason_code']
            excluded[code] = excluded.get(code, 0) + 1
    return {
        'kind': kind,
        'providers': providers,
        'excluded': excluded,
        'available': bool(providers),
        'message': None if providers else LOCK_MESSAGE_AR,
        'directory_note_ar': DIRECTORY_CONTACT_ONLY_AR,
    }


def approved_breakdown():
    """تفصيل أرقام الإدارة بنفس تعريف النماذج حرفيًا.

    تقسيم المعتمدة (مجموعه = إجمالي المعتمدة): خارجية / أدوار
    مدير منشورة / أدوار مدير غير منشورة. وبجواره مجموعات فرعية
    متقاطعة بتسمية صريحة: قابلة للطلب الآن / موقوفة الاستقبال /
    بلا عناصر أو خدمة — لكل نوع وللإجمالي."""
    from src.models.provider import ProviderRegistration
    per_type = {}
    totals = {
        'approved_total': 0, 'external': 0,
        'admin_role_published': 0, 'admin_role_unpublished': 0,
        'orderable_now': 0, 'accepting_stopped': 0,
        'no_offering': 0,
    }
    for provider_type in ADMIN_ROLE_TYPES:
        counts = {key: 0 for key in totals}
        # المعتمدة = تسجيلات approved (تعريف الإدارة القائم) +
        # طبيب/ممرض معتمد بلا تسجيل حتى لا يختفي من التفصيل.
        for user_id, _reg in _candidates(provider_type):
            state = orderable_state(user_id, provider_type)
            if not state['approved']:
                continue
            counts['approved_total'] += 1
            if state['is_admin_role']:
                if state['published']:
                    counts['admin_role_published'] += 1
                else:
                    counts['admin_role_unpublished'] += 1
            else:
                counts['external'] += 1
            if state['orderable']:
                counts['orderable_now'] += 1
            if state['reason_code'] == 'accepting_stopped':
                counts['accepting_stopped'] += 1
            if not state['has_offering']:
                counts['no_offering'] += 1
        per_type[provider_type] = counts
        for key in totals:
            totals[key] += counts[key]
    # توافق: approved_providers القائم عدّ التسجيلات وحدها؛
    # يبقى كما هو في stats، والتفصيل يشرح الفرق إن وُجد.
    totals['approved_registrations'] = ProviderRegistration.query \
        .filter_by(status='approved').count()
    return {'totals': totals, 'by_provider_type': per_type,
            'lock_message_ar': LOCK_MESSAGE_AR,
            'directory_note_ar': DIRECTORY_CONTACT_ONLY_AR}


# ── استكمال بيانات دور المدير قبل النشر الصريح (خيار ب) ──────

def _missing(code, label_ar):
    return {'code': code, 'label_ar': label_ar}


def admin_role_missing(user_id, provider_type,
                       license_number=None):
    """نواقص نشر دور مدير بعينه — قائمة عربية صريحة، لا بيان
    مخترع ولا نشر ناقص. فارغة = مكتمل قابل للنشر."""
    missing = []
    reg = _registration(user_id, provider_type)
    profile = _profile(user_id, provider_type)
    prof_phones = [p for p in (profile.phones or [])
                   if str(p).strip()] if profile else []
    if provider_type == 'doctor':
        from src.models.doctor import Doctor
        from src.services.doctor_visibility import (
            has_availability_schedule, has_enabled_fee)
        doctor = Doctor.query.filter_by(user_id=user_id).first()
        if doctor is None:
            return [_missing('record', 'إنشاء حساب الدور بالتبديل إليه')]
        license_value = (license_number or '').strip() \
            or (doctor.license_number or '')
        if not license_value or license_value.startswith(
                ('ADMIN-ROLE-', 'DIR-', 'PENDING-')):
            missing.append(_missing(
                'license_number', 'رقم ترخيص حقيقي'))
        if not (doctor.first_name or '').strip():
            missing.append(_missing('name', 'اسم الطبيب'))
        if not (doctor.phone or '').strip() and not prof_phones:
            missing.append(_missing('phone', 'هاتف التواصل'))
        if not (doctor.specialization or '').strip():
            missing.append(_missing('specialization', 'التخصص'))
        city = (profile.city if profile else '') or ''
        address = (doctor.clinic_address or '') or (
            profile.address if profile else '') or ''
        if not city.strip() and not address.strip():
            missing.append(_missing(
                'city_address', 'مدينة أو عنوان العيادة'))
        if not has_availability_schedule(doctor):
            missing.append(_missing(
                'schedule', 'جدول مواعيد مفعّل'))
        if not has_enabled_fee(doctor):
            missing.append(_missing(
                'fee', 'رسوم كشف معلنة يضعها الطبيب'))
        return missing
    if provider_type == 'nurse':
        from src.models.professional import NurseProfile
        from src.services.home_care import (
            active_services_of, coverage_complete)
        nurse = NurseProfile.query.filter_by(user_id=user_id).first()
        if nurse is None:
            return [_missing('record', 'إنشاء حساب الدور بالتبديل إليه')]
        creds = nurse.credentials if isinstance(
            nurse.credentials, dict) else {}
        if not (nurse.full_name or '').strip():
            missing.append(_missing('name', 'اسم الممرض'))
        if not (nurse.qualification or '').strip():
            missing.append(_missing('qualification', 'المؤهل'))
        if not str(creds.get('phone') or '').strip() \
                and not prof_phones:
            missing.append(_missing('phone', 'هاتف التواصل'))
        if not active_services_of(user_id):
            missing.append(_missing(
                'service', 'خدمة منزلية مفعّلة واحدة على الأقل'))
        if not coverage_complete(user_id):
            missing.append(_missing(
                'coverage', 'تغطية محافظة/مدينة من القائمة المغلقة'))
        return missing
    # منشأة: صيدلية/معمل/أشعة/مستشفى/بنك دم
    if reg is None:
        return [_missing('record', 'إنشاء حساب الدور بالتبديل إليه')]
    if not (reg.legal_name or '').strip():
        missing.append(_missing('legal_name', 'اسم الجهة الحقيقي'))
    if not (reg.phone or '').strip():
        missing.append(_missing('phone', 'هاتف الجهة'))
    if not (reg.city or '').strip():
        missing.append(_missing('city', 'مدينة الجهة'))
    if not (reg.address or '').strip():
        missing.append(_missing('address', 'عنوان الجهة'))
    if not has_offering(user_id, provider_type, reg):
        label = {
            'pharmacy': 'دواء متاح واحد على الأقل في قائمة الصيدلية',
            'lab': 'تحليل متاح واحد على الأقل في قائمة المعمل',
            'radiology_center': 'فحص أشعة متاح واحد على الأقل في القائمة',
            'hospital': 'خدمة مفعّلة أو إعدادات إسعاف/طوارئ مضبوطة',
            'blood_bank': 'خدمة مفعّلة واحدة على الأقل',
        }[provider_type]
        missing.append(_missing('offering', label))
    return missing


def admin_role_state(user_id, provider_type):
    """حالة نشر دور مدير واحد ونواقصه والإجراء التالي — للوحة
    الإدارة وصفحة الدور بنفس الكلمات."""
    reg = _registration(user_id, provider_type)
    exists = reg is not None
    if provider_type == 'doctor':
        from src.models.doctor import Doctor
        exists = Doctor.query.filter_by(
            user_id=user_id).first() is not None
    elif provider_type == 'nurse':
        from src.models.professional import NurseProfile
        exists = NurseProfile.query.filter_by(
            user_id=user_id).first() is not None
    missing = admin_role_missing(user_id, provider_type)
    state = orderable_state(user_id, provider_type) if exists else None
    published = bool(state and state['published'])
    if not exists:
        label, next_action = 'لم يُنشأ بعد', 'بدّل لهذا الدور لإنشاء حسابه'
    elif state['orderable']:
        label, next_action = 'معتمد ظاهر يستقبل', 'إيقاف النشر'
    elif state['reason_code'] == 'accepting_stopped':
        label = 'معتمد ظاهر موقوف الاستقبال'
        next_action = 'فعّل الاستقبال أو أوقف النشر'
    elif published:
        label, next_action = 'منشور لكن غير قابل للطلب', 'استكمل النواقص'
    elif missing:
        label = 'معتمد غير منشور (دور مدير)'
        next_action = 'استكمل البيانات ثم انشر'
    else:
        label = 'معتمد غير منشور (دور مدير)'
        next_action = 'انشر صراحة ليظهر للمرضى'
    return {
        'provider_type': provider_type,
        'label_ar': ROLE_LABELS_AR.get(provider_type, provider_type),
        'exists': exists,
        'is_admin_role': bool(state and state['is_admin_role']),
        'published': published,
        'orderable': bool(state and state['orderable']),
        'state_label_ar': label,
        'reason_ar': state['reason_ar'] if state else None,
        'reason_code': state['reason_code'] if state else 'no_record',
        'missing': missing,
        'next_action_ar': next_action,
    }


def admin_roles_state(user_id):
    return [admin_role_state(user_id, provider_type)
            for provider_type in ADMIN_ROLE_TYPES]
