"""طبقة Medical Context للمساعد — اختيار أقسام الملف حسب قصد الرسالة.

قواعد سلامة ثابتة:
- حد أدنى دائمًا: الحساسية + الأمراض النشطة + الأدوية النشطة.
- الأسرة لا تُرسل إلا عند سؤال عنهم صراحة.
- سقف لكل قسم مع «يوجد N إضافيًا» بدل القصّ الأعمى، وسطر صريح لكل
  قسم فارغ ذي صلة (الفراغ لا يعني عدم الوجود فعليًا).
- لا سطور وهمية («لا أدوية»/«تاريخ غير محدد») ولا مرفقات base64.
- تعليمة وسم: [مسجل] من الملف، [استنتاج] استنتاج حذر، [معلومة عامة]،
  والمسجل يغلب تاريخ المحادثة غير الموثق.
"""

import re
from datetime import date

SECTION_LABELS = {
    'allergies': 'الحساسية',
    'diseases': 'الأمراض النشطة',
    'medications': 'الأدوية النشطة',
    'labs': 'التحاليل',
    'radiology': 'الأشعة',
    'surgeries': 'العمليات',
    'vaccinations': 'التطعيمات',
    'vitals': 'العلامات الحيوية',
    'visits': 'الزيارات',
    'appointments': 'المواعيد القادمة',
    'body': 'الطول والوزن ومؤشر كتلة الجسم وفصيلة الدم',
    'family_history': 'التاريخ العائلي والوراثي والعادات',
    'family_members': 'أفراد الأسرة',
}

# حد السلامة الأدنى — يرافق كل رسالة طبية لمسجل عنده ملف.
SAFETY_SECTIONS = ('allergies', 'diseases', 'medications')

_CAPS = {
    'allergies': 10, 'diseases': 10, 'medications': 10, 'labs': 8,
    'radiology': 5, 'surgeries': 5, 'vaccinations': 8, 'vitals': 5,
    'visits': 5, 'appointments': 5, 'family_members': 20,
}

_INTENT_PATTERNS = (
    ('labs', r'تحليل|تحاليل|مختبر|سكر صائم|سكر صايم|هيموجلوبين|كرياتينين|'
             r'كوليسترول|دهون ثلاثيه|وظائف كبد|وظائف كلي|غده درقيه|فيتامين|'
             r'\blab\b|blood test|glucose|hba1c'),
    ('radiology', r'اشعه|سونار|رنين|مقطعيه|اكس راي|x-ray|mri|ct scan|ultrasound'),
    ('surgeries', r'عمليه|عمليات|جراحه|جراحي|استئصال|قيصريه|surgery|operation'),
    ('vaccinations', r'تطعيم|لقاح|vaccin'),
    ('vitals', r'علامات حيويه|علاماتي الحيويه|العلامات الحيويه|ضغطي|قياس الضغط|نبضي|حرارتي|اكسجين|تشبع|'
               r'سكر الدم|قياساتي|vital|blood pressure'),
    ('visits', r'زياره|زيارات|اخر كشف|كشفت|راجعت الدكتور|متابعه مع|visit'),
    ('appointments', r'موعدي|مواعيدي|حجز|حجوزاتي|appointment'),
    ('body', r'وزني|طولي|مؤشر كتله|كتله الجسم|سمنه|نحافه|فصيله الدم|'
             r'فصيلتي|\bbmi\b|blood type|my weight|my height'),
    ('family_history', r'تاريخ عائلي|تاريخ اسري|وراثي|وراثه|جينات|عاداتي|'
                       r'تدخين|بدخن|family history|genetic|smoking'),
    ('family_members', r'اسرتي|عائلتي|عيلتي|افراد الاسره|اولادي|اطفالي|'
                       r'ابني|بنتي|زوجتي|جوزي|امي|ابويا|اخويا|اختي|'
                       r'my family|my son|my daughter'),
    ('medications', r'دواء|ادويه|علاجي|علاج|قرص|حبه|مضاد حيوي|مسكن|'
                    r'ينفع اخد|ينفع آخد|اخد ايه|medication|medicine|drug|pill'),
    ('allergies', r'حساسيه|تحسس|allergy|allergic'),
    ('diseases', r'امراضي|مرضي|حالتي الصحيه|مزمن|chronic|my condition'),
)

_FULL_RECORD_RE = re.compile(
    r'ملفي|الملف الطبي|لخص.{0,15}(ملفي|حالتي)|ملخص.{0,15}(ملفي|حالتي)|'
    r'تقرير.{0,10}(صحي|طبي)|my (medical )?record|summary of my')

_LAB_SUMMARY_RE = re.compile(
    r'(لخص|ملخص|اشرح|راجع|قارن|ايه|ما|ازاي).{0,25}(تحاليلي|تحليل|نتائج التحاليل|نتايج التحاليل)|'
    r'(تحاليلي|نتائج تحاليلي|نتايج تحاليلي).{0,25}(لخص|ملخص|اشرح|راجع|قارن|عامل|اخبار|كويس|طبيعي)|'
    r'summar\w*.{0,20}(lab|test results)|my lab results')


def norm_text(text):
    s = str(text or '').translate(str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789'))
    s = s.lower()
    s = re.sub(r'[إأآ]', 'ا', s).replace('ة', 'ه').replace('ى', 'ي')
    s = re.sub(r'[\u064b-\u0652\u0670\u0640]', '', s)
    s = re.sub(r'[^\w\s+]', ' ', s)
    return re.sub(r'\s+', ' ', s).strip()


def detect_sections(message):
    """أقسام ذات صلة بقصد الرسالة + حد السلامة الأدنى دائمًا."""
    text = norm_text(message)
    if _FULL_RECORD_RE.search(text):
        return list(SECTION_LABELS)
    found = set(SAFETY_SECTIONS)
    for key, pattern in _INTENT_PATTERNS:
        if re.search(pattern, text):
            found.add(key)
    # سؤال دوائي/حساسية يحتاج تحاليل حديثة؟ لا — فقط عند قصد تحاليل صريح.
    return [k for k in SECTION_LABELS if k in found]


def is_lab_summary_request(message):
    return bool(_LAB_SUMMARY_RE.search(norm_text(message)))


# ── تحاليل: محلل مديات + مقارنة أحدث/سابقة ──────────────────────────
_NUM_RE = re.compile(r'-?\d+(?:\.\d+)?')


def _to_float(value):
    if value is None:
        return None
    m = _NUM_RE.search(str(value).replace(',', '.'))
    if not m:
        return None
    try:
        return float(m.group(0))
    except ValueError:
        return None


def parse_reference_range(raw):
    """يرجع (low, high, low_inclusive, high_inclusive) أو None.

    يفهم: «70-100»، «< 100»، «<=100»، «> 40»، «≥ 40»، «70 - 100 mg/dL».
    """
    if raw is None:
        return None
    s = str(raw).strip().replace('≤', '<=').replace('≥', '>=')
    s = s.replace('–', '-').replace('—', '-')
    m = re.search(r'(-?\d+(?:\.\d+)?)\s*-\s*(-?\d+(?:\.\d+)?)', s)
    if m:
        low, high = float(m.group(1)), float(m.group(2))
        return (min(low, high), max(low, high), True, True)
    m = re.search(r'(<=|<)\s*(-?\d+(?:\.\d+)?)', s)
    if m:
        return (None, float(m.group(2)), True, m.group(1) == '<=')
    m = re.search(r'(>=|>)\s*(-?\d+(?:\.\d+)?)', s)
    if m:
        return (float(m.group(2)), None, m.group(1) == '>=', True)
    return None


def lab_status(test):
    """(code, arabic_label): critical/abnormal/normal/unknown/missing."""
    status = str((test or {}).get('status') or '').strip().lower()
    if status == 'critical':
        return 'critical', 'حرج — يحتاج مراجعة طبية عاجلة'
    raw_value = (test or {}).get('result_value')
    if raw_value is None or str(raw_value).strip() == '':
        return 'missing', 'قيمة غير مدخلة'
    value = _to_float(raw_value)
    rng = parse_reference_range((test or {}).get('reference_range'))
    if value is None or rng is None:
        if status == 'abnormal':
            return 'abnormal', 'خارج المعدل (حسب حالة مسجلة في الملف)'
        return 'unknown', 'لا يمكن الحكم — المدى المرجعي غير قابل للتفسير'
    low, high, low_inc, high_inc = rng
    below = low is not None and (value < low or (value == low and not low_inc))
    above = high is not None and (value > high or (value == high and not high_inc))
    if below:
        return 'abnormal', 'أقل من المدى المرجعي'
    if above:
        return 'abnormal', 'أعلى من المدى المرجعي'
    return 'normal', 'داخل المدى المرجعي'


def _lab_date_key(test):
    raw = str((test or {}).get('test_date') or '')[:10]
    try:
        return (1, date.fromisoformat(raw).toordinal())
    except ValueError:
        return (0, 0)  # بلا تاريخ: أخيرًا


def _fmt_num(value):
    return str(int(value)) if float(value).is_integer() else str(round(value, 2))


def summarize_labs(lab_tests, cap=8):
    """أحدث قيمة لكل تحليل + السابقة مع فرق واتجاه محسوبين، اقتباس حرفي.

    يرجع (lines, total_groups, shown_groups).
    """
    groups = {}
    for test in lab_tests or []:
        if not isinstance(test, dict):
            continue
        name = str(test.get('test_name') or '').strip()
        if not name:
            continue
        groups.setdefault(norm_text(name), []).append(test)
    ordered = []
    for rows in groups.values():
        rows_sorted = sorted(rows, key=_lab_date_key, reverse=True)
        ordered.append(rows_sorted)
    ordered.sort(key=lambda rows: _lab_date_key(rows[0]), reverse=True)

    lines = []
    for rows in ordered[:cap]:
        latest = rows[0]
        code, label = lab_status(latest)
        mark = '🚨 ' if code == 'critical' else ('⚠ ' if code == 'abnormal' else '')
        bits = [f"[مسجل] {mark}{latest.get('test_name')}:"]
        if code == 'missing':
            bits.append('قيمة غير مدخلة')
        else:
            value_text = str(latest.get('result_value'))
            if latest.get('unit'):
                value_text += f" {latest.get('unit')}"
            bits.append(value_text)
        if latest.get('reference_range'):
            bits.append(f"(المدى المرجعي كما هو مسجل: {latest.get('reference_range')})")
        bits.append(f"— {label}")
        bits.append(f"بتاريخ {latest.get('test_date')}" if latest.get('test_date')
                    else 'بدون تاريخ مسجل')
        if len(rows) > 1:
            prev = rows[1]
            prev_value = _to_float(prev.get('result_value'))
            cur_value = _to_float(latest.get('result_value'))
            prev_text = 'قيمة غير مدخلة' if prev.get('result_value') in (None, '') \
                else str(prev.get('result_value')) + (
                    f" {prev.get('unit')}" if prev.get('unit') else '')
            prev_date = prev.get('test_date') or 'بدون تاريخ مسجل'
            if prev_value is not None and cur_value is not None:
                diff = cur_value - prev_value
                direction = ('ارتفع' if diff > 0 else
                             'انخفض' if diff < 0 else 'ثابت')
                bits.append(
                    f"| السابقة: {prev_text} بتاريخ {prev_date} — "
                    f"{direction} بمقدار {_fmt_num(abs(diff))}"
                    + (f" {latest.get('unit')}" if latest.get('unit') else ''))
            else:
                bits.append(f"| السابقة: {prev_text} بتاريخ {prev_date} — "
                            'لا يمكن حساب الفرق لقيمة غير رقمية')
        lines.append('  • ' + ' '.join(bits))
    return lines, len(ordered), min(len(ordered), cap)


# ── منسّقات الأقسام ──────────────────────────────────────────────────
def _join_bits(bits):
    return ' — '.join(str(b) for b in bits if b not in (None, ''))


def _section_lines(key, summary, family_members, appointments):
    """(lines, count) لقسم واحد؛ count=0 يعني فارغًا."""
    if key == 'allergies':
        rows = summary.get('allergies') or []
        lines = ['  • [مسجل] ' + _join_bits([
            a.get('allergen'),
            f"الشدة: {a.get('severity')}" if a.get('severity') else None,
            f"التفاعل: {a.get('reaction')}" if a.get('reaction') else None,
        ]) for a in rows[:_CAPS[key]]]
        return lines, len(rows)
    if key == 'diseases':
        rows = [d for d in (summary.get('diseases') or [])
                if str(d.get('status') or 'active') in ('active', 'chronic')]
        history = summary.get('medical_history') or {}
        lines = ['  • [مسجل] ' + _join_bits([
            d.get('name'),
            f"من {d.get('diagnosis_date')}" if d.get('diagnosis_date') else None,
            f"الطبيب: {d.get('treating_doctor')}" if d.get('treating_doctor') else None,
        ]) for d in rows[:_CAPS[key]]]
        if history.get('chronic_conditions'):
            lines.append('  • [مسجل] أمراض مزمنة (نص حر): '
                         + str(history['chronic_conditions'])[:200])
        return lines, len(rows) + (1 if history.get('chronic_conditions') else 0)
    if key == 'medications':
        rows = [m for m in (summary.get('medications') or [])
                if m.get('is_active') is not False]
        lines = ['  • [مسجل] ' + _join_bits([
            m.get('name'), m.get('dosage'), m.get('frequency'),
            f"من {m.get('start_date')}" if m.get('start_date') else None,
        ]) for m in rows[:_CAPS[key]]]
        return lines, len(rows)
    if key == 'labs':
        lines, total, _shown = summarize_labs(
            summary.get('lab_tests') or [], cap=_CAPS[key])
        return lines, total
    if key == 'radiology':
        rows = summary.get('radiology') or []
        lines = ['  • [مسجل] ' + _join_bits([
            f"{r.get('scan_type') or ''} {r.get('body_part') or ''}".strip(),
            f"بتاريخ {r.get('scan_date')}" if r.get('scan_date') else None,
            f"الانطباع: {str(r.get('impression'))[:160]}" if r.get('impression') else None,
        ]) for r in rows[:_CAPS[key]]]
        return lines, len(rows)
    if key == 'surgeries':
        rows = summary.get('surgeries') or []
        lines = ['  • [مسجل] ' + _join_bits([
            s.get('name'),
            f"بتاريخ {s.get('surgery_date')}" if s.get('surgery_date') else None,
            f"المستشفى: {s.get('hospital')}" if s.get('hospital') else None,
            f"النتيجة: {s.get('outcome')}" if s.get('outcome') else None,
            f"مضاعفات: {str(s.get('complications'))[:120]}" if s.get('complications') else None,
        ]) for s in rows[:_CAPS[key]]]
        return lines, len(rows)
    if key == 'vaccinations':
        rows = summary.get('vaccinations') or []
        lines = ['  • [مسجل] ' + _join_bits([
            v.get('vaccine_name'),
            f"بتاريخ {v.get('date_given')}" if v.get('date_given') else None,
        ]) for v in rows[:_CAPS[key]]]
        return lines, len(rows)
    if key == 'vitals':
        rows = summary.get('vitals') or []
        lines = []
        for v in rows[:_CAPS[key]]:
            bits = []
            for field, label in (('blood_pressure', 'الضغط'),
                                 ('heart_rate', 'النبض'),
                                 ('temperature', 'الحرارة'),
                                 ('respiratory_rate', 'التنفس'),
                                 ('spo2', 'الأكسجين'),
                                 ('blood_sugar', 'سكر الدم')):
                if v.get(field) not in (None, ''):
                    bits.append(f"{label}: {v[field]}")
            when = _join_bits([v.get('reading_date'), v.get('reading_time')])
            lines.append('  • [مسجل] ' + _join_bits(
                [when or 'بدون تاريخ', '، '.join(bits) or None]))
        return lines, len(rows)
    if key == 'visits':
        rows = summary.get('visits') or []
        lines = ['  • [مسجل] ' + _join_bits([
            v.get('visit_date') or 'بدون تاريخ',
            v.get('provider'), v.get('place'),
            f"السبب: {str(v.get('reason'))[:120]}" if v.get('reason') else None,
            f"النتيجة: {str(v.get('result_notes'))[:160]}" if v.get('result_notes') else None,
        ]) for v in rows[:_CAPS[key]]]
        return lines, len(rows)
    if key == 'appointments':
        rows = appointments or []
        lines = ['  • [مسجل] ' + _join_bits([
            a.get('doctor'), a.get('when'), a.get('status'),
        ]) for a in rows[:_CAPS[key]]]
        return lines, len(rows)
    if key == 'body':
        patient = summary.get('patient') or {}
        bits = []
        if patient.get('height'):
            bits.append(f"الطول: {patient['height']} سم")
        if patient.get('weight'):
            bits.append(f"الوزن: {patient['weight']} كجم")
        if patient.get('bmi'):
            bits.append(f"BMI: {patient['bmi']}"
                        + (f" ({patient['bmi_category']})"
                           if patient.get('bmi_category') else ''))
        if patient.get('blood_type'):
            bits.append(f"فصيلة الدم: {patient['blood_type']}")
        return (['  • [مسجل] ' + ' — '.join(bits)] if bits else []), len(bits)
    if key == 'family_history':
        history = summary.get('medical_history') or {}
        lines = []
        for item in (history.get('family_history') or [])[:10]:
            if isinstance(item, dict):
                lines.append('  • [مسجل] ' + _join_bits([
                    item.get('disease'), item.get('relation'),
                    item.get('notes')]))
            elif str(item).strip():
                lines.append(f'  • [مسجل] {item}')
        if history.get('genetic_conditions'):
            lines.append('  • [مسجل] أمراض وراثية: '
                         + str(history['genetic_conditions'])[:200])
        habits = []
        for field, label in (('smoking_status', 'التدخين'),
                             ('alcohol_use', 'الكحول'),
                             ('physical_activity', 'النشاط البدني'),
                             ('diet_type', 'النظام الغذائي')):
            if history.get(field):
                habits.append(f"{label}: {history[field]}")
        if history.get('smoking_years'):
            habits.append(f"سنوات التدخين: {history['smoking_years']}")
        if habits:
            lines.append('  • [مسجل] العادات: ' + '، '.join(habits))
        return lines, len(lines)
    if key == 'family_members':
        rows = family_members or []
        lines = []
        for m in rows[:_CAPS[key]]:
            parts = [m.get('full_name'), f"الصلة: {m.get('relationship')}"]
            if m.get('age') is not None:
                parts.append(f"السن: {m['age']}")
            if m.get('blood_type'):
                parts.append(f"فصيلة الدم: {m['blood_type']}")
            for field, label in (('chronic_diseases', 'أمراض مزمنة'),
                                 ('allergies', 'حساسية'),
                                 ('current_medications', 'أدوية حالية')):
                if m.get(field):
                    parts.append(f"{label}: {'، '.join(map(str, m[field]))}")
            lines.append('  • [مسجل] ' + ' — '.join(p for p in parts if p))
        return lines, len(rows)
    return [], 0


_EMPTY_LINES = {
    'allergies': 'لا توجد حساسية مسجلة في ملفك (قسم فارغ — لا يعني أنه لا توجد حساسية فعليًا).',
    'diseases': 'لا توجد أمراض نشطة مسجلة في ملفك (قسم فارغ — لا يعني عدم وجود مرض فعليًا).',
    'medications': 'لا توجد أدوية نشطة مسجلة في ملفك (قسم فارغ — لا يعني أنك لا تتناول أدوية فعليًا).',
    'labs': 'لا توجد تحاليل مسجلة في ملفك (قسم فارغ).',
    'radiology': 'لا توجد أشعة مسجلة في ملفك (قسم فارغ).',
    'surgeries': 'لا توجد عمليات مسجلة في ملفك (قسم فارغ).',
    'vaccinations': 'لا توجد تطعيمات مسجلة في ملفك (قسم فارغ).',
    'vitals': 'لا توجد علامات حيوية مسجلة في ملفك (قسم فارغ).',
    'visits': 'لا توجد زيارات مسجلة في ملفك (قسم فارغ).',
    'appointments': 'لا توجد مواعيد قادمة مسجلة (قسم فارغ).',
    'body': 'لا يوجد طول/وزن/فصيلة دم مسجلة في ملفك (قسم فارغ).',
    'family_history': 'لا يوجد تاريخ عائلي/وراثي أو عادات مسجلة في ملفك (قسم فارغ).',
    'family_members': 'لا يوجد أفراد أسرة مسجلون في حسابك (قسم فارغ).',
}

_CONTEXT_INSTRUCTIONS = (
    'تعليمات الوسم والمصدر: كل معلومة من الملف موسومة [مسجل]؛ '
    'أي استنتاج منك وسمه [استنتاج] واجعله حذرًا؛ والمعلومة العامة '
    'وسمها [معلومة عامة]. بيانات الملف المسجلة تغلب أي معلومة '
    'متعارضة في تاريخ المحادثة، وتاريخ المحادثة غير موثق فلا تعامله '
    'كحقيقة مسجلة. القسم الفارغ لا يعني عدم وجود الحالة فعليًا. '
    'اقتبس القيم والتواريخ كما هي مسجلة حرفيًا ولا تخترع بيانات.'
)


def build_medical_context(summary, message=None, family_members=None,
                          appointments=None, sections=None):
    """يرجع dict: text/state/sections_used/sections_empty.

    state: used (محتوى فعلي بلا نقص ذي صلة) / partial (محتوى مع قسم
    فارغ ذي صلة أو عناصر إضافية فوق السقف) / empty (لا محتوى في
    الأقسام المختارة). حالات none/unavailable/not_requested يحددها
    المسار (ضيف/فشل قراءة/رد حتمي لا يحتاج ملفًا).
    """
    if not isinstance(summary, dict):
        summary = {}
    chosen = sections or (detect_sections(message) if message
                          else list(SECTION_LABELS))
    # الأسرة فقط عند قصد صريح — حتى في الملخص الكامل بلا رسالة لا تُرسل.
    if message is not None and 'family_members' not in detect_sections(message):
        chosen = [k for k in chosen if k != 'family_members']
    lines = ['الملف الطبي للمريض نفسه (أقسام مختارة حسب سؤاله):',
             _CONTEXT_INSTRUCTIONS]
    used, empty = [], []
    overflow = False
    for key in chosen:
        if key not in SECTION_LABELS:
            continue
        section_lines, count = _section_lines(
            key, summary, family_members, appointments)
        label = SECTION_LABELS[key]
        if count and section_lines:
            lines.append(f'{label}:')
            lines.extend(section_lines)
            shown = min(count, _CAPS.get(key, count))
            if count > shown:
                overflow = True
                lines.append(f'  • يوجد {count - shown} إضافيًا في قسم '
                             f'{label} لم يُعرض هنا.')
            used.append({'key': key, 'label': label, 'count': count})
        else:
            lines.append(f'{label}: {_EMPTY_LINES[key]}')
            empty.append({'key': key, 'label': label, 'count': 0})
    if not used:
        state = 'empty'
    elif empty or overflow:
        state = 'partial'
    else:
        state = 'used'
    return {
        'text': '\n'.join(lines),
        'state': state,
        'sections_used': used,
        'sections_empty': empty,
    }


# ── حماية حساسية البنسلين الحتمية ────────────────────────────────────
_PENICILLIN_MESSAGE_TERMS = (
    'اوجمنتين', 'augmentin', 'اموكسيسيلين', 'أموكسيسيلين', 'amoxicillin',
    'امبيسيلين', 'أمبيسيلين', 'ampicillin', 'بنسلين', 'penicillin',
    'هاي بيوتك', 'hibiotic', 'كلافوكس', 'clavox', 'اموكسيل', 'amoxil',
)
_PENICILLIN_ALLERGEN_TERMS = (
    'بنسلين', 'penicillin', 'اموكسيسيلين', 'أموكسيسيلين', 'amoxicillin',
    'امبيسيلين', 'أمبيسيلين', 'ampicillin', 'اوجمنتين', 'augmentin',
    'بيتا لاكتام', 'beta lactam', 'beta-lactam',
)


def penicillin_allergy_guard(message, allergies):
    """رد حتمي أو None: حساسية بنسلين مسجلة + سؤال عن دواء من عائلته.

    لا طمأنة أبدًا، ولا حكم بأن الدواء آمن؛ التقييم الطبي وحده يقرر.
    """
    text = norm_text(message)
    asked = [t for t in _PENICILLIN_MESSAGE_TERMS
             if norm_text(t) in text]
    if not asked:
        return None
    recorded = None
    for allergy in allergies or []:
        allergen = str((allergy or {}).get('allergen') or '')
        if any(norm_text(t) in norm_text(allergen)
               for t in _PENICILLIN_ALLERGEN_TERMS):
            recorded = allergy
            break
    if recorded is None:
        return None
    allergen = recorded.get('allergen')
    reaction = str(recorded.get('reaction') or '').strip()
    severity = str(recorded.get('severity') or '').strip()
    lines = [
        f'⚠ تنبيه سلامة من ملفك الطبي: مسجل عندك حساسية من «{allergen}»'
        + (f' (الشدة المسجلة: {severity})' if severity else '')
        + (f'، والتفاعل المسجل: {reaction}.' if reaction else '.'),
        'الدواء الذي سألت عنه (أوجمنتين/أموكسيسيلين/أمبيسيلين/بنسلين) '
        'من عائلة البنسلين نفسها، فقد يسبب تفاعلًا تحسسيًا عند من لديه '
        'حساسية مسجلة منها.',
        'لا تتناوله دون تقييم طبي مباشر — راجع الطبيب أو الصيدلي قبل '
        'أي جرعة، وأخبره بحساسية البنسلين المسجلة عندك. لا أستطيع '
        'طمأنتك بأن تناوله آمن في حالتك.',
    ]
    if not reaction:
        lines.append(
            'طبيعة التفاعل غير مسجلة في ملفك: ما الذي حدث لك عندما '
            'تناولت البنسلين سابقًا (طفح، تورم، ضيق تنفس، أم شيء آخر)؟ '
            'إخبار الطبيب بذلك يساعده على التقييم، وتقدر تسجله في ملفك.')
    lines.append(
        'لو تناولته فعلًا وظهر تورم أو ضيق تنفس أو دوخة شديدة، اتصل '
        'بالإسعاف فورًا على 123.')
    return '\n'.join(lines)
