"""
مسارات API لإدارة التطعيمات للبالغين والأطفال
"""

from flask import Blueprint, request, jsonify
from datetime import datetime, date, timedelta
from src.routes.auth import token_required
from src.models.user import db
from src.models.medical_record import Vaccination
from src.models.patient import Patient
from src.models.family_health import FamilyGroup, FamilyMember, FamilyMemberHealthRecord
from src.models.notification import Notification

vaccination_bp = Blueprint('vaccination', __name__, url_prefix='/api/vaccinations')


# ── جدول اللقاحات الموصى بها للبالغين (حسب العمر) ─────────────────────────────
ADULT_SCHEDULE = [
    {
        'vaccine_name': 'توكسيد التيتانوس للحوامل (مصر)',
        'disease_prevented': 'التيتانوس للأم والمولود',
        'frequency': 'pregnancy',
        'recommended_ages': 'الحامل بعد الشهر الثالث، وقبل الولادة بأسبوعين على الأقل',
        'notes': ('حسب بروتوكول وزارة الصحة 2026 وحسب تاريخها التطعيمي: '
                  'جرعة تنشيطية واحدة إن أكملت تطعيمات الطفولة والمدارس، '
                  'أو 3 جرعات إن توقفت عند عمر عام ونصف، أو 5 جرعات إن '
                  'كان تاريخها غير معروف أو أقل من 3 جرعات'),
        'category': 'mandatory',
    },
    {
        'vaccine_name': 'لقاح الإنفلونزا الموسمي',
        'disease_prevented': 'الإنفلونزا',
        'frequency': 'yearly',
        'recommended_ages': 'جميع الأعمار (سنوياً)',
        'notes': 'يُوصى بأخذه كل عام في الخريف'
    },
    {
        'vaccine_name': 'لقاح Tdap (الكزاز + الدفتيريا + السعال الديكي)',
        'disease_prevented': 'الكزاز والدفتيريا والسعال الديكي',
        'frequency': 'every_10_years',
        'recommended_ages': 'البالغون (تعزيز كل 10 سنوات)',
        'notes': 'جرعة تعزيز واحدة ثم Td كل 10 سنوات'
    },
    {
        'vaccine_name': 'لقاح التهاب الكبد B',
        'disease_prevented': 'التهاب الكبد B',
        'frequency': 'series',
        'recommended_ages': 'البالغون غير الملقحين',
        'notes': '3 جرعات: 0 و 1 و 6 أشهر'
    },
    {
        'vaccine_name': 'لقاح التهاب الكبد A',
        'disease_prevented': 'التهاب الكبد A',
        'frequency': 'series',
        'recommended_ages': 'البالغون غير الملقحين',
        'notes': 'جرعتان بفارق 6-12 شهراً'
    },
    {
        'vaccine_name': 'لقاح الحصبة والنكاف والحصبة الألمانية (MMR)',
        'disease_prevented': 'الحصبة والنكاف والحصبة الألمانية',
        'frequency': 'once',
        'recommended_ages': 'البالغون المولودون بعد 1957 وغير الملقحين',
        'notes': 'جرعة واحدة أو جرعتان للفئات المعرضة للخطر'
    },
    {
        'vaccine_name': 'لقاح جدري الماء (Varicella)',
        'disease_prevented': 'جدري الماء',
        'frequency': 'series',
        'recommended_ages': 'البالغون غير الملقحين وغير المصابين سابقاً',
        'notes': 'جرعتان بفارق 4-8 أسابيع'
    },
    {
        'vaccine_name': 'لقاح الحمى التيفية',
        'disease_prevented': 'الحمى التيفية',
        'frequency': 'every_2_years',
        'recommended_ages': 'المسافرون إلى مناطق موبوءة',
        'notes': 'تعزيز كل عامين للمسافرين'
    },
    {
        'vaccine_name': 'لقاح الرئة / المكورات الرئوية (Pneumococcal)',
        'disease_prevented': 'الالتهاب الرئوي',
        'frequency': 'once',
        'recommended_ages': '50 سنة فأكثر أو من لديهم حالات طبية مزمنة',
        'notes': 'نوع اللقاح وعدد الجرعات حسب العمر والحالة وتوصية الطبيب'
    },
    {
        'vaccine_name': 'لقاح الهربس النطاقي (Shingrix)',
        'disease_prevented': 'الهربس النطاقي',
        'frequency': 'series',
        'recommended_ages': '50 سنة فأكثر',
        'notes': 'جرعتان بفارق 2-6 أشهر'
    },
    {
        'vaccine_name': 'لقاح كوفيد-19',
        'disease_prevented': 'كوفيد-19',
        'frequency': 'yearly',
        'recommended_ages': 'جميع الأعمار',
        'notes': 'الجرعة الأولية + جرعات تعزيز دورية حسب التوصيات الحديثة'
    },
    {
        'vaccine_name': 'السحائي الرباعي ACWY — حج وعمرة',
        'disease_prevented': 'الالتهاب السحائي',
        'frequency': 'travel',
        'recommended_ages': 'قبل السفر للحج أو العمرة بـ10 أيام على الأقل',
        'notes': 'إجباري للسفر للحج والعمرة — جرعة واحدة والشهادة صالحة 5 سنوات',
        'category': 'mandatory',
    },
    {
        'vaccine_name': 'الحمى الصفراء — سفر لدول موبوءة',
        'disease_prevented': 'الحمى الصفراء',
        'frequency': 'travel',
        'recommended_ages': 'قبل السفر بـ10 أيام على الأقل حسب وجهة السفر',
        'notes': 'إجباري حسب وجهة السفر — جرعة واحدة بحماية مدى الحياة',
        'category': 'mandatory',
    },
]

# ── جدول الأطفال الأساسي في مصر (وزارة الصحة والسكان) ───────────────────────
# من الولادة حتى 18 شهرًا كما نشرت الوزارة؛ فيتامين A مكمل غذائي
# مقرر في الزيارة وليس لقاحًا، فيُذكر في الملاحظة لا كتطعيم مستقل.
CHILD_SCHEDULE = [
    {'age_months': 0, 'vaccine_name': 'التهاب الكبد B — جرعة الولادة', 'disease_prevented': 'التهاب الكبد B', 'recommended_ages': 'خلال أول 24 ساعة من الولادة', 'notes': 'حقن بالفخذ', 'category': 'mandatory'},
    {'age_months': 0, 'vaccine_name': 'الدرن BCG', 'disease_prevented': 'الدرن', 'recommended_ages': 'عند الولادة', 'notes': 'حقن داخل الجلد أعلى الذراع الأيسر', 'category': 'mandatory'},
    {'age_months': 0, 'vaccine_name': 'شلل الأطفال الفموي — الجرعة الصفرية', 'disease_prevented': 'شلل الأطفال', 'recommended_ages': 'عند الولادة', 'notes': 'نقطتان بالفم', 'category': 'mandatory'},
    {'age_months': 2, 'vaccine_name': 'الخماسي — الجرعة الأولى', 'disease_prevented': 'الدفتيريا والتيتانوس والسعال الديكي والتهاب الكبد B والإنفلونزا البكتيرية Hib', 'recommended_ages': 'عمر شهرين', 'notes': 'حقن بالفخذ', 'category': 'mandatory'},
    {'age_months': 2, 'vaccine_name': 'شلل الأطفال الفموي — الجرعة الأولى', 'disease_prevented': 'شلل الأطفال', 'recommended_ages': 'عمر شهرين', 'notes': 'نقطتان بالفم', 'category': 'mandatory'},
    {'age_months': 2, 'vaccine_name': 'شلل الأطفال بالحقن IPV — الجرعة الأولى', 'disease_prevented': 'شلل الأطفال', 'recommended_ages': 'عمر شهرين', 'notes': 'حقن بالفخذ', 'category': 'mandatory'},
    {'age_months': 4, 'vaccine_name': 'الخماسي — الجرعة الثانية', 'disease_prevented': 'الدفتيريا والتيتانوس والسعال الديكي والتهاب الكبد B والإنفلونزا البكتيرية Hib', 'recommended_ages': 'عمر 4 أشهر', 'notes': 'حقن بالفخذ', 'category': 'mandatory'},
    {'age_months': 4, 'vaccine_name': 'شلل الأطفال الفموي — الجرعة الثانية', 'disease_prevented': 'شلل الأطفال', 'recommended_ages': 'عمر 4 أشهر', 'notes': 'نقطتان بالفم', 'category': 'mandatory'},
    {'age_months': 4, 'vaccine_name': 'شلل الأطفال بالحقن IPV — الجرعة الثانية', 'disease_prevented': 'شلل الأطفال', 'recommended_ages': 'عمر 4 أشهر', 'notes': 'حقن بالفخذ', 'category': 'mandatory'},
    {'age_months': 6, 'vaccine_name': 'الخماسي — الجرعة الثالثة', 'disease_prevented': 'الدفتيريا والتيتانوس والسعال الديكي والتهاب الكبد B والإنفلونزا البكتيرية Hib', 'recommended_ages': 'عمر 6 أشهر', 'notes': 'حقن بالفخذ، ومع الزيارة فيتامين A حسب جدول الوزارة', 'category': 'mandatory'},
    {'age_months': 6, 'vaccine_name': 'شلل الأطفال الفموي — الجرعة الثالثة', 'disease_prevented': 'شلل الأطفال', 'recommended_ages': 'عمر 6 أشهر', 'notes': 'نقطتان بالفم', 'category': 'mandatory'},
    {'age_months': 6, 'vaccine_name': 'شلل الأطفال بالحقن IPV — الجرعة الثالثة', 'disease_prevented': 'شلل الأطفال', 'recommended_ages': 'عمر 6 أشهر', 'notes': 'حقن بالفخذ', 'category': 'mandatory'},
    {'age_months': 9, 'vaccine_name': 'شلل الأطفال الفموي — الجرعة الرابعة', 'disease_prevented': 'شلل الأطفال', 'recommended_ages': 'عمر 9 أشهر', 'notes': 'نقطتان بالفم', 'category': 'mandatory'},
    {'age_months': 12, 'vaccine_name': 'شلل الأطفال الفموي — الجرعة الخامسة', 'disease_prevented': 'شلل الأطفال', 'recommended_ages': 'عمر 12 شهرًا', 'notes': 'نقطتان بالفم، ومع الزيارة فيتامين A حسب جدول الوزارة', 'category': 'mandatory'},
    {'age_months': 12, 'vaccine_name': 'الثلاثي الفيروسي MMR — الجرعة الأولى', 'disease_prevented': 'الحصبة والنكاف والحصبة الألمانية', 'recommended_ages': 'عمر 12 شهرًا', 'notes': 'حقن تحت الجلد بالذراع', 'category': 'mandatory'},
    {'age_months': 18, 'vaccine_name': 'شلل الأطفال الفموي — جرعة منشطة', 'disease_prevented': 'شلل الأطفال', 'recommended_ages': 'عمر 18 شهرًا', 'notes': 'نقطتان بالفم، ومع الزيارة فيتامين A حسب جدول الوزارة', 'category': 'mandatory'},
    {'age_months': 18, 'vaccine_name': 'الثلاثي البكتيري DTP — جرعة منشطة', 'disease_prevented': 'الدفتيريا والتيتانوس والسعال الديكي', 'recommended_ages': 'عمر 18 شهرًا', 'notes': 'حقن بالفخذ', 'category': 'mandatory'},
    {'age_months': 18, 'vaccine_name': 'الثلاثي الفيروسي MMR — الجرعة الثانية', 'disease_prevented': 'الحصبة والنكاف والحصبة الألمانية', 'recommended_ages': 'عمر 18 شهرًا', 'notes': 'حقن تحت الجلد بالذراع', 'category': 'mandatory'},
    # إضافية اختيارية شائعة — ليست ضمن الأساسي الإجباري المصري أعلاه،
    # وتوقيتها/حاجتها يحددهما طبيب الأطفال حسب الحالة والمنتج المتاح.
    {'age_months': 2, 'vaccine_name': 'الروتا — جرعات حسب نوع اللقاح', 'disease_prevented': 'الفيروس العجلي', 'recommended_ages': 'تبدأ عادة من عمر شهرين', 'notes': 'اختياري — اسأل طبيب الأطفال عن النوع والمواعيد', 'category': 'additional'},
    {'age_months': 2, 'vaccine_name': 'المكورات الرئوية PCV — جرعات حسب العمر', 'disease_prevented': 'أمراض المكورات الرئوية', 'recommended_ages': 'تبدأ عادة من عمر شهرين', 'notes': 'اختياري — اسأل طبيب الأطفال عن النوع والمواعيد', 'category': 'additional'},
    {'age_months': 12, 'vaccine_name': 'الجديري المائي Varicella', 'disease_prevented': 'الجديري المائي', 'recommended_ages': 'من عمر 12 شهرًا عادة', 'notes': 'اختياري — جرعاته حسب توصية طبيب الأطفال', 'category': 'additional'},
    {'age_months': 12, 'vaccine_name': 'التهاب الكبد A', 'disease_prevented': 'التهاب الكبد A', 'recommended_ages': 'من عمر 12 شهرًا عادة', 'notes': 'اختياري — جرعتان عادة بفاصل يحدده الطبيب', 'category': 'additional'},
    {'age_months': 6, 'vaccine_name': 'الإنفلونزا الموسمية للأطفال', 'disease_prevented': 'الإنفلونزا', 'recommended_ages': 'من عمر 6 أشهر، كل موسم', 'notes': 'اختياري — جرعات أول موسم حسب العمر وتوصية الطبيب', 'category': 'additional'},
    {'age_months': 108, 'vaccine_name': 'فيروس الورم الحليمي HPV', 'disease_prevented': 'سرطان عنق الرحم وأمراض HPV', 'recommended_ages': 'من عمر 9 سنوات عادة', 'notes': 'اختياري — الجرعات حسب العمر وتوصية الطبيب', 'category': 'additional'},
    # تطعيمات المدارس في مصر (برنامج وزارة الصحة 2026/2027): سحائي
    # ثنائي AC لأولى ابتدائي وأولى إعدادي، وثنائي كبار Td لثانية ورابعة ابتدائي.
    {'age_months': 2, 'vaccine_name': 'الحمى الشوكية نمط B (MenB)', 'disease_prevented': 'الالتهاب السحائي نمط B', 'recommended_ages': 'عمر شهرين و4 أشهر ومنشطة 12-15 شهرًا', 'notes': 'اختياري موصى به (جدول فاكسيرا) — باستشارة طبيب الأطفال', 'category': 'additional'},
    {'age_months': 9, 'vaccine_name': 'الحمى الشوكية الرباعي ACWY للأطفال', 'disease_prevented': 'الالتهاب السحائي', 'recommended_ages': 'عمر 9 و12 شهرًا', 'notes': 'اختياري موصى به (جدول فاكسيرا) — باستشارة طبيب الأطفال', 'category': 'additional'},
    {'age_months': 18, 'vaccine_name': 'الإنفلونزا البكتيرية Hib — منشطة إضافية', 'disease_prevented': 'الإنفلونزا البكتيرية Hib', 'recommended_ages': 'عمر 18-24 شهرًا', 'notes': 'اختياري موصى به (جدول فاكسيرا) — باستشارة طبيب الأطفال', 'category': 'additional'},
    {'age_months': 72, 'vaccine_name': 'السحائي الثنائي AC — الصف الأول الابتدائي', 'disease_prevented': 'الالتهاب السحائي', 'recommended_ages': 'الصف الأول الابتدائي', 'notes': 'تطعيم مدارس مجاني بفرق طبية داخل المدرسة', 'category': 'mandatory'},
    {'age_months': 84, 'vaccine_name': 'الثنائي كبار Td — الصف الثاني الابتدائي', 'disease_prevented': 'الدفتيريا والتيتانوس', 'recommended_ages': 'الصف الثاني الابتدائي', 'notes': 'تطعيم مدارس مجاني بفرق طبية داخل المدرسة', 'category': 'mandatory'},
    {'age_months': 108, 'vaccine_name': 'الثنائي كبار Td — الصف الرابع الابتدائي', 'disease_prevented': 'الدفتيريا والتيتانوس', 'recommended_ages': 'الصف الرابع الابتدائي', 'notes': 'تطعيم مدارس مجاني بفرق طبية داخل المدرسة', 'category': 'mandatory'},
    {'age_months': 144, 'vaccine_name': 'السحائي الثنائي AC — الصف الأول الإعدادي', 'disease_prevented': 'الالتهاب السحائي', 'recommended_ages': 'الصف الأول الإعدادي', 'notes': 'تطعيم مدارس مجاني بفرق طبية داخل المدرسة', 'category': 'mandatory'},
]

SCHEDULE_SOURCES = {
    'child': {
        'name': 'وزارة الصحة والسكان المصرية — الأساسي 0-18 شهرًا وتطعيمات المدارس وتيتانوس الحوامل، والاختياري بتوصية الطبيب',
        'url': 'https://www.facebook.com/egypt.mohp/posts/pfbid0kL1ggpxnUynE1XKzado8QG6j91bBynKysJDkZr7ViPN2GaGDEWC53XkGo8Hx72oel',
    },
    'adult': {
        'name': 'وزارة الصحة المصرية (تيتانوس الحوامل) + CDC للبالغين — لا إجباري عام للبالغين في مصر عدا فئات محددة كالحوامل ومتطلبات سفر/عمل',
        'url': 'https://www.cdc.gov/vaccines/hcp/imz-schedules/adult-age-compliant.html',
    },
}


def _get_patient_or_404(current_user):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    if not patient:
        return None, jsonify({'success': False, 'error': 'ملف المريض غير موجود'}), 404
    return patient, None, None


# ── تطعيمات البالغ (المريض نفسه) ────────────────────────────────────────────────

@vaccination_bp.route('', methods=['GET'])
@vaccination_bp.route('/', methods=['GET'])
@token_required
def list_vaccinations(current_user):
    """قائمة تطعيمات المريض"""
    patient, err, code = _get_patient_or_404(current_user)
    if err:
        return err, code

    vaccinations = Vaccination.query.filter_by(patient_id=patient.id).order_by(
        Vaccination.date_given.desc().nullslast()
    ).all()
    return jsonify({'success': True, 'vaccinations': [v.to_dict() for v in vaccinations]})


@vaccination_bp.route('', methods=['POST'])
@vaccination_bp.route('/', methods=['POST'])
@token_required
def add_vaccination(current_user):
    """إضافة تطعيم للمريض"""
    patient, err, code = _get_patient_or_404(current_user)
    if err:
        return err, code

    data = request.get_json()
    if not data or not data.get('vaccine_name'):
        return jsonify({'success': False, 'error': 'اسم اللقاح مطلوب'}), 400

    vac = Vaccination(
        patient_id=patient.id,
        vaccine_name=data['vaccine_name'],
        disease_prevented=data.get('disease_prevented'),
        dose_number=_to_int(data.get('dose_number'), 1),
        total_doses=_to_int(data.get('total_doses')),
        date_given=_parse_date(data.get('date_given')),
        next_due_date=_parse_date(data.get('next_due_date')),
        provider=data.get('provider'),
        batch_number=data.get('batch_number'),
        administration_site=data.get('administration_site'),
        reaction=data.get('reaction'),
        notes=data.get('notes'),
    )
    db.session.add(vac)
    db.session.commit()

    # إشعار بالموعد التالي
    if vac.next_due_date:
        db.session.add(Notification(
            user_id=current_user.id,
            title='تطعيم جديد مسجّل',
            message=f'تم تسجيل لقاح {vac.vaccine_name}. الموعد التالي: {vac.next_due_date.strftime("%Y-%m-%d")}',
            type='vaccination',
        ))
        db.session.commit()

    return jsonify({'success': True, 'vaccination': vac.to_dict()}), 201


def _bulk_vaccine_items(data):
    """(items, given_date, error) لتسجيل محدد من الجدول بتاريخ واحد."""
    items = (data or {}).get('items')
    if not isinstance(items, list) or not items:
        return None, None, 'حدد تطعيمًا واحدًا على الأقل'
    if len(items) > 50 or any(not isinstance(i, dict) for i in items):
        return None, None, 'الحد الأقصى 50 تطعيمًا في المرة الواحدة'
    given_date = _parse_date((data or {}).get('date_given')
                             or (data or {}).get('date'))
    if given_date is None:
        return None, None, 'اكتب تاريخ التطعيم'
    for item in items:
        if not str(item.get('vaccine_name') or '').strip():
            return None, None, 'اسم اللقاح مطلوب لكل عنصر'
    return items, given_date, None


@vaccination_bp.route('/bulk', methods=['POST'])
@token_required
def add_vaccinations_bulk(current_user):
    """تطعيمات محددة من الجدول بتاريخ واحد للكل بعد موافقة المريض.

    المسجل قبلًا بنفس الاسم يُتخطى ويُبلَّغ عنه بدل تكراره.
    """
    patient, err, code = _get_patient_or_404(current_user)
    if err:
        return err, code
    items, given_date, error = _bulk_vaccine_items(
        request.get_json(silent=True) or {})
    if error:
        return jsonify({'success': False, 'error': error}), 400
    existing = {(v.vaccine_name or '').strip().lower() for v in
                Vaccination.query.filter_by(patient_id=patient.id).all()}
    created, skipped, seen = [], [], set()
    for item in items:
        name = str(item['vaccine_name']).strip()
        if name.lower() in existing or name.lower() in seen:
            skipped.append(name)
            continue
        seen.add(name.lower())
        vac = Vaccination(
            patient_id=patient.id, vaccine_name=name,
            disease_prevented=item.get('disease_prevented'),
            dose_number=_to_int(item.get('dose_number'), 1),
            total_doses=_to_int(item.get('total_doses')),
            date_given=given_date,
            next_due_date=_parse_date(item.get('next_due_date')),
            provider=item.get('provider'),
            batch_number=item.get('batch_number'),
            administration_site=item.get('administration_site'),
            reaction=item.get('reaction'), notes=item.get('notes'))
        db.session.add(vac)
        created.append(vac)
    db.session.commit()
    return jsonify({'success': True, 'count': len(created),
                    'skipped': skipped,
                    'vaccinations': [v.to_dict() for v in created]}), 201


@vaccination_bp.route('/<int:vac_id>', methods=['PUT'])
@token_required
def update_vaccination(current_user, vac_id):
    """تحديث تطعيم"""
    patient, err, code = _get_patient_or_404(current_user)
    if err:
        return err, code

    vac = Vaccination.query.filter_by(id=vac_id, patient_id=patient.id).first()
    if not vac:
        return jsonify({'success': False, 'error': 'التطعيم غير موجود'}), 404

    data = request.get_json()
    for field in ['vaccine_name', 'disease_prevented',
                  'provider', 'batch_number', 'administration_site', 'reaction', 'notes']:
        if field in data:
            setattr(vac, field, data[field])
    if 'dose_number' in data:
        vac.dose_number = _to_int(data['dose_number'], 1)
    if 'total_doses' in data:
        vac.total_doses = _to_int(data['total_doses'])
    if 'date_given' in data:
        vac.date_given = _parse_date(data['date_given'])
    if 'next_due_date' in data:
        vac.next_due_date = _parse_date(data['next_due_date'])

    db.session.commit()
    return jsonify({'success': True, 'vaccination': vac.to_dict()})


@vaccination_bp.route('/<int:vac_id>', methods=['DELETE'])
@token_required
def delete_vaccination(current_user, vac_id):
    patient, err, code = _get_patient_or_404(current_user)
    if err:
        return err, code

    vac = Vaccination.query.filter_by(id=vac_id, patient_id=patient.id).first()
    if not vac:
        return jsonify({'success': False, 'error': 'التطعيم غير موجود'}), 404

    db.session.delete(vac)
    db.session.commit()
    return jsonify({'success': True, 'message': 'تم حذف التطعيم'})


@vaccination_bp.route('/schedule', methods=['GET'])
@token_required
def get_recommended_schedule(current_user):
    """الجدول الموصى به للأطفال والبالغين مع مصدره.

    الجدول نفسه لا يتوقف على وجود سجل مريض؛ لو وُجد السجل نعلّم
    ما سجّله المريض كمأخوذ، ولو لم يوجد يظهر الجدول كاملًا بدل
    صفحة فارغة.
    """
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    age_years = None
    taken_names = set()
    if patient:
        if patient.date_of_birth:
            today = date.today()
            age_years = today.year - patient.date_of_birth.year - (
                (today.month, today.day)
                < (patient.date_of_birth.month, patient.date_of_birth.day))
        taken_names = {v.vaccine_name for v in
                       Vaccination.query.filter_by(patient_id=patient.id).all()}

    def with_status(items, audience):
        out = []
        for vac in items:
            status = 'taken' if vac['vaccine_name'] in taken_names else 'recommended'
            out.append({**vac, 'audience': audience,
                        'category': vac.get('category', 'additional'),
                        'status': status})
        return out

    adult_schedule = with_status(ADULT_SCHEDULE, 'adult')
    child_schedule = with_status(CHILD_SCHEDULE, 'child')
    return jsonify({
        'success': True,
        'patient_age': age_years,
        'schedule': adult_schedule + child_schedule,
        'adult_schedule': adult_schedule,
        'child_schedule': child_schedule,
        'sources': SCHEDULE_SOURCES,
    })


@vaccination_bp.route('/upcoming', methods=['GET'])
@token_required
def upcoming_vaccinations(current_user):
    """التطعيمات القادمة والمتأخرة"""
    patient, err, code = _get_patient_or_404(current_user)
    if err:
        return err, code

    today = date.today()
    in_30 = today + timedelta(days=30)

    all_vacs = Vaccination.query.filter_by(patient_id=patient.id).all()

    upcoming = []
    overdue = []

    for v in all_vacs:
        if v.next_due_date:
            d = v.to_dict()
            if v.next_due_date < today:
                overdue.append(d)
            elif v.next_due_date <= in_30:
                upcoming.append(d)

    return jsonify({
        'success': True,
        'overdue': sorted(overdue, key=lambda x: x['next_due_date']),
        'upcoming': sorted(upcoming, key=lambda x: x['next_due_date']),
    })


# ── تطعيمات أفراد الأسرة (الأطفال) ─────────────────────────────────────────────

@vaccination_bp.route('/family-members', methods=['GET'])
@token_required
def list_family_members(current_user):
    """كل أفراد الأسرة الحاليين من كل عائلات صاحب الحساب."""
    groups = FamilyGroup.query.filter_by(owner_user_id=current_user.id).all()
    group_names = {group.id: group.name for group in groups}
    if not group_names:
        return jsonify({'success': True, 'members': []})
    members = (FamilyMember.query
               .filter(FamilyMember.group_id.in_(group_names),
                       FamilyMember.is_active.is_(True))
               .order_by(FamilyMember.first_name, FamilyMember.last_name)
               .all())
    out = []
    for member in members:
        item = member.to_dict()
        item['group_name'] = group_names.get(member.group_id)
        out.append(item)
    return jsonify({'success': True, 'members': out})


@vaccination_bp.route('/family-member/<int:member_id>', methods=['GET'])
@token_required
def list_member_vaccinations(current_user, member_id):
    """جلب تطعيمات فرد من الأسرة"""
    member = _check_member_access(current_user, member_id)
    if isinstance(member, tuple):
        return member

    records = FamilyMemberHealthRecord.query.filter_by(
        member_id=member_id, record_type='vaccination'
    ).order_by(FamilyMemberHealthRecord.date.desc()).all()

    # حدد الجدول المقترح للطفل
    schedule = _get_child_schedule(member)

    return jsonify({
        'success': True,
        'member': member.to_dict(),
        'vaccinations': [r.to_dict() for r in records],
        'schedule': schedule,
    })


@vaccination_bp.route('/family-member/<int:member_id>', methods=['POST'])
@token_required
def add_member_vaccination(current_user, member_id):
    """إضافة تطعيم لفرد من الأسرة"""
    member = _check_member_access(current_user, member_id)
    if isinstance(member, tuple):
        return member

    data = request.get_json()
    if not data or not data.get('vaccine_name') or not data.get('date'):
        return jsonify({'success': False, 'error': 'اسم اللقاح والتاريخ مطلوبان'}), 400

    rec = FamilyMemberHealthRecord(
        member_id=member_id,
        record_type='vaccination',
        title=data['vaccine_name'],
        description=data.get('disease_prevented', ''),
        date=_parse_date(data['date']),
        next_due_date=_parse_date(data.get('next_due_date')),
        result=data.get('reaction'),
        doctor_name=data.get('provider'),
        hospital_name=data.get('hospital_name'),
    )
    db.session.add(rec)
    db.session.commit()

    if rec.next_due_date:
        db.session.add(Notification(
            user_id=current_user.id,
            title=f'تطعيم {member.first_name} القادم',
            message=f'موعد لقاح {data["vaccine_name"]} لـ{member.first_name}: {rec.next_due_date.strftime("%Y-%m-%d")}',
            type='vaccination',
        ))
        db.session.commit()

    return jsonify({'success': True, 'record': rec.to_dict()}), 201


@vaccination_bp.route('/family-member/<int:member_id>/bulk',
                      methods=['POST'])
@token_required
def add_member_vaccinations_bulk(current_user, member_id):
    """تطعيمات محددة لفرد الأسرة من جدوله بتاريخ واحد للكل."""
    member = _check_member_access(current_user, member_id)
    if isinstance(member, tuple):
        return member
    items, given_date, error = _bulk_vaccine_items(
        request.get_json(silent=True) or {})
    if error:
        return jsonify({'success': False, 'error': error}), 400
    existing = {(r.title or '').strip().lower() for r in
                FamilyMemberHealthRecord.query.filter_by(
                    member_id=member_id, record_type='vaccination').all()}
    created, skipped, seen = [], [], set()
    for item in items:
        name = str(item['vaccine_name']).strip()
        if name.lower() in existing or name.lower() in seen:
            skipped.append(name)
            continue
        seen.add(name.lower())
        rec = FamilyMemberHealthRecord(
            member_id=member_id, record_type='vaccination', title=name,
            description=item.get('disease_prevented', ''),
            date=given_date,
            next_due_date=_parse_date(item.get('next_due_date')),
            result=item.get('reaction'),
            doctor_name=item.get('provider'),
            hospital_name=item.get('hospital_name'))
        db.session.add(rec)
        created.append(rec)
    db.session.commit()
    return jsonify({'success': True, 'count': len(created),
                    'skipped': skipped,
                    'records': [r.to_dict() for r in created]}), 201


@vaccination_bp.route('/child-schedule/<int:member_id>', methods=['GET'])
@token_required
def get_child_schedule(current_user, member_id):
    """جدول تطعيمات الطفل المقترح"""
    member = _check_member_access(current_user, member_id)
    if isinstance(member, tuple):
        return member

    schedule = _get_child_schedule(member)
    return jsonify({'success': True, 'member': member.to_dict(), 'schedule': schedule})


# ── Helpers ──────────────────────────────────────────────────────────────────────

def _to_int(val, default=None):
    # النموذج يرسل إجمالي الجرعات فارغًا ('') إن لم يُكتب، وPostgreSQL
    # يرفض النص الفارغ في عمود رقمي فيفشل الحفظ كله بخطأ 500 صامت.
    if val in (None, ''):
        return default
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _parse_date(val):
    if not val:
        return None
    try:
        return date.fromisoformat(str(val)[:10])
    except (ValueError, TypeError):
        return None


def _check_member_access(current_user, member_id):
    member = FamilyMember.query.filter_by(id=member_id, is_active=True).first()
    if not member:
        return jsonify({'success': False, 'error': 'الفرد غير موجود'}), 404
    group = FamilyGroup.query.filter_by(id=member.group_id, owner_user_id=current_user.id).first()
    if not group:
        return jsonify({'success': False, 'error': 'غير مصرح'}), 403
    return member


def _get_child_schedule(member):
    """احسب جدول التطعيمات للطفل مع الحالة"""
    today = date.today()
    age_months = None
    if member.date_of_birth:
        delta = today - member.date_of_birth
        age_months = (today.year - member.date_of_birth.year) * 12 + today.month - member.date_of_birth.month - (today.day < member.date_of_birth.day)

    # التطعيمات المأخوذة فعلاً (من سجلات الأسرة)
    taken_records = FamilyMemberHealthRecord.query.filter_by(
        member_id=member.id, record_type='vaccination'
    ).all()
    taken_names = {r.title for r in taken_records}

    schedule = []
    for item in CHILD_SCHEDULE:
        if True:
            status = 'taken' if item['vaccine_name'] in taken_names else (
                'overdue' if age_months and item['age_months'] < age_months - 1 else 'upcoming'
            )
            due_date = None
            if member.date_of_birth:
                due_date = (member.date_of_birth + timedelta(days=item['age_months'] * 30)).isoformat()
            schedule.append({
                **item,
                'status': status,
                'due_date': due_date,
            })

    return schedule
