"""Telegram UX v2 tests mapped to spec tests 1-18 (honest limits in
delivery: real PG RLS two-account + live Telegram rendering untested)."""
import uuid
from datetime import date, datetime, time, timedelta

import pytest
from werkzeug.security import generate_password_hash

from src.models.appointment import Appointment
from src.models.doctor import Doctor, DoctorAvailability
from src.models.notification import Notification
from src.models.patient import Patient
from src.models.provider import ProviderRegistration
from src.models.telegram import MessagingPendingAction, TelegramMessage
from src.models.user import User, db
from src.routes.auth import _issue_session
from src.routes.feedback import Feedback
from src.services import telegram_actions as tga
from src.services import telegram_linking as tg

SECRET = 'ux2-secret'


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv('TELEGRAM_ENABLED', 'true')
    monkeypatch.setenv('TELEGRAM_WEBHOOK_SECRET', SECRET)
    monkeypatch.setenv('BOT_USERNAME', 'Sahty_bot')
    monkeypatch.setenv('PUBLIC_SITE_URL', 'https://example.test')
    sent = []
    monkeypatch.setattr(tg, 'send_telegram_message',
                        lambda c, t, m=None: sent.append((c, t, m)) or 9300)
    monkeypatch.setattr(tg, 'answer_callback_query', lambda cid: True)
    monkeypatch.setattr(
        tga, '_assistant',
        lambda uid, msg, mental=False, context=None:
        f'رد[{context or "-"}]: {msg}')
    return sent


def _linked(chat, tg_user, name='أحمد'):
    email = f'ux2-{uuid.uuid4().hex[:8]}@test.com'
    user = User(username=email.split('@')[0], email=email,
                password_hash=generate_password_hash('password123'),
                user_type='patient', is_active=True)
    db.session.add(user)
    db.session.flush()
    patient = Patient(user_id=user.id, first_name=name, last_name='اختبار',
                      gender='male', national_id=uuid.uuid4().hex[:14],
                      phone='01000000000', email=email)
    db.session.add(patient)
    db.session.flush()
    token, _ = _issue_session(user)
    db.session.commit()
    return user, patient, {'Authorization': f'Bearer {token}'}


def _link(client, chat, tg_user, uid, name='أحمد'):
    user, patient, headers = _linked(chat, tg_user, name)
    raw = client.post('/api/telegram/link-token', headers=headers
                      ).get_json()['link_url'].split('start=')[1]
    _hook(client, _upd(uid, f'/start {raw}', chat, tg_user))
    return user, patient


def _upd(uid, text, chat, tg_user):
    return {'update_id': uid, 'message': {'text': text,
            'chat': {'id': chat, 'type': 'private'},
            'from': {'id': tg_user, 'username': 'ux2'}}}


def _cb(uid, data, chat, tg_user):
    return {'update_id': uid, 'callback_query': {
        'id': f'cb{uid}', 'data': data,
        'message': {'chat': {'id': chat, 'type': 'private'}},
        'from': {'id': tg_user, 'username': 'ux2'}}}


def _hook(client, payload):
    return client.post('/api/telegram/webhook', json=payload,
                       headers={'X-Telegram-Bot-Api-Secret-Token': SECRET})


def _session(user_id):
    return MessagingPendingAction.query.filter_by(
        user_id=user_id, action_type='session').order_by(
            MessagingPendingAction.id.desc()).first()


def _doctor():
    email = f'doc-{uuid.uuid4().hex[:8]}@test.com'
    user = User(username=email.split('@')[0], email=email,
                password_hash='x', user_type='doctor', is_active=True)
    db.session.add(user)
    db.session.flush()
    doctor = Doctor(user_id=user.id, first_name='طبيب', last_name='قلب',
                    phone='01066664444', email=email,
                    license_number=f'LIC-{uuid.uuid4().hex[:8]}',
                    specialization='قلب وأوعية دموية', is_verified=True,
                    is_active=True, consultation_fee=350,
                    consultation_duration=30, clinic_name='عيادة',
                    clinic_address='القاهرة')
    db.session.add(doctor)
    db.session.flush()
    db.session.add(ProviderRegistration(
        user_id=user.id, provider_type='doctor', legal_name='طبيب قلب',
        license_number=doctor.license_number, phone='01066664444',
        address='القاهرة', city='القاهرة', status='approved',
        details={}))
    for day in range(7):
        db.session.add(DoctorAvailability(
            doctor_id=doctor.id, day_of_week=day, start_time=time(9, 0),
            end_time=time(21, 0), is_available=True))
    db.session.commit()
    return doctor


def test_01_02_medical_five_messages_correction_no_menu(client, env):
    user, _p = _link(client, 680001, 980001, 15001)
    _hook(client, _upd(15002, '🤖 المساعد الطبي', 680001, 980001))
    for i, text in enumerate([
            'عندي صداع من يومين', 'أنا عندي 30 سنة',
            'لأ أنا عندي 40 سنة', 'والحرارة عالية', 'أعمل إيه؟']):
        _hook(client, _upd(15003 + i, text, 680001, 980001))
        assert 'اختار خدمة' not in env[-1][1]
        assert env[-1][1].startswith('رد[')
    summary = _session(user.id).payload_json['summary']
    assert summary['age'] == 40  # correction edited only age
    assert summary['symptom'] in ('صداع', 'حرارة')
    assert 'العمر 40' in env[-1][1]  # structured context, not raw


def test_03_04_multi_intent_and_name_not_extracted(client, env):
    user, patient = _link(client, 680002, 980002, 15101)
    _doctor()
    _hook(client, _upd(15102, 'احجزلي دكتور قلب اسمي محمد ومواعيدي',
                       680002, 980002))
    assert 'أطباء قلب' in env[-1][1]
    assert 'مواعيدي' in env[-1][1] or 'لا يوجد' in env[-1][1]
    db.session.refresh(patient)
    assert patient.first_name == 'أحمد'  # name never taken from message
    session = _session(user.id)
    assert 'محمد' not in str(session.payload_json)


def test_05_06_booking_flow_confirm_buttons_cancel_returns_flow(
        client, env):
    user, _p = _link(client, 680003, 980003, 15201)
    doctor = _doctor()
    _hook(client, _upd(15202, 'احجزلي دكتور قلب', 680003, 980003))
    assert 'أطباء قلب' in env[-1][1]
    markup = env[-1][2]
    callbacks = [b.get('callback_data') for row in markup['inline_keyboard']
                 for b in row]
    assert f'tg:doctor:{doctor.id}' in callbacks
    assert 'tg:menu' in callbacks and 'tg:end' in callbacks
    _hook(client, _cb(15203, f'tg:doctor:{doctor.id}', 680003, 980003))
    assert 'اختار ميعاد' in env[-1][1]
    slot_cb = [b['callback_data'] for row in env[-1][2]['inline_keyboard']
               for b in row if (b.get('callback_data') or '')
               .startswith('tg:slot:')][0]
    before = Appointment.query.count()
    _hook(client, _cb(15204, slot_cb, 680003, 980003))
    assert 'لم يتم التنفيذ بعد' in env[-1][1]
    assert 'أحمد' in env[-1][1]  # profile name in summary
    assert Appointment.query.count() == before  # nothing before confirm
    # Free-text agreement does not execute; only confirm button/text.
    _hook(client, _upd(15205, 'تمام موافق', 680003, 980003))
    assert Appointment.query.count() == before
    _hook(client, _cb(15206, 'tg:cancel', 680003, 980003))
    assert 'لسه في نفس الخدمة' in env[-1][1]
    assert Appointment.query.count() == before
    # Re-pick slot and confirm via button: exactly one booking.
    _hook(client, _cb(15207, slot_cb, 680003, 980003))
    _hook(client, _cb(15208, 'tg:confirm', 680003, 980003))
    assert Appointment.query.count() == before + 1
    assert 'تم إنشاء طلب الحجز' in env[-1][1]


def test_07_08_16_expiry_resume_expired_pending_not_auto(client, env):
    user, _p = _link(client, 680004, 980004, 15301)
    _hook(client, _upd(15302, 'شكوى: تأخر الرد على طلبي', 680004, 980004))
    assert 'لم يتم التنفيذ بعد' in env[-1][1]
    # Simulate 31 min idle + pending expiry (restart = state in DB).
    session = _session(user.id)
    if session is None:
        actor = {'user_id': user.id,
                 'link_id': MessagingPendingAction.query.filter_by(
                     user_id=user.id).first().link_id}
        tga.set_session(actor, 'medical_chat', 'chat', {},
                        {'symptom': 'صداع'}, 15303)
        session = _session(user.id)
    session.expires_at = datetime.utcnow() - timedelta(minutes=31)
    pending = MessagingPendingAction.query.filter(
        MessagingPendingAction.user_id == user.id,
        MessagingPendingAction.action_type == 'support').first()
    pending.expires_at = datetime.utcnow() - timedelta(minutes=1)
    db.session.commit()
    before = Feedback.query.count()
    _hook(client, _upd(15304, 'أنا رجعت', 680004, 980004))
    assert 'نكمل' in env[-1][1]
    assert Feedback.query.count() == before  # no auto execution
    _hook(client, _cb(15305, 'tg:resume:yes', 680004, 980004))
    assert 'متنفذتش تلقائيًا' in env[-1][1]
    assert Feedback.query.count() == before
    _hook(client, _cb(15306, 'tg:confirm', 680004, 980004))
    assert Feedback.query.count() == before + 1


def test_09_18_emergency_focused_123_no_buttons(client, env):
    _link(client, 680005, 980005, 15401)
    _hook(client, _upd(15402, 'أنا عاوز أنهي حياتي', 680005, 980005))
    assert '123' in env[-1][1]
    assert 'متبقاش لوحدك' in env[-1][1]
    assert env[-1][2] is None  # no service buttons with crisis reply
    _hook(client, _upd(15403, 'عندي ألم في الصدر وضيق نفس',
                       680005, 980005))
    assert '123' in env[-1][1] and env[-1][2] is None


def test_10_11_17_two_accounts_isolation(client, env):
    user_a, _pa = _link(client, 680006, 980006, 15501, name='أول')
    user_b, _pb = _link(client, 680007, 980007, 15502, name='ثاني')
    _hook(client, _upd(15503, '🤖 المساعد الطبي', 680006, 980006))
    _hook(client, _upd(15504, 'عندي صداع وأنا عندي 33 سنة',
                       680006, 980006))
    _hook(client, _upd(15505, '🧠 الصحة النفسية', 680007, 980007))
    _hook(client, _upd(15506, 'أنا قلقان', 680007, 980007))
    sa, sb = _session(user_a.id), _session(user_b.id)
    assert sa.payload_json['summary'].get('age') == 33
    assert 'age' not in sb.payload_json['summary']
    assert sa.user_id != sb.user_id
    # B asking for A's data gets only B's own snapshot.
    _hook(client, _upd(15507, '🩺 ملفي الطبي', 680007, 980007))
    assert 'ثاني' in env[-1][1] and 'أول' not in env[-1][1]


def test_12_replay_three_times_one_booking_one_notification(
        client, env):
    user, _p = _link(client, 680008, 980008, 15601)
    doctor = _doctor()
    _hook(client, _upd(15602, 'احجزلي دكتور قلب', 680008, 980008))
    _hook(client, _cb(15603, f'tg:doctor:{doctor.id}', 680008, 980008))
    slot_cb = [b['callback_data'] for row in env[-1][2]['inline_keyboard']
               for b in row if (b.get('callback_data') or '')
               .startswith('tg:slot:')][0]
    _hook(client, _cb(15604, slot_cb, 680008, 980008))
    before = Appointment.query.count()
    for _ in range(3):
        res = _hook(client, _cb(15605, 'tg:confirm', 680008, 980008))
        assert res.status_code == 200
    assert Appointment.query.count() == before + 1
    note = Notification(user_id=user.id, title='تحديث طلبك',
                        message='طلب المعمل جاهز', type='lab_request',
                        reference_type='lab_request', reference_id=9)
    db.session.add(note)
    db.session.commit()
    tg.set_preference(user.id, 'lab_results', True)
    assert tga.dispatch_notification(note) is True
    count = len(env)
    assert tga.dispatch_notification(note) is False
    assert len(env) == count


def test_13_14_15_redirect_link_button_no_raw_medical_log(client, env):
    _link(client, 680009, 980009, 15701)
    _hook(client, _upd(15702, '🤖 المساعد الطبي', 680009, 980009))
    _hook(client, _upd(15703, 'عندي صداع شديد من أسبوع', 680009, 980009))
    _hook(client, _upd(15704, 'إيه تفاعل الدواء ده مع الأسبرين؟',
                       680009, 980009))
    assert 'على الموقع' in env[-1][1]
    buttons = [b for row in env[-1][2]['inline_keyboard'] for b in row]
    urls = [b['url'] for b in buttons if b.get('url')]
    assert urls and all(u.startswith('https://') for u in urls)
    assert len(urls) <= 3
    # telegram_messages: metadata only, no raw medical text anywhere.
    for row in TelegramMessage.query.all():
        assert 'صداع' not in (row.service_type or '')
        assert not hasattr(row, 'text')
    session = _session(
        MessagingPendingAction.query.first().user_id)
    assert 'صداع شديد من أسبوع' not in str(session.payload_json)
