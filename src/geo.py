"""إحداثيات ومسافات فعلية — مصدر واحد للتحقق والحساب.

لا اختراع: مسافة تُحسب فقط من إحداثيات حقيقية مسجلة للمنشأة وإحداثيات
المستخدم التي أرسلها باختياره، وإلا ترجع None وتظهر المنشأة بعد
المحددة موقعها مع تصريح «المسافة غير محددة».
"""

import math

# حدود مصر التقريبية (البر الرئيسي وسيناء) لرفض إحداثيات خاطئة/مبدّلة.
EGYPT_BOUNDS = {"min_lat": 22.0, "max_lat": 31.75, "min_lng": 24.6, "max_lng": 37.0}


def parse_coords(lat, lng):
    """(lat, lng) كأعداد داخل مصر، أو None لأي قيمة ناقصة/خارج النطاق."""
    try:
        lat = float(lat)
        lng = float(lng)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(lat) and math.isfinite(lng)):
        return None
    if not (EGYPT_BOUNDS["min_lat"] <= lat <= EGYPT_BOUNDS["max_lat"]):
        return None
    if not (EGYPT_BOUNDS["min_lng"] <= lng <= EGYPT_BOUNDS["max_lng"]):
        return None
    return lat, lng


def distance_km(lat1, lng1, lat2, lng2):
    """مسافة خط مستقيم (هافرساين) بالكيلومتر، بدقة متر تقريبًا."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin(math.radians(lat2 - lat1) / 2) ** 2
         + math.cos(p1) * math.cos(p2)
         * math.sin(math.radians(lng2 - lng1) / 2) ** 2)
    return round(6371.0 * 2 * math.asin(min(1.0, math.sqrt(a))), 3)


def sort_by_distance(items, user_coords):
    """المحددة موقعها أولًا بالأقرب، وغير المحددة بعدها بترتيبها الأصلي.

    items: قوائم dict فيها distance_km (أو None). بلا موقع مستخدم ترجع كما هي.
    """
    if not user_coords:
        return items
    located = sorted(
        (i for i in items if i.get("distance_km") is not None),
        key=lambda i: i["distance_km"],
    )
    unlocated = [i for i in items if i.get("distance_km") is None]
    return located + unlocated
