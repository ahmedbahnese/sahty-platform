"""Telegram Phase 2 linking service (database + linking only).

Security shape (Ahmed's أ1 decision):
- On PostgreSQL every Telegram read/write goes through the restricted
  ``sahty_telegram_app`` role (TELEGRAM_DATABASE_URL) executing only the
  SECURITY DEFINER functions in ``sahty_private``. There is no fallback to
  the broad application DATABASE_URL for Telegram data: if the restricted
  URL is missing the feature reports unavailable.
- On SQLite (the test suite only) the same rules run through the ORM so
  the triple tests can prove behaviour without touching any real database.
- No message text or medical data is stored; telegram_messages holds
  metadata only and telegram_update_id is unique against replays.
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import urllib.request
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from src.models.telegram import (
    TELEGRAM_CATEGORIES, MessagingNotificationPreference,
    MessagingPendingAction, TelegramLink, TelegramMessage)
from src.models.user import User, db

TOKEN_TTL = timedelta(minutes=15)


class TelegramError(Exception):
    def __init__(self, message, status=400, code='TELEGRAM_ERROR'):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code


def telegram_enabled():
    return os.environ.get('TELEGRAM_ENABLED', 'false').strip().lower() in (
        '1', 'true', 'yes')


def bot_username():
    return (os.environ.get('BOT_USERNAME') or '').strip().lstrip('@')


def public_site_url():
    return (os.environ.get('PUBLIC_SITE_URL')
            or 'https://sahty-platform.vercel.app').rstrip('/')


_URL_RE = re.compile(r'https?://[^\s<>()]+|www\.[^\s<>()]+')


def site_button_markup(url=None):
    """Ahmed: never print the site/link; one clear «موقع صحتي» button."""
    return {'inline_keyboard': [[{
        'text': '🌐 موقع صحتي', 'url': url or public_site_url()}]]}


def _clean_outbound(text_value, reply_markup):
    """Last line of defence: strip raw URLs from bot text and move
    them into inline URL buttons (max 3). Reply keyboards cannot
    carry URL buttons, so those are returned for a follow-up."""
    urls = []
    def _take(match):
        url = match.group(0).rstrip('.,،؛:!?؟)')
        if url.startswith('www.'):
            url = 'https://' + url
        if url not in urls:
            urls.append(url)
        return ''
    text = _URL_RE.sub(_take, text_value or '')
    text = re.sub(r'[ \t]+\n', '\n', text)
    text = re.sub(r'\n{3,}', '\n\n', text).strip(' \n:：-')
    if not urls:
        return text, reply_markup, []
    buttons = [{'text': '🌐 موقع صحتي', 'url': u} for u in urls[:3]]
    if reply_markup and 'inline_keyboard' in reply_markup:
        rows = [list(r) for r in reply_markup['inline_keyboard']]
        existing = {b.get('url') for r in rows for b in r}
        room = max(0, 3 - sum(1 for r in rows for b in r if b.get('url')))
        for button in buttons[:room]:
            if button['url'] not in existing:
                rows.insert(0, [button])
        return text, {'inline_keyboard': rows}, []
    if reply_markup:
        return text, reply_markup, buttons
    return text, {'inline_keyboard': [[b] for b in buttons]}, []


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _aware(value):
    if value is None:
        return None
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def _iso(value):
    value = _aware(value)
    return value.isoformat() + 'Z' if value else None


def token_hash(raw_token):
    return hashlib.sha256(raw_token.encode('utf-8')).digest()


def chat_hash(chat_id):
    secret = (os.environ.get('TELEGRAM_WEBHOOK_SECRET') or 'sahty').encode()
    return hmac.new(secret, str(chat_id).encode(), hashlib.sha256).digest()


def _is_postgres():
    return db.engine.dialect.name == 'postgresql'


_restricted_engine = None


def _restricted():
    global _restricted_engine
    url = os.environ.get('TELEGRAM_DATABASE_URL')
    if not url:
        raise TelegramError(
            'ربط تليجرام غير مفعّل على الخادم بعد', 503,
            'TELEGRAM_NOT_CONFIGURED')
    if url.startswith('postgres://'):
        url = 'postgresql://' + url[len('postgres://'):]
    if _restricted_engine is None or str(_restricted_engine.url) != url:
        _restricted_engine = create_engine(
            url, pool_pre_ping=True, pool_recycle=300)
    return _restricted_engine


def _call(function, params):
    """Call one restricted SECURITY DEFINER function; returns parsed JSON."""
    placeholders = ', '.join(f':p{i}' for i in range(len(params)))
    sql = text(f'SELECT sahty_private.{function}({placeholders})')
    bound = {f'p{i}': value for i, value in enumerate(params)}
    try:
        with _restricted().begin() as conn:
            result = conn.execute(sql, bound).scalar_one()
    except TelegramError:
        raise
    except Exception as exc:
        message = str(getattr(exc, 'orig', exc))
        for code, arabic, status in (
            ('TELEGRAM_ALREADY_LINKED',
             'حسابك مرتبط بتليجرام بالفعل، افصل الربط أولًا', 409),
            ('TELEGRAM_CHAT_TAKEN',
             'حساب تليجرام ده مرتبط بحساب صحتي آخر', 409),
            ('TELEGRAM_TOKEN_INVALID',
             'رابط الربط غير صالح أو منتهي، اعمل رابط جديد من إعدادات صحتي',
             400),
            ('TELEGRAM_NOT_LINKED',
             'اربط تليجرام أولًا قبل تشغيل الإشعارات', 400),
            ('TELEGRAM_ACCOUNT_INACTIVE', 'الحساب غير مفعّل', 403),
        ):
            if code in message:
                raise TelegramError(arabic, status, code) from None
        raise TelegramError(
            'تعذر تنفيذ عملية تليجرام الآن، حاول تاني', 503,
            'TELEGRAM_DB_UNAVAILABLE') from None
    if isinstance(result, str):
        return json.loads(result)
    return result


# ── Settings (site session user only; user_id never from request body) ──

def _settings_payload(link, preferences):
    return {
        'enabled': telegram_enabled(),
        'bot_username': bot_username() or None,
        'linked': bool(link),
        'telegram_username': (link or {}).get('telegram_username'),
        'linked_at': _iso((link or {}).get('linked_at')),
        'preferences': {
            category: bool(preferences.get(category, False))
            for category in TELEGRAM_CATEGORIES},
    }


def get_settings(user_id):
    if _is_postgres():
        data = _call('telegram_get_settings', [user_id])
        return _settings_payload(data.get('link'), data.get('preferences')
                                 or {})
    link = TelegramLink.query.filter(
        TelegramLink.user_id == user_id,
        TelegramLink.linked_at.isnot(None),
        TelegramLink.revoked_at.is_(None)).first()
    prefs = {
        row.category: row.enabled
        for row in MessagingNotificationPreference.query.filter_by(
            user_id=user_id, channel='telegram').all()}
    return _settings_payload(
        {'telegram_username': link.telegram_username,
         'linked_at': link.linked_at} if link else None, prefs)


def create_link_token(user_id):
    if not bot_username():
        raise TelegramError(
            'اسم بوت تليجرام غير مضبوط على الخادم بعد', 503,
            'TELEGRAM_NOT_CONFIGURED')
    raw = secrets.token_urlsafe(32)
    expires = _now() + TOKEN_TTL
    if _is_postgres():
        _call('telegram_create_link_token',
              [user_id, token_hash(raw), expires])
    else:
        active = TelegramLink.query.filter(
            TelegramLink.user_id == user_id,
            TelegramLink.linked_at.isnot(None),
            TelegramLink.revoked_at.is_(None)).first()
        if active:
            raise TelegramError(
                'حسابك مرتبط بتليجرام بالفعل، افصل الربط أولًا', 409,
                'TELEGRAM_ALREADY_LINKED')
        now = _now()
        TelegramLink.query.filter(
            TelegramLink.user_id == user_id,
            TelegramLink.linked_at.is_(None),
            TelegramLink.token_consumed_at.is_(None),
            TelegramLink.token_invalidated_at.is_(None),
        ).update({'token_invalidated_at': now, 'updated_at': now},
                 synchronize_session=False)
        db.session.add(TelegramLink(
            user_id=user_id, link_token_hash=token_hash(raw),
            token_expires_at=expires))
        db.session.commit()
    return {
        'link_url': f'https://t.me/{bot_username()}?start={raw}',
        'expires_at': _iso(expires),
        'expires_in_minutes': 15,
    }


def unlink(user_id):
    if _is_postgres():
        _call('telegram_unlink', [user_id])
    else:
        now = _now()
        TelegramLink.query.filter(
            TelegramLink.user_id == user_id,
            TelegramLink.linked_at.isnot(None),
            TelegramLink.revoked_at.is_(None),
        ).update({'revoked_at': now, 'revoke_reason': 'user_unlink',
                  'updated_at': now}, synchronize_session=False)
        TelegramLink.query.filter(
            TelegramLink.user_id == user_id,
            TelegramLink.linked_at.is_(None),
            TelegramLink.token_consumed_at.is_(None),
            TelegramLink.token_invalidated_at.is_(None),
        ).update({'token_invalidated_at': now, 'updated_at': now},
                 synchronize_session=False)
        MessagingPendingAction.query.filter(
            MessagingPendingAction.user_id == user_id,
            MessagingPendingAction.consumed_at.is_(None),
            MessagingPendingAction.cancelled_at.is_(None),
        ).update({'cancelled_at': now}, synchronize_session=False)
        MessagingNotificationPreference.query.filter_by(
            user_id=user_id, channel='telegram').update(
                {'enabled': False, 'updated_at': now},
                synchronize_session=False)
        db.session.commit()
    return get_settings(user_id)


def set_preference(user_id, category, enabled):
    if category not in TELEGRAM_CATEGORIES:
        raise TelegramError('نوع إشعار غير معروف', 400)
    if not isinstance(enabled, bool):
        raise TelegramError('قيمة المفتاح يجب أن تكون تشغيل أو إيقاف', 400)
    if _is_postgres():
        _call('telegram_set_preference', [user_id, category, enabled])
    else:
        link = TelegramLink.query.filter(
            TelegramLink.user_id == user_id,
            TelegramLink.linked_at.isnot(None),
            TelegramLink.revoked_at.is_(None)).first()
        if enabled and not link:
            raise TelegramError(
                'اربط تليجرام أولًا قبل تشغيل الإشعارات', 400,
                'TELEGRAM_NOT_LINKED')
        row = MessagingNotificationPreference.query.filter_by(
            user_id=user_id, channel='telegram', category=category).first()
        if row is None:
            row = MessagingNotificationPreference(
                user_id=user_id, channel='telegram', category=category)
            db.session.add(row)
        row.enabled = enabled
        row.updated_at = _now()
        db.session.commit()
    return get_settings(user_id)


def clear_message_log(user_id):
    """Anonymise the user's log rows; update-id receipts stay so a replayed
    webhook update can never run twice after the log is cleared."""
    if _is_postgres():
        data = _call('telegram_clear_message_log', [user_id])
        return int((data or {}).get('cleared', 0))
    cleared = TelegramMessage.query.filter_by(user_id=user_id).update(
        {'user_id': None, 'link_id': None, 'chat_id_hash': None,
         'service_type': 'cleared'}, synchronize_session=False)
    db.session.commit()
    return cleared


# ── Webhook side ─────────────────────────────────────────────────────────

def record_inbound(update_id, chat_id, service_type, status='received',
                   user_id=None, link_id=None):
    """Returns False when this update was already recorded (replay)."""
    if _is_postgres():
        data = _call('telegram_record_message', [
            user_id, link_id, chat_hash(chat_id), 'inbound', service_type,
            status, update_id, None])
        return bool((data or {}).get('recorded'))
    db.session.add(TelegramMessage(
        user_id=user_id, link_id=link_id, chat_id_hash=chat_hash(chat_id),
        direction='inbound', service_type=service_type, status=status,
        telegram_update_id=update_id))
    try:
        db.session.commit()
        return True
    except IntegrityError:
        db.session.rollback()
        return False


def resolve_actor(chat_id, telegram_user_id):
    if _is_postgres():
        data = _call('telegram_resolve_actor', [chat_id, telegram_user_id])
        return data or None
    link = TelegramLink.query.filter(
        TelegramLink.chat_id == chat_id,
        TelegramLink.telegram_user_id == telegram_user_id,
        TelegramLink.linked_at.isnot(None),
        TelegramLink.revoked_at.is_(None)).first()
    if not link:
        return None
    user = db.session.get(User, link.user_id)
    if not user or not user.is_active:
        return None
    return {'user_id': link.user_id, 'link_id': link.id,
            'telegram_username': link.telegram_username,
            'linked_at': _iso(link.linked_at)}


def consume_link_token(raw_token, chat_id, telegram_user_id, username):
    if _is_postgres():
        return _call('telegram_consume_link_token', [
            token_hash(raw_token), chat_id, telegram_user_id,
            (username or '')[:64] or None])
    now = _now()
    link = TelegramLink.query.filter_by(
        link_token_hash=token_hash(raw_token)).first()
    if (not link or link.token_consumed_at or link.token_invalidated_at
            or _aware(link.token_expires_at) <= now or link.linked_at):
        raise TelegramError(
            'رابط الربط غير صالح أو منتهي، اعمل رابط جديد من إعدادات صحتي',
            400, 'TELEGRAM_TOKEN_INVALID')
    user = db.session.get(User, link.user_id)
    if not user or not user.is_active:
        raise TelegramError('الحساب غير مفعّل', 403,
                            'TELEGRAM_ACCOUNT_INACTIVE')
    taken = TelegramLink.query.filter(
        TelegramLink.linked_at.isnot(None),
        TelegramLink.revoked_at.is_(None),
        (TelegramLink.chat_id == chat_id)
        | (TelegramLink.telegram_user_id == telegram_user_id)).first()
    if taken:
        raise TelegramError(
            'حساب تليجرام ده مرتبط بحساب صحتي آخر', 409,
            'TELEGRAM_CHAT_TAKEN')
    link.chat_id = chat_id
    link.telegram_user_id = telegram_user_id
    link.telegram_username = (username or '')[:64] or None
    link.token_consumed_at = now
    link.linked_at = now
    link.updated_at = now
    # ج1: notifications stay off until the user opens them explicitly.
    MessagingNotificationPreference.query.filter_by(
        user_id=link.user_id, channel='telegram').update(
            {'enabled': False, 'updated_at': now},
            synchronize_session=False)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        raise TelegramError(
            'حساب تليجرام ده مرتبط بحساب صحتي آخر', 409,
            'TELEGRAM_CHAT_TAKEN') from None
    return {'user_id': link.user_id, 'link_id': link.id}


def send_telegram_message(chat_id, text_value, reply_markup=None):
    """Send one reply; success is claimed only on Telegram's own answer."""
    bot_token = os.environ.get('TELEGRAM_BOT_TOKEN')
    if not bot_token:
        return None
    text_value, reply_markup, followup = _clean_outbound(
        text_value, reply_markup)
    body = {'chat_id': chat_id, 'text': text_value,
            'disable_web_page_preview': True}
    if reply_markup:
        body['reply_markup'] = reply_markup
    payload = json.dumps(body).encode('utf-8')
    request = urllib.request.Request(
        f'https://api.telegram.org/bot{bot_token}/sendMessage',
        data=payload, headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            data = json.loads(response.read().decode('utf-8'))
    except Exception:
        return None
    if not data.get('ok'):
        return None
    message_id = (data.get('result') or {}).get('message_id')
    if followup:
        send_telegram_message(
            chat_id, 'لو عاوز تفتح صحتي دوس الزر ده 👇',
            {'inline_keyboard': [[b] for b in followup]})
    return message_id


def send_telegram_audio(chat_id, wav_bytes, caption=None):
    """Send assistant voice reply as audio; Telegram's answer decides.

    sendVoice needs OGG/Opus, so the saved WAV goes via sendAudio,
    falling back to sendDocument if Telegram refuses the format.
    """
    bot_token = os.getenv('TELEGRAM_BOT_TOKEN', '').strip()
    if not bot_token or not wav_bytes:
        return None
    import uuid
    for method, field, filename, mime in (
            ('sendAudio', 'audio', 'sahty-voice.wav', 'audio/wav'),
            ('sendDocument', 'document', 'sahty-voice.wav', 'audio/wav')):
        boundary = uuid.uuid4().hex
        parts = []
        def field_part(name, value):
            return (f'--{boundary}\r\nContent-Disposition: form-data; '
                    f'name="{name}"\r\n\r\n{value}\r\n').encode()
        parts.append(field_part('chat_id', str(chat_id)))
        if caption:
            parts.append(field_part('caption', caption[:200]))
        parts.append((
            f'--{boundary}\r\nContent-Disposition: form-data; '
            f'name="{field}"; filename="{filename}"\r\n'
            f'Content-Type: {mime}\r\n\r\n').encode())
        parts.append(wav_bytes)
        parts.append(f'\r\n--{boundary}--\r\n'.encode())
        request = urllib.request.Request(
            f'https://api.telegram.org/bot{bot_token}/{method}',
            data=b''.join(parts),
            headers={'Content-Type':
                     f'multipart/form-data; boundary={boundary}'})
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                data = json.loads(response.read().decode('utf-8'))
        except Exception:
            continue
        if data.get('ok'):
            return (data.get('result') or {}).get('message_id')
    return None


def record_outbound(chat_id, service_type, provider_message_id,
                    user_id=None, link_id=None):
    status = 'sent' if provider_message_id else 'failed'
    if _is_postgres():
        _call('telegram_record_message', [
            user_id, link_id, chat_hash(chat_id), 'outbound', service_type,
            status, None, provider_message_id])
        return
    db.session.add(TelegramMessage(
        user_id=user_id, link_id=link_id, chat_id_hash=chat_hash(chat_id),
        direction='outbound', service_type=service_type, status=status,
        provider_message_id=provider_message_id))
    db.session.commit()


def answer_callback_query(callback_id):
    bot_token = os.environ.get('TELEGRAM_BOT_TOKEN')
    if not bot_token or not callback_id:
        return False
    payload = json.dumps(
        {'callback_query_id': callback_id}).encode('utf-8')
    request = urllib.request.Request(
        f'https://api.telegram.org/bot{bot_token}/answerCallbackQuery',
        data=payload, headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return bool(json.loads(response.read().decode()).get('ok'))
    except Exception:
        return False


_bot_menu_ready = False
_webhook_ready = False


def _bot_api(method, body):
    bot_token = os.environ.get('TELEGRAM_BOT_TOKEN')
    if not bot_token:
        return False
    request = urllib.request.Request(
        f'https://api.telegram.org/bot{bot_token}/{method}',
        data=json.dumps(body).encode('utf-8'),
        headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return bool(json.loads(response.read().decode()).get('ok'))
    except Exception:
        return False


def ensure_bot_menu():
    """Menu button beside the keyboard (commands), closable by the
    client; the reply keyboard itself is one-time, not persistent."""
    global _bot_menu_ready
    if _bot_menu_ready:
        return True
    commands = [
        {'command': 'menu', 'description': 'القائمة الرئيسية'},
        {'command': 'start', 'description': 'ابدأ'},
        {'command': 'notifications', 'description': 'إشعاراتي'},
        {'command': 'appointments', 'description': 'مواعيدي'},
        {'command': 'orders', 'description': 'طلباتي'},
        {'command': 'medications', 'description': 'أدويتي'},
        {'command': 'help', 'description': 'مساعدة'},
    ]
    ok = _bot_api('setMyCommands', {'commands': commands})
    ok = _bot_api('setChatMenuButton',
                  {'menu_button': {'type': 'commands'}}) and ok
    _bot_menu_ready = bool(ok)
    return _bot_menu_ready


def ensure_webhook():
    """Register webhook incl. callback_query for inline buttons.

    Production was first registered with allowed_updates=['message']
    only, so Telegram never delivered inline-button clicks at all
    (text worked, callbacks were silent). Re-registering from the
    first ordinary message after each deploy self-heals that; the
    per-process flag keeps it to once per instance.
    """
    global _webhook_ready
    if _webhook_ready:
        return True
    bot_token = os.environ.get('TELEGRAM_BOT_TOKEN')
    secret = os.environ.get('TELEGRAM_WEBHOOK_SECRET')
    if not bot_token or not secret:
        return False
    body = {'url': f'{public_site_url()}/api/telegram/webhook',
            'secret_token': secret,
            'allowed_updates': ['message', 'callback_query']}
    ensure_bot_menu()
    ok = _bot_api('setWebhook', body)
    _webhook_ready = bool(ok)
    return _webhook_ready
