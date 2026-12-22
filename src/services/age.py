"""مصدر واحد لحساب السن من تاريخ الميلاد (ميلادي) لكل التقارير.

تاريخ الميلاد منفصل تمامًا عن تاريخ التسجيل: غيابه يعني «غير مسجل»
(لا عمر صفر ولا تصنيف رضيع)، ولا يُستبدل أبدًا بتاريخ إنشاء الحساب.
"""
from datetime import date

MIN_DOB = date(1900, 1, 1)
MAX_AGE = 120


def calc_age(dob, today=None):
    if not dob:
        return None
    today = today or date.today()
    age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
    return age if 0 <= age <= MAX_AGE else None


def parse_dob(value, today=None):
    """(date|None, error|None) — فارغ يعني غير مسجل، لا خطأ ولا اختراع."""
    if value in (None, ''):
        return None, None
    if isinstance(value, date):
        dob = value
    else:
        try:
            dob = date.fromisoformat(str(value).strip()[:10])
        except ValueError:
            return None, 'تاريخ الميلاد غير صالح — اكتبه بصيغة يوم/شهر/سنة صحيحة'
    today = today or date.today()
    if dob > today:
        return None, 'تاريخ الميلاد لا يمكن أن يكون في المستقبل'
    if dob < MIN_DOB or calc_age(dob, today) is None:
        return None, 'تاريخ الميلاد غير معقول — راجعه وصحّحه'
    return dob, None


def is_registration_day_dob(dob, created_at):
    """تاريخ ميلاد يساوي يوم إنشاء الحساب = الافتراضي القديم المشبوه."""
    if not dob or not created_at:
        return False
    created_day = created_at.date() if hasattr(created_at, 'date') else created_at
    return dob == created_day
