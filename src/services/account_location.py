"""موقع حساب واحد (Phase 5 — بند 7).

مصدر حقيقة موقع المريض = ``user_saved_locations``. كل طلب جديد
يأخذه افتراضيًا لقطةً مجمدة؛ عنوان مختلف لا يدخل إلا باستثناء
صريح «لهذا الطلب فقط» (``location_mode='this_order'``) ولا يغيّر
موقع الحساب أبدًا صامتًا. عنوان الملف القديم ``patients.address``
يُعرض للمراجعة ولا يُنسخ إحداثياتٍ صامتًا.
"""
from src.models.user import db

LOCATION_MODE_REQUIRED_MESSAGE = (
    'موقع حسابك المحفوظ هو الافتراضي لهذا الطلب. العنوان اللي '
    'بعتّه مختلف عنه — أكّد صراحة إنه «لهذا الطلب فقط» أو '
    'استخدم موقع حسابك المحفوظ.')
NO_SAVED_LOCATION_MESSAGE = (
    'لسه مفيش موقع محفوظ في حسابك — احفظ موقعك من طلباتي/'
    'إعدادات الحساب أو اكتب عنوان هذا الطلب صراحة.')


def saved_location(user_id):
    from src.models.order_flow import UserSavedLocation
    return UserSavedLocation.query.filter_by(user_id=user_id).first()


def saved_snapshot(row):
    if row is None:
        return {}
    snap = {}
    for key in ('address', 'address_details', 'governorate', 'city',
                'place_name'):
        value = getattr(row, key, None)
        if value:
            snap[key] = value
    if row.latitude is not None and row.longitude is not None \
            and row.consent_at is not None:
        snap.update({'latitude': row.latitude,
                     'longitude': row.longitude, 'consent': True})
        if row.accuracy_m is not None:
            snap['accuracy_m'] = row.accuracy_m
    if snap:
        snap['source'] = 'saved'
        snap['location_mode'] = 'account'
    return snap


def _material(snap):
    return {k: snap.get(k) for k in
            ('address', 'governorate', 'city', 'latitude', 'longitude')
            if snap.get(k) not in (None, '')}


def resolve_order_location(user_id, data, submitted):
    """يرجع (snapshot, error_message|None).

    submitted = لقطة منظفة من الطلب. بلا وضع صريح: الفارغ يأخذ
    المحفوظ، والمطابق للمحفوظ يمر، والمختلف يُرفض حتى التأكيد.
    """
    data = data or {}
    mode = data.get('location_mode')
    if data.get('this_order_only') is True:
        mode = 'this_order'
    if mode not in (None, '', 'account', 'this_order'):
        return None, 'اختيار الموقع غير صالح — موقع الحساب أو لهذا الطلب فقط.'
    row = saved_location(user_id)
    saved = saved_snapshot(row)
    if mode == 'account':
        if not saved:
            return None, NO_SAVED_LOCATION_MESSAGE
        return saved, None
    if mode == 'this_order':
        snap = dict(submitted or {})
        snap['location_mode'] = 'this_order'
        return snap, None
    if not _material(submitted or {}):
        return saved, None
    if saved and any(_material(saved).get(k) != v
                     for k, v in _material(submitted).items()):
        return None, LOCATION_MODE_REQUIRED_MESSAGE
    snap = dict(submitted)
    snap['location_mode'] = 'account' if saved else 'this_order'
    return snap, None


def legacy_address_suggestion(user_id):
    """عنوان ملف قديم بلا موقع محفوظ: اقتراح مراجعة، لا نسخ صامت."""
    if saved_location(user_id) is not None:
        return None
    from src.models.patient import Patient
    patient = Patient.query.filter_by(user_id=user_id).first()
    address = (getattr(patient, 'address', '') or '').strip() \
        if patient else ''
    if not address:
        return None
    return {'address': address, 'source': 'patient_profile',
            'requires_confirmation': True,
            'message_ar': ('ده عنوانك المكتوب في ملفك — راجعه '
                           'واحفظه كموقع حسابك لو صح، ومش هنحوّله '
                           'لإحداثيات من غير تأكيدك.')}


def sync_patient_address(user_id, address):
    """مرآة عرض فقط: patients.address يتبع موقع الحساب المحفوظ."""
    from src.models.patient import Patient
    patient = Patient.query.filter_by(user_id=user_id).first()
    if patient is not None:
        patient.address = (address or '')[:1000] or None
