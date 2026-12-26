"""Egyptian natural replies + dialogue context (triple + 5-turn)."""
import uuid

import pytest
from werkzeug.security import generate_password_hash

from src.models.patient import Patient
from src.models.telegram import MessagingPendingAction, TelegramMessage
from src.models.user import User, db
from src.routes.auth import _issue_session
from src.services import telegram_actions as tga
from src.services import telegram_linking as tg

SECRET = 'egy-secret'


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv('TELEGRAM_ENABLED', 'true')
    monkeypatch.setenv('TELEGRAM_WEBHOOK_SECRET', SECRET)
    monkeypatch.setenv('BOT_USERNAME', 'Sahty_bot')
    monkeypatch.setenv('PUBLIC_SITE_URL', 'https://example.test')
    sent, calls = [], []
    monkeypatch.setattr(tg, 'send_telegram_message',
                        lambda c, t, m=None: sent.append((c, t, m)) or 9400)
    monkeypatch.setattr(tg, 'answer_callback_query', lambda cid: True)

    def fake_assistant(uid, msg, mental=False, context=None):
        calls.append((msg, mental, context))
        return f'ألف سلامة، فهمتك. [{context or "-"}]'
    monkeypatch.setattr(tga, '_assistant', fake_assistant)
    return sent, calls


def _link(client, chat, tg_user, uid):
    email = f'egy-{uuid.uuid4().hex[:8]}@test.com'
    user = User(username=email.split('@')[0], email=email,
                password_hash=generate_password_hash('password123'),
                user_type='patient', is_active=True)
    db.session.add(user)
    db.session.flush()
    db.session.add(Patient(
        user_id=user.id, first_name='أحمد', last_name='اختبار',
        gender='male', national_id=uuid.uuid4().hex[:14],
        phone='01000000000', email=email))
    db.session.flush()
    token, _ = _issue_session(user)
    db.session.commit()
    raw = client.post(
        '/api/telegram/link-token',
        headers={'Authorization': f'Bearer {token}'}
    ).get_json()['link_url'].split('start=')[1]
    _hook(client, _upd(uid, f'/start {raw}', chat, tg_user))
    return user


def _upd(uid, text, chat, tg_user):
    return {'update_id': uid, 'message': {'text': text,
            'chat': {'id': chat, 'type': 'private'},
            'from': {'id': tg_user, 'username': 'egy'}}}


def _hook(client, payload, secret=SECRET):
    return client.post(
        '/api/telegram/webhook', json=payload,
        headers={'X-Telegram-Bot-Api-Secret-Token': secret})


def _session(user_id):
    return MessagingPendingAction.query.filter_by(
        user_id=user_id, action_type='session').order_by(
            MessagingPendingAction.id.desc()).first()


def test_five_turn_dialogue_context_correction_pronoun(client, env):
    sent, calls = env
    user = _link(client, 690001, 990001, 16001)
    _hook(client, _upd(16002, '🤖 المساعد الطبي', 690001, 990001))
    assert 'أهلًا بيك' in sent[-1][1] and 'احكيلي' in sent[-1][1]
    turns = ['ازيك', 'عندي صداع جامد في راسي من يومين',
             'أنا عندي 30 سنة ومفيش حرارة', 'لأ أنا 40 سنة',
             'طب ده طبيعي ولا أقلق؟']
    for i, text in enumerate(turns):
        _hook(client, _upd(16003 + i, text, 690001, 990001))
        assert 'اختار خدمة' not in sent[-1][1]
    # Greeting answered warmly without consuming an AI call.
    assert calls[0][0].startswith('عندي صداع')
    summary = _session(user.id).payload_json['summary']
    assert summary['age'] == 40
    assert summary['symptom'] == 'صداع'
    assert summary['severity'] == 'جامد'
    assert summary['duration'] == 'يومين'
    assert 'حرارة' in summary['negated']
    # Pronoun turn expanded with structured context, correction echoed.
    assert 'المقصود من كلامنا اللي فات' in calls[-1][0]
    assert 'العمر 40' in calls[-1][2]
    assert 'مش موجود: حرارة' in calls[-1][2]
    # No raw dialogue stored in session/messages.
    assert 'صداع جامد في راسي' not in str(_session(user.id).payload_json)
    for row in TelegramMessage.query.all():
        assert 'صداع' not in (row.service_type or '')


def test_mental_sticky_warm_and_thanks(client, env):
    sent, calls = env
    _link(client, 690002, 990002, 16101)
    _hook(client, _upd(16102, '🧠 الصحة النفسية', 690002, 990002))
    assert 'اتكلم، أنا معاك' in sent[-1][1]
    assert 'أنا مساعدك النفسي' in sent[-1][1]
    assert 'إنهاء المحادثة' in sent[-1][1]
    _hook(client, _upd(16103, 'أنا قلقان من أسبوع', 690002, 990002))
    assert calls[-1][1] is True
    _hook(client, _upd(16104, 'شكرا', 690002, 990002))
    assert 'العفو' in sent[-1][1]
    _hook(client, _upd(16105, 'وهو بيزيد بالليل', 690002, 990002))
    assert calls[-1][1] is True  # still mental, no re-choice
    assert 'بيزيد' in calls[-1][2]


def test_triple_rejection_wrong_secret_and_emergency(client, env):
    sent, calls = env
    _link(client, 690003, 990003, 16201)
    before = len(sent)
    res = _hook(client, _upd(16202, 'عندي صداع', 690003, 990003),
                secret='wrong')
    assert res.status_code == 401 and len(sent) == before
    _hook(client, _upd(16203, 'عندي ألم في الصدر', 690003, 990003))
    assert '123' in sent[-1][1] and sent[-1][2] is None
    assert not calls  # emergency never reaches assistant


def test_multi_intent_egyptian_connectors(client, env):
    sent, _calls = env
    _link(client, 690004, 990004, 16301)
    _hook(client, _upd(16302, 'مواعيدي وكمان طلباتي', 690004, 990004))
    assert 'مواعيد' in sent[-1][1] or 'لا يوجد' in sent[-1][1]
    assert 'طلب' in sent[-1][1]
