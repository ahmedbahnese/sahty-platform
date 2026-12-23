"""تغطية هندسية home_care: قائمة مغلقة موحدة محافظة/مدينة، نطاق
اختياري 1–30كم بمركز داخل نفس المحافظة، مسافة مستقيمة (haversine)
موسومة كذلك ووقت وصول تقديري معلن كتقدير من مسافة موثقة فقط.

لا إحداثيات خام تخرج للمقدم/المريض من هنا — حساب خادمي فقط،
وبلا إحداثيات موثقة للطرفين لا رقم مسافة/وصول مخترع (None).
القائمة المغلقة: 27 محافظة مصرية بمدنها/أحيائها الرئيسية، وتُضاف
إليها مدن egypt_cities المسجلة في قاعدة البيانات إن وُجدت (مصدر
واحد للواجهة والخادم عبر coverage_options). إحداثيات العاصمة
تقريبية لفحص «المركز داخل نفس المحافظة» فقط، لا لعرض مسافة.
"""
import math

from src.geo import distance_km as _haversine_km, parse_coords

# (عاصمة/مركز تقريبي، أقصى بعد مركز تغطية عن العاصمة داخل
# المحافظة بالكم، مدن/أحياء رئيسية من القائمة المغلقة)
_GOVERNORATES = {
    'القاهرة': ((30.0444, 31.2357), 60, [
        'القاهرة', 'مدينة نصر', 'مصر الجديدة', 'المعادي',
        'المعادي الجديدة', 'الزمالك', 'السيدة زينب', 'العباسية',
        'القاهرة الجديدة – التجمع الخامس', 'المنيل',
        'النزهة الجديدة', 'دار السلام', 'رمسيس', 'شبرا', 'عابدين',
        'عين شمس / ألف مسكن', 'حلوان', 'المطرية', 'الزيتون',
        'حدائق القبة', 'روض الفرج', 'بولاق', 'الجمالية',
        'مصر القديمة', 'البساتين', 'طرة', 'المرج', 'السلام',
        'عين شمس', 'النزهة', 'الوايلي', 'باب الشعرية', 'الموسكي',
        'الأزبكية', 'قصر النيل', 'القصر العيني', 'القاهرة الكبرى']),
    'الجيزة': ((30.0131, 31.2089), 160, [
        'الجيزة', 'الدقي', 'المهندسين', 'العجوزة', 'إمبابة',
        'الهرم', 'فيصل', 'حدائق الأهرام', 'الشيخ زايد',
        'مدينة 6 أكتوبر', 'أكتوبر الجديدة', 'حدائق أكتوبر',
        'البدرشين', 'العياط', 'الصف', 'أطفيح', 'كرداسة', 'أوسيم',
        'منشأة القناطر', 'الحوامدية', 'أبو النمرس',
        'الواحات البحرية']),
    'الإسكندرية': ((31.2001, 29.9187), 80, [
        'الإسكندرية', 'الأزاريطة', 'الإبراهيمية', 'الحضرة',
        'الحضرة البحرية', 'الهانوفيل، العجمي', 'باكوس',
        'رأس التين / الأنفوشي', 'رشدي', 'زيزينيا', 'سابا باشا',
        'سان ستيفانو', 'سموحة', 'سيدي بشر بحري', 'سيدي جابر',
        'كوم الدكة', 'محطة الرمل', 'سيدي بشر', 'ميامي',
        'المنتزه', 'العجمي', 'العامرية', 'برج العرب', 'محرم بك',
        'كرموز', 'اللبان', 'الجمرك', 'المنشية', 'العطارين',
        'باب شرقي', 'الشاطبي', 'كليوباترا', 'فلمنج', 'جليم',
        'لوران', 'المعمورة', 'أبو قير', 'السيوف', 'فيكتوريا']),
    'الدقهلية': ((31.0409, 31.3785), 90, [
        'المنصورة', 'طلخا', 'ميت غمر', 'السنبلاوين', 'أجا',
        'المنزلة', 'المطرية', 'دكرنس', 'شربين', 'بلقاس', 'جمصة',
        'نبروه', 'بني عبيد', 'منية النصر', 'الجمالية', 'الكردي',
        'ميت سلسيل', 'تمي الأمديد']),
    'الشرقية': ((30.5877, 31.5020), 100, [
        'الزقازيق', 'العاشر من رمضان', 'منيا القمح', 'بلبيس',
        'ههيا', 'أبو كبير', 'فاقوس', 'الحسينية', 'ديرب نجم',
        'الإبراهيمية', 'كفر صقر', 'أولاد صقر', 'مشتول السوق',
        'القنايات', 'القرين', 'صان الحجر', 'أبو حماد']),
    'القليوبية': ((30.4667, 31.1833), 80, [
        'بنها', 'شبرا الخيمة', 'قليوب', 'القناطر الخيرية',
        'الخانكة', 'كفر شكر', 'طوخ', 'قها', 'شبين القناطر',
        'الخصوص', 'العبور', 'مسطرد']),
    'الغربية': ((30.7865, 31.0004), 80, [
        'طنطا', 'المحلة الكبرى', 'كفر الزيات', 'زفتى', 'السنطة',
        'قطور', 'بسيون', 'سمنود']),
    'المنوفية': ((30.5972, 30.9876), 80, [
        'شبين الكوم', 'منوف', 'أشمون', 'الباجور', 'قويسنا',
        'بركة السبع', 'تلا', 'الشهداء', 'سرس الليان',
        'مدينة السادات']),
    'البحيرة': ((31.0341, 30.4682), 130, [
        'دمنهور', 'كفر الدوار', 'رشيد', 'إيتاي البارود',
        'الدلنجات', 'كوم حمادة', 'أبو حمص', 'حوش عيسى',
        'أبو المطامير', 'وادي النطرون', 'النوبارية', 'إدكو',
        'المحمودية', 'الرحمانية', 'شبراخيت', 'بدر']),
    'كفر الشيخ': ((31.1107, 30.9388), 90, [
        'كفر الشيخ', 'دسوق', 'فوه', 'مطوبس', 'بلطيم', 'الحامول',
        'بيلا', 'الرياض', 'قلين', 'سيدي سالم', 'برج البرلس']),
    'دمياط': ((31.4175, 31.8144), 70, [
        'دمياط', 'دمياط الجديدة', 'رأس البر', 'فارسكور', 'الزرقا',
        'كفر سعد', 'كفر البطيخ', 'عزبة البرج', 'السرو',
        'ميت أبو غالب']),
    'بورسعيد': ((31.2653, 32.3019), 60, ['بورسعيد', 'بورفؤاد']),
    'الإسماعيلية': ((30.5965, 32.2715), 100, [
        'الإسماعيلية', 'فايد', 'القنطرة شرق', 'القنطرة غرب',
        'التل الكبير', 'أبو صوير', 'القصاصين']),
    'السويس': ((29.9668, 32.5498), 120, [
        'السويس', 'العين السخنة', 'الجناين', 'عتاقة', 'الأربعين']),
    'الفيوم': ((29.3084, 30.8428), 90, [
        'الفيوم', 'سنورس', 'إطسا', 'طامية', 'أبشواي',
        'يوسف الصديق', 'الفيوم الجديدة']),
    'بني سويف': ((29.0661, 31.0994), 100, [
        'بني سويف', 'بني سويف الجديدة', 'الواسطى', 'ناصر',
        'إهناسيا', 'ببا', 'سمسطا', 'الفشن']),
    'المنيا': ((28.1099, 30.7503), 130, [
        'المنيا', 'المنيا الجديدة', 'ملوي', 'سمالوط', 'بني مزار',
        'مغاغة', 'العدوة', 'أبو قرقاص', 'دير مواس', 'مطاي']),
    'أسيوط': ((27.1783, 31.1859), 120, [
        'أسيوط', 'أسيوط الجديدة', 'ديروط', 'القوصية', 'منفلوط',
        'أبو تيج', 'صدفا', 'الغنايم', 'ساحل سليم', 'البداري',
        'الفتح', 'أبنوب']),
    'سوهاج': ((26.5570, 31.6948), 120, [
        'سوهاج', 'سوهاج الجديدة', 'أخميم', 'طهطا', 'طما',
        'المراغة', 'جهينة', 'ساقلته', 'المنشاة', 'جرجا',
        'البلينا', 'دار السلام', 'العسيرات']),
    'قنا': ((26.1642, 32.7267), 120, [
        'قنا', 'قنا الجديدة', 'نجع حمادي', 'دشنا', 'قوص', 'نقادة',
        'أبو تشت', 'فرشوط', 'الوقف']),
    'الأقصر': ((25.6872, 32.6396), 110, [
        'الأقصر', 'طيبة الجديدة', 'إسنا', 'أرمنت', 'القرنة',
        'البياضية', 'الطود']),
    'أسوان': ((24.0889, 32.8998), 340, [
        'أسوان', 'أسوان الجديدة', 'كوم أمبو', 'إدفو', 'دراو',
        'نصر النوبة', 'أبو سمبل']),
    'البحر الأحمر': ((27.2579, 33.8116), 800, [
        'الغردقة', 'سفاجا', 'القصير', 'مرسى علم', 'رأس غارب',
        'الشلاتين', 'حلايب']),
    'مطروح': ((31.3543, 27.2373), 420, [
        'مرسى مطروح', 'العلمين', 'الضبعة', 'سيدي براني',
        'السلوم', 'سيوة', 'الحمام', 'النجيلة']),
    'شمال سيناء': ((31.1320, 33.7980), 220, [
        'العريش', 'بئر العبد', 'الشيخ زويد', 'رفح', 'الحسنة',
        'نخل']),
    'جنوب سيناء': ((28.2360, 33.6220), 320, [
        'الطور', 'شرم الشيخ', 'دهب', 'نويبع', 'طابا',
        'سانت كاترين', 'أبو رديس', 'رأس سدر']),
    'الوادي الجديد': ((25.4514, 30.5460), 500, [
        'الخارجة', 'الداخلة', 'الفرافرة', 'باريس', 'بلاط']),
}

GOVERNORATES = tuple(_GOVERNORATES)
RADIUS_MIN_KM = 1
RADIUS_MAX_KM = 30
# سرعة افتراضية معلنة لتقدير الوصول فقط — ليست قياسًا مروريًا
ETA_SPEED_RANGE_KMH = (20, 40)


def _norm(value):
    from src.services.home_care import normalize_area
    return normalize_area(value)


def canonical_governorate(value):
    wanted = _norm(value)
    if not wanted:
        return None
    for name in GOVERNORATES:
        if _norm(name) == wanted:
            return name
    return None


def _db_cities(governorate):
    """مدن egypt_cities المسجلة لهذه المحافظة إن وُجدت (توسيع
    القائمة المغلقة من مصدر المنصة نفسه، لا نص حر)."""
    try:
        from src.models.egypt_healthcare import EgyptCity, EgyptGovernorate
        rows = (EgyptCity.query
                .join(EgyptGovernorate,
                      EgyptCity.governorate_id == EgyptGovernorate.id)
                .filter(EgyptGovernorate.name_ar == governorate).all())
        return [r.name_ar for r in rows if r.name_ar]
    except Exception:
        try:
            from src.models.user import db
            db.session.rollback()
        except Exception:
            pass
        return []


def cities_of(governorate):
    gov = canonical_governorate(governorate)
    if gov is None:
        return []
    seen, out = set(), []
    for city in list(_GOVERNORATES[gov][2]) + _db_cities(gov):
        key = _norm(city)
        if key and key not in seen:
            seen.add(key)
            out.append(city)
    return out


def canonical_city(governorate, value):
    gov = canonical_governorate(governorate)
    wanted = _norm(value)
    if gov is None or not wanted:
        return None
    for city in cities_of(gov):
        if _norm(city) == wanted:
            return city
    return None


def governorate_of_city(value):
    """استنتاج محافظة مدينة من القائمة المغلقة إن كانت فريدة —
    لتوافق طلبات قديمة بمنطقة فقط، لا تخمين خارج القائمة."""
    wanted = _norm(value)
    if not wanted:
        return None, None
    hits = []
    for gov in GOVERNORATES:
        for city in _GOVERNORATES[gov][2]:
            if _norm(city) == wanted:
                hits.append((gov, city))
    return hits[0] if len(hits) == 1 else (None, None)


def coverage_options():
    return {
        'governorates': list(GOVERNORATES),
        'cities_by_governorate': {g: cities_of(g)
                                  for g in GOVERNORATES},
        'radius_km': {'min': RADIUS_MIN_KM, 'max': RADIUS_MAX_KM},
        'note_ar': 'اختر محافظة ومدينة من القائمة. النطاق اختياري '
                   'من 1 إلى 30 كم حول مركز داخل نفس المحافظة، '
                   'ويوسّع التغطية داخل المحافظة فقط.',
    }


def validate_coverage_entry(entry):
    """(قيم موحدة, خطأ عربي) — تحقق خادمي كامل قبل أي حفظ."""
    if not isinstance(entry, dict):
        return None, 'بيانات تغطية غير صالحة.'
    gov = canonical_governorate(entry.get('governorate'))
    if gov is None:
        return None, 'اختر المحافظة من القائمة المغلقة.'
    city = canonical_city(gov, entry.get('city'))
    if city is None:
        return None, 'اختر مدينة من قائمة هذه المحافظة.'
    radius = entry.get('radius_km')
    if radius in ('', None):
        radius = None
    else:
        try:
            radius = float(radius)
        except (TypeError, ValueError):
            return None, 'نطاق التغطية لازم يكون رقمًا بالكيلومتر.'
        if not math.isfinite(radius) or not (
                RADIUS_MIN_KM <= radius <= RADIUS_MAX_KM):
            return None, (f'نطاق التغطية من {RADIUS_MIN_KM} إلى '
                          f'{RADIUS_MAX_KM} كم فقط.')
        radius = round(radius, 2)
    lat = entry.get('center_lat', entry.get('latitude'))
    lng = entry.get('center_lng', entry.get('longitude'))
    center = None
    if lat is not None or lng is not None:
        center = parse_coords(lat, lng)
        if center is None:
            return None, 'إحداثيات مركز التغطية غير صالحة داخل مصر.'
        capital, max_km, _cities = _GOVERNORATES[gov]
        if _haversine_km(center[0], center[1],
                         capital[0], capital[1]) > max_km:
            return None, ('مركز التغطية لازم يكون داخل نفس '
                          'المحافظة المختارة.')
    if radius is not None and center is None:
        return None, ('النطاق يحتاج مركز تغطية بإحداثيات داخل '
                      'نفس المحافظة.')
    return {
        'governorate': gov, 'city': city, 'radius_km': radius,
        'center_lat': center[0] if center else None,
        'center_lng': center[1] if center else None,
        'is_active': entry.get('is_active') is not False,
    }, None


def straight_line_distance_km(coords_a, coords_b):
    """مسافة خط مستقيم (haversine) من إحداثيات موثقة للطرفين
    فقط — غير ذلك None، ولا رقم مخترع."""
    a = parse_coords(*(coords_a or (None, None)))
    b = parse_coords(*(coords_b or (None, None)))
    if a is None or b is None:
        return None
    return round(_haversine_km(a[0], a[1], b[0], b[1]), 2)


def eta_estimate(distance_km_value):
    """وقت وصول تقديري معلن كتقدير من مسافة مستقيمة موثقة فقط،
    بسرعة افتراضية معلنة — ليس وقتًا مؤكدًا ولا قياس مرور."""
    if distance_km_value is None:
        return None
    try:
        dist = float(distance_km_value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(dist) or dist < 0:
        return None
    slow, fast = ETA_SPEED_RANGE_KMH
    low = max(5, int(round(dist / fast * 60)))
    high = max(low, int(round(dist / slow * 60)))
    return {
        'eta_minutes_min': low, 'eta_minutes_max': high,
        'eta_label_ar': (
            f'وقت وصول تقديري {low}–{high} دقيقة — تقدير من '
            f'مسافة خط مستقيم وبسرعة افتراضية {slow}–{fast} '
            'كم/ساعة، ليس وقتًا مؤكدًا.'),
    }


def distance_payload(distance_km_value):
    if distance_km_value is None:
        return {
            'distance_km': None,
            'distance_label_ar': 'المسافة غير محددة — لا إحداثيات '
                                 'موثقة للطرفين.',
            'eta': None,
        }
    return {
        'distance_km': distance_km_value,
        'distance_label_ar': (
            f'المسافة {distance_km_value:g} كم خط مستقيم '
            '(ليست مسافة طريق).'),
        'eta': eta_estimate(distance_km_value),
    }
