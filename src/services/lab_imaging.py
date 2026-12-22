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


def _q(exam, kind, text, answer_type='boolean', options=None,
       required=True, blocks=False, order=0, protocol=ACR_CONTRAST):
    from src.models.lab_imaging import ExamQuestion
    exists = ExamQuestion.query.filter_by(
        exam_kind=kind, exam_id=exam.id, question_ar=text,
        provider_user_id=None).first()
    if exists:
        return
    db.session.add(ExamQuestion(
        exam_kind=kind, exam_id=exam.id, question_ar=text,
        answer_type=answer_type, options=options, required=required,
        blocks_booking=blocks, sort_order=order,
        source=protocol[1], reviewed_at=datetime.utcnow(),
        protocol_ref=protocol[0], protocol_version='current'))


YES_NO_NA = ['نعم', 'لا', 'لا ينطبق']


def _seed_questions():
    from src.models.lab_imaging import ImagingExam
    for exam in ImagingExam.query.all():
        order = 0
        if exam.modality == 'mri':
            for text in (
                    'هل لديك منظم ضربات قلب أو جهاز مزروع في الجسم؟',
                    'هل لديك أجسام معدنية أو شظايا أو مشابك جراحية؟',
                    'هل تعاني من الخوف من الأماكن المغلقة؟'):
                order += 1
                _q(exam, 'imaging', text, 'choice', YES_NO_NA,
                   blocks=True, order=order, protocol=ACR_MR)
        if exam.uses_contrast:
            order += 1
            _q(exam, 'imaging',
               'هل سبق أن حدثت لك حساسية من صبغة أشعة؟',
               'choice', YES_NO_NA, blocks=True, order=order)
            order += 1
            _q(exam, 'imaging',
               'هل لديك مرض بالكلى أو قصور في وظائفها؟',
               'choice', YES_NO_NA, blocks=True, order=order)
            order += 1
            _q(exam, 'imaging',
               'هل تتناول الميتفورمين أو أدوية مهمة أخرى؟ اذكرها',
               'text', None, required=False, order=order)
        if exam.modality in ('ct', 'xray', 'fluoroscopy', 'nuclear') \
                or exam.uses_contrast:
            order += 1
            _q(exam, 'imaging', 'هل يوجد احتمال حمل؟',
               'choice', YES_NO_NA, blocks=True, order=order)
        if exam.modality in ('ct', 'mri'):
            order += 1
            _q(exam, 'imaging', 'ما وزنك الحالي بالكيلوجرام؟',
               'number', None, required=False, order=order,
               protocol=ACR_MR if exam.modality == 'mri'
               else ACR_CONTRAST)
    db.session.commit()


def questions_for(kind, exam_id, provider_user_id=None):
    from src.models.lab_imaging import ExamQuestion
    seed_catalog()
    query = ExamQuestion.query.filter_by(exam_kind=kind, exam_id=exam_id)
    if provider_user_id:
        query = query.filter(or_(
            ExamQuestion.provider_user_id.is_(None),
            ExamQuestion.provider_user_id == provider_user_id))
    else:
        query = query.filter(ExamQuestion.provider_user_id.is_(None))
    return query.order_by(ExamQuestion.sort_order,
                          ExamQuestion.id).all()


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
                 answers):
    """تحقق أسئلة مطلوبة وحفظ snapshot. يرجع (error, needs_review)."""
    from src.models.lab_imaging import ExamAnswer, ExamQuestion
    answers = answers or []
    by_question = {}
    for item in answers:
        if isinstance(item, dict) and item.get('question_id'):
            by_question[int(item['question_id'])] = item.get('answer')
    needs_review = False
    for exam_id in exam_ids:
        for question in questions_for(kind, exam_id):
            value = by_question.get(question.id)
            if question.required and (
                    value is None or str(value).strip() == ''):
                return (f'أجب عن سؤال ما قبل الفحص: '
                        f'{question.question_ar}'), False
    for qid, value in by_question.items():
        question = db.session.get(ExamQuestion, qid)
        if question is None or question.exam_kind != kind \
                or question.exam_id not in exam_ids:
            return 'سؤال غير مرتبط بالفحص المختار', False
        text_value = '' if value is None else str(value).strip()
        if not text_value:
            continue
        risk = text_value.lower() in RISK_ANSWERS
        db.session.add(ExamAnswer(
            request_kind=request_kind, request_id=request_id,
            patient_id=patient_id, question_id=question.id,
            answer=text_value,
            question_text_snapshot=question.question_ar,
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
    return data
