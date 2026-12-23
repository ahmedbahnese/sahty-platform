"""home_care مرحلة 1: أهلية مقدم، تغطية منطقة، عروض، خصوصية مراحل.

فئة رابعة فوق OrderFlow (nursing/home_visit/home_service) فوق
nursing_service_requests القائم. لا أسعار/مقدمين/تقييمات/مدد
مخترعة: السعر التقديري موسوم «تقديري» ومن خدمة المقدم المعلنة
فقط، والنهائي بعرض مقبول فقط. التغطية من provider_services/
provider_profiles.service_areas/city القائمة — لا جدول تغطية جديد
في هذه المرحلة (النصية تكفي للمطابقة المعلنة؛ دفعات منطقة مؤجلة).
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
}
# انتقالات عرض مسموحة خادميًا — لا رجوع من حالة نهائية
OFFER_TRANSITIONS = {
    'pending': {'accepted', 'rejected', 'withdrawn', 'expired',
                'closed'},
    'accepted': set(), 'rejected': set(), 'withdrawn': set(),
    'expired': set(), 'closed': set(),
}
OPEN_FLOW_STATUSES = ('submitted', 'under_review', 'needs_action')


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
    """مقدم معتمد منشور نشط يقدم خدمة منزلية مفعّلة فعلًا — أو None
    (لا طلب/عرض في الفراغ). نفس معيار /api/nursing/nurses القائم:
    NurseProfile.is_active + published + حساب نشط + خدمة مفعّلة."""
    from src.models.user import User
    try:
        user_id = int(user_id)
    except (TypeError, ValueError):
        return None
    nurse = nurse_profile_of(user_id)
    if nurse is None or not nurse.is_active:
        return None
    creds = nurse.credentials if isinstance(nurse.credentials, dict) \
        else {}
    if not creds.get('published', True):
        return None
    if creds.get('accepting_orders') is False:
        return None
    owner = db.session.get(User, user_id)
    if owner is None or not owner.is_active:
        return None
    email = (owner.email or '').strip().lower()
    name = nurse.full_name or ''
    if email.endswith(('@sahty.app', '@sehaty.com', '@example.com')) \
            or 'تجريبي' in name or 'demo' in name.lower():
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


def eligible_covering_nurses(area_label, category=None,
                             exclude_user_id=None):
    """مقدمون مؤهلون يغطون المنطقة المعلنة ويقدمون التصنيف فعلًا."""
    from src.models.professional import NurseProfile
    out = []
    for nurse in NurseProfile.query.filter_by(is_active=True).all():
        if exclude_user_id and nurse.user_id == exclude_user_id:
            continue
        if eligible_nurse(nurse.user_id, category) is None:
            continue
        if not covers(nurse.user_id, area_label):
            continue
        out.append(nurse)
    return out


def any_eligible_nurse(category=None):
    from src.models.professional import NurseProfile
    return any(eligible_nurse(n.user_id, category) is not None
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


def offer_dict(offer, viewer=None):
    data = {
        'id': offer.id, 'order_id': offer.order_id,
        'provider': nurse_public_dict(offer.provider_user_id),
        'provider_service_id': offer.provider_service_id,
        'price_egp': offer.price_egp,
        'price_label': f'{offer.price_egp:g} جنيه',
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
