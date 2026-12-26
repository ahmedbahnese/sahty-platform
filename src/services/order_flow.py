"""OrderFlow Core: طبقة موحدة فوق lab_requests وradiology_requests
وpharmacy_orders — قواعد كل خدمة منفصلة (lab/radiology/pharmacy
config) وصلاحيات لا تتداخل، بلا جدول orders وبلا حذف/استبدال.

حالات موحدة تترجم الحالات القائمة ولا تستبدلها فجأة: flow_status
يُخزَّن عند انتقالات OrderFlow، وإن غاب يُشتق من الحالة الأصلية.
قبول الجهة ≠ موعد/سعر نهائي: appointment_state وprice_state منفصلان.
لا أسعار/تحضير/مدد مخترعة: الفارغ يبقى «يحدد عند الطلب» ويحتاج
تأكيد الجهة ثم موافقة المريض الصريحة قبل التنفيذ بسعر جديد.
"""
import json
import math
import os
from datetime import datetime, timedelta

from flask import g

from src.models.user import db

# ── قاموس الحالات الموحد الواحد ──────────────────────────────
FLOW_STATUSES = (
    'draft', 'submitted', 'under_review', 'needs_action', 'accepted',
    'scheduled', 'in_progress', 'ready', 'completed', 'rejected',
    'cancelled', 'expired',
)
STATUS_LABELS_AR = {
    'draft': 'مسودة', 'submitted': 'تم الإرسال',
    'under_review': 'قيد المراجعة', 'needs_action': 'يحتاج إجراء منك',
    'accepted': 'قبلته الجهة', 'scheduled': 'الموعد مؤكد',
    'in_progress': 'قيد التنفيذ', 'ready': 'جاهز للاستلام',
    'completed': 'مكتمل', 'rejected': 'مرفوض',
    'cancelled': 'ملغي', 'expired': 'منتهي',
}
PRICE_STATES = ('estimated', 'provider_confirmed',
                'patient_accepted', 'locked')
PRICE_LABELS_AR = {
    'estimated': 'سعر تقديري من أسعار الجهة المعلنة',
    'provider_confirmed': 'سعر أكدته الجهة — يحتاج موافقتك',
    'patient_accepted': 'وافقت على السعر',
    'locked': 'سعر نهائي مقفل',
}

# ترجمة الحالة الأصلية لكل نوع → موحدة (لا تُغيَّر القيم الأصلية)
LEGACY_TO_FLOW = {
    'lab': {
        'requested': 'submitted', 'approved': 'accepted',
        'sample_collected': 'in_progress',
        'results_uploaded': 'ready', 'completed': 'completed',
        'rejected': 'rejected', 'cancelled': 'cancelled',
    },
    'radiology': {
        'requested': 'submitted', 'approved': 'accepted',
        'images_uploaded': 'in_progress',
        'report_uploaded': 'ready', 'shared': 'completed',
        'rejected': 'rejected', 'cancelled': 'cancelled',
    },
    'pharmacy': {
        'pending': 'submitted', 'confirmed': 'accepted',
        'dispensed': 'ready', 'out_for_delivery': 'in_progress',
        'delivered': 'completed', 'cancelled': 'cancelled',
        'rejected': 'rejected',
    },
    # home_care مرحلة 1 فوق nursing_service_requests القائم
    'home_care': {
        'PENDING': 'submitted', 'UNDER_REVIEW': 'under_review',
        'ACCEPTED': 'accepted', 'SCHEDULED': 'scheduled',
        'IN_PROGRESS': 'in_progress', 'COMPLETED': 'completed',
        'REJECTED': 'rejected', 'CANCELLED': 'cancelled',
    },
}
# الحالة الأصلية المقابلة عند انتقال موحد (لتوافق الصفحات القديمة)
FLOW_TO_LEGACY = {
    'lab': {
        'submitted': 'requested', 'under_review': 'requested',
        'needs_action': 'requested', 'accepted': 'approved',
        'scheduled': 'approved', 'in_progress': 'approved',
        'ready': 'results_uploaded', 'completed': 'completed',
        'rejected': 'rejected', 'cancelled': 'cancelled',
        'expired': 'cancelled',
    },
    'radiology': {
        'submitted': 'requested', 'under_review': 'requested',
        'needs_action': 'requested', 'accepted': 'approved',
        'scheduled': 'approved', 'in_progress': 'approved',
        'ready': 'report_uploaded', 'completed': 'shared',
        'rejected': 'rejected', 'cancelled': 'cancelled',
        'expired': 'cancelled',
    },
    'pharmacy': {
        'submitted': 'pending', 'under_review': 'pending',
        'needs_action': 'pending', 'accepted': 'confirmed',
        'scheduled': 'confirmed', 'in_progress': 'confirmed',
        'ready': 'dispensed', 'completed': 'delivered',
        'rejected': 'rejected', 'cancelled': 'cancelled',
        'expired': 'cancelled',
    },
    'home_care': {
        'submitted': 'PENDING', 'under_review': 'UNDER_REVIEW',
        'needs_action': 'UNDER_REVIEW', 'accepted': 'ACCEPTED',
        'scheduled': 'SCHEDULED', 'in_progress': 'IN_PROGRESS',
        'ready': 'IN_PROGRESS', 'completed': 'COMPLETED',
        'rejected': 'REJECTED', 'cancelled': 'CANCELLED',
        'expired': 'CANCELLED',
    },
}

# انتقالات مسموحة لكل نوع — منع الانتقال العشوائي خادميًا
_COMMON = {
    'draft': {'submitted', 'cancelled'},
    'submitted': {'under_review', 'needs_action', 'accepted',
                  'rejected', 'cancelled', 'expired'},
    'under_review': {'needs_action', 'accepted', 'rejected',
                     'cancelled', 'expired'},
    'needs_action': {'submitted', 'under_review', 'accepted',
                     'rejected', 'cancelled', 'expired'},
    'accepted': {'scheduled', 'in_progress', 'needs_action',
                 'cancelled', 'expired'},
    'scheduled': {'in_progress', 'needs_action', 'cancelled',
                  'expired'},
    'in_progress': {'ready', 'completed', 'needs_action',
                    'cancelled'},
    'ready': {'completed', 'cancelled'},
    'completed': set(), 'rejected': set(), 'cancelled': set(),
    'expired': set(),
}
ALLOWED_TRANSITIONS = {kind: dict(_COMMON)
                       for kind in ('lab', 'radiology', 'pharmacy',
                                    'home_care')}
# home_care مرحلة 2: ready = انتهت الخدمة وبانتظار إغلاق بتقرير
# زيارة وتأكيد مريض؛ القبول فقط بقبول عرض ذريًا — الانتقال العام
# لـaccepted محظور في المسار، وin_progress بوصول موثق فقط.
ALLOWED_TRANSITIONS['home_care']['in_progress'] = {
    'ready', 'needs_action', 'cancelled'}
ALLOWED_TRANSITIONS['home_care']['ready'] = {'completed'}
ALLOWED_TRANSITIONS['home_care']['accepted'] = {
    'scheduled', 'in_progress', 'needs_action', 'cancelled'}
# الصيدلية: لا موعد فحص؛ الاستلام/التوصيل عبر ready/in_progress
ALLOWED_TRANSITIONS['pharmacy']['accepted'] = {
    'in_progress', 'ready', 'needs_action', 'cancelled', 'expired'}

# ── إعدادات كل خدمة (منفصلة، لا تتداخل الصلاحيات) ───────────
LAB_CONFIG = {
    'kind': 'lab', 'label_ar': 'تحاليل معملية',
    'provider_type': 'lab', 'provider_roles': ('lab', 'laboratory'),
    'entity_type': 'lab_request', 'supports_home': True,
    'supports_appointment': True,
}
RADIOLOGY_CONFIG = {
    'kind': 'radiology', 'label_ar': 'أشعة',
    'provider_type': 'radiology_center',
    'provider_roles': ('radiology_center', 'radiology'),
    'entity_type': 'radiology_request', 'supports_home': True,
    'supports_appointment': True,
}
PHARMACY_CONFIG = {
    'kind': 'pharmacy', 'label_ar': 'صيدلية',
    'provider_type': 'pharmacy', 'provider_roles': ('pharmacy',),
    'entity_type': 'pharmacy_order', 'supports_home': True,
    'supports_appointment': False,
}
HOME_CARE_CONFIG = {
    'kind': 'home_care', 'label_ar': 'رعاية منزلية',
    'provider_type': 'nurse', 'provider_roles': ('nurse',),
    'entity_type': 'nursing_request', 'supports_home': True,
    'supports_appointment': True,
    # فئات الطلب: nursing/home_visit/home_service فوق تصنيفات
    # خدمة التمريض القائمة (home_care_stay/home_visit/care_task)
    'categories': ('nursing', 'home_visit', 'home_service'),
}
CONFIGS = {'lab': LAB_CONFIG, 'radiology': RADIOLOGY_CONFIG,
           'pharmacy': PHARMACY_CONFIG, 'home_care': HOME_CARE_CONFIG}

ERRORS = {
    # رسالة قفل واحدة من تعريف «قابل للطلب» (orderable)
    'no_provider': ('ORDER_NO_PROVIDER',
                    'لا توجد جهة مسجلة معتمدة تستقبل هذا الطلب '
                    'حاليًا. الدليل الطبي للتواصل المباشر فقط — '
                    'لا يستقبل طلبات على صحتي.'),
    'no_item': ('ORDER_NO_ITEM', 'اختر عنصرًا واحدًا على الأقل أولًا.'),
    'catalog_item_required': (
        'ORDER_CATALOG_ITEM_REQUIRED',
        'اختر العنصر من القاموس — الكتابة الحرة لا تدخل الطلب. '
        'لو مش لاقيه اطلب مراجعته لإضافته للقاموس.'),
    'bad_location': ('ORDER_BAD_LOCATION',
                     'الموقع غير صالح — أدخل العنوان يدويًا أو '
                     'اسمح بالموقع من متصفحك.'),
    'upload_failed': ('ORDER_UPLOAD_FAILED',
                      'فشل رفع الملف — لم يُحفظ ولم يكتمل الطلب. '
                      'أعد المحاولة.'),
    'save_failed': ('ORDER_SAVE_FAILED',
                    'تعذر حفظ الطلب — لم يُرسل شيء. أعد المحاولة.'),
    'notify_failed': ('ORDER_NOTIFY_FAILED',
                      'حُفظ الطلب لكن تعذر إرسال الإشعار الآن — '
                      'تابع حالة الطلب من «طلباتي».'),
    'rejected': ('ORDER_REJECTED', 'رفضت الجهة الطلب.'),
    'needs_info': ('ORDER_NEEDS_INFO',
                   'الجهة تحتاج معلومات إضافية لاستكمال الطلب.'),
    'price_changed': ('ORDER_PRICE_CHANGED',
                      'غيّرت الجهة السعر — لن يُنفَّذ الطلب بالسعر '
                      'الجديد إلا بموافقتك الصريحة.'),
    'appointment_unconfirmed': (
        'ORDER_APPOINTMENT_UNCONFIRMED',
        'الموعد مقترح وغير مؤكد بعد من الجهة.'),
    'expired': ('ORDER_EXPIRED', 'انتهت صلاحية هذا الطلب.'),
    'cancelled': ('ORDER_CANCELLED', 'هذا الطلب ملغي.'),
    'invalid_transition': ('ORDER_INVALID_TRANSITION',
                           'لا يمكن نقل الطلب لهذه الحالة من حالته '
                           'الحالية.'),
    'forbidden': ('ORDER_FORBIDDEN',
                  'غير مصرح — هذا الطلب ليس من طلباتك أو طلبات جهتك.'),
    'not_confirmed_by_patient': (
        'ORDER_NOT_CONFIRMED',
        'راجع السعر والبيانات واضغط تأكيد الإرسال أولًا — '
        'لا يُرسل طلب قبل تأكيدك.'),
}


def error_payload(key, message=None):
    code, default = ERRORS[key]
    return {'code': code, 'message': message or default}


def current_role(user):
    return getattr(g, 'current_role', None) or user.user_type


def is_admin(user):
    return current_role(user) in ('admin', 'super_admin') and not getattr(
        g, 'role_switched', False)


def flow_status_of(kind, item):
    stored = getattr(item, 'flow_status', None)
    if stored in FLOW_STATUSES:
        return stored
    return LEGACY_TO_FLOW.get(kind, {}).get(
        getattr(item, 'status', None), 'under_review')


def order_model(kind):
    if kind == 'lab':
        from src.models.lab_radiology import LabRequest
        return LabRequest
    if kind == 'radiology':
        from src.models.lab_radiology import RadiologyRequest
        return RadiologyRequest
    if kind == 'home_care':
        from src.models.professional import NursingServiceRequest
        return NursingServiceRequest
    from src.models.medication import PharmacyOrder
    return PharmacyOrder


def provider_registration_of(kind, item):
    if kind == 'home_care':
        return None  # المقدم ممرض بمستخدمه، لا سجل منشأة
    from src.models.provider import ProviderRegistration
    reg_id = (getattr(item, 'preferred_pharmacy_id', None)
              if kind == 'pharmacy'
              else getattr(item, 'provider_registration_id', None))
    if reg_id:
        return db.session.get(ProviderRegistration, reg_id)
    return None


def provider_name_of(kind, item):
    if kind == 'home_care':
        from src.services.home_care import nurse_public_dict
        nurse_id = item.nurse_id or item.requested_nurse_id
        return nurse_public_dict(nurse_id)['name'] if nurse_id else None
    reg = provider_registration_of(kind, item)
    if reg:
        return reg.legal_name
    return (getattr(item, 'lab_center_name', None)
            or getattr(item, 'radiology_center_name', None)
            or getattr(item, 'preferred_pharmacy_name', None))


def is_demo_or_unpublished(reg):
    from src.models.user import User
    details = reg.details if isinstance(reg.details, dict) else {}
    if details.get('admin_role_account') and not details.get('published'):
        return True
    owner = db.session.get(User, reg.user_id)
    email = (owner.email or '').strip().lower() if owner else ''
    name = reg.legal_name or ''
    return (email.endswith(('@sahty.app', '@saheaty.app', '@sehaty.com',
                            '@example.com'))
            or 'تجريبي' in name or 'demo' in name.lower())


def eligible_provider(kind, reg_id):
    """جهة قابلة للطلب بالتعريف الواحد (services/orderable) أو None
    — لا طلب في الفراغ. home_care: reg_id هو user_id الممرض."""
    from src.services.orderable import orderable_state
    if kind == 'home_care':
        state = orderable_state(reg_id, 'nurse') \
            if isinstance(reg_id, int) else None
        if state is None:
            try:
                state = orderable_state(int(reg_id), 'nurse')
            except (TypeError, ValueError):
                return None
        if not state['orderable']:
            return None
        from src.services.home_care import nurse_profile_of
        return nurse_profile_of(state['user_id'])
    from src.models.provider import ProviderRegistration
    if not reg_id:
        return None
    try:
        reg_id = int(reg_id)
    except (TypeError, ValueError):
        return None
    reg = db.session.get(ProviderRegistration, reg_id)
    if reg is None or reg.provider_type != CONFIGS[kind]['provider_type']:
        return None
    if not orderable_state(reg.user_id, reg.provider_type)['orderable']:
        return None
    return reg

def patient_of(user):
    from src.models.patient import Patient
    return Patient.query.filter_by(user_id=user.id).first()


def can_access_order(user, kind, item):
    """مريض ملفه، جهة مسندة بمعرف تسجيل ثابت فقط، أدمن.
    الاسم وحده لا يمنح وصولًا أبدًا (انتحال اسم = لا طلبات/مستندات)."""
    if is_admin(user):
        return True
    role = current_role(user)
    if kind == 'home_care':
        # patient_id هنا users.id (نظام التمريض القائم) لا patients.id
        if item.patient_id == user.id:
            return True
        if role != 'nurse':
            return False
        if item.nurse_id == user.id or \
                item.requested_nurse_id == user.id:
            return True
        # مقدم قدّم عرضًا يرى حالة عرضه (preview) حتى لو تغيرت تغطيته
        try:
            from src.models.home_care import OrderOffer
            if OrderOffer.query.filter_by(
                    kind='home_care', order_id=item.id,
                    provider_user_id=user.id).first():
                return True
        except Exception:
            db.session.rollback()
        # مفتوح: ضمن مستلمي دفعات التوزيع (لقطة وقت الإنشاء —
        # تعديل التغطية لا يؤثر على طلب قائم) أو مقدم مؤهل
        # بتغطية هندسية تطابق محافظة/مدينة الطلب الآن.
        if getattr(item, 'dispatch_mode', None) == 'open' and \
                flow_status_of(kind, item) in (
                    'submitted', 'under_review', 'needs_action'):
            from src.services.home_care import (
                covers_order, dispatch_recipients_of, eligible_nurse)
            recipients = dispatch_recipients_of(item)
            if recipients:
                return user.id in recipients
            return bool(
                eligible_nurse(user.id, item.service_category)
                and covers_order(user.id, item))
        return False
    patient = patient_of(user)
    if patient and item.patient_id == patient.id:
        return True
    if getattr(item, 'requesting_user_id', None) == user.id:
        return True
    if role in CONFIGS[kind]['provider_roles']:
        from src.models.provider import ProviderRegistration
        reg = ProviderRegistration.query.filter_by(
            user_id=user.id,
            provider_type=CONFIGS[kind]['provider_type'],
            status='approved').first()
        if reg is None:
            return False
        assigned = (getattr(item, 'preferred_pharmacy_id', None)
                    if kind == 'pharmacy'
                    else getattr(item, 'provider_registration_id', None))
        # طلب قديم بلا معرف تسجيل: لا وصول بالاسم؛ يبقى للمريض/الأدمن
        # حتى يُسند بمعرف ثابت.
        return bool(assigned) and assigned == reg.id
    return False


def is_assigned_provider(user, kind, item):
    if kind == 'home_care':
        return current_role(user) == 'nurse' and \
            item.nurse_id == user.id
    role = current_role(user)
    if role not in CONFIGS[kind]['provider_roles']:
        return False
    return can_access_order(user, kind, item) and not (
        patient_of(user) and item.patient_id == patient_of(user).id
        and role == 'patient')


def distance_km(lat1, lng1, lat2, lng2):
    if None in (lat1, lng1, lat2, lng2):
        return None
    rad = math.radians
    a = (math.sin(rad(lat2 - lat1) / 2) ** 2
         + math.cos(rad(lat1)) * math.cos(rad(lat2))
         * math.sin(rad(lng2 - lng1) / 2) ** 2)
    return round(6371 * 2 * math.asin(min(1, math.sqrt(a))), 2)


def valid_coords(lat, lng):
    try:
        lat, lng = float(lat), float(lng)
    except (TypeError, ValueError):
        return None
    if not (22.0 <= lat <= 31.75 and 24.6 <= lng <= 37.0):
        return None
    return lat, lng


def record_event(kind, item, from_flow, to_flow, actor, reason=None,
                 note=None):
    """سجل سابق/جديد/من/وقت/سبب فوق provider_request_events الموسع."""
    from src.models.provider_foundation import record_request_event
    reg = provider_registration_of(kind, item)
    record_request_event(
        CONFIGS[kind]['entity_type'], item.id,
        getattr(item, 'status', None) or to_flow,
        changed_by=actor, from_status=None,
        provider_user_id=(reg.user_id if reg else
                          getattr(item, 'nurse_id', None)
                          or getattr(item, 'requested_nurse_id', None)),
        provider_role=CONFIGS[kind]['provider_type'],
        note=note, unified_from_status=from_flow,
        unified_to_status=to_flow, reason=reason)


def transition(kind, item, to_flow, actor, reason=None, note=None,
               force=False):
    """انتقال موحد ممنوع عشوائيًا؛ يحدّث الحالة الأصلية للتوافق."""
    from_flow = flow_status_of(kind, item)
    if to_flow not in FLOW_STATUSES:
        return error_payload('invalid_transition')
    # بند 2 home_care: لا كود يغلق الطلب بسبب رفض/اعتذار مقدم.
    # الإغلاق فقط بقبول عرض/إلغاء مريض/كل العروض مغلقة بلا نشط
    # وبلا دفعة توزيع — ومحاولة غير ذلك تُسجل ولا تنفذ.
    if kind == 'home_care' and to_flow in (
            'rejected', 'cancelled', 'expired', 'completed') \
            and from_flow in ('submitted', 'under_review',
                              'needs_action', 'accepted',
                              'scheduled', 'in_progress', 'ready'):
        from src.services.home_care import order_close_allowed
        if not order_close_allowed(item, to_flow, actor):
            record_event(
                kind, item, from_flow, from_flow, actor,
                reason='ORDER_CLOSE_NOT_ALLOWED: محاولة إغلاق '
                       f'إلى {to_flow} مرفوضة — الطلب يبقى مفتوحًا '
                       'حتى قبول عرض أو إلغاء المريض أو إغلاق كل '
                       'العروض بلا نشط وبلا دفعة توزيع')
            db.session.commit()
            return {
                'code': 'ORDER_CLOSE_NOT_ALLOWED',
                'message': 'مش هينفع نقفل الطلب دلوقتي — اعتذار '
                           'مقدم واحد لا يقفل الطلب، وهو لسه '
                           'مفتوح لباقي مقدمي الخدمة.'}
    if not force and to_flow != from_flow and to_flow not in \
            ALLOWED_TRANSITIONS[kind].get(from_flow, set()):
        return error_payload(
            'invalid_transition',
            f'لا يمكن نقل الطلب من «{STATUS_LABELS_AR[from_flow]}» '
            f'إلى «{STATUS_LABELS_AR[to_flow]}».')
    item.flow_status = to_flow
    legacy = FLOW_TO_LEGACY[kind].get(to_flow)
    # لا نرجع بحالة أصلية متقدمة (نتائج/تقرير) للخلف عند needs_action
    if legacy and not (to_flow in ('needs_action', 'under_review')
                       and getattr(item, 'status', None) in (
                           'results_uploaded', 'report_uploaded',
                           'images_uploaded', 'dispensed',
                           'out_for_delivery')):
        item.status = legacy
    if to_flow == 'rejected':
        item.rejection_reason = reason or getattr(
            item, 'rejection_reason', None)
    if to_flow == 'cancelled' and kind == 'pharmacy':
        item.cancelled_reason = reason
    if to_flow == 'cancelled' and kind == 'home_care':
        item.rejection_reason = reason or item.rejection_reason
    record_event(kind, item, from_flow, to_flow, actor,
                 reason=reason, note=note)
    return None


def queue_notification(kind, item, event_type, recipient_user_id,
                       title, message, dedupe_suffix=''):
    """مهمة إشعار منفصلة عن الحدث؛ تنفيذها يسجل محاولة ونتيجة.
    Idempotency: نفس dedupe_key لا يكرر المهمة."""
    from src.models.order_flow import OrderNotificationJob
    if not recipient_user_id:
        return None
    # home_care مرحلة 2: حد إشعارات لكل طلب/مستلم في الساعة (عدا
    # أحداث حرجة)، وهدوء مقدمين 23–07 القاهرة يؤجل Push غير
    # العاجل فقط — داخل التطبيق يُحفظ ولا يُدعى وصول Push.
    critical = event_type in (
        'offer_accepted', 'offer_closed', 'declined',
        'offer_rejected', 'counter_offer',
        'transition:cancelled', 'provider_cancelled',
        'change_request', 'change_decided')
    if kind == 'home_care' and not critical:
        recent = OrderNotificationJob.query.filter(
            OrderNotificationJob.kind == kind,
            OrderNotificationJob.order_id == item.id,
            OrderNotificationJob.recipient_user_id
            == recipient_user_id,
            OrderNotificationJob.created_at
            >= datetime.utcnow() - timedelta(hours=1)).count()
        if recent >= 20:  # 10 إشعارات × قناتين
            return []
    quiet_until = None
    if kind == 'home_care' and not critical and \
            recipient_user_id != getattr(item, 'patient_id', None):
        scheduled = getattr(item, 'scheduled_at', None)
        urgent = bool(scheduled and scheduled
                      <= datetime.utcnow() + timedelta(hours=2))
        if not urgent:
            from src.services.home_care import quiet_until_utc
            quiet_until = quiet_until_utc()
    jobs = []
    for channel in ('in_app', 'push'):
        key = (f'{kind}:{item.id}:{event_type}:{recipient_user_id}:'
               f'{channel}:{dedupe_suffix}')
        existing = OrderNotificationJob.query.filter_by(
            dedupe_key=key).first()
        if existing:
            jobs.append(existing)
            continue
        job = OrderNotificationJob(
            kind=kind, order_id=item.id, event_type=event_type,
            recipient_user_id=recipient_user_id, channel=channel,
            title=title[:200], message=message, status='queued',
            dedupe_key=key,
            next_attempt_at=(quiet_until if channel == 'push'
                             and quiet_until else datetime.utcnow()))
        db.session.add(job)
        jobs.append(job)
    db.session.flush()
    return jobs


def _attempt(job, result, provider_message_id=None, error=None):
    from src.models.order_flow import OrderNotificationAttempt
    job.attempts_count = (job.attempts_count or 0) + 1
    db.session.add(OrderNotificationAttempt(
        job_id=job.id, channel=job.channel, result=result,
        provider_message_id=provider_message_id,
        error=(str(error)[:500] if error else None)))
    if result == 'success':
        job.status = 'sent'
        job.next_attempt_at = None
    elif (job.attempts_count or 0) >= 5:
        job.status = 'failed'
        job.next_attempt_at = None
    else:
        job.status = 'queued'
        job.next_attempt_at = datetime.utcnow() + timedelta(
            minutes=2 ** job.attempts_count)


def run_notification_job(job):
    """تنفيذ مهمة واحدة: نجاح فقط بتأكيد قناة فعلية."""
    from src.models.notification import Notification
    if job.status == 'sent':
        return job
    job.status = 'sending'
    try:
        if job.channel == 'in_app':
            note = Notification(
                user_id=job.recipient_user_id, title=job.title,
                message=job.message,
                type=CONFIGS[job.kind]['entity_type'],
                reference_id=job.order_id,
                reference_type=CONFIGS[job.kind]['entity_type'])
            db.session.add(note)
            db.session.flush()
            _attempt(job, 'success',
                     provider_message_id=f'notification:{note.id}')
        elif job.channel == 'push':
            sent = _send_push(job)
            if sent:
                _attempt(job, 'success',
                         provider_message_id=f'push:{sent}')
            else:
                _attempt(job, 'failed',
                         error='no_push_subscription_or_unconfigured')
        else:
            _attempt(job, 'failed', error='unknown_channel')
    except Exception as exc:  # لا نجاح كاذب أبدًا
        db.session.rollback()
        job = db.session.get(type(job), job.id)
        if job:
            _attempt(job, 'failed', error=exc)
    return job


def _send_push(job):
    private_key = os.environ.get('VAPID_PRIVATE_KEY', '').strip()
    if not private_key:
        return 0
    try:
        from pywebpush import webpush, WebPushException
    except ImportError:
        return 0
    from src.models.push_subscription import PushSubscription
    sent = 0
    for sub in PushSubscription.query.filter_by(
            user_id=job.recipient_user_id).all():
        try:
            webpush(
                subscription_info={
                    'endpoint': sub.endpoint,
                    'keys': {'p256dh': sub.p256dh, 'auth': sub.auth}},
                data=json.dumps(
                    {'title': job.title, 'body': job.message,
                     'url': f'/orders/{job.kind}/{job.order_id}',
                     'tag': f'sahty-order-{job.kind}-{job.order_id}'},
                    ensure_ascii=False),
                vapid_private_key=private_key,
                vapid_claims={'sub': 'mailto:saheaty@gmail.com'})
            sent += 1
        except WebPushException as exc:
            if exc.response is not None and \
                    exc.response.status_code in (404, 410):
                db.session.delete(sub)
        except Exception:
            pass
    return sent


def notify_order(kind, item, event_type, recipients, title, message,
                 dedupe_suffix=''):
    """إنشاء مهام + تنفيذ فوري؛ يرجع حالة قناة صادقة للعرض."""
    jobs = []
    for user_id in {r for r in recipients if r}:
        jobs.extend(queue_notification(
            kind, item, event_type, user_id, title, message,
            dedupe_suffix) or [])
    db.session.commit()
    for job in jobs:
        # مهمة مؤجلة (هدوء/إعادة محاولة) لا تُنفذ قبل وقتها
        if job.status != 'sent' and not (
                job.next_attempt_at
                and job.next_attempt_at > datetime.utcnow()):
            run_notification_job(job)
            db.session.commit()
    sent = [j for j in jobs if j.status == 'sent']
    return {
        'jobs': len(jobs), 'sent': len(sent),
        'channels_sent': sorted({j.channel for j in sent}),
        # لا «تم إخطار» إلا بقناة فعلية ناجحة مسجلة
        'notified': bool(sent),
        'manual_followup': not bool(sent),
    }


def price_breakdown_of(item):
    try:
        data = json.loads(getattr(item, 'price_breakdown_json', None)
                          or '{}')
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def compute_breakdown(items, service_fee=None, delivery_fee=None):
    """حساب خادمي: عناصر/كميات/سعر كل/فرعي/خدمة/توصيل/إجمالي.
    سعر فارغ = غير مؤكد (لا اختراع) والإجمالي غير نهائي."""
    lines, subtotal, all_priced = [], 0.0, True
    for entry in items:
        qty = entry.get('quantity') or 1
        try:
            qty = max(1, int(qty))
        except (TypeError, ValueError):
            qty = 1
        unit = entry.get('unit_price_egp')
        if unit is None:
            all_priced = False
            line_total = None
        else:
            unit = round(float(unit), 2)
            line_total = round(unit * qty, 2)
            subtotal += line_total
        lines.append({
            'name': entry.get('name'), 'item_id': entry.get('item_id'),
            # Phase 6: لقطة قاموس/عرض مجمدة وقت الإرسال
            'catalog_item_id': entry.get(
                'catalog_item_id', entry.get('item_id')),
            'code': entry.get('code'),
            'category': entry.get('category'),
            'duration_minutes': entry.get('duration_minutes'),
            'preparation_note': entry.get('preparation_note'),
            'quantity': qty, 'unit_price_egp': unit,
            'line_total_egp': line_total,
            'manual': bool(entry.get('manual')),
            'price_source': entry.get('price_source'),
        })
    service = round(float(service_fee), 2) \
        if service_fee is not None else None
    delivery = round(float(delivery_fee), 2) \
        if delivery_fee is not None else None
    total = None
    if all_priced and lines:
        total = round(subtotal + (service or 0) + (delivery or 0), 2)
    return {
        'items': lines, 'subtotal_egp': round(subtotal, 2) if lines
        else None,
        'service_fee_egp': service, 'delivery_fee_egp': delivery,
        'total_egp': total, 'all_priced': all_priced and bool(lines),
        'currency': 'EGP',
        # Phase 7: تُختم عند الإرسال (stamp_price_ceilings)
        'provider_ceiling_egp': None, 'patient_ceiling_egp': None,
        'max_total_egp': None,
    }


def stamp_price_ceilings(breakdown, patient_ceiling=None):
    """سقفان (قرار أحمد): سعر كتالوج الجهة سقفها، والمريض قد
    يرفع سقفه هو صراحة. الفعّال max_total = سقف المريض إن كتبه
    (يرفع أو يحدّ)، وإلا إجمالي الكتالوج المكتمل، وإلا لا سقف
    متفق (طلب قديم/ناقص سعر بلا حد معلن — لا اختراع)."""
    provider_ceiling = (breakdown.get('total_egp')
                        if breakdown.get('all_priced') else None)
    breakdown['provider_ceiling_egp'] = provider_ceiling
    breakdown['patient_ceiling_egp'] = patient_ceiling
    breakdown['max_total_egp'] = (
        patient_ceiling if patient_ceiling is not None
        else provider_ceiling)
    return breakdown


def price_summary_of(item, breakdown):
    """كائن price_summary واحد يبنيه الخادم ويُعرض كما هو في
    كل الأسطح (بند 2): سطور بمصدر سعرها + فرعي/رسوم/إجمالي/
    حالة/سقفان. طلب قديم بلا سقف = max_total None صراحة."""
    state = getattr(item, 'price_state', None) or 'estimated' \
        if item is not None else 'estimated'
    max_total = breakdown.get('max_total_egp')
    if max_total is None and item is not None:
        max_total = getattr(item, 'max_total_egp', None)
    total = breakdown.get('total_egp')
    if total is None and item is not None:
        total = getattr(item, 'total_egp', None)
    return {
        'items': [{
            'catalog_item_id': line.get('catalog_item_id',
                                        line.get('item_id')),
            'name_snapshot': line.get('name'),
            'quantity': line.get('quantity') or 1,
            'unit_price_egp': line.get('unit_price_egp'),
            'line_total_egp': line.get('line_total_egp'),
            'source': line.get('price_source') or (
                'provider' if line.get('unit_price_egp') is not None
                else None),
        } for line in breakdown.get('items') or []],
        'subtotal_egp': breakdown.get('subtotal_egp'),
        'service_fee_egp': breakdown.get('service_fee_egp'),
        'delivery_fee_egp': breakdown.get('delivery_fee_egp'),
        'fees_egp': round((breakdown.get('service_fee_egp') or 0)
                          + (breakdown.get('delivery_fee_egp') or 0), 2)
        if breakdown.get('service_fee_egp') is not None
        or breakdown.get('delivery_fee_egp') is not None else None,
        'total_egp': total,
        'all_priced': bool(breakdown.get('all_priced')),
        'state': state,
        'state_label_ar': PRICE_LABELS_AR.get(state),
        'provider_ceiling_egp': breakdown.get(
            'provider_ceiling_egp',
            getattr(item, 'provider_ceiling_egp', None)
            if item is not None else None),
        'patient_ceiling_egp': breakdown.get(
            'patient_ceiling_egp',
            getattr(item, 'patient_ceiling_egp', None)
            if item is not None else None),
        'max_total_egp': max_total,
        'currency': 'EGP',
        'label_ar': (
            f'{total:g} جنيه' if total is not None else
            'السعر بعد قبول الجهة'
            + (f' — حدك الأقصى {max_total:g} جنيه'
               if max_total is not None else
               ' — بلا حد أقصى متفق')),
    }


def set_price(kind, item, breakdown, price_state, actor, reason=None,
              approved_by=None):
    from src.models.order_flow import OrderPriceHistory
    old_total = getattr(item, 'total_egp', None)
    old_breakdown = getattr(item, 'price_breakdown_json', None)
    item.price_breakdown_json = json.dumps(breakdown, ensure_ascii=False)
    item.service_fee_egp = breakdown.get('service_fee_egp')
    item.delivery_fee_egp = breakdown.get('delivery_fee_egp')
    item.total_egp = breakdown.get('total_egp')
    item.price_state = price_state
    for _col in ('provider_ceiling_egp', 'patient_ceiling_egp',
                 'max_total_egp'):
        if breakdown.get(_col) is not None or \
                getattr(item, _col, None) is None:
            setattr(item, _col, breakdown.get(_col))
        else:  # إعادة حساب لا تمحو سقفًا متفقًا
            breakdown[_col] = getattr(item, _col)
    if kind in ('lab', 'radiology'):
        item.confirmed_price_egp = breakdown.get('total_egp')
    db.session.add(OrderPriceHistory(
        kind=kind, order_id=item.id, old_total_egp=old_total,
        new_total_egp=breakdown.get('total_egp'),
        old_breakdown_json=old_breakdown,
        new_breakdown_json=item.price_breakdown_json,
        reason=reason, price_state=price_state,
        changed_by_user_id=getattr(actor, 'id', None),
        approved_by_user_id=getattr(approved_by, 'id', None),
        approved_at=datetime.utcnow() if approved_by else None))


def timeline_of(kind, item, viewer=None):
    from src.models.provider_foundation import ProviderRequestEvent
    rows = ProviderRequestEvent.query.filter_by(
        entity_type=CONFIGS[kind]['entity_type'],
        entity_id=item.id).order_by(
            ProviderRequestEvent.created_at.asc(),
            ProviderRequestEvent.id.asc()).all()
    out = []
    for row in rows:
        to_flow = row.unified_status if row.unified_status in \
            FLOW_STATUSES else LEGACY_TO_FLOW.get(kind, {}).get(
                row.to_status, row.unified_status)
        # بند 2 خصوصية: مريض home_care لا يرى اسم/بريد مقدم
        # اعتذر أو قدّم عرضًا في الخط الزمني — «مقدم خدمة» فقط.
        from src.models.provider_foundation import (
            actor_label_of, actor_name_of, actor_role_label_ar)
        from src.models.user import User
        actor_user = (db.session.get(User, row.changed_by_user_id)
                      if row.changed_by_user_id else None)
        actor_name = actor_name_of(actor_user, row.provider_role) \
            if actor_user else (row.changed_by_name or 'غير مسجل')
        if actor_name.lower() in ('admin', 'super_admin') or \
                '@' in actor_name:
            actor_name = 'غير مسجل'
        actor_label = actor_label_of(
            actor_user, row.provider_role, row.changed_by_name)
        if kind == 'home_care' and viewer is not None \
                and item.patient_id == viewer.id \
                and row.changed_by_user_id not in (
                    None, item.patient_id):
            # سبب الاعتذار يظهر، الاسم لا يظهر أبدًا للمريض
            actor_name = 'مقدم خدمة'
            actor_label = 'مقدم خدمة'
        from_flow = getattr(row, 'unified_from_status', None)
        out.append({
            'from_status': from_flow,
            'from_status_label_ar': STATUS_LABELS_AR.get(
                from_flow, 'حالة غير معروفة' if from_flow else None),
            'to_status': to_flow,
            'to_status_label_ar': STATUS_LABELS_AR.get(
                to_flow, 'حالة غير معروفة'),
            'actor_name': actor_name,
            'actor_label_ar': actor_label,
            'actor_role': row.provider_role,
            'actor_role_label_ar': actor_role_label_ar(
                row.provider_role),
            'reason': getattr(row, 'reason', None) or row.note or None,
            'created_at': (row.created_at.isoformat() + 'Z'
                           if row.created_at else None),
        })
    return out


def items_of(kind, item):
    if kind == 'lab':
        return [{'name': t.get('name'), 'item_id': t.get('test_id'),
                 'catalog_item_id': t.get('catalog_item_id',
                                          t.get('test_id')),
                 'code': t.get('code'), 'category': t.get('category'),
                 'duration_minutes': t.get('duration_minutes'),
                 'preparation_note': t.get('preparation_note'),
                 'quantity': t.get('quantity') or 1,
                 'manual': not t.get('test_id')}
                for t in item.tests if isinstance(t, dict)]
    if kind == 'radiology':
        return [{'name': f'{item.scan_type} — {item.body_part}',
                 'item_id': item.exam_id, 'quantity': 1,
                 'manual': not item.exam_id}]
    if kind == 'home_care':
        return [{'name': item.service_type,
                 'item_id': item.provider_service_id, 'quantity': 1,
                 'manual': not item.provider_service_id}]
    return [{'name': m.get('name'), 'item_id': m.get('drug_id'),
             'catalog_item_id': m.get('catalog_item_id',
                                      m.get('drug_id')),
             'category': m.get('category'),
             'duration_minutes': m.get('duration_minutes'),
             'preparation_note': m.get('preparation_note'),
             'quantity': m.get('quantity') or 1,
             'manual': not m.get('drug_id')}
            for m in item.medications if isinstance(m, dict)]


def preparation_of(kind, item):
    """تحضير بمصدر: جهة (تعليمات نهائية) ثم كتالوج مراجع، وإلا
    «تأكيد الجهة» — لا صيام/إيقاف دواء آلي ولا AI مصدر نهائي."""
    if kind == 'pharmacy':
        return {'source': None, 'text': None,
                'note': 'لا تحضير مطلوب عادة — الصيدلية تؤكد أي '
                        'تعليمات عند المراجعة.'}
    if kind == 'home_care':
        return {'source': None, 'text': None,
                'note': 'أي تعليمات قبل الزيارة يؤكدها المقدم '
                        'المقبول — لا تعليمات مخترعة.'}
    try:
        from src.models.lab_imaging import RequestInstruction
        latest = RequestInstruction.query.filter_by(
            request_kind=kind, request_id=item.id).order_by(
                RequestInstruction.id.desc()).first()
        if latest and latest.text:
            return {'source': 'provider', 'text': latest.text,
                    'note': 'تعليمات نهائية من الجهة.'}
    except Exception:
        db.session.rollback()
    catalog_text = catalog_source = None
    try:
        if kind == 'lab' and item.catalog_test_id:
            from src.models.lab_imaging import LabTestCatalog
            row = db.session.get(LabTestCatalog, item.catalog_test_id)
            if row and row.preparation and row.preparation_source:
                catalog_text, catalog_source = (
                    row.preparation, row.preparation_source)
        if kind == 'radiology' and item.exam_id:
            from src.models.lab_imaging import ImagingExam
            row = db.session.get(ImagingExam, item.exam_id)
            if row and row.preparation and row.preparation_source:
                catalog_text, catalog_source = (
                    row.preparation, row.preparation_source)
    except Exception:
        db.session.rollback()
    if catalog_text:
        return {'source': 'catalog_reviewed', 'text': catalog_text,
                'source_ref': catalog_source,
                'note': 'تعليمات مبدئية من مصدر مراجع — النهائية '
                        'من الجهة.'}
    return {'source': None, 'text': None,
            'note': 'تعليمات التحضير النهائية تؤكدها الجهة قبل '
                    'الموعد — لا تعتمد صيامًا أو إيقاف دواء دونها.'}


def fasting_calculator(preparation, appointment_iso):
    """حاسبة صيام فقط بساعات موثقة وموعد ومصدر — وإلا لا حساب."""
    if not preparation or not preparation.get('source') \
            or not appointment_iso:
        return None
    hours = preparation.get('fasting_hours')
    if not hours:
        return None
    try:
        when = datetime.fromisoformat(
            str(appointment_iso).replace('Z', '+00:00'))
        start = when - timedelta(hours=float(hours))
    except (TypeError, ValueError):
        return None
    return {'fasting_hours': float(hours),
            'fast_from': start.isoformat(),
            'source': preparation.get('source')}


def serialize_order(kind, item, viewer=None, detail=False):
    reg = provider_registration_of(kind, item)
    flow = flow_status_of(kind, item)
    breakdown = price_breakdown_of(item)
    if not breakdown:
        breakdown = compute_breakdown(items_of(kind, item))
    address = None
    try:
        address = json.loads(
            getattr(item, 'address_snapshot_json', None) or 'null')
    except Exception:
        address = None
    scheduled = getattr(item, 'scheduled_datetime', None)
    if kind == 'home_care':
        scheduled = getattr(item, 'scheduled_at', None)
    proposed = getattr(item, 'proposed_datetime', None)
    # خصوصية مراحل home_care: بلا viewer موثّق كصاحب/مسند/إدارة
    # فالعرض preview (منطقة/وقت تقريبي/وصف لازم فقط).
    access_level = None
    if kind == 'home_care':
        from src.services.home_care import access_level_of
        access_level = access_level_of(viewer, item) or 'preview'
        if access_level != 'full':
            address = None
    from src.services.acceptance import KIND_MODES, payload as _acc
    _receipt = None
    if viewer is not None and is_assigned_provider(viewer, kind, item):
        try:
            from src.models.provider_foundation import OrderReceiptLog
            _row = OrderReceiptLog.query.filter_by(
                kind=kind, order_id=item.id,
                provider_user_id=viewer.id).first()
            _receipt = _row.to_dict() if _row else None
        except Exception:
            db.session.rollback()
    data = {
        **_acc(KIND_MODES[kind]), 'receipt': _receipt,
        'kind': kind, 'id': item.id,
        'order_number': f'{kind.upper()}-{item.id}',
        'status': flow, 'status_label_ar': STATUS_LABELS_AR[flow],
        'legacy_status': getattr(item, 'status', None),
        'provider': {
            'registration_id': reg.id if reg else None,
            'name': provider_name_of(kind, item),
            'city': reg.city if reg else None,
            'address': reg.address if reg else None,
            'phone': reg.phone if reg else None,
        },
        'items': breakdown.get('items') or items_of(kind, item),
        'price': {
            'state': getattr(item, 'price_state', None) or 'estimated',
            'state_label_ar': PRICE_LABELS_AR.get(
                getattr(item, 'price_state', None) or 'estimated'),
            'breakdown': breakdown,
            'price_summary': price_summary_of(item, breakdown),
            'total_egp': getattr(item, 'total_egp', None),
            'total_label': (
                f"{item.total_egp:g} جنيه — سعر نهائي بعرض مقبول"
                if kind == 'home_care' and getattr(
                    item, 'price_state', None) == 'locked'
                and getattr(item, 'total_egp', None) is not None
                else f"{item.total_egp:g} جنيه"
                if getattr(item, 'total_egp', None) is not None
                else 'السعر يحدد عند الطلب — تؤكده الجهة'),
        },
        'appointment': {
            'state': getattr(item, 'appointment_state', None) or 'none',
            'confirmed_datetime': (
                scheduled.isoformat() + 'Z' if scheduled and
                getattr(item, 'appointment_state', None) == 'confirmed'
                else None),
            'proposed_datetime': (
                proposed.isoformat() + 'Z' if proposed else None),
            'note': ('الموعد مؤكد من الجهة.'
                     if getattr(item, 'appointment_state', None)
                     == 'confirmed' and scheduled else
                     'الموعد غير مؤكد بعد — لا تعتبره حجزًا نهائيًا.'
                     if proposed or scheduled else
                     'لم يُحدد موعد بعد.'),
        },
        'manual_review': bool(getattr(item, 'manual_review', False)),
        'review_state': getattr(item, 'review_state', None),
        'preparation': preparation_of(kind, item),
        'address_snapshot': address,
        'created_at': (item.created_at.isoformat() + 'Z'
                       if item.created_at else None),
        'submitted_at': (
            item.submitted_at.isoformat() + 'Z'
            if getattr(item, 'submitted_at', None) else None),
        'expires_at': (item.expires_at.isoformat() + 'Z'
                       if getattr(item, 'expires_at', None) else None),
        'detail_url': f'/orders/{kind}/{item.id}',
        'next_step_ar': _next_step(kind, item, flow),
    }
    if kind == 'lab':
        data.update({
            'home_collection': bool(item.home_collection),
            'collection_date': (item.collection_date.isoformat()
                                if item.collection_date else None),
            'collection_time': item.collection_time,
            'result_ready': flow in ('ready', 'completed'),
        })
    elif kind == 'radiology':
        data.update({
            'scan_type': item.scan_type, 'body_part': item.body_part,
            'home_service': bool(getattr(item, 'home_service', False)),
            'result_ready': flow in ('ready', 'completed'),
        })
    elif kind == 'pharmacy':
        data.update({
            'fulfillment_method': item.fulfillment_method,
            'delivery_address': item.delivery_address,
            'return_status': getattr(item, 'return_status', None),
        })
    if kind == 'home_care':
        from src.services.home_care import (
            CATEGORY_LABELS_AR, approx_time_label,
            description_without_contact, nurse_phone_of,
            nurse_public_dict, short_patient_name)
        full = access_level == 'full'
        nurse_id = item.nurse_id or item.requested_nurse_id
        if nurse_id:
            public = nurse_public_dict(nurse_id)
            data['provider'] = {
                'registration_id': None, 'user_id': nurse_id,
                'name': public['name'], 'city': public['city'],
                'address': None,
                'phone': nurse_phone_of(nurse_id) if full else None,
                'qualification': public['qualification'],
                'service_areas': public['service_areas'],
                'coverage': public.get('coverage') or [],
                'coverage_complete': public.get(
                    'coverage_complete'),
                'rating_summary': public['rating_summary'],
            }
        estimated = getattr(item, 'price_snapshot', None)
        data['price']['estimated_egp'] = estimated
        data['price']['estimated_label'] = (
            f'سعر تقديري {estimated:g} جنيه من خدمة المقدم المعلنة '
            '— النهائي بعرض مقبول فقط' if estimated is not None
            else 'لا سعر تقديري — السعر النهائي بعرض مقبول فقط')
        if getattr(item, 'price_state', None) != 'locked':
            data['price']['total_egp'] = None
            data['price']['total_label'] = data['price'][
                'estimated_label']
            data['price']['state_label_ar'] = (
                'بانتظار عرض — لا سعر نهائي بعد')
        data.update({
            'dispatch_mode': getattr(item, 'dispatch_mode', None),
            'service_category': getattr(item, 'service_category', None),
            'service_category_label_ar': CATEGORY_LABELS_AR.get(
                getattr(item, 'service_category', None)),
            'request_type': item.request_type,
            'area_label': getattr(item, 'area_label', None),
            'governorate': getattr(item, 'governorate', None),
            'city': getattr(item, 'city', None),
            'access_level': access_level,
            # وصف لازم كتبه المريض ليعرض قبل القبول بلا عنوان/تواصل
            'description': (item.description if full else
                            description_without_contact(
                                item.description)
                            if getattr(item, 'dispatch_mode', None)
                            else None),
            'approx_time': approx_time_label(item),
            'accepted_offer_id': getattr(item, 'accepted_offer_id',
                                         None),
            'visit_notes': item.visit_notes if full else None,
        })
        # مرحلة 2: رفع سعر/إلغاء متدرج/دفعات/وصول/تقرير/تغيير
        from src.services.home_care import (
            cancellation_quote, change_request_of,
            dispatch_recipients_of, policy_of, price_raise_bounds,
            visit_report_of)
        data['price']['patient_price_egp'] = getattr(
            item, 'patient_price_egp', None)
        # بند 3: سعر المريض الرسمي يظهر في البطاقة والتفاصيل
        # للمقدم والمريض — أو «لم يحدد» صراحة بلا رقم مخترع.
        from src.services.home_care import (
            area_price_range, patient_price_payload,
            provider_rejections_of)
        data['price'].update(patient_price_payload(item))
        data['patient_price'] = patient_price_payload(item)
        # سعر مريض مكتوب لا يُستبدل أبدًا بـ«يحدد عند الطلب»
        if data['patient_price']['patient_price_amount'] is not None \
                and getattr(item, 'price_state', None) != 'locked':
            data['price']['total_label'] = data['patient_price'][
                'patient_price_label_ar']
        # كارت صندوق واحد دائمًا: اسم مختصر قبل القبول (كامل
        # بعده لصاحبه/المسند)، منطقة عامة، موعد، وصف بلا
        # تواصل، سعر مريض، نوع خدمة — بلا حقل فارغ صامت.
        from src.models.patient import Patient
        _patient = Patient.query.filter_by(
            user_id=item.patient_id).first()
        _full_name = (f'{_patient.first_name} '
                      f'{_patient.last_name}'.strip()
                      if _patient else '')
        _when = (data['appointment']['confirmed_datetime']
                 or data['appointment']['proposed_datetime']
                 or (item.scheduled_at.isoformat() + 'Z'
                     if getattr(item, 'scheduled_at', None)
                     and full else None))
        data['inbox_card'] = {
            'patient_name': (_full_name if full else
                             short_patient_name(_full_name)),
            'area_label': (getattr(item, 'area_label', None)
                           or ' — '.join(x for x in (
                               getattr(item, 'city', None),
                               getattr(item, 'governorate', None))
                               if x) or 'غير محدد'),
            'scheduled_at': _when,
            'approx_time': data.get('approx_time'),
            'description': data.get('description') or 'غير محدد',
            'patient_price_label_ar': data['patient_price'][
                'patient_price_label_ar'],
            'service_type': item.service_type,
            'service_category_label_ar': data.get(
                'service_category_label_ar') or item.service_type,
            'detail_url': f'/orders/home_care/{item.id}',
        }
        # نطاق منطقة حقيقي أو رسالة نقص بيانات — للمقدم في
        # البطاقة والتفاصيل المباشرة، وللمريض صاحب الطلب
        if viewer is not None and (
                current_role(viewer) == 'nurse'
                or item.patient_id == viewer.id or is_admin(viewer)):
            data['price']['area_price_range'] = area_price_range(item)
        # بند 2: عدد الاعتذارات ورسالتها بلا اسم مقدم
        data['provider_rejections'] = provider_rejections_of(item)
        if data['provider_rejections']['count'] and flow in (
                'submitted', 'under_review', 'needs_action') \
                and viewer is not None \
                and item.patient_id == viewer.id:
            data['next_step_ar'] = (
                data['provider_rejections']['message_ar']
                + ' — طلبك لسه مفتوح لباقي مقدمي الخدمة. '
                  'ابعت لحد تاني أو زوّد السعر.')
        data['price']['raise_bounds'] = price_raise_bounds(item)
        data['price']['raise_count'] = getattr(
            item, 'price_raise_count', None) or 0
        data['cancellation'] = {
            'policy_label_ar': policy_of(item).get('label_ar'),
            'quote': cancellation_quote(item),
            'fee_egp': getattr(item, 'cancellation_fee_egp', None),
            'fee_percent': getattr(
                item, 'cancellation_fee_percent', None),
            'cancelled_by_role': getattr(
                item, 'cancelled_by_role', None),
        }
        data['dispatch'] = {
            'batch': getattr(item, 'dispatch_batch', None) or 0,
            'status': getattr(item, 'dispatch_status', None),
            'recipients_count': len(dispatch_recipients_of(item)),
            'next_at': (item.dispatch_next_at.isoformat() + 'Z'
                        if getattr(item, 'dispatch_next_at', None)
                        else None),
        }
        data['arrived_at'] = (
            item.arrived_at.isoformat() + 'Z'
            if full and getattr(item, 'arrived_at', None) else None)
        data['visit_report'] = visit_report_of(item) if full else None
        data['change_request'] = (
            change_request_of(item) if full else None)
        # مسافة مستقيمة/وصول تقديري للمقدم المشاهد من مركز
        # تغطيته الموثق وإحداثيات المريض الموثقة — بلا إحداثيات
        # خام ولا عنوان تفصيلي قبل قبول العرض
        from src.services.home_care import (
            distance_for_provider, patient_coords_of)
        viewer_nurse_id = (
            viewer.id if viewer is not None
            and current_role(viewer) == 'nurse' else nurse_id)
        if viewer_nurse_id:
            data.update(distance_for_provider(
                viewer_nurse_id, patient_coords_of(item)))
        else:
            data.update({'distance_km': None, 'eta': None,
                         'distance_label_ar':
                         'المسافة غير محددة — لا إحداثيات موثقة '
                         'للطرفين.'})
        if not full:
            # وقت دقيق وعنوان وتواصل ومرفقات بعد القبول فقط
            data['appointment']['confirmed_datetime'] = None
            data['appointment']['proposed_datetime'] = None
            data['address_snapshot'] = None
    if detail:
        data['timeline'] = timeline_of(kind, item, viewer=viewer)
        data['documents'] = documents_of(kind, item) if (
            kind != 'home_care' or access_level == 'full') else []
        data['price_history'] = price_history_of(kind, item)
        data['exam_answers'] = _exam_answers(kind, item)
        data['kidney_results'] = _kidney(kind, item)
        if kind == 'home_care':
            from src.services.home_care import nurse_phone_of, offer_dict
            from src.models.home_care import OrderOffer
            offers = OrderOffer.query.filter_by(
                kind='home_care', order_id=item.id).order_by(
                    OrderOffer.created_at.asc()).all()
            if viewer is not None and not is_admin(viewer) and \
                    item.patient_id != viewer.id:
                offers = [o for o in offers
                          if o.provider_user_id == viewer.id]
            elif viewer is not None and item.patient_id == viewer.id:
                # اعتذار مقدم لا يظهر كعرض باسم — عدده في
                # provider_rejections فقط
                offers = [o for o in offers if not (
                    o.status == 'rejected' and getattr(
                        o, 'decision_by_role', None) == 'provider')]
            data['offers'] = [offer_dict(o, viewer=viewer, item=item)
                              for o in offers]
            if access_level == 'full':
                # تواصل الطرف الآخر بعد القبول فقط
                if viewer is not None and item.nurse_id == viewer.id:
                    from src.models.patient import Patient
                    patient_row = Patient.query.filter_by(
                        user_id=item.patient_id).first()
                    phone = patient_row.phone if patient_row else None
                elif item.nurse_id:
                    phone = nurse_phone_of(item.nurse_id)
                else:
                    phone = None
                data['contact'] = _contact_phone(phone)
            else:
                data['contact'] = {'phone': None, 'whatsapp_url': None}
        else:
            data['contact'] = _contact(reg)
    return data


def _next_step(kind, item, flow):
    if kind == 'home_care':
        return {
            'draft': 'أكمل المسودة ثم راجع وأكّد الإرسال.',
            'submitted': 'بانتظار عروض المقدمين — قارن واقبل عرضًا '
                         'واحدًا ليظهر العنوان التفصيلي للمقبول فقط.',
            'under_review': 'الطلب قيد المراجعة — العروض تصلك هنا.',
            'needs_action': 'يحتاج الطلب إجراء/معلومات منك.',
            'accepted': 'قبلت عرضًا — السعر نهائي والعنوان والتواصل '
                        'ظاهران للمقدم المقبول فقط.',
            'scheduled': 'موعد الزيارة مؤكد مع المقدم المقبول.',
            'in_progress': 'المقدم وصل والزيارة قيد التنفيذ.',
            'ready': 'خلّصت الخدمة وتقرير الزيارة جاهز — أكّد '
                     'الاكتمال لإغلاق الطلب.',
            'completed': 'اكتملت الزيارة — يمكنك تقييم الخدمة.',
            'rejected': 'أُغلق الطلب بالرفض — يمكنك إنشاء طلب جديد.',
            'cancelled': 'الطلب ملغي وأُغلقت عروضه.',
            'expired': 'انتهت صلاحية استقبال العروض — أنشئ طلبًا '
                       'جديدًا إن لزم.',
        }[flow]
    return {
        'draft': 'أكمل المسودة ثم راجع السعر وأكّد الإرسال.',
        'submitted': 'الجهة تراجع الطلب — تابع الحالة هنا.',
        'under_review': 'الجهة تراجع الطلب — تابع الحالة هنا.',
        'needs_action': 'الجهة تحتاج إجراء/معلومات منك — افتح '
                        'التفاصيل واستكمل.',
        'accepted': 'قبلت الجهة الطلب — الموعد/السعر النهائي '
                    'يؤكدان منفصلين.',
        'scheduled': 'الموعد مؤكد — راجع تعليمات التحضير.',
        'in_progress': 'الطلب قيد التنفيذ لدى الجهة.',
        'ready': 'النتيجة/الطلب جاهز — راجع التفاصيل للاستلام.',
        'completed': 'اكتمل الطلب.',
        'rejected': 'رفضت الجهة الطلب — يمكنك اختيار جهة أخرى.',
        'cancelled': 'الطلب ملغي.',
        'expired': 'انتهى الطلب — أنشئ طلبًا جديدًا إن لزم.',
    }[flow]


def _contact_phone(phone):
    if not phone:
        return {'phone': None, 'whatsapp_url': None}
    digits = ''.join(ch for ch in str(phone) if ch.isdigit())
    if digits.startswith('0'):
        digits = '20' + digits[1:]
    return {'phone': phone,
            'whatsapp_url': f'https://wa.me/{digits}' if digits else None}


def _contact(reg):
    if not reg or not reg.phone:
        return {'phone': None, 'whatsapp_url': None}
    digits = ''.join(ch for ch in reg.phone if ch.isdigit())
    if digits.startswith('0'):
        digits = '20' + digits[1:]
    return {'phone': reg.phone,
            # wa.me يدوي فقط — لا WhatsApp Business API
            'whatsapp_url': f'https://wa.me/{digits}' if digits else None}


def documents_of(kind, item):
    try:
        from src.models.protection import MedicalDocument
        rows = MedicalDocument.query.filter_by(
            order_type=kind, order_id=item.id).order_by(
                MedicalDocument.created_at.desc()).all()
        return [r.to_dict() for r in rows]
    except Exception:
        db.session.rollback()
        return []


def price_history_of(kind, item):
    from src.models.order_flow import OrderPriceHistory
    rows = OrderPriceHistory.query.filter_by(
        kind=kind, order_id=item.id).order_by(
            OrderPriceHistory.id.asc()).all()
    return [{
        'old_total_egp': r.old_total_egp,
        'new_total_egp': r.new_total_egp, 'reason': r.reason,
        'price_state': r.price_state,
        'approved': bool(r.approved_by_user_id),
        'created_at': (r.created_at.isoformat() + 'Z'
                       if r.created_at else None),
    } for r in rows]


def _exam_answers(kind, item):
    if kind == 'pharmacy':
        return []
    try:
        from src.models.lab_imaging import ExamAnswer
        return [a.to_dict() for a in ExamAnswer.query.filter_by(
            request_kind=kind, request_id=item.id).all()]
    except Exception:
        db.session.rollback()
        return []


def _kidney(kind, item):
    if kind != 'radiology':
        return []
    try:
        from src.models.lab_imaging import KidneyFunctionResult
        return [k.to_dict() for k in KidneyFunctionResult.query.filter_by(
            request_kind='radiology', request_id=item.id).all()]
    except Exception:
        db.session.rollback()
        return []
