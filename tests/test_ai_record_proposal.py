"""حفظ محادثة الذكاء في الملف الطبي + تعديل البيانات الشخصية + ضغط الصور.

العطل الأصلي: المساعد كان يدّعي الحفظ دون كتابة فعلية. هذه الاختبارات
تثبت: اقتراح منظم بلا كتابة، كتابة فعلية بعد التأكيد عبر نقاط الملف،
رفض صادق للزائر، تحقق من التليفون، صورة شخصية مضغوطة، وضغط صور طبية
مع الحفاظ على حد الوضوح.
"""
import io
import random
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.routes.ai import _detect_record_proposal
from src.services.image_compress import compress_image_bytes


def _register_patient(client):
    suffix = random.randint(100000, 999999)
    reg = client.post('/api/auth/register', json={
        'username': f'prop{suffix}', 'email': f'prop{suffix}@test.com',
        'password': 'TestPass123!', 'user_type': 'patient',
        'first_name': 'أحمد', 'last_name': 'الاختبار',
        'date_of_birth': '1990-01-01', 'gender': 'male',
        'national_id': '2' + ''.join(str(random.randint(0, 9)) for _ in range(13)),
        'phone': '01012345678',
    })
    assert reg.status_code in (200, 201), reg.get_json()
    token = reg.get_json().get('token') or reg.get_json().get('access_token')
    assert token
    return {'Authorization': f'Bearer {token}'}


# ── كشف النية ──────────────────────────────────────────────
def test_detect_age_and_penicillin_allergy():
    p = _detect_record_proposal('عدل سني الى 40 سنة واضف حساسية البنسلين')
    kinds = [i['kind'] for i in p['items']]
    assert 'allergy' in kinds and 'profile' in kinds
    allergy = next(i for i in p['items'] if i['kind'] == 'allergy')
    assert allergy['allergen'] == 'البنسلين'
    profile = next(i for i in p['items'] if i['kind'] == 'profile')
    assert profile['fields']['_age'] == 40
    assert profile['fields']['date_of_birth']


def test_detect_name_phone_and_disease():
    p = _detect_record_proposal('غير اسمي الى محمد علي حسن وعدل رقم تليفوني الى 01063299450 واضف مرض السكري')
    profile = next(i for i in p['items'] if i['kind'] == 'profile')
    assert profile['fields']['first_name'] == 'محمد'
    assert profile['fields']['phone'] == '01063299450'
    assert any(i['kind'] == 'disease' for i in p['items'])


def test_medication_needs_dosage_and_frequency():
    p = _detect_record_proposal('اضف دواء بانادول')
    assert not any(i['kind'] == 'medication' for i in p['items'])
    assert p['incomplete']
    p2 = _detect_record_proposal('اضف دواء بانادول 500 ملجم مرتين يومياً')
    med = next(i for i in p2['items'] if i['kind'] == 'medication')
    assert med['name'] == 'بانادول' and '500' in med['dosage']


def test_plain_question_is_not_a_proposal():
    assert _detect_record_proposal('ما هي أعراض حساسية البنسلين؟') is None
    assert _detect_record_proposal('عندي صداع، اعمل ايه؟') is None


# ── نقطة المحادثة ─────────────────────────────────────────
def test_chat_returns_proposal_without_writing(client):
    headers = _register_patient(client)
    r = client.post('/api/ai/voice-assistant', headers=headers,
                    json={'message': 'عدل سني الى 40 سنة واضف حساسية البنسلين'})
    assert r.status_code == 200
    data = r.get_json()
    assert data['record_proposal']['items']
    assert 'لسه ما اتحفظش' in data['response']
    # لم يُكتب شيء بعد التأكيد فقط
    allergies = client.get('/api/medical-record/allergies', headers=headers).get_json()
    assert allergies == [] or allergies.get('allergies') == []


def test_confirmed_save_actually_persists(client):
    headers = _register_patient(client)
    r = client.post('/api/ai/voice-assistant', headers=headers,
                    json={'message': 'اضف حساسية البنسلين'})
    item = r.get_json()['record_proposal']['items'][0]
    saved = client.post('/api/medical-record/allergies', headers=headers,
                        json={'allergen': item['allergen']})
    assert saved.status_code == 201
    allergies = client.get('/api/medical-record/allergies', headers=headers).get_json()
    rows = allergies if isinstance(allergies, list) else allergies.get('allergies', [])
    assert any(a['allergen'] == 'البنسلين' for a in rows)


def test_guest_gets_honest_refusal_not_fake_save(client):
    r = client.post('/api/ai/voice-assistant',
                    json={'message': 'اضف حساسية البنسلين'})
    assert r.status_code == 200
    data = r.get_json()
    assert data['record_proposal'] is None
    assert 'ما اتحفظش' in data['response']


# ── البيانات الشخصية ───────────────────────────────────────
def test_profile_edit_name_age_phone_and_validation(client):
    headers = _register_patient(client)
    r = client.put('/api/auth/profile', headers=headers, json={
        'first_name': 'محمد', 'last_name': 'علي',
        'date_of_birth': '1986-05-01', 'phone': '01063299450',
        'gender': 'male', 'blood_type': 'O+',
    })
    assert r.status_code == 200
    profile = r.get_json()['profile']
    assert profile['first_name'] == 'محمد'
    assert profile['date_of_birth'] == '1986-05-01'
    assert profile['phone'] == '01063299450'
    bad = client.put('/api/auth/profile', headers=headers, json={'phone': '123'})
    assert bad.status_code == 400
    future = client.put('/api/auth/profile', headers=headers,
                        json={'date_of_birth': '2999-01-01'})
    assert future.status_code == 400


def test_patient_vitals_accepts_date_of_birth(client):
    headers = _register_patient(client)
    r = client.put('/api/medical-record/patient-vitals', headers=headers,
                   json={'date_of_birth': '1985-03-02'})
    assert r.status_code == 200
    assert r.get_json()['date_of_birth'] == '1985-03-02'


# ── ضغط الصور ──────────────────────────────────────────────
def _png_bytes(width, height):
    from PIL import Image
    import random as _random
    rng = _random.Random(42)
    img = Image.new('RGB', (width, height))
    # ضوضاء واقعية كصورة كاميرا حتى يكون للضغط معنى
    img.putdata([(rng.randint(0, 255), rng.randint(0, 255), rng.randint(0, 255))
                 for _ in range(width * height)])
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    return buf.getvalue()


def test_medical_image_compressed_with_readability_floor():
    raw = _png_bytes(2600, 2000)
    out, ext, info = compress_image_bytes(raw, kind='medical')
    assert info['compressed'] and ext == 'webp'
    assert max(info['dimensions']) == 2048  # حد الوضوح للتحاليل/الأشعة
    assert len(out) < len(raw)


def test_profile_image_compressed_small():
    raw = _png_bytes(1200, 1200)
    out, ext, info = compress_image_bytes(raw, kind='profile')
    assert info['compressed']
    assert max(info['dimensions']) == 512
    assert len(out) < len(raw)


def test_small_image_left_untouched():
    raw = _png_bytes(200, 150)
    out, ext, info = compress_image_bytes(raw, kind='medical')
    assert out == raw and not info['compressed']


def test_profile_photo_upload_compresses_and_persists(client):
    headers = _register_patient(client)
    raw = _png_bytes(900, 900)
    r = client.post('/api/auth/profile-image', headers=headers,
                    data={'image': (io.BytesIO(raw), 'me.png')},
                    content_type='multipart/form-data')
    assert r.status_code == 200, r.get_json()
    data = r.get_json()
    assert data['profile_image_url'].startswith('data:image/')
    assert data['compression']['compressed_size'] <= data['compression']['original_size']
    profile = client.get('/api/auth/profile', headers=headers).get_json()
    assert profile['user']['profile']['profile_image_url'] == data['profile_image_url']


def test_profile_photo_rejects_non_image(client):
    headers = _register_patient(client)
    r = client.post('/api/auth/profile-image', headers=headers,
                    data={'image': (io.BytesIO(b'not an image'), 'x.png')},
                    content_type='multipart/form-data')
    assert r.status_code == 400


# ── صياغات طبيعية متنوعة (عطل الرفض 2026-12-11) ───────────
_NATURAL_PHRASES = [
    ('عدل سني الى 40 سنة واضف حساسية البنسلين', {'allergy', 'profile'}),
    ('عندي حساسية من البنسلين', {'allergy'}),
    ('أنا عندي حساسية بنسلين', {'allergy'}),
    ('ضيفلي حساسية البنسلين', {'allergy'}),
    ('ممكن تضيف حساسية البنسلين؟', {'allergy'}),
    ('حط حساسية البنسلين في ملفي', {'allergy'}),
    ('اكتب في ملفي اني عندي ربو', {'disease'}),
    ('عندي سكر', {'disease'}),
    ('أنا مريض ضغط', {'disease'}),
    ('سجل عندك اني عندي سكر', {'disease'}),
    ('سني 40 سنة', {'profile'}),
    ('عمري ٤٠', {'profile'}),
    ('خلي سني 40', {'profile'}),
    ('اسمي أحمد علي', {'profile'}),
    ('غير اسمي لأحمد علي حسن', {'profile'}),
    ('رقمي 01012345678', {'profile'}),
    ('رقم الطوارئ 01098765432', {'profile'}),
    ('فصيلة دمي O+', {'profile'}),
    ('فصيلتي O موجب', {'profile'}),
    ('طولي 175 ووزني 80', {'profile'}),
    ('عنواني شارع الجمهورية القاهرة', {'profile'}),
    ('دواء بانادول 500 ملجم مرتين يوميا', {'medication'}),
    ('باخد كونكور 5 ملجم مرة يوميا', {'medication'}),
    ('add penicillin allergy', {'allergy'}),
    ('I am allergic to penicillin', {'allergy'}),
    ('my age is 40', {'profile'}),
    ('I am 40 years old', {'profile'}),
    ('update my phone to 01012345678', {'profile'}),
    ('my name is Ahmed Ali', {'profile'}),
    ('I have diabetes', {'disease'}),
]


def test_natural_phrases_all_produce_proposals():
    for phrase, expected in _NATURAL_PHRASES:
        p = _detect_record_proposal(phrase)
        assert p and p['items'], phrase
        kinds = {i['kind'] for i in p['items']}
        assert expected <= kinds, (phrase, kinds)


def test_record_questions_are_not_proposals():
    for q in ['ايه الحساسية اللي عندي؟', 'ما هي أعراض حساسية البنسلين؟',
              'عندي صداع، اعمل ايه؟', 'اسمي ايه؟', 'سني كام؟',
              'what allergies do I have?']:
        assert _detect_record_proposal(q) is None, q


def test_confirm_endpoint_writes_for_user_without_patient_row(client):
    """حساب بلا صف مريض (أدمن مثلاً) ينفذ فعلياً بدل الرفض."""
    from src.models.patient import Patient
    from src.models.user import db
    headers = _register_patient(client)
    # احذف صف المريض لمحاكاة حساب أدمن/طبيب بلا ملف شخصي
    patient = Patient.query.order_by(Patient.id.desc()).first()
    db.session.delete(patient)
    db.session.commit()
    r = client.post('/api/ai/voice-assistant', headers=headers,
                    json={'message': 'عندي حساسية من البنسلين وسني 40 سنة'})
    data = r.get_json()
    assert data['record_proposal']['items'], data
    assert 'لا استطيع' not in data['response']
    confirm = client.post('/api/ai/record-proposal/confirm', headers=headers,
                          json={'items': data['record_proposal']['items']})
    assert confirm.status_code == 200, confirm.get_json()
    assert confirm.get_json()['saved']
    allergies = client.get('/api/medical-record/allergies', headers=headers).get_json()
    rows = allergies if isinstance(allergies, list) else allergies.get('allergies', [])
    assert any(a['allergen'] == 'البنسلين' for a in rows)
    profile = client.get('/api/auth/profile', headers=headers).get_json()
    assert profile['user']['profile']['date_of_birth']
