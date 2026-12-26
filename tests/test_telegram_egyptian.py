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


def _cb(uid, data, chat, tg_user):
    return {'update_id': uid, 'callback_query': {
        'id': f'cb{uid}', 'data': data,
        'message': {'chat': {'id': chat, 'type': 'private'}},
        'from': {'id': tg_user, 'username': 'egy'}}}


def test_never_silence_ack_then_fallback_on_ai_failure(
        client, env, monkeypatch):
    sent, _calls = env
    _link(client, 690005, 990005, 16401)
    _hook(client, _upd(16402, '🧠 الصحة النفسية', 690005, 990005))

    def boom(*a, **k):
        raise TimeoutError('ai timeout')
    monkeypatch.setattr(tga, '_assistant', boom)
    before = len(sent)
    res = _hook(client, _upd(16403, 'أنا تعبان نفسيًا', 690005, 990005))
    assert res.status_code == 200
    assert len(sent) >= before + 2  # ack + fallback, never silence
    assert 'أنا معاك وبفكر' in sent[-2][1]
    assert 'معلش' in sent[-1][1] and 'فاكر كلامنا' in sent[-1][1]
    # Exit always replies.
    _hook(client, _upd(16404, 'إنهاء المحادثة', 690005, 990005))
    assert 'إنهاء المحادثة' in sent[-1][1] or 'القائمة' in sent[-1][1]


def test_never_silence_on_handler_exception(client, env, monkeypatch):
    sent, _calls = env
    _link(client, 690006, 990006, 16501)
    monkeypatch.setattr(
        tga, 'handle',
        lambda *a, **k: (_ for _ in ()).throw(RuntimeError('db down')))
    res = _hook(client, _upd(16502, 'مواعيدي', 690006, 990006))
    # مواعيدي is a section read; use a handle-routed text instead.
    res = _hook(client, _upd(16503, 'كلام حر', 690006, 990006))
    assert res.status_code == 200
    assert 'معلش' in sent[-1][1]


def test_clear_buttons_every_step(client, env):
    sent, _calls = env
    _link(client, 690007, 990007, 16601)
    _hook(client, _upd(16602, '🧾 طلب جديد', 690007, 990007))
    cbs = [b.get('callback_data') for row in sent[-1][2]['inline_keyboard']
           for b in row]
    assert 'tg:orderkind:lab' in cbs and 'tg:orderkind:home' in cbs
    assert 'tg:menu' in cbs and 'tg:end' in cbs
    _hook(client, _cb(16603, 'tg:orderkind:lab', 690007, 990007))
    assert 'عنصر' in sent[-1][1]
    _hook(client, _upd(16604, '🛟 خدمة العملاء', 690007, 990007))
    cbs = [b.get('callback_data') for row in sent[-1][2]['inline_keyboard']
           for b in row]
    assert 'tg:support:complaint' in cbs
    _hook(client, _cb(16605, 'tg:support:complaint', 690007, 990007))
    assert 'شكواك' in sent[-1][1] or 'شكوى' in sent[-1][1]
    _hook(client, _upd(16606, 'الرد اتأخر عليّا جدًا', 690007, 990007))
    assert 'تأكيد' in sent[-1][1]
    cbs = [b.get('callback_data') for row in sent[-1][2]['inline_keyboard']
           for b in row]
    assert 'tg:confirm' in cbs and 'tg:cancel' in cbs
    # Specialty buttons instead of typing.
    _hook(client, _upd(16607, 'عاوز دكتور', 690007, 990007))
    cbs = [b.get('callback_data') for row in sent[-1][2]['inline_keyboard']
           for b in row]
    assert 'tg:spec:قلب' in cbs


def test_directory_category_location_nearest_buttons(client, env):
    from src.models.egypt_healthcare import HealthcareDirectoryRecord
    sent, _calls = env
    _link(client, 690008, 990008, 16701)
    db.session.add_all([
        HealthcareDirectoryRecord(
            name_ar='مستشفى قريب', name_en='Near Hospital',
            facility_type='hospital', governorate='القاهرة',
            city='مدينة نصر', address='شارع مصطفى النحاس',
            phone='0220000000', latitude=30.06, longitude=31.34),
        HealthcareDirectoryRecord(
            name_ar='مستشفى بلا موقع', name_en='No Coords Hospital',
            facility_type='hospital', governorate='القاهرة',
            city='حلوان', address='حلوان')])
    db.session.commit()
    _hook(client, _upd(16702, '👨‍⚕️ الأطباء والدليل', 690008, 990008))
    cbs = [b.get('callback_data') for row in sent[-1][2]['inline_keyboard']
           for b in row]
    assert 'tg:doctors' in cbs and 'tg:directory' in cbs
    _hook(client, _cb(16703, 'tg:directory', 690008, 990008))
    cbs = [b.get('callback_data') for row in sent[-1][2]['inline_keyboard']
           for b in row]
    assert 'tg:dir:hospital' in cbs and 'tg:dir:pharmacy' in cbs
    _hook(client, _cb(16704, 'tg:dir:hospital', 690008, 990008))
    assert 'أقرب' in sent[-1][1] and sent[-1][2]['keyboard'][0][0]['request_location'] is True
    _hook(client, _cb(16705, 'tg:dirloc:share', 690008, 990008))
    assert sent[-1][2]['keyboard'][0][0]['request_location'] is True
    loc = {'update_id': 16706, 'message': {
        'location': {'latitude': 30.05, 'longitude': 31.33},
        'chat': {'id': 690008, 'type': 'private'},
        'from': {'id': 990008, 'username': 'egy'}}}
    _hook(client, loc)
    assert 'مستشفى قريب' in sent[-1][1]
    assert 'كم (مسافة مستقيمة)' in sent[-1][1]
    assert 'المسافة غير محددة' in sent[-1][1]  # no invented distance
    assert sent[-1][1].index('مستشفى قريب') < sent[-1][1].index(
        'مستشفى بلا موقع')
    # Governorate → city buttons path.
    _hook(client, _cb(16707, 'tg:dirloc:gov', 690008, 990008))
    assert 'المحافظة' in sent[-1][1]
    _hook(client, _cb(16708, 'tg:gov:القاهرة', 690008, 990008))
    assert 'مدينة' in sent[-1][1]


def test_linked_session_aware_expiry_menu_and_callback(client, env):
    """Production regression: Postgres timestamptz is aware; comparing
    it with naive utcnow() made every linked message instant-fallback
    and /menu could not clear the stuck mental-health session."""
    from datetime import datetime, timedelta, timezone
    sent, _calls = env
    user = _link(client, 690099, 990099, 16901)
    _hook(client, _upd(16902, '🧠 الصحة النفسية', 690099, 990099))
    row = _session(user.id)
    assert row.payload_json['flow'] == 'mental_health'
    # Simulate the aware datetime psycopg returns for timestamptz.
    row.expires_at = datetime.now(timezone.utc) + timedelta(minutes=30)
    db.session.flush()
    assert row.expires_at.tzinfo is not None
    _hook(client, _upd(16903, '/menu', 690099, 990099))
    assert 'معلش، حصلت لخبطة' not in sent[-1][1]
    assert 'اختار خدمة' in sent[-1][1] or 'القائمة' in sent[-1][1]
    assert _session(user.id).cancelled_at is not None
    # Callback path with an aware-expiry session also replies.
    _hook(client, _upd(16904, '🧠 الصحة النفسية', 690099, 990099))
    row = _session(user.id)
    row.expires_at = datetime.now(timezone.utc) + timedelta(minutes=30)
    db.session.flush()
    res = _hook(client, _cb(16905, 'tg:end', 690099, 990099))
    assert res.status_code == 200
    assert 'إنهاء المحادثة' in sent[-1][1]
    assert 'معلش، حصلت لخبطة' not in sent[-1][1]


def test_menu_not_always_open(client, env):
    sent, _calls = env
    _link(client, 690100, 990100, 16911)
    _hook(client, _upd(16912, '/menu', 690100, 990100))
    markup = sent[-1][2]
    assert markup['is_persistent'] is False
    assert markup['one_time_keyboard'] is True
    assert 'keyboard' in markup
    # Choosing a service does not reopen the reply keyboard; inline
    # step buttons remain instead.
    _hook(client, _upd(16913, '📅 مواعيدي', 690100, 990100))
    assert 'keyboard' not in (sent[-1][2] or {})
    assert 'inline_keyboard' in sent[-1][2]


def test_menu_close_button_and_bot_menu_commands(client, env, monkeypatch):
    from src.services import telegram_linking as tg2
    sent, _calls = env
    calls = []
    monkeypatch.setattr(tg2, '_bot_api',
                        lambda m, b: calls.append((m, b)) or True)
    monkeypatch.setattr(tg2, '_bot_menu_ready', False)
    monkeypatch.setattr(tg2, '_webhook_ready', False)
    monkeypatch.setenv('TELEGRAM_BOT_TOKEN', 'test-token')
    _link(client, 690101, 990101, 16921)
    # First ordinary message (/start link) self-heals webhook.
    _hook(client, _upd(16922, '/menu', 690101, 990101))
    assert [c[0] for c in calls] == [
        'setMyCommands', 'setChatMenuButton', 'setWebhook']
    assert calls[2][1]['allowed_updates'] == ['message', 'callback_query']
    assert calls[1][1]['menu_button']['type'] == 'commands'
    labels = [b['text'] for row in sent[-1][2]['keyboard'] for b in row]
    assert '✖️ إغلاق القائمة' in labels
    _hook(client, _upd(16923, '✖️ إغلاق القائمة', 690101, 990101))
    assert sent[-1][2] == {'remove_keyboard': True}


def test_exact_live_dialogue_nearest_abis_correction(client, env):
    sent, calls = env
    user = _link(client, 690102, 990102, 16931)
    _hook(client, _upd(16932, '🧠 الصحة النفسية', 690102, 990102))
    _hook(client, _upd(16933, 'عاوز أقرب مستشفى', 690102, 990102))
    # Deterministic: location button offered, AI never asked coordinates.
    assert not calls
    assert 'شارك موقعي' in str(sent[-1][2])
    assert 'إحداثيات' not in sent[-1][1]
    _hook(client, _upd(16934, 'أنا في أبيس إسكندرية', 690102, 990102))
    assert not calls
    assert 'أبيس، الإسكندرية' in sent[-1][1]
    assert 'أيس' not in sent[-1][1].replace('أبيس', '')
    assert 'شارك موقعك' not in sent[-1][1]
    slots = _session(user.id).payload_json['slots']
    assert slots['area'] == 'أبيس، الإسكندرية'
    assert slots['kind'] == 'hospital'
    # Correction: no invented pregnancy/feminine, no AI call.
    _hook(client, _upd(16935, '🧠 الصحة النفسية', 690102, 990102))
    _hook(client, _upd(16936, 'أنا راجل مش حامل', 690102, 990102))
    assert not calls
    assert 'صحّحتها' in sent[-1][1]
    assert 'حملك' not in sent[-1][1]
    # Unknown callback still replies (ack in route + message).
    before = len(sent)
    res = _hook(client, _cb(16937, 'tg:unknown:x', 690102, 990102))
    assert res.status_code == 200 and len(sent) == before + 1
    assert 'القائمة الرئيسية' in sent[-1][1]


def test_strip_markdown():
    assert tga.strip_markdown('**تمام**\n# عنوان\n`كود`') == \
        'تمام\nعنوان\nكود'


def test_nearest_lab_radiology_pharmacy_share_location(client, env):
    from src.models.egypt_healthcare import HealthcareDirectoryRecord
    sent, calls = env
    user = _link(client, 690103, 990103, 16941)
    for i, (kind, name) in enumerate([
            ('laboratory', 'معمل قريب'), ('radiology_center', 'أشعة قريبة'),
            ('pharmacy', 'صيدلية قريبة')]):
        db.session.add(HealthcareDirectoryRecord(
            name_ar=name, name_en=name, facility_type=kind, governorate='الإسكندرية',
            city='أبيس', address='أبيس', latitude=31.21, longitude=29.97))
    db.session.commit()
    cases = [('عاوز أقرب معمل تحاليل', 'laboratory', 'معمل قريب'),
             ('فين مركز أشعة قريب مني؟', 'radiology', 'أشعة قريبة'),
             ('عاوز صيدليه جنبي', 'pharmacy', 'صيدلية قريبة')]
    uid = 16942
    for text, kind, name in cases:
        _hook(client, _upd(uid, text, 690103, 990103)); uid += 1
        assert not calls  # deterministic, before AI
        assert sent[-1][2]['keyboard'][0][0]['request_location'] is True
        assert _session(user.id).payload_json['slots']['kind'] == kind
        loc = {'update_id': uid, 'message': {
            'location': {'latitude': 31.20, 'longitude': 29.96},
            'chat': {'id': 690103, 'type': 'private'},
            'from': {'id': 990103, 'username': 'egy'}}}
        _hook(client, loc); uid += 1
        assert name in sent[-1][1]
        assert 'كم (مسافة مستقيمة)' in sent[-1][1]
    # Category button immediately requests share-location too.
    _hook(client, _cb(uid, 'tg:dir:pharmacy', 690103, 990103))
    assert sent[-1][2]['keyboard'][0][0]['request_location'] is True
    assert 'أقرب' in sent[-1][1]


def test_site_is_button_never_raw_link(client, env):
    sent, _calls = env
    _link(client, 7701, 7702, 77001)
    # link confirmation: no raw URL, «موقع صحتي» URL button present
    assert all('http' not in t for _c, t, _m in sent)
    buttons = [b for _c, _t, m in sent if m
               for row in m.get('inline_keyboard', []) for b in row]
    assert any(b.get('text') == '🌐 موقع صحتي' and b.get('url')
               for b in buttons)
    sent.clear()
    _hook(client, _upd(77002, '/menu', 7701, 7702))
    assert all('http' not in t and 'example.test' not in t
               for _c, t, _m in sent)
    buttons = [b for _c, _t, m in sent if m
               for row in m.get('inline_keyboard', []) for b in row]
    assert any(b.get('text') == '🌐 موقع صحتي' for b in buttons)
    # central guard: raw URLs stripped, moved to ≤3 buttons
    text, markup, follow = tg._clean_outbound(
        'شوف https://example.test/a و www.example.test/b', None)
    assert 'http' not in text and 'www.' not in text
    urls = [b for row in markup['inline_keyboard'] for b in row
            if b.get('url')]
    assert 1 <= len(urls) <= 3
    assert all(b['text'] == '🌐 موقع صحتي' for b in urls)


def test_inline_callbacks_ack_and_action_and_widened_nearest(
        client, env, monkeypatch):
    """Live residual: inline specialty/directory/end/share/gov clicks
    were silent because production webhook allowed only messages;
    nearest in a district with no facility must widen to governorate."""
    from src.models.egypt_healthcare import HealthcareDirectoryRecord
    sent, _calls = env
    acks = []
    monkeypatch.setattr(tg, 'answer_callback_query',
                        lambda cid: acks.append(cid) or True)
    _link(client, 690104, 990104, 16951)
    db.session.add_all([
        HealthcareDirectoryRecord(
            name_ar='مستشفى الإسكندرية الموثقة', name_en='Alex Hospital',
            facility_type='hospital', governorate='الإسكندرية',
            city='سموحة', address='سموحة', phone='0300000000'),
        HealthcareDirectoryRecord(
            name_ar='معمل الإسكندرية الموثق', name_en='Alex Lab',
            facility_type='laboratory', governorate='الإسكندرية',
            city='محرم بك', address='محرم بك')])
    db.session.commit()
    uid = 16952
    for data, expect in [
            ('tg:doctors', 'تخصص'), ('tg:directory', 'بتدور'),
            ('tg:dir:hospital', 'شارك موقعي'),
            ('tg:dirloc:gov', 'المحافظة'),
            ('tg:dirloc:share', 'شارك موقعي'),
            ('tg:end', 'إنهاء المحادثة')]:
        before = len(sent)
        res = _hook(client, _cb(uid, data, 690104, 990104)); uid += 1
        assert res.status_code == 200
        assert acks[-1] == f'cb{uid - 1}'  # acked before handling
        assert len(sent) > before  # never silent
        assert expect in sent[-1][1] or expect in str(sent[-1][2])
    # Nearest prompt has no specific-area example.
    _hook(client, _upd(uid, 'أقرب مستشفى', 690104, 990104)); uid += 1
    assert 'أبيس' not in sent[-1][1]
    assert 'المحافظة والمدينة أو الحي' in sent[-1][1]
    # District with no registered facility widens to Alexandria.
    _hook(client, _upd(uid, 'أنا في أبيس إسكندرية', 690104, 990104))
    uid += 1
    assert 'مستشفى الإسكندرية الموثقة' in sent[-1][1]
    assert 'وسّعت البحث' in sent[-1][1]
    assert 'المسافة غير محددة' in sent[-1][1]
    assert 'مفيش نتيجة' not in sent[-1][1]
    # The two buttons on that result work too.
    cbs = [b.get('callback_data') for row in sent[-1][2]['inline_keyboard']
           for b in row]
    assert 'tg:dirloc:share' in cbs
    _hook(client, _cb(uid, 'tg:dirloc:share', 690104, 990104)); uid += 1
    assert sent[-1][2]['keyboard'][0][0]['request_location'] is True
    _hook(client, _upd(uid, 'أقرب معمل', 690104, 990104)); uid += 1
    assert 'معمل' in sent[-1][1] and 'الإسكندرية' in sent[-1][1]
    assert 'مفيش نتيجة' not in sent[-1][1]
