"""home_care مرحلة 1: أهلية مقدم، تغطية منطقة، عروض، خصوصية مراحل.

فئة رابعة فوق OrderFlow (nursing/home_visit/home_service) فوق
nursing_service_requests القائم. لا أسعار/مقدمين/تقييمات/مدد
مخترعة: السعر التقديري موسوم «تقديري» ومن خدمة المقدم المعلنة
فقط، والنهائي بعرض مقبول فقط. التغطية الهندسية في
provider_coverage (محافظة/مدينة من قائمة مغلقة + نطاق اختياري
1–30كم بمركز داخل نفس المحافظة) — service_areas النصية القائمة
للعرض/توافق الطلبات القديمة فقط ولا تكفي لاستقبال طلبات جديدة.
مسافة خط مستقيم (haversine) ووقت وصول تقديري معلن كتقدير من
إحداثيات موثقة فقط، حساب خادمي بلا إحداثيات خام لأي طرف.
"""
import json
import re
import unicodedata
from datetime import datetime

from src.models.user import db

KIND = 'home_care'
# تصنيفات خدمة التمريض القائمة في provider_foundation
SERVICE_CATEGORIES = ('home_care_stay', 'home_visit', 'care_task',
                      'other')
CATEGORY_LABELS_AR = {
    'home_care_stay': 'تمريض منزلي — إقامة',
    'home_visit': 'زيارة تمريضية منزلية',
    'care_task': 'إجراء تمريضي منزلي',
    'other': 'خدمة رعاية منزلية أخرى',
}
OFFER_LABELS_AR = {
    'pending': 'عرض بانتظار قرارك', 'accepted': 'عرض مقبول',
    'rejected': 'عرض مرفوض', 'withdrawn': 'سحبه المقدم',
    'expired': 'عرض منتهي الصلاحية',
    'closed': 'أُغلق لقبول عرض آخر أو إغلاق الطلب',
    'superseded': 'استُبدل بعرض أحدث من نفس المقدم',
}
# انتقالات عرض مسموحة خادميًا — لا رجوع من حالة نهائية
OFFER_TRANSITIONS = {
    'pending': {'accepted', 'rejected', 'withdrawn', 'expired',
                'closed', 'superseded'},
    'accepted': set(), 'rejected': set(), 'withdrawn': set(),
    'expired': set(), 'closed': set(), 'superseded': set(),
}
OPEN_FLOW_STATUSES = ('submitted', 'under_review', 'needs_action')
# بند 2: أسباب اعتذار مقدم من قائمة إلزامية — الاعتذار يرفض
# عرضه هو فقط، والطلب يبقى مفتوحًا لباقي المقدمين.
PROVIDER_DECLINE_REASONS = {
    'unavailable_time': 'غير متاح في هذا الموعد',
    'outside_area': 'خارج منطقة تغطيتي',
    'price_not_suitable': 'السعر غير مناسب لي',
    'service_not_suitable': 'الخدمة لا تناسب تخصصي',
    'personal_emergency': 'ظرف شخصي طارئ',
    'other': 'سبب آخر',
}
# بند 3: جولات سعر مضاد لكل مقدم على الطلب الواحد
COUNTER_MAX_ROUNDS = 3
PATIENT_PRICE_MAX_EGP = 50000


def short_patient_name(name):
    """اسم مختصر قبل القبول: الأول + حرف من الأخير فقط."""
    parts = [x for x in str(name or '').split() if x]
    if not parts:
        return 'مريض'
    if len(parts) == 1:
        return parts[0]
    return f'{parts[0]} {parts[-1][0]}.'


_CONTACT_RE = re.compile(
    r'(?:https?://\S+|www\.\S+|wa\.me/\S+|'
    r'[\w.+-]+@[\w-]+\.[\w.]+|'
    r'(?:\+?\d[\d\s\-()]{6,}\d))')


def description_without_contact(text):
    """وصف لازم قبل القبول بلا وسيلة تواصل: تُحذف أرقام/روابط/
    بريد كتبها المريض داخل الوصف، ويبقى باقي الوصف كما هو."""
    if not text:
        return None
    cleaned = _CONTACT_RE.sub(' ', str(text))
    cleaned = re.sub(r'\s+', ' ', cleaned).strip(' -—،,')
    return cleaned or None


def normalize_area(value):
    """تطبيع منطقة للمطابقة النصية: همزات/تاء/ياء وتشكيل ومسافات."""
    text = unicodedata.normalize('NFKC', str(value or ''))
    text = re.sub(r'[\u064b-\u0652\u0640]', '', text)
    text = (text.replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا')
            .replace('ة', 'ه').replace('ى', 'ي').replace('ؤ', 'و')
            .replace('ئ', 'ي'))
    text = re.sub(r'[^\w\s]', ' ', text.lower())
    return re.sub(r'\s+', ' ', text).strip()


def area_matches(area_label, areas):
    """مطابقة منطقة معلنة: تساوٍ أو احتواء بعد التطبيع — لا تخمين
    جغرافي ولا مسافة مخترعة. منطقة فارغة عند أي طرف = لا مطابقة."""
    wanted = normalize_area(area_label)
    if not wanted:
        return False
    for area in areas or []:
        have = normalize_area(area)
        if have and (have == wanted or have in wanted
                     or wanted in have):
            return True
    return False


def nurse_profile_of(user_id):
    from src.models.professional import NurseProfile
    if not user_id:
        return None
    return NurseProfile.query.filter_by(user_id=user_id).first()


def provider_profile_of(user_id):
    from src.models.provider_foundation import ProviderProfile
    if not user_id:
        return None
    return ProviderProfile.query.filter_by(
        user_id=user_id, role='nurse').first()


def active_services_of(user_id, category=None):
    from src.models.provider_foundation import ProviderService
    query = ProviderService.query.filter_by(
        user_id=user_id, role='nurse', is_active=True)
    rows = query.order_by(ProviderService.name).all()
    # خدمة منزلية فعلًا: مكان تقديم home أو تصنيف تمريض منزلي قائم
    rows = [r for r in rows
            if 'home' in (r.delivery_places or [])
            or r.category in SERVICE_CATEGORIES]
    if category:
        rows = [r for r in rows if r.category == category]
    return rows


def eligible_nurse(user_id, category=None):
    """مقدم معتمد نشط يقدم خدمة منزلية مفعّلة فعلًا — أو None
    (لا طلب/عرض في الفراغ). نفس بوابة الأطباء حرفيًا: حساب نشط +
    معتمد إن وُجد سجل اعتماد، وpublished ليس شرطًا مستقلًا
    (سجل دور المدير غير المنشور وحده يبقى مخفيًا)."""
    try:
        user_id = int(user_id)
    except (TypeError, ValueError):
        return None
    nurse = nurse_profile_of(user_id)
    if nurse is None or not nurse.is_active:
        return None
    # مصدر الحقيقة الواحد (Phase 2): معتمد + ظاهر + يستقبل فعلًا.
    from src.services.provider_approval import provider_status_effective
    status = provider_status_effective(user_id, 'nurse')
    if not (status['approved'] and status['visible']
            and status['accepting_orders']):
        return None
    if not active_services_of(user_id, category):
        return None
    return nurse


def coverage_areas_of(user_id):
    """مناطق تغطية معلنة من الملف المهني ثم credentials ثم المدينة."""
    areas = []
    profile = provider_profile_of(user_id)
    if profile:
        areas.extend(profile.service_areas or [])
        if profile.city:
            areas.append(profile.city)
    nurse = nurse_profile_of(user_id)
    creds = nurse.credentials if nurse and isinstance(
        nurse.credentials, dict) else {}
    areas.extend(creds.get('service_areas') or [])
    seen, out = set(), []
    for area in areas:
        key = normalize_area(area)
        if key and key not in seen:
            seen.add(key)
            out.append(str(area))
    return out


def covers(user_id, area_label):
    return area_matches(area_label, coverage_areas_of(user_id))


def eligible_covering_nurses(area_label=None, category=None,
                             exclude_user_id=None, governorate=None,
                             city=None, patient_coords=None):
    """مقدمون معتمدون نشطون بخدمة فعلية وتغطية هندسية مكتملة
    تطابق محافظة/مدينة الطلب أو نطاقها داخل نفس المحافظة.
    area_label وحده (توافق) يُستنتج منه محافظة/مدينة إن كان
    مدينة فريدة في القائمة المغلقة، وإلا لا مطابقة مخترعة."""
    from src.models.professional import NurseProfile
    from src.services.coverage_geo import governorate_of_city
    if not governorate or not city:
        gov, cty = governorate_of_city(area_label)
        governorate = governorate or gov
        city = city or cty
    if not governorate or not city:
        return []
    out = []
    for nurse in NurseProfile.query.filter_by(is_active=True).all():
        if exclude_user_id and nurse.user_id == exclude_user_id:
            continue
        if eligible_nurse(nurse.user_id, category) is None:
            continue
        if not match_coverage(nurse.user_id, governorate, city,
                              patient_coords)['matched']:
            continue
        out.append(nurse)
    return out


def any_eligible_nurse(category=None):
    from src.models.professional import NurseProfile
    return any(receiving_eligible_nurse(n.user_id, category)
               is not None
               for n in NurseProfile.query.filter_by(
                   is_active=True).all())


def nurse_public_dict(user_id):
    """بيانات مقدم للعرض: اسم/مؤهل/مدينة/مناطق/تقييم حقيقي فقط."""
    nurse = nurse_profile_of(user_id)
    profile = provider_profile_of(user_id)
    rating = {'average': None, 'count': 0}
    try:
        from src.routes.provider_foundation import _rating_summary
        rating = _rating_summary(user_id, 'nurse')
    except Exception:
        db.session.rollback()
    return {
        'user_id': user_id,
        'name': (profile.display_name if profile
                 and profile.display_name else
                 nurse.full_name if nurse else None),
        'qualification': (profile.specialty if profile
                          and profile.specialty else
                          nurse.qualification if nurse else None),
        'city': profile.city if profile else None,
        'service_areas': coverage_areas_of(user_id),
        'coverage': [row.public_dict()
                     for row in coverage_rows_of(user_id)],
        'coverage_complete': coverage_complete(user_id),
        'rating_summary': rating,
    }


def nurse_phone_of(user_id):
    profile = provider_profile_of(user_id)
    if profile and profile.phones:
        return str(profile.phones[0])
    nurse = nurse_profile_of(user_id)
    creds = nurse.credentials if nurse and isinstance(
        nurse.credentials, dict) else {}
    return str(creds['phone']) if creds.get('phone') else None


def offer_dict(offer, viewer=None, item=None):
    # بند 2 خصوصية: المريض لا يرى اسم مقدم اعتذر عن طلبه —
    # العدد والرسالة العامة فقط (provider_rejections في الطلب).
    anonymize = (
        offer.status == 'rejected'
        and getattr(offer, 'decision_by_role', None) == 'provider'
        and viewer is not None and item is not None
        and item.patient_id == viewer.id)
    data = {
        'id': offer.id, 'order_id': offer.order_id,
        'provider': ({'user_id': None, 'name': None,
                      'qualification': None, 'city': None,
                      'service_areas': [], 'coverage': [],
                      'coverage_complete': None,
                      'rating_summary': {'average': None, 'count': 0}}
                     if anonymize else
                     nurse_public_dict(offer.provider_user_id)),
        'provider_service_id': offer.provider_service_id,
        'price_egp': offer.price_egp,
        'price_label': (f'{offer.price_egp:g} جنيه'
                        if offer.price_egp is not None else None),
        'offer_basis': getattr(offer, 'offer_basis', None)
        or 'provider_offer',
        'counter_of_offer_id': getattr(
            offer, 'counter_of_offer_id', None),
        'counter_round': getattr(offer, 'counter_round', None) or 0,
        'rejection_reason_code': getattr(
            offer, 'rejection_reason_code', None),
        'decision_by_role': getattr(offer, 'decision_by_role', None),
        'duration_minutes': offer.duration_minutes,
        'proposed_datetime': (offer.proposed_datetime.isoformat() + 'Z'
                              if offer.proposed_datetime else None),
        'note': offer.note,
        'status': offer.status,
        'status_label_ar': OFFER_LABELS_AR.get(offer.status,
                                               offer.status),
        'expires_at': (offer.expires_at.isoformat() + 'Z'
                       if offer.expires_at else None),
        'created_at': (offer.created_at.isoformat() + 'Z'
                       if offer.created_at else None),
        'decided_at': (offer.decided_at.isoformat() + 'Z'
                       if offer.decided_at else None),
        'decision_reason': offer.decision_reason,
        'version': getattr(offer, 'version', None) or 1,
        'price_change_reason': getattr(
            offer, 'price_change_reason', None),
        # مسافة مستقيمة/وصول تقديري من مركز تغطية موثق وإحداثيات
        # عنوان المريض الموثقة بموافقته فقط — بلا إحداثيات خام
        **(distance_for_provider(
            offer.provider_user_id,
            patient_coords_of(item) if item is not None else None)
           if item is not None else {
               'distance_km': None,
               'distance_label_ar': 'المسافة غير محددة — لا '
                                    'إحداثيات موثقة للطرفين.',
               'eta': None}),
        'expires_in_minutes': (
            max(0, int((offer.expires_at - datetime.utcnow())
                       .total_seconds() // 60))
            if offer.expires_at and offer.status == 'pending'
            else None),
    }
    return data


def expire_stale_offers(item, now=None):
    """عروض pending انتهت صلاحيتها تصبح expired (كسولًا عند القراءة
    وقبل أي قرار) — لا قبول لعرض منتهٍ أبدًا."""
    from src.models.home_care import OrderOffer
    now = now or datetime.utcnow()
    changed = False
    for offer in OrderOffer.query.filter_by(
            kind=KIND, order_id=item.id, status='pending').all():
        if offer.expires_at and offer.expires_at <= now:
            offer.status = 'expired'
            offer.decided_at = now
            offer.decision_reason = 'انتهت صلاحية العرض'
            changed = True
    return changed


def close_pending_offers(item, reason, except_offer_id=None):
    from src.models.home_care import OrderOffer
    now = datetime.utcnow()
    for offer in OrderOffer.query.filter_by(
            kind=KIND, order_id=item.id, status='pending').all():
        if except_offer_id and offer.id == except_offer_id:
            continue
        offer.status = 'closed'
        offer.decided_at = now
        offer.decision_reason = reason


def provider_rejections_of(item):
    """اعتذارات مقدمين حالية: مقدم اعتذر ولا عرض نشط/مقبول له
    الآن. المريض يرى العدد وسبب الاعتذار الفعلي — بلا اسم
    ولا أي هوية للمعتذر."""
    from src.models.home_care import OrderOffer
    rows = OrderOffer.query.filter_by(
        kind=KIND, order_id=item.id, status='rejected',
        decision_by_role='provider').all()
    active = {o.provider_user_id for o in OrderOffer.query.filter(
        OrderOffer.kind == KIND, OrderOffer.order_id == item.id,
        OrderOffer.status.in_(('pending', 'accepted'))).all()}
    declined = {o.provider_user_id for o in rows
                if o.provider_user_id
                and o.provider_user_id not in active}
    count = len(declined)
    # سبب الاعتذار الفعلي يظهر للمريض حرفيًا دون اسم/هوية المعتذر
    reasons = []
    for row in sorted(rows, key=lambda o: o.id):
        if row.provider_user_id in declined:
            reason = (getattr(row, 'decision_reason', None) or '').strip()
            if reason and reason not in reasons:
                reasons.append(reason)
    return {
        'count': count,
        'reasons_ar': reasons,
        'reason_ar': reasons[0] if reasons else None,
        'message_ar': (
            'مقدم خدمة اعتذر عن الطلب' if count == 1 else
            f'{count} من مقدمي الخدمة اعتذروا عن الطلب'
            if count else None),
        # الطلب مفتوح ما لم يُقبل عرض/يلغِ المريض — الاعتذار
        # وحده لا يقفل ولا يلغي أبدًا
        'order_still_open': True,
    }


def declined_provider_ids(item):
    from src.models.home_care import OrderOffer
    active = {o.provider_user_id for o in OrderOffer.query.filter(
        OrderOffer.kind == KIND, OrderOffer.order_id == item.id,
        OrderOffer.status.in_(('pending', 'accepted'))).all()}
    return {o.provider_user_id for o in OrderOffer.query.filter_by(
        kind=KIND, order_id=item.id, status='rejected',
        decision_by_role='provider').all()
        if o.provider_user_id and o.provider_user_id not in active}


def decline_offer(item, provider_user_id, reason_code, note=None,
                  now=None):
    """بند 2: «مش هقدر أخدم الطلب ده» — عرض المقدم وحده يصبح
    rejected بسبب من قائمة إلزامية ووقت ومقدم، أو صف اعتذار
    بلا سعر إن لم يعرض أصلًا. حالة الطلب ودفعات توزيعه لا
    تُمس هنا أبدًا. يرجع (offer, error_ar)."""
    from src.models.home_care import OrderOffer
    if reason_code not in PROVIDER_DECLINE_REASONS:
        return None, ('اختر سبب الاعتذار من القائمة — '
                      'السبب إلزامي.')
    note = (note or '').strip()[:500] or None
    if reason_code == 'other' and not note:
        return None, 'اكتب سبب الاعتذار الآخر.'
    now = now or datetime.utcnow()
    mine = OrderOffer.query.filter_by(
        kind=KIND, order_id=item.id,
        provider_user_id=provider_user_id).order_by(
            OrderOffer.id.asc()).all()
    if any(o.status == 'accepted' for o in mine):
        return None, 'عرضك مقبول بالفعل — الاعتذار قبل القبول فقط.'
    active = next((o for o in reversed(mine)
                   if o.status == 'pending'), None)
    if active is not None:
        offer = active
    elif mine and mine[-1].status == 'rejected' and \
            mine[-1].decision_by_role == 'provider':
        offer = mine[-1]  # اعتذار مكرر: نفس الصف، تحديث سبب/وقت
    else:
        offer = OrderOffer(
            kind=KIND, order_id=item.id,
            provider_user_id=provider_user_id, price_egp=None,
            offer_basis='provider_declined',
            version=max([o.version or 1 for o in mine] + [0]) + 1)
        db.session.add(offer)
    offer.status = 'rejected'
    offer.decided_at = now
    offer.decision_by_role = 'provider'
    offer.rejection_reason_code = reason_code
    offer.decision_reason = (
        PROVIDER_DECLINE_REASONS[reason_code]
        + (f' — {note}' if note else ''))
    return offer, None


def order_close_allowed(item, to_flow, actor=None):
    """بند 2: إغلاق طلب home_care فقط بقبول عرض (اكتمال بعده)
    أو إلغاء المريض نفسه أو كل العروض مغلقة بلا نشط وبلا دفعة
    توزيع منتظرة. رفض/اعتذار مقدم واحد لا يغلق الطلب أبدًا."""
    from src.models.home_care import OrderOffer
    if to_flow == 'completed':
        return bool(getattr(item, 'accepted_offer_id', None)
                    or getattr(item, 'nurse_id', None))
    if to_flow == 'cancelled' and actor is not None \
            and getattr(actor, 'id', None) == item.patient_id:
        return True
    if getattr(item, 'accepted_offer_id', None) \
            or getattr(item, 'nurse_id', None):
        # اتفاق مقبول قائم: إغلاقه بمساراته (إلغاء متدرج/تقرير)
        return to_flow in ('cancelled', 'completed')
    # انتهاء نافذة العروض بالوقت إغلاق زمني لا بسبب رفض مقدم
    if to_flow == 'expired' and getattr(item, 'expires_at', None) \
            and item.expires_at < datetime.utcnow():
        return True
    offers = OrderOffer.query.filter_by(
        kind=KIND, order_id=item.id).all()
    if any(o.status == 'pending' for o in offers):
        return False
    # دفعة توزيع منتظرة = مقدمون لم يصلهم الطلب بعد
    if getattr(item, 'dispatch_next_at', None) is not None:
        return False
    # «كل العروض مغلقة» تعني كل مستلم/موجّه له حسم موقفه فعلًا
    # (اعتذر/أُغلق عرضه) — مستلم لم يرد بعد فرصة قائمة تمنع
    # الإغلاق، فاعتذار واحد من عدة مقدمين لا يقفل أبدًا.
    terminal = {o.provider_user_id for o in offers if o.status in (
        'rejected', 'closed', 'withdrawn', 'expired', 'accepted')}
    waiting = [uid for uid in dispatch_recipients_of(item)
               if uid != item.patient_id and uid not in terminal]
    if waiting:
        return False
    requested = getattr(item, 'requested_nurse_id', None)
    if requested and requested not in terminal:
        return False
    return True


def patient_price_of(item):
    """سعر المريض الرسمي (بند 3) مع مرآة التوافق القديمة."""
    amount = getattr(item, 'patient_price_amount', None)
    if amount is None:
        amount = getattr(item, 'patient_price_egp', None)
    return amount


def patient_price_payload(item):
    amount = patient_price_of(item)
    set_at = getattr(item, 'patient_price_set_at', None)
    return {
        'patient_price_amount': amount,
        'patient_price_currency': (
            getattr(item, 'patient_price_currency', None) or 'EGP'),
        'patient_price_note': getattr(
            item, 'patient_price_note', None),
        'patient_price_set_at': (
            set_at.isoformat() + 'Z' if set_at else None),
        'patient_price_label_ar': (
            f'سعر حدده المريض: {amount:g} جنيه — سعر تقديري قابل '
            'للتفاوض، والنهائي بعرض مقبول فقط'
            if amount is not None else
            'المريض لم يحدد سعرًا — قدّم عرضك بسعرك'),
    }


def validate_patient_price(item, amount):
    """حدود سعر المريض: موجب بلا صفر/سالب، وسقف ضد الخطأ
    الكتابي (3 أضعاف التقديري المعلن إن وجد وإلا سقف ثابت).
    يرجع (قيمة مقربة, خطأ عربي)."""
    try:
        value = round(float(amount), 2)
    except (TypeError, ValueError):
        return None, 'اكتب السعر بالجنيه أو اتركه فارغًا.'
    if value <= 0:
        return None, 'السعر لازم يكون أكبر من صفر — لا صفر ولا سالب.'
    estimated = getattr(item, 'price_snapshot', None) \
        if item is not None else None
    cap = (round(float(estimated) * 3, 2) if estimated
           else PATIENT_PRICE_MAX_EGP)
    if value > cap:
        return None, f'السعر أعلى من الحد المسموح ({cap:g} جنيه).'
    return value, None


def set_patient_price(item, amount, note=None, now=None):
    """حفظ سعر المريض ومرآة التوافق معًا — لا نهائي ولا مقفل."""
    now = now or datetime.utcnow()
    item.patient_price_amount = amount
    item.patient_price_egp = amount
    item.patient_price_currency = 'EGP'
    if note is not None:
        item.patient_price_note = note.strip()[:500] or None
    item.patient_price_set_at = now
    return now


def log_access(item, viewer, level, fields, context='detail'):
    """سجل وصول: من/مستوى/أسماء حقول فقط — لا قيم طبية أو عنوان."""
    if viewer is None:
        return
    from src.models.home_care import DataAccessLog
    from src.services.order_flow import current_role
    db.session.add(DataAccessLog(
        kind=KIND, order_id=item.id, viewer_user_id=viewer.id,
        viewer_role=current_role(viewer), access_level=level,
        fields_json=json.dumps(list(fields), ensure_ascii=False),
        context=context))
    db.session.commit()


def approx_time_label(item):
    """وقت تقريبي قبل القبول: تاريخ + فترة يوم، بلا ساعة دقيقة."""
    when = getattr(item, 'scheduled_at', None) or getattr(
        item, 'proposed_datetime', None)
    if not when:
        return None
    period = ('صباحًا' if when.hour < 12 else
              'ظهرًا' if when.hour < 17 else 'مساءً')
    return f'{when.date().isoformat()} {period} (تقريبي)'


def access_level_of(user, item):
    """full لصاحب الطلب/المسند بعد القبول/إدارة، preview لمقدم
    مؤهل قبل القبول، None لغيرهم."""
    from src.services import order_flow as of
    if user is None:
        return None
    if of.is_admin(user):
        return 'full'
    if item.patient_id == user.id:
        return 'full'
    if item.nurse_id and item.nurse_id == user.id:
        return 'full'
    if of.current_role(user) == 'nurse' and \
            of.can_access_order(user, KIND, item):
        return 'preview'
    return None


# ── مرحلة 2: إلغاء متدرج/رفع سعر/دفعات/هدوء/تقرير ─────────────
# سياسة افتراضية معلنة تُحفظ نسختها داخل الطلب عند الإرسال فلا
# تتغير بأثر رجعي. بلا بوابة دفع: مبلغ مستحق معلن فقط، لا خصم مدعى.
CANCELLATION_POLICY = {
    'free_until_hours': 4,
    'tiers': [
        {'min_hours': 4, 'percent': 0},
        {'min_hours': 2, 'percent': 25},
        {'min_hours': 1, 'percent': 50},
        {'min_hours': 0, 'percent': 100},
    ],
    'label_ar': 'الإلغاء مجاني حتى 4 ساعات قبل الموعد، ثم 25% '
                'حتى ساعتين، و50% حتى ساعة، و100% قبل الموعد '
                'بأقل من ساعة. لا خصم إلكتروني — أي مبلغ مستحق '
                'يُتفق على تحصيله مباشرة.',
}
DISPATCH_BATCH_SIZE = 10
DISPATCH_BATCH_WAIT_MINUTES = 20
DISPATCH_MAX_BATCHES = 3
PRICE_RAISE_MAX_COUNT = 3
PRICE_RAISE_MIN_GAP_MINUTES = 10
QUIET_START_HOUR = 23
QUIET_END_HOUR = 7


def policy_of(item):
    try:
        data = json.loads(
            getattr(item, 'cancellation_policy_json', None) or '{}')
        if isinstance(data, dict) and data.get('tiers'):
            return data
    except Exception:
        pass
    return CANCELLATION_POLICY


def cancellation_quote(item, now=None):
    """مبلغ إلغاء قبل التنفيذ: قبل قبول عرض أو بلا موعد = مجاني.
    النسبة من السعر النهائي المقبول فقط، بالمدة المتبقية للموعد."""
    now = now or datetime.utcnow()
    policy = policy_of(item)
    when = getattr(item, 'scheduled_at', None) or getattr(
        item, 'proposed_datetime', None)
    total = getattr(item, 'total_egp', None)
    hours_left = ((when - now).total_seconds() / 3600
                  if when else None)
    percent = 0
    if total is not None and hours_left is not None:
        for tier in sorted(policy['tiers'],
                           key=lambda t: -t['min_hours']):
            if hours_left >= tier['min_hours']:
                percent = tier['percent']
                break
        else:
            percent = 100
    fee = round((total or 0) * percent / 100, 2) if percent else 0
    return {
        'percent': percent, 'fee_egp': fee,
        'total_egp': total, 'hours_left': (
            round(hours_left, 2) if hours_left is not None else None),
        'policy_label_ar': policy.get('label_ar'),
        'label_ar': (
            'الإلغاء مجاني دلوقتي — مفيش رسوم عليك.' if not fee
            else f'الإلغاء دلوقتي عليه {fee:g} جنيه '
                 f'({percent}% من قيمة الخدمة) لأن الموعد قرب. '
                 'مفيش خصم إلكتروني — المبلغ مستحق بالاتفاق المباشر.'),
    }


def price_raise_bounds(item):
    """حدود رفع سعر المريض خادميًا: أدنى = التقديري/الحالي، أقصى
    = 3 أضعاف الأساس (منع خطأ كتابي 200→20000). بلا أساس معلن:
    سقف ثابت معلن 50000 ولا رقم مخترع كسعر معتاد."""
    base = patient_price_of(item) or getattr(
        item, 'price_snapshot', None)
    if base:
        return {'min_egp': round(float(base), 2),
                'max_egp': round(float(base) * 3, 2), 'base_egp': base}
    return {'min_egp': 1, 'max_egp': 50000, 'base_egp': None}


def area_price_range(item, days=90, min_offers=5):
    """نطاق سعر منطقة من عروض مقبولة حقيقية فقط (نفس تصنيف ومنطقة
    مطابقة وآخر 90 يومًا). بيانات ناقصة = رسالة صريحة بلا رقم."""
    from datetime import timedelta as _td

    from src.models.home_care import OrderOffer
    from src.models.professional import NursingServiceRequest
    since = datetime.utcnow() - _td(days=days)
    prices = []
    rows = (OrderOffer.query
            .join(NursingServiceRequest,
                  NursingServiceRequest.id == OrderOffer.order_id)
            .filter(OrderOffer.kind == KIND,
                    OrderOffer.status == 'accepted',
                    OrderOffer.decided_at >= since,
                    NursingServiceRequest.service_category
                    == item.service_category).all())
    for offer in rows:
        order = db.session.get(NursingServiceRequest, offer.order_id)
        if order and area_matches(item.area_label,
                                  [order.area_label or '']):
            prices.append(float(offer.price_egp))
    if len(prices) < min_offers:
        return {'available': False, 'count': len(prices),
                'message': 'لا توجد بيانات كافية عن أسعار منطقتك'}
    prices.sort()
    return {'available': True, 'count': len(prices),
            'min_egp': prices[0], 'max_egp': prices[-1],
            'median_egp': prices[len(prices) // 2],
            'message': f'أسعار مقبولة فعلًا في منطقتك آخر {days} '
                       f'يومًا ({len(prices)} عرضًا مقبولًا)'}


def sorted_covering_nurses(area_label=None, category=None,
                           exclude_user_id=None, governorate=None,
                           city=None, patient_coords=None):
    """ترتيب دفعات/عرض: مسافة مستقيمة موثقة أولًا (غير المحددة
    أخيرًا)، ثم تقييم حقيقي، ثم آخر نشاط، ثم الأقدم تسجيلًا.
    لا مسافة/تقييم مخترع: الناقص يذهب للخلف لا لرقم وهمي."""
    nurses = eligible_covering_nurses(
        area_label, category, exclude_user_id,
        governorate=governorate, city=city,
        patient_coords=patient_coords)
    return sorted(nurses, key=lambda n: provider_sort_key(
        n.user_id, patient_coords))


def provider_sort_key(user_id, patient_coords=None):
    dist = distance_for_provider(user_id, patient_coords)[
        'distance_km']
    summary = nurse_public_dict(user_id)['rating_summary']
    nurse = nurse_profile_of(user_id)
    created = nurse.created_at if nurse else None
    return (
        dist is None, dist or 0,
        -(summary.get('average') or 0),
        -(summary.get('count') or 0),
        -(last_activity_of(user_id).timestamp()
          if last_activity_of(user_id) else 0),
        created.timestamp() if created else 0,
        user_id or 0,
    )


def dispatch_recipients_of(item):
    try:
        data = json.loads(
            getattr(item, 'dispatch_recipients_json', None) or '[]')
        return [int(x) for x in data] if isinstance(data, list) else []
    except Exception:
        return []


def start_dispatch(item, covering_user_ids, now=None):
    """دفعة أولى محدودة؛ الباقي عند عدم وصول عرض (advance)."""
    now = now or datetime.utcnow()
    from datetime import timedelta as _td
    first = list(covering_user_ids)[:DISPATCH_BATCH_SIZE]
    item.dispatch_batch = 1
    item.dispatch_status = ('batch_1' if len(covering_user_ids)
                            > len(first) else 'all_covering')
    item.dispatch_recipients_json = json.dumps(first)
    item.dispatch_next_at = (
        now + _td(minutes=DISPATCH_BATCH_WAIT_MINUTES)
        if item.dispatch_status == 'batch_1' else None)
    return first


def advance_dispatch(item, now=None):
    """توسيع دفعة عند استحقاقها وعدم وجود عرض معلق: دفعة تالية من
    المغطّين، ثم توسيع لمدينة المقدم المعلنة، بحد أقصى 3 دفعات.
    يرجع معرفات جدد لإشعارهم أو [] — لا إرسال لكل المسجلين."""
    from datetime import timedelta as _td

    from src.models.home_care import OrderOffer
    now = now or datetime.utcnow()
    if getattr(item, 'dispatch_mode', None) != 'open':
        return []
    if not item.dispatch_next_at or item.dispatch_next_at > now:
        return []
    if (item.dispatch_batch or 0) >= DISPATCH_MAX_BATCHES:
        item.dispatch_status = 'no_more_batches'
        item.dispatch_next_at = None
        return []
    if OrderOffer.query.filter_by(
            kind=KIND, order_id=item.id, status='pending').first():
        item.dispatch_next_at = now + _td(
            minutes=DISPATCH_BATCH_WAIT_MINUTES)
        return []
    already = dispatch_recipients_of(item)
    covering = [n.user_id for n in sorted_covering_nurses(
        item.area_label, item.service_category,
        exclude_user_id=item.patient_id,
        governorate=getattr(item, 'governorate', None),
        city=getattr(item, 'city', None),
        patient_coords=patient_coords_of(item))]
    fresh = [uid for uid in covering if uid not in already]
    # لا توسيع خارج المحافظة أبدًا: النطاق يوسّع داخل محافظة
    # الطلب فقط وهو داخل match_coverage أصلًا، فلا مرحلة أوسع.
    batch = fresh[:DISPATCH_BATCH_SIZE]
    item.dispatch_batch = (item.dispatch_batch or 1) + 1
    item.dispatch_recipients_json = json.dumps(already + batch)
    if batch:
        item.dispatch_status = f'batch_{item.dispatch_batch}'
        item.dispatch_next_at = (
            now + _td(minutes=DISPATCH_BATCH_WAIT_MINUTES)
            if item.dispatch_batch < DISPATCH_MAX_BATCHES else None)
    else:
        item.dispatch_status = 'no_provider'
        item.dispatch_next_at = None
    return batch


def cairo_now(now_utc=None):
    from zoneinfo import ZoneInfo
    now_utc = now_utc or datetime.utcnow()
    return now_utc.replace(tzinfo=ZoneInfo('UTC')).astimezone(
        ZoneInfo('Africa/Cairo'))


def quiet_until_utc(now_utc=None):
    """هدوء مقدمين 23:00–07:00 القاهرة لغير العاجل: يرجع وقت
    انتهاء الهدوء UTC أو None خارج الهدوء."""
    from datetime import timedelta as _td
    from zoneinfo import ZoneInfo
    local = cairo_now(now_utc)
    if QUIET_END_HOUR <= local.hour < QUIET_START_HOUR:
        return None
    end = local.replace(hour=QUIET_END_HOUR, minute=0, second=0,
                        microsecond=0)
    if local.hour >= QUIET_START_HOUR:
        end += _td(days=1)
    return end.astimezone(ZoneInfo('UTC')).replace(tzinfo=None)


def visit_report_of(item):
    try:
        data = json.loads(
            getattr(item, 'visit_report_json', None) or 'null')
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def change_request_of(item):
    try:
        data = json.loads(
            getattr(item, 'change_request_json', None) or 'null')
        return data if isinstance(data, dict) else None
    except Exception:
        return None


# ── تغطية هندسية: اكتمال/مطابقة/مسافة/وصول تقديري ──────────
COVERAGE_INCOMPLETE_AR = (
    'تغطيتك الهندسية غير مكتملة — لن تستقبل طلبات رعاية منزلية '
    'جديدة حتى تختار محافظة ومدينة من القائمة وتحفظ التغطية. '
    'مناطق الخدمة النصية وحدها لا تكفي لاستقبال الطلبات.')
COVERAGE_COMPLETE_AR = (
    'تغطيتك الهندسية مكتملة — تستقبل طلبات جديدة في محافظتك '
    'ومدينتك، وداخل نطاقك إن حددته. تعديل التغطية لا يؤثر على '
    'طلبات قائمة.')


def coverage_rows_of(user_id, active_only=True):
    from src.models.home_care import ProviderCoverage, \
        ensure_home_care_tables
    ensure_home_care_tables()
    if not user_id:
        return []
    query = ProviderCoverage.query.filter_by(
        provider_user_id=user_id, role='nurse')
    if active_only:
        query = query.filter_by(is_active=True)
    return query.order_by(ProviderCoverage.governorate,
                          ProviderCoverage.city).all()


def coverage_complete(user_id):
    """اكتمال = صف نشط واحد على الأقل بمحافظة/مدينة من القائمة
    المغلقة (النطاق/المركز اختياريان معًا)."""
    from src.services.coverage_geo import (
        canonical_city, canonical_governorate)
    for row in coverage_rows_of(user_id):
        gov = canonical_governorate(row.governorate)
        if gov and canonical_city(gov, row.city):
            return True
    return False


def home_care_receiving_reason(user_id, category=None,
                               governorate=None, city=None,
                               patient_coords=None):
    """سبب واحد فقط لعدم استقبال زيارة منزلية — نفس السبب في
    لوحة الممرض ولوحة الإدارة ورفض العرض، بلا رسائل متعارضة.
    الأولوية: اعتماد/نشر، إيقاف استقبال، خدمة، تغطية، منطقة."""
    from src.services.provider_approval import provider_status_effective
    status = provider_status_effective(user_id, 'nurse')
    if not (status['approved'] and status['visible']):
        return {'receiving': False, 'code': status['reason_code'],
                'reason_ar': status['reason_ar']}
    if not status['accepting_orders']:
        return {'receiving': False, 'code': 'accepting_stopped',
                'reason_ar': status['reason_ar']}
    if not active_services_of(user_id, category):
        return {'receiving': False, 'code': 'no_active_service',
                'reason_ar': 'لا خدمة منزلية مفعّلة — فعّل خدمة '
                             'منزلية من خدماتك لاستقبال الطلبات.'}
    if not coverage_complete(user_id):
        return {'receiving': False, 'code': 'coverage_incomplete',
                'reason_ar': COVERAGE_INCOMPLETE_AR}
    if governorate and city and not match_coverage(
            user_id, governorate, city, patient_coords)['matched']:
        return {'receiving': False, 'code': 'outside_coverage',
                'reason_ar': 'محافظة/مدينة الطلب خارج تغطيتك '
                             'الهندسية المعلنة.'}
    return {'receiving': True, 'code': 'receiving',
            'reason_ar': COVERAGE_COMPLETE_AR}


def coverage_status_of(user_id):
    complete = coverage_complete(user_id)
    reason = home_care_receiving_reason(user_id)
    return {
        'complete': complete,
        'receiving': reason['receiving'],
        'reason_code': reason['code'],
        'reason_ar': reason['reason_ar'],
        'message_ar': reason['reason_ar'],
        'coverage': [r.owner_dict()
                     for r in coverage_rows_of(user_id,
                                               active_only=False)],
    }


def receiving_eligible_nurse(user_id, category=None):
    """يستقبل طلبات جديدة = قابل للطلب بالتعريف الواحد
    (services/orderable): معتمد ظاهر يستقبل + خدمة فعلية +
    تغطية هندسية مكتملة. قبل الاكتمال لا استقبال."""
    try:
        user_id = int(user_id)
    except (TypeError, ValueError):
        return None
    from src.services.orderable import orderable_state
    if not orderable_state(
            user_id, 'nurse', category=category)['orderable']:
        return None
    return nurse_profile_of(user_id)

def replace_coverage(user_id, entries):
    """استبدال تغطية المقدم كاملة بتحقق خادمي ذري: أي خطأ يرفض
    الكل ويبقي القديمة. يرجع (rows, error_ar). لا يمس طلبات
    قائمة — مستلموها لقطة وقت الإنشاء."""
    from src.models.home_care import ProviderCoverage, \
        ensure_home_care_tables
    from src.services.coverage_geo import validate_coverage_entry
    ensure_home_care_tables()
    if not isinstance(entries, list) or len(entries) > 20:
        return None, 'أرسل قائمة تغطية حتى 20 منطقة.'
    validated, seen = [], set()
    for entry in entries:
        values, error = validate_coverage_entry(entry)
        if error:
            return None, error
        key = (values['governorate'], values['city'])
        if key in seen:
            return None, 'منطقة تغطية مكررة لنفس المحافظة والمدينة.'
        seen.add(key)
        validated.append(values)
    ProviderCoverage.query.filter_by(
        provider_user_id=user_id, role='nurse').delete(
            synchronize_session=False)
    rows = []
    for values in validated:
        row = ProviderCoverage(provider_user_id=user_id,
                               role='nurse', **values)
        db.session.add(row)
        rows.append(row)
    db.session.flush()
    return rows, None


def patient_coords_of(item):
    """إحداثيات عنوان المريض الموثقة بموافقته الصريحة فقط من
    لقطة العنوان — بلا موافقة/قيم صالحة داخل مصر ترجع None
    ولا تُحسب أي مسافة. لا تخرج خامًا لأي مقدم."""
    if item is None:
        return None
    try:
        snap = json.loads(
            getattr(item, 'address_snapshot_json', None) or '{}')
    except Exception:
        return None
    if not isinstance(snap, dict) or snap.get('consent') is not True:
        return None
    from src.geo import parse_coords
    return parse_coords(snap.get('latitude'), snap.get('longitude'))


def match_coverage(user_id, governorate, city, patient_coords=None):
    """مطابقة هندسية: محافظة الطلب = محافظة التغطية دائمًا،
    و(مدينة مطابقة أو إحداثيات المريض داخل النطاق). النطاق
    يوسّع داخل نفس المحافظة فقط — لا عبور محافظات أبدًا."""
    from src.services.coverage_geo import (
        canonical_city, canonical_governorate,
        straight_line_distance_km)
    gov = canonical_governorate(governorate)
    cty = canonical_city(gov, city) if gov else None
    if gov is None or cty is None:
        return {'matched': False, 'match_type': None,
                'distance_km': None}
    best = None
    for row in coverage_rows_of(user_id):
        if canonical_governorate(row.governorate) != gov:
            continue
        dist = straight_line_distance_km(
            (row.center_lat, row.center_lng), patient_coords)
        city_match = normalize_area(row.city) == normalize_area(cty)
        radius_match = bool(
            row.radius_km is not None and dist is not None
            and dist <= float(row.radius_km))
        if city_match or radius_match:
            candidate = {
                'matched': True,
                'match_type': 'city' if city_match else 'radius',
                'distance_km': dist,
                'governorate': gov, 'city': row.city,
                'radius_km': row.radius_km,
            }
            if best is None or (
                    candidate['distance_km'] is not None and (
                        best['distance_km'] is None
                        or candidate['distance_km']
                        < best['distance_km'])):
                best = candidate
    return best or {'matched': False, 'match_type': None,
                    'distance_km': None}


def covers_order(user_id, item):
    """هل يغطي المقدم طلبًا قائمًا هندسيًا؟ طلب قديم بلا
    محافظة/مدينة يبقى بمطابقته النصية القائمة حتى لا يتأثر
    تعديل التغطية على طلبات قائمة."""
    gov = getattr(item, 'governorate', None)
    city = getattr(item, 'city', None)
    if gov and city:
        return match_coverage(
            user_id, gov, city, patient_coords_of(item))['matched']
    return covers(user_id, getattr(item, 'area_label', None))


def distance_for_provider(user_id, patient_coords=None):
    """أقرب مسافة مستقيمة من مركز تغطية موثق للمقدم إلى
    إحداثيات المريض الموثقة + وصول تقديري معلن — أو لا رقم."""
    from src.services.coverage_geo import (
        distance_payload, straight_line_distance_km)
    distances = []
    for row in coverage_rows_of(user_id):
        dist = straight_line_distance_km(
            (row.center_lat, row.center_lng), patient_coords)
        if dist is not None:
            distances.append(dist)
    return distance_payload(min(distances) if distances else None)


def last_activity_of(user_id):
    """آخر نشاط موثق: آخر دخول، وإلا آخر تحديث ملف مهني."""
    from src.models.user import User
    user = db.session.get(User, user_id) if user_id else None
    if user is not None and user.last_login:
        return user.last_login
    profile = provider_profile_of(user_id)
    return profile.updated_at if profile else None
