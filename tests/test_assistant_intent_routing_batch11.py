"""دفعة 11: توجيه نيات المساعد — معمل/أشعة/صيدلية لوجهتها هي
بشرح مختصر وزر واحد، حجز موعد لصفحة الحجز بلا عرض أطباء تلقائيًا،
والطبيب يظهر فقط لو طُلب بالاسم. عربي وإنجليزي، وتحية/عام بلا زر."""
import pytest

from src.routes.ai import _detect_actions, _greeting_reply, \
    _order_help_reply, _safety_precheck
from src.services.assistant_booking import booking_chat_reply
from tests.test_assistant_booking_batch3 import _doctor, _patient, _user

LAB = ('lab_requests', '/orders/new/lab')
RAD = ('radiology', '/orders/new/radiology')
PHARM = ('pharmacy_order', '/orders/new/pharmacy')

SERVICE_CASES = [
    # معمل/تحليل
    ('عاوز أطلب من معمل', LAB), ('عايز معمل تحاليل', LAB),
    ('محتاج تحليل صورة دم', LAB), ('احجز تحليل في معمل', LAB),
    ('أطلب تحليل سكر', LAB), ('عايز تحليل', LAB),
    ('ازاي أعمل تحليل؟', LAB), ('تحليل سكر', LAB),
    ('I want to order a lab test', LAB),
    ('book a blood test', LAB),
    ('how do I order a lab test?', LAB),
    ('I need lab tests', LAB),
    # أشعة
    ('عاوز أشعة على الصدر', RAD), ('احجز أشعة مقطعية', RAD),
    ('أطلب من مركز أشعة', RAD), ('محتاج سونار', RAD),
    ('أشعة مقطعية', RAD), ('عايز أعمل رنين مغناطيسي', RAD),
    ('I need an x-ray', RAD), ('book an MRI scan', RAD),
    ('I want to order imaging', RAD),
    # صيدلية/دواء
    ('عاوز دواء للصداع', PHARM), ('عايز دواء', PHARM),
    ('أطلب علاج من صيدلية', PHARM), ('احجز دواء', PHARM),
    ('محتاج صيدلية', PHARM), ('عاوز أطلب روشتة', PHARM),
    ('order medicine from a pharmacy', PHARM),
    ('I need medication', PHARM),
    ('I want to refill my prescription', PHARM),
]

PLACE_CASES = [
    ('فين أقرب معمل؟', ('labs_directory', '/labs-directory')),
    ('معامل التحاليل', ('labs_directory', '/labs-directory')),
    ('فين أقرب مركز أشعة؟',
     ('radiology_centers', '/radiology-centers')),
    ('فين أقرب صيدلية؟', ('pharmacies', '/pharmacies')),
    ('where is the nearest pharmacy', ('pharmacies', '/pharmacies')),
    ('nearest lab near me', ('labs_directory', '/labs-directory')),
]

BOOKING_CASES = [
    'عاوز أحجز موعد', 'حجز موعد', 'عايز احجز مع دكتور جلدية',
    'عاوز دكتور', 'ابحث عن دكتور قلب',
    'book an appointment', 'I want to book a doctor',
    'I need an appointment',
]


@pytest.mark.parametrize('message,expected', SERVICE_CASES + PLACE_CASES)
def test_service_intent_single_correct_destination(message, expected):
    reply = _order_help_reply(message)
    assert reply is not None, message
    assert [(a['key'], a['path']) for a in reply['actions']] == [expected]
    assert not reply.get('booking')
    # زر الأقسام الاحتياطي يوافق الوجهة نفسها، بلا زر أطباء مزاحم
    assert [(a['key'], a['path'])
            for a in _detect_actions(message)] == [expected]
    # شرح مختصر بلا ادعاء إتمام، وبلغة المستخدم
    if message.isascii():
        assert 'No order has been placed yet' in reply['response'] \
            or 'page' in reply['response']
    elif expected[0] in ('lab_requests', 'radiology', 'pharmacy_order'):
        assert 'لسه ما اتعملش طلب' in reply['response']


@pytest.mark.parametrize('message', BOOKING_CASES)
def test_booking_intent_page_only_no_doctors(client, message):
    assert _order_help_reply(message) is None
    assert [(a['key'], a['path'])
            for a in _detect_actions(message)] == [('booking', '/doctors')]
    reply = booking_chat_reply(None, message)
    assert reply is not None, message
    assert not reply.get('booking')  # لا قائمة أطباء تلقائية
    assert [(a['key'], a['path']) for a in reply['actions']] == [
        ('booking', '/doctors')]


def test_named_doctor_shown_alone(client):
    named = _doctor(first_name='سارة', last_name='خالد',
                    specialty='باطنة عامة')
    _doctor(first_name='عمر', last_name='فاروق',
            specialty='باطنة عامة')
    for message in ('عاوز أحجز مع دكتور سارة خالد',
                    'احجز عند سارة خالد',
                    'دكتور سارة خالد'):
        reply = booking_chat_reply(None, message)
        assert [d['id'] for d in reply['booking']['doctors']] == [
            named.id], message
        assert [(a['key'], a['path']) for a in reply['actions']] == [
            ('doctors', f'/doctors/{named.id}')], message
    # اسم غير مسجل: تصريح وزر حجز واحد، بلا عرض بديل
    reply = booking_chat_reply(None, 'عاوز أحجز مع دكتور نادر غريب')
    assert not reply.get('booking')
    assert 'مش لاقي طبيبًا مسجلًا بالاسم ده' in reply['response']
    assert [(a['key'], a['path']) for a in reply['actions']] == [
        ('booking', '/doctors')]


@pytest.mark.parametrize('message', [
    'ازيك', 'صباح الخير', 'شكرا', 'hello', 'hi', 'good morning',
    'thank you',
])
def test_greeting_no_button(message):
    greeting = _greeting_reply(message)
    assert greeting is not None, message
    assert greeting['actions'] == []
    assert _detect_actions(message) == []


@pytest.mark.parametrize('message', [
    'ايه أعراض الانفلونزا؟', 'what are flu symptoms?',
    'عندي تحليل سكر عالي اعمل ايه', 'ما هي الأشعة المقطعية؟',
    'الدكتور قالي آخد الدواء', 'عاوز علاج للبرد', 'لخّص تحاليلي',
    'what are the side effects of this medicine?',
])
def test_general_or_info_no_order_button(message):
    assert _order_help_reply(message) is None, message
    assert _detect_actions(message) == [], message


def test_record_write_not_swallowed_by_pharmacy():
    assert _order_help_reply('ضيف دواء الأسبرين لملفي') is None
    assert _order_help_reply('ايه ادويتي المسجلة؟') is None
    assert _order_help_reply('مش باخد أدوية') is None


def test_want_medicine_is_order_not_dosage_refusal():
    # «عايز دواء» طلب صيدلية؛ رفض الجرعة لطلب جرعة/روشتة مكتوبة فقط
    assert _safety_precheck('عايز دواء للصداع') is None
    assert _safety_precheck('اخد كام قرص من الدواء ده؟')[
        'dosage_refused'] is True
    assert _safety_precheck('اكتبلي روشتة للبرد')[
        'dosage_refused'] is True


def test_ambiguous_order_clarifies_without_button():
    for message in ('عاوز أعمل طلب', 'I want to order'):
        reply = _order_help_reply(message)
        assert reply is not None and reply['actions'] == [], message


def test_full_chat_path_single_destination(client):
    """المسار الكامل: لا حجز/أطباء في رد خدمة أو حجز عام."""
    patient_user, headers = _user()
    _patient(patient_user)
    cases = {
        'احجز أشعة مقطعية': '/orders/new/radiology',
        'عايز دواء': '/orders/new/pharmacy',
        'عاوز أطلب من معمل': '/orders/new/lab',
        'I need an x-ray': '/orders/new/radiology',
        'عاوز أحجز موعد': '/doctors',
        'book an appointment': '/doctors',
    }
    for message, path in cases.items():
        reply = client.post('/api/ai/voice-assistant', headers=headers,
                            json={'message': message}).get_json()
        assert [a['path'] for a in reply['actions']] == [path], (
            message, reply)
        assert not reply.get('booking'), message
        assert 'suggested_specialty' not in reply, message
    greeting = client.post('/api/ai/voice-assistant', headers=headers,
                           json={'message': 'ازيك'}).get_json()
    assert greeting['actions'] == []
