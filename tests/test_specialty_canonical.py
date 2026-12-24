"""تخصصات كبسولات موحدة: لا تكرار صيغ ولا فقد أطباء بالفلترة."""
from src.services.specialty_canonical import (
    canonical_specialties, canonical_specialty, specialty_groups)

LIVE_RAW = [
    'أطفال وحديثي ولادة', 'أمراض الباطنة',
    'أمراض القلب والأوعية الدموية', 'أمراض القلب والقسطرة التداخلية',
    'أمراض النساء والتوليد', 'أنف وأذن وحنجرة',
    'الأمراض الجلدية والتناسلية والذكورة',
    'الأمراض الجلدية والتناسلية وعلاج العقم',
    'الأنف والأذن والحنجرة',
    'النساء والتوليد وعلاج العقم والمناظير والحقن المجهري',
    'باطنة عامة وكبد وجهاز هضمي',
    'جراحة العظام والكسور والعمود الفقري وإصابات الملاعب',
    'جراحة العظام والكسور والمفاصل الصناعية',
    'جراحة المخ والأعصاب والعمود الفقري', 'جراحة عامة',
    'جراحة عظام ومفاصل', 'جلدية وتجميل وليزر',
    'جهاز هضمي وكبد ومناظير', 'سكر وغدد صماء وتغذية علاجية',
    'طب أسنان (تركيبات ثابتة)', 'طب الأطفال وحديثي الولادة',
    'طب الأطفال وحديثي الولادة وأمراض كلى الأطفال',
    'طب نفسي وعلاج إدمان', 'طب وجراحة العيون',
    'طب وجراحة العيون والقرنية', 'طب وجراحة الفم والأسنان',
    'قلب وأوعية دموية', 'مخ وأعصاب', 'نساء وتوليد وعقم',
]


def test_live_variants_collapse_without_duplicates():
    labels = canonical_specialties(LIVE_RAW)
    assert labels == [
        'قلب', 'باطنة', 'عظام', 'أطفال', 'عيون', 'جلدية',
        'نساء وتوليد', 'أنف وأذن وحنجرة', 'أسنان', 'مخ وأعصاب',
        'سكر وغدد', 'جهاز هضمي', 'نفسية', 'جراحة عامة',
    ]
    assert len(labels) == len(set(labels))


def test_every_raw_variant_kept_in_exactly_one_group():
    groups = specialty_groups(LIVE_RAW)
    grouped = [raw for variants in groups.values() for raw in variants]
    assert sorted(grouped) == sorted(set(LIVE_RAW))
    assert groups['قلب'] == [
        'أمراض القلب والأوعية الدموية',
        'أمراض القلب والقسطرة التداخلية', 'قلب وأوعية دموية']
    # المركب يذهب لمجموعة واحدة فقط لا اثنتين
    assert canonical_specialty('باطنة عامة وكبد وجهاز هضمي') == 'باطنة'
    assert canonical_specialty('سكر وغدد صماء وتغذية علاجية') == 'سكر وغدد'


def test_old_long_and_short_names_map_to_same_label():
    assert canonical_specialty('طب الأطفال') == 'أطفال'
    assert canonical_specialty('أطفال') == 'أطفال'
    assert canonical_specialty('طب نفسي') == 'نفسية'
    assert canonical_specialty('صدرية') == 'صدرية'
    assert canonical_specialty('') == ''


def test_filters_endpoint_and_doctor_filter_include_all_variants(client):
    from src.models.doctor import Doctor
    import uuid
    from src.models.user import User, db
    specs = ['أمراض القلب والأوعية الدموية',
             'أمراض القلب والقسطرة التداخلية', 'قلب وأوعية دموية',
             'أمراض الباطنة']
    for i, spec in enumerate(specs):
        user = User(username=f'spec{uuid.uuid4().hex[:10]}',
                    email=f'spec{uuid.uuid4().hex}@test.com', password_hash='x',
                    user_type='doctor')
        db.session.add(user)
        db.session.flush()
        db.session.add(Doctor(
            user_id=user.id, first_name='طبيب', last_name=str(i),
            phone='01000000000', email=user.email,
            license_number=f'SPEC-{uuid.uuid4().hex[:8]}',
            specialization=spec, is_active=True, is_verified=True,
            ))
    db.session.commit()

    filters = client.get('/api/doctors/filters').get_json()
    assert filters['specialties'].count('قلب') == 1
    assert set(specs[:3]) <= set(filters['specialty_groups']['قلب'])

    for query in ('قلب', 'أمراض القلب والقسطرة التداخلية'):
        data = client.get(
            '/api/doctors', query_string={'specialization': query}).get_json()
        assert data['total'] >= 3
        returned = {d['specialization'] for d in data['doctors']}
        assert set(specs[:3]) <= returned
        assert all(canonical_specialty(v) == 'قلب' for v in returned)
