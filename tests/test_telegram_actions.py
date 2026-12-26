"""Telegram actions triple tests: confirmed write works, unconfirmed /
unlinked writes nothing, wrong-secret direct API rejected. Plus event
notification opt-in + idempotency."""
import uuid
import pytest
from werkzeug.security import generate_password_hash
from src.routes.feedback import Feedback
from src.models.medication import Medication
from src.models.notification import Notification
from src.models.patient import Patient
from src.models.telegram import MessagingPendingAction, TelegramMessage
from src.models.user import User, UserSession, db
from src.routes.auth import _issue_session
from src.services import telegram_actions as tga
from src.services import telegram_linking as tg
SECRET = 'test-webhook-secret'


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv('TELEGRAM_ENABLED', 'true')
    monkeypatch.setenv('TELEGRAM_WEBHOOK_SECRET', SECRET)
    monkeypatch.setenv('BOT_USERNAME', 'Sahty_bot')
    monkeypatch.setenv('PUBLIC_SITE_URL', 'https://example.test')
    sent = []
    monkeypatch.setattr(tg, 'send_telegram_message',
                        lambda c, t, m=None: sent.append((c, t, m)) or 9200)
    monkeypatch.setattr(tga, '_assistant',
                        lambda uid, msg, mental=False, context=None: f'رد: {msg}')
    return sent


def _linked(client, chat=670001, tg_user=890001):
    email = f'tga-{uuid.uuid4().hex[:8]}@example.com'
    user = User(username=email.split('@')[0], email=email,
                password_hash=generate_password_hash('password123'),
                user_type='patient', is_active=True)
    db.session.add(user); db.session.flush()
    patient = Patient(user_id=user.id, first_name='أحمد', last_name='اختبار',
                      gender='male', national_id=uuid.uuid4().hex[:14],
                      phone='01000000000', email=email)
    db.session.add(patient); db.session.flush()
    token, _ = _issue_session(user); db.session.commit()
    headers = {'Authorization': f'Bearer {token}'}
    raw = client.post('/api/telegram/link-token', headers=headers
                      ).get_json()['link_url'].split('start=')[1]
    assert _hook(client, _upd(14000 + chat % 1000, f'/start {raw}',
                              chat, tg_user)).status_code == 200
    return user, patient


def _upd(uid, text, chat=670001, tg_user=890001):
    return {'update_id': uid, 'message': {'text': text,
            'chat': {'id': chat, 'type': 'private'},
            'from': {'id': tg_user, 'username': 'actions'}}}


def _hook(client, payload, secret=SECRET):
    return client.post('/api/telegram/webhook', json=payload,
                       headers={'X-Telegram-Bot-Api-Secret-Token': secret})


def test_confirmed_writes_and_internal_session_revoked(client, env):
    user, patient = _linked(client)
    # Support: pending first, nothing written before confirmation.
    before = Feedback.query.count()
    _hook(client, _upd(14101, 'شكوى: تأخر الرد على طلبي أمس'))
    assert 'لم يتم التنفيذ بعد' in env[-1][1]
    assert Feedback.query.count() == before
    _hook(client, _upd(14102, 'تأكيد'))
    assert 'رقم المتابعة: SHK-' in env[-1][1]
    assert Feedback.query.count() == before + 1
    # Medication add + log, each confirmed.
    _hook(client, _upd(14103, 'دواء جديد: دواء تليجرام | قرص | مرة يوميًا | 08:00'))
    assert 'لم يتم التنفيذ بعد' in env[-1][1]
    _hook(client, _upd(14104, 'تأكيد'))
    med = Medication.query.filter_by(patient_id=patient.id,
                                     name='دواء تليجرام').first()
    assert med and 'تمت إضافة الدواء' in env[-1][1]
    _hook(client, _upd(14105, f'سجل دواء {med.id} أخدته'))
    _hook(client, _upd(14106, 'تأكيد'))
    assert 'تم تسجيل الجرعة' in env[-1][1]
    # Assistant + mental + help inside bot.
    _hook(client, _upd(14107, 'اسأل ما أعراض الجفاف؟'))
    assert env[-1][1] == 'رد: ما أعراض الجفاف؟'
    _hook(client, _upd(14108, '🧠 الصحة النفسية'))
    _hook(client, _upd(14109, 'أنا قلقان'))
    assert env[-1][1] == 'رد: أنا قلقان'
    _hook(client, _upd(14110, '📖 كل الخدمات'))
    assert 'احجز طبيب' in env[-1][1]
    # Internal sessions: none left valid for this user except the
    # original site session created in _linked.
    valid = [s for s in UserSession.query.filter_by(user_id=user.id).all()
             if s.is_valid]
    assert len(valid) == 1
    # Pending payloads cleared after consume.
    rows = MessagingPendingAction.query.filter_by(user_id=user.id).all()
    assert rows and all(not r.payload_json for r in rows
                        if r.consumed_at or r.cancelled_at)


def test_unlinked_and_cancelled_write_nothing(client, env):
    before = Feedback.query.count()
    _hook(client, _upd(14201, 'شكوى: رسالة من غير ربط', 670002, 890002))
    assert 'مش مربوط' in env[-1][1]
    assert Feedback.query.count() == before
    _linked(client, chat=670003, tg_user=890003)
    _hook(client, _upd(14202, 'اقتراح: إضافة خدمة جديدة للموقع',
                       670003, 890003))
    _hook(client, _upd(14203, 'إلغاء الإجراء', 670003, 890003))
    assert 'ما نفّذتش حاجة' in env[-1][1]
    assert Feedback.query.count() == before
    _hook(client, _upd(14204, 'تأكيد', 670003, 890003))
    assert 'مفيش حاجة مستنية تأكيدك' in env[-1][1]
    assert Feedback.query.count() == before


def test_wrong_secret_direct_api_no_write(client, env):
    before = TelegramMessage.query.count()
    res = _hook(client, _upd(14301, 'شكوى: محاولة مباشرة'),
                secret='wrong')
    assert res.status_code == 401
    assert TelegramMessage.query.count() == before
    assert env == []
    res = client.post('/api/telegram/dispatch-events',
                      headers={'X-Cron-Secret': 'wrong'})
    assert res.status_code == 401


def test_event_notification_opt_in_idempotent(client, env):
    user, _patient = _linked(client, chat=670004, tg_user=890004)
    note = Notification(user_id=user.id, title='تحديث طلبك',
                        message='طلب المعمل جاهز', type='lab_request',
                        reference_type='lab_request', reference_id=5)
    db.session.add(note); db.session.commit()
    # Preference off by default: nothing sent.
    assert tga.dispatch_notification(note) is False
    tg.set_preference(user.id, 'lab_results', True)
    assert tga.dispatch_notification(note) is True
    assert 'طلب المعمل جاهز' in env[-1][1]
    # Second dispatch: deduped, no repeat.
    count = len(env)
    assert tga.dispatch_notification(note) is False
    assert len(env) == count


def test_sticky_assistant_mental_until_exit_or_switch(client, env):
    user, _patient = _linked(client, chat=670005, tg_user=890005)
    # Mental: choose once, consecutive plain messages stay in mode.
    _hook(client, _upd(14401, '🧠 الصحة النفسية', 670005, 890005))
    assert 'أنا مساعدك النفسي' in env[-1][1]
    _hook(client, _upd(14402, 'أنا قلقان', 670005, 890005))
    assert env[-1][1] == 'رد: أنا قلقان'
    _hook(client, _upd(14403, 'ومش عارف أنام', 670005, 890005))
    assert env[-1][1] == 'رد: ومش عارف أنام'
    # Assistant explicit command switches and sticks too.
    _hook(client, _upd(14404, 'اسأل ما أعراض الجفاف؟', 670005, 890005))
    assert env[-1][1] == 'رد: ما أعراض الجفاف؟'
    _hook(client, _upd(14405, 'وإيه علاجه؟', 670005, 890005))
    assert env[-1][1] == 'رد: وإيه علاجه؟'
    # Structured service command switches out instead of being swallowed.
    _hook(client, _upd(14406, 'شكوى: تأخر الرد عليّ', 670005, 890005))
    assert 'لم يتم التنفيذ بعد' in env[-1][1]
    _hook(client, _upd(14407, 'إلغاء الإجراء', 670005, 890005))
    _hook(client, _upd(14408, 'رسالة عادية بعد التبديل', 670005, 890005))
    assert 'اختار خدمة' in env[-1][1]
    # Exit word ends mode; menu also clears it.
    _hook(client, _upd(14409, '🤖 المساعد الطبي', 670005, 890005))
    _hook(client, _upd(14410, 'عندي صداع', 670005, 890005))
    assert env[-1][1] == 'رد: عندي صداع'
    _hook(client, _upd(14411, 'إنهاء المحادثة', 670005, 890005))
    assert 'تم إنهاء المحادثة' in env[-1][1]
    _hook(client, _upd(14412, 'لسه عندي صداع', 670005, 890005))
    # UX v2: a plain medical message is an intent, not a menu bounce.
    assert env[-1][1] == 'رد: لسه عندي صداع'
    _hook(client, _upd(14413, '🧠 الصحة النفسية', 670005, 890005))
    _hook(client, _upd(14414, '/menu', 670005, 890005))
    _hook(client, _upd(14415, 'رسالة بعد القائمة', 670005, 890005))
    assert 'اختار خدمة' in env[-1][1]
    # Unlink clears mode: relinked chat starts clean, plain text refused.
    tg.unlink(user.id)
    rows = MessagingPendingAction.query.filter_by(
        user_id=user.id, action_type='session').all()
    assert rows and all(r.cancelled_at or r.consumed_at for r in rows)


def test_sticky_unlinked_and_wrong_secret_write_nothing(client, env):
    before = MessagingPendingAction.query.count()
    _hook(client, _upd(14501, '🧠 الصحة النفسية', 670006, 890006))
    assert 'مش مربوط' in env[-1][1]
    _hook(client, _upd(14502, 'أنا قلقان', 670006, 890006))
    assert 'مش مربوط' in env[-1][1]
    assert MessagingPendingAction.query.count() == before
    res = _hook(client, _upd(14503, '🧠 الصحة النفسية', 670006, 890006),
                secret='wrong')
    assert res.status_code == 401
    assert MessagingPendingAction.query.count() == before
