"""مؤشر كتلة الجسم BMI — محسوب دائمًا من الطول والوزن الحاليين.

لا يُخزَّن BMI في قاعدة البيانات حتى لا يقدُم عند تعديل الطول أو الوزن
من أي مكان؛ كل عرض أو تقرير أو QR يحسبه لحظيًا من القيم الحالية.
التصنيف عام للبالغين، وللأطفال يحتاج منحنيات العمر والجنس.
"""

BMI_NOTE = 'مؤشر عام لا تشخيص — يُفسَّر مع الطبيب حسب العمر والحالة'
BMI_CHILD_NOTE = 'للأطفال يُفسَّر BMI بمنحنيات العمر والجنس مع الطبيب، لا بتصنيف البالغين'


def parse_body_measure(value, kind):
    """(قيمة أو None، خطأ أو None) — فارغ يعني مسح القيمة."""
    if value in (None, ''):
        return None, None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None, 'الطول أو الوزن غير صالح'
    # مدى يقبل الطفل والرضيع أيضًا، لا البالغ فقط
    low, high = (30, 250) if kind == 'height' else (0.5, 500)
    if not (low <= number <= high):
        return None, ('الطول يجب أن يكون بين 30 و250 سم' if kind == 'height'
                      else 'الوزن يجب أن يكون بين 0.5 و500 كجم')
    return number, None


def bmi_info(height_cm, weight_kg, age=None):
    """{'bmi', 'bmi_category', 'bmi_note'} أو قيم None بلا طول/وزن صالحين."""
    try:
        height = float(height_cm) if height_cm not in (None, '') else None
        weight = float(weight_kg) if weight_kg not in (None, '') else None
    except (TypeError, ValueError):
        height = weight = None
    if not height or not weight or not (30 <= height <= 250) or not (0.5 <= weight <= 500):
        return {'bmi': None, 'bmi_category': None, 'bmi_note': BMI_NOTE}
    bmi = round(weight / ((height / 100) ** 2), 1)
    if age is not None and age < 18:
        return {'bmi': bmi, 'bmi_category': 'يحتاج تقييم حسب العمر',
                'bmi_note': BMI_CHILD_NOTE}
    if bmi < 18.5:
        category = 'نقص الوزن'
    elif bmi < 25:
        category = 'ضمن النطاق الطبيعي'
    elif bmi < 30:
        category = 'زيادة الوزن'
    else:
        category = 'سمنة'
    return {'bmi': bmi, 'bmi_category': category, 'bmi_note': BMI_NOTE}
