"""Stage 1 triple tests: menu/read correct, unlinked Arabic refusal,
wrong-secret direct API rejection with no write."""
import uuid
from datetime import datetime, timedelta
import pytest
from werkzeug.security import generate_password_hash
from src.models.medication import Medication
from src.models.notification import Notification
from src.models.patient import Allergy, Patient
from src.models.telegram import TelegramMessage
from src.models.user import User, db
from src.routes.auth import _issue_session
from src.services import telegram_linking as tg
SECRET = 'stage1-secret'


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv('TELEGRAM_ENABLED', 'true')
    monkeypatch.setenv('TELEGRAM_WEBHOOK_SECRET', SECRET)
    monkeypatch.setenv('BOT_USERNAME', 'Sahty_bot')
    monkeypatch.setenv('PUBLIC_SITE_URL', 'https://example.test')
    sent = []
    monkeypatch.setattr(tg, 'send_telegram_message',
                        lambda c, t, m=None: sent.append((c, t, m)) or 9100)
    return sent


def _user_patient():
    email = f'tgs-{uuid.uuid4().hex[:8]}@example.com'
    user = User(username=email.split('@')[0], email=email,
                password_hash=generate_password_hash('password123'),
                user_type='patient', is_active=True)
    db.session.add(user); db.session.flush()
    patient = Patient(user_id=user.id, first_name='أحمد', last_name='اختبار',
                      gender='male', national_id=uuid.uuid4().hex[:14],
                      phone='01000000000', email=email, blood_type='O+')
    db.session.add(patient); db.session.flush()
    db.session.add_all([
        Notification(user_id=user.id, title='تذكير', message='موعدك بكرة'),
        Allergy(patient_id=patient.id, allergen='بنسلين'),
        Medication(patient_id=patient.id, name='دواء اختبار',
                   dosage='قرص', frequency='مرة يوميًا', is_active=True)])
    token, _ = _issue_session(user); db.session.commit()
    return user, {'Authorization': f'Bearer {token}'}


def _upd(uid, text, chat=660001, tg_user=880001):
    return {'update_id': uid, 'message': {'text': text,
            'chat': {'id': chat, 'type': 'private'},
            'from': {'id': tg_user, 'username': 'stage1'}}}


def _hook(client, payload, secret=SECRET):
    return client.post('/api/telegram/webhook', json=payload,
                       headers={'X-Telegram-Bot-Api-Secret-Token': secret})


def test_menu_and_reads_for_linked_owner(client, env):
    user, headers = _user_patient()
    raw = client.post('/api/telegram/link-token', headers=headers
                      ).get_json()['link_url'].split('start=')[1]
    assert _hook(client, _upd(13001, f'/start {raw}')).status_code == 200
    assert _hook(client, _upd(13002, '/menu')).status_code == 200
    assert 'اختار خدمة' in env[-1][1] and env[-1][2]['keyboard']
    for uid, label, needle in [
            (13003, '🔔 إشعاراتي', 'موعدك بكرة'),
            (13004, '💊 أدويتي', 'دواء اختبار'),
            (13005, '🩺 ملفي الطبي', 'بنسلين'),
            (13006, '🧾 طلباتي', 'لا يوجد شيء'),
            (13007, '📅 مواعيدي', 'لا يوجد شيء')]:
        assert _hook(client, _upd(uid, label)).status_code == 200
        assert needle in env[-1][1]
    assert _hook(client, _upd(13008, 'تشغيل إشعارات الطلبات')).status_code == 200
    assert 'إشعارات الطلبات: شغالة' in env[-1][1]


def test_unlinked_refused_no_private_data(client, env):
    _user_patient()
    assert _hook(client, _upd(13101, '🩺 ملفي الطبي', 660002, 880002)
                 ).status_code == 200
    assert 'مش مربوط' in env[-1][1]
    assert 'بنسلين' not in env[-1][1]


def test_wrong_secret_direct_api_no_write(client, env):
    before = TelegramMessage.query.count()
    res = _hook(client, _upd(13201, '🩺 ملفي الطبي'), secret='wrong')
    assert res.status_code == 401
    assert TelegramMessage.query.count() == before
    assert env == []
