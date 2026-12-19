"""مصدر واحد لحساب السن من تاريخ الميلاد (ميلادي) لكل التقارير."""
from datetime import date


def calc_age(dob, today=None):
    if not dob:
        return None
    today = today or date.today()
    age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
    return age if age >= 0 else None
