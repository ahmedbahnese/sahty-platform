"""Telegram Phase 2 triple tests: correct / Arabic rejection / direct API.

SQLite test database only; Telegram sending is mocked. No production,
no real bot, no medical data.
"""
import uuid
from datetime import timedelta

import pytest
from werkzeug.security import generate_password_hash

from src.models.telegram import (
    MessagingNotificationPreference, MessagingPendingAction, TelegramLink,
    TelegramMessage)
from src.models.user import User, db
from src.routes.auth import _issue_session
from src.services import telegram_linking as tg

SECRET = 'test-webhook-secret'


@pytest.fixture(autouse=True)
def telegram_env(monkeypatch):
    monkeypatch.setenv('TELEGRAM_ENABLED', 'true')
    monkeypatch.setenv('TELEGRAM_WEBHOOK_SECRET', SECRET)
    monkeypatch.setenv('BOT_USERNAME', 'Sahty_bot')
    monkeypatch.setenv('PUBLIC_SITE_URL', 'https://example.test')
    sent = []
    monkeypatch.setattr(
        tg, 'send_telegram_message',
        lambda chat_id, text, markup=None: sent.append((chat_id, text)) or 9001)
    return sent


def _user():
    email = f'tg-{uuid.uuid4().hex[:10]}@example.com'
    user = User(username=email.split('@')[0], email=email,
                password_hash=generate_password_hash('password123'),
                user_type='patient', is_active=True)
    db.session.add(user)
    db.session.commit()
    token, _ = _issue_session(user)
    db.session.commit()
    return user, {'Authorization': f'Bearer {token}'}


def _update(update_id, text, chat_id=555001, user_id=777001,
            username='ahmed_test'):
    return {'update_id': update_id, 'message': {
        'text': text,
        'chat': {'id': chat_id, 'type': 'private'},
        'from': {'id': user_id, 'username': username}}}


def _webhook(client, payload, secret=SECRET):
    return client.post(
        '/api/telegram/webhook', json=payload,
        headers={'X-Telegram-Bot-Api-Secret-Token': secret})


def _link(client, headers, update_id, chat_id=555001, tg_user=777001):
    res = client.post('/api/telegram/link-token', headers=headers)
    assert res.status_code == 200, res.get_json()
    raw = res.get_json()['link_url'].split('start=')[1]
    res = _webhook(client, _update(
        update_id, f'/start {raw}', chat_id, tg_user))
    assert res.status_code == 200, res.get_json()
    return raw


def test_link_correct_preferences_off_and_settings(client, telegram_env):
    user, headers = _user()
    # preference cannot open before linking (rejected, Arabic)
    res = client.put('/api/telegram/preferences', headers=headers, json={
        'category': 'order_status', 'enabled': True})
    assert res.status_code == 400
    assert 'اربط تليجرام أولًا' in res.get_json()['message']

    raw = _link(client, headers, 1001)
    # raw token is never stored; only its hash
    link = TelegramLink.query.filter_by(user_id=user.id).one()
    assert link.link_token_hash == tg.token_hash(raw)
    assert raw.encode() not in link.link_token_hash
    assert link.chat_id == 555001 and link.linked_at is not None
    assert any('تم ربط حسابك' in text for _, text in telegram_env)

    res = client.get('/api/telegram/settings', headers=headers)
    settings = res.get_json()['settings']
    assert settings['linked'] is True
    assert settings['telegram_username'] == 'ahmed_test'
    assert settings['linked_at']
    assert settings['preferences'] == {
        'order_status': False, 'appointments': False,
        'lab_results': False}

    res = client.put('/api/telegram/preferences', headers=headers, json={
        'category': 'appointments', 'enabled': True})
    assert res.status_code == 200
    assert res.get_json()['settings']['preferences']['appointments'] is True

    # already linked: a second token is refused until unlink
    res = client.post('/api/telegram/link-token', headers=headers)
    assert res.status_code == 409


def test_expired_consumed_and_wrong_secret_rejected(client, telegram_env):
    user, headers = _user()
    # direct API: wrong secret rejected before any write
    before = TelegramMessage.query.count()
    res = _webhook(client, _update(2001, '/help'), secret='wrong')
    assert res.status_code == 401
    assert TelegramMessage.query.count() == before

    res = client.post('/api/telegram/link-token', headers=headers)
    raw = res.get_json()['link_url'].split('start=')[1]
    link = TelegramLink.query.filter_by(user_id=user.id).one()
    link.token_expires_at = tg._now() - timedelta(minutes=1)
    db.session.commit()
    res = _webhook(client, _update(2002, f'/start {raw}'))
    assert res.status_code == 200
    assert any('غير صالح أو منتهي' in text for _, text in telegram_env)
    db.session.expire_all()
    assert TelegramLink.query.filter_by(
        user_id=user.id).one().linked_at is None

    # consumed token cannot link a second chat
    raw2 = _link(client, headers, 2003, chat_id=555002, tg_user=777002)
    res = _webhook(client, _update(
        2004, f'/start {raw2}', chat_id=555003, user_id=777003))
    assert res.status_code == 200
    assert TelegramLink.query.filter(
        TelegramLink.linked_at.isnot(None),
        TelegramLink.revoked_at.is_(None),
        TelegramLink.chat_id == 555003).first() is None


def test_replay_chat_taken_unlink_and_relink(client, telegram_env):
    user, headers = _user()
    other, other_headers = _user()
    _link(client, headers, 3001, chat_id=555010, tg_user=777010)
    client.put('/api/telegram/preferences', headers=headers, json={
        'category': 'order_status', 'enabled': True})

    # replayed update_id: no second reply, no duplicate row
    sent_before = len(telegram_env)
    res = _webhook(client, _update(3001, '/help', 555010, 777010))
    assert res.get_json().get('duplicate') is True
    assert len(telegram_env) == sent_before

    # same Telegram account cannot link to another Saheaty account
    res = client.post('/api/telegram/link-token', headers=other_headers)
    raw = res.get_json()['link_url'].split('start=')[1]
    _webhook(client, _update(3002, f'/start {raw}', 555010, 777010))
    assert TelegramLink.query.filter_by(
        user_id=other.id, chat_id=555010).first() is None

    # pending action + unlink: everything stops in one step
    link = TelegramLink.query.filter_by(
        user_id=user.id, chat_id=555010).one()
    db.session.add(MessagingPendingAction(
        user_id=user.id, channel='telegram', link_id=link.id,
        action_type='cancel_appointment',
        confirmation_token_hash=tg.token_hash(uuid.uuid4().hex),
        idempotency_key=uuid.uuid4().hex,
        expires_at=tg._now() + timedelta(minutes=10)))
    db.session.commit()
    res = client.post('/api/telegram/unlink', headers=headers)
    assert res.status_code == 200
    settings = res.get_json()['settings']
    assert settings['linked'] is False
    assert not any(settings['preferences'].values())
    action = MessagingPendingAction.query.filter_by(user_id=user.id).one()
    assert action.cancelled_at is not None
    # unlinked chat gets only the login/link message, no data
    _webhook(client, _update(3003, '/help', 555010, 777010))
    assert 'مش مربوط' in telegram_env[-1][1]

    # relink with a new Telegram account: preferences stay off (ج1)
    _link(client, headers, 3004, chat_id=555011, tg_user=777011)
    res = client.get('/api/telegram/settings', headers=headers)
    assert not any(res.get_json()['settings']['preferences'].values())
    pref = MessagingNotificationPreference.query.filter_by(
        user_id=user.id, category='order_status').one()
    assert pref.enabled is False


def test_clear_log_keeps_replay_receipt(client, telegram_env):
    user, headers = _user()
    _link(client, headers, 4001, chat_id=555020, tg_user=777020)
    _webhook(client, _update(4002, '/help', 555020, 777020))
    assert TelegramMessage.query.filter_by(user_id=user.id).count() >= 1
    res = client.delete('/api/telegram/message-log', headers=headers)
    assert res.status_code == 200
    assert TelegramMessage.query.filter_by(user_id=user.id).count() == 0
    # replay after clearing still cannot run twice
    res = _webhook(client, _update(4002, '/help', 555020, 777020))
    assert res.get_json().get('duplicate') is True


def test_disabled_by_default(client, monkeypatch):
    monkeypatch.setenv('TELEGRAM_ENABLED', 'false')
    user, headers = _user()
    res = client.get('/api/telegram/settings', headers=headers)
    assert res.get_json()['settings']['enabled'] is False
    res = client.post('/api/telegram/link-token', headers=headers)
    assert res.status_code == 503
