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
    base = getattr(item, 'patient_price_egp', None) or getattr(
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


def coverage_status_of(user_id):
    complete = coverage_complete(user_id)
    return {
        'complete': complete,
        'message_ar': (COVERAGE_COMPLETE_AR if complete
                       else COVERAGE_INCOMPLETE_AR),
        'coverage': [r.owner_dict()
                     for r in coverage_rows_of(user_id,
                                               active_only=False)],
    }


def receiving_eligible_nurse(user_id, category=None):
    """يستقبل طلبات جديدة: معتمد نشط + خدمة فعلية + تغطية
    هندسية مكتملة. قبل الاكتمال لا استقبال مهما كانت النصية."""
    nurse = eligible_nurse(user_id, category)
    if nurse is None or not coverage_complete(user_id):
        return None
    return nurse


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
