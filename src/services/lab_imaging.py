"""قاموس تحاليل/أشعة: بذر أسماء وتصنيف فقط، بحث تشابه، أسئلة
بروتوكول وإجابات، ومنع تأكيد عند مراجعة/وظائف كلى.

لا تحضير ولا أسعار ولا مدد في البذر — فارغة حتى مصدر موثوق مراجع
أو إدخال الجهة. الأسئلة فحص سلامة قياسي من بروتوكولات ACR، لا
قرار طبي آلي: الإجابة المثيرة للمراجعة تحوّل الطلب للمركز فقط.
"""
import difflib
from datetime import datetime

from sqlalchemy import or_

from src.models.user import db

ACR_CONTRAST = ('ACR Manual on Contrast Media',
                'https://www.acr.org/Clinical-Resources/'
                'Contrast-Manual')
ACR_MR = ('ACR Manual on MR Safety',
          'https://www.acr.org/Clinical-Resources/Radiology-Safety/'
          'MR-Safety')

_seeded = False


def seed_catalog():
    global _seeded
    if _seeded:
        return
    from src.models.lab_imaging import (
        ExamQuestion, ImagingExam, LabTestCatalog,
        ensure_lab_imaging_tables)
    from src.services.lab_imaging_catalog_data import (
        IMAGING_EXAMS, LAB_TESTS)
    ensure_lab_imaging_tables()
    existing = {c for (c,) in db.session.query(LabTestCatalog.code)}
    for code, name_en, name_ar, sample, category in LAB_TESTS:
        if code not in existing:
            db.session.add(LabTestCatalog(
                code=code, name_en=name_en, name_ar=name_ar,
                sample_type=sample, category=category))
    existing = {c for (c,) in db.session.query(ImagingExam.code)}
    for code, name_en, name_ar, modality, body, contrast in IMAGING_EXAMS:
        if code not in existing:
            db.session.add(ImagingExam(
                code=code, name_en=name_en, name_ar=name_ar,
                modality=modality, body_part=body,
                uses_contrast=bool(contrast)))
    db.session.commit()
    _seed_questions()
    _seeded = True



YES_NO_NA = ['نعم', 'لا', 'لا ينطبق']
PREGNANCY_RULE = {'gender': 'female', 'age_min': 12, 'age_max': 55}
SEDATION_RULE = {'age_lt': 6}
RISK_WARNING = ('إجابتك تحتاج مراجعة الجهة قبل تأكيد الموعد — '
                'يمكنك إرسال الطلب وستتواصل الجهة معك')


def _seed_questions():
    """بذرة أسئلة قابلة للتوسع في exam_questions الحالي: صفوف قائمة
    لا تُستبدل، والناقص يُضاف بكود وشرط ظهور وإجابة خطر وتحذير."""
    from src.models.lab_imaging import (
        ExamQuestion, ImagingExam, LabTestCatalog)
    existing = {}
    for row in ExamQuestion.query.filter(
            ExamQuestion.provider_user_id.is_(None)).all():
        existing[(row.exam_kind, row.exam_id, row.question_ar)] = row
    pending = []

    def add(kind, exam_id, text, code, answer_type='choice',
            options=None, required=True, blocks=False, order=0,
            protocol=ACR_CONTRAST, rule=None, risk='نعم'):
        key = (kind, exam_id, text)
        row = existing.get(key)
        if row is not None:
            # استكمال أعمدة نسخة 4 للصفوف القديمة بلا تغيير نصها
            if not row.code:
                row.code = code
            if row.trigger_rule is None and rule:
                row.trigger_rule = rule
            if not row.risk_answer and blocks:
                row.risk_answer = risk
            if not row.warning_ar and blocks:
                row.warning_ar = RISK_WARNING
            return
        row = ExamQuestion(
            exam_kind=kind, exam_id=exam_id, question_ar=text,
            answer_type=answer_type,
            options=options if options is not None else YES_NO_NA,
            required=required, blocks_booking=blocks,
            sort_order=order, source=protocol[1],
            reviewed_at=datetime.utcnow(), protocol_ref=protocol[0],
            protocol_version='current', code=code, trigger_rule=rule,
            risk_answer=risk if blocks else None,
            warning_ar=RISK_WARNING if blocks else None)
        existing[key] = row
        pending.append(row)

    for exam in ImagingExam.query.all():
        order = 0
        if exam.modality == 'mri':
            for code, text in (
                    ('mri_pacemaker',
                     'هل لديك منظم ضربات قلب أو جهاز مزروع في الجسم؟'),
                    ('mri_metal',
                     'هل لديك أجسام معدنية أو شظايا أو مشابك جراحية؟'),
                    ('mri_claustrophobia',
                     'هل تعاني من الخوف من الأماكن المغلقة؟')):
                order += 1
                add('imaging', exam.id, text, code, blocks=True,
                    order=order, protocol=ACR_MR)
        if exam.uses_contrast:
            order += 1
            add('imaging', exam.id,
                'هل سبق أن حدثت لك حساسية من صبغة أشعة؟',
                'contrast_allergy', blocks=True, order=order)
            order += 1
            add('imaging', exam.id,
                'هل لديك مرض بالكلى أو قصور في وظائفها؟',
                'contrast_kidney', blocks=True, order=order)
            order += 1
            add('imaging', exam.id,
                'هل تتناول الميتفورمين أو أدوية مهمة أخرى؟ اذكرها',
                'contrast_medications', answer_type='text',
                options=[], required=False, order=order)
        if exam.modality in ('ct', 'xray', 'fluoroscopy', 'nuclear') \
                or exam.uses_contrast:
            order += 1
            add('imaging', exam.id, 'هل يوجد احتمال حمل؟', 'pregnancy',
                blocks=True, order=order, rule=PREGNANCY_RULE)
        if exam.modality == 'ultrasound' and exam.body_part in (
                'abdomen', 'abdomen_pelvis', 'liver_gallbladder'):
            order += 1
            add('imaging', exam.id,
                'هل صمت 6 ساعات قبل فحص البطن بالموجات الصوتية؟',
                'us_abdomen_fasting', blocks=True, order=order,
                risk='لا')
        order += 1
        add('imaging', exam.id,
            'هل يحتاج الطفل إلى تهدئة أو تخدير لإتمام الفحص؟',
            'child_sedation', blocks=True, order=order,
            rule=SEDATION_RULE)
        if exam.modality in ('ct', 'mri'):
            order += 1
            add('imaging', exam.id, 'ما وزنك الحالي بالكيلوجرام؟',
                'weight', answer_type='number', options=[],
                required=False, order=order,
                protocol=ACR_MR if exam.modality == 'mri'
                else ACR_CONTRAST)

    fasting_hours = {
        'fasting_glucose': '8 ساعات', 'ogtt': '8 ساعات',
        'lipid_profile': '9–12 ساعة', 'cholesterol_total': '9–12 ساعة',
        'triglycerides': '9–12 ساعة',
    }
    for test in LabTestCatalog.query.all():
        if test.code in fasting_hours:
            add('lab', test.id,
                f'هل صمت {fasting_hours[test.code]} قبل سحب العينة؟',
                'lab_fasting', blocks=True, order=1, risk='لا')
        if test.code == 'urine_analysis':
            add('lab', test.id,
                'هل العينة من أول بول صباحي ومن منتصف التبول؟',
                'urine_first_morning', blocks=True, order=1, risk='لا')
        if test.category == 'hormones' or test.code == 'vitamin_d_25oh':
            add('lab', test.id,
                'اكتب أدوية الهرمونات أو المكملات التي تتناولها '
                'ووقت آخر جرعة إن وجدت',
                'hormone_medications', answer_type='text', options=[],
                required=False, order=2)

    # احتياطي الكتابة الحرة: exam_id=0 بلا فحص قاموس
    add('imaging', 0, 'هل سبق أن حدثت لك حساسية من صبغة أشعة؟',
        'contrast_allergy', blocks=True, order=1)
    add('imaging', 0, 'هل لديك مرض بالكلى أو قصور في وظائفها؟',
        'contrast_kidney', blocks=True, order=2)
    add('imaging', 0,
        'هل تتناول الميتفورمين أو أدوية مهمة أخرى؟ اذكرها',
        'contrast_medications', answer_type='text', options=[],
        required=False, order=3)
    add('imaging', 0, 'هل يوجد احتمال حمل؟', 'pregnancy',
        blocks=True, order=4, rule=PREGNANCY_RULE)
    add('imaging', 0,
        'هل يحتاج الطفل إلى تهدئة أو تخدير لإتمام الفحص؟',
        'child_sedation', blocks=True, order=5, rule=SEDATION_RULE)
    add('lab', 0, 'اكتب الأدوية الحالية التي تتناولها إن وجدت',
        'fallback_medications', answer_type='text', options=[],
        required=False, order=1)

    if pending:
        db.session.add_all(pending)
    db.session.commit()


def _patient_context(patient=None, gender=None, age=None):
    if patient is not None:
        gender = gender or getattr(patient, 'gender', None)
        if age is None and getattr(patient, 'date_of_birth', None):
            try:
                from src.services.age import calc_age
                age = calc_age(patient.date_of_birth)
            except Exception:
                age = None
    try:
        age = int(age) if age not in (None, '') else None
    except (TypeError, ValueError):
        age = None
    return (str(gender).lower() if gender else None), age


def _question_applies(question, gender, age, contrast=None):
    rule = question.trigger_rule or {}
    if not rule and question.code == 'pregnancy':
        rule = PREGNANCY_RULE
    if not rule and question.code == 'child_sedation':
        rule = SEDATION_RULE
    if not rule and 'احتمال حمل' in (question.question_ar or ''):
        rule = PREGNANCY_RULE
    # احتياطي صبغة بلا صبغة لا يُسأل عن حساسية/كلى الصبغة
    if question.exam_id == 0 and contrast is False and (
            question.code or '').startswith('contrast_'):
        return False
    if rule.get('gender') and gender and gender != rule['gender']:
        return False
    if age is not None:
        if rule.get('age_min') is not None and age < rule['age_min']:
            return False
        if rule.get('age_max') is not None and age > rule['age_max']:
            return False
        if rule.get('age_lt') is not None and age >= rule['age_lt']:
            return False
    return True


def questions_for(kind, exam_id, provider_user_id=None, patient=None,
                  gender=None, age=None, contrast=None):
    """أسئلة عنصر واحد؛ التوقيع القديم يعمل كما هو، والسياق الجديد
    (جنس/عمر/صبغة) اختياري ويصفّي المشروط فقط عند معرفته."""
    from src.models.lab_imaging import ExamQuestion
    seed_catalog()
    query = ExamQuestion.query.filter_by(exam_kind=kind, exam_id=exam_id)
    if provider_user_id:
        query = query.filter(or_(
            ExamQuestion.provider_user_id.is_(None),
            ExamQuestion.provider_user_id == provider_user_id))
    else:
        query = query.filter(ExamQuestion.provider_user_id.is_(None))
    rows = query.order_by(ExamQuestion.sort_order,
                          ExamQuestion.id).all()
    gender, age = _patient_context(patient, gender, age)
    return [row for row in rows
            if _question_applies(row, gender, age, contrast)]


# اسم الواجهة المطلوب في مواصفة نسخة 4 — نفس الدالة بلا كسر
getQuestionsForExam = questions_for


def search_catalog(model, q, limit=20):
    """جزئي عربي/إنجليزي + أخطاء إملائية، ترتيب تشابه، أفضل 20."""
    seed_catalog()
    q = (q or '').strip()
    if len(q) < 2:
        return []
    like = f'%{q}%'
    candidates = model.query.filter(or_(
        model.name_ar.ilike(like), model.name_en.ilike(like),
        model.code.ilike(like.replace(' ', '-')))).limit(300).all()
    if len(candidates) < limit:
        if db.engine.dialect.name == 'postgresql':
            try:
                from sqlalchemy import text
                rows = db.session.execute(text(
                    f'SELECT id FROM {model.__tablename__} '
                    'WHERE similarity(name_en, :q) > 0.2 '
                    'OR similarity(name_ar, :q) > 0.2 '
                    'ORDER BY GREATEST(similarity(name_en, :q), '
                    'similarity(name_ar, :q)) DESC LIMIT 50'),
                    {'q': q}).fetchall()
                ids = [r[0] for r in rows]
                extra = model.query.filter(
                    model.id.in_(ids)).all() if ids else []
            except Exception:
                db.session.rollback()
                extra = []
        else:
            extra = []
        seen = {c.id for c in candidates}
        candidates += [c for c in extra if c.id not in seen]
    if len(candidates) < limit:
        # بديل أخطاء إملائية بلا pg_trgm (SQLite/غياب امتداد)
        ql = q.lower()
        scored = []
        for row in model.query.all():
            best = max(difflib.SequenceMatcher(
                None, ql, (row.name_en or '').lower()).ratio(),
                difflib.SequenceMatcher(
                    None, ql, row.name_ar or '').ratio())
            if best > 0.55:
                scored.append((best, row))
        scored.sort(key=lambda item: -item[0])
        seen = {c.id for c in candidates}
        candidates += [row for _, row in scored if row.id not in seen]
    ql = q.lower()

    def score(row):
        fields = [row.name_ar or '', row.name_en or '']
        best = max(difflib.SequenceMatcher(
            None, ql, f.lower()).ratio() for f in fields)
        starts = any(f.lower().startswith(ql) for f in fields)
        contains = any(ql in f.lower() for f in fields)
        return (0 if starts else 1 if contains else 2, -best,
                len(row.name_en or ''))

    candidates.sort(key=score)
    return candidates[:limit]


def provider_offers(kind, ids):
    """أسعار/توافر جهات معتمدة فقط — سعر الجهة هو المعتمد."""
    from src.models.lab_imaging import ImagingPrice, LabTestPrice
    from src.models.provider import ProviderRegistration
    offers = {}
    if not ids:
        return offers
    if kind == 'lab':
        rows = LabTestPrice.query.filter(
            LabTestPrice.test_id.in_(ids),
            LabTestPrice.in_stock.is_(True)).all()
        key = lambda r: r.test_id
        reg_id = lambda r: r.lab_id
    else:
        rows = ImagingPrice.query.filter(
            ImagingPrice.exam_id.in_(ids),
            ImagingPrice.available.is_(True)).all()
        key = lambda r: r.exam_id
        reg_id = lambda r: r.center_id
    for row in rows:
        provider = db.session.get(ProviderRegistration, reg_id(row))
        if provider is None or provider.status != 'approved':
            continue
        offers.setdefault(key(row), []).append({
            'provider_name': provider.legal_name,
            'city': provider.city,
            'price_egp': row.price_egp,
            'available': True,
            'updated_at': (row.updated_at.isoformat()
                           if row.updated_at else None),
        })
    return offers


RISK_ANSWERS = {'نعم', 'yes', 'true', '1'}


def save_answers(request_kind, request_id, patient_id, kind, exam_ids,
                 answers, patient=None, gender=None, age=None,
                 contrast=None, item_names=None):
    """تحقق أسئلة مطلوبة وحفظ snapshot مرتبط بالعنصر والطلب.

    يرجع (error, needs_review). payload القديم {question_id, answer}
    يعمل كما هو، والجديد يضيف exam_id/item_name لكل إجابة. إجابة
    الخطر تحذير ومراجعة جهة، ولا تمنع إرسال الطلب نفسه.
    """
    from src.models.lab_imaging import (
        ExamAnswer, ExamQuestion, ImagingExam, LabTestCatalog)
    answers = answers or []
    exam_ids = [int(e) for e in (exam_ids or [])]
    by_pair = {}
    by_question = {}
    for item in answers:
        if not isinstance(item, dict) or not item.get('question_id'):
            continue
        qid = int(item['question_id'])
        by_question[qid] = item
        exam_id = item.get('exam_id', item.get('item_id'))
        if exam_id is not None:
            by_pair[(int(exam_id), qid)] = item
    for exam_id in exam_ids:
        for question in questions_for(
                kind, exam_id, patient=patient, gender=gender,
                age=age, contrast=contrast):
            entry = by_pair.get((exam_id, question.id)) \
                or by_question.get(question.id)
            value = entry.get('answer') if entry else None
            if question.required and (
                    value is None or str(value).strip() == ''):
                return (f'أجب عن سؤال ما قبل الفحص: '
                        f'{question.question_ar}'), False
    needs_review = False
    seen = set()
    for item in answers:
        if not isinstance(item, dict) or not item.get('question_id'):
            continue
        qid = int(item['question_id'])
        question = db.session.get(ExamQuestion, qid)
        if question is None or question.exam_kind != kind \
                or question.exam_id not in exam_ids:
            return 'سؤال غير مرتبط بالفحص المختار', False
        if qid in seen:
            continue
        seen.add(qid)
        text_value = str(item.get('answer') or '').strip()
        if not text_value:
            continue
        risk_answer = question.risk_answer or 'نعم'
        risk = text_value == risk_answer or (
            risk_answer == 'نعم'
            and text_value.lower() in RISK_ANSWERS)
        item_name = (item.get('item_name') or '').strip()
        if not item_name and item_names:
            item_name = item_names.get(question.exam_id) \
                or item_names.get(str(question.exam_id)) or ''
        if not item_name and question.exam_id:
            model = LabTestCatalog if kind == 'lab' else ImagingExam
            row = db.session.get(model, question.exam_id)
            item_name = row.name_ar if row else ''
        db.session.add(ExamAnswer(
            request_kind=request_kind, request_id=request_id,
            patient_id=patient_id, question_id=question.id,
            answer=text_value,
            question_text_snapshot=question.question_ar,
            item_id=question.exam_id or None,
            item_name_snapshot=item_name or None,
            warning_snapshot=(question.warning_ar if risk else None),
            protocol_ref=question.protocol_ref,
            protocol_version=question.protocol_version,
            review_status='needs_review' if risk else 'pending'))
        if risk and question.blocks_booking:
            needs_review = True
    return None, needs_review


def confirmation_block(request_kind, item):
    """سبب منع تأكيد الموعد أو None — منع إجرائي لا حكم طبي آلي."""
    from src.models.lab_imaging import ExamAnswer, KidneyFunctionResult
    if getattr(item, 'review_state', None) == 'needs_info':
        return ('الطلب بانتظار استكمال بيانات من المريض — '
                'لا تأكيد قبل الاستكمال')
    blocking = ExamAnswer.query.filter_by(
        request_kind=request_kind, request_id=item.id,
        review_status='needs_review').first()
    if blocking:
        return ('إجابات ما قبل الفحص تحتاج مراجعة المركز أولًا — '
                'لا تأكيد تلقائي')
    if request_kind == 'radiology' and getattr(item, 'uses_contrast',
                                               False):
        accepted = KidneyFunctionResult.query.filter_by(
            request_kind='radiology', request_id=item.id,
            status='accepted').order_by(
            KidneyFunctionResult.id.desc()).first()
        if accepted is None:
            return ('فحص بالصبغة: لا تأكيد قبل رفع نتيجة وظائف '
                    'الكلى واعتمادها من مختص المركز')
        if accepted.valid_until and \
                accepted.valid_until < datetime.utcnow():
            return ('نتيجة وظائف الكلى منتهية الصلاحية وفق بروتوكول '
                    'المركز — يلزم نتيجة سارية واعتمادها')
    return None


def enrich_request(kind, data):
    """إلحاق قاموس/إجابات/تعليمات نهائية/كلى بعرض طلب مصرح له."""
    from src.models.lab_imaging import (
        ExamAnswer, ImagingExam, KidneyFunctionResult,
        LabTestCatalog, RequestInstruction, ensure_lab_imaging_tables)
    ensure_lab_imaging_tables()
    request_kind = 'lab' if kind == 'lab' else 'radiology'
    answers = ExamAnswer.query.filter_by(
        request_kind=request_kind, request_id=data['id']).order_by(
        ExamAnswer.id).all()
    data['exam_answers'] = [a.to_dict() for a in answers]
    instructions = RequestInstruction.query.filter_by(
        request_kind=request_kind, request_id=data['id']).order_by(
        RequestInstruction.id.desc()).all()
    data['final_instruction'] = (instructions[0].to_dict()
                                 if instructions else None)
    data['instruction_history'] = [i.to_dict() for i in instructions]
    kidney = KidneyFunctionResult.query.filter_by(
        request_kind=request_kind, request_id=data['id']).order_by(
        KidneyFunctionResult.id.desc()).all()
    data['kidney_results'] = [k.to_dict() for k in kidney]
    if kind == 'lab' and data.get('catalog_test_id'):
        row = db.session.get(LabTestCatalog, data['catalog_test_id'])
        data['catalog_test'] = row.to_dict() if row else None
    if kind == 'radiology' and data.get('exam_id'):
        row = db.session.get(ImagingExam, data['exam_id'])
        data['catalog_exam'] = row.to_dict() if row else None
    if kind == 'radiology' and data.get('exams'):
        catalog = []
        for entry in data['exams']:
            exam_id = entry.get('exam_id') if isinstance(entry, dict) \
                else None
            row = db.session.get(ImagingExam, exam_id) if exam_id \
                else None
            catalog.append(row.to_dict() if row else None)
        data['catalog_exams'] = catalog
    return data


# ── بذرة تحضير نسخة 4: خاص أو بذرة أو تعليمات جهة، بلا افتراضي ──
LAB_PREPARATION_SEED = {
    'cbc': 'لا يحتاج صيامًا عادة',
    'fasting_glucose': 'صيام 8 ساعات (ماء مسموح)',
    'lipid_profile': 'صيام 9–12 ساعة (ماء مسموح)',
    'cholesterol_total': 'صيام 9–12 ساعة (ماء مسموح)',
    'triglycerides': 'صيام 9–12 ساعة (ماء مسموح)',
    'liver_function_tests': 'لا يحتاج صيامًا عادة',
    'kidney_function_tests': 'لا يحتاج صيامًا عادة',
    'tsh': 'يفضل سحب العينة صباحًا',
    'free_t4': 'يفضل سحب العينة صباحًا',
    'free_t3': 'يفضل سحب العينة صباحًا',
    'total_t4': 'يفضل سحب العينة صباحًا',
    'total_t3': 'يفضل سحب العينة صباحًا',
    'urine_analysis': 'عينة بول منتصف التبول من أول بول صباحي',
    'hba1c': 'لا يحتاج صيامًا',
}


def lab_preparation_for(test):
    """تحضير تحليل: خاص بالقاموس، ثم البذرة، ثم تعليمات المعمل."""
    if test is None:
        return 'التحضير حسب تعليمات المعمل'
    if getattr(test, 'preparation', None):
        return test.preparation
    code = test.get('code') if isinstance(test, dict) \
        else getattr(test, 'code', None)
    return LAB_PREPARATION_SEED.get(
        code, 'التحضير حسب تعليمات المعمل')


def imaging_preparation_for(exam):
    """تحضير فحص أشعة من بذرة النوع/الصبغة/البطن."""
    if exam is None:
        return 'التحضير حسب تعليمات المركز'
    get = (lambda k: exam.get(k)) if isinstance(exam, dict) \
        else (lambda k: getattr(exam, k, None))
    if get('preparation'):
        return get('preparation')
    modality = get('modality') or get('scan_type')
    body = get('body_part_code') or get('body_part') or ''
    contrast = bool(get('uses_contrast'))
    if modality == 'xray':
        return 'إزالة المعادن والمجوهرات من منطقة الفحص'
    if modality == 'ct' and contrast:
        return 'صيام 4–6 ساعات، ومراجعة وظائف الكلى قبل الصبغة'
    if modality == 'ct':
        return 'صيام 4 ساعات'
    if modality == 'mri':
        return ('إزالة المعادن وإبلاغ المركز بأي منظم ضربات قلب '
                'أو جهاز مزروع')
    if modality == 'ultrasound' and body in (
            'abdomen', 'abdomen_pelvis', 'liver_gallbladder'):
        return 'صيام 6 ساعات'
    if contrast:
        return ('مراجعة وظائف الكلى قبل الصبغة، والتحضير حسب '
                'تعليمات المركز')
    return 'التحضير حسب تعليمات المركز'
